#!/usr/bin/env bash
# Build the vendored source tarball for a Python tool and (optionally) publish it
# as a release asset on the packaging repo, next to the Rust tools' tarballs
# (scripts/rust-vendor-tarball.sh: the publish block there says why a release
# asset and not a branch).
#
# WHY THIS EXISTS
# ---------------
# Greaseweazle 1.23 needs bitarray 3 or newer, and most of our targets ship an
# older one or none: Fedora 44 has 2.8.5, Debian 12 2.7.3, Debian 13 and Ubuntu
# 24.04 2.9.2, Ubuntu 22.04 1.6.3, EPEL 9 none (measured 2026-12-15). EPEL 9 and
# Leap 16 lack crcmod, and EL8's python3.12 has no pyserial. No build root has
# network, so whatever is missing has to be inside the source archive.
#
# Rather than a different answer per target, every target gets the same one:
# this tarball carries pinned sdists of bitarray, crcmod and pyserial, and each
# lane compiles them natively into the package's private directory. The pins are
# fedora/<tool>/vendor-pins; watch-greaseweazle.yml keeps them at PyPI's newest
# releases (scripts/vendor-pins.py), and copies them to .vendored once a tarball
# with them has passed its test. Only Python
# itself and requests (TLS, so it should take the distribution's security
# updates) come from the system. COPR and OBS then build from byte-identical
# sources, as with the Rust tools.
#
# WHAT IS LEFT OUT
# ----------------
# src/greaseweazle/optimised/td0_lzss.c is Dave Dunfield's TD02IMD code,
# "Copyright 2007-2008 Dave Dunfield, All rights reserved", with a note that
# encourages reuse but grants no license. Debian excludes it from its source
# package for that reason (Files-Excluded, +dfsg), and COPR and OBS accept only
# freely licensed sources, so it must not reach our source archives either. The
# recipes patch the build to match, as Debian does: Teledisk images that use
# "advanced compression" cannot be read; every other TD0 image still can.
#
# The tarball of one upstream release can exist more than once, with other pins:
# then the Fedora spec's `%global vendorrev -N` names the release asset. It is
# read from the spec when the spec's Version is the version built here.
#
# Such a later tarball of the same release does not ask upstream again: the
# source tree is taken from the tarball the formula names (checked against the
# formula's sha256) and only vendor/ is replaced. A tag moved upstream, or a
# renamed repository whose old name someone else took, therefore cannot change
# what ships under a version that already shipped.
#
# A published asset is never overwritten. A run that finds its own name taken
# keeps the asset if the content is the same (the uncompressed tar, byte for
# byte) and fails if it differs: the name is in the recipes, in package caches
# and in checksums.
#
# Usage:
#   scripts/python-vendor-tarball.sh greaseweazle 1.23 [options]
#     --publish          upload it as a release asset
#     --tested <sha256>  fail unless the content (uncompressed tar) is this one,
#                        the one that was built and tested
#     --from-upstream    take the source tree from upstream's tag even when the
#                        formula names a tarball of this version
#   VENDOR_PINS=<file>   the sdists to vendor (default fedora/<tool>/.vendored, the
#                        ones the recipes' tarball is built from)
set -euo pipefail

usage="usage: python-vendor-tarball.sh <tool> <version> [--publish] [--tested <sha256>] [--from-upstream]"
TOOL=${1:?$usage}
VERSION=${2:?$usage}
shift 2
PUBLISH='' TESTED='' FROM_UPSTREAM=''
while [ $# -gt 0 ]; do
    case $1 in
        --publish) PUBLISH=1 ;;
        --from-upstream) FROM_UPSTREAM=1 ;;
        --tested) TESTED=${2:?$usage}; shift ;;
        *) echo "$usage" >&2; exit 2 ;;
    esac
    shift
done

# Per tool:
#   EXCLUDE  files removed from upstream's tree (paths relative to its root)
#   BANNED   a string that must not appear anywhere in what we ship; it catches
#            the excluded code if upstream moves or copies it. The program's
#            name, not the author's: tools/clean.py credits Dunfield's ImageDisk
#            for an idea, which is no copied code.
#   (the pins, name==version=sha256 of each PyPI sdist we vendor, are in
#    fedora/<tool>/.vendored and vendor-pins)
#   REQUIRES upstream's install_requires in setup.py, sorted, exactly as the
#            pins (and the recipes' requests) were chosen for. A release that
#            adds a dependency or raises a floor (bitarray>=4) stops here:
#            built with the old pins it would still pass, and break only
#            where the new code needs what the old version lacks.
case "$TOOL" in
    greaseweazle)
        UPSTREAM_REPO="keirf/greaseweazle"; TAG="v${VERSION}"
        EXCLUDE=(src/greaseweazle/optimised/td0_lzss.c)
        BANNED="TD02IMD"
        REQUIRES="bitarray>=3 crcmod pyserial requests" ;;
    *) echo "unknown tool: $TOOL" >&2; exit 1 ;;
esac

ROOT=$(cd "$(dirname "$0")/.." && pwd)
PINFILE=${VENDOR_PINS:-$ROOT/fedora/$TOOL/.vendored}
mapfile -t PINS < "$PINFILE"
[ "${#PINS[@]}" -gt 0 ] || { echo "no pins in $PINFILE" >&2; exit 1; }
for pin in "${PINS[@]}"; do
    [[ $pin =~ ^[a-z0-9-]+==[0-9]+(\.[0-9]+)*(\.post[0-9]+)?=[0-9a-f]{64}$ ]] \
        || { echo "$PINFILE: not a name==version=sha256 line: '$pin'" >&2; exit 1; }
done

# Another tarball of a release the recipes already name, or the first one of a
# new release (see the header).
SPEC="$ROOT/fedora/$TOOL/$TOOL.spec"
SUFFIX=
if [ "$(sed -n 's/^Version:[[:space:]]*//p' "$SPEC")" = "$VERSION" ]; then
    SUFFIX=$(sed -n 's/^%global vendorrev \(-[0-9]*\)$/\1/p' "$SPEC")
fi

PKG_REPO="gmipf/packaging-media-preservation"
WORK=$(mktemp -d)
trap 'rm -rf "$WORK"' EXIT

SRCDIR="${TOOL}-${VERSION}"
TARBALL="${TOOL}-${VERSION}-vendored.tar.xz"

# The source tree: of the tarball the formula names, when that is one of this
# version (see the header), else of upstream's tag.
SHIPPED_URL=$(sed -n 's/^  url "\(.*\)"$/\1/p' "$ROOT/Formula/$TOOL.rb")
if [ -z "$FROM_UPSTREAM" ] && [ "${SHIPPED_URL##*/}" = "$TARBALL" ]; then
    SHIPPED_SHA=$(sed -n '/^  url /{n;s/^  sha256 "\([0-9a-f]*\)"$/\1/p;}' "$ROOT/Formula/$TOOL.rb")
    [ "${#SHIPPED_SHA}" = 64 ] || { echo "no sha256 under the url line of Formula/$TOOL.rb" >&2; exit 1; }
    echo ":: taking the source tree from the shipped tarball ${SHIPPED_URL}"
    curl -fsSL --retry 4 "$SHIPPED_URL" -o "${WORK}/shipped.tar.xz"
    echo "${SHIPPED_SHA}  ${WORK}/shipped.tar.xz" | sha256sum -c --quiet - || {
        echo "the shipped tarball is not the one Formula/$TOOL.rb names (sha256): replaced?" >&2; exit 1; }
    tar xJf "${WORK}/shipped.tar.xz" -C "${WORK}"
    [ -f "${WORK}/${SRCDIR}/setup.py" ] || { echo "${SHIPPED_URL} holds no ${SRCDIR}/ tree" >&2; exit 1; }
    rm -rf "${WORK:?}/${SRCDIR}/vendor"
    # every entry carries the release date the tarball was packed with
    EPOCH=$(python3 -I -c 'import sys, tarfile; print(int(tarfile.open(sys.argv[1]).next().mtime))' \
        "${WORK}/shipped.tar.xz")
    ORIGIN="the tarball ${SHIPPED_URL}"
else
    echo ":: fetching ${UPSTREAM_REPO} @ ${TAG}"
    curl -fsSL --retry 4 "https://github.com/${UPSTREAM_REPO}/archive/refs/tags/${TAG}.tar.gz" \
        -o "${WORK}/upstream.tar.gz"
    UPSTREAM_SHA=$(sha256sum "${WORK}/upstream.tar.gz" | cut -d' ' -f1)

    mkdir -p "${WORK}/${SRCDIR}"
    tar xzf "${WORK}/upstream.tar.gz" -C "${WORK}/${SRCDIR}" --strip-components=1

    # Read, not run: setup.py executes setuptools_scm and writes files when run.
    # One literal install_requires list, or this fails (moved to pyproject.toml,
    # computed at run time): then the pins need a look by hand either way.
    got=$(python3 -I - "${WORK}/${SRCDIR}/setup.py" <<'PY'
import ast, sys
with open(sys.argv[1]) as f:
    tree = ast.parse(f.read())
found = [kw.value for node in ast.walk(tree) if isinstance(node, ast.Call)
         for kw in node.keywords if kw.arg == "install_requires"]
if len(found) != 1:
    sys.exit("setup.py: %d install_requires= found, expected one" % len(found))
reqs = ast.literal_eval(found[0])
print(" ".join(sorted(r.replace(" ", "") for r in reqs)))
PY
    ) || { echo "could not read install_requires from ${TAG}'s setup.py (see above)" >&2; exit 1; }
    [ "$got" = "$REQUIRES" ] || {
        echo "${TAG} requires '${got}', the pins here were chosen for '${REQUIRES}':" >&2
        echo "check fedora/$TOOL/vendor-pins (and the recipes' requests dependency) against it, then update REQUIRES" >&2
        exit 1; }
    echo ":: install_requires unchanged: ${got}"

    # Each exclusion must still match: a rename upstream would otherwise ship the
    # file under its new name while this script reports success.
    for f in "${EXCLUDE[@]}"; do
        [ -f "${WORK}/${SRCDIR}/${f}" ] || {
            echo "excluded file not found in ${TAG}: ${f} (moved upstream? check before shipping)" >&2; exit 1; }
        rm -- "${WORK}/${SRCDIR}/${f}"
        echo ":: excluded ${f}"
    done

    # Deterministic, as in rust-vendor-tarball.sh: epoch = upstream's release date.
    PUBLISHED=$(gh api "repos/${UPSTREAM_REPO}/releases/tags/${TAG}" --jq .published_at)
    EPOCH=$(date -u -d "$PUBLISHED" +%s)
    ORIGIN="upstream's ${TAG}, sha256 ${UPSTREAM_SHA}"
fi

mkdir -p "${WORK}/${SRCDIR}/vendor"
for pin in "${PINS[@]}"; do
    spec=${pin%=*}; sha=${pin##*=}
    name=${spec%%==*}; ver=${spec##*==}
    url=$(curl -fsSL --retry 4 "https://pypi.org/pypi/${name}/${ver}/json" \
        | jq -r '.urls[] | select(.packagetype == "sdist") | .url')
    [ -n "$url" ] || { echo "no sdist on PyPI for ${name} ${ver}" >&2; exit 1; }
    out="${WORK}/${SRCDIR}/vendor/${url##*/}"
    curl -fsSL --retry 4 "$url" -o "$out"
    echo "${sha}  ${out}" | sha256sum -c --quiet - || {
        echo "sha256 mismatch for ${name} ${ver} -- PyPI served different bytes than pinned" >&2; exit 1; }
    echo ":: vendored ${url##*/}"
done

# The banned string, searched in every file we ship INCLUDING the vendored
# sdists' contents (zgrep reads the compressed tarballs).
if grep -rlI -- "$BANNED" "${WORK}/${SRCDIR}" \
   || zgrep -l -- "$BANNED" "${WORK}/${SRCDIR}"/vendor/*.tar.gz; then
    echo "'${BANNED}' still appears in the tree (listed above): excluded code moved?" >&2
    exit 1
fi

echo ":: packing ${TARBALL}"
echo ":: SOURCE_DATE_EPOCH=${EPOCH} (upstream release date of ${TAG})"
tar --sort=name --owner=0 --group=0 --numeric-owner \
    --mtime="@${EPOCH}" --format=gnu \
    -caf "${TARBALL}" -C "${WORK}" "${SRCDIR}"

# What is compared everywhere: the tar inside, not how xz packed it.
content_of() { xz -dc "$1" | sha256sum | cut -d' ' -f1; }
CONTENT=$(content_of "$TARBALL")

cat <<EOF

  tarball        ${TARBALL}
  size           $(du -h "${TARBALL}" | cut -f1)
  sha256         $(sha256sum "${TARBALL}" | cut -d' ' -f1)
  content        ${CONTENT}
  source tree    ${ORIGIN}
  excluded       ${EXCLUDE[*]}
  vendored       ${PINS[*]%%=*}

EOF

if [ -n "$TESTED" ] && [ "$CONTENT" != "$TESTED" ]; then
    echo "this tarball's content (${CONTENT}) is not the one that was built and tested (${TESTED}): not published" >&2
    exit 1
fi

if [ -z "$PUBLISH" ]; then
    echo "not published (pass --publish to upload it as a release asset)"
    exit 0
fi

RELTAG="${TOOL}-vendored-${VERSION}${SUFFIX}"
RAW="https://github.com/${PKG_REPO}/releases/download/${RELTAG}/${TARBALL}"
echo ":: publishing ${TARBALL} as a release asset on ${PKG_REPO} (tag ${RELTAG})"
NOTES="Build input, not a download for users. Upstream ${UPSTREAM_REPO} at ${TAG} without ${EXCLUDE[*]} (not freely licensed), plus pinned PyPI sdists of its dependencies, so COPR and OBS can build offline from byte-identical sources. Consumed by Source0 in fedora/${TOOL}/ and opensuse/${TOOL}/.

The sdists in vendor/ (name==version=sha256):

$(printf '    %s\n' "${PINS[@]}")

To rebuild and compare, save those lines to pins.txt and run
\`VENDOR_PINS=pins.txt scripts/python-vendor-tarball.sh ${TOOL} ${VERSION} --from-upstream\`.
\`xz -dc ${TARBALL} | sha256sum\` gives ${CONTENT}."
if gh release view "$RELTAG" --repo "$PKG_REPO" >/dev/null 2>&1; then
    assets=$(gh release view "$RELTAG" --repo "$PKG_REPO" --json assets --jq '.assets[].name')
    if command grep -qxF "$TARBALL" <<<"$assets"; then
        gh release download "$RELTAG" --repo "$PKG_REPO" --pattern "$TARBALL" --dir "${WORK}/published"
        have=$(content_of "${WORK}/published/${TARBALL}")
        [ "$have" = "$CONTENT" ] || {
            echo "${RELTAG} already carries a ${TARBALL} with other content (${have}, this one is ${CONTENT}). A published asset is never overwritten: if no commit on main ever named it (a run that failed after publishing), delete that release; else raise %global vendorrev in both specs" >&2
            exit 1; }
        echo ":: already published with this content, left as it is"
    else
        gh release upload "$RELTAG" "$TARBALL" --repo "$PKG_REPO"
    fi
else
    gh release create "$RELTAG" "$TARBALL" --repo "$PKG_REPO" \
        --title "${TOOL} ${VERSION} — vendored sources" --notes "$NOTES"
fi
echo ":: Source0 -> ${RAW}"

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
# lane compiles them natively into the package's private directory. Only Python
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
# Usage:
#   scripts/python-vendor-tarball.sh greaseweazle 1.23
#   scripts/python-vendor-tarball.sh greaseweazle 1.23 --publish
set -euo pipefail

TOOL=${1:?usage: python-vendor-tarball.sh <tool> <version> [--publish]}
VERSION=${2:?usage: python-vendor-tarball.sh <tool> <version> [--publish]}
PUBLISH=${3:-}

# Per tool:
#   EXCLUDE  files removed from upstream's tree (paths relative to its root)
#   BANNED   a string that must not appear anywhere in what we ship; it catches
#            the excluded code if upstream moves or copies it. The program's
#            name, not the author's: tools/clean.py credits Dunfield's ImageDisk
#            for an idea, which is no copied code.
#   PINS     name==version=sha256 of each PyPI sdist we vendor
#   REQUIRES upstream's install_requires in setup.py, sorted, exactly as the
#            PINS (and the recipes' requests) were chosen for. A release that
#            adds a dependency or raises a floor (bitarray>=4) stops here:
#            built with the old pins it would still pass, and break only
#            where the new code needs what the old version lacks.
case "$TOOL" in
    greaseweazle)
        UPSTREAM_REPO="keirf/greaseweazle"; TAG="v${VERSION}"
        EXCLUDE=(src/greaseweazle/optimised/td0_lzss.c)
        BANNED="TD02IMD"
        PINS=(
            "bitarray==3.12.5=b0383158d7cbbf5268b5a1eec299c86333e8b0bb0e71cc9be808a75702942f61"
            "crcmod==1.7=dc7051a0db5f2bd48665a990d3ec1cc305a466a77358ca4492826f41f283601e"
            "pyserial==3.5=3c77e014170dfffbd816e6ffc205e9842efb10be9f58ec16d3e8675b4925cddb"
        )
        REQUIRES="bitarray>=3 crcmod pyserial requests" ;;
    *) echo "unknown tool: $TOOL" >&2; exit 1 ;;
esac

PKG_REPO="gmipf/packaging-media-preservation"
WORK=$(mktemp -d)
trap 'rm -rf "$WORK"' EXIT

SRCDIR="${TOOL}-${VERSION}"
TARBALL="${TOOL}-${VERSION}-vendored.tar.xz"

echo ":: fetching ${UPSTREAM_REPO} @ ${TAG}"
curl -fsSL "https://github.com/${UPSTREAM_REPO}/archive/refs/tags/${TAG}.tar.gz" \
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
    echo "check PINS (and the recipes' requests dependency) against it, then update REQUIRES" >&2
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

mkdir -p "${WORK}/${SRCDIR}/vendor"
for pin in "${PINS[@]}"; do
    spec=${pin%=*}; sha=${pin##*=}
    name=${spec%%==*}; ver=${spec##*==}
    url=$(curl -fsSL "https://pypi.org/pypi/${name}/${ver}/json" \
        | jq -r '.urls[] | select(.packagetype == "sdist") | .url')
    [ -n "$url" ] || { echo "no sdist on PyPI for ${name} ${ver}" >&2; exit 1; }
    out="${WORK}/${SRCDIR}/vendor/${url##*/}"
    curl -fsSL "$url" -o "$out"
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
# Deterministic, as in rust-vendor-tarball.sh: epoch = upstream's release date.
PUBLISHED=$(gh api "repos/${UPSTREAM_REPO}/releases/tags/${TAG}" --jq .published_at)
EPOCH=$(date -u -d "$PUBLISHED" +%s)
echo ":: SOURCE_DATE_EPOCH=${EPOCH} (${PUBLISHED}, upstream release date of ${TAG})"
tar --sort=name --owner=0 --group=0 --numeric-owner \
    --mtime="@${EPOCH}" --format=gnu \
    -caf "${TARBALL}" -C "${WORK}" "${SRCDIR}"

cat <<EOF

  tarball        ${TARBALL}
  size           $(du -h "${TARBALL}" | cut -f1)
  sha256         $(sha256sum "${TARBALL}" | cut -d' ' -f1)
  upstream tag   ${TAG}  (${UPSTREAM_REPO})
  upstream sha256 ${UPSTREAM_SHA}
  excluded       ${EXCLUDE[*]}
  vendored       ${PINS[*]%%=*}

EOF

if [ "$PUBLISH" = "--publish" ]; then
    RELTAG="${TOOL}-vendored-${VERSION}"
    RAW="https://github.com/${PKG_REPO}/releases/download/${RELTAG}/${TARBALL}"
    echo ":: publishing ${TARBALL} as a release asset on ${PKG_REPO} (tag ${RELTAG})"
    if gh release view "$RELTAG" --repo "$PKG_REPO" >/dev/null 2>&1; then
        gh release upload "$RELTAG" "$TARBALL" --repo "$PKG_REPO" --clobber
    else
        gh release create "$RELTAG" "$TARBALL" --repo "$PKG_REPO" \
            --title "${TOOL} ${VERSION} — vendored sources" \
            --notes "Build input, not a download for users. Upstream ${UPSTREAM_REPO} at ${TAG} without ${EXCLUDE[*]} (not freely licensed), plus pinned PyPI sdists of its dependencies, so COPR and OBS can build offline from byte-identical sources. Consumed by Source0 in fedora/${TOOL}/ and opensuse/${TOOL}/. Rebuild and compare with: scripts/python-vendor-tarball.sh ${TOOL} ${VERSION}"
    fi
    echo ":: Source0 -> ${RAW}"
else
    echo "not published (pass --publish to upload it as a release asset)"
fi

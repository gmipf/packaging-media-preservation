#!/usr/bin/env bash
# Build the vendored source tarball for a Rust tool and (optionally) publish it
# as a release asset on the packaging repo (see the publish block at the bottom
# for why there, and not on a branch of the tool's fork as it used to be).
#
# WHY THIS EXISTS
# ---------------
# Rust needs every dependency crate present at build time, and none of our three
# build systems can fetch them:
#
#   * COPR's mock chroot has no network at all (enable_net does not help --
#     cargo/npm/pip all fail there),
#   * no OBS build root has network either,
#   * OBS source services can download a URL but cannot run cargo.
#
# So the crates have to be inside the source archive. Rather than solving that
# three times with three different mechanisms, we solve it once: this script
# produces ONE tarball -- upstream source + a pinned Cargo.lock + the vendored
# crates -- and both lanes consume the same file by URL. That also means
# COPR and OBS build from byte-identical sources, which is a property
# worth having on its own.
#
# The crates are filtered to the tool's Linux PLATFORMS with
# cargo-vendor-filterer, which drops the windows-* and apple crate trees we would
# otherwise ship and never compile (measured on redumper-gui 1.0.1, x86_64 only:
# 546 MB -> 178 MB unpacked, 37 MB -> 15 MB compressed).
#
# THE LOCKFILE
# ------------
# Through 1.0.1 Redumper-GUI committed no lockfile, so a plain `cargo build`
# re-resolved the dependency tree every time: "builds today" was no guarantee of
# "builds next month", and two builds of the same tag could differ. We generated
# one here and froze it inside the tarball.
#
# As of 1.0.2 upstream commits a Cargo.lock -- asked for in the packaging PR and
# granted, along with rust-version and license in Cargo.toml. So we now KEEP
# upstream's lockfile and only generate one when there is none. Either way the
# published tarball stays the artifact of record: every lane, and every rebuild,
# uses that exact tree.
#
# Needs network and a Rust toolchain; run it outside the command sandbox.
#
# Usage:
#   scripts/rust-vendor-tarball.sh redumper-gui 1.0.1
#   scripts/rust-vendor-tarball.sh redumper-gui 1.0.1 --publish
set -euo pipefail

TOOL=${1:?usage: rust-vendor-tarball.sh <tool> <version> [--publish]}
VERSION=${2:?usage: rust-vendor-tarball.sh <tool> <version> [--publish]}
PUBLISH=${3:-}

# Per tool:
#   CRATE      the root package's name in Cargo.lock -- the one entry whose own
#              version cargo may fix up (see THE LOCKFILE below). Not always the
#              packaging name.
#   PLATFORMS  the targets whose crates are vendored: every arch the package
#              builds for. redumper-gui keeps x86_64 only for now: its published
#              tarballs are x86_64-filtered (its aarch64 builds work from them
#              all the same), and changing that changes their bytes (TODO: both,
#              with the next release).
case "$TOOL" in
    redumper-gui)
        UPSTREAM_REPO="Deterous/Redumper-GUI"; TAG="v${VERSION}"
        CRATE="redumper-gui"
        PLATFORMS=(x86_64-unknown-linux-gnu) ;;
    ps3dec)
        # The crate is ps3decrs; the program it builds is ps3dec.
        UPSTREAM_REPO="Redrrx/ps3dec"; TAG="v${VERSION}"
        CRATE="ps3decrs"
        PLATFORMS=(x86_64-unknown-linux-gnu aarch64-unknown-linux-gnu) ;;
    *) echo "unknown tool: $TOOL" >&2; exit 1 ;;
esac

# Upstream may pin a toolchain in rust-toolchain.toml (ps3dec 3.0.0: 1.99.0).
# Under rustup, as on the GitHub runner, that file would choose the cargo that
# vendors here, and rustup may fetch it first. Vendoring does not depend on the
# toolchain -- the lockfile is upstream's, or resolved for the floor below -- so
# take the installed stable one. The file stays in the tarball: no build root has
# rustup, and the distribution cargo there does not read it.
export RUSTUP_TOOLCHAIN=stable

# The MSRV floor the lockfile must resolve for. DERIVED, never declared: it is the
# lowest rustc among the targets THIS TOOL ships to, and that list lives in
# scripts/rust-targets.tsv (one column per tool, read only through
# scripts/rust_targets.py). This was a hardcoded MSRV="1.92" sitting next to a
# comment explaining that it was the minimum of a table -- two spellings of one
# fact, with nothing checking they agreed.
#
# Why a floor is needed at all: cargo's resolver picks the newest
# semver-compatible crates, and several have raised their own MSRV since. Measured
# on redumper-gui 1.0.1 -- a lockfile generated under rustc 1.96 pulled in zip 8.6,
# time-core 0.1.9 and vello_* 0.0.9 (all wanting 1.88), and the build then died on
# an older toolchain. Declaring rust-version makes the MSRV-aware resolver
# (default under edition 2024 / resolver 3) hold the line.
#
# The floor is also not ours to lower at will: eframe/egui 0.35 is a DIRECT
# dependency pinned in upstream's Cargo.toml and requires 1.92 itself. No resolver
# goes below a direct dependency's own MSRV.
# Run as `python3 FILE`, so no bytecode is written: importing is what writes it.
READER="$(dirname "$0")/rust_targets.py"
MSRV=$(python3 "$READER" floor "$TOOL") || {
    echo "could not derive ${TOOL}'s MSRV floor (scripts/rust_targets.py, above)" >&2; exit 1; }
[[ "$MSRV" =~ ^[0-9]+\.[0-9]+$ ]] || {
    echo "could not derive an MSRV floor for ${TOOL} (got '${MSRV}')" >&2; exit 1; }
AT_FLOOR=$(python3 "$READER" set-by "$TOOL")
echo ":: MSRV floor ${MSRV} for ${TOOL}, set by: ${AT_FLOOR} (scripts/rust-targets.tsv)"

PKG_REPO="gmipf/packaging-media-preservation"
WORK=$(mktemp -d)
trap 'rm -rf "$WORK"' EXIT

SRCDIR="${TOOL}-${VERSION}"
TARBALL="${TOOL}-${VERSION}-vendored.tar.xz"

command -v cargo-vendor-filterer >/dev/null || {
    echo "cargo-vendor-filterer is missing (dnf install cargo-vendor-filterer)" >&2
    exit 1
}

echo ":: fetching ${UPSTREAM_REPO} @ ${TAG}"
curl -fsSL "https://github.com/${UPSTREAM_REPO}/archive/refs/tags/${TAG}.tar.gz" \
    -o "${WORK}/upstream.tar.gz"

# Record what we started from, so anyone can verify this tarball is upstream's
# tag plus vendored crates and nothing else.
UPSTREAM_SHA=$(sha256sum "${WORK}/upstream.tar.gz" | cut -d' ' -f1)

mkdir -p "${WORK}/${SRCDIR}"
tar xzf "${WORK}/upstream.tar.gz" -C "${WORK}/${SRCDIR}" --strip-components=1

pushd "${WORK}/${SRCDIR}" >/dev/null

# Give cargo's MSRV-aware resolver a floor to aim at. Upstream declares no
# rust-version, so without this it resolves to the newest semver-compatible
# crates and the tree stops building on our lowest target (see the MSRV comment
# above). Injected only if upstream has not declared one itself -- the day they
# do, theirs wins and this becomes a no-op.
if ! grep -q '^rust-version' Cargo.toml; then
    echo ":: injecting rust-version = \"${MSRV}\" (upstream declares none)"
    sed -i "0,/^edition *=/s//rust-version = \"${MSRV}\"\nedition =/" Cargo.toml
    grep -q '^rust-version' Cargo.toml || { echo "rust-version injection failed" >&2; exit 1; }
fi

# Upstream committed a Cargo.lock as of 1.0.2 -- one of the three things the
# packaging PR asked for, and granted (the others: rust-version and license in
# Cargo.toml). That lockfile IS the pin, and it is upstream's, which is strictly
# better than ours: regenerating it here would throw away the determinism we just
# gained and re-resolve against whatever cargo happens to be on this machine.
# So keep it when it exists, and verify it is actually in sync -- `--locked`
# fails rather than silently updating, which is the whole point.
# name/version of every locked package, one per line. CR is stripped because
# upstream's 1.0.2 lockfile is committed with CRLF endings and cargo rewrites it
# with LF -- compare that raw and EVERY line reads as changed, which is a
# spectacular way to hide the one line that really moved.
lockpairs() { tr -d '\r' < Cargo.lock | awk '/^name = /{n=$3} /^version = /{print n, $3}' | sort; }

if [ -f Cargo.lock ]; then
    # Upstream's lockfile is exactly the pin we want. But the 1.0.2 tag ships one
    # that still names the package itself as 1.0.1 -- generated before the version
    # bump and never regenerated. `--locked` therefore refuses outright, while
    # simply dropping it would let cargo re-resolve all dependencies against
    # whatever cargo happens to sit on this machine.
    #
    # So allow cargo its MINIMAL fixup, then prove that nothing but the root
    # package's own version moved. A dependency shifting here is a real finding
    # and must stop the run -- that is the whole value of upstream having a
    # lockfile at all.
    echo ":: upstream ships Cargo.lock -- keeping its pins, allowing only a self-version fixup"
    lockpairs > "${WORK}/lock.before"
    cargo metadata --format-version 1 >/dev/null
    lockpairs > "${WORK}/lock.after"
    MOVED=$(comm -3 "${WORK}/lock.before" "${WORK}/lock.after" | tr -d '\t ' | grep -v "^\"${CRATE}\"" || true)
    if [ -n "$MOVED" ]; then
        echo "cargo moved dependency pins, not just ${CRATE}'s own version:" >&2
        comm -3 "${WORK}/lock.before" "${WORK}/lock.after" >&2
        exit 1
    fi
    echo ":: verified -- only ${CRATE}'s own version entry changed, every dependency pin held"
else
    echo ":: no upstream Cargo.lock -- generating one (resolved for rustc ${MSRV})"
    cargo generate-lockfile
fi

echo ":: vendoring crates (filtered to ${PLATFORMS[*]})"
cargo vendor-filterer "${PLATFORMS[@]/#/--platform=}" vendor >/dev/null

mkdir -p .cargo
cat > .cargo/config.toml <<'EOF'
[source.crates-io]
replace-with = "vendored-sources"

[source.vendored-sources]
directory = "vendor"
EOF

popd >/dev/null

echo ":: packing ${TARBALL}"
# Deterministic: same inputs -> byte-identical tarball, so anyone can rebuild
# this file and compare checksums. Without the pinning below, tar stamps every
# entry with the assembly-time wall clock and each run produces a different
# sha256 -- which quietly guts the whole point of publishing the vendored tree
# (nobody, including us, could verify the artifact is upstream + crates and
# nothing else). Measured 2026-07-13: two consecutive runs differed.
# Epoch = upstream's tag, not "now"; same reasoning as scripts/deb/assemble.sh.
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

EOF

if [ "$PUBLISH" = "--publish" ]; then
    # Host the tarball as a RELEASE ASSET on the packaging repo itself.
    #
    # It used to live on an orphan `vendored` branch of our FORK of the tool. That
    # cost a cross-repo write credential (the built-in GITHUB_TOKEN reaches only
    # the repo its workflow runs in) and carried two quiet defects:
    #
    #   * raw.githubusercontent serves branch URLs through a ~5 minute CDN cache.
    #     Re-publishing the SAME version with different bytes therefore hands the
    #     build farms the OLD blob under the new file -- a silently wrong build,
    #     not an error. Exactly what a re-vendor of an already-shipped version does.
    #   * the branch grew ~15 MB per release forever; xz does not delta-compress.
    #
    # Release assets fix all three: the built-in token writes them in its own repo
    # (nothing to install, nothing to rotate, nothing that can expire), GitHub
    # documents no bandwidth limit on them, and they live OUTSIDE git, so this repo
    # stays a recipe and never becomes the payload.
    #
    # Safe here specifically, and this was measured rather than assumed: no
    # workflow in this repo triggers on `release`, and obs-trigger.yml's `push` is
    # scoped to branches:[main] -- a tag is not a branch. The 2026-07-13 incident,
    # where one tag made every package lacking get-current-version build as the
    # TAG's version, is closed: all eight pin their version from the spec now.
    # The lesson recorded then as "no GitHub releases" was broader than its
    # evidence; the real rule is "no untracked version inference".
    RELTAG="${TOOL}-vendored-${VERSION}"
    RAW="https://github.com/${PKG_REPO}/releases/download/${RELTAG}/${TARBALL}"
    echo ":: publishing ${TARBALL} as a release asset on ${PKG_REPO} (tag ${RELTAG})"
    if gh release view "$RELTAG" --repo "$PKG_REPO" >/dev/null 2>&1; then
        gh release upload "$RELTAG" "$TARBALL" --repo "$PKG_REPO" --clobber
    else
        gh release create "$RELTAG" "$TARBALL" --repo "$PKG_REPO" \
            --title "${TOOL} ${VERSION} — vendored crates" \
            --notes "Build input, not a download for users. Upstream ${UPSTREAM_REPO} at ${TAG} plus its vendored Cargo dependencies, so COPR and OBS can build offline from byte-identical sources. Consumed by Source0 in fedora/${TOOL}/ and opensuse/${TOOL}/. Rebuild and compare with: scripts/rust-vendor-tarball.sh ${TOOL} ${VERSION}"
    fi
    echo ":: Source0 -> ${RAW}"
else
    echo "not published (pass --publish to upload it as a release asset)"
fi

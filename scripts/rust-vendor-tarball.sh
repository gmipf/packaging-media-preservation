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
# THE FRONTEND
# ------------
# disc-xplorer is a Tauri app: the window shows a web frontend (React and
# TypeScript, built by Vite into dist/), and the Rust build embeds dist/ into the
# program. Building it takes npm and Node 20.19 or newer (Vite 7); no build root
# has the network npm needs, and Node on several targets is older (Ubuntu 22.04:
# 12). So dist/ is built HERE, from upstream's package-lock.json with no install
# scripts run, and goes into the tarball; node_modules does not. The Rust build on
# every lane then finds the same dist/ upstream's own release is built from.
#
# Needs network and a Rust toolchain (and Node for disc-xplorer); run it outside
# the command sandbox.
#
# THE FLOOR CHECK
# ---------------
# The published tree must build on the package's lowest target. Upstream's own
# rust-version is one input to that, but every crate the lockfile pins declares
# its own, so the question is asked of the build's dependency graph
# (scripts/cargo-msrv.py says why and what it cannot see). Before packing, this
# script fails when that graph needs a newer rustc than the floor. With --msrv
# it only answers the question -- the version the graph needs, alone on stdout,
# everything else on stderr -- so that a watcher can switch off the targets below
# it (scripts/msrv-disable.sh) before it vendors.
#
# Usage:
#   scripts/rust-vendor-tarball.sh redumper-gui 1.0.1
#   scripts/rust-vendor-tarball.sh redumper-gui 1.0.1 --publish
#   scripts/rust-vendor-tarball.sh redumper-gui 1.0.1 --msrv
set -euo pipefail

TOOL=${1:?usage: rust-vendor-tarball.sh <tool> <version> [--publish|--msrv]}
VERSION=${2:?usage: rust-vendor-tarball.sh <tool> <version> [--publish|--msrv]}
PUBLISH=${3:-}
case "$PUBLISH" in
    ""|--publish) ;;
    --msrv) exec 3>&1 1>&2 ;;  # the answer alone on stdout (fd 3), progress on stderr
    *) echo "usage: rust-vendor-tarball.sh <tool> <version> [--publish|--msrv]" >&2; exit 1 ;;
esac
# Absolute: the checks below run after a pushd into the source tree.
MSRV_CHECK="$(cd "$(dirname "$0")" && pwd)/cargo-msrv.py"

# Per tool:
#   CRATE      the root package's name in Cargo.lock -- the one entry whose own
#              version cargo may fix up (see THE LOCKFILE below). Not always the
#              packaging name.
#   PLATFORMS  the targets whose crates are vendored: every arch the package
#              builds for. redumper-gui keeps x86_64 only for now: its published
#              tarballs are x86_64-filtered (its aarch64 builds work from them
#              all the same), and changing that changes their bytes (TODO: both,
#              with the next release).
#   CARGODIR   where Cargo.toml sits inside upstream's tree; the vendored crates
#              and .cargo/config.toml go next to it.
#   FRONTEND   "npm": build dist/ before packing (see THE FRONTEND above).
#   FEATURES   the cargo features the specs build with; the filter and the stub
#              check below resolve the same dependency graph the build does.
#   DIRS       "versioned": vendor every crate into a <name>-<version> directory
#              (see THE STUB CHECK below). redumper-gui and ps3dec keep cargo's
#              default names, which their published tarballs were made with;
#              versioned names change those bytes (TODO: with their next release).
CARGODIR=.
FRONTEND=
FEATURES=()
DIRS=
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
    disc-xplorer)
        # The crate is tauri-app; the program the bundler would name disc-xplorer.
        UPSTREAM_REPO="whatever-industries/disc-xplorer"; TAG="v${VERSION}"
        CRATE="tauri-app"
        PLATFORMS=(x86_64-unknown-linux-gnu aarch64-unknown-linux-gnu)
        CARGODIR=src-tauri
        FRONTEND=npm
        FEATURES=(--features tauri/custom-protocol)
        DIRS=versioned ;;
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

[ "$PUBLISH" = --msrv ] || command -v cargo-vendor-filterer >/dev/null || {
    echo "cargo-vendor-filterer is missing (dnf install cargo-vendor-filterer)" >&2
    exit 1
}

echo ":: fetching ${UPSTREAM_REPO} @ ${TAG}"
curl -fsSL --retry 4 "https://github.com/${UPSTREAM_REPO}/archive/refs/tags/${TAG}.tar.gz" \
    -o "${WORK}/upstream.tar.gz"

# Record what we started from, so anyone can verify this tarball is upstream's
# tag plus vendored crates and nothing else.
UPSTREAM_SHA=$(sha256sum "${WORK}/upstream.tar.gz" | cut -d' ' -f1)

mkdir -p "${WORK}/${SRCDIR}"
tar xzf "${WORK}/upstream.tar.gz" -C "${WORK}/${SRCDIR}" --strip-components=1

pushd "${WORK}/${SRCDIR}/${CARGODIR}" >/dev/null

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

if [ "$PUBLISH" = --msrv ]; then
    # The same graph the floor check below reads from the vendored tree, asked
    # of the registry instead: nothing is vendored in this mode.
    for p in "${PLATFORMS[@]}"; do
        cargo metadata --locked --format-version 1 --filter-platform "$p" "${FEATURES[@]}" \
            > "${WORK}/graph-${p}.json"
    done
    python3 "$MSRV_CHECK" "${WORK}"/graph-*.json >&3
    exit 0
fi

echo ":: vendoring crates (filtered to ${PLATFORMS[*]})"
VENDOR_OPTS=("${FEATURES[@]}")
[ "$DIRS" != versioned ] || VENDOR_OPTS+=(--versioned-dirs)
cargo vendor-filterer "${PLATFORMS[@]/#/--platform=}" "${VENDOR_OPTS[@]}" vendor >/dev/null

mkdir -p .cargo
cat > .cargo/config.toml <<'EOF'
[source.crates-io]
replace-with = "vendored-sources"

[source.vendored-sources]
directory = "vendor"
EOF

# THE STUB CHECK
# --------------
# cargo-vendor-filterer does not drop the crates it judges unused on PLATFORMS:
# it replaces each with a stub (a manifest and an empty src/lib.rs), so the
# lockfile still resolves. 0.5.18 -- the newest release, and what the watchers
# install -- judges wrong when a crate is vendored in two versions and the build
# uses only the OLDER one: it keeps the unused newer version under the plain
# directory name and stubs the one the build needs. Measured on disc-xplorer
# 2.1.17: sha2 0.10.9 (a direct dependency), digest 0.10.7, block-buffer 0.10.4,
# crypto-common 0.1.7, darling, darling_core and darling_macro 0.23.0 and
# schemars_derive 0.8.22 came out empty, and the tarball built nowhere -- while
# two runs of this script produced it byte for byte, which proves determinism
# and nothing more. With --versioned-dirs every crate has a <name>-<version>
# directory, there is nothing to mix up, and the same tree has no stub on the
# build's graph.
#
# So ask the build's question: walk the dependency graph cargo resolves for each
# platform, with the build's features and out of the vendored tree alone, and
# fail if a crate on it has no source. CARGO_HOME is an empty directory, so a
# cargo that did not read the vendored tree fails here; with this machine's
# download cache it would have answered from there and found nothing wrong
# (measured: 0 stubs reported on the broken tree).
echo ":: checking that no crate the build needs was stubbed"
for p in "${PLATFORMS[@]}"; do
    CARGO_HOME="${WORK}/empty-cargo-home" cargo metadata --offline --locked \
        --format-version 1 --filter-platform "$p" "${FEATURES[@]}" > "${WORK}/metadata-${p}.json"
    python3 -I - "${WORK}/metadata-${p}.json" "${PWD}/vendor" "$p" <<'PY'
import json
import os
import sys

metadata, vendor, platform = sys.argv[1:]
meta = json.load(open(metadata))
packages = {p["id"]: p for p in meta["packages"]}
nodes = {n["id"]: n for n in meta["resolve"]["nodes"]}
needed, todo = set(), [meta["resolve"]["root"]]
while todo:
    pkg = todo.pop()
    if pkg not in needed:
        needed.add(pkg)
        todo.extend(d["pkg"] for d in nodes[pkg]["deps"])

LIB_KINDS = {"lib", "rlib", "dylib", "proc-macro"}
outside, stubs, crates = [], [], 0
for pkg in sorted(needed):
    p = packages[pkg]
    if p["source"] is None:  # the tool itself and its path crates
        continue
    crates += 1
    where = os.path.dirname(p["manifest_path"])
    if os.path.dirname(where) != vendor:
        outside.append(f'{p["name"]} {p["version"]} ({where})')
        continue
    libs = [t["src_path"] for t in p["targets"] if LIB_KINDS & set(t["kind"])]
    if any(os.path.getsize(src) == 0 for src in libs):
        stubs.append(f'{p["name"]} {p["version"]} ({os.path.basename(where)})')

if outside or not crates:
    print(f"{platform}: the check did not read the vendored tree:",
          *outside, sep="\n  ", file=sys.stderr)
    sys.exit(1)
if stubs:
    print(f"{platform}: the build needs these crates, but the vendored tree has only stubs:",
          *stubs, sep="\n  ", file=sys.stderr)
    sys.exit(1)
print(f":: {platform}: {crates} crates on the build's graph, none stubbed")
PY
done

# THE FLOOR CHECK (top of this file), on the graphs the stub check just read.
echo ":: checking the build's graph against ${TOOL}'s floor ${MSRV}"
rc=0
python3 "$MSRV_CHECK" --floor "$MSRV" "${WORK}"/metadata-*.json || rc=$?
case "$rc" in
    0) ;;
    1) echo "the build's graph needs a newer rustc than ${TOOL}'s floor ${MSRV} (above):" \
            "scripts/msrv-disable.sh ${TOOL} <that version> switches off the targets that cannot" \
            "build it -- the watchers do it first, with --msrv. Nothing was packed." >&2
       exit 1 ;;
    *) echo "could not measure the rustc the build's graph needs (cargo-msrv.py exit ${rc}," \
            "above). Nothing was packed." >&2
       exit 1 ;;
esac

popd >/dev/null

if [ "$FRONTEND" = npm ]; then
    # No install scripts: dependencies only unpack (esbuild's binary comes as an
    # optional package of its own). The cache stays in WORK, outside $HOME.
    echo ":: building the frontend (dist/) with Node $(node --version)"
    pushd "${WORK}/${SRCDIR}" >/dev/null
    [ ! -e dist ] || { echo "upstream's tree already has dist/ -- the layout moved" >&2; exit 1; }
    npm_config_cache="${WORK}/npm-cache" npm ci --ignore-scripts --no-audit --no-fund
    npm run build
    [ -s dist/index.html ] || { echo "npm run build wrote no dist/index.html" >&2; exit 1; }
    rm -rf node_modules
    popd >/dev/null
fi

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

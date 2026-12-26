#!/usr/bin/env bash
#
# build-tool.sh — manually trigger a single tool's COPR build, safely.
#
# Why this exists
# ---------------
# Our COPR builds use `update_release: false` (see .packit.yaml), so the
# published NEVRA is EXACTLY what the spec says — a clean, bare-N Release with
# no build suffix (e.g. redumper-724-2, mpf-3.7.1~<snap>-5). That keeps our
# version convention intact ([[rpm-version-convention]]).
#
# The price of a clean NEVRA: a manual rebuild whose spec NEVRA hasn't changed
# would republish the SAME NEVRA with a fresh checksum and break `dnf` clients
# ([[dnf-cache-rebuild]]). The GitHub watchers never hit this (they bump
# Version / reset Release on every real upstream change). MANUAL builds are the
# only gap — so this script is the one supported way to fire one by hand.
#
# What it guarantees
# ------------------
#  * Same-NEVRA is impossible: before triggering it compares the spec NEVRA
#    against the highest one COPR has built, failed builds included, and, if
#    ours wouldn't be strictly newer, AUTO-BUMPS the bare-N Release (e.g.
#    -5 -> -6) and commits that.
#  * Only the requested tool rebuilds: the build is routed through the per-tool
#    trigger branch build-<tool> (branch-scoping, [[packit-yaml-cross-trigger]]).
#
# Usage
# -----
#   scripts/build-tool.sh <tool>      (the usage line below lists them)
#
# Run it on a clean `main` (commit your spec edits first). It will, if needed,
# add a Release-bump commit, push main (which builds nothing by design), then
# recreate build-<tool> and force-push it to fire the build.

set -euo pipefail

OWNER=gmipf
PROJECT=media-preservation
API=https://copr.fedorainfracloud.org/api_3

TOOL=${1:-}
case "$TOOL" in
  redumper) PKG=redumper;          SPEC=fedora/redumper/redumper.spec;                  BR=build-redumper ;;
  mpf)      PKG=mpf;               SPEC=fedora/mpf/mpf.spec;                             BR=build-mpf ;;
  dic)      PKG=discimagecreator;  SPEC=fedora/discimagecreator/discimagecreator.spec;  BR=build-dic ;;
  aaru)     PKG=aaru;              SPEC=fedora/aaru/aaru.spec;                           BR=build-aaru ;;
  aaru-tui) PKG=aaru-tui;          SPEC=fedora/aaru-tui/aaru-tui.spec;                   BR=build-aaru-tui ;;
  aaru5)    PKG=aaru5;             SPEC=fedora/aaru5/aaru5.spec;                         BR=build-aaru5 ;;
  # Pinned redumper build + the GUI coupled to it. Note the branch names are
  # NOT prefixes of build-redumper in the regex sense — .packit.yaml anchors
  # every branch with ^...$, which is what keeps a push here from also firing
  # the rolling redumper job.
  redumper-rgui)  PKG=redumper-rgui;   SPEC=fedora/redumper-rgui/redumper-rgui.spec;             BR=build-redumper-rgui ;;
  redumper-mpf)  PKG=redumper-mpf;   SPEC=fedora/redumper-mpf/redumper-mpf.spec;             BR=build-redumper-mpf ;;
  redumper-gui) PKG=redumper-gui;  SPEC=fedora/redumper-gui/redumper-gui.spec;           BR=build-redumper-gui ;;
  dreamdump)    PKG=dreamdump;     SPEC=fedora/dreamdump/dreamdump.spec;                 BR=build-dreamdump ;;
  protectionscan) PKG=protectionscan; SPEC=fedora/protectionscan/protectionscan.spec;    BR=build-protectionscan ;;
  ciderpress2)  PKG=ciderpress2;   SPEC=fedora/ciderpress2/ciderpress2.spec;             BR=build-ciderpress2 ;;
  ps3dec)       PKG=ps3dec;        SPEC=fedora/ps3dec/ps3dec.spec;                       BR=build-ps3dec ;;
  greaseweazle) PKG=greaseweazle;  SPEC=fedora/greaseweazle/greaseweazle.spec;           BR=build-greaseweazle ;;
  redumper-dx)  PKG=redumper-dx;   SPEC=fedora/redumper-dx/redumper-dx.spec;             BR=build-redumper-dx ;;
  disc-xplorer) PKG=disc-xplorer;  SPEC=fedora/disc-xplorer/disc-xplorer.spec;           BR=build-disc-xplorer ;;
  *) echo "usage: $0 <redumper|mpf|dic|aaru|aaru-tui|aaru5|redumper-rgui|redumper-mpf|redumper-gui|dreamdump|protectionscan|ciderpress2|ps3dec|greaseweazle|redumper-dx|disc-xplorer>" >&2; exit 2 ;;
esac

ROOT=$(git rev-parse --show-toplevel)
cd "$ROOT"

if [ -n "$(git status --porcelain)" ]; then
  echo "error: working tree is dirty — commit or stash your changes first." >&2
  exit 1
fi

# --- spec NEVRA (clean, as it will be published) -----------------------------
SPEC_V=$(rpmspec -q --srpm --qf '%{version}\n' "$SPEC" | head -1)
SPEC_R_FULL=$(rpmspec -q --srpm --qf '%{release}\n' "$SPEC" | head -1)
SPEC_RBASE=${SPEC_R_FULL%%.*}   # bare-N, drop %{?dist} (.fcNN)

# --- highest NEVRA COPR has built, in ANY state ------------------------------
# Not only the latest success: a build that failed on one chroot has still
# published the others, so building its NEVRA again swaps packages under dnf's
# feet just the same. redumper 776-1 (2026-11-30) failed on rhel+epel-10-aarch64
# alone; measured against the latest success (775-1), this script would have
# rebuilt 776-1. A build whose SRPM was never made carries no version and
# published nothing. Any API error stops the script here (set -e).
COPR_VR=$(python3 - "$API" "ownername=$OWNER&projectname=$PROJECT&packagename=$PKG" <<'PY'
import functools, json, sys, urllib.error, urllib.request
import rpm
api, query = sys.argv[1:]
def get(path, extra):
    with urllib.request.urlopen(f"{api}/{path}?{query}&{extra}", timeout=60) as r:
        return json.load(r)
items = get("build/list", "limit=50&order=id&order_type=DESC")["items"]
try:
    package = get("package", "with_latest_succeeded_build=True")
except urllib.error.HTTPError as e:
    # A package COPR has never built does not exist there yet: the package
    # endpoint answers 404, build/list an empty list. That pair, and only that
    # pair, is the first build of a new package (protectionscan, 2026-12-14:
    # the 404 used to end the script). A 404 next to existing builds is not.
    if e.code != 404 or items:
        raise
    package = {}
items.append((package.get("builds") or {}).get("latest_succeeded") or {})
seen = {(b.get("source_package") or {}).get("version") for b in items} - {None, ""}
def cmp(a, b):
    (av, ar), (bv, br) = a.rsplit("-", 1), b.rsplit("-", 1)
    return rpm.labelCompare(("0", av, ar), ("0", bv, br))
print(max(seen, key=functools.cmp_to_key(cmp)) if seen else "")
PY
)

echo "spec : $SPEC_V-$SPEC_RBASE"
echo "copr : ${COPR_VR:-<none>}"

# --- decide: ok / bump:<N> / abort -------------------------------------------
if [ -z "$COPR_VR" ]; then
  ACTION=ok   # no prior build, nothing to collide with
else
  COPR_V=${COPR_VR%-*}
  COPR_R=${COPR_VR##*-}
  ACTION=$(python3 - "$SPEC_V" "$SPEC_RBASE" "$COPR_V" "$COPR_R" <<'PY'
import sys, rpm
_, sv, sr, cv, cr = sys.argv
cmp = rpm.labelCompare(("0", sv, sr), ("0", cv, cr))
if cmp > 0:
    print("ok")                         # spec already strictly newer
elif sv == cv:
    print("bump:%d" % (int(cr.split(".")[0]) + 1))   # same version, lift Release
else:
    print("abort")                      # spec version older — needs a human
PY
)
fi

case "$ACTION" in
  ok)
    echo "-> spec NEVRA is already newer than COPR; building as-is." ;;
  bump:*)
    N=${ACTION#bump:}
    echo "-> would collide with COPR; auto-bumping Release to $N."
    sed -i "s/^Release:.*/Release:        ${N}%{?dist}/" "$SPEC"
    git add "$SPEC"
    git commit -q -m "chore: bump $PKG Release to $N (keep clean NEVRA, supersede prior build)" \
        --trailer "Docs-unchanged: a rebuild of the same upstream version"
    SPEC_RBASE=$N ;;
  abort)
    echo "error: spec version ($SPEC_V) is older than COPR's ($COPR_V) — refusing." >&2
    echo "       bump the Version in $SPEC and re-run." >&2
    exit 1 ;;
esac

# --- canonical push (main builds nothing) ------------------------------------
git push origin "HEAD:main"

# --- trigger branch = main's tree + a distinct landing README (cosmetic), ----
#     force-pushed so ONLY this tool's COPR job fires.
# Built with plumbing (blob, a throwaway index, commit-tree), not checkout +
# commit. The trigger commit changes nothing in this repository's content, so
# the commit hooks have nothing to judge in it -- and they did judge it: since
# lint.sh runs texts-check.py, the pre-commit hook rejected the landing README
# (it names one package, not all of them), AFTER the bump above was already on
# main. A bump with no build is the lost trigger copr-reconcile has to heal, and
# the work tree stayed on trigger-build with the README staged. Found by Boot 4,
# replayed here against a local bare remote (2026-10-15). Plumbing runs no hook
# and never moves the work tree, so a failing step leaves it where it was.
BLOB=$(case "$TOOL" in
  redumper) printf '# build-redumper — redumper (Fedora/COPR trigger branch)\n\nAuto-managed **trigger branch** for the `redumper` package: a push here\nfires the redumper COPR build via Packit, nothing else rebuilds. Canonical\nsource is `main` (do not edit here). Packaging: `fedora/redumper/`.\n' ;;
  mpf)      printf '# build-mpf — MPF (Fedora/COPR trigger branch)\n\nAuto-managed **trigger branch** for the `mpf` package: a push here fires\nthe mpf COPR build via Packit, nothing else rebuilds. Canonical source is\n`main` (do not edit here). Packaging: `fedora/mpf/`.\n' ;;
  dic)      printf '# build-dic — DiscImageCreator (Fedora/COPR trigger branch)\n\nAuto-managed **trigger branch** for the `discimagecreator` package: a push\nhere fires its COPR build via Packit, nothing else rebuilds. Canonical\nsource is `main` (do not edit here). Packaging: `fedora/discimagecreator/`.\n' ;;
  aaru)     printf '# build-aaru — Aaru (Fedora/COPR trigger branch)\n\nAuto-managed **trigger branch** for the `aaru` package: a push here fires\nthe aaru COPR build via Packit, nothing else rebuilds. Canonical source is\n`main` (do not edit here). Packaging: `fedora/aaru/`.\n' ;;
  aaru5)    printf '# build-aaru5 — Aaru 5.x stable (Fedora/COPR trigger branch)\n\nAuto-managed **trigger branch** for the `aaru5` package: a push here fires\nthe aaru5 COPR build via Packit, nothing else rebuilds. Canonical source is\n`main` (do not edit here). Packaging: `fedora/aaru5/`.\n' ;;
  redumper-mpf)  printf '# build-redumper-mpf — redumper-mpf pin (Fedora/COPR trigger branch)\n\nAuto-managed **trigger branch** for the `redumper-mpf` pin: a push here fires\nthe redumper-mpf COPR build via Packit, nothing else rebuilds. Canonical\nsource is `main` (do not edit here). Packaging: `fedora/redumper-mpf/`.\n' ;;
  redumper-rgui) printf '# build-redumper-rgui — redumper-rgui pin (Fedora/COPR trigger branch)\n\nAuto-managed **trigger branch** for the `redumper-rgui` pin: a push here fires\nthe redumper-rgui COPR build via Packit, nothing else rebuilds. Canonical\nsource is `main` (do not edit here). Packaging: `fedora/redumper-rgui/`.\n' ;;
  redumper-gui)  printf '# build-redumper-gui — Redumper-GUI (Fedora/COPR trigger branch)\n\nAuto-managed **trigger branch** for the `redumper-gui` package: a push here\nfires the redumper-gui COPR build via Packit, nothing else rebuilds. Canonical\nsource is `main` (do not edit here). Packaging: `fedora/redumper-gui/`.\n' ;;
  *)        printf '# build-%s — %s (Fedora/COPR trigger branch)\n\nAuto-managed **trigger branch** for the `%s` package: a push here fires\nits COPR build via Packit, nothing else rebuilds. Canonical source is\n`main` (do not edit here). Packaging: `fedora/%s/`.\n' "$TOOL" "$PKG" "$PKG" "$PKG" ;;
esac | git hash-object -w --stdin)
IDX=$(git rev-parse --git-path trigger-index)
GIT_INDEX_FILE=$IDX git read-tree HEAD
GIT_INDEX_FILE=$IDX git update-index --cacheinfo "100644,$BLOB,README.md"
TREE=$(GIT_INDEX_FILE=$IDX git write-tree)
rm -f "$IDX"
TRIGGER=$(git commit-tree "$TREE" -p HEAD -m "trigger: $PKG build ($SPEC_V-$SPEC_RBASE)")
git push -f origin "$TRIGGER:refs/heads/$BR"

echo "done: $PKG $SPEC_V-$SPEC_RBASE -> $BR (COPR build triggered)."

#!/usr/bin/env bash
# msrv-disable.sh <package> <declared-msrv>
#
# Implements decision D2/(c) of 2026-07-19 for the COPR lane: when an upstream
# release raises the Rust floor above a target we ship to, that target is
# switched OFF for the new version and the last package built for it stays in the
# repository and keeps being delivered. The alternative -- letting it go red
# forever -- was rejected for a reason worth repeating: a permanently red build
# gets ignored exactly like a check that never goes red.
#
# WHY THIS EXISTS AT ALL (the earlier reasoning was measured, but not far enough).
# On 2026-07-20 this was deferred as "protects no artifact today", and for the OBS
# half that is true: Debian_12 and xUbuntu_22.04/24.04 carry no redumper-gui .deb
# at all -- measured, zero binaries. But the search space was larger than the
# measurement. epel-8/9/10 sat at rustc 1.92 then (1.97 since), EXACTLY the floor
# with zero headroom, and they carried six real packages
# (redumper-gui-1.0.2-1.el{8,9,10} on x86_64 and aarch64). Had upstream declared
# 1.93 then, all three would have fallen at once.
#
# THE SPLIT THAT MAKES THIS DOABLE: the COPR side of "switch a target off" is the
# `targets:` list in .packit.yaml, which is a plain git edit -- no token, no
# credential, nothing outside this repository. The OBS side is `build disable` in
# the package meta, which no OBS token can write. So the COPR half is automated
# here and the OBS half stays the declared exception it always was.
#
# Exit codes (the watcher branches on these):
#   0  floor holds, or nothing to do        -- no changes made
#  10  targets switched off                 -- changes made, commit them
#   2  bad usage / inventory unreadable / recipes could not be synced
#   3  cannot express the change             -- see the wildcard note below
#
# ⚰️ 11 IS RETIRED (2026-07-22) and must not come back with a new meaning. It said
# "COPR disabled AND obs rows fell, a human must click `build disable`", and the
# watcher failed the run on it. The measurement in
# proofs/obs-publish-retention-MEASURED-x86_64.md removed the human: an
# unresolvable package keeps its last published binary, so raising the floor in the
# recipes switches an OBS target off and fulfils D2/(c) on its own.
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TARGETS="$REPO/scripts/rust-targets.tsv"
PACKIT="$REPO/.packit.yaml"

PKG="${1:-}"
DECL="${2:-}"
if [ -z "$PKG" ] || [ -z "$DECL" ]; then
    echo "usage: $0 <package> <declared-msrv>   e.g. $0 redumper-gui 1.93" >&2
    exit 2
fi
# Refuse to guess. An unreadable inventory is not "nothing to disable".
for f in "$TARGETS" "$PACKIT"; do
    [ -r "$f" ] || { echo "ERROR: cannot read $f -- refusing to decide anything" >&2; exit 2; }
done

# `rc=0; ... || rc=$?` and NOT a bare call: `set -e` is on, so a bare heredoc call
# that exits 10 would kill the script before the next line ever runs. Same trap the
# watcher documents for its own `case`, one level down.
rc=0
python3 - "$PKG" "$DECL" "$TARGETS" "$PACKIT" "$REPO/scripts" <<'PY' || rc=$?
import re, sys, datetime

pkg, decl_s, targets_p, packit_p = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4]
sys.dont_write_bytecode = True  # importing must not litter scripts/__pycache__
sys.path.insert(0, sys.argv[5])
import rust_targets  # noqa: E402 -- the one reader of the inventory

def ver(s):
    return tuple(int(x) for x in s.strip().split(".")[:2])

if not re.fullmatch(r"\d+\.\d+(\.\d+)?", decl_s):
    print(f"ERROR: declared MSRV {decl_s!r} is not a version", file=sys.stderr)
    sys.exit(2)

# The floor and the rows are this PACKAGE's: one target can sit below one
# package's floor and above another's (Ubuntu 22.04: ps3dec ships, redumper-gui
# does not), so switching a target off is a per-package act as well.
try:
    table = rust_targets.Table(targets_p)
    ship = table.ship(pkg)
    fs = table.floor(pkg)
except rust_targets.TableError as e:
    print(f"ERROR: {e} -- refusing to derive a floor", file=sys.stderr)
    sys.exit(2)
rows = [{"row": r, "lane": r["lane"], "target": r["target"], "rustc": r["rustc"]} for r in table.rows]
ship = [x for x in rows if x["row"] in ship]

decl = ver(decl_s)
floor = ver(fs)
print(f"{pkg}: declared MSRV {decl_s}, derived floor {fs}")

if decl <= floor:
    print("floor holds -- every shipping target can still build this release")
    sys.exit(0)

falling = [r for r in ship if ver(r["rustc"]) < decl]
copr_fall = [r for r in falling if r["lane"] == "copr"]
obs_fall  = [r for r in falling if r["lane"] == "obs"]
for r in falling:
    print(f"  falls: {r['lane']}/{r['target']} (rustc {r['rustc']})")

# ---- this package's job in .packit.yaml, and the target lines it lists ----
# Located first and every edit bounded to it: the same target lines appear in
# every job, and editing the file globally would silently disable EPEL for every
# package here, the ones not built from Rust source included.
#
# Only when a COPR row falls at all. With one floor for everything, EPEL was
# always the lowest target, so every rise touched COPR. Per package it is not:
# ps3dec's floor is set by Ubuntu, a rise to 1.92 drops jammy and noble and
# leaves COPR alone, and "no target line to drop" is then the right answer, not
# a disagreement between inventory and packit config.
# The job and its target lines are read by rust_targets.packit_job, the same
# mapping msrv-sync.sh --check holds the column to.
ARCHES = rust_targets.ARCHES
family = rust_targets.copr_family
changed = False
if copr_fall:
    lines = open(packit_p, encoding="utf-8").read().split("\n")
    job = rust_targets.packit_job(lines, pkg)
    if job is None or not job[2]:
        print(f"ERROR: could not find the {pkg} job, or its targets: lines, in .packit.yaml", file=sys.stderr)
        sys.exit(2)
    listed = job[2]

    # ---- a NAMED chroot is removed by name ----
    # A job may list chroots instead of a wildcard: disc-xplorer names
    # epel-10-<arch>, because EL 8 and 9 cannot build it. Such a row is carried
    # by its own lines, so it falls alone and takes nothing else with it.
    def named(target):
        return [f"{target}-{a}" for a in ARCHES if f"{target}-{a}" in listed]

    drop = set()
    for r in copr_fall:
        drop.update(named(r["target"]))

    # ---- the rest is carried by a wildcard ----
    # .packit.yaml mostly does not list chroots one by one; it uses
    # `epel-all-<arch>` and `fedora-all-<arch>`. That is deliberate (COPR resolves
    # them at build time, which is how F44 appeared and F42 dropped out without us
    # touching anything), and it has a consequence: a wildcard can only be removed
    # WHOLE.
    fams = {}
    for r in copr_fall:
        if named(r["target"]):
            continue
        fam = family(r["target"])
        if fam is None:
            print(f"ERROR: no packit wildcard known for copr target {r['target']}", file=sys.stderr)
            sys.exit(3)
        fams.setdefault(fam, []).append(r)

    # A partial fall cannot be expressed by deleting a wildcard: dropping `epel-all`
    # when only epel-8 fell would also take epel-9 and epel-10, which still build.
    # Expressing it would mean expanding the wildcard into explicit chroots, and that
    # means knowing the full chroot list -- a network call and a second source of
    # truth. This case has never occurred (all three EPEL rows sit at the same rustc),
    # so it fails LOUDLY rather than doing something half-right and calling it done.
    for fam, members in fams.items():
        total = [r for r in ship if r["lane"] == "copr" and family(r["target"]) == fam
                 and not named(r["target"])]
        if len(members) != len(total):
            kept = [r["target"] for r in total if r not in members]
            print(f"ERROR: only part of the `{fam}` family falls below {decl_s}.", file=sys.stderr)
            print(f"       falling: {[r['target'] for r in members]}", file=sys.stderr)
            print(f"       still fine: {kept}", file=sys.stderr)
            print("       .packit.yaml carries a wildcard, so removing it would also drop", file=sys.stderr)
            print("       the targets that still build. Expand the wildcard into explicit", file=sys.stderr)
            print("       chroots by hand, then re-run. Refusing to guess.", file=sys.stderr)
            sys.exit(3)
        wild = [f"{fam}-{a}" for a in ARCHES if f"{fam}-{a}" in listed]
        if not wild:
            print(f"ERROR: {[r['target'] for r in members]} fall, but the {pkg} job names neither "
                  f"them nor `{fam}-<arch>` -- inventory and packit config disagree", file=sys.stderr)
            sys.exit(3)
        drop.update(wild)

    gone = {listed[t] for t in drop}
    open(packit_p, "w", encoding="utf-8").write("\n".join(l for i, l in enumerate(lines) if i not in gone))
    print(f"  .packit.yaml: removed {', '.join(sorted(drop))} from the {pkg} job")
    changed = True

# ---- 2. flip this package's cells ship -> out, in the same change ----
# Two statements of one fact drifting apart is what rust-targets.tsv exists to
# prevent, so the row moves in the same commit as the target it describes.
today = datetime.date.today().isoformat()
# OBS rows move too, as of 2026-07-22. They did not before, because switching an
# OBS target off was believed to need `build disable` -- a package meta write no
# token can do -- so the row was left for a human to flip after clicking. Measured
# since (proofs/obs-publish-retention-MEASURED-x86_64.md): once msrv-sync.sh raises
# the floor in the recipes, a below-floor target goes `unresolvable` BY ITSELF and
# keeps its last published binary. The row describes that reality, and the reality
# now arrives without anyone clicking, so the row moves in the same change.
for r in copr_fall + obs_fall:
    r["row"].set(pkg, "out")
    r["row"].set("note", f"{pkg}: MSRV rose to {decl_s} on {today}; last build kept in the repo (D2/c)")
    print(f"  rust-targets.tsv: {r['target']} {pkg} ship -> out")
table.write()
changed = True

if obs_fall:
    print("")
    print("OBS targets fell below the new floor as well:")
    for r in obs_fall:
        print(f"  {r['target']} (rustc {r['rustc']})")
    print("No package meta and no credential needed. Once the floor is written into")
    print("the recipes (next step), the resolver refuses these by itself: they go")
    print("`unresolvable` and KEEP their last published binary -- measured 2026-07-22,")
    print("proofs/obs-publish-retention-MEASURED-x86_64.md. That IS D2/(c).")
    print("`build disable` would only hide the status line; it is not what preserves")
    print("the artifact, which is what this script assumed until that measurement.")

sys.exit(10 if changed else 0)
PY

# The inventory row and the floor literal in the recipes are two halves of ONE
# fact. A caller that flipped rows without raising the literal would leave the
# recipes silently lagging -- the exact disease rust-targets.tsv exists to end,
# and the one this script had until today. So the sync happens HERE, in the same
# change, and does not depend on any caller remembering it.
#
# 🔴 And it is not optional decoration: without the raised literal there is no
# `unresolvable`. `BuildRequires: rust >= 1.92` admits every rustc from 1.92 up,
# so a target that cannot build the new code still passes the resolver, starts,
# and dies in the middle of cargo with a message about some crate.
if [ "$rc" = 10 ]; then
    src=0
    bash "$REPO/scripts/msrv-sync.sh" || src=$?
    case "$src" in
        0|10) : ;;
        *)  echo "ERROR: msrv-sync.sh exited $src -- the inventory was changed but the" >&2
            echo "       recipes were NOT. Do not commit this half-state." >&2
            exit 2 ;;
    esac
fi
exit "$rc"

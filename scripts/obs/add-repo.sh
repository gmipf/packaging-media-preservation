#!/usr/bin/env bash
# add-repo.sh <repo-name> <upstream-project> <upstream-repo> <rustc> [--via=<via>] [--apply]
#
#   scripts/obs/add-repo.sh xUbuntu_26.10 Ubuntu:26.10 universe-update 1.95
#
# Adds a distribution to the OBS project. Dry run unless --apply is given.
# --via says where that rustc comes from (rust-targets.tsv, column `via`):
# `default` (the default), `rustc-X.Y` for a versioned Ubuntu toolchain package,
# `<suite>-backports` for a backports suite.
#
# WHY THIS EXISTS. Adding a <repository> block writes the OBS PROJECT META, and no
# OBS token can do that (`osc token --operation` knows runservice / branch /
# release / rebuild / workflow, and there is no separate API password -- it is the
# same account). That is measured and it is not going to change, so this step keeps
# a human. Task #42 point 3, the one part that stays.
#
# 🔴 BUT THE HUMAN'S REAL PROBLEM WAS NEVER THE XML BLOCK. Measured 2026-07-22
# against the live project: the deb repositories are DISABLED at project level and
# ENABLED per package. Adding a new Ubuntu series is therefore
#
#     1 <repository> block  +  1 project-level <disable>  +  8 package metas
#
# and if you write the block and stop, you get a repository that exists, builds
# nothing, and looks exactly like OBS being slow. That is a silent failure with a
# nine-step recipe, which is the worst possible thing to leave to memory.
#
# ⭐ So the split is: the DECISION stays human (adopting a release is a judgement
# call), the MECHANICS do not. This script does the nine writes, derives which
# packages get an enable FROM THE FILESYSTEM rather than a list, and decides each
# Rust package from data instead of asking: one rust-targets.tsv column per
# package, each against that package's own floor.
#
# The rustc version (and where it comes from, --via) is an ARGUMENT and not
# looked up, on purpose: rust-targets.tsv says its numbers are measured in clean
# containers, not read off a distribution's website. Measure it, then pass it.
#
# Exit codes:
#   0  dry run printed, or --apply succeeded and verified
#   2  bad usage, unreadable inventory, upstream project/repository not found or
#      its meta unparseable, the repository already exists, or msrv-sync.sh
#      refused the recipes --
#      nothing written, neither here nor in OBS
#   3  applied, but the verification read-back disagreed -- look before retrying
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
PROJECT="${OBS_PROJECT:-home:gmipf:media-preservation}"
TARGETS="$REPO/scripts/rust-targets.tsv"

if [ "$#" -lt 4 ]; then
    sed -n '2,8p' "${BASH_SOURCE[0]}" | sed 's/^# \?//' >&2
    exit 2
fi
NAME="$1"; UP_PRJ="$2"; UP_REPO="$3"; RUSTC="$4"; shift 4
APPLY=""; VIA="default"
for arg in "$@"; do
    case "$arg" in
        --apply) APPLY="--apply" ;;
        --via=*) VIA="${arg#--via=}" ;;
        *) echo "unknown flag: $arg" >&2; exit 2 ;;
    esac
done
[[ "$RUSTC" =~ ^[0-9]+\.[0-9]+$ ]] || { echo "rustc must be MAJOR.MINOR, got '$RUSTC'" >&2; exit 2; }
[ -r "$TARGETS" ] || { echo "cannot read $TARGETS -- refusing to decide anything" >&2; exit 2; }

# --- does the upstream repository actually exist? ------------------------------
# An unverified path produces a repository that is permanently `broken`, which
# reads like our mistake somewhere else entirely. Ask OBS before writing.
if ! UP_META=$(osc meta prj "$UP_PRJ" 2>/dev/null); then
    echo "ERROR: OBS does not know a project '$UP_PRJ' (or the API is unreachable)." >&2
    echo "       Nothing was written." >&2
    exit 2
fi
# 🐛 NOT `printf "%s" "$UP_META" | grep -q ...`. Measured 2026-07-22, 5 runs out of
# 5: that pipeline returns **141** on a HIT. `grep -q` exits at the first match,
# printf still has ~74 KB of project meta to push into a 64 KB pipe, takes SIGPIPE,
# and `pipefail` promotes the hit to a failure. The script then refuses a
# repository that exists -- and does so while PRINTING it in the "it offers" list
# below, because sed reads its input to the end and does not race.
# ⭐ This exact trap is already documented in this repository (status.sh, the
# auto-tracking check) WITH an exemption: "the other six sites feed grep from a
# printf builtin, which writes in one go and does not race". That exemption was
# measured on short strings. At 74 KB it is simply false. An exemption needs its
# own boundary measured, or it quietly becomes the rule's loophole.
# The builtin match has no pipe, no second process and no exit code to promote.
if [[ "$UP_META" != *"<repository name=\"${UP_REPO}\""* ]]; then
    echo "ERROR: project '$UP_PRJ' has no repository '$UP_REPO'. It offers:" >&2
    printf '%s' "$UP_META" | sed -n 's/.*<repository name="\([^"]*\)".*/         \1/p' >&2
    exit 2
fi

OUR_META=$(osc meta prj "$PROJECT")

# The upstream meta goes in on fd 3, not in the environment: one environment
# string is capped at 128 KiB (MAX_ARG_STRLEN), and Ubuntu:26.10's meta measured
# 117 KB on 2026-12-16. Past the cap python3 would not even start (E2BIG).
APPLY="$APPLY" NAME="$NAME" UP_PRJ="$UP_PRJ" UP_REPO="$UP_REPO" RUSTC="$RUSTC" \
VIA="$VIA" PROJECT="$PROJECT" OUR_META="$OUR_META" \
python3 - "$REPO" "$TARGETS" 3<<<"$UP_META" <<'PY'
import datetime, os, re, subprocess, sys
import xml.etree.ElementTree as ET

repo, targets_p = sys.argv[1], sys.argv[2]
name    = os.environ["NAME"]
up_prj  = os.environ["UP_PRJ"]
up_repo = os.environ["UP_REPO"]
rustc   = os.environ["RUSTC"]
via     = os.environ["VIA"]
project = os.environ["PROJECT"]
meta    = os.environ["OUR_META"]
up_meta = os.fdopen(3, encoding="utf-8").read()
apply_  = os.environ["APPLY"] == "--apply"

sys.dont_write_bytecode = True  # importing must not litter scripts/__pycache__
sys.path.insert(0, os.path.join(repo, "scripts"))
import rust_targets  # noqa: E402 -- the one reader of the inventory
from rust_targets import vt  # noqa: E402

# Checked BEFORE anything is written, by the same rules the reader enforces on
# the table: a row this script cannot write back is a row it must not promise.
if not rust_targets.VIA.fullmatch(via):
    print(f"ERROR: --via={via} is not default, rustc-X.Y or <suite>-backports", file=sys.stderr)
    sys.exit(2)
if via.startswith("rustc-") and via != "rustc-" + rustc:
    print(f"ERROR: --via={via} but rustc {rustc}: one fact, two values", file=sys.stderr)
    sys.exit(2)
try:
    table = rust_targets.Table(targets_p)
    floors = {p: table.floor(p) for p in table.packages}
except rust_targets.TableError as e:
    print(f"ERROR: {e} -- refusing to decide anything", file=sys.stderr)
    sys.exit(2)


if f'<repository name="{name}"' in meta:
    print(f"ERROR: {project} already has a repository named {name}.", file=sys.stderr)
    print("       Nothing was written. Remove it first if you really mean to redo it.",
          file=sys.stderr)
    sys.exit(2)

# The inventory spells a Leap repository openSUSE_Leap_<version> while OBS calls
# it <version>: check-distro-lifecycle.sh finds our Leap targets by that word,
# and obs-health.py maps the spelling back (obs_repo()). A row written as the bare
# "16.1" would leave the lifecycle check red with the repository in place.
tsv_name = (f"openSUSE_Leap_{name}"
            if up_prj.startswith("openSUSE:Leap:") and re.fullmatch(r"\d+\.\d+", name) else name)

# --- 1. each Rust package's floor decides whether it ships there ----------------
# NOT "add it as ship and see": a new row marked ship with a LOWER rustc would drag
# that package's derived floor down, and msrv-sync.sh would then lower
# BuildRequires in its recipes -- silently shipping a package that cannot compile.
# The floor is a property of what upstream needs; a target either clears it or it
# does not. Per package: one target can clear ps3dec's floor and not
# redumper-gui's.
if any(r["lane"] == "obs" and r["target"] == tsv_name for r in table.rows):
    print(f"ERROR: {targets_p} already has a row for {tsv_name}. Nothing was written.",
          file=sys.stderr)
    sys.exit(2)
status = {p: "ship" if vt(rustc) >= vt(floors[p]) else "out" for p in table.packages}

# --- 2. is this a lane whose repositories are project-disabled? -----------------
# Derived, not assumed: look at the SIBLINGS from the same upstream family
# (Ubuntu:*, Debian:*, openSUSE:*) and copy how they are configured. That is the
# fact that bites -- deb repositories are disabled at project level and enabled per
# package, rpm ones are not -- and reading it off the live project means a change
# in that convention cannot silently invalidate this script.
family = up_prj.split(":")[0]


def shared(a, b):
    """How many leading :-components two OBS project names have in common."""
    n = 0
    for x, y in zip(a.split(":"), b.split(":")):
        if x != y:
            break
        n += 1
    return n


sibs = {}   # repository name -> (its block, closeness of its upstream to up_prj)
for block in re.findall(r"<repository name=\"[^\"]+\">.*?</repository>", meta, re.S):
    rn = re.search(r'name="([^"]+)"', block).group(1)
    paths = re.findall(r'<path project="([^"]+)"', block)
    if any(p.split(":")[0] == family for p in paths):
        sibs[rn] = (block, max(shared(p, up_prj) for p in paths))
sib_of_family = list(sibs)

disabled = set(re.findall(r'<build>.*?</build>', meta, re.S))
proj_disabled = set(re.findall(r'<disable repository="([^"]+)"/>', "".join(disabled)))
needs_project_disable = bool(sib_of_family) and all(s in proj_disabled for s in sib_of_family)

if not sib_of_family:
    print(f"NOTE: no existing repository points at {family}:* -- this is a new lane.")
    print("      Falling back to: no project-level disable, no per-package enables.")
    print("      Check that by hand before --apply if that is not what you expect.")

# --- 3. which packages get an <enable>? ----------------------------------------
# From the FILESYSTEM: every package with a debian/ recipe. A hand-written list is
# how two of four Rust-floor copies stayed unguarded for weeks; the same mistake
# here costs a package that silently never builds for the new series.
pkgs = sorted(
    d for d in os.listdir(os.path.join(repo, "fedora"))
    if os.path.isfile(os.path.join(repo, "ubuntu", d, "debian", "control"))
)
if needs_project_disable:
    # A package without a column is not built from Rust source: always enabled.
    enable_in = [p for p in pkgs if status.get(p, "ship") == "ship"]
    skipped = [p for p in pkgs if p not in enable_in]
else:
    enable_in, skipped = [], []

# Arches from the CLOSEST sibling, not the first one of the family: openSUSE's
# first is openSUSE_Tumbleweed_ARM (openSUSE:Factory:ARM, aarch64 only), and a
# Leap 16.1 copied from it would have lost x86_64. Closest = the longest shared
# :-prefix with the new upstream (openSUSE:Leap:16.0 for openSUSE:Leap:16.1);
# on a tie the first in the meta, as before.
closest = max(sib_of_family, key=lambda n: sibs[n][1]) if sib_of_family else None
arches = (re.findall(r"<arch>([^<]+)</arch>", sibs[closest][0]) if closest
          else ["x86_64", "aarch64"])

# --- does the upstream chain reach the main pocket's updates? -------------------
# Measured 2026-12-16 on the OBS mirrors: Ubuntu:22.04's universe-update chains
# to update AND universe, but from Ubuntu:24.04 on (24.04, 26.04, 26.10) it
# chains to universe -> standard only. A series built from that path alone sees
# updated universe packages next to main AS RELEASED. disc-xplorer on noble went
# unresolvable: libwebkit2gtk-4.1-dev 2.52.6 (universe-update) needs
# libwebkit2gtk-4.1-0 2.52.6 from main's update, and standard has 2.44.0. That
# shows up only once some -dev package moves ahead of its library, months after
# the series was added, and it reads like our recipe being wrong.
# So: when the chosen repository's chain inside the upstream project carries an
# update pocket but never reaches `update`, the block gets update too, in front,
# in the order Ubuntu:22.04's own universe-update lists the two.
try:
    up_chain = {r.get("name"): [p.get("repository") for p in r.findall("path")
                                if p.get("project") == up_prj]
                for r in ET.fromstring(up_meta).findall("repository")}
except ET.ParseError as e:
    print(f"ERROR: the meta of {up_prj} does not parse ({e}). Nothing was written.",
          file=sys.stderr)
    sys.exit(2)
reach, todo = set(), [up_repo]
while todo:
    n = todo.pop()
    if n not in reach:
        reach.add(n)
        todo.extend(up_chain.get(n, []))
add_update = ("update" in up_chain and "update" not in reach
              and any(n.endswith("-update") for n in reach))
paths = [(up_prj, "update")] * add_update + [(up_prj, up_repo)]

block = (f'  <repository name="{name}">\n'
         + "".join(f'    <path project="{p}" repository="{r}"/>\n' for p, r in paths)
         + "".join(f"    <arch>{a}</arch>\n" for a in arches)
         + "  </repository>\n")

arch_from = f"as {closest}" if closest else "no sibling: default"
print(f"repository   {name}  ->  {up_prj}/{up_repo}   arches: {', '.join(arches)}  ({arch_from})")
if add_update:
    print(f"             + {up_prj}/update in front: {up_repo}'s chain never reaches it")
for p in table.packages:
    print(f"rust floor   {p} {floors[p]} (derived) vs measured {rustc} ({via})  ->  `{status[p]}`")
print(f"project      {'add <disable> (this lane is per-package enabled)' if needs_project_disable else 'no project-level disable (rpm-style lane)'}")
if enable_in:
    print(f"packages     enable in {len(enable_in)}: {', '.join(enable_in)}")
if skipped:
    print(f"             NOT enabled: {', '.join(skipped)}  (below their Rust floor)")
print()

# --- 4. build the new metas ----------------------------------------------------
new_meta = meta.replace("</project>", block + "</project>")
assert new_meta != meta, "repository block insertion was a no-op"
if needs_project_disable:
    if "<build>" in new_meta:
        m2 = new_meta.replace("<build>", f'<build>\n    <disable repository="{name}"/>', 1)
    else:
        m2 = new_meta.replace("  <repository ",
                              f'  <build>\n    <disable repository="{name}"/>\n  </build>\n  <repository ', 1)
    assert m2 != new_meta, "project-level disable insertion was a no-op"
    new_meta = m2

# Fixed columns, then one status per package, in the header's order.
row = "\t".join(["obs", tsv_name, rustc, via, datetime.date.today().isoformat(),
                 "added with scripts/obs/add-repo.sh"] + [status[p] for p in table.packages])

if not apply_:
    print("--- project meta (dry run, nothing written) ---")
    print(new_meta)
    print("--- rust-targets.tsv row ---")
    print(row)
    if enable_in:
        print(f"--- and <enable repository=\"{name}\"/> in {len(enable_in)} package metas ---")
    print()
    print("Re-run with --apply to write this. Nothing has been changed.")
    sys.exit(0)


def osc_meta(kind, args, payload=None):
    cmd = ["osc", "meta", kind] + args
    if payload is not None:
        cmd += ["-F", "-"]
        return subprocess.run(cmd, input=payload, text=True, capture_output=True)
    return subprocess.run(cmd, text=True, capture_output=True)


# --- 5. the inventory row and the recipes, BEFORE anything in OBS -------------
# A shipping row with via rustc-X.Y adds a toolchain alternative to that
# package's debian/control, and msrv-sync.sh is what writes it. Same reasoning as
# in msrv-disable.sh: the row and the recipes are halves of one fact.
#
# Local first, OBS second: msrv-sync.sh refuses (exit 3) an alternative that a
# package's debian/rules would not put on PATH, and that has to stop this script
# while nothing has been written anywhere. The table is restored, msrv-sync wrote
# nothing, and OBS was never asked. The other way round left a repository enabled
# for a package whose recipe could not build there.
original = open(targets_p, encoding="utf-8").read()
lines = list(table.lines)
last = max(r.n for r in table.rows if r["lane"] == "obs")
lines.insert(last + 1, row)
open(targets_p, "w", encoding="utf-8").write("\n".join(lines))
try:
    rust_targets.Table(targets_p)  # what was written must read back
except rust_targets.TableError as e:
    open(targets_p, "w", encoding="utf-8").write(original)
    print(f"ERROR: the new row does not read back ({e}). Table restored, nothing written.",
          file=sys.stderr)
    sys.exit(2)
sync = subprocess.run(["bash", os.path.join(repo, "scripts", "msrv-sync.sh")])
if sync.returncode not in (0, 10):
    open(targets_p, "w", encoding="utf-8").write(original)
    print(f"ERROR: msrv-sync.sh exited {sync.returncode} (above). Table restored, nothing "
          "written, OBS untouched.", file=sys.stderr)
    sys.exit(2)
print(f"  rust-targets.tsv: row added ({', '.join(f'{p} {status[p]}' for p in table.packages)})")


def half_state():
    print("       rust-targets.tsv and the recipes ARE written: commit them only once OBS",
          file=sys.stderr)
    print("       has the repository too, or revert them with git.", file=sys.stderr)


r = osc_meta("prj", [project], new_meta)
if r.returncode != 0:
    print("ERROR: writing the project meta failed:", r.stderr.strip(), file=sys.stderr)
    half_state()
    sys.exit(3)
print(f"  project meta written ({name} added)")

for p in enable_in:
    cur = osc_meta("pkg", [project, p])
    if cur.returncode != 0:
        print(f"ERROR: cannot read package meta for {p}: {cur.stderr.strip()}", file=sys.stderr)
        half_state()
        sys.exit(3)
    src = cur.stdout
    if f'<enable repository="{name}"/>' in src:
        print(f"  {p}: already enabled")
        continue
    if "<build>" in src:
        out = src.replace("<build>", f'<build>\n    <enable repository="{name}"/>', 1)
    else:
        out = src.replace("</package>",
                          f'  <build>\n    <enable repository="{name}"/>\n  </build>\n</package>')
    assert out != src, f"{p}: enable insertion was a no-op"
    w = osc_meta("pkg", [project, p], out)
    if w.returncode != 0:
        print(f"ERROR: writing package meta for {p} failed: {w.stderr.strip()}", file=sys.stderr)
        half_state()
        sys.exit(3)
    print(f"  {p}: enabled")

# --- 6. read back. Writing is not the same as having written. ------------------
back = subprocess.run(["osc", "meta", "prj", project], text=True, capture_output=True).stdout
if f'<repository name="{name}"' not in back:
    print("ERROR: read-back does not show the repository. Look before retrying.", file=sys.stderr)
    sys.exit(3)
missing = []
for p in enable_in:
    m = subprocess.run(["osc", "meta", "pkg", project, p], text=True, capture_output=True).stdout
    if f'<enable repository="{name}"/>' not in m:
        missing.append(p)
if missing:
    print(f"ERROR: read-back shows no enable for: {', '.join(missing)}", file=sys.stderr)
    sys.exit(3)
print("  read-back ok")

# --- 7. what this script deliberately does NOT do ------------------------------
# Prose. Three documents name the supported series, and they drift INDEPENDENTLY;
# rewriting sentences automatically is a worse failure than leaving them. So they
# are CHECKED and reported, never edited.
print()
print("Still yours -- the series is named in prose in three places that drift apart:")
for rel in ("ubuntu/README.md", "opensuse/README.md"):
    path = os.path.join(repo, rel)
    try:
        hit = name in open(path, encoding="utf-8").read()
    except OSError:
        hit = False
    print(f"  {'ok  ' if hit else 'TODO'} {rel}")
print("  TODO OBS project description (osc meta prj -e) -- it lists the series too")
print("       and is the copy no check in this repository can see.")
PY

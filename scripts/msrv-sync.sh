#!/usr/bin/env bash
# msrv-sync.sh [--check]
#
# Writes each package's derived Rust floor into every recipe that DECLARES it.
#
# WHY THIS EXISTS. rust-targets.tsv was introduced to end "one fact, two places":
# a package's floor is the lowest rustc among the rows where its column says
# `ship`, and rust-vendor-tarball.sh DERIVES it instead of restating it. That fix stopped one file short. The number
# is also a literal in the recipes -- rpm cannot read a TSV, and neither can
# debian/control -- and NOTHING wrote those. msrv-disable.sh flips inventory rows
# and edits .packit.yaml; it never touched a recipe.
#
# 🔴 That gap is not cosmetic, and it is the reason "the resolver protects the
# artifact" was only half true. `BuildRequires: rust >= 1.92` says "anything from
# 1.92 up may build". If upstream needs 1.94 and the literal stays at 1.92, every
# target still SATISFIES it: the build starts and dies in the middle of cargo with
# a message about some crate. The clean `unresolvable` state -- the one that makes
# a below-floor target switch itself off, with no package meta and no credential
# -- only ever happens if this number is raised. This script raises it.
#
# ⭐ THE FILE LIST IS DISCOVERED, NEVER DECLARED. A hand-written list is exactly
# how the openSUSE spec and debian/control came to hold an unchecked copy while
# only the Fedora spec was guarded. Every file under the lane directories is
# searched for a DECLARATION of the floor; whatever is found is what gets written.
# A fourth copy added tomorrow is covered without editing this script.
#
# Exit codes:
#   0  every declaration already states the floor -- nothing written
#  10  at least one declaration was rewritten (caller must commit)
#   2  the inventory is unreadable, or NOT ONE declaration was found anywhere
#      (an empty search result is not "all clear" -- it is a broken search)
#   1  --check only: a declaration disagrees with the floor
#   3  a package's debian/control would name a versioned toolchain (cargo-X.Y)
#      that its debian/rules does not put on PATH -- a hand edit, which running
#      this script cannot fix; nothing is written
#   4  --check only: a package's packit job builds a COPR target its column
#      says `out`, misses one it says `ship`, or names a chroot the table has no
#      row for (see "the COPR half" below); this script never edits .packit.yaml
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TARGETS="$REPO/scripts/rust-targets.tsv"

MODE="${1:-}"
case "$MODE" in
    ""|--check) : ;;
    *) echo "usage: $0 [--check]" >&2; exit 2 ;;
esac

[ -r "$TARGETS" ] || { echo "ERROR: cannot read $TARGETS -- refusing to guess a floor" >&2; exit 2; }

python3 - "$REPO" "$TARGETS" "$MODE" <<'PY'
import os, re, shutil, subprocess, sys, tempfile

repo, targets_p, mode = sys.argv[1], sys.argv[2], sys.argv[3]
check_only = (mode == "--check")
sys.dont_write_bytecode = True  # importing must not litter scripts/__pycache__
sys.path.insert(0, os.path.join(repo, "scripts"))
import rust_targets  # noqa: E402 -- the one reader of the inventory

# ---- the one source of the numbers ----
# A floor PER PACKAGE (2026-12-15): ps3dec builds with rustc 1.91, which Ubuntu
# 22.04/24.04 carry as rustc-1.91, while redumper-gui needs 1.92. One floor for
# all would have rewritten ps3dec's 1.91 to redumper-gui's number on the next
# run -- silently switching jammy and noble off for a package that builds there.
try:
    table = rust_targets.Table(targets_p)
    floors = {p: table.floor(p) for p in table.packages}
    alts = {p: table.versioned(p) for p in table.packages}
except rust_targets.TableError as e:
    print(f"ERROR: {e}", file=sys.stderr)
    sys.exit(2)

# ---- the declarations we know how to write ----
# Anchored to DECLARATION syntax, so prose that merely mentions a version is not
# touched. Prose drifts too, but silently rewriting sentences is a different and
# much worse failure mode than leaving them to the doc checks in status.sh.
RPM = re.compile(r"^(BuildRequires:\s+rust\s*>=\s*)(\d+\.\d+)(\s*)$")
# deb:  cargo (>= 1.92),   /   rustc (>= 1.91) | rustc-1.91,
DEB = re.compile(r"^(\s*(cargo|rustc)\s*\(>=\s*)(\d+\.\d+)(\))(.*)$")
# A versioned toolchain alternative. It is DERIVED as well: a debian/control
# names exactly the rustc-X.Y its package builds with somewhere (the via
# column), no more and no fewer. A stale one below the floor would let apt pick
# a toolchain that cannot build the code -- the build would then die in the
# middle of cargo instead of going `unresolvable`.
ALT = re.compile(r"\s*\|\s*(?:cargo|rustc)-\d+\.\d+")

LANES = ("fedora", "opensuse", "ubuntu")
SKIP_SUFFIX = (".tar.gz", ".tar.xz", ".zip", ".png", ".gz")

hits = {p: 0 for p in table.packages}
changed, disagree, unknown = [], [], []
pending = {}  # path -> new lines; written only once every check below has passed

for lane in LANES:
    root = os.path.join(repo, lane)
    if not os.path.isdir(root):
        continue
    for dirpath, _dirnames, filenames in os.walk(root):
        # <lane>/<package>/... -- the package a declaration belongs to is its path
        pkg = os.path.relpath(dirpath, root).split(os.sep)[0]
        for fn in sorted(filenames):
            if fn.endswith(SKIP_SUFFIX):
                continue
            path = os.path.join(dirpath, fn)
            try:
                src = open(path, encoding="utf-8").read()
            except (UnicodeDecodeError, OSError):
                continue
            rel = os.path.relpath(path, repo)
            lines = src.split("\n")
            touched = False
            for i, line in enumerate(lines):
                m = RPM.match(line)
                if m:
                    got, tail = m.group(2), None
                else:
                    m = DEB.match(line)
                    if not m:
                        continue
                    got, tail = m.group(3), m.group(5)
                if pkg not in floors:
                    unknown.append(f"{rel}:{i+1}")
                    continue
                hits[pkg] += 1
                floor = floors[pkg]
                if tail is None:
                    new = m.group(1) + floor + m.group(3)
                else:
                    want = "".join(f" | {m.group(2)}-{v}" for v in alts[pkg])
                    have = "".join(ALT.findall(tail))
                    new = m.group(1) + floor + m.group(4) + want + ALT.sub("", tail)
                    if have.replace(" ", "") != want.replace(" ", ""):
                        disagree.append((rel, i + 1, f"names alternatives [{have.strip(' |')}], "
                                                     f"{pkg} builds with [{want.strip(' |')}]"))
                if got != floor:
                    disagree.append((rel, i + 1, f"declares {got}, floor for {pkg} is {floor}"))
                if new != line and not check_only:
                    lines[i] = new
                    touched = True
                    changed.append((rel, i + 1, line.strip(), new.strip()))
            if touched:
                pending[path] = lines

# A declaration under a directory the table has no column for has no floor to
# compare against. Guessing one -- redumper-gui's, say -- is the exact bug the
# per-package floor exists to end.
if unknown:
    print("ERROR: a Rust floor is declared by a package rust-targets.tsv has no column for:",
          file=sys.stderr)
    for u in unknown:
        print(f"       {u}", file=sys.stderr)
    sys.exit(2)

# An empty result looks exactly like "nothing to do". It is not: it means the
# search is broken, and a broken search here silently stops raising the floor.
# Per package: a column whose recipes declare nothing is a column nothing obeys.
empty = [p for p, n in hits.items() if n == 0]
if empty:
    print(f"ERROR: not one Rust floor declaration found for {', '.join(empty)} under "
          + "/, ".join(LANES) + "/.", file=sys.stderr)
    print("       Either the recipes stopped declaring it or the patterns rotted.",
          file=sys.stderr)
    sys.exit(2)

# ---- the PATH guard a versioned alternative needs ----
# A versioned toolchain (Ubuntu's rustc-X.Y / cargo-X.Y) installs to
# /usr/lib/rust-X.Y/bin and is NOT on PATH under the plain names. So the
# alternatives written above are only half of it: where apt picks cargo-1.91,
# the build calls `cargo` and gets none at all, or the default one below the
# floor. debian/rules has to put the installed one first on PATH, and this
# script cannot write that -- it can only refuse to write alternatives a
# package's rules would not use.
#
# Asked of the rules file's BEHAVIOUR, not its spelling: make evaluates it
# against fake toolchain trees (its /usr/lib/rust- path pointed at a scratch
# directory) and prints the PATH a recipe would get. Exactly one toolchain must
# come first; none must leave PATH as it was (an unconditional prefix leaves an
# empty entry, which is the current directory); two must stop the build rather
# than depend on glob order.
def guard_problems(rules_p, versions):
    if not os.path.isfile(rules_p):
        return ["does not exist"]
    text = open(rules_p, encoding="utf-8").read()
    if "/usr/lib/rust-" not in text:
        return ["never looks in /usr/lib/rust-X.Y/bin"]
    make = shutil.which("make")
    if make is None:
        print("ERROR: make is not installed -- cannot evaluate debian/rules", file=sys.stderr)
        sys.exit(2)
    base = "/usr/bin:/bin"
    with tempfile.TemporaryDirectory() as tmp:
        def path_with(installed):
            d = tempfile.mkdtemp(dir=tmp)
            for v in installed:
                os.makedirs(os.path.join(d, "lib", f"rust-{v}", "bin"))
            rules = os.path.join(d, "rules")
            open(rules, "w", encoding="utf-8").write(text.replace("/usr/lib/rust-", d + "/lib/rust-"))
            r = subprocess.run([make, "-s", "--no-print-directory", "-f", rules,
                                "--eval", 'msrv-sync-path: ; @printf "%s\\n" "$$PATH"', "msrv-sync-path"],
                               cwd=d, env={"PATH": base, "LC_ALL": "C"}, capture_output=True, text=True,
                               stdin=subprocess.DEVNULL, timeout=60, check=False)
            got = r.stdout.strip().split("\n")[-1] if r.returncode == 0 else None
            return got, d, r.stderr.strip().split("\n")[-1]
        out = []
        got, _, err = path_with([])
        if got != base:
            out.append(f"changes PATH with no versioned toolchain installed: {got!r}"
                       if got is not None else f"fails with no versioned toolchain installed: {err}")
        for v in versions:
            got, d, err = path_with([v])
            want = os.path.join(d, "lib", f"rust-{v}", "bin")
            if got is None or got.split(":")[0] != want:
                out.append(f"does not put /usr/lib/rust-{v}/bin first on PATH when rustc-{v} is installed"
                           + (f" ({err})" if got is None else ""))
        if path_with([versions[0], "1.999"])[0] is not None:
            out.append("builds with two versioned toolchains installed instead of stopping")
        return out


guards = []
for p in table.packages:
    if alts[p]:
        rel = os.path.join("ubuntu", p, "debian", "rules")
        guards += [(rel, f"{what}, but {p}'s debian/control names "
                         + ", ".join(f"cargo-{v}" for v in alts[p])) for what in
                   guard_problems(os.path.join(repo, rel), alts[p])]

# ---- the COPR half of the column ----
# A copr cell is obeyed by a .packit.yaml target line, not by a recipe. While
# every job listed `epel-all-<arch>` the two could only drift together, through
# msrv-disable.sh. disc-xplorer NAMES epel-10-<arch> (EL 8 and 9 lack its
# libraries): a second statement of its column, and one a hand edit can move
# alone -- a row flipped to out kept building, a named chroot without a row was
# one msrv-disable could never switch off. Compared here, in --check only: the
# write mode is what msrv-disable.sh and add-repo.sh call after their own edits,
# and a disagreement is not something this script could write away.
packit = []
if check_only:
    try:
        packit = rust_targets.packit_disagreements(table, os.path.join(repo, ".packit.yaml"))
    except rust_targets.TableError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        sys.exit(2)

summary = ", ".join(f"{p} {floors[p]}" for p in table.packages)
print(f"derived floors {summary} (lowest rustc among each package's ship rows); "
      f"{sum(hits.values())} declaration(s) inspected")

if check_only:
    for rel, ln, what in disagree:
        print(f"  DRIFT {rel}:{ln} {what}")
    for rel, what in guards:
        print(f"  GUARD {rel}: {what}")
    for what in packit:
        print(f"  PACKIT .packit.yaml: {what}")
    if guards:
        sys.exit(3)
    if packit:
        sys.exit(4)
    if disagree:
        sys.exit(1)
    print("  all declarations state their package's floor, and every packit job builds exactly its column's copr rows")
    sys.exit(0)

if guards:
    for rel, what in guards:
        print(f"  GUARD {rel}: {what}", file=sys.stderr)
    print("ERROR: nothing written -- add the guard to debian/rules first (GUARD in scripts/test-msrv.py is one)",
          file=sys.stderr)
    sys.exit(3)

# Written only now: an exit 2 above must leave the tree as it found it, not
# half-rewritten for the packages that happened to be walked first.
for path, lines in pending.items():
    open(path, "w", encoding="utf-8").write("\n".join(lines))
if changed:
    for rel, ln, old, new in changed:
        print(f"  {rel}:{ln}  {old}  ->  {new}")
    sys.exit(10)

print("  all declarations already state their package's floor -- nothing written")
sys.exit(0)
PY

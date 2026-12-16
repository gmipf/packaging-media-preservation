#!/usr/bin/env python3
"""rust_targets.py -- the ONE reader of scripts/rust-targets.tsv.

    rust_targets.py floor <pkg>      the derived Rust floor of <pkg> (MAJOR.MINOR)
    rust_targets.py set-by <pkg>     the targets sitting exactly at that floor
    rust_targets.py packages         the Rust packages the table has a column for

It also holds the one mapping from a .packit.yaml target line to table rows
(packit_job, copr_family, packit_disagreements), shared by msrv-disable.sh and
msrv-sync.sh --check.

Every consumer used to carry its own copy of "skip comments, split on tabs,
column 4 is the status": six of them, in awk, in Python heredocs and in a
workflow. That was fine while there was one Rust package. With a second one the
status became a property of (target, package) -- jammy ships ps3dec and not
redumper-gui -- and six parsers would have had to learn that six times.

The table is read by its HEADER, not by position, and everything that does not
look exactly as expected is an error (exit 2), never a guess: an unreadable
inventory is not "nothing ships".
"""
import os
import re
import sys

DEFAULT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "rust-targets.tsv")
FIXED = ["lane", "target", "rustc", "via", "measured", "note"]
LANES = {"copr", "obs"}
STATUSES = {"ship", "out"}
# default            the target's own default toolchain
# rustc-X.Y          a versioned toolchain package the debian/ recipe must name
#                    as an alternative (Ubuntu), so it MUST equal the rustc column
# <suite>-backports  a backports suite that is part of the OBS repository path
VIA = re.compile(r"default|rustc-\d+\.\d+|[a-z]+-backports")


class TableError(Exception):
    pass


def vt(s):
    return tuple(int(x) for x in s.split("."))


class Row:
    def __init__(self, n, fields, header):
        self.n = n                      # line index in Table.lines
        self.fields = fields
        self.col = {h: i for i, h in enumerate(header)}

    def __getitem__(self, name):
        return self.fields[self.col[name]]

    def set(self, name, value):
        self.fields[self.col[name]] = value


class Table:
    def __init__(self, path=DEFAULT):
        self.path = path
        try:
            with open(path, encoding="utf-8") as fh:
                self.lines = fh.read().split("\n")
        except OSError as e:
            raise TableError(f"cannot read {path}: {e}") from e
        self.header = None
        self.rows = []
        for n, line in enumerate(self.lines):
            if line.startswith("# lane\t"):
                if self.header is not None:
                    raise TableError(f"{path}:{n + 1}: a second header line")
                self.header = line[2:].split("\t")
                continue
            if line.startswith("#") or not line.strip():
                continue
            if self.header is None:
                raise TableError(f"{path}:{n + 1}: data before the '# lane<TAB>...' header")
            f = line.split("\t")
            if len(f) != len(self.header):
                raise TableError(f"{path}:{n + 1}: {len(f)} fields, the header has {len(self.header)}")
            self.rows.append(Row(n, f, self.header))
        if self.header is None:
            raise TableError(f"{path}: no '# lane<TAB>target<TAB>...' header line")
        if self.header[:len(FIXED)] != FIXED:
            raise TableError(f"{path}: header must start with {FIXED}, got {self.header[:len(FIXED)]}")
        self.packages = self.header[len(FIXED):]
        if not self.packages:
            raise TableError(f"{path}: no package column after {FIXED}")
        if len(set(self.packages)) != len(self.packages):
            raise TableError(f"{path}: a package column appears twice")
        if not self.rows:
            raise TableError(f"{path}: no rows")
        seen = set()
        for r in self.rows:
            where = f"{path}:{r.n + 1} ({r['target']})"
            if r["lane"] not in LANES:
                raise TableError(f"{where}: lane {r['lane']!r} is not one of {sorted(LANES)}")
            if (r["lane"], r["target"]) in seen:
                raise TableError(f"{where}: target listed twice")
            seen.add((r["lane"], r["target"]))
            if not re.fullmatch(r"\d+\.\d+", r["rustc"]):
                raise TableError(f"{where}: rustc {r['rustc']!r} is not MAJOR.MINOR")
            if not VIA.fullmatch(r["via"]):
                raise TableError(f"{where}: via {r['via']!r} is not default, rustc-X.Y or <suite>-backports")
            if r["via"].startswith("rustc-") and r["via"] != "rustc-" + r["rustc"]:
                raise TableError(f"{where}: via {r['via']} but rustc {r['rustc']}: one fact, two values")
            for p in self.packages:
                if r[p] not in STATUSES:
                    raise TableError(f"{where}: {p} is {r[p]!r}, not ship or out")

    def _known(self, pkg):
        if pkg not in self.packages:
            raise TableError(f"{self.path}: no column for {pkg!r} (columns: {', '.join(self.packages)})")

    def ship(self, pkg):
        self._known(pkg)
        return [r for r in self.rows if r[pkg] == "ship"]

    def floor(self, pkg):
        """The lowest rustc among the targets <pkg> ships to."""
        rows = self.ship(pkg)
        if not rows:
            raise TableError(f"{self.path}: {pkg} ships nowhere -- there is no floor to derive")
        return min((r["rustc"] for r in rows), key=vt)

    def set_by(self, pkg):
        f = self.floor(pkg)
        return [r["target"] for r in self.ship(pkg) if r["rustc"] == f]

    def versioned(self, pkg):
        """X.Y of every versioned toolchain package <pkg> builds with somewhere:
        the alternatives its debian/control has to name."""
        return sorted({r["rustc"] for r in self.ship(pkg) if r["via"].startswith("rustc-")}, key=vt)

    def write(self):
        for r in self.rows:
            self.lines[r.n] = "\t".join(r.fields)
        with open(self.path, "w", encoding="utf-8") as fh:
            fh.write("\n".join(self.lines))


# ---- the COPR half of a column: the targets: list of the package's packit job ----
# A `copr` cell says where a package ships; .packit.yaml says what COPR builds.
# Both scripts that touch the two (msrv-disable.sh edits, msrv-sync.sh --check
# compares) map a target line to table rows through these, so the mapping exists
# once.
ARCHES = ("x86_64", "aarch64")


def copr_family(target):
    """The packit wildcard (`<family>-<arch>`) a copr row of the table falls under."""
    if target.startswith("epel-"):
        return "epel-all"
    if target.startswith("fedora"):
        return "fedora-all"
    return None


def packit_job(lines, pkg):
    """(start, end, {target line: index}) of the job that builds <pkg>, or None.

    Only the block-style list under `targets:` counts. A flow-style list
    (`targets: [a, b]`) yields no lines, and the callers treat a job without
    target lines as an error, never as "builds nowhere"."""
    start = next((i for i, l in enumerate(lines)
                  if re.match(r"\s*packages:\s*\[" + re.escape(pkg) + r"\]\s*$", l)), None)
    if start is None:
        return None
    end = next((i for i in range(start + 1, len(lines)) if re.match(r"\s*-\s*job:", lines[i])), len(lines))
    listed, inside = {}, False
    for i in range(start + 1, end):
        if re.match(r"\s*targets:\s*$", lines[i]):
            inside = True
            continue
        m = re.match(r"\s*-\s*([a-z0-9._+-]+)\s*$", lines[i])
        if inside and m:
            listed[m.group(1)] = i
        elif inside and lines[i].strip() and not lines[i].lstrip().startswith("#"):
            inside = False
    return start, end, listed


def packit_disagreements(table, packit_path):
    """Every way the packit jobs of the table's packages disagree with their copr cells.

    ship  every arch the job builds on covers the row, by a wildcard or by name
    out   no line covers the row
    and every target line maps to a row, and to each (row, arch) only once: a
    row both named and under a wildcard would lose only one of the two when
    msrv-disable switches it off."""
    try:
        lines = open(packit_path, encoding="utf-8").read().split("\n")
    except OSError as e:
        raise TableError(f"cannot read {packit_path}: {e}") from e
    copr = [r for r in table.rows if r["lane"] == "copr"]
    out = []
    for pkg in table.packages:
        job = packit_job(lines, pkg)
        ships = [r for r in copr if r[pkg] == "ship"]
        if job is None or not job[2]:
            if ships:
                out.append(f"{pkg} ships to {', '.join('copr/' + r['target'] for r in ships)}, but "
                           + ("no job has `packages: [" + pkg + "]`" if job is None
                              else "its job lists no target lines under `targets:`"))
            continue
        cover = {}
        for t in job[2]:
            arch = next((a for a in ARCHES if t.endswith("-" + a)), None)
            if arch is None:
                out.append(f"{pkg}: target {t} is on an architecture this check does not know ({', '.join(ARCHES)})")
                continue
            name = t[:-len(arch) - 1]
            rows = ([r for r in copr if copr_family(r["target"]) == name] if name.endswith("-all")
                    else [r for r in copr if r["target"] == name])
            if not rows:
                out.append(f"{pkg}: target {t} has no copr row in rust-targets.tsv")
            for r in rows:
                cover.setdefault((r["target"], arch), []).append(t)
        arches = sorted({a for t in job[2] for a in ARCHES if t.endswith("-" + a)})
        for r in copr:
            got = [a for a in arches if (r["target"], a) in cover]
            if r[pkg] == "ship" and got != arches:
                out.append(f"{pkg} ships to copr/{r['target']}, but its job builds it on "
                           f"{', '.join(got) or 'no arch'} (job arches: {', '.join(arches)})")
            if r[pkg] == "out" and got:
                by = sorted({t for a in got for t in cover[(r["target"], a)]})
                out.append(f"{pkg} is out on copr/{r['target']}, but {', '.join(by)} still build it")
            for a in got:
                if len(cover[(r["target"], a)]) > 1:
                    out.append(f"{pkg}: copr/{r['target']} on {a} is built by "
                               f"{' and '.join(cover[(r['target'], a)])} -- switching it off removes only one")
    return out


def main(argv):
    usage = "usage: rust_targets.py floor <pkg> | set-by <pkg> | packages"
    if not argv or argv[0] not in ("floor", "set-by", "packages") \
            or len(argv) != (1 if argv[0] == "packages" else 2):
        print(usage, file=sys.stderr)
        return 2
    try:
        t = Table(os.environ.get("RUST_TARGETS", DEFAULT))
        if argv[0] == "floor":
            print(t.floor(argv[1]))
        elif argv[0] == "set-by":
            print(" ".join(t.set_by(argv[1])))
        else:
            print("\n".join(t.packages))
    except TableError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

#!/usr/bin/env python3
"""rust_targets.py -- the ONE reader of scripts/rust-targets.tsv.

    rust_targets.py floor <pkg>      the derived Rust floor of <pkg> (MAJOR.MINOR)
    rust_targets.py set-by <pkg>     the targets sitting exactly at that floor
    rust_targets.py packages         the Rust packages the table has a column for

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

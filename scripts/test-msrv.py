#!/usr/bin/env python3
"""Decision tests for the per-package Rust floor: scripts/rust_targets.py (the
one reader of rust-targets.tsv), msrv-sync.sh, msrv-disable.sh and
obs/add-repo.sh.

Every case runs the scripts unmodified in a throwaway repository with two Rust
packages whose floors are set by different targets: redumper-gui by EPEL
(1.92), ps3dec by Ubuntu's versioned rustc-1.91. One non-Rust package (aaru)
shares .packit.yaml and the OBS metas with them. osc is a stub that keeps the
metas in files. Exit 1 if any case disagrees.

Each case compares what the scripts did -- exit code, the files that changed,
the lines they now hold -- with expectations written out here, not read back
through rust_targets.py: the reader is code under test too.

MSRV_SCRIPTS=<dir> takes the four scripts from another directory (same layout
as scripts/), so that a broken copy can be shown to turn this test red. Seen
red on 2026-12-15 against main before the change (one floor for every
package: old table layout, old msrv-disable usage), against the first draft
(msrv-sync wrote files before an exit 2; msrv-disable exited 3 when only OBS
rows fell) and against single-line mutants: one floor for all packages,
alternatives not derived, an unknown package skipped, the empty-column check
removed, every package's cells flipped, a global floor in add-repo. The
debian/rules PATH guard cases were seen red against the scripts before
msrv-sync checked it (no check at all; add-repo wrote OBS first). The
named-chroot cases were seen red on 2026-12-16 against msrv-disable before it
knew named chroots (exit 3, nothing removed), the packit cases the same day
against msrv-sync before --check compared .packit.yaml (exit 0, all seven).
"""
import datetime
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
HERE = pathlib.Path(__file__).resolve().parent
SRC = pathlib.Path(os.environ.get("MSRV_SCRIPTS", HERE))
SCRIPTS = ["rust_targets.py", "msrv-sync.sh", "msrv-disable.sh", "obs/add-repo.sh"]
PROJECT = "home:gmipf:media-preservation"
TODAY = datetime.date.today().isoformat()

failures = 0


def check(label, got, want):
    global failures
    ok = got == want
    failures += not ok
    print(f"{'ok  ' if ok else 'FAIL'} {label}: {got!r}" + ("" if ok else f" (expected {want!r})"))


# --- the fixture ------------------------------------------------------------------
HEADER = "# lane\ttarget\trustc\tvia\tmeasured\tnote\tredumper-gui\tps3dec\n"
ROWS = [
    ("copr", "fedora-43+", "1.96", "default", "ship", "ship"),
    ("copr", "epel-8", "1.92", "default", "ship", "ship"),
    ("copr", "epel-9", "1.92", "default", "ship", "ship"),
    ("copr", "epel-10", "1.92", "default", "ship", "ship"),
    ("obs", "openSUSE_Leap_16.0", "1.98", "default", "ship", "ship"),
    ("obs", "Debian_13", "1.94", "trixie-backports", "ship", "ship"),
    ("obs", "Debian_12", "1.63", "default", "out", "out"),
    ("obs", "xUbuntu_22.04", "1.91", "rustc-1.91", "out", "ship"),
    ("obs", "xUbuntu_24.04", "1.91", "rustc-1.91", "out", "ship"),
    ("obs", "xUbuntu_26.04", "1.93", "default", "ship", "ship"),
]


def tsv(rows=ROWS, header=HEADER):
    body = "".join(f"{la}\t{t}\t{rc}\t{via}\t2026-12-15\t-\t{a}\t{b}\n" for la, t, rc, via, a, b in rows)
    return "# fixture\n" + header + body


def job(pkg):
    return (f"  - job: copr_build\n    trigger: commit\n    branch: ^build-{pkg}$\n"
            f"    packages: [{pkg}]\n    targets:\n      - fedora-all-x86_64\n"
            "      - epel-all-x86_64\n      - fedora-all-aarch64\n      - epel-all-aarch64\n")


PACKIT = "jobs:\n" + "\n".join(job(p) for p in ("aaru", "redumper-gui", "ps3dec"))
# redumper-gui shaped like disc-xplorer: EPEL 10 by name, EL 8 and 9 out.
NAMED_PACKIT = PACKIT.replace(
    job("redumper-gui"),
    job("redumper-gui").replace("epel-all-x86_64", "epel-10-x86_64").replace("epel-all-aarch64", "epel-10-aarch64"))
NAMED_ROWS = [x if x[1] not in ("epel-8", "epel-9") else (*x[:4], "out", x[5]) for x in ROWS]


def control(pkg, cargo, rustc):
    return (f"Source: {pkg}\nBuild-Depends: debhelper-compat (= 13),\n"
            f"               {cargo},\n               {rustc},\n               help2man\n")


def spec(pkg, floor):
    return f"Name: {pkg}\nBuildRequires:  rust >= {floor}\nBuildRequires:  cargo\n"


# debian/rules of a package that builds with a versioned toolchain somewhere.
# Such a toolchain installs to /usr/lib/rust-X.Y/bin, off PATH under the plain
# names; this puts the one that is installed first, refuses two, and leaves
# PATH alone when there is none.
GUARD = ("RUST_VERSIONED := $(wildcard /usr/lib/rust-1.*/bin)\n"
         "ifneq ($(word 2,$(RUST_VERSIONED)),)\n"
         "$(error more than one versioned Rust toolchain in the build root: $(RUST_VERSIONED))\n"
         "endif\n"
         "ifneq ($(RUST_VERSIONED),)\n"
         "export PATH := $(RUST_VERSIONED):$(PATH)\n"
         "endif\n")


def rules(guard=GUARD):
    return "#!/usr/bin/make -f\nexport CARGO_NET_OFFLINE := true\n" + guard + "\n%:\n\tdh $@\n"


RG_CTL = "ubuntu/redumper-gui/debian/control"
PS_CTL = "ubuntu/ps3dec/debian/control"
RG_RULES = "ubuntu/redumper-gui/debian/rules"
PS_RULES = "ubuntu/ps3dec/debian/rules"
FILES = {
    "scripts/rust-targets.tsv": tsv(),
    ".packit.yaml": PACKIT,
    "fedora/aaru/aaru.spec": "Name: aaru\nBuildRequires:  dotnet-sdk-10.0\n",
    "ubuntu/aaru/debian/control": "Source: aaru\nBuild-Depends: debhelper-compat (= 13)\n",
    "fedora/redumper-gui/redumper-gui.spec": spec("redumper-gui", "1.92"),
    "opensuse/redumper-gui/redumper-gui.spec": spec("redumper-gui", "1.92"),
    RG_CTL: control("redumper-gui", "cargo (>= 1.92)", "rustc (>= 1.92)"),
    "fedora/ps3dec/ps3dec.spec": spec("ps3dec", "1.91"),
    "opensuse/ps3dec/ps3dec.spec": spec("ps3dec", "1.91"),
    PS_CTL: control("ps3dec", "cargo (>= 1.91) | cargo-1.91", "rustc (>= 1.91) | rustc-1.91"),
    PS_RULES: rules(),
}

# OBS: the deb repositories are disabled at project level, enabled per package.
PRJ_META = f"""<project name="{PROJECT}">
  <title>t</title>
  <description/>
  <build>
    <disable repository="xUbuntu_24.04"/>
  </build>
  <repository name="xUbuntu_24.04">
    <path project="Ubuntu:24.04" repository="universe-update"/>
    <arch>x86_64</arch>
    <arch>aarch64</arch>
  </repository>
</project>
"""
UP_META = '<project name="Ubuntu:26.10">\n  <repository name="universe-update">\n  </repository>\n</project>\n'
PKG_META = ('<package name="{p}" project="' + PROJECT + '">\n  <title/>\n  <description/>\n'
            '  <build>\n    <enable repository="xUbuntu_24.04"/>\n  </build>\n</package>\n')
OSC = """#!/bin/sh
# osc meta prj <project> [-F -]  |  osc meta pkg <project> <package> [-F -]
[ "$1" = meta ] || exit 9
kind=$2; shift 2
case "$kind" in
  prj) f="$FAKE_OSC/prj/$1.xml"; shift ;;
  pkg) f="$FAKE_OSC/pkg/$2.xml"; shift 2 ;;
  *) exit 9 ;;
esac
if [ "${1:-}" = -F ]; then cat > "$f"; echo "$f" >> "$FAKE_OSC/writes"; exit 0; fi
[ -f "$f" ] || { echo "no such meta: $f" >&2; exit 1; }
cat "$f"
"""


class Repo:
    def __init__(self, parent, edits=None):
        self.root = pathlib.Path(tempfile.mkdtemp(dir=parent))
        for rel in SCRIPTS:
            src = SRC / rel
            if src.exists():  # the old scripts have no rust_targets.py
                dst = self.root / "scripts" / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dst)
        files = dict(FILES)
        files.update(edits or {})
        for rel, text in files.items():
            if text is None:
                continue
            p = self.root / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text)
        self.osc = self.root.parent / (self.root.name + "-osc")
        for d in ("bin", "prj", "pkg"):
            (self.osc / d).mkdir(parents=True)
        (self.osc / "bin" / "osc").write_text(OSC)
        (self.osc / "bin" / "osc").chmod(0o755)
        (self.osc / "prj" / f"{PROJECT}.xml").write_text(PRJ_META)
        (self.osc / "prj" / "Ubuntu:26.10.xml").write_text(UP_META)
        for p in ("aaru", "redumper-gui", "ps3dec"):
            (self.osc / "pkg" / f"{p}.xml").write_text(PKG_META.format(p=p))
        self.before = self.snap()

    def snap(self):
        """Every file but the scripts under test (the table is data, it counts)."""
        out = {}
        for p in self.root.rglob("*"):
            rel = str(p.relative_to(self.root))
            if p.is_file() and (not rel.startswith("scripts/") or rel == "scripts/rust-targets.tsv"):
                out[rel] = p.read_text()
        return out

    def run(self, script, *args):
        env = dict(os.environ, FAKE_OSC=str(self.osc), PATH=f"{self.osc / 'bin'}:{os.environ['PATH']}")
        env.pop("RUST_TARGETS", None)
        cmd = (["python3"] if script.endswith(".py") else ["bash"]) + [str(self.root / "scripts" / script), *args]
        r = subprocess.run(cmd, env=env, capture_output=True, text=True, check=False)
        return r.returncode, r.stdout + r.stderr

    def changed(self):
        now = self.snap()
        return sorted(k for k in set(now) | set(self.before) if now.get(k) != self.before.get(k))

    def read(self, rel):
        return (self.root / rel).read_text()

    def line(self, rel, start):
        """The one line of rel that starts (after indentation) with start."""
        hits = [ln.strip() for ln in self.read(rel).split("\n") if ln.strip().startswith(start)]
        return hits[0] if len(hits) == 1 else hits

    def cells(self):
        """{target: (rustc, via, redumper-gui, ps3dec)} -- parsed here, not by the reader."""
        out = {}
        for ln in self.read("scripts/rust-targets.tsv").split("\n"):
            if ln and not ln.startswith("#"):
                f = ln.split("\t")
                out[f[1]] = (f[2], f[3], *f[6:])
        return out

    def targets(self, pkg):
        """The packit targets of pkg's job."""
        jobs = self.read(".packit.yaml").split("  - job:")
        mine = [j for j in jobs if f"packages: [{pkg}]" in j]
        return [ln.strip()[2:] for ln in mine[0].split("\n") if ln.strip().startswith("- ")] if mine else None

    def osc_writes(self):
        w = self.osc / "writes"
        return sorted(pathlib.Path(x).name for x in w.read_text().split()) if w.exists() else []


def cells_with(changes):
    base = {t: (rc, via, a, b) for _, t, rc, via, a, b in ROWS}
    for t, (col, val) in changes.items():
        rc, via, a, b = base[t]
        base[t] = (rc, via, val, b) if col == "redumper-gui" else (rc, via, a, val)
    return base


ALL = ["fedora-all-x86_64", "epel-all-x86_64", "fedora-all-aarch64", "epel-all-aarch64"]

with tempfile.TemporaryDirectory() as tmp:

    def repo(edits=None):
        return Repo(tmp, edits)

    # --- the reader -----------------------------------------------------------------
    r = repo()
    check("reader: redumper-gui's floor is set by EPEL", r.run("rust_targets.py", "floor", "redumper-gui"),
          (0, "1.92\n"))
    check("reader: ps3dec's floor is set by Ubuntu's rustc-1.91", r.run("rust_targets.py", "floor", "ps3dec"),
          (0, "1.91\n"))
    check("reader: set-by names the targets at ps3dec's floor", r.run("rust_targets.py", "set-by", "ps3dec"),
          (0, "xUbuntu_22.04 xUbuntu_24.04\n"))
    check("reader: a package without a column has no floor",
          r.run("rust_targets.py", "floor", "nosuch")[0], 2)

    # The old layout (status in column 4) must fail closed everywhere, never be
    # read as "nothing ships" or as a floor of whatever column 4 holds.
    old = "# lane\ttarget\trustc\tstatus\tmeasured\tnote\n" + "".join(
        f"{la}\t{t}\t{rc}\t{a}\t2026-07-13\t-\n" for la, t, rc, _, a, _ in ROWS)
    r = repo({"scripts/rust-targets.tsv": old})
    check("old layout: reader refuses", r.run("rust_targets.py", "floor", "redumper-gui")[0], 2)
    check("old layout: msrv-sync refuses", r.run("msrv-sync.sh", "--check")[0], 2)
    check("old layout: msrv-disable refuses", r.run("msrv-disable.sh", "redumper-gui", "1.93")[0], 2)
    check("old layout: msrv-disable changed nothing", r.changed(), [])

    bad_via = [x if x[1] != "xUbuntu_22.04" else (*x[:3], "rustc-1.90", *x[4:]) for x in ROWS]
    check("reader: via rustc-1.90 on a rustc 1.91 row is refused",
          repo({"scripts/rust-targets.tsv": tsv(bad_via)}).run("msrv-sync.sh", "--check")[0], 2)
    bad_cell = [x if x[1] != "epel-8" else (*x[:4], "maybe", x[5]) for x in ROWS]
    check("reader: a cell that is neither ship nor out is refused",
          repo({"scripts/rust-targets.tsv": tsv(bad_cell)}).run("msrv-sync.sh", "--check")[0], 2)
    nowhere = [(*x[:5], "out") for x in ROWS]
    check("reader: a package that ships nowhere has no floor to derive",
          repo({"scripts/rust-targets.tsv": tsv(nowhere)}).run("msrv-sync.sh", "--check")[0], 2)

    # --- msrv-sync ----------------------------------------------------------------
    r = repo()
    rc, out = r.run("msrv-sync.sh", "--check")
    check("sync: consistent tree, --check", rc, 0)
    check("sync: first line names each package's floor", out.split("\n")[0],
          "derived floors redumper-gui 1.92, ps3dec 1.91 (lowest rustc among each package's ship rows); "
          "8 declaration(s) inspected")
    check("sync: consistent tree, write mode", r.run("msrv-sync.sh")[0], 0)
    check("sync: consistent tree, nothing written", r.changed(), [])

    # ps3dec dragged to redumper-gui's floor: what one floor for all would write.
    r = repo({"fedora/ps3dec/ps3dec.spec": spec("ps3dec", "1.92")})
    rc, out = r.run("msrv-sync.sh", "--check")
    check("sync: ps3dec at redumper-gui's floor is drift", (rc, "DRIFT fedora/ps3dec/ps3dec.spec:2" in out),
          (1, True))
    check("sync: --check writes nothing", r.changed(), [])
    check("sync: write mode puts ps3dec back", r.run("msrv-sync.sh")[0], 10)
    check("sync: only ps3dec's spec changed", r.changed(), ["fedora/ps3dec/ps3dec.spec"])
    check("sync: ps3dec's spec states 1.91", r.line("fedora/ps3dec/ps3dec.spec", "BuildRequires:  rust"),
          "BuildRequires:  rust >= 1.91")

    r = repo({PS_CTL: control("ps3dec", "cargo (>= 1.91)", "rustc (>= 1.91) | rustc-1.91")})
    check("sync: a missing versioned alternative is drift", r.run("msrv-sync.sh", "--check")[0], 1)
    check("sync: write mode adds it", r.run("msrv-sync.sh")[0], 10)
    check("sync: cargo line", r.line(PS_CTL, "cargo"), "cargo (>= 1.91) | cargo-1.91,")

    r = repo({PS_CTL: control("ps3dec", "cargo (>= 1.91) | cargo-1.91", "rustc (>= 1.91) | rustc-1.90 | rustc-1.91")})
    check("sync: a stale alternative is drift", r.run("msrv-sync.sh", "--check")[0], 1)
    r.run("msrv-sync.sh")
    check("sync: write mode drops it", r.line(PS_CTL, "rustc"), "rustc (>= 1.91) | rustc-1.91,")

    r = repo({RG_CTL: control("redumper-gui", "cargo (>= 1.92) | cargo-1.91", "rustc (>= 1.92)")})
    check("sync: an alternative the package builds with nowhere is drift", r.run("msrv-sync.sh", "--check")[0], 1)
    r.run("msrv-sync.sh")
    check("sync: write mode drops it from redumper-gui", r.line(RG_CTL, "cargo"), "cargo (>= 1.92),")
    check("sync: and leaves ps3dec's alternatives alone", r.changed(), [RG_CTL])

    two = [x if x[1] != "xUbuntu_24.04" else ("obs", "xUbuntu_24.04", "1.97", "rustc-1.97", "out", "ship")
           for x in ROWS]
    r = repo({"scripts/rust-targets.tsv": tsv(two)})
    check("sync: a second versioned toolchain", r.run("msrv-sync.sh")[0], 10)
    check("sync: both alternatives, ascending", r.line(PS_CTL, "cargo"), "cargo (>= 1.91) | cargo-1.91 | cargo-1.97,")

    r = repo({"fedora/foo/foo.spec": spec("foo", "1.50"), "fedora/ps3dec/ps3dec.spec": spec("ps3dec", "1.92")})
    rc, out = r.run("msrv-sync.sh")
    check("sync: a floor declared by a package without a column", (rc, "fedora/foo/foo.spec:2" in out), (2, True))
    check("sync: exit 2 leaves the tree as it was (ps3dec not rewritten either)", r.changed(), [])

    r = repo({"fedora/ps3dec/ps3dec.spec": None, "opensuse/ps3dec/ps3dec.spec": None, PS_CTL: None})
    rc, out = r.run("msrv-sync.sh", "--check")
    check("sync: a column no recipe declares", (rc, "for ps3dec" in out), (2, True))

    # --- the PATH guard in debian/rules ----------------------------------------------
    # A control that names cargo-X.Y without a rules that puts /usr/lib/rust-X.Y/bin
    # first builds with no cargo at all, or with a default one below the floor.
    # msrv-sync writes the alternatives, so it is the one that has to refuse.
    first = "RV := $(firstword $(wildcard /usr/lib/rust-1.*/bin))\nifneq ($(RV),)\nexport PATH := $(RV):$(PATH)\nendif\n"
    for label, text in [
        ("no guard", rules("")),
        ("no debian/rules at all", None),
        ("a prefix even when nothing is installed (an empty PATH entry: the current directory)",
         rules(GUARD.replace("ifneq ($(RUST_VERSIONED),)\nexport PATH := $(RUST_VERSIONED):$(PATH)\nendif\n",
                             "export PATH := $(RUST_VERSIONED):$(PATH)\n"))),
        ("two toolchains, the first one silently taken", rules(first)),
        ("appended instead of prepended", rules(GUARD.replace("$(RUST_VERSIONED):$(PATH)", "$(PATH):$(RUST_VERSIONED)"))),
    ]:
        rc, out = repo({PS_RULES: text}).run("msrv-sync.sh", "--check")
        check(f"guard: {label}", (rc, PS_RULES in out), (3, True))
    check("guard: a package without versioned alternatives needs none",
          repo({RG_RULES: rules("")}).run("msrv-sync.sh", "--check")[0], 0)
    r = repo({PS_RULES: rules(""), "fedora/ps3dec/ps3dec.spec": spec("ps3dec", "1.92")})
    check("guard: write mode refuses", r.run("msrv-sync.sh")[0], 3)
    check("guard: and writes nothing, the drift elsewhere included", r.changed(), [])

    # --- the packit targets against the column -----------------------------------------
    # A COPR cell says where a package ships; the targets: list of its job is what
    # COPR actually builds. A job that NAMES its chroots (disc-xplorer) is a second
    # statement of the column, and nothing compared the two: a row flipped by hand
    # left the chroot building, a named line the table has no row for was never
    # switched off by msrv-disable.
    def packit_check(label, rows, packit, needle):
        rc, out = repo({"scripts/rust-targets.tsv": tsv(rows), ".packit.yaml": packit}).run("msrv-sync.sh", "--check")
        check(f"packit: {label}", (rc, needle in out), (4, True))

    check("packit: named chroots that agree with the column",
          repo({"scripts/rust-targets.tsv": tsv(NAMED_ROWS), ".packit.yaml": NAMED_PACKIT})
          .run("msrv-sync.sh", "--check")[0], 0)
    packit_check("rows out, the wildcard still builds them", NAMED_ROWS, PACKIT, "epel-8")
    packit_check("rows ship, the named job leaves them out", ROWS, NAMED_PACKIT, "epel-9")
    packit_check("a named chroot the table has no row for", NAMED_ROWS,
                 NAMED_PACKIT.replace("      - epel-10-aarch64\n", "      - epel-10-aarch64\n      - epel-11-aarch64\n"),
                 "epel-11-aarch64")
    packit_check("a shipping row built on one arch only", NAMED_ROWS,
                 NAMED_PACKIT.replace("      - epel-10-aarch64\n", "", 1), "epel-10")
    packit_check("a row named AND under a wildcard (msrv-disable would drop one)", ROWS,
                 PACKIT.replace("    packages: [ps3dec]\n    targets:\n",
                                "    packages: [ps3dec]\n    targets:\n      - epel-10-x86_64\n"), "epel-10-x86_64")
    packit_check("a Rust package with no job at all", ROWS,
                 "jobs:\n" + "\n".join(job(p) for p in ("aaru", "redumper-gui")), "ps3dec")
    packit_check("targets the line reader cannot see", ROWS,
                 PACKIT.replace(job("ps3dec"), job("ps3dec").split("    targets:")[0]
                                + "    targets: [fedora-all-x86_64, epel-all-x86_64]\n"), "ps3dec")
    r = repo({"scripts/rust-targets.tsv": tsv(NAMED_ROWS)})
    check("packit: write mode leaves .packit.yaml to msrv-disable", (r.run("msrv-sync.sh")[0], r.changed()), (0, []))

    # --- msrv-disable ---------------------------------------------------------------
    r = repo()
    check("disable: redumper-gui 1.93 switches EPEL off", r.run("msrv-disable.sh", "redumper-gui", "1.93")[0], 10)
    check("disable: the files that move", r.changed(),
          sorted([".packit.yaml", "scripts/rust-targets.tsv", "fedora/redumper-gui/redumper-gui.spec",
                  "opensuse/redumper-gui/redumper-gui.spec", RG_CTL]))
    check("disable: redumper-gui's job lost epel-all", r.targets("redumper-gui"),
          ["fedora-all-x86_64", "fedora-all-aarch64"])
    check("disable: ps3dec's job untouched", r.targets("ps3dec"), ALL)
    check("disable: aaru's job untouched", r.targets("aaru"), ALL)
    check("disable: only redumper-gui's EPEL cells flipped", r.cells(),
          cells_with({t: ("redumper-gui", "out") for t in ("epel-8", "epel-9", "epel-10")}))
    check("disable: redumper-gui's recipes at the new floor", r.line(RG_CTL, "cargo"), "cargo (>= 1.93),")
    check("disable: what it leaves passes --check", r.run("msrv-sync.sh", "--check")[0], 0)

    # ps3dec's floor is set by OBS rows only: nothing to drop from .packit.yaml.
    r = repo()
    check("disable: ps3dec 1.92 drops jammy and noble", r.run("msrv-disable.sh", "ps3dec", "1.92")[0], 10)
    check("disable: .packit.yaml untouched", r.read(".packit.yaml"), PACKIT)
    check("disable: only ps3dec's Ubuntu cells flipped", r.cells(),
          cells_with({t: ("ps3dec", "out") for t in ("xUbuntu_22.04", "xUbuntu_24.04")}))
    check("disable: ps3dec's control at 1.92 without alternatives",
          (r.line(PS_CTL, "cargo"), r.line(PS_CTL, "rustc")), ("cargo (>= 1.92),", "rustc (>= 1.92),"))
    check("disable: redumper-gui's recipes untouched",
          [c for c in r.changed() if "redumper-gui" in c], [])

    r = repo()
    check("disable: ps3dec 1.91, the floor holds", r.run("msrv-disable.sh", "ps3dec", "1.91")[0], 0)
    check("disable: floor holds, nothing changed", r.changed(), [])
    check("disable: unknown package", r.run("msrv-disable.sh", "nosuch", "1.93")[0], 2)
    check("disable: unknown package, nothing changed", r.changed(), [])

    part = [x if x[1] not in ("epel-9", "epel-10") else (*x[:2], "1.95", *x[3:]) for x in ROWS]
    r = repo({"scripts/rust-targets.tsv": tsv(part)})
    check("disable: part of a wildcard family falls", r.run("msrv-disable.sh", "redumper-gui", "1.93")[0], 3)
    check("disable: part of a family, nothing changed", r.changed(), [])

    # A job that NAMES its chroots (disc-xplorer: epel-10-<arch>, EL 8 and 9 out)
    # loses the named lines when that row falls, and nothing else.
    r = repo({"scripts/rust-targets.tsv": tsv(NAMED_ROWS), ".packit.yaml": NAMED_PACKIT})
    check("disable: a named chroot falls", r.run("msrv-disable.sh", "redumper-gui", "1.93")[0], 10)
    check("disable: the named epel-10 lines are gone", r.targets("redumper-gui"),
          ["fedora-all-x86_64", "fedora-all-aarch64"])
    check("disable: the wildcard jobs untouched", (r.targets("ps3dec"), r.targets("aaru")), (ALL, ALL))
    check("disable: only redumper-gui's epel-10 cell flipped", r.cells()["epel-10"], ("1.92", "default", "out", "ship"))
    check("disable: the named case passes --check", r.run("msrv-sync.sh", "--check")[0], 0)

    # --- add-repo -------------------------------------------------------------------
    ARGS = ["xUbuntu_26.10", "Ubuntu:26.10", "universe-update"]
    row = f"obs\txUbuntu_26.10\t1.91\trustc-1.91\t{TODAY}\tadded with scripts/obs/add-repo.sh\tout\tship"
    r = repo()
    rc, out = r.run("obs/add-repo.sh", *ARGS, "1.91", "--via=rustc-1.91")
    check("add-repo: dry run", (rc, row in out.split("\n")), (0, True))
    check("add-repo: dry run writes nothing", (r.changed(), r.osc_writes()), ([], []))

    rc, out = r.run("obs/add-repo.sh", *ARGS, "1.91", "--via=rustc-1.91", "--apply")
    check("add-repo: --apply", rc, 0)
    check("add-repo: only the table changed in git", r.changed(), ["scripts/rust-targets.tsv"])
    check("add-repo: the row, after the last obs row", r.read("scripts/rust-targets.tsv").split("\n")[-2], row)
    check("add-repo: OBS writes (project + the packages that ship)", r.osc_writes(),
          sorted([f"{PROJECT}.xml", "aaru.xml", "ps3dec.xml"]))
    meta = (r.osc / "prj" / f"{PROJECT}.xml").read_text()
    check("add-repo: project-level disable", '<disable repository="xUbuntu_26.10"/>' in meta, True)
    check("add-repo: redumper-gui not enabled below its floor",
          '"xUbuntu_26.10"' in (r.osc / "pkg" / "redumper-gui.xml").read_text(), False)

    r = repo()
    check("add-repo: --via disagreeing with rustc",
          r.run("obs/add-repo.sh", *ARGS, "1.91", "--via=rustc-1.90", "--apply")[0], 2)
    check("add-repo: refused, nothing written", (r.changed(), r.osc_writes()), ([], []))
    check("add-repo: unknown flag", r.run("obs/add-repo.sh", *ARGS, "1.91", "--bogus")[0], 2)

    # redumper-gui would ship there with rustc-1.97, and its rules has no guard.
    r = repo()
    rc, out = r.run("obs/add-repo.sh", *ARGS, "1.97", "--via=rustc-1.97", "--apply")
    check("add-repo: a toolchain a package's rules cannot select", (rc, RG_RULES in out), (2, True))
    check("add-repo: refused before OBS, nothing written", (r.changed(), r.osc_writes()), ([], []))

    r = repo({RG_RULES: rules()})
    rc, out = r.run("obs/add-repo.sh", *ARGS, "1.97", "--via=rustc-1.97", "--apply")
    check("add-repo: a new versioned toolchain, --apply", rc, 0)
    check("add-repo: both ship, every package enabled", r.osc_writes(),
          sorted([f"{PROJECT}.xml", "aaru.xml", "ps3dec.xml", "redumper-gui.xml"]))
    check("add-repo: the recipes follow in the same run",
          (r.line(PS_CTL, "cargo"), r.line(RG_CTL, "cargo")),
          ("cargo (>= 1.91) | cargo-1.91 | cargo-1.97,", "cargo (>= 1.92) | cargo-1.97,"))

    r = repo()
    check("add-repo: a target the table already has",
          r.run("obs/add-repo.sh", "xUbuntu_26.04", "Ubuntu:26.10", "universe-update", "1.93")[0], 2)

    # Since Ubuntu:24.04, OBS chains universe-update to universe and standard only,
    # past the main pocket's `update`: a series built from that path alone sees
    # updated universe packages next to main as released (disc-xplorer's webkit2gtk
    # on noble). Ubuntu:22.04's chain still runs through update.
    def up_meta(*chain):
        """Ubuntu:26.10 with update, universe and standard; universe-update -> chain."""
        def repo_block(name, *to):
            return (f'  <repository name="{name}">\n'
                    + "".join(f'    <path project="Ubuntu:26.10" repository="{t}"/>\n' for t in to)
                    + "    <arch>x86_64</arch>\n  </repository>\n")
        return ('<project name="Ubuntu:26.10">\n' + repo_block("update", "standard")
                + repo_block("universe-update", *chain) + repo_block("universe", "standard")
                + '  <repository name="standard"/>\n</project>\n')

    def paths_of(r, name):
        """The <path>s of one repository in the project meta, in order."""
        meta = (r.osc / "prj" / f"{PROJECT}.xml").read_text()
        block = re.search(rf'<repository name="{name}">(.*?)</repository>', meta, re.DOTALL)
        return re.findall(r'<path project="([^"]+)" repository="([^"]+)"/>', block.group(1)) if block else None

    for up_repo, chain, want, label in (
            ("universe-update", ("universe",), ["update", "universe-update"],
             "a chain past update gets update, in front"),
            ("universe-update", ("update", "universe"), ["universe-update"],
             "a chain through update is left alone"),
            ("universe-update", None, ["universe-update"],
             "a project without update is left alone"),
            ("universe", ("universe",), ["universe"],
             "a chain without any update pocket is left alone")):
        r = repo()
        if chain is not None:
            (r.osc / "prj" / "Ubuntu:26.10.xml").write_text(up_meta(*chain))
        args = ["xUbuntu_26.10", "Ubuntu:26.10", up_repo, "1.91", "--via=rustc-1.91"]
        rc, out = r.run("obs/add-repo.sh", *args)
        check(f"add-repo: {label}, dry run",
              (rc, '<path project="Ubuntu:26.10" repository="update"/>' in out), (0, "update" in want))
        rc, out = r.run("obs/add-repo.sh", *args, "--apply")
        check(f"add-repo: {label}", (rc, paths_of(r, "xUbuntu_26.10")),
              (0, [("Ubuntu:26.10", w) for w in want]))
    check("add-repo: the existing repositories untouched", paths_of(r, "xUbuntu_24.04"),
          [("Ubuntu:24.04", "universe-update")])

    # A meta that names the repository but does not parse: refused, not a traceback.
    r = repo()
    (r.osc / "prj" / "Ubuntu:26.10.xml").write_text(up_meta("universe").rsplit("</project>", 1)[0])
    check("add-repo: an unparseable upstream meta",
          r.run("obs/add-repo.sh", *ARGS, "1.91", "--via=rustc-1.91", "--apply")[0], 2)
    check("add-repo: unparseable, nothing written", (r.changed(), r.osc_writes()), ([], []))

print(f"{'FAILED' if failures else 'passed'}: {failures} of the cases above disagree")
sys.exit(1 if failures else 0)

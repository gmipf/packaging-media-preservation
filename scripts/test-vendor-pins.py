#!/usr/bin/env python3
"""Decision tests for vendor-pins.py -- run by lint.sh and in CI (check-repo.yml).

The script's own functions, unmodified, on copies of the real recipes in a
scratch directory; PyPI is replaced by fakes. Then the watcher's wiring and the
release tag python-vendor-tarball.sh derives. Exit 1 if any case disagrees.
VENDORPINS=<path> runs the cases against another copy of the script.
"""
import contextlib
import datetime
import importlib.util
import io
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
SCRIPT = pathlib.Path(os.environ.get("VENDORPINS", HERE / "vendor-pins.py"))
spec = importlib.util.spec_from_file_location("vendorpins", SCRIPT)
v = importlib.util.module_from_spec(spec)
spec.loader.exec_module(v)

failures = 0


def check(label, got, want):
    global failures
    ok = got == want
    failures += not ok
    print(f"{'ok  ' if ok else 'FAIL'} {label}: {got!r}" + ("" if ok else f" (expected {want!r})"))


def outcome(fn, *args, **kw):
    try:
        return fn(*args, **kw)
    except Exception as e:  # noqa: BLE001 -- any exception is a disagreement
        return type(e).__name__


NOW = datetime.datetime(2026, 12, 23, 12, 0, tzinfo=datetime.UTC)
OLD, LATER, FRESH = "2026-11-01T08:00:00Z", "2026-12-18T08:00:00Z", "2026-12-23T08:00:00Z"
CFG = v.TOOLS["greaseweazle"]
SHA = "cd" * 32


def url(fn):
    return f"https://files.pythonhosted.org/packages/ab/cd/{'e' * 60}/{fn}"


def sdist(stem, uploaded=OLD, rp=None, yanked=False, sha=SHA, fileurl=None):
    fn = stem + ".tar.gz"
    return {"filename": fn, "url": fileurl or url(fn), "hashes": {"sha256": sha}, "requires-python": rp,
            "upload-time": uploaded, "yanked": yanked}


def wheel(stem, tags="py3-none-any", uploaded=OLD):
    return dict(sdist(stem, uploaded), filename=f"{stem}-{tags}.whl")


def status(files, current="1.0", requires=None, pythons=("3.9", "3.15")):
    """(version pinned after, ["<version> ..." left behind])"""
    r = outcome(v.pin_status, "bitarray", current, "aa" * 32, {"files": files}, list(pythons),
                lambda n, ver: (requires or {}).get(ver, []), NOW)
    if not isinstance(r, tuple):
        return r
    (version, _), left = r
    return version, [x.split()[1].rstrip(",") for x in left]


# ----------------------------------------------------------------- what moves
HAVE = sdist("bitarray-1.0")
check("nothing newer: the pin stays", status([HAVE, sdist("bitarray-0.9")]), ("1.0", []))
check("a newer release of the same major: taken", status([HAVE, sdist("bitarray-1.1", LATER)]), ("1.1", []))
check("the highest, by number", status([HAVE, sdist("bitarray-1.9"), sdist("bitarray-1.10")]), ("1.10", []))
check("a post release is taken", status([HAVE, sdist("bitarray-1.0.post1", LATER)]), ("1.0.post1", []))
r = v.pin_status("bitarray", "1.0", "aa" * 32, {"files": [HAVE, sdist("bitarray-1.1", sha="ab" * 32)]},
                 ["3.9"], lambda n, ver: [], NOW)
check("... with the sha256 PyPI lists for it", r[0], ("1.1", "ab" * 32))
check("younger than the cooldown: waits, silently", status([HAVE, sdist("bitarray-1.1", FRESH)]), ("1.0", []))
check("a pre-release: passed over", status([HAVE, sdist("bitarray-1.1rc1", LATER)]), ("1.0", []))
check("a yanked one: passed over", status([HAVE, sdist("bitarray-1.1", LATER, yanked="x")]), ("1.0", []))
check("another project's files are not ours", status([HAVE, sdist("bitarray_hardbyte-9.0", LATER)]), ("1.0", []))
check("a Windows-only wheel is no release for us",
      status([HAVE, wheel("bitarray-1.1", "py3-none-win_amd64", LATER)]), ("1.0", []))

# ------------------------------------------------------------ what is named
check("a new major version: named, not taken", status([HAVE, sdist("bitarray-2.0", LATER)]), ("1.0", ["2.0"]))
check("... several of them: the newest is named, once", status([HAVE, sdist("bitarray-2.0", LATER),
                                                             sdist("bitarray-2.1", LATER)]), ("1.0", ["2.1"]))
check("two reasons: a line each", status([HAVE, sdist("bitarray-2.0", LATER), sdist("bitarray-1.1", LATER, rp=">=3.10")]),
      ("1.0", ["2.0", "1.1"]))
check("... while the same major still moves", status([HAVE, sdist("bitarray-1.2", LATER), sdist("bitarray-2.0", LATER)]),
      ("1.2", ["2.0"]))
check("no .tar.gz sdist (a Linux wheel): named",
      status([HAVE, wheel("bitarray-1.1", "cp312-cp312-manylinux_2_28_x86_64", LATER)]), ("1.0", ["1.1"]))
check("... (a .zip only): named", status([HAVE, dict(sdist("bitarray-1.1", LATER), filename="bitarray-1.1.zip")]),
      ("1.0", ["1.1"]))
check("a Python floor above the oldest target: named",
      status([HAVE, sdist("bitarray-1.1", LATER, rp=">=3.10")]), ("1.0", ["1.1"]))
check("a ceiling below the newest target: named", status([HAVE, sdist("bitarray-1.1", LATER, rp="<3.15")]),
      ("1.0", ["1.1"]))
check("a floor both targets pass: taken", status([HAVE, sdist("bitarray-1.1", LATER, rp=">=3.9")]), ("1.1", []))
check("a new requirement: named", status([HAVE, sdist("bitarray-1.1", LATER)], requires={"1.1": ["numpy>=1"]}),
      ("1.0", ["1.1"]))
check("a requirement behind a marker is one too",
      status([HAVE, sdist("bitarray-1.1", LATER)], requires={"1.1": ['typing; python_version < "3.10"']}),
      ("1.0", ["1.1"]))
check("a requirement behind an extra is none",
      status([HAVE, sdist("bitarray-1.1", LATER)], requires={"1.1": ["hidapi; extra == 'cp2110'"]}), ("1.1", []))
check("an older release passed, the one below it taken",
      status([HAVE, sdist("bitarray-1.1", LATER), sdist("bitarray-1.2", LATER, rp=">=3.10")]), ("1.1", ["1.2"]))
check("a refused release below the one taken is moot",
      status([HAVE, sdist("bitarray-1.1", LATER, rp=">=3.10"), sdist("bitarray-1.2", LATER)]), ("1.2", []))
check("an sdist url of another form: named", status([HAVE, sdist("bitarray-1.1", LATER, fileurl="https://x/y")]),
      ("1.0", ["1.1"]))
check("a version form it cannot compare, uploaded later: named",
      status([HAVE, sdist("bitarray-1!1.0", LATER)]), ("1.0", ["1!1.0"]))
check("... uploaded before ours: none", status([HAVE, sdist("bitarray-2004d", "2004-01-01T00:00:00Z")]), ("1.0", []))
check("the pinned release yanked: named", status([sdist("bitarray-1.0", yanked="x")]), ("1.0", ["1.0"]))
check("a project PyPI does not call active: stop",
      outcome(v.pin_status, "bitarray", "1.0", SHA, {"files": [], "project-status": {"status": "archived"}},
              ["3.9"], lambda n, ver: [], NOW), "Stop")


# ---------------------------------------------------------------------- update

# The automation moves the recipes (vendor-pins rebuild and release, the
# watcher's bumps), and these cases have to hold in every state it leaves. So
# each starts from one state, written over a copy of the real recipes: these
# pins, no vendorrev, Release 1, Debian revision 1, no hold. What holds for the
# recipes as they are today is asked of ROOT itself (check).
PINS = [("bitarray", "3.12.5", "1" * 64), ("crcmod", "1.7", "2" * 64), ("pyserial", "3.5", "3" * 64)]
VERSION = re.search(r"(?m)^Version:\s+(\S+)$", (ROOT / CFG["fedora"]).read_text())[1]


def fixed_state(root):
    for key in ("pins", "built"):
        v.write_pins(root / CFG[key], PINS)
    for key in ("fedora", "opensuse"):
        text = (root / CFG[key]).read_text()
        text = re.sub(r"(?m)^%global vendorrev .*$", "%global vendorrev %{nil}", text)
        if key == "fedora":
            text = re.sub(r"(?m)^Release:.*$", "Release:        1%{?dist}", text)
        (root / CFG[key]).write_text(text)
    (root / CFG["debian"] / "debian/changelog").write_text(
        f"greaseweazle ({VERSION}+vendored-1) UNRELEASED; urgency=medium\n\n  * x\n\n"
        " -- gmipf <gmipf64@gmail.com>  Tue, 15 Dec 2026 18:30:00 +0100\n")


@contextlib.contextmanager
def scratch():
    with tempfile.TemporaryDirectory() as td:
        root = pathlib.Path(td)
        files = [CFG[k] for k in ("pins", "built", "fedora", "opensuse", "formula")]
        files.append(CFG["debian"] + "/debian/changelog")
        for rel in files:
            (root / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / rel, root / rel)
        fixed_state(root)
        yield root


def pins_of(root, rel=None):
    return v.read_pins(root / (rel or CFG["pins"]))


NAMES = [p[0] for p in PINS]


def index_with(**newer):
    """PyPI holding the pinned releases, plus `newer` = {name: version}."""
    pinned = {n: ver for n, ver, _ in PINS}
    newer = {k.replace("_", "-"): val for k, val in newer.items()}

    def index(name):
        files = [sdist(f"{name}-{pinned[name]}")]
        if name in newer:
            files.append(sdist(f"{name}-{newer[name]}", LATER, sha="ab" * 32))
        return {"files": files}
    return index


def bumped(version):
    head = version.split(".")
    return ".".join(head[:-1] + [str(int(head[-1]) + 1)])


BIT = PINS[0][1]
NEXT = bumped(BIT)
no_requires = lambda n, ver: []  # noqa: E731

with scratch() as root:
    before = (root / CFG["pins"]).read_bytes()
    r = v.update(CFG, root, index_with(), no_requires, NOW)
    check("update: nothing newer -> nothing written", (r, (root / CFG["pins"]).read_bytes() == before),
          (([], []), True))
    r = v.update(CFG, root, index_with(bitarray=NEXT), no_requires, NOW)
    check("update: bitarray moves, its line alone",
          (r, pins_of(root)[0], pins_of(root)[1:] == PINS[1:], [p[0] for p in pins_of(root)] == NAMES),
          (([f"bitarray {BIT} -> {NEXT}"], []), ("bitarray", NEXT, "ab" * 32), True, True))
    check("update: the marker of what was built stays", (root / CFG["built"]).read_bytes(), before)

with scratch() as root:
    moves, left = v.update(CFG, root, index_with(bitarray="99.0", crcmod="1.8"), no_requires, NOW)
    check("update: a major left behind, the rest moved and written",
          (moves, len(left), pins_of(root)[0][1], pins_of(root)[1][1]), (["crcmod 1.7 -> 1.8"], 1, BIT, "1.8"))

with scratch() as root:
    before = (root / CFG["pins"]).read_bytes()

    def broken(name):
        if name == "pyserial":
            raise v.Stop("PyPI down")
        return index_with(bitarray=NEXT)(name)
    check("update: PyPI fails for one -> stop, nothing written",
          (outcome(v.update, CFG, root, broken, no_requires, NOW), (root / CFG["pins"]).read_bytes() == before),
          ("Stop", True))


# --------------------------------------------------------------- rebuild, release

def spec_parts(text):
    return (v.one(v.REV_LINE, text, "vendorrev")[1], re.search(r"(?m)^Release:\s+(\S+)$", text)[1],
            re.search(r"(?m)^Version:\s+(\S+)$", text)[1])


def top_changelog(root):
    return (root / CFG["debian"] / "debian/changelog").read_text().split("\n")[0]


RELEASE = 1  # fixed_state
def rebuild_cases():
    with scratch() as root:
        check("rebuild: nothing new to build -> stop", outcome(v.rebuild, CFG, root, NOW), "Stop")
        v.update(CFG, root, index_with(bitarray=NEXT), no_requires, NOW)
        msg = v.rebuild(CFG, root, NOW)
        fed, suse = (root / CFG["fedora"]).read_text(), (root / CFG["opensuse"]).read_text()
        check("rebuild: the message names the move", msg, f"Vendored dependencies moved: bitarray {BIT} -> {NEXT}.")
        check("rebuild: Fedora: vendorrev 2, Release up, Version as it was", spec_parts(fed),
              ("2", f"{RELEASE + 1}%{{?dist}}", VERSION))
        check("rebuild: openSUSE: vendorrev 2, Release as it was", spec_parts(suse),
              ("2", spec_parts((ROOT / CFG["opensuse"]).read_text())[1], VERSION))
        check("rebuild: both specs have their changelog entry first",
              (re.search(r"%changelog\n\* Wed Dec 23 2026 gmipf <[^>]+> - ([^\n]+)\n- (Vendored[^\n]+)\n\n\* ", fed)[1],
               re.search(r"%changelog\n\* Wed Dec 23 2026 gmipf <[^>]+> - ([^\n]+)\n- (Vendored[^\n]+)\n\n\* ", suse)[1]),
              (f"{VERSION}-{RELEASE + 1}", f"{VERSION}-0"))
        check("rebuild: the Debian revision counts up", top_changelog(root),
              f"greaseweazle ({VERSION}+vendored-2) UNRELEASED; urgency=medium")
        check("rebuild: the marker takes the pins",
              (root / CFG["built"]).read_bytes() == (root / CFG["pins"]).read_bytes(), True)
        check("rebuild: again, with nothing new -> stop", outcome(v.rebuild, CFG, root, NOW), "Stop")
        v.update(CFG, root, index_with(bitarray=bumped(NEXT)), no_requires, NOW)
        v.rebuild(CFG, root, NOW)
        check("rebuild: the next one is -3 and revision 3",
              (spec_parts((root / CFG["fedora"]).read_text())[:2], top_changelog(root).split()[1]),
              (("3", f"{RELEASE + 2}%{{?dist}}"), f"({VERSION}+vendored-3)"))
        check("check: the rebuilt recipes are in form", v.check(CFG, root), [])
        v.update(CFG, root, index_with(crcmod="1.8"), no_requires, NOW)
        v.release(CFG, root)
        check("release: a new release's tarball has no suffix, and is built from the pins",
              (spec_parts((root / CFG["fedora"]).read_text())[0], spec_parts((root / CFG["opensuse"]).read_text())[0],
               (root / CFG["built"]).read_bytes() == (root / CFG["pins"]).read_bytes()), (None, None, True))


# (a crash in there is a case that disagrees, not the end of the run)
check("rebuild and release: the cases run through", outcome(rebuild_cases), None)

with scratch() as root:
    v.update(CFG, root, index_with(bitarray=NEXT), no_requires, NOW)
    fed = root / CFG["fedora"]
    fed.write_text(fed.read_text().replace("%global vendorrev %{nil}", "%global vendorrev -2"))
    check("rebuild: the specs disagree -> stop", outcome(v.rebuild, CFG, root, NOW), "Stop")

with scratch() as root:
    v.update(CFG, root, index_with(bitarray=NEXT), no_requires, NOW)
    cl = root / CFG["debian"] / "debian/changelog"
    cl.write_text(cl.read_text().replace("+vendored-1)", "+vendored-x)", 1))
    before = (root / CFG["fedora"]).read_bytes()
    check("rebuild: a Debian changelog of another form -> stop, nothing rewritten",
          (outcome(v.rebuild, CFG, root, NOW), (root / CFG["fedora"]).read_bytes() == before), ("Stop", True))


# ----------------------------------------------------------------------- check

def probs_after(mutate):
    with scratch() as root:
        mutate(root)
        r = outcome(v.check, CFG, root)
        return len(r) if isinstance(r, list) else r


def edit(rel, old, new):
    def do(root):
        text = (root / rel).read_text()
        assert old in text, (rel, old)
        (root / rel).write_text(text.replace(old, new, 1))
    return do


check("check: the recipes as committed", v.check(CFG, ROOT), [])
check("check: a pin line of another form -> 1", probs_after(edit(CFG["pins"], "==", " == ")), 1)
check("check: a name twice -> 1", probs_after(lambda r: (r / CFG["pins"]).write_text(
    (r / CFG["pins"]).read_text() * 2)), 1)
check("check: no marker -> 1", probs_after(lambda r: (r / CFG["built"]).unlink()), 1)
check("check: Source0 without the suffix -> 1",
      probs_after(edit(CFG["opensuse"], "%{version}%{vendorrev}/", "%{version}/")), 1)
minus_one = [edit(CFG[k], "%global vendorrev %{nil}", "%global vendorrev -1") for k in ("fedora", "opensuse")]
check("check: vendorrev -1 is no form -> 1", probs_after(lambda r: [e(r) for e in minus_one]), 1)
# Every dependency upstream declares, but the one the distribution brings.
shell = (ROOT / "scripts/python-vendor-tarball.sh").read_text()
requires = re.search(r'REQUIRES="([^"]+)"', shell)[1].split()
check("the pins are upstream's requirements without requests",
      sorted(NAMES), sorted(re.split(r"[<>=]", r)[0] for r in requires if r != "requests"))


# ------------------------------------------------------- the tarball's name
def reltag(spec_edit, version):
    """The release tag python-vendor-tarball.sh would publish for `version`: its own lines, run in a scratch tree."""
    with scratch() as root:
        spec_edit(root)
        lines = shell.split("\n")
        start = lines.index("# Another tarball of a release the recipes already name, or the first one of a")
        stop = lines.index("PKG_REPO=\"gmipf/packaging-media-preservation\"")
        tag_line = next(x for x in lines if x.strip().startswith("RELTAG="))
        script = "\n".join(["set -euo pipefail", f"ROOT={root} TOOL=greaseweazle VERSION={version}",
                            *lines[start:stop], tag_line.strip(), 'echo "$RELTAG"'])
        return subprocess.run(["bash", "-c", script], capture_output=True, text=True).stdout.strip()


set_rev = edit(CFG["fedora"], "%global vendorrev %{nil}", "%global vendorrev -2")
check("tarball: the release the specs name, first tarball", reltag(lambda r: None, VERSION),
      f"greaseweazle-vendored-{VERSION}")
check("tarball: ... its second", reltag(set_rev, VERSION), f"greaseweazle-vendored-{VERSION}-2")
check("tarball: a new release has no suffix, whatever the spec still says", reltag(set_rev, "9.9"),
      "greaseweazle-vendored-9.9")


# ------------------------------------------------------------- the watcher
workflow = (ROOT / ".github/workflows/watch-greaseweazle.yml").read_text(encoding="utf-8")
steps = {m[1]: m[0] for m in re.finditer(r"(?m)^      - name: (.+)\n(?:(?!^      - ).*\n?)*", workflow)}


def step(part):
    hits = [s for s in steps.values() if part in s]
    return hits[0] if len(hits) == 1 else ""


def condition(part):
    m = re.search(r"(?m)^        if: (.*)$", step(part))
    return m[1] if m else None


order = [list(steps.values()).index(step(p)) for p in (
    "vendor-pins.py update", "cmp -s fedora/greaseweazle/vendor-pins", "vendor-pins.py rebuild",
    "--publish", "gen-deb.sh greaseweazle\n          # Downloads", "greaseweazle-build.sh", "git commit -m")
    if step(p)]
check("watcher: update, compare, rebuild, publish, name, build, commit -- in this order",
      (len(order), order == sorted(order)), (7, True))
check("watcher: PyPI trouble does not stop the run, and the pins are looked at every time",
      ("continue-on-error: true" in step("vendor-pins.py update"), condition("vendor-pins.py update"),
       condition("cmp -s")), (True, None, None))
check("watcher: only the pins' own release rebuilds",
      condition("vendor-pins.py rebuild"), "steps.deps.outputs.stale && !steps.check.outputs.tag")
check("watcher: publish and build for a release or for new pins",
      (condition("--publish"), condition("greaseweazle-build.sh")),
      ("steps.check.outputs.tag || steps.deps.outputs.stale",) * 2)
check("watcher: a new release resets the suffix", "vendor-pins.py release greaseweazle" in step("opensuse-bump.sh"),
      True)
check("watcher: the commit and the COPR trigger follow new pins too",
      ('if [ -n "$TAG$STALE" ]; then' in step("git commit -m"), '[ -n "$TAG$STALE" ] || exit 0' in step("git commit -m")),
      (True, True))
check("watcher: what is left behind turns the run red", condition("::error::vendor-pins.py failed"),
      "steps.pins.outcome == 'failure'")


# ------------------------------------------------------------------- main
def run_main(*args):
    err = io.StringIO()
    with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
        rc = outcome(v.main, ["vendor-pins.py", *args])
    return rc


check("main: check on the committed tree", run_main("check", "greaseweazle"), 0)
check("main: an unknown tool -> usage", run_main("check", "gw"), 2)
check("main: an unknown command -> usage", run_main("bump", "greaseweazle"), 2)
for rc_want, newer in ((0, {}), (1, {"bitarray": "99.0"})):
    with scratch() as root:
        real = v.ROOT, v.pypi.simple_index, v.pypi.release_requires
        v.ROOT, v.pypi.simple_index, v.pypi.release_requires = root, index_with(**newer), no_requires
        try:
            check(f"main: update exit {rc_want} for {newer or 'nothing'}", run_main("update", "greaseweazle"), rc_want)
        finally:
            v.ROOT, v.pypi.simple_index, v.pypi.release_requires = real

print(f"\n{failures} of the cases above disagree" if failures else "\nall cases agree")
sys.exit(1 if failures else 0)

#!/usr/bin/env python3
"""Decision tests for brew-pypi.py -- run in CI on every push (check-repo.yml).

The functions under test are the script's own, unmodified, on the real
Formula/greaseweazle.rb edited in memory; PyPI and Homebrew's formula API are
replaced by fakes, and so is urlopen for the retries. Nothing goes on the
network. Exit 1 if any case disagrees. BREWPYPI=<path> runs the cases against
another copy of the script.
"""
import contextlib
import datetime
import http.client
import importlib.util
import io
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.error

sys.dont_write_bytecode = True
HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
spec = importlib.util.spec_from_file_location("brewpypi", os.environ.get("BREWPYPI", HERE / "brew-pypi.py"))
p = importlib.util.module_from_spec(spec)
spec.loader.exec_module(p)

failures = 0


def check(label, got, want):
    global failures
    ok = got == want
    failures += not ok
    print(f"{'ok  ' if ok else 'FAIL'} {label}: {got!r}" + ("" if ok else f" (expected {want!r})"))


def outcome(fn, *args, **kw):
    try:
        return fn(*args, **kw)
    except Exception as e:
        return type(e).__name__


# --- specifiers, markers, requirements -------------------------------------------
check("satisfies: >= with trailing zeros", p.satisfies("2.8.0", ">=2.8"), True)
check("satisfies: two clauses, inside", p.satisfies("2.8.0", "<3,>=1.21.1"), True)
check("satisfies: two clauses, upper bound", p.satisfies("3.0", "<3,>=1.21.1"), False)
check("satisfies: ~=2.28.1 admits 2.28.5", p.satisfies("2.28.5", "~=2.28.1"), True)
check("satisfies: ~=2.28.1 refuses 2.29", p.satisfies("2.29", "~=2.28.1"), False)
check("satisfies: ~=2.0 admits 2.9", p.satisfies("2.9", "~=2.0"), True)
check("satisfies: ~=2.0 refuses 3.0", p.satisfies("3.0", "~=2.0"), False)
check("satisfies: ==3.* admits 3.22", p.satisfies("3.22", "==3.*"), True)
check("satisfies: !=1.5.* refuses 1.5.7", p.satisfies("1.5.7", "!=1.5.*,>=1.5.6"), False)
check("satisfies: empty specifier admits anything", p.satisfies("0.1", ""), True)
check("satisfies: Python 3.15 is above 3.9 (numbers, not text)", p.satisfies("3.15", ">=3.9"), True)
check("satisfies: === is not guessed", outcome(p.satisfies, "1", "===1"), "Stop")
check("satisfies: a pre-release bound is not guessed", outcome(p.satisfies, "1.0", ">=1.0a1"), "Stop")
check("satisfies: ~= with one number is not guessed", outcome(p.satisfies, "2", "~=2"), "Stop")

check("marker: python_version", p.marker_applies('python_version >= "3.9"', "3.15"), True)
check("marker: another platform", p.marker_applies('sys_platform == "win32"', "3.15"), False)
check("marker: and", p.marker_applies('implementation_name == "cpython" and python_version < "3.10"', "3.15"),
      False)
check("marker: behind an extra", p.marker_applies('extra == "socks"', "3.15"), None)
check("marker: the architecture differs between Macs -> stop",
      outcome(p.marker_applies, 'platform_machine == "x86_64"', "3.15"), "Stop")
check("marker: or -> stop", outcome(p.marker_applies, 'python_version < "3.10" or sys_platform == "win32"', "3.15"),
      "Stop")
check("marker: parentheses -> stop", outcome(p.marker_applies, '(python_version < "3.10")', "3.15"), "Stop")

check("requirement: name normalised, specifier kept",
      p.requirement("charset_normalizer<4,>=2"), ("charset-normalizer", "<4,>=2", None))
check("requirement: with a marker", p.requirement('PySocks!=1.5.7,>=1.5.6; extra == "socks"'),
      ("pysocks", "!=1.5.7,>=1.5.6", 'extra == "socks"'))
check("requirement: old style in parentheses", p.requirement('chardet (<6,>=3.0.2) ; extra == "x"'),
      ("chardet", "<6,>=3.0.2", 'extra == "x"'))
check("requirement: extras outside an extra -> stop", outcome(p.requirement, "requests[socks]>=2"), "Stop")
check("requirement: a direct url -> stop", outcome(p.requirement, "x @ https://example.org/x.tar.gz"), "Stop")

# --- picking a release --------------------------------------------------------------
NOW = datetime.datetime(2026, 12, 15, 12, 0, tzinfo=datetime.UTC)
OLD, FRESH = "2026-12-01T08:00:00.123456Z", "2026-12-15T08:00:00Z"


def sdist(stem, uploaded=OLD, yanked=False, rp=None, url=None):
    fn = stem + ".tar.gz"
    return {"filename": fn, "url": url or f"https://files.pythonhosted.org/packages/ab/cd/{'e' * 60}/{fn}",
            "hashes": {"sha256": "ab" * 32}, "requires-python": rp, "upload-time": uploaded, "yanked": yanked}


def wheel(stem, uploaded=OLD):
    return dict(sdist(stem, uploaded), filename=stem + "-py3-none-any.whl")


def pick(files, reqs=(("", "test"),), python="3.15", status=None):
    j = {"files": files}
    if status:
        j["project-status"] = {"status": status}
    r = outcome(p.newest, "urllib3", list(reqs), python, lambda n: j, NOW)
    return r["version"] if isinstance(r, dict) else r


check("newest: the highest version, not the last listed",
      pick([sdist("urllib3-2.10.0"), sdist("urllib3-2.9.0")]), "2.10.0")
check("newest: a day's cooldown, as Homebrew's pip", pick([sdist("urllib3-2.8.0"), sdist("urllib3-2.8.1", FRESH)]),
      "2.8.0")
check("newest: yanked skipped", pick([sdist("urllib3-2.8.0"), sdist("urllib3-2.8.1", yanked="broken")]), "2.8.0")
check("newest: a pre-release skipped", pick([sdist("urllib3-2.8.0"), sdist("urllib3-3.0.0rc1")]), "2.8.0")
check("newest: a release with a wheel only skipped", pick([sdist("urllib3-2.8.0"), wheel("urllib3-2.8.1")]), "2.8.0")
check("newest: another project's sdist in the index skipped",
      pick([sdist("urllib3-2.8.0"), sdist("urllib3_secure_extra-9.0")]), "2.8.0")
check("newest: requires-python that leaves Python out skipped",
      pick([sdist("urllib3-2.8.0", rp=">=3.9"), sdist("urllib3-2.9.0", rp=">=3.16")]), "2.8.0")
check("newest: every requirement on it holds", pick([sdist("urllib3-1.26.20"), sdist("urllib3-2.8.0")],
                                                   reqs=[("<3", "a"), ("<2", "b")]), "1.26.20")
check("newest: nothing admissible -> stop", pick([sdist("urllib3-2.8.1", FRESH)]), "Stop")
check("newest: a project PyPI does not call active -> stop",
      pick([sdist("urllib3-2.8.0")], status="archived"), "Stop")
check("newest: an sdist url of another form -> stop",
      pick([sdist("urllib3-2.8.0", url="https://example.org/urllib3-2.8.0.tar.gz")]), "Stop")


def certifi(*pythons, stable="2026.11.20"):
    return lambda n: {"build_dependencies": ["python-setuptools"] + [f"python@{v}" for v in pythons],
                      "dependencies": [], "versions": {"stable": stable}}


CFG = p.FORMULAE["greaseweazle"]
check("python: kept while certifi still builds for it", outcome(p.python_for, CFG, "3.14", certifi("3.14", "3.15")), "3.14")
check("python: moved when certifi builds for one other", outcome(p.python_for, CFG, "3.14", certifi("3.15")), "3.15")
check("python: two others -> stop", outcome(p.python_for, CFG, "3.13", certifi("3.14", "3.15")), "Stop")
check("python: none -> stop", outcome(p.python_for, CFG, "3.15", certifi()), "Stop")

# --- following requirements ---------------------------------------------------------------
INDEX = {
    "requests": [sdist("requests-2.34.2", rp=">=3.9")],
    "charset-normalizer": [sdist("charset_normalizer-3.5.3"), sdist("charset_normalizer-4.0.0")],
    "idna": [sdist("idna-3.22")],
    "urllib3": [sdist("urllib3-2.8.0"), sdist("urllib3-2.8.1", FRESH)],
    "win-inet-pton": [sdist("win_inet_pton-1.1.0")],
    "pysocks": [sdist("PySocks-1.7.1")],
}
REQUIRES = {
    "requests": ["charset_normalizer<4,>=2", "idna<4,>=2.5", "urllib3<3,>=1.21.1", "certifi>=2017.4.17",
                 'PySocks!=1.5.7,>=1.5.6; extra == "socks"', 'win-inet-pton; sys_platform == "win32"'],
}


def resolve(roots=("requests",), requires=None, brew=None):
    brew = brew or certifi("3.15")
    cfg = dict(CFG, roots=list(roots))
    r = outcome(p.resolve, cfg, "3.15", lambda n: {"files": INDEX[n]},
                lambda n, v: (requires or REQUIRES).get(n, []), brew, NOW)
    return {k: v["version"] for k, v in r.items()} if isinstance(r, dict) else r


check("resolve: requests and its stack; certifi from its formula, extras and win32 left out", resolve(),
      {"requests": "2.34.2", "charset-normalizer": "3.5.3", "idna": "3.22", "urllib3": "2.8.0"})
check("resolve: Homebrew's certifi too old for a requirement -> stop",
      resolve(requires={"requests": ["certifi>=2099.1.1"]}), "Stop")
check("resolve: a requirement that comes after its package was picked -> stop",
      resolve(roots=("idna", "requests"), requires={"requests": ["idna<3"]}), "Stop")
check("resolve: a requirement on a release nobody has -> stop",
      resolve(requires={"requests": ["idna>=9"]}), "Stop")

# --- .postN releases are final ones ------------------------------------------------------
check("satisfies: a post release is above its release for <=", p.satisfies("2.8.1.post1", "<=2.8.1"), False)
check("satisfies: ... and not admitted by >", p.satisfies("2.8.1.post1", ">2.8.1"), False)
check("satisfies: > a post bound admits the next post", p.satisfies("2.8.1.post2", ">2.8.1.post1"), True)
check("satisfies: > admits the next release", p.satisfies("2.8.2.post1", ">2.8.1"), True)
check("satisfies: == does not match a post release", p.satisfies("2.8.1.post1", "==2.8.1"), False)
check("satisfies: == names a post release", p.satisfies("2.8.1.post1", "==2.8.1.post1"), True)
check("satisfies: ==2.8.* matches a post release", outcome(p.satisfies, "2.8.1.post1", "==2.8.*"), True)
check("satisfies: ~= a post bound keeps the release's prefix", outcome(p.satisfies, "2.9", "~=2.8.post1"), True)
check("satisfies: ~=2.8.1 admits a post release", p.satisfies("2.8.1.post1", "~=2.8.1"), True)
check("satisfies: a post bound with .* is not guessed", outcome(p.satisfies, "2.8", "==2.8.post1.*"), "Stop")
check("vkey: release < post < next release",
      p.vkey("2.8.1") < p.vkey("2.8.1.post1") < p.vkey("2.8.1.post10") < p.vkey("2.8.2"), True)
check("newest: a post release with an sdist is taken",
      pick([sdist("urllib3-2.8.1"), sdist("urllib3-2.8.1.post1")]), "2.8.1.post1")
check("newest: the next release is above a post release",
      pick([sdist("urllib3-2.8.2"), sdist("urllib3-2.8.1.post1")]), "2.8.2")


# --- a newer release this script cannot take is named -------------------------------------
def left(files, chosen="2.8.1", reqs=(("", "test"),), python="3.15"):
    r = outcome(p.unreachable, "urllib3", {"version": chosen}, list(reqs), python, {"files": files}, NOW)
    return [x.split()[1] for x in r] if isinstance(r, list) else r


HAVE = sdist("urllib3-2.8.1")
check("left: nothing newer", left([HAVE, sdist("urllib3-2.8.0")]), [])
check("left: a newer wheel-only release", left([HAVE, wheel("urllib3-2.8.2")]), ["2.8.2"])
check("left: an older wheel-only release is none", left([HAVE, wheel("urllib3-2.8.0")]), [])
check("left: a macOS wheel counts",
      left([HAVE, dict(wheel("urllib3-2.8.2"), filename="urllib3-2.8.2-cp315-cp315-macosx_11_0_arm64.whl")]),
      ["2.8.2"])
check("left: a compressed tag set with macOS counts",
      left([HAVE, dict(wheel("urllib3-2.8.2"),
                       filename="urllib3-2.8.2-py3-none-manylinux_2_17_x86_64.macosx_11_0_arm64.whl")]), ["2.8.2"])
check("left: a Windows-only wheel is no release for a Mac",
      left([HAVE, dict(wheel("urllib3-2.8.2"), filename="urllib3-2.8.2-py3-none-win_amd64.whl")]), [])
check("left: only a .zip sdist", left([HAVE, dict(sdist("urllib3-2.8.2"), filename="urllib3-2.8.2.zip")]), ["2.8.2"])
check("left: a newer release with a .tar.gz sdist is the picker's business",
      left([HAVE, sdist("urllib3-2.8.2"), wheel("urllib3-2.8.2")]), [])
check("left: a newer release with a .tar.gz sdist still cooling is not named",
      left([HAVE, wheel("urllib3-2.8.2"), sdist("urllib3-2.8.2", FRESH)]), [])
check("left: a wheel-only release younger than the cooldown waits", left([HAVE, wheel("urllib3-2.8.2", FRESH)]), [])
check("left: a yanked one is none", left([HAVE, dict(wheel("urllib3-2.8.2"), yanked="x")]), [])
LATER = "2026-12-05T08:00:00Z"
check("left: a pre-release is none", left([HAVE, wheel("urllib3-3.0.0rc1", LATER), wheel("urllib3-3.0.0.dev1", LATER),
                                          wheel("urllib3-3.0.0b2", LATER),
                                          wheel("urllib3-3.0.0.post1.dev1", LATER)]), [])
check("left: one a requirement excludes is none", left([HAVE, wheel("urllib3-3.0")], reqs=[("<3", "a")]), [])
check("left: one requires-python excludes is none",
      left([HAVE, dict(wheel("urllib3-2.8.2"), **{"requires-python": ">=3.16"})]), [])
check("left: another project's wheel is none", left([HAVE, wheel("urllib3_secure_extra-9.0")]), [])
check("left: a form this script cannot compare, uploaded later", left(
    [HAVE, sdist("urllib3-1!1.0", "2026-12-05T08:00:00Z")]), ["1!1.0"])
check("left: a form this script cannot compare, older than ours", left(
    [HAVE, sdist("urllib3-2004d", "2004-01-01T00:00:00Z")]), [])


def resolve_left(index):
    skipped = []
    cfg = dict(CFG, roots=["idna"])
    r = outcome(p.resolve, cfg, "3.15", lambda n: {"files": index[n]}, lambda n, v: [], certifi("3.15"), NOW, skipped)
    return r["idna"]["version"] if isinstance(r, dict) else r, [x.split()[1] for x in skipped]


check("resolve: the release left behind is reported, the pick stands",
      resolve_left({"idna": [sdist("idna-3.22"), wheel("idna-3.23")]}), ("3.22", ["3.23"]))
# idna is picked before requests is asked for what it requires.
late = []
p.resolve(dict(CFG, roots=["idna", "requests"]), "3.15", lambda n: {"files": {
    "idna": [sdist("idna-3.22"), wheel("idna-4.0")], "requests": [sdist("requests-2.34.2")]}[n]},
    lambda n, v: ["idna<4"] if n == "requests" else [], certifi("3.15"), NOW, late)
check("resolve: a requirement found after the pick still excludes the release", late, [])


# --- main: what can move is written, then the run is red --------------------------------------
def run_main(files_of):
    with tempfile.TemporaryDirectory() as t:
        tree = pathlib.Path(t)
        (tree / "Formula").mkdir()
        (tree / "scripts").mkdir()
        shutil.copyfile(ROOT / "Formula/greaseweazle.rb", tree / "Formula/greaseweazle.rb")
        subprocess.run(["git", "-C", t, "init", "-q"], check=True)
        real = (p.simple_index, p.release_requires, p.brew_formula, p.__file__, os.getcwd())
        p.simple_index = lambda n: {"files": files_of(n)}
        p.release_requires = lambda n, v: REQUIRES.get(n, [])
        p.brew_formula = certifi(p.PY_DEP.findall((tree / "Formula/greaseweazle.rb").read_text())[0])
        p.__file__ = str(tree / "scripts" / "brew-pypi.py")
        out, err = io.StringIO(), io.StringIO()
        try:
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                rc = outcome(p.main, ["brew-pypi.py", "--write", "greaseweazle"])
        finally:
            p.simple_index, p.release_requires, p.brew_formula, p.__file__ = real[:4]
            os.chdir(real[4])
        return rc, out.getvalue(), err.getvalue(), (tree / "Formula/greaseweazle.rb").read_text(encoding="utf-8")


TODAY = {b[2]: p.PYPI_URL.fullmatch(b[3]).group(1).rpartition("-")[2]
         for b in p.blocks((ROOT / "Formula/greaseweazle.rb").read_text(encoding="utf-8"))}
NEWER = {"requests": [sdist("requests-99.0")], "charset-normalizer": [sdist("charset_normalizer-3.9")],
         "idna": [sdist("idna-3.99")], "urllib3": [sdist("urllib3-2.9"), wheel("urllib3-2.10")]}
rc, out, err, written = run_main(lambda n: NEWER[n])
check("main: a release out of reach -> exit 1, naming it", (rc, "urllib3 2.10 is not taken" in err), (1, True))
check("main: ... with everything else written", ("requests-99.0" in written, "urllib3-2.9.tar.gz" in written,
                                                f"requests {TODAY['requests']} -> 99.0" in out), (True, True, True))
rc, out, err, written = run_main(lambda n: NEWER[n][:1])
check("main: nothing out of reach -> exit 0", (rc, err), (0, ""))

# The watcher commits what was written although the step failed, and ends red.
workflow = (ROOT / ".github/workflows/watch-greaseweazle.yml").read_text(encoding="utf-8")
check("watcher: brew-pypi's failure does not stop the commit, and ends the job red",
      ("        id: pypi\n        if: ${{ !cancelled() }}\n        continue-on-error: true\n" in workflow,
       "        if: always() && steps.pypi.outcome == 'failure'\n" in workflow), (True, True))

# --- the formula's form ---------------------------------------------------------------------
committed = (ROOT / "Formula/greaseweazle.rb").read_text(encoding="utf-8")
check("form: the committed formula", p.check_form(CFG, committed), [])
# The cases below start from the formula without its revision line: the watcher
# writes one whenever PyPI moves under the same release, the next release drops it.
gw = p.REVISION.sub("", committed)
# ... and from the release's first tarball (vendor-pins.py names a later one -2).
gw = re.sub(r"(greaseweazle-vendored-[0-9.]+)-\d+/", r"\1/", gw)
assert not p.REVISION.search(gw), "fixtures did not apply"
bl = p.blocks(gw)
names = [b[2] for b in bl]
lines = gw.split("\n")


def block_text(b):
    return "\n".join(lines[b[0]:b[1] + 1])


first, second = block_text(bl[0]), block_text(bl[1])
# (not "@@": the patch after __END__ has hunk headers)
swapped = gw.replace(first, "\0").replace(second, first).replace("\0", second)
renamed = gw.replace(f'resource "{names[1]}" do', 'resource "zz-other" do')
noroot = gw.replace(block_text(bl[names.index("requests")]) + "\n\n", "")
as_res = gw.replace(f'resource "{names[0]}" do', 'resource "certifi" do')
nodep = gw.replace('  depends_on "certifi"\n', "")
otherpy = gw.replace('"python3.', '"python3.1', 1)
gap = gw.replace(first + "\n", first + "\n\n", 1)
outside = gw.replace("  # Drops td0_lzss.c", "  # see https://files.pythonhosted.org/\n  # Drops td0_lzss.c", 1)
extra = gw.replace(first, first.replace("  end", "    version \"1\"\n  end"), 1)
fixtures = [swapped, renamed, noroot, as_res, nodep, otherpy, gap, outside, extra]
assert len(names) >= 3 and len({gw, *fixtures}) == len(fixtures) + 1, "fixtures did not apply"


def findings(text):
    r = outcome(p.check_form, CFG, text)
    return len(r) if isinstance(r, list) else r


check("form: resources not sorted", findings(swapped), 1)
check("form: a resource named for another project", findings(renamed), 2)  # and no longer sorted
check("form: no resource for a root", findings(noroot), 1)
check("form: certifi as a resource", findings(as_res), 2)  # and named for another project
check("form: no depends_on for certifi", findings(nodep), 1)
check("form: install on another Python than depends_on", findings(otherpy), 1)
check("form: two blank lines between resources", findings(gap), 1)
check("form: PyPI named outside a resource block -> stop", findings(outside), "Stop")
check("form: a resource block with another line -> stop", findings(extra), "Stop")


def fake_pick(name, version):
    return {"version": version, "sha256": "cd" * 32,
            "url": f"https://files.pythonhosted.org/packages/ab/cd/{'e' * 60}/{name.replace('-', '_')}-{version}.tar.gz"}


chosen = {"urllib3": fake_pick("urllib3", "9.0"), "idna": fake_pick("idna", "9.1"),
          "requests": fake_pick("requests", "9.2"), "charset-normalizer": fake_pick("charset-normalizer", "9.3")}
moved = p.rewrite(gw, chosen, "3.99")
check("rewrite: in the form --check wants", p.check_form(CFG, moved), [])
check("rewrite: resources in name order", [b[2] for b in p.blocks(moved)], sorted(chosen))
check("rewrite: the Python moves everywhere", (moved.count('"python@3.99"'), "python3.15" in moved,
                                               moved.count('"python3.99"') >= 1), (1, False, True))
check("rewrite: the rest of the formula untouched",
      [x for x in moved.split("\n") if "pythonhosted" not in x and "sha256" not in x and "python" not in x],
      [x for x in gw.split("\n") if "pythonhosted" not in x and "sha256" not in x and "python" not in x])
check("rewrite: the same picks give the same formula", p.rewrite(gw, {b[2]: {
    "url": b[3], "sha256": b[4]} for b in bl}, p.PY_DEP.findall(gw)[0]), gw)
noblock = "\n".join(x for i, x in enumerate(lines) if not any(b[0] <= i <= b[1] for b in bl))
check("rewrite: no resource to replace -> stop", outcome(p.rewrite, noblock, chosen, "3.15"), "Stop")

# --- revision against the committed formula --------------------------------------------------


def rev(text):
    r = p.REVISION.findall(text)
    return int(r[0]) if len(r) == 1 else (0 if not r else r)


once = p.revise(moved, gw)
lic = next(i for i, x in enumerate(once.split("\n")) if x.startswith("  license "))
check("revision: resources moved under the same url -> 1", rev(once), 1)
check("revision: ... right after license", once.split("\n")[lic + 1], "  revision 1")
check("revision: a second run against the same HEAD writes the same", p.revise(once, gw), once)
check("revision: nothing moved -> the formula as it is", p.revise(gw, gw), gw)
base2 = p.revise(gw.replace("  license ", "  revision 2\n  license ", 1), gw.replace("  license ", "  revision 2\n  license ", 1))
check("revision: counted up from HEAD's", rev(p.revise(moved, base2)), 3)
check("revision: HEAD's kept when nothing moved", rev(p.revise(gw, base2)), 2)
TARBALL = re.search(r'greaseweazle-vendored-([0-9.]+)/greaseweazle-\1-vendored', gw)
assert TARBALL, "fixtures did not apply"
newrel = moved.replace(TARBALL[0], "greaseweazle-vendored-9.9/greaseweazle-9.9-vendored")
check("revision: a new release (another file) -> none", rev(p.revise(newrel.replace(
    "  license ", "  revision 2\n  license ", 1), base2)), 0)
# brew-sync.py moved the url to another tarball of the same release, and counted up.
redo = gw.replace(TARBALL[0], f"greaseweazle-vendored-{TARBALL[1]}-2/greaseweazle-{TARBALL[1]}-vendored")
redo = redo.replace("  license ", "  revision 3\n  license ", 1)
check("revision: the same release from another tarball keeps brew-sync's count", rev(p.revise(redo, base2)), 3)
check("revision: ... also when the resources move in the same run",
      rev(p.revise(p.rewrite(redo, chosen, "3.99"), base2)), 3)
check("revision: a new formula (nothing committed) -> left as it is", p.revise(moved, None), moved)
check("changes: one line per move", p.changes(gw, p.revise(p.rewrite(gw, dict(
    {b[2]: {"url": b[3], "sha256": b[4]} for b in bl}, urllib3=fake_pick("urllib3", "9.0")), p.PY_DEP.findall(gw)[0]), gw)),
      [f"urllib3 {p.PYPI_URL.fullmatch(bl[names.index('urllib3')][3]).group(1).rpartition('-')[2]} -> 9.0",
       "revision none -> 1"])

# --- fetching: what may be transient is tried three times -------------------------------------
calls = []


def fake_urlopen(*results):
    seq = list(results)

    def opener(req, timeout):
        calls.append(req.full_url)
        r = seq.pop(0)
        if isinstance(r, Exception):
            raise r
        return io.BytesIO(r)
    return opener


def fetch(*results):
    calls.clear()
    real_open, real_sleep = p.urllib.request.urlopen, p.time.sleep
    p.urllib.request.urlopen, p.time.sleep = fake_urlopen(*results), lambda s: None
    try:
        return outcome(p.fetch_json, "https://pypi.org/simple/x/"), len(calls)
    finally:
        p.urllib.request.urlopen, p.time.sleep = real_open, real_sleep


def http_error(code):
    return urllib.error.HTTPError("https://pypi.org/simple/x/", code, "x", {}, None)


check("fetch: a body cut short, then whole", fetch(http.client.IncompleteRead(b"{"), b'{"a": 1}'), ({"a": 1}, 2))
check("fetch: a refused connection, then an answer", fetch(ConnectionRefusedError(), b"{}"), ({}, 2))
check("fetch: HTTP 404 is no glitch -> stop at once", fetch(http_error(404)), ("Stop", 1))
check("fetch: HTTP 503 three times -> stop", fetch(http_error(503), http_error(503), http_error(503)), ("Stop", 3))
check("fetch: timeouts three times -> stop", fetch(TimeoutError(), TimeoutError(), TimeoutError()), ("Stop", 3))

print(f"\n{failures} of the cases above disagree" if failures else "\nall cases agree")
sys.exit(1 if failures else 0)

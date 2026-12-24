#!/usr/bin/env python3
"""Decision tests for obs-health.py -- run before every check in CI.

The judging functions are the code under test, unmodified; OBS is replaced by
XML fixtures (and once by a file:// "server"), git by fixed versions. Exit 1 if
any case disagrees.

Each group was seen to fail against a deliberately broken copy of the script
(2026-10-13, OBSH=<copy>): comparing with the newest version on main instead of
the one GRACE ago, dropping the Rust-floor expectation, and accepting any
filename that starts with the package name.
"""
import contextlib
import gzip
import importlib.util
import io
import os
import pathlib
import sys
import tempfile
import time
import urllib.error
import xml.etree.ElementTree as ET

sys.dont_write_bytecode = True
HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))  # rust_targets.py, also for an OBSH=<copy> elsewhere
spec = importlib.util.spec_from_file_location("obsh", os.environ.get("OBSH", HERE / "obs-health.py"))
h = importlib.util.module_from_spec(spec)
spec.loader.exec_module(h)

failures = 0


def check(label, got, want):
    global failures
    ok = got == want
    failures += not ok
    print(f"{'ok  ' if ok else 'FAIL'} {label}: {got!r}" + ("" if ok else f" (expected {want!r})"))


# --- versions -----------------------------------------------------------------
V = [
    ("OBS has main's version", ("1.2", "1.2", "1.2"), "ok"),
    ("OBS ahead of main", ("1.3", "1.2", "1.2"), "ERROR"),
    ("nothing published, package new on main", (None, "1.2", None), "wait"),
    ("nothing published, package older than GRACE", (None, "1.2", "1.2"), "ERROR"),
    ("behind on a bump younger than GRACE", ("1.1", "1.2", "1.1"), "wait"),
    ("behind, package itself younger than GRACE", ("1.1", "1.2", None), "wait"),
    ("behind on a version main had GRACE ago (bumps keep coming)", ("1.0", "1.2", "1.1"), "ERROR"),
    ("behind, main unchanged for longer than GRACE", ("1.1", "1.2", "1.2"), "ERROR"),
    ("rolling snapshot behind its release (~ sorts first)", ("3.11.0~2026.a", "3.11.0", "3.11.0"), "ERROR"),
    ("release ahead of main's pre-release (~)", ("6.0.0", "6.0.0~beta.2", "6.0.0~beta.2"), "ERROR"),
    ("newer snapshot on main within GRACE", ("3.11.0~20261012.a", "3.11.0~20261013.b", "3.11.0~20261012.a"),
     "wait"),
]
for label, (have, want, old), expect in V:
    check(f"version: {label}", h.judge_version(have, want, old)[0], expect)


# --- targets ------------------------------------------------------------------
# One column per Rust package (2026-12-15): xUbuntu_22.04 is below
# redumper-gui's floor and above ps3dec's.
INV = {"redumper-gui": {"16.0": "ship", "Debian_13": "ship", "Debian_12": "out", "xUbuntu_22.04": "out"},
       "ps3dec": {"16.0": "ship", "Debian_13": "ship", "Debian_12": "out", "xUbuntu_22.04": "ship"}}
REPOS = sorted(INV["redumper-gui"])
PKGS = ["mpf", "ps3dec", "redumper-gui"]


def result(*rows):
    """rows: (repo, arch, pkg, code)"""
    root = ET.Element("resultlist")
    by = {}
    for repo, arch, pkg, code in rows:
        if (repo, arch) not in by:
            by[(repo, arch)] = ET.SubElement(root, "result", repository=repo, arch=arch)
        ET.SubElement(by[(repo, arch)], "status", package=pkg, code=code)
    return root


def base(override=None):
    rows = {(r, a, p): "succeeded" for r in REPOS for a in ("x86_64", "aarch64") for p in PKGS}
    rows.update(override or {})
    return result(*[(r, a, p, c) for (r, a, p), c in rows.items()])


BOTH = {"deb": {"x86_64", "aarch64"}, "rpm": {"x86_64", "aarch64"}}
RECIPES = {p: BOTH for p in PKGS + ["dreamdump"]}


def errors(doc, inv=INV, pkgs=PKGS, recipes=RECIPES):
    counts, err, exp = h.judge_targets(doc, inv, pkgs, recipes)
    return len(err), len(exp)


T = [
    ("all succeeded", base(), (0, 0)),
    ("disabled below the floor and building are not errors",
     base({("Debian_12", "x86_64", "redumper-gui"): "disabled", ("16.0", "x86_64", "mpf"): "building"}), (0, 0)),
    ("failed build", base({("Debian_13", "aarch64", "mpf"): "failed"}), (1, 0)),
    ("broken (_service could not run)", base({("16.0", "x86_64", "mpf"): "broken"}), (1, 0)),
    ("redumper-gui unresolvable below the Rust floor",
     base({("Debian_12", "x86_64", "redumper-gui"): "unresolvable"}), (0, 1)),
    ("redumper-gui unresolvable on a shipped target",
     base({("Debian_13", "x86_64", "redumper-gui"): "unresolvable"}), (1, 0)),
    ("another package unresolvable below the Rust floor",
     base({("Debian_12", "x86_64", "mpf"): "unresolvable"}), (1, 0)),
    ("ps3dec unresolvable below ITS floor", base({("Debian_12", "x86_64", "ps3dec"): "unresolvable"}), (0, 1)),
    ("ps3dec unresolvable where only redumper-gui is out",
     base({("xUbuntu_22.04", "aarch64", "ps3dec"): "unresolvable"}), (1, 0)),
    ("redumper-gui unresolvable where only ps3dec ships",
     base({("xUbuntu_22.04", "aarch64", "redumper-gui"): "unresolvable"}), (0, 1)),
    # Below the floor the resolver refuses the recipe, and THAT is the expected
    # state. A build that started and failed there got past a floor literal
    # that should have stopped it: msrv-sync's half did not happen.
    ("redumper-gui FAILED below its floor (the resolver let it through)",
     base({("Debian_12", "x86_64", "redumper-gui"): "failed"}), (1, 0)),
    ("redumper-gui broken below its floor (_service, not the floor)",
     base({("Debian_12", "x86_64", "redumper-gui"): "broken"}), (1, 0)),
]
for label, doc, expect in T:
    check(f"targets: {label}", errors(doc), expect)
check("targets: a package on main that OBS does not build", errors(base(), pkgs=PKGS + ["dreamdump"]), (1, 0))
check("targets: OBS builds a package main does not have", errors(base(), pkgs=["mpf", "ps3dec"]), (1, 0))
check("targets: TSV names a repository OBS does not build",
      errors(base(), inv={**INV, "ps3dec": {**INV["ps3dec"], "xUbuntu_99.04": "ship"}}), (1, 0))
check("targets: empty result (no package, 3 missing, 4 unknown TSV rows)", errors(result()), (8, 0))

# What each target should build (2026-12-23): off where the recipe builds is red.
check("expected: a ship target disabled", errors(base({("Debian_13", "x86_64", "redumper-gui"): "disabled"})), (1, 0))
check("expected: a lost enable on a non-Rust package", errors(base({("Debian_13", "x86_64", "mpf"): "disabled"})),
      (1, 0))
check("expected: excluded on an arch the recipe builds",
      errors(base({("16.0", "aarch64", "mpf"): "excluded"})), (1, 0))
AMD = {**RECIPES, "mpf": {"deb": {"x86_64"}, "rpm": {"x86_64"}}}
check("expected: excluded where the recipe's arch leaves it out",
      errors(base({("16.0", "aarch64", "mpf"): "excluded", ("Debian_13", "aarch64", "mpf"): "excluded"}), recipes=AMD),
      (0, 0))
check("expected: locked is off too", errors(base({("16.0", "x86_64", "mpf"): "locked"})), (1, 0))
check("expected: a package with no deb recipe expects nothing of deb repositories",
      errors(base({("Debian_13", "x86_64", "mpf"): "disabled", ("Debian_13", "aarch64", "mpf"): "disabled"}),
             recipes={**RECIPES, "mpf": {"rpm": {"x86_64", "aarch64"}}}), (0, 0))
gone = base()
gone[:] = [r for r in gone if r.get("arch") != "aarch64"]
check("expected: aarch64 gone from every repository", errors(gone), (4, 0))
unlisted = base()
for r in unlisted:
    if r.get("repository") == "Debian_13":
        r[:] = [s for s in r if s.get("package") != "mpf"]
check("expected: a package no longer listed in one repository", errors(unlisted), (2, 0))
new = base()
for r in [r for r in new if r.get("repository") == "Debian_13"]:
    n = ET.fromstring(ET.tostring(r))
    n.set("repository", "Debian_14")
    for s in n:
        s.set("code", "disabled")
    new.append(n)
check("expected: a new series nobody enabled (3 packages x 2 arches)", errors(new), (6, 0))
tw = base()
for r in [r for r in tw if r.get("repository") == "16.0"]:
    r.set("repository", "openSUSE_Tumbleweed")
    if r.get("arch") == "aarch64":
        r.set("repository", "openSUSE_Tumbleweed_ARM")
tw_inv = {p: {("openSUSE_Tumbleweed" if k == "16.0" else k): v for k, v in m.items()} for p, m in INV.items()}
check("expected: a repository with an _ARM sibling builds x86_64 only", errors(tw, inv=tw_inv), (0, 0))
fedora = base()
for r in [r for r in fedora if r.get("repository") == "16.0"]:
    n = ET.fromstring(ET.tostring(r))
    n.set("repository", "Fedora_44")
    fedora.append(n)
check("expected: a repository no rule covers", errors(fedora), (1, 0))

R = h.recipe_arches
check("recipe: Architecture lines join; all builds everywhere",
      R("Architecture: all\nArchitecture: amd64\n", None, "x"), {"deb": {"x86_64", "aarch64"}})
check("recipe: amd64 only", R("Architecture: amd64\n", "ExclusiveArch:  x86_64\n", "x"),
      {"deb": {"x86_64"}, "rpm": {"x86_64"}})
check("recipe: no recipe, nothing expected", R(None, None, "x"), {})
for label, control, spec in (("an architecture that is not ours", "Architecture: s390x\n", None),
                             ("no Architecture at all", "Source: x\n", None),
                             ("ExclusiveArch by macro", None, "ExclusiveArch: %{rust_arches}\n")):
    try:
        got = R(control, spec, "x")
    except ValueError:
        got = "ValueError"
    check(f"recipe refuses {label}", got, "ValueError")


# --- published version ----------------------------------------------------------
def binlist(*names):
    root = ET.Element("binarylist")
    for n in names:
        ET.SubElement(root, "binary", filename=n)
    return root


P = [
    ("own RPM among subpackages and the SRPM",
     binlist("_buildenv", "mpf-3.1~2.a-lp160.9.1.src.rpm", "mpf-cli-3.1~2.a-lp160.9.1.x86_64.rpm",
             "mpf-3.1~2.a-lp160.9.1.x86_64.rpm"), "mpf", "3.1~2.a"),
    ("a sibling package whose name extends ours", binlist("redumper-mpf-761-lp160.3.1.x86_64.rpm"), "redumper", None),
    ("sibling listed first, own RPM after it",
     binlist("redumper-mpf-761-lp160.3.1.x86_64.rpm", "redumper-760-lp160.2.1.x86_64.rpm"), "redumper", "760"),
    ("noarch", binlist("foo-1.0-1.1.noarch.rpm"), "foo", "1.0"),
    ("empty list", binlist(), "mpf", None),
]
for label, doc, pkg, expect in P:
    check(f"published: {label}", h.published(doc, pkg), expect)


# --- inventory: the TSV's spelling against OBS's repository names ----------------
# A one-entry alias list knew 16.0 only; Leap 16.1 is the case that broke it.
with tempfile.TemporaryDirectory() as tmp:
    tsv = pathlib.Path(tmp, "targets.tsv")
    tsv.write_text("# lane\ttarget\trustc\tvia\tmeasured\tnote\tredumper-gui\tps3dec\n"
                   "copr\tepel-8\t1.92\tdefault\t-\t-\tship\tship\n"
                   "obs\topenSUSE_Leap_16.0\t1.96\tdefault\t-\t-\tship\tship\n"
                   "obs\topenSUSE_Leap_16.1\t1.97\tdefault\t-\t-\tship\tship\n"
                   "obs\txUbuntu_24.04\t1.91\trustc-1.91\t-\t-\tout\tship\n")
    check("inventory: openSUSE_Leap_<v> is OBS's <v>, other names as they are; one map per package",
          h.inventory(str(tsv)),
          {"redumper-gui": {"16.0": "ship", "16.1": "ship", "xUbuntu_24.04": "out"},
           "ps3dec": {"16.0": "ship", "16.1": "ship", "xUbuntu_24.04": "ship"}})
    # The old layout (status in column 4) must not be read as "nothing ships".
    tsv.write_text("# lane\ttarget\trustc\tstatus\tmeasured\tnote\n"
                   "obs\txUbuntu_24.04\t1.75\tout\t-\t-\n")
    try:
        got = h.inventory(str(tsv))
    except ValueError as e:
        got = "ValueError" if "header" in str(e) else f"ValueError, but: {e}"
    check("inventory: a table in the old layout is refused, not misread", got, "ValueError")
check("obs_repo: Tumbleweed is not a Leap", h.obs_repo("openSUSE_Tumbleweed"), "openSUSE_Tumbleweed")


# --- an answer must be the document asked for -------------------------------------
with tempfile.TemporaryDirectory() as tmp:
    pathlib.Path(tmp, "html").write_text("<html><body>maintenance</body></html>\n")
    pathlib.Path(tmp, "cut").write_text('<resultlist state="x">\n  <result repository="16.0"')
    pathlib.Path(tmp, "good").write_text('<resultlist state="x"/>\n')
    saved, h.PUBLIC = h.PUBLIC, "file://" + tmp
    try:
        for name, expect in (("html", "ValueError"), ("cut", "ParseError"), ("missing", "URLError"),
                             ("good", "resultlist")):
            try:
                got = h.obs("/" + name, "resultlist").tag
            except Exception as e:  # the type IS the answer here
                got = type(e).__name__
            check(f"answer: {name}", got, expect)
    finally:
        h.PUBLIC = saved

# --- every target's version (2026-12-23) ----------------------------------------
def versrel(code="succeeded", version="2.0-9", repo="Debian_13", state=None):
    root = ET.Element("resultlist")
    r = ET.SubElement(root, "result", repository=repo, arch="x86_64")
    if state:
        r.set("state", state)
    ET.SubElement(r, "status", package="mpf", code=code, versrel=version)
    return root


def lag(doc, want="2.0", old="2.0", history=None, inv=INV, recipes=RECIPES):
    return len(h.judge_lag(doc, inv, recipes, {"mpf": (want, old)}, lambda *a: history))


for label, got, expect in (
        ("succeeded with main's version", lag(versrel()), 0),
        ("succeeded behind a version main had GRACE ago", lag(versrel(version="1.0-9")), 1),
        ("succeeded behind a bump younger than GRACE", lag(versrel(version="1.0-9"), old="1.0"), 0),
        ("a +vendored Debian version is main's", lag(versrel(version="2.0+vendored-9")), 0),
        ("blocked, the last build is main's version", lag(versrel("blocked"), history="2.0-3"), 0),
        ("blocked for ever: the last build is older", lag(versrel("blocked"), history="1.0-3"), 1),
        ("scheduled, never built there yet", lag(versrel("scheduled")), 0),
        ("failed is the targets block's finding", lag(versrel("failed", "1.0-1"), history="1.0-1"), 0),
        ("a broken repository", lag(versrel(state="broken")), 1),
        ("a Rust floor out cell is not compared",
         lag(versrel(version="1.0-1", repo="Debian_12"), inv={"mpf": {"Debian_12": "out"}}), 0)):
    check(f"lag: {label}", got, expect)


# --- the _service OBS runs (2026-12-23) -----------------------------------------
S = "<services><service name='download_url'/></services>"
OLD, DAY = "<services/>", 24 * 3600
for label, (on_obs, main_has, age), expect in (
        ("equal", (S, S, 999 * DAY), "ok"),
        ("equal but for the final newline", (S, S + "\n", 999 * DAY), "ok"),
        ("changed on main 2 h ago", (OLD, S, 2 * 3600), "wait"),
        ("never committed to OBS", (OLD, S, 3 * DAY), "ERROR")):
    check(f"_service: {label}", h.judge_service(on_obs, main_has, age)[0], expect)
with tempfile.TemporaryDirectory() as tmp:
    pathlib.Path(tmp, "html").write_text("<html>maintenance</html>\n")
    saved, h.PUBLIC = h.PUBLIC, "file://" + tmp
    try:
        try:
            got = h.obs_text("/html")
        except Exception as e:
            got = type(e).__name__
        check("_service: an answer that is none", got, "ValueError")
    finally:
        h.PUBLIC = saved

# --- what OBS built against what users get (2026-12-24) --------------------------
# First through main(): a rebuild of the same version that OBS has and the
# published repository does not. Every other part of the report is in order.
NOW = int(time.time())
HOUR = 3600
REBUILT, BEFORE = "mpf-2.0-lp160.1.2.x86_64.rpm", "mpf-2.0-lp160.1.1.x86_64.rpm"


READS = []


def run_main(listed):
    """main()'s exit status with git and OBS replaced; listed: what the
    published repository of 16.0 lists, or the error reading it raises."""
    status = ET.fromstring("<resultlist>" + "".join(
        f'<result repository="16.0" arch="{a}" state="published">'
        '<status package="mpf" code="succeeded" versrel="2.0-5"/></result>' for a in ("x86_64", "aarch64"))
        + "</resultlist>")
    built = ET.fromstring('<resultlist><result repository="16.0" arch="x86_64" state="published">'
                          f'<binarylist package="mpf"><binary filename="{REBUILT}" mtime="{NOW - 30 * HOUR}"/>'
                          "</binarylist></result></resultlist>")

    def fake_index(repo):
        READS.append("index")
        if isinstance(listed, Exception):
            raise listed
        return set(listed)

    def obs(path, tag):
        if path.endswith("view=binarylist"):
            READS.append("build result")
            return built
        if "_result" in path:
            return status
        return binlist(REBUILT)

    fakes = {"git": lambda *a: "." if "rev-parse" in a else "opensuse/mpf/_service" if a[0] == "ls-tree"
             else "0" if a[0] == "log" else "",
             "obs": obs, "obs_text": lambda path: "<services/>",
             "show": lambda ref, path: "<services/>" if path.endswith("_service")
             else "Name: mpf\n" if path.endswith(".spec") else None,
             "spec_version": lambda *a: "2.0", "inventory": lambda path: {},
             "served_files": fake_index}
    saved, cwd, out = {n: getattr(h, n, None) for n in fakes}, os.getcwd(), io.StringIO()
    for name, fake in fakes.items():
        setattr(h, name, fake)
    try:
        with contextlib.redirect_stdout(out):
            h.main()
    except SystemExit as e:
        return e.code, out.getvalue()
    finally:
        os.chdir(cwd)
        for name, real in saved.items():
            setattr(h, name, real)


for label, listed, expect in (("a rebuild of the same version the repository never got", [BEFORE], 1),
                              ("the rebuild is published", [REBUILT], 0)):
    READS.clear()
    code, said = run_main(listed)
    check(f"main: {label}", code, expect)
    if code != expect:
        print(said)
# The other order would be a false failure: a file OBS replaces and publishes
# between the two reads would be an old one the index has dropped already.
check("main: the index is read before the build result", READS, ["index", "build result"])
code, said = run_main(OSError("no answer"))
check("main: an index that cannot be read is red and named, not ok",
      (code, "16.0: could not read the published repository" in said, "files in the published" in said),
      (1, True, False))


def built(*rows, state="published"):
    """rows: (repo, arch, pkg, file name, age in hours)"""
    root, seen = ET.Element("resultlist"), {}
    for repo, arch, pkg, name, hours in rows:
        if (repo, arch) not in seen:
            seen[(repo, arch)] = ET.SubElement(root, "result", repository=repo, arch=arch, state=state)
        r = seen[(repo, arch)]
        of = r.find(f"binarylist[@package='{pkg}']")
        if of is None:
            of = ET.SubElement(r, "binarylist", package=pkg)
        ET.SubElement(of, "binary", filename=name, mtime=str(NOW - hours * HOUR))
    return root


def served(doc, listed, want="2.0", old="2.0"):
    """-> (errors, published, waiting); listed: {repo: file names}."""
    got = h.judge_served(doc, lambda repo: set(listed.get(repo, ())), {"mpf": (want, old)}, NOW)
    return len(got[0]), got[1], got[2]


def rpm_name(version="2.0", release="1.2", name="mpf", arch="x86_64"):
    return f"{name}-{version}-lp160.{release}.{arch}.rpm"


def deb_name(version="2.0", release="5.2", arch="amd64"):
    return f"mpf_{version}-1+{release}_{arch}.deb"


def one(name, hours, repo="16.0"):
    return built((repo, "x86_64", "mpf", name, hours))


for label, got, expect in (
        ("all published", served(one(rpm_name(), 999), {"16.0": [rpm_name()]}), (0, 1, 0)),
        ("a rebuild never published", served(one(rpm_name(), 30), {"16.0": [rpm_name(release="1.1")]}), (1, 0, 0)),
        ("a rebuild on its way", served(one(rpm_name(), 2), {"16.0": [rpm_name(release="1.1")]}), (0, 0, 1)),
        ("built again and again, the repository stuck two versions back",
         served(one(rpm_name("2.2"), 2), {"16.0": [rpm_name("1.0")]}, want="2.2"), (1, 0, 0)),
        ("a new version on its way, the one served is what main had",
         served(one(rpm_name("2.2"), 2), {"16.0": [rpm_name()]}, want="2.2"), (0, 0, 1)),
        ("a sibling's or another arch's old version is not this one's",
         served(one(rpm_name("2.2"), 2), {"16.0": [rpm_name("1.0", name="mpf-cli"), rpm_name("1.0", arch="aarch64")]},
                want="2.2"), (0, 0, 1)),
        ("a new repository, not published yet", served(one(rpm_name(), 2), {}), (0, 0, 1)),
        ("a new repository, never published", served(one(rpm_name(), 30), {}), (1, 0, 0)),
        ("a .deb rebuild never published",
         served(one(deb_name(), 30, "Debian_13"), {"Debian_13": [deb_name(release="5.1")]}), (1, 0, 0)),
        ("a .deb built again and again, the repository stuck",
         served(one(deb_name("2.2+vendored"), 2, "Debian_13"), {"Debian_13": [deb_name("1.0+vendored")]}, want="2.2"),
         (1, 0, 0)),
        ("sources, logs and .ddeb are not looked for",
         served(built(*[("16.0", "x86_64", "mpf", n, 999) for n in (
             "mpf-2.0-lp160.1.2.src.rpm", "mpf_2.0-1+5.2.dsc", "_buildenv", "rpmlint.log",
             "mpf-dbgsym_2.0-1+5.2_amd64.ddeb", rpm_name())]), {"16.0": [rpm_name()]}), (0, 1, 0)),
        ("one finding per repository and arch",
         served(built(("16.0", "x86_64", "mpf", rpm_name(), 30), ("16.0", "x86_64", "mpf", rpm_name(name="mpf-cli"), 30),
                      ("16.0", "aarch64", "mpf", rpm_name(arch="aarch64"), 30)), {}), (2, 0, 0)),
        ("OBS names no binary", served(built(), {}), (1, 0, 0))):
    check(f"served: {label}", got, expect)


def cannot(repo):
    if repo == "16.0":
        raise OSError("no answer")
    return {deb_name()}


got = h.judge_served(built(("16.0", "x86_64", "mpf", rpm_name(), 30), ("16.0", "aarch64", "mpf", rpm_name(), 30),
                           ("Debian_13", "x86_64", "mpf", deb_name(), 30)), cannot, {}, NOW)
check("served: an index that cannot be read is said once, the others are judged",
      (len(got[0]), "could not read" in got[0][0], got[1]), (1, True, 1))


# --- reading a published repository -----------------------------------------------
REPOMD = (b'<repomd xmlns="http://linux.duke.edu/metadata/repo"><data type="filelists"><location href="repodata/f.gz"/>'
          b'</data><data type="primary"><location href="repodata/p.gz"/></data></repomd>')
PRIMARY = gzip.compress(b'<metadata xmlns="http://linux.duke.edu/metadata/common"><package>'
                        b'<location href="x86_64/mpf-2.0-1.x86_64.rpm"/></package></metadata>')
PACKAGES = gzip.compress(b"Package: mpf\nFilename: amd64/mpf_2.0-1+5.2_amd64.deb\n")


def read(repo, answers, once=()):
    """served_files(repo) with the download server replaced; answers: {file:
    bytes, or an HTTP status}; once: files that are a 404 the first time.
    -> the names, or the exception's name."""
    gone = set(once)

    def fetch(url):
        name = url.split(f"/{repo}/", 1)[1]
        got = 404 if name in gone else answers.get(name, 404)
        gone.discard(name)
        if isinstance(got, int):
            raise urllib.error.HTTPError(url, got, "no", {}, None)
        return got

    saved = getattr(h, "fetch", None), h.time.sleep
    h.fetch, h.time.sleep = fetch, lambda s: None
    try:
        return sorted(h.served_files(repo))
    except Exception as e:
        return type(e).__name__
    finally:
        h.fetch, h.time.sleep = saved


for label, repo, answers, expect in (
        ("a deb repository", "Debian_13", {"Packages.gz": PACKAGES}, ["mpf_2.0-1+5.2_amd64.deb"]),
        ("an rpm repository", "16.0", {"repodata/repomd.xml": REPOMD, "repodata/p.gz": PRIMARY},
         ["mpf-2.0-1.x86_64.rpm"]),
        ("no index at all lists nothing", "16.0", {}, []),
        ("a refused read is no empty index", "16.0", {"repodata/repomd.xml": 403}, "HTTPError"),
        ("a maintenance page is no index", "Debian_13", {"Packages.gz": b"<html>later</html>"}, "BadGzipFile")):
    check(f"repository: {label}", read(repo, answers), expect)
check("repository: files swapped by the publisher while read are read again",
      read("16.0", {"repodata/repomd.xml": REPOMD, "repodata/p.gz": PRIMARY}, once=["repodata/p.gz"]),
      ["mpf-2.0-1.x86_64.rpm"])

print(f"{'FAILED' if failures else 'passed'}: {failures} of the cases above disagree")
sys.exit(1 if failures else 0)

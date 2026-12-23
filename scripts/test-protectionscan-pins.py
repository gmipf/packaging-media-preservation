#!/usr/bin/env python3
"""Decision tests for protectionscan-pins.py -- run by lint.sh and in CI (check-repo.yml).

The script's own functions, unmodified, on copies of the real recipes in a
scratch directory; GitHub is replaced by a fake that serves the releases and
the downloads, and the libGrindCore measurement by a table (two cases run the
real one on zips without a bundle). Exit 1 if any case disagrees.
PSPINS=<path> runs the cases against another copy of the script.
"""
import contextlib
import hashlib
import importlib.util
import io
import os
import pathlib
import re
import shutil
import sys
import tempfile
import zipfile
from datetime import datetime, timezone

sys.dont_write_bytecode = True
HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
spec = importlib.util.spec_from_file_location("pspins", os.environ.get("PSPINS", HERE / "protectionscan-pins.py"))
p = importlib.util.module_from_spec(spec)
spec.loader.exec_module(p)

failures = 0


def check(label, got, want):
    global failures
    ok = got == want
    failures += not ok
    print(f"{'ok  ' if ok else 'FAIL'} {label}: {got!r}" + ("" if ok else f" (expected {want!r})"))


SHIPPED = p.macro((ROOT / p.FEDORA).read_text(), "psver")
NET = p.macro((ROOT / p.FEDORA).read_text(), "psnet")
NEW = "%d.%d.%d" % (p.vkey(SHIPPED)[0], p.vkey(SHIPPED)[1] + 1, 0)
NOW = datetime(2026, 12, 14, 20, 0, tzinfo=timezone.utc)
FILES = (p.FEDORA, p.OPENSUSE, p.HELPER, p.DEB_HELPER, p.CHANGELOG, p.NEED) + p.MARKERS


def sha(b):
    return hashlib.sha256(b).hexdigest()


def body(version, net, rid):
    return f"zip:{p.asset(version, net, rid)}".encode()


def release(version, nets=(NET,), rids=p.RIDS, published="2026-12-14T12:00:00Z", **extra):
    assets = [{"name": p.asset(version, n, r), "state": "uploaded",
               "digest": "sha256:" + sha(body(version, n, r)), "browser_download_url": f"dl://{version}/{n}/{r}"}
              for n in nets for r in rids]
    assets.append({"name": f"BinaryObjectScanner.{version}.nupkg", "state": "uploaded", "digest": "sha256:" + "0" * 64})
    return {"tag_name": version, "draft": False, "prerelease": False, "published_at": published,
            "assets": assets, **extra}


class FakeGitHub:
    def __init__(self, latest=None, releases=None):
        self.rel_latest = latest or release(SHIPPED)
        self.releases = releases or {}
        self.downloads = 0

    def latest(self):
        return self.rel_latest

    def release(self, tag):
        return self.releases.get(tag) or (self.rel_latest if self.rel_latest["tag_name"] == tag else
                                          release(tag))

    def download(self, url, dest):
        self.downloads += 1
        version, net, rid = url[len("dl://"):].split("/")
        data = body(version, net, rid)
        dest.write_bytes(data)
        return sha(data)


@contextlib.contextmanager
def scratch():
    """A copy of the recipes with the guard at 2.34 and the measured need the same: the watcher moves the
    need (take) and a session the guard, and the cases have to hold in every state that leaves. What holds
    for the recipes as they are today is asked of ROOT itself (check); whether guard and need differ there
    is the watcher's guard step to say, not this test's."""
    with tempfile.TemporaryDirectory() as td:
        root = pathlib.Path(td)
        for rel in FILES:
            (root / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / rel, root / rel)
        for rel in (p.HELPER, p.DEB_HELPER):
            (root / rel).write_text(re.sub(r"(?m)^GRIND_GLIBC=[0-9]+$", "GRIND_GLIBC=34", (root / rel).read_text()))
        (root / p.NEED).write_text("34\n")
        yield root


def snapshot(root):
    return {rel: (root / rel).read_bytes() for rel in FILES}


def quiet(fn, *args, **kw):
    """(rc, stdout, stderr); an exception is the rc 'raised <name>', so a case fails, not the run."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            rc = fn(*args, **kw)
        except Exception as e:  # noqa: BLE001 -- any exception is a disagreement
            rc = f"raised {type(e).__name__}"
    return rc, out.getvalue(), err.getvalue()


def edit(root, rel, old, new, count=1):
    text = (root / rel).read_text()
    assert old in text, (rel, old)
    (root / rel).write_text(text.replace(old, new, count))


# ------------------------------------------------------------------- check

check("check: recipes as committed", p.check(ROOT), [])


def problems_after(mutate):
    with scratch() as root:
        mutate(root)
        return len(p.check(root))


x64 = p.asset(SHIPPED, NET, "linux-x64")
check("check: openSUSE psnet differs -> 1",
      problems_after(lambda r: edit(r, p.OPENSUSE, f"psnet  {NET}", "psnet  net99.0")), 1)
check("check: Debian copy of the helper differs -> 1",
      problems_after(lambda r: edit(r, p.DEB_HELPER, "set -eu", "set -e")), 1)
check("check: PINS names another version -> 1",
      problems_after(lambda r: edit(r, p.HELPER, f"  {x64}", f"  {p.asset('9.9.9', NET, 'linux-x64')}")
                     or edit(r, p.DEB_HELPER, f"  {x64}", f"  {p.asset('9.9.9', NET, 'linux-x64')}")), 1)
check("check: PINS lists the x64 zip a second time, on a third line -> 1",
      problems_after(lambda r: [edit(r, rel, f"  {x64}", f"  {x64}\n{'0' * 64}  {x64}")
                                for rel in (p.HELPER, p.DEB_HELPER)]), 1)
check("check: a PINS line with one space -> 1",
      problems_after(lambda r: [edit(r, rel, f"  {x64}", f" {x64}") for rel in (p.HELPER, p.DEB_HELPER)]), 1)
check("check: no GRIND_GLIBC line -> 1",
      problems_after(lambda r: [edit(r, rel, "GRIND_GLIBC=", "GRIND_LIBC=") for rel in (p.HELPER, p.DEB_HELPER)]), 1)
check("check: psver set twice in the Fedora spec -> 1",
      problems_after(lambda r: edit(r, p.FEDORA, "%global psnet", f"%global psver  {SHIPPED}\n%global psnet")), 1)
check("check: the ubuntu marker lags -> 1",
      problems_after(lambda r: (r / p.MARKERS[2]).write_text("3.9.0\n")), 1)
check("check: the Debian changelog lags -> 1",
      problems_after(lambda r: edit(r, p.CHANGELOG, f"({SHIPPED}-", "(3.9.0-")), 1)


# ------------------------------------------------------------------ latest

def run_latest(gh, now=NOW):
    with scratch() as root:
        rc, out, _ = quiet(p.latest, gh, root, now=now)
    return rc, out.strip()


check("latest: the shipped release -> its version and net",
      run_latest(FakeGitHub()), (0, f"{SHIPPED} {NET}"))
check("latest: a newer release -> its version and net",
      run_latest(FakeGitHub(release(NEW))), (0, f"{NEW} {NET}"))
check("latest: tagged v<version> -> refused",
      run_latest(FakeGitHub(release(NEW, tag_name="v" + NEW)))[0], p.REFUSED)
check("latest: the rolling tag -> refused",
      run_latest(FakeGitHub(release(NEW, tag_name="rolling")))[0], p.REFUSED)
check("latest: older than the shipped release -> refused",
      run_latest(FakeGitHub(release("3.0.0")))[0], p.REFUSED)
check("latest: net9.0 and net10.0 complete -> net10.0 (by number, not by string)",
      run_latest(FakeGitHub(release(NEW, nets=("net9.0", "net10.0")))), (0, f"{NEW} net10.0"))
r = release(NEW, nets=("net10.0", "net11.0"))
r["assets"] = [a for a in r["assets"] if a["name"] != p.asset(NEW, "net11.0", "osx-x64")]
check("latest: net11.0 lacks osx-x64, net10.0 complete -> net10.0", run_latest(FakeGitHub(r)), (0, f"{NEW} net10.0"))
r = release(NEW, rids=p.LINUX, published="2026-12-14T19:30:00Z")
check("latest: macOS zips missing, published 30 min ago -> wait", run_latest(FakeGitHub(r))[0], p.WAIT)
r = release(NEW, rids=p.LINUX, published="2026-12-14T17:00:00Z")
check("latest: macOS zips missing, published 3 h ago -> refused", run_latest(FakeGitHub(r))[0], p.REFUSED)
r = release(NEW, published="2026-12-14T10:00:00Z")
r["assets"][0]["state"] = "starter"
check("latest: one zip not fully uploaded, 10 h -> refused", run_latest(FakeGitHub(r))[0], p.REFUSED)
r = release(NEW)
for a in r["assets"]:
    a["name"] = a["name"].replace("_release.zip", "_debug.zip")
check("latest: debug builds only -> refused", run_latest(FakeGitHub(r))[0], p.REFUSED)


# -------------------------------------------------------------------- take

def run_take(gh, version=NEW, net=NET, needs=None, mutate=None):
    """(rc, pins written?, the other files untouched?, stderr)"""
    with scratch() as root:
        if mutate:
            mutate(root)
        before = snapshot(root)
        needs = needs or {}
        with tempfile.TemporaryDirectory() as out:
            rc, _, err = quiet(p.take, gh, root, version, net, pathlib.Path(out),
                               need_of=lambda path, member: needs.get(path.name, 34))
        after = snapshot(root)
        changed = {rel for rel in FILES if before[rel] != after[rel]}
        pins = p.read_pins((root / p.HELPER).read_text())
        written = changed - {p.NEED} == {p.HELPER, p.DEB_HELPER} and (root / p.HELPER).read_bytes() == \
            (root / p.DEB_HELPER).read_bytes() and pins == {
                p.asset(version, net, rid): sha(body(version, net, rid)) for rid in p.LINUX}
        return rc, written, changed <= {p.HELPER, p.DEB_HELPER, p.NEED}, err


g = FakeGitHub(release(NEW))
check("take: new release, need 2.34 -> both copies of the pins written", run_take(g)[:3], (0, True, True))
check("take: downloads the two Linux zips only", g.downloads, 2)
check("take: and the pins are the only thing it writes", run_take(FakeGitHub(release(NEW)))[2], True)

with scratch() as root:
    with tempfile.TemporaryDirectory() as out:
        quiet(p.take, FakeGitHub(release(NEW)), root, NEW, NET, pathlib.Path(out), need_of=lambda *_: 34)
    for rel in (p.FEDORA, p.OPENSUSE):
        edit(root, rel, f"%global psver  {SHIPPED}", f"%global psver  {NEW}")
    for m in p.MARKERS:
        (root / m).write_text(NEW + "\n")
    edit(root, p.CHANGELOG, f"({SHIPPED}-", f"({NEW}-")
    check("take, then the watcher's version bump -> check passes", p.check(root), [])

r = release(NEW)
r["assets"][0]["digest"] = "sha256:" + "1" * 64
check("take: a download differs from the digest -> refused, nothing written",
      run_take(FakeGitHub(r))[:2], (p.REFUSED, False))
r = release(NEW)
r["assets"][1]["digest"] = None
res = run_take(FakeGitHub(r))
check("take: no digest listed -> refused, and the message says so",
      (res[:2], "lists no sha256 digest" in res[3]), ((p.REFUSED, False), True))
r = release(NEW)
r["assets"][1]["digest"] = "md5:" + "1" * 32
check("take: a digest that is not sha256 -> refused", run_take(FakeGitHub(r))[:2], (p.REFUSED, False))
check("take: the arm64 zip missing -> refused",
      run_take(FakeGitHub(release(NEW, rids=("linux-x64", "osx-x64", "osx-arm64"))))[:2], (p.REFUSED, False))
r = release(NEW)
r["assets"][0]["state"] = "starter"
check("take: a zip not fully uploaded -> refused", run_take(FakeGitHub(r))[:2], (p.REFUSED, False))
check("take: a pre-release -> refused",
      run_take(FakeGitHub(release(NEW, prerelease=True)))[:2], (p.REFUSED, False))
check("take: a draft -> refused", run_take(FakeGitHub(release(NEW, draft=True)))[:2], (p.REFUSED, False))

arm = p.asset(NEW, NET, "linux-arm64")
check("take: the arm64 bundle needs 2.35 -> refused, nothing written",
      run_take(FakeGitHub(release(NEW)), needs={arm: 35})[:2], (p.REFUSED, False))
check("take: both need 2.33 -> written, and 3: the guard asks for more",
      run_take(FakeGitHub(release(NEW)), needs={arm: 33, p.asset(NEW, NET, "linux-x64"): 33})[:2],
      (p.OBSOLETE, True))
check("take: one needs 2.33, the other 2.34 -> written, 0",
      run_take(FakeGitHub(release(NEW)), needs={arm: 33})[:2], (0, True))
check("take: no libGrindCore found in one -> refused",
      run_take(FakeGitHub(release(NEW)), needs={arm: None})[:2], (p.REFUSED, False))
check("take: one zip holds no program -> refused",
      run_take(FakeGitHub(release(NEW)), needs={arm: p.NO_PROGRAM})[:2], (p.REFUSED, False))
check("take: GRIND_GLIBC missing -> refused",
      run_take(FakeGitHub(release(NEW)),
               mutate=lambda r: [edit(r, rel, "GRIND_GLIBC=", "GRIND_LIBC=") for rel in (p.HELPER, p.DEB_HELPER)])[:2],
      (p.REFUSED, False))


# ------------------------------------------------------------- need and guard

def after_take(needs, pre=None):
    """(take's rc, NEED's content, guard's rc now, guard's rc on the next hour's run)"""
    with scratch() as root:
        if pre:
            pre(root)
        with tempfile.TemporaryDirectory() as out:
            rc = quiet(p.take, FakeGitHub(release(NEW)), root, NEW, NET, pathlib.Path(out),
                       need_of=lambda path, member: needs)[0]
        first = quiet(p.guard, root)[0]
        quiet(p.current, FakeGitHub(release(NEW)), root)
        return rc, (root / p.NEED).read_text(), first, quiet(p.guard, root)[0]


check("need: taken as measured, guard fits", after_take(34), (0, "34\n", 0, 0))
check("need: lower than the guard -> packaged, the need kept, red now and on the next run",
      after_take(33), (p.OBSOLETE, "33\n", p.REFUSED, p.REFUSED))
check("need: higher than the guard -> refused, the old need stays, guard fits it",
      after_take(35), (p.REFUSED, "34\n", 0, 0))


def guard_after(mutate):
    with scratch() as root:
        mutate(root)
        return quiet(p.guard, root)[0]


def set_guard(value):
    return lambda r: [edit(r, rel, "GRIND_GLIBC=34", f"GRIND_GLIBC={value}") for rel in (p.HELPER, p.DEB_HELPER)]


check("guard: as committed -> 0", guard_after(lambda r: None), 0)
check("guard: floor above the need -> 1", guard_after(set_guard(40)), p.REFUSED)
check("guard: floor below the need -> 1", guard_after(set_guard(28)), p.REFUSED)
check("guard: the need file gone -> 1", guard_after(lambda r: (r / p.NEED).unlink()), p.REFUSED)
check("guard: the need file no number -> 1", guard_after(lambda r: (r / p.NEED).write_text("2.34\n")), p.REFUSED)
check("guard: no GRIND_GLIBC line -> 1",
      guard_after(lambda r: [edit(r, rel, "GRIND_GLIBC=", "GRIND_LIBC=") for rel in (p.HELPER, p.DEB_HELPER)]),
      p.REFUSED)
check("guard: neither readable -> 1, not equal by being both nothing",
      guard_after(lambda r: [(r / p.NEED).unlink()] + [edit(r, rel, "GRIND_GLIBC=", "GRIND_LIBC=")
                                                        for rel in (p.HELPER, p.DEB_HELPER)]), p.REFUSED)
check("check: the floor below the need -> 1", problems_after(set_guard(28)), 1)
check("check: the floor above the need is the watcher's to report -> 0", problems_after(set_guard(40)), 0)
check("check: the need file gone -> 1", problems_after(lambda r: (r / p.NEED).unlink()), 1)
with scratch() as root:
    real_root, p.ROOT = p.ROOT, root
    try:
        check("main: guard runs offline on a tree", quiet(p.main, ["guard"])[0], 0)
        (root / p.NEED).write_text("28\n")
        check("main: ... and is red for a stale guard", quiet(p.main, ["guard"])[0], p.REFUSED)
    finally:
        p.ROOT = real_root

# The watcher's side: guard runs on every run, and the bump commits the need.
workflow = (ROOT / ".github/workflows/watch-protectionscan.yml").read_text()
steps = re.split(r"(?m)^      - ", workflow)
guard_steps = [s for s in steps if "protectionscan-pins.py guard" in s]
check("watcher: one step runs guard, and without a condition",
      (len(guard_steps), any(re.search(r"(?m)^        if:", s) for s in guard_steps)), (1, False))
sync = [s for s in steps if "protectionscan-pins.py take" in s]
check("watcher: the bump commits the measured need",
      (len(sync), bool(sync) and re.search(rf"git add[^\n]*(?:\\\n[^\n]*)*{re.escape(p.NEED)}", sync[0]) is not None),
      (1, True))


# The real measurement, on zips without a bundle: never a pass.
def real_need(member, payload):
    with tempfile.TemporaryDirectory() as td:
        z = pathlib.Path(td) / "z.zip"
        with zipfile.ZipFile(z, "w") as zf:
            zf.writestr(member, payload)
        return p.grind_need(z, p.MEMBER)


check("grind_need: a zip without ProtectionScan -> no program", real_need("README.md", b"x"), p.NO_PROGRAM)
check("grind_need: a ProtectionScan without an embedded libGrindCore -> None",
      real_need("ProtectionScan", b"\x7fELF not really"), None)


# ----------------------------------------------------------------- current

def run_current(gh):
    with scratch() as root:
        return quiet(p.current, gh, root)[0]


def shipped_release():
    """The shipped release as GitHub lists it: the digests are the pins."""
    pins = p.read_pins((ROOT / p.HELPER).read_text())
    r = release(SHIPPED)
    for a in r["assets"]:
        if a["name"] in pins:
            a["digest"] = "sha256:" + pins[a["name"]]
    return r


check("current: the release carries the pinned zips -> 0", run_current(FakeGitHub(shipped_release())), 0)
r = shipped_release()
r["assets"][0]["digest"] = "sha256:" + "2" * 64
check("current: one zip replaced -> 10", run_current(FakeGitHub(r)), p.CHANGED)
r = shipped_release()
r["assets"] = [a for a in r["assets"] if a["name"] != p.asset(SHIPPED, NET, "linux-arm64")]
check("current: one zip gone -> 10", run_current(FakeGitHub(r)), p.CHANGED)
r = shipped_release()
r["assets"][1]["digest"] = None
check("current: no digest listed -> 1, cannot tell", run_current(FakeGitHub(r)), p.REFUSED)


# -------------------------------------------------------------------- main

class NoGitHub:
    def __init__(self):
        raise AssertionError("main reached GitHub")


p.GitHub = NoGitHub

check("main: take with a version that is not <major>.<minor>.<patch> -> usage",
      quiet(p.main, ["take", "v" + NEW, NET, "/nonexistent"])[0], p.USAGE)
check("main: take with a net that is not net<N>.<M> -> usage",
      quiet(p.main, ["take", NEW, "11.0", "/nonexistent"])[0], p.USAGE)
check("main: the usage names the grace in minutes",
      bool(re.search(r"published less than 120 min ago", quiet(p.main, [])[2])), True)

print(f"\n{failures} failure(s)" if failures else "\nall cases agree")
sys.exit(1 if failures else 0)

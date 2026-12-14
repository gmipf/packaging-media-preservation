#!/usr/bin/env python3
"""Decision tests for ciderpress2-pins.py -- run by lint.sh and in CI (check-repo.yml).

The script's own functions, unmodified, on copies of the real recipes in a
scratch directory; GitHub is replaced by a fake that serves the releases and
the downloads. The downloads are real zips (a few bytes each), so the check
that a zip holds cp2 and the helper's own `verify` run for real. Exit 1 if
any case disagrees. CP2PINS=<path> runs the cases against another copy of the
script.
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
from datetime import UTC, datetime

sys.dont_write_bytecode = True
HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
spec = importlib.util.spec_from_file_location("cp2pins", os.environ.get("CP2PINS", HERE / "ciderpress2-pins.py"))
p = importlib.util.module_from_spec(spec)
spec.loader.exec_module(p)

failures = 0


def check(label, got, want):
    global failures
    ok = got == want
    failures += not ok
    print(f"{'ok  ' if ok else 'FAIL'} {label}: {got!r}" + ("" if ok else f" (expected {want!r})"))


SHIPPED = p.macro((ROOT / p.FEDORA).read_text(), "cp2ver")
NEW = f"{p.vkey(SHIPPED)[0]}.{p.vkey(SHIPPED)[1] + 1}.0"
NOW = datetime(2026, 12, 14, 20, 0, tzinfo=UTC)
FILES = (p.FEDORA, p.OPENSUSE, p.HELPER, p.DEB_HELPER, p.CHANGELOG, p.FORMULA) + p.MARKERS
# The other assets of a release, as v1.2.0 carries them (releases/latest,
# recorded 2026-12-14): the framework-dependent _fd builds of the same RIDs
# must never pass for the self-contained _sc ones.
OTHERS = ("cp2wine_{v}_mac.zip", "cp2_{v}_linux-x64_fd.zip", "cp2_{v}_osx-x64_fd.zip",
          "cp2_{v}_win-x64_fd.zip", "cp2_{v}_win-x64_sc.zip", "cp2_{v}_win-x86_fd.zip",
          "cp2_{v}_win-x86_sc.zip")


def sha(b):
    return hashlib.sha256(b).hexdigest()


def make_zip(members):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name, data in members.items():
            zf.writestr(zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0)), data)
    return buf.getvalue()


def body(version, rid):
    return make_zip({p.MEMBER: f"cp2 {version} {rid}", "README.md": "x"})


def release(version, rids=p.RIDS, published="2026-12-14T12:00:00Z", **extra):
    assets = [{"name": p.asset(version, r), "state": "uploaded", "digest": "sha256:" + sha(body(version, r)),
               "browser_download_url": f"dl://{version}/{r}"} for r in rids]
    assets += [{"name": o.format(v=version), "state": "uploaded", "digest": "sha256:" + "0" * 64,
                "browser_download_url": "dl://other"} for o in OTHERS]
    return {"tag_name": p.tag(version), "draft": False, "prerelease": False, "published_at": published,
            "created_at": published, "assets": assets, **extra}


class FakeGitHub:
    def __init__(self, latest=None, releases=None, bodies=None):
        self.rel_latest = latest or release(SHIPPED)
        self.releases = releases or {}
        self.bodies = bodies or {}
        self.downloads = 0
        self.asked = []

    def latest(self):
        return self.rel_latest

    def release(self, tag):
        self.asked.append(tag)
        return self.releases.get(tag) or (self.rel_latest if self.rel_latest["tag_name"] == tag else
                                          release(tag.removeprefix("v")))

    def download(self, url, dest):
        self.downloads += 1
        version, rid = url[len("dl://"):].split("/")
        data = self.bodies.get(rid, body(version, rid))
        dest.write_bytes(data)
        return sha(data)


@contextlib.contextmanager
def scratch():
    with tempfile.TemporaryDirectory() as td:
        root = pathlib.Path(td)
        for rel in FILES:
            (root / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / rel, root / rel)
        yield root


def snapshot(root):
    return {rel: (root / rel).read_bytes() if (root / rel).exists() else None for rel in FILES}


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


def both_helpers(root, old, new):
    for rel in (p.HELPER, p.DEB_HELPER):
        edit(root, rel, old, new)


# ------------------------------------------------------------------- check

def problems_after(mutate):
    """How many problems check finds after <mutate>; an exception is the answer 'raised <name>'."""
    with scratch() as root:
        mutate(root)
        try:
            return len(p.check(root))
        except Exception as e:  # noqa: BLE001 -- any exception is a disagreement
            return f"raised {type(e).__name__}"


check("check: recipes as committed", problems_after(lambda r: None), 0)


x64 = p.asset(SHIPPED, "linux-x64")
mac_url = p.zip_url(SHIPPED, "osx-x64")
check("check: openSUSE cp2ver differs -> 1",
      problems_after(lambda r: edit(r, p.OPENSUSE, f"cp2ver {SHIPPED}", "cp2ver 9.9.9")), 1)
check("check: Debian copy of the helper differs -> 1",
      problems_after(lambda r: edit(r, p.DEB_HELPER, "set -eu", "set -e")), 1)
check("check: PINS names another version -> 1",
      problems_after(lambda r: both_helpers(r, f"  {x64}", f"  {p.asset('9.9.9', 'linux-x64')}")), 1)
check("check: PINS names the framework-dependent _fd zip -> 1",
      problems_after(lambda r: both_helpers(r, f"  {x64}", f"  {x64.replace('_sc.zip', '_fd.zip')}")), 1)
check("check: PINS lists the zip a second time, on a second line -> 1",
      problems_after(lambda r: both_helpers(r, f"  {x64}", f"  {x64}\n{'0' * 64}  {x64}")), 1)
check("check: a PINS line with one space -> 1",
      problems_after(lambda r: both_helpers(r, f"  {x64}", f" {x64}")), 1)
check("check: no PINS block -> 1",
      problems_after(lambda r: both_helpers(r, "\nPINS='", "\nPIN='")), 1)
check("check: two PINS blocks -> 1",
      problems_after(lambda r: both_helpers(r, "\nPINS='", f"\nPINS='{'0' * 64}  {x64}'\nPINS='")), 1)
check("check: cp2ver set twice in the Fedora spec -> 1",
      problems_after(lambda r: edit(r, p.FEDORA, f"%global cp2ver {SHIPPED}",
                                    f"%global cp2ver {SHIPPED}\n%global cp2ver {SHIPPED}")), 1)
check("check: the formula's zip is another version's -> 1",
      problems_after(lambda r: edit(r, p.FORMULA, mac_url, p.zip_url("9.9.9", "osx-x64"))), 1)
check("check: the formula's zip has no sha256 line after it -> 1",
      problems_after(lambda r: edit(r, p.FORMULA, f'"{mac_url}"\n', f'"{mac_url}"\n    # moved\n')), 1)
check("check: the formula pins the macOS zip twice -> 1",
      problems_after(lambda r: edit(r, p.FORMULA, f'    url "{mac_url}"',
                                    f'    url "{mac_url}"\n    sha256 "{"0" * 64}"\n    url "{mac_url}"')), 1)
check("check: the ubuntu marker lags -> 1",
      problems_after(lambda r: (r / p.MARKERS[2]).write_text("v1.1.0\n")), 1)
check("check: the fedora marker without the v -> 1",
      problems_after(lambda r: (r / p.MARKERS[0]).write_text(SHIPPED + "\n")), 1)
check("check: the opensuse marker missing -> 1",
      problems_after(lambda r: (r / p.MARKERS[1]).unlink()), 1)
check("check: the Debian changelog lags -> 1",
      problems_after(lambda r: edit(r, p.CHANGELOG, f"({SHIPPED}-", "(1.1.0-")), 1)


# ------------------------------------------------------------------ latest

def run_latest(gh, now=NOW, mutate=None):
    with scratch() as root:
        if mutate:
            mutate(root)
        rc, out, _ = quiet(p.latest, gh, root, now=now)
    return rc, out.strip()


check("latest: the shipped release -> its tag", run_latest(FakeGitHub()), (0, p.tag(SHIPPED)))
check("latest: a newer release -> its tag", run_latest(FakeGitHub(release(NEW))), (0, p.tag(NEW)))
TEN = f"{p.vkey(SHIPPED)[0]}.10.0"
check("latest: a two-digit minor -> taken (by number, not by string)",
      run_latest(FakeGitHub(release(TEN))), (0, p.tag(TEN)))
check("latest: tagged without the v -> refused",
      run_latest(FakeGitHub(release(NEW, tag_name=NEW)))[0], p.REFUSED)
check("latest: tagged v<version>-beta1 -> refused",
      run_latest(FakeGitHub(release(NEW, tag_name=p.tag(NEW) + "-beta1")))[0], p.REFUSED)
check("latest: older than the shipped release -> refused",
      run_latest(FakeGitHub(release("1.0.0")))[0], p.REFUSED)
check("latest: the Fedora spec has no cp2ver -> refused",
      run_latest(FakeGitHub(release(NEW)), mutate=lambda r: edit(r, p.FEDORA, "%global cp2ver", "%global cpver"))[0],
      p.REFUSED)
r = release(NEW, rids=("linux-x64",), published="2026-12-14T19:30:00Z")
check("latest: macOS zip missing, published 30 min ago -> wait", run_latest(FakeGitHub(r))[0], p.WAIT)
r = release(NEW, rids=("linux-x64",), published="2026-12-14T17:00:00Z")
check("latest: macOS zip missing, published 3 h ago -> refused", run_latest(FakeGitHub(r))[0], p.REFUSED)
r = release(NEW, rids=("osx-x64",), published="2026-12-14T17:00:00Z")
check("latest: Linux zip missing, published 3 h ago -> refused", run_latest(FakeGitHub(r))[0], p.REFUSED)
r = release(NEW, rids=("osx-x64",), published=None, created_at=None)
check("latest: Linux zip missing, no publish time -> refused, not wait", run_latest(FakeGitHub(r))[0], p.REFUSED)
r = release(NEW, published="2026-12-14T10:00:00Z")
r["assets"][0]["state"] = "starter"
check("latest: the Linux zip not fully uploaded, 10 h -> refused", run_latest(FakeGitHub(r))[0], p.REFUSED)
r = release(NEW, rids=())
check("latest: only the _fd and Windows zips -> refused", run_latest(FakeGitHub(r))[0], p.REFUSED)


# -------------------------------------------------------------------- take

def run_take(gh, version=NEW, mutate=None):
    """(rc, pins written?, the other files untouched?, stderr)"""
    with scratch() as root:
        if mutate:
            mutate(root)
        before = snapshot(root)
        with tempfile.TemporaryDirectory() as out:
            rc, _, err = quiet(p.take, gh, root, version, pathlib.Path(out))
        after = snapshot(root)
        changed = {rel for rel in FILES if before[rel] != after[rel]}
        pins = p.read_pins((root / p.HELPER).read_text())
        written = changed == {p.HELPER, p.DEB_HELPER} and (root / p.HELPER).read_bytes() == \
            (root / p.DEB_HELPER).read_bytes() and pins == {
                p.asset(version, "linux-x64"): sha(body(version, "linux-x64"))}
        return rc, written, changed <= {p.HELPER, p.DEB_HELPER}, err


g = FakeGitHub(release(NEW))
check("take: new release -> both copies of the pins written", run_take(g)[:3], (0, True, True))
check("take: downloads the Linux zip only", g.downloads, 1)
check("take: asks GitHub for the v-tag", g.asked, [p.tag(NEW)])

with scratch() as root:
    with tempfile.TemporaryDirectory() as out:
        quiet(p.take, FakeGitHub(release(NEW)), root, NEW, pathlib.Path(out))
    for rel in (p.FEDORA, p.OPENSUSE):
        edit(root, rel, f"%global cp2ver {SHIPPED}", f"%global cp2ver {NEW}")
    for m in p.MARKERS:
        (root / m).write_text(p.tag(NEW) + "\n")
    edit(root, p.CHANGELOG, f"({SHIPPED}-", f"({NEW}-")
    edit(root, p.FORMULA, mac_url, p.zip_url(NEW, "osx-x64"))
    check("take, then the watcher's version bump -> check passes", quiet(p.check, root)[0], [])

r = release(NEW)
r["assets"][0]["digest"] = "sha256:" + "1" * 64
check("take: the download differs from the digest -> refused, nothing written",
      run_take(FakeGitHub(r))[:2], (p.REFUSED, False))
r = release(NEW)
r["assets"][0]["digest"] = None
res = run_take(FakeGitHub(r))
check("take: no digest listed -> refused, and the message says so",
      (res[:2], "lists no sha256 digest" in res[3]), ((p.REFUSED, False), True))
r = release(NEW)
r["assets"][0]["digest"] = "md5:" + "1" * 32
check("take: a digest that is not sha256 -> refused", run_take(FakeGitHub(r))[:2], (p.REFUSED, False))
check("take: the Linux zip missing -> refused",
      run_take(FakeGitHub(release(NEW, rids=("osx-x64",))))[:2], (p.REFUSED, False))
r = release(NEW)
r["assets"][0]["state"] = "starter"
check("take: the zip not fully uploaded -> refused", run_take(FakeGitHub(r))[:2], (p.REFUSED, False))
check("take: a pre-release -> refused",
      run_take(FakeGitHub(release(NEW, prerelease=True)))[:2], (p.REFUSED, False))
check("take: a draft -> refused", run_take(FakeGitHub(release(NEW, draft=True)))[:2], (p.REFUSED, False))


def with_body(data):
    """A release whose Linux zip is <data>, listed with its true digest."""
    r = release(NEW)
    r["assets"][0]["digest"] = "sha256:" + sha(data)
    return FakeGitHub(r, bodies={"linux-x64": data})


check("take: a zip without cp2 -> refused, nothing written",
      run_take(with_body(make_zip({"README.md": "x"})))[:2], (p.REFUSED, False))
check("take: cp2 only in a subdirectory -> refused",
      run_take(with_body(make_zip({"publish/cp2": "x"})))[:2], (p.REFUSED, False))
check("take: not a zip at all -> refused", run_take(with_body(b"<html>not found</html>"))[:2], (p.REFUSED, False))
check("take: the helper has no PINS block -> refused, nothing written",
      run_take(FakeGitHub(release(NEW)), mutate=lambda r: both_helpers(r, "\nPINS='", "\nPIN='"))[:2],
      (p.REFUSED, False))
check("take: the helper has two PINS blocks -> refused, nothing written",
      run_take(FakeGitHub(release(NEW)),
               mutate=lambda r: both_helpers(r, "\nPINS='", f"\nPINS='{'0' * 64}  {x64}'\nPINS='"))[:2],
      (p.REFUSED, False))
res = run_take(FakeGitHub(release(NEW)),
               mutate=lambda r: both_helpers(r, '[ "$got" = "$want" ]', '[ "$got" = "x$want" ]'))
check("take: the helper's own verify refuses the zip -> refused, nothing written, its words shown",
      (res[:2], "pinned is" in res[3]), ((p.REFUSED, False), True))


# ----------------------------------------------------------------- current

def run_current(gh, mutate=None):
    with scratch() as root:
        if mutate:
            mutate(root)
        return quiet(p.current, gh, root)[0]


def shipped_release():
    """The shipped release as GitHub lists it: the digests are the pins of the tree."""
    pins = p.read_pins((ROOT / p.HELPER).read_text())
    url, mac = p.formula_pin((ROOT / p.FORMULA).read_text())
    pins[url.rsplit("/", 1)[-1]] = mac
    r = release(SHIPPED)
    for a in r["assets"]:
        if a["name"] in pins:
            a["digest"] = "sha256:" + pins[a["name"]]
    return r


g = FakeGitHub(shipped_release())
check("current: the release carries the pinned zips -> 0", run_current(g), 0)
check("current: asks GitHub for the v-tag", g.asked, [p.tag(SHIPPED)])
for i, rid in enumerate(p.RIDS):
    r = shipped_release()
    assert r["assets"][i]["name"] == p.asset(SHIPPED, rid)
    r["assets"][i]["digest"] = "sha256:" + "2" * 64
    check(f"current: the {rid} zip replaced -> 10", run_current(FakeGitHub(r)), p.CHANGED)
    r = shipped_release()
    r["assets"] = [a for a in r["assets"] if a["name"] != p.asset(SHIPPED, rid)]
    check(f"current: the {rid} zip gone -> 10", run_current(FakeGitHub(r)), p.CHANGED)
r = shipped_release()
r["assets"][1]["digest"] = None
check("current: no digest listed -> 1, cannot tell", run_current(FakeGitHub(r)), p.REFUSED)
check("current: the formula unreadable -> 1",
      run_current(FakeGitHub(shipped_release()), mutate=lambda r: edit(r, p.FORMULA, '    sha256 "', '    sha1 "')),
      p.REFUSED)
check("current: no PINS block -> 1",
      run_current(FakeGitHub(shipped_release()), mutate=lambda r: both_helpers(r, "\nPINS='", "\nPIN='")),
      p.REFUSED)


# -------------------------------------------------------------------- main

class NoGitHub:
    def __init__(self):
        raise AssertionError("main reached GitHub")


p.GitHub = NoGitHub

check("main: take with a v-tag instead of a version -> usage",
      quiet(p.main, ["take", p.tag(NEW), "/nonexistent"])[0], p.USAGE)
check("main: take with a third argument -> usage",
      quiet(p.main, ["take", NEW, "net8.0", "/nonexistent"])[0], p.USAGE)
check("main: the usage names the grace in minutes",
      bool(re.search(r"published less than 120 min ago", quiet(p.main, [])[2])), True)

print(f"\n{failures} failure(s)" if failures else "\nall cases agree")
sys.exit(1 if failures else 0)

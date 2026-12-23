#!/usr/bin/env python3
"""Decision tests for mpf-pins.py -- run in CI on every push (check-repo.yml).

The script's own functions, unmodified, on copies of the real recipes in a
scratch directory; GitHub is replaced by a fake that serves a release, MPF's
workflow runs and the downloads, and the libGrindCore measurement by a table.
Exit 1 if any case disagrees. MPFPINS=<path> runs the cases against another copy
of the script.
"""
import contextlib
import copy
import hashlib
import http.client
import importlib.util
import io
import os
import pathlib
import shutil
import sys
import tempfile
import time
import urllib.error
import urllib.request
import zipfile
from datetime import datetime, timezone

sys.dont_write_bytecode = True
HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
spec = importlib.util.spec_from_file_location("mpfpins", os.environ.get("MPFPINS", HERE / "mpf-pins.py"))
p = importlib.util.module_from_spec(spec)
spec.loader.exec_module(p)

failures = 0


def check(label, got, want):
    global failures
    ok = got == want
    failures += not ok
    print(f"{'ok  ' if ok else 'FAIL'} {label}: {got!r}" + ("" if ok else f" (expected {want!r})"))


SHA = "f" * 40
OTHER = "e" * 40
NET, CFG = "net11.0", "debug"
NOW = datetime(2026, 11, 17, 21, 0, tzinfo=timezone.utc)
FILES = (p.FEDORA, p.OPENSUSE, p.RULES, p.TEMPLATE)


def zip_with(member, payload):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr(member, payload)
    return buf.getvalue()


# One "zip" per asset; the Check x64 one is a real zip, Debian's binary pin is read from it.
CONTENT = {k: b"zip:" + p.asset(*k, NET, CFG).encode() for k in p.KEYS}
CONTENT[p.DEB_BINARY] = zip_with("MPF.Check", b"the MPF.Check binary")
BINARY_SHA = hashlib.sha256(b"the MPF.Check binary").hexdigest()
# The six macOS zips: taken with the Linux ones, pinned nowhere, mirrored.
OSX = {p.osx_asset(*k, NET, CFG): b"osx:" + p.osx_asset(*k, NET, CFG).encode() for k in p.OSX_KEYS}
check("the macOS zips: Check and CLI (Formula/mpf.rb), Avalonia (Casks/mpf-gui.rb), both arches",
      sorted(OSX), sorted(f"MPF.{t}_{NET}_osx-{r}_{CFG}.zip" for t in ("Avalonia", "CLI", "Check")
                          for r in ("arm64", "x64")))


def sha(b):
    return hashlib.sha256(b).hexdigest()


class FakeGitHub:
    def __init__(self):
        self.tag = SHA
        self.tag_after = None          # the tag as take() reads it last, after the release
        self.run_list = [{"id": 7, "head_branch": "master", "event": "push", "status": "completed",
                          "conclusion": "success", "created_at": "2026-11-17T20:00:00Z",
                          "run_started_at": "2026-11-17T20:00:00Z", "updated_at": "2026-11-17T20:13:00Z",
                          "html_url": "https://example.invalid/run/7"}]
        self.assets = [{"name": p.asset(*k, NET, CFG), "state": "uploaded", "updated_at": "2026-11-17T20:11:00Z",
                        "digest": "sha256:" + sha(CONTENT[k]), "browser_download_url": f"dl://{k[0]}/{k[1]}"}
                       for k in p.KEYS]
        # After the six Linux zips, so assets[0..5] stay those.
        self.assets += [{"name": n, "state": "uploaded", "updated_at": "2026-11-17T20:12:00Z",
                         "digest": "sha256:" + sha(b), "browser_download_url": f"dl://{n}"} for n, b in OSX.items()]
        self.served = {f"dl://{k[0]}/{k[1]}": CONTENT[k] for k in p.KEYS}
        self.served.update({f"dl://{n}": b for n, b in OSX.items()})
        self.downloads = 0

    def tag_sha(self):
        return self.tag_after or self.tag

    def release(self):
        return {"assets": copy.deepcopy(self.assets)}

    def runs(self, sha_):
        return copy.deepcopy(self.run_list) if sha_ == self.tag else []

    def download(self, url, dest):
        self.downloads += 1
        data = self.served[url]
        pathlib.Path(dest).write_bytes(data)
        return sha(data)


def scratch():
    d = pathlib.Path(tempfile.mkdtemp(prefix="mpf-pins-test-"))
    for rel in FILES:
        (d / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(ROOT / rel, d / rel)
    return d


def snapshot(root):
    return {rel: (root / rel).read_text() for rel in FILES}


def run_take(gh, needs=None, mutate=None):
    """take() on a scratch copy; returns (exit code, pins written?, check problems after)."""
    root = scratch()
    try:
        if mutate:
            mutate(root)
        before = snapshot(root)
        table = needs or {}
        need_of = lambda path, member: table.get(path.name, 34)  # noqa: E731
        with contextlib.redirect_stdout(io.StringIO()):
            rc = p.take(gh, root, SHA, NET, CFG, root / "zips", now=NOW, need_of=need_of)
        changed = snapshot(root) != before
        written = None
        if changed:
            pins = p.read_spec((root / p.FEDORA).read_text())[0]
            _, binary, _, _ = p.read_rules((root / p.RULES).read_text())
            written = pins == {k: sha(CONTENT[k]) for k in p.KEYS} and binary == BINARY_SHA
        return rc, changed, written, p.check(root)
    finally:
        shutil.rmtree(root)


def edit(rel, old, new):
    def f(root):
        t = (root / rel).read_text()
        assert old in t, f"fixture: {old!r} not in {rel}"
        (root / rel).write_text(t.replace(old, new, 1))
    return f


# --- check: the three recipes as committed, and broken copies ---------------------
check("check: recipes as committed", p.check(ROOT), [])
fed_pins = p.read_spec((ROOT / p.FEDORA).read_text())[0]
cli_arm = fed_pins[("CLI", "arm64")]


def problems_after(mutate):
    root = scratch()
    try:
        mutate(root)
        return len(p.check(root))
    finally:
        shutil.rmtree(root)


check("check: openSUSE pin differs -> 1", problems_after(edit(p.OPENSUSE, cli_arm, "0" * 64)), 1)
check("check: Debian pin differs -> 1", problems_after(edit(p.RULES, cli_arm, "0" * 64)), 1)
check("check: Fedora pin not hex -> differs in both others too",
      problems_after(edit(p.FEDORA, cli_arm, "x" * 64)) >= 1, True)
deb_binary = p.read_rules((ROOT / p.RULES).read_text())[1]
check("check: Debian binary pin not hex -> 1", problems_after(edit(p.RULES, deb_binary, "x" * 64)), 1)
check("check: Debian loses a line -> 1",
      problems_after(edit(p.RULES, "MPF_SHA256_CLI_arm64 ", "MPF_SHA256_CLI_armXX ")), 1)
check("check: Debian pins the Check x64 zip -> 1",
      problems_after(edit(p.RULES, "MPF_SHA256_Check_x64_binary", "MPF_SHA256_Check_x64")), 2)
check("check: spec macro set twice -> 1",
      problems_after(edit(p.FEDORA, "%global mpfsha_cli_x64 ", "%global mpfsha_cli_arm64 ")) >= 1, True)

# --- take: the gate on MPF's run ---------------------------------------------------
check("take: run done, zips uploaded during it -> pins written", run_take(FakeGitHub()), (0, True, True, []))
g = FakeGitHub()
run_take(g)
check("take: downloads the six Linux and the six macOS zips", g.downloads, 12)

g = FakeGitHub()
g.run_list[0].update(status="in_progress", conclusion=None, run_started_at="2026-11-17T20:30:00Z")
check("take: run in progress -> wait, nothing written", run_take(g)[:2], (p.WAIT, False))

g = FakeGitHub()
g.run_list[0].update(status="in_progress", conclusion=None, run_started_at="2026-11-17T12:00:00Z")
check("take: run in progress for 9 h -> refused", run_take(g)[:2], (p.REFUSED, False))

g = FakeGitHub()
g.run_list[0].update(conclusion="failure")
check("take: run failed -> refused", run_take(g)[:2], (p.REFUSED, False))

g = FakeGitHub()
g.run_list = []
check("take: no run for the commit -> refused", run_take(g)[:2], (p.REFUSED, False))

g = FakeGitHub()
g.run_list[0]["head_branch"] = "some-branch"
check("take: only a run on another branch -> refused", run_take(g)[:2], (p.REFUSED, False))

g = FakeGitHub()
older = dict(g.run_list[0], id=6, created_at="2026-11-17T19:00:00Z", conclusion="failure")
g.run_list.insert(0, older)
check("take: failed older attempt, newer run succeeded -> written", run_take(g)[:2], (0, True))

# --- take: the zips must be that run's ---------------------------------------------
g = FakeGitHub()
g.assets[2]["updated_at"] = "2026-11-16T20:08:00Z"
check("take: one zip from before the run -> refused", run_take(g)[:2], (p.REFUSED, False))

g = FakeGitHub()
g.assets[4]["updated_at"] = "2026-11-17T20:20:00Z"
check("take: one zip from after the run -> refused", run_take(g)[:2], (p.REFUSED, False))

g = FakeGitHub()
g.assets[1]["state"] = "starter"
check("take: one zip not fully uploaded -> refused", run_take(g)[:2], (p.REFUSED, False))

g = FakeGitHub()
del g.assets[5]
check("take: one zip missing -> refused", run_take(g)[:2], (p.REFUSED, False))

g = FakeGitHub()
g.assets[0]["digest"] = None
check("take: no digest listed -> refused", run_take(g)[:2], (p.REFUSED, False))

g = FakeGitHub()
g.served["dl://CLI/x64"] = b"something else"
check("take: download differs from the digest -> refused", run_take(g)[:2], (p.REFUSED, False))

osx_i = {a["name"]: i for i, a in enumerate(FakeGitHub().assets)}
cli_osx = p.osx_asset("CLI", "arm64", NET, CFG)
g = FakeGitHub()
del g.assets[osx_i[cli_osx]]
check("take: a macOS zip missing -> refused, Linux pins not written either", run_take(g)[:2], (p.REFUSED, False))
g = FakeGitHub()
del g.assets[osx_i[p.osx_asset("Avalonia", "x64", NET, CFG)]]
check("take: the macOS GUI zip missing -> refused", run_take(g)[:2], (p.REFUSED, False))
g = FakeGitHub()
g.assets[osx_i[cli_osx]]["updated_at"] = "2026-11-16T20:08:00Z"
check("take: a macOS zip from before the run -> refused", run_take(g)[:2], (p.REFUSED, False))
g = FakeGitHub()
g.served[f"dl://{cli_osx}"] = b"something else"
check("take: a macOS download differs from the digest -> refused", run_take(g)[:2], (p.REFUSED, False))

g = FakeGitHub()
g.tag_after = OTHER
check("take: tag moved while reading -> wait", run_take(g)[:2], (p.WAIT, False))

g = FakeGitHub()
g.tag_after = OTHER
g.assets[4]["updated_at"] = "2026-11-17T20:20:00Z"
check("take: tag moved AND a newer zip -> wait, not refused", run_take(g)[:2], (p.WAIT, False))

# --- take: libGrindCore's glibc against the wrappers' guard --------------------------
arm_gui = p.asset("Avalonia", "arm64", NET, CFG)
check("take: one bundle needs 2.35 -> refused", run_take(FakeGitHub(), {arm_gui: 35})[:2], (p.REFUSED, False))
check("take: one bundle without libGrindCore -> refused",
      run_take(FakeGitHub(), {arm_gui: None})[:2], (p.REFUSED, False))


def take_says(needs):
    """take()'s exit code and what it printed; a crash counts as an answer too."""
    root = scratch()
    try:
        out = io.StringIO()
        try:
            with contextlib.redirect_stdout(out):
                rc = p.take(FakeGitHub(), root, SHA, NET, CFG, root / "zips", now=NOW,
                            need_of=lambda path, member: needs.get(path.name, 34))
        except Exception as e:  # noqa: BLE001 -- a mutant may crash instead of refusing
            return f"crash {type(e).__name__}", out.getvalue()
        return rc, out.getvalue()
    finally:
        shutil.rmtree(root)


# 2026-12-04 (MPF a2de6a8b): the trimmed publish of MPF.CLI and MPF.Check failed, the run
# still ended 'success', and the zips held only Programs/. The refusal must say THAT,
# not send the reader after libGrindCore.
cli_x64, check_arm = p.asset("CLI", "x64", NET, CFG), p.asset("Check", "arm64", NET, CFG)
rc, said = take_says({cli_x64: getattr(p, "NO_PROGRAM", None), check_arm: getattr(p, "NO_PROGRAM", None)})
check("take: zips without the program -> refused", rc, p.REFUSED)
check("take: zips without the program -> the refusal names the missing programs",
      (f"{cli_x64} has no MPF.CLI" in said, f"{check_arm} has no MPF.Check" in said), (True, True))
check("take: zips without the program -> no libGrindCore detour", "libGrindCore" in said, False)
with tempfile.TemporaryDirectory() as td:
    only_programs = pathlib.Path(td) / "only-programs.zip"
    only_programs.write_bytes(zip_with("Programs/Redumper/bin/redumper", b"redumper"))
    no_elf = pathlib.Path(td) / "no-elf.zip"
    no_elf.write_bytes(zip_with("MPF.CLI", b"a bundle without any ELF in it"))
    check("grind_need: the bundle is not in the zip -> NO_PROGRAM",
          p.grind_need(only_programs, "MPF.CLI") is getattr(p, "NO_PROGRAM", object()), True)
    check("grind_need: the bundle is there, libGrindCore is not -> None", p.grind_need(no_elf, "MPF.CLI"), None)
low = {p.asset(*k, NET, CFG): 31 for k in p.KEYS}
check("take: all need only 2.31 -> written, guard obsolete", run_take(FakeGitHub(), low)[:3], (p.OBSOLETE, True, True))
check("take: template without grind_glibc -> refused",
      run_take(FakeGitHub(), mutate=edit(p.TEMPLATE, "grind_glibc=34", "grind_glibc=x"))[:2], (p.REFUSED, False))
check("take: guard raised to 35 -> written, guard obsolete",
      run_take(FakeGitHub(), mutate=edit(p.TEMPLATE, "grind_glibc=34", "grind_glibc=35"))[:2], (p.OBSOLETE, True))


# --- current: do the zips on the release still match? --------------------------------
def run_current(gh):
    with contextlib.redirect_stdout(io.StringIO()):
        return p.current(gh, ROOT, NET, CFG)


g = FakeGitHub()
for a, k in zip(g.assets[:6], p.KEYS, strict=True):
    a["digest"] = "sha256:" + fed_pins[k]
check("current: digests are the pins -> 0", run_current(g), 0)
g.assets[3]["digest"] = "sha256:" + "1" * 64
check("current: one zip re-uploaded -> changed", run_current(g), p.CHANGED)
g.assets[3]["digest"] = None
check("current: no digest -> cannot tell", run_current(g), p.REFUSED)


# --- fetchable: may obs-trigger.yml let OBS fetch the zips now? -------------------------
class DownGitHub(FakeGitHub):
    def release(self):
        raise OSError("HTTP Error 503: Service Unavailable")


def pinned_github():
    """The recipes' own pins on the release, the tag at the marker the scratch copy gets."""
    g = FakeGitHub()
    for a, k in zip(g.assets[:6], p.KEYS, strict=True):
        a["digest"] = "sha256:" + fed_pins[k]
    return g


def run_fetchable(gh, marker=SHA, mutate=None):
    root = scratch()
    try:
        if marker is not None:
            (root / p.MARKER).write_text(marker + "\n")
        if mutate:
            mutate(root)
        with contextlib.redirect_stdout(io.StringIO()):
            return p.fetchable(gh, root)
    finally:
        shutil.rmtree(root)


check("fetchable: tag at the marker, the six pinned zips -> 0", run_fetchable(pinned_github()), 0)
g = pinned_github()
g.tag = OTHER
check("fetchable: tag moved, old zips still there -> changed", run_fetchable(g), p.CHANGED)
g = pinned_github()
g.assets[4]["digest"] = "sha256:" + "1" * 64
check("fetchable: one zip re-uploaded for the same commit -> changed", run_fetchable(g), p.CHANGED)
g = pinned_github()
del g.assets[2]
check("fetchable: one zip gone (upload under way) -> changed", run_fetchable(g), p.CHANGED)
g = pinned_github()
g.assets[0]["state"] = "starter"
check("fetchable: one zip not fully uploaded -> changed", run_fetchable(g), p.CHANGED)
g = pinned_github()
g.assets[5]["digest"] = None
check("fetchable: one zip without a digest -> changed", run_fetchable(g), p.CHANGED)
check("fetchable: recipes name other zips (net12.0) -> changed",
      run_fetchable(pinned_github(), mutate=edit(p.OPENSUSE, "%global mpfnet         net11.0",
                                                 "%global mpfnet         net12.0")), p.CHANGED)
check("fetchable: GitHub unreadable -> cannot tell", run_fetchable(DownGitHub()), p.REFUSED)


class CutGitHub(FakeGitHub):
    def release(self):
        raise http.client.IncompleteRead(b"")


check("fetchable: an answer cut short -> cannot tell", run_fetchable(CutGitHub()), p.REFUSED)
check("fetchable: no marker -> cannot tell", run_fetchable(pinned_github(), marker=None), p.REFUSED)
check("fetchable: marker not a commit -> cannot tell", run_fetchable(pinned_github(), marker="f9a59f79"), p.REFUSED)
check("fetchable: openSUSE spec names no mpfcfg -> cannot tell",
      run_fetchable(pinned_github(), mutate=edit(p.OPENSUSE, "%global mpfcfg ", "%global mpfcfgX ")), p.REFUSED)
check("fetchable: pins inconsistent -> cannot tell",
      run_fetchable(pinned_github(), mutate=edit(p.OPENSUSE, cli_arm, "0" * 64)), p.REFUSED)


# --- building: is MPF still uploading this commit's zips? -----------------------------
def run_building(**changes):
    g = FakeGitHub()
    if "run_list" in changes:
        g.run_list = changes.pop("run_list")
    elif changes:
        g.run_list[0].update(changes)
    with contextlib.redirect_stdout(io.StringIO()):
        return p.building(g, SHA, now=NOW)


going = {"status": "in_progress", "conclusion": None, "run_started_at": "2026-11-17T20:30:00Z"}
check("building: run going -> wait", run_building(**going), p.WAIT)
check("building: run queued -> wait", run_building(**dict(going, status="queued")), p.WAIT)
check("building: run done -> no", run_building(), 0)
check("building: run failed -> no, nothing more is coming", run_building(conclusion="failure"), 0)
check("building: run going for 9 h -> no, it is stuck",
      run_building(**dict(going, run_started_at="2026-11-17T12:00:00Z")), 0)
check("building: no run for the commit -> no", run_building(run_list=[]), 0)
check("building: only a run of another branch is going -> no", run_building(**dict(going, head_branch="wip")), 0)


class NoRuns(FakeGitHub):
    def runs(self, sha_):
        raise OSError("HTTP Error 503: Service Unavailable")


with contextlib.redirect_stdout(io.StringIO()):
    rc = p.building(NoRuns(), SHA, now=NOW)
check("building: GitHub unreadable -> cannot tell, red", rc, p.REFUSED)


# --- the real GitHub and Mirror classes: a failure that may pass is tried again --------
class Answer:
    def __init__(self, body, length=None, broken=None):
        self.headers = {} if length is None else {"Content-Length": str(length)}
        self.body, self.broken = io.BytesIO(body), broken

    def read(self, amt=None):
        if self.broken:
            raise self.broken
        return self.body.read(amt)

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


PAYLOAD = b'{"object": {"sha": "abc"}}'
whole = lambda: Answer(PAYLOAD, len(PAYLOAD))  # noqa: E731
short = lambda: Answer(PAYLOAD[:7], len(PAYLOAD))  # noqa: E731
chunked_short = lambda: Answer(b"", broken=http.client.IncompleteRead(b"ab"))  # noqa: E731
timeout = TimeoutError("_ssl.c:989: The handshake operation timed out")
gone = urllib.error.HTTPError("u", 404, "Not Found", {}, None)
bad_gateway = urllib.error.HTTPError("u", 502, "Bad Gateway", {}, None)


def net(answers, fn):
    """-> (what fn() returned or the error's name, number of requests); request n gets answers[n]
    (the last one again and again)."""
    answers, seen = list(answers), []

    def opener(req, timeout=None):
        seen.append(1)
        a = answers.pop(0) if len(answers) > 1 else answers[0]
        if isinstance(a, BaseException):
            raise a
        return a()

    real_open, real_sleep = urllib.request.urlopen, time.sleep
    urllib.request.urlopen, time.sleep = opener, lambda _: None
    try:
        with contextlib.redirect_stderr(io.StringIO()):
            got = fn()
    except Exception as e:  # noqa: BLE001 -- the name is what the case asks
        got = type(e).__name__
    finally:
        urllib.request.urlopen, time.sleep = real_open, real_sleep
    return got, len(seen)


api = p.GitHub()
check("api: a TLS timeout, then the answer", net([timeout, whole], api.tag_sha), ("abc", 2))
check("api: 502, then the answer", net([bad_gateway, whole], api.tag_sha), ("abc", 2))
check("api: a chunked body cut short, then whole", net([chunked_short, whole], api.tag_sha), ("abc", 2))
check("api: 404 is not tried again", net([gone], api.tag_sha), ("HTTPError", 1))
check("api: a timeout every time -> raised after four", net([timeout], api.tag_sha), ("TimeoutError", 4))


def fetch_zip(answers):
    with tempfile.TemporaryDirectory() as td:
        dest = pathlib.Path(td) / "a.zip"
        got, n = net(answers, lambda: api.download("https://example.invalid/a.zip", dest))
        return got, n, dest.read_bytes() if dest.is_file() else None


check("zip: a TLS timeout, then whole", fetch_zip([timeout, whole]), (sha(PAYLOAD), 2, PAYLOAD))
check("zip: cut short, then whole: the file holds one copy", fetch_zip([short, whole]), (sha(PAYLOAD), 2, PAYLOAD))
check("zip: cut short every time -> an error", fetch_zip([short])[:2], ("Truncated", 4))
check("mirror: reading the releases is tried again",
      net([timeout, lambda: Answer(b"[]", 2)], p.Mirror().releases), ([], 2))
check("mirror: a POST is not repeated", net([timeout], lambda: p.Mirror()._call("POST", "https://example.invalid/u", {})),
      ("TimeoutError", 1))

# --- mirror: this repository's copy of the macOS zips ---------------------------------
class FakeMirror:
    """Releases in memory; GitHub's digest is the sha256 of what was uploaded.

    lag=n: after a write, the next n reads still list the releases as they were before the first
    write (run 46950048638 read none of the six it had just uploaded). slept: what mirror waited.
    """

    def __init__(self, releases=(), lag=0):
        self.rels = [copy.deepcopy(r) for r in releases]
        self.calls = []
        self.next_id = 1000
        self.lag, self.behind, self.before = lag, 0, None
        self.slept = []

    def _id(self):
        self.next_id += 1
        return self.next_id

    def _write(self):
        if self.before is None:
            self.before = copy.deepcopy(self.rels)
        self.behind = self.lag

    def releases(self):
        if self.behind:
            self.behind -= 1
            return copy.deepcopy(self.before)
        return copy.deepcopy(self.rels)

    def create(self, tag, title, notes):
        self.calls.append(("create", tag))
        self._write()
        rel = {"id": self._id(), "tag_name": tag, "draft": False, "assets": []}
        self.rels.append(rel)
        return copy.deepcopy(rel)

    def _rel(self, rel_id):
        return next(r for r in self.rels if r["id"] == rel_id)

    def upload(self, rel, path):
        self.calls.append(("upload", path.name))
        self._write()
        a = {"id": self._id(), "name": path.name, "state": "uploaded",
             "digest": "sha256:" + sha(path.read_bytes())}
        self._rel(rel["id"])["assets"].append(a)
        return copy.deepcopy(a)

    def delete_asset(self, a):
        self.calls.append(("delete_asset", a["name"]))
        self._write()
        for r in self.rels:
            r["assets"] = [x for x in r["assets"] if x["id"] != a["id"]]

    def delete(self, rel):
        self.calls.append(("delete", rel["tag_name"]))
        self.rels = [r for r in self.rels if r["id"] != rel["id"]]


def mirror_root(with_zips=True, mutate=None):
    root = scratch()
    (root / p.MARKER).write_text(SHA + "\n")
    if with_zips:
        (root / "zips").mkdir()
        for n, b in OSX.items():
            (root / "zips" / n).write_bytes(b)
    if mutate:
        mutate(root)
    return root


def run_mirror(m, **kw):
    root = mirror_root(**kw)
    out = io.StringIO()
    try:
        with contextlib.redirect_stdout(out):
            return p.mirror(m, root, root / "zips", sleep=m.slept.append)
    finally:
        m.out = out.getvalue()
        shutil.rmtree(root)


SNAP = p.SNAP_RE.findall((ROOT / p.FEDORA).read_text())[0]
TAG = f"mpf-osx-{SNAP}"


def full_release(rel_id=1, tag=TAG, data=None):
    data = data or OSX
    return {"id": rel_id, "tag_name": tag, "draft": False,
            "assets": [{"id": rel_id * 10 + i, "name": n, "state": "uploaded", "digest": "sha256:" + sha(b)}
                       for i, (n, b) in enumerate(data.items())]}


m = FakeMirror()
check("mirror: no release yet -> made, six uploads, 0", (run_mirror(m), [c[0] for c in m.calls]),
      (0, ["create"] + ["upload"] * 6))
check("mirror: ... the tag is mpf-osx-<mpfsnap of the spec>", m.rels[0]["tag_name"], TAG)
m = FakeMirror([full_release()])
check("mirror: release already holds the six -> 0, nothing written, no wait",
      (run_mirror(m), m.calls, m.slept), (0, [], []))
m = FakeMirror(lag=3)
check("mirror: GitHub lists the new release late (3 reads) -> waits, reads again, 0",
      (run_mirror(m), [c[0] for c in m.calls], m.slept), (0, ["create"] + ["upload"] * 6, list(p.MIRROR_SETTLE[:3])))
check("mirror: ... the waits cover at least a minute (run 46950048638 missed uploads 25 s old)",
      sum(p.MIRROR_SETTLE) >= 60, True)
m = FakeMirror(lag=len(p.MIRROR_SETTLE) + 1)
check("mirror: still listed late after every wait -> refused, says the next run checks again",
      (run_mirror(m), m.slept, "next run uploads what is missing" in m.out, "deletes it" in m.out),
      (p.REFUSED, list(p.MIRROR_SETTLE), True, False))
m.lag, m.calls = 0, []
check("mirror: ... the next run finds the six -> 0, nothing written", (run_mirror(m), m.calls), (0, []))
half = full_release()
del half["assets"][1:]
m = FakeMirror([half])
check("mirror: an earlier run died after one upload -> the other five uploaded, 0",
      (run_mirror(m), [c[0] for c in m.calls]), (0, ["upload"] * 5))
m = FakeMirror([full_release(data={n: b for n, b in OSX.items() if "Avalonia" not in n})])
check("mirror: a release from before the GUI zips -> the two added, 0",
      (run_mirror(m), sorted(c[1] for c in m.calls)),
      (0, sorted(p.osx_asset("Avalonia", r, NET, CFG) for r in p.RIDS)))
broken = full_release()
broken["assets"][2]["state"] = "starter"
m = FakeMirror([broken])
check("mirror: an unfinished upload -> replaced, 0",
      (run_mirror(m), [c[0] for c in m.calls]), (0, ["delete_asset", "upload"]))
m = FakeMirror([full_release(data={**OSX, cli_osx: b"other bytes"})])
check("mirror: same tag, other bytes -> refused at once, nothing overwritten, a session deletes it",
      (run_mirror(m), m.calls, m.slept, "deletes it" in m.out), (p.REFUSED, [], [], True))
m = FakeMirror([full_release(data={cli_osx: b"other bytes"})], lag=3)
check("mirror: other bytes, the five uploads listed late -> refused without waiting for them",
      (run_mirror(m), m.slept), (p.REFUSED, []))
extra = full_release()
extra["assets"].append({"id": 99, "name": "notes.txt", "state": "uploaded", "digest": "sha256:" + "1" * 64})
m = FakeMirror([extra])
check("mirror: release holds a file of someone else -> refused at once",
      (run_mirror(m), m.calls, m.slept), (p.REFUSED, [], []))
draft = dict(full_release(), draft=True)
m = FakeMirror([draft])
check("mirror: release is a draft -> refused", (run_mirror(m), m.calls), (p.REFUSED, []))
nodigest = full_release()
nodigest["assets"][0]["digest"] = None
m = FakeMirror([nodigest])
check("mirror: GitHub lists no digest, after every wait -> refused (cannot tell)",
      (run_mirror(m), m.slept), (p.REFUSED, list(p.MIRROR_SETTLE)))
m = FakeMirror()
check("mirror: take left no macOS zips -> refused, no release made", (run_mirror(m, with_zips=False), m.calls),
      (p.REFUSED, []))
m = FakeMirror()
check("mirror: spec names no mpfsnap -> refused",
      (run_mirror(m, mutate=edit(p.FEDORA, "%global mpfsnap ", "%global mpfsnapX ")), m.calls), (p.REFUSED, []))


# --- prune: the oldest copies go, the newest and the formula's stay -------------------------
def run_prune(m, formula_tag, keep=3, casks=None, formula=True):
    """prune() on a scratch tap: Formula/mpf.rb naming formula_tag, plus Casks/<name>.rb = text."""
    root = scratch()
    try:
        (root / p.FORMULA).parent.mkdir(parents=True, exist_ok=True)
        if formula_tag is not None:
            (root / p.FORMULA).write_text(
                f'  url "https://github.com/{p.OWN}/releases/download/{formula_tag}/{cli_osx}"\n')
        elif formula:
            (root / p.FORMULA).write_text("class Mpf < Formula\nend\n")
        for name, text in (casks or {}).items():
            (root / "Casks").mkdir(exist_ok=True)
            (root / "Casks" / name).write_text(text)
        with contextlib.redirect_stdout(io.StringIO()):
            return p.prune(m, root, keep=keep)
    finally:
        shutil.rmtree(root)


def gui_cask(tag, template=p.MIRROR_TEMPLATE):
    """The url and version lines of a cask that names the copy `tag` through its version."""
    return (f'  version "3.12.0,{tag.removeprefix("mpf-osx-")}"\n'
            f'  url "https://github.com/{p.OWN}{template}MPF.Avalonia_{NET}_osx-#{{arch}}_{CFG}.zip"\n')


tags = [f"mpf-osx-2026111{d}000000.0123abc{d}" for d in range(6)]
others = [{"id": 900, "tag_name": "redumper-gui-vendored-1.2.0", "assets": []},
          {"id": 901, "tag_name": "mpf-osx-notes", "assets": []}]
m = FakeMirror([{"id": i, "tag_name": t, "assets": []} for i, t in enumerate(reversed(tags))] + others)
check("prune: six copies, keep 3 -> the three oldest go, nothing else",
      (run_prune(m, tags[-1]), sorted(c[1] for c in m.calls)), (0, tags[:3]))
m = FakeMirror([{"id": i, "tag_name": t, "assets": []} for i, t in enumerate(tags)])
check("prune: the formula still names an old copy -> that one stays",
      (run_prune(m, tags[1]), sorted(c[1] for c in m.calls)), (0, [tags[0], tags[2]]))
m = FakeMirror([{"id": i, "tag_name": t, "assets": []} for i, t in enumerate(tags[:2])])
check("prune: fewer than keep -> nothing deleted", (run_prune(m, tags[1]), m.calls), (0, []))
m = FakeMirror([{"id": i, "tag_name": t, "assets": []} for i, t in enumerate(tags)])
check("prune: formula names no copy -> refused, nothing deleted", (run_prune(m, None), m.calls), (p.REFUSED, []))
m = FakeMirror([{"id": i, "tag_name": t, "assets": []} for i, t in enumerate(tags)])
check("prune: no formula at all -> refused, nothing deleted",
      (run_prune(m, None, formula=False, casks={"mpf-gui.rb": gui_cask(tags[-1])}), m.calls), (p.REFUSED, []))
m = FakeMirror([{"id": i, "tag_name": t, "assets": []} for i, t in enumerate(tags)])
check("prune: the GUI cask still names an old copy through its version -> that one stays too",
      (run_prune(m, tags[1], casks={"mpf-gui.rb": gui_cask(tags[0])}), sorted(c[1] for c in m.calls)),
      (0, [tags[2]]))
m = FakeMirror([{"id": i, "tag_name": t, "assets": []} for i, t in enumerate(tags)])
check("prune: a cask that names no copy (redumper-gui) -> ignored",
      (run_prune(m, tags[1], casks={"redumper-gui.rb": '  url "https://example.invalid/#{version}.dmg"\n'}),
       sorted(c[1] for c in m.calls)), (0, [tags[0], tags[2]]))
m = FakeMirror([{"id": i, "tag_name": t, "assets": []} for i, t in enumerate(tags)])
check("prune: a cask names a copy through another template -> refused, nothing deleted",
      (run_prune(m, tags[1], casks={"mpf-gui.rb": gui_cask(tags[0], "/releases/download/mpf-osx-#{version.csv.last}/")}),
       m.calls), (p.REFUSED, []))
m = FakeMirror([{"id": i, "tag_name": t, "assets": []} for i, t in enumerate(tags)])
check("prune: the GUI cask's version has no snapshot -> refused, nothing deleted",
      (run_prune(m, tags[1], casks={"mpf-gui.rb": gui_cask(tags[0]).replace(",2026", ".2026")}), m.calls),
      (p.REFUSED, []))
check("prune: this repository's tap as committed -> readable, formula and cask name the spec's copy",
      p.named_mirrors(ROOT), ({TAG}, []))
root = scratch()
try:
    (root / p.FORMULA).parent.mkdir(parents=True, exist_ok=True)
    (root / p.FORMULA).write_text(f'  url "https://github.com/{p.OWN}/releases/download/{tags[0]}/{cli_osx}"\n')
    (root / "Casks").mkdir()
    shutil.copy(ROOT / "Casks" / "mpf-gui.rb", root / "Casks")
    check("prune: Casks/mpf-gui.rb as committed keeps the spec's copy by itself",
          p.named_mirrors(root), ({tags[0], TAG}, []))
finally:
    shutil.rmtree(root)

print(f"\n{failures} failure(s)")
sys.exit(1 if failures else 0)

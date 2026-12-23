#!/usr/bin/env python3
"""Decision tests for cask-lag.py -- run in CI on every push (scripts/lint.sh).

The judging functions are the script's own, unmodified; brew's output is given
as fixtures in the shape `brew info --cask --json=v2` prints, GitHub is
replaced by a function (and urlopen by a fake, for the reading itself). Exit 1
if any case disagrees.

CASKLAG=<path> runs the cases against another copy of the script; each group was
seen to fail against a deliberately broken one (see the commit message).
"""
import contextlib
import datetime
import importlib.util
import io
import json
import os
import pathlib
import sys
import tempfile
import urllib.error

import yaml

sys.dont_write_bytecode = True
HERE = pathlib.Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("casklag", os.environ.get("CASKLAG", HERE / "cask-lag.py"))
s = importlib.util.module_from_spec(spec)
spec.loader.exec_module(s)

failures = 0
NOW = datetime.datetime(2026, 12, 21, 12, 0, tzinfo=datetime.timezone.utc)
DX = "gmipf/media-preservation/disc-xplorer"
RG = "gmipf/media-preservation/redumper-gui"
MPF = "gmipf/media-preservation/mpf-gui"
REPO = "https://github.com/whatever-industries/disc-xplorer/releases/download"
MIRROR = "https://github.com/gmipf/packaging-media-preservation/releases/download/mpf-osx-20261221024305.f650d773"


def check(label, got, want):
    global failures
    ok = got == want
    failures += not ok
    print(f"{'ok  ' if ok else 'FAIL'} {label}: {got!r}" + ("" if ok else f" (expected {want!r})"))


def outcome(fn, *args):
    try:
        return fn(*args)
    except Exception as e:
        return type(e).__name__


def rel(tag, hours_ago, **flags):
    stamp = (NOW - datetime.timedelta(hours=hours_ago)).strftime("%Y-%m-%dT%H:%M:%SZ")
    return {"tag_name": tag, "published_at": stamp, "draft": False, "prerelease": False, **flags}


def cask(token=DX, version="2.2.3", url=None):
    return {"token": token.rsplit("/", 1)[1], "full_token": token, "version": version,
            "url": url if url is not None else f"{REPO}/v{version}/Disc.Xplorer_macOS_ARM_v{version}.zip"}


def releases(*rels):
    """A GitHub stand-in; records what was asked."""
    asked = []

    def read(owner, repo):
        asked.append((owner, repo))
        return list(rels)
    read.asked = asked
    return read


def never(owner, repo):
    raise AssertionError("asked GitHub although nothing needed it")


def judge(c, read, now=NOW):
    return outcome(lambda: s.judge({"casks": [c]}, read, now)[0])


def level(c, read):
    r = judge(c, read)
    return r[0] if isinstance(r, tuple) else r


def message(c, read):
    r = judge(c, read)
    return r[2] if isinstance(r, tuple) else r


OWN = rel("v2.2.3", 500)

# --- the race this exists for: a fresh release is the watcher's -------------
g = releases(rel("v2.2.4", 1), OWN)
check("2.2.4 one hour old: notice, not red", level(cask(), g), "notice")
check("the releases asked: those of the cask URL's repository", g.asked, [("whatever-industries", "disc-xplorer")])
check("71.9 h old: still notice", level(cask(), releases(rel("v2.2.4", 71.9), OWN)), "notice")
check("72 h old: red", level(cask(), releases(rel("v2.2.4", 72), OWN)), "ERROR")
check("ten days old: red", level(cask(), releases(rel("v2.2.4", 240), OWN)), "ERROR")

# --- the age is that of the oldest release missed ----------------------------
DAILY = [rel("v2.2.7", 13.6), rel("v2.2.6", 40), rel("v2.2.5", 70), rel("v2.2.4", 152), OWN]
check("a daily releaser, the cask stuck since six days: red", level(cask(), releases(*DAILY)), "ERROR")
check("... naming the first and the latest missed release",
      "v2.2.4 (latest v2.2.7) is 152.0 h old" in message(cask(), releases(*DAILY)), True)
check("a daily releaser, the cask one behind: notice",
      level(cask(version="2.2.6"), releases(*DAILY)), "notice")
check("the order of GitHub's list does not matter", level(cask(), releases(*reversed(DAILY))), "ERROR")

# --- what is no release the watcher missed -----------------------------------
check("nothing newer: ok", level(cask(), releases(OWN, rel("v2.2.2", 600))), "ok")
# A tag pushed before its release is not in the list of releases at all.
check("a tag without a release is nothing: ok", level(cask(), releases(OWN)), "ok")
check("a pre-release, 100 h old: ok",
      level(cask(), releases(rel("v2.3.0-beta", 100, prerelease=True), rel("v2.2.4", 100, prerelease=True), OWN)),
      "ok")
check("a draft: ok", level(cask(), releases(rel("v2.2.4", 100, draft=True), OWN)), "ok")
check("a release without a publication time: ok",
      level(cask(), releases(dict(rel("v2.2.4", 100), published_at=None), OWN)), "ok")
check("a backport published after ours: ok", level(cask(), releases(rel("v2.1.19", 100), OWN)), "ok")
check("2.10 is newer than 2.9, not older",
      level(cask(version="2.9"), releases(rel("v2.10", 100), rel("v2.9", 500))), "ERROR")
check("2.2.3.0 is 2.2.3: ok", level(cask(), releases(rel("v2.2.3.0", 100), OWN)), "ok")

# --- a tag of another form ----------------------------------------------------
check("another form, published after ours, 100 h: red", level(cask(), releases(rel("2.3.0", 100), OWN)), "ERROR")
check("another form, published after ours, 3 h: notice", level(cask(), releases(rel("2.3.0", 3), OWN)), "notice")
check("another form, published before ours: ok", level(cask(), releases(rel("nightly", 900), OWN)), "ok")

# --- the cask's own release is gone ------------------------------------------
check("ours withdrawn: red", level(cask(), releases(rel("v2.2.2", 600))), "ERROR")
check("ours turned pre-release: red", level(cask(), releases(dict(OWN, prerelease=True), rel("v2.2.2", 600))), "ERROR")
check("ours turned draft: red", level(cask(), releases(dict(OWN, draft=True))), "ERROR")
check("no releases at all: red", level(cask(), releases()), "ERROR")


# --- what cannot be judged is red ---------------------------------------------
def unread(owner, repo):
    raise s.Unmeasured("GitHub answered 403")


check("releases cannot be read: red", level(cask(), unread), "ERROR")
check("URL no GitHub release download: red, GitHub not asked",
      level(cask(url="https://example.org/dx-2.2.3.zip"), never), "ERROR")
check("URL tag without the version: red, GitHub not asked",
      level(cask(url=f"{REPO}/latest/dx.zip"), never), "ERROR")
check("a version that is no number: red, GitHub not asked",
      level(cask(version="2.2.3,abc", url=f"{REPO}/v2.2.3,abc/dx.zip"), never), "ERROR")
check("no version: red", level(cask(version="", url=f"{REPO}/v2.2.3/dx.zip"), never), "ERROR")
g = releases(rel("2.2.3", 500), rel("2.2.4", 1))
check("a tag without v: compared as it is",
      level(cask(url="https://github.com/o/r/releases/download/2.2.3/dx-2.2.3.zip"), g), "notice")

# --- the declared exception ----------------------------------------------------
mpf = cask(MPF, "3.12.0,20261221024305.f650d773", f"{MIRROR}/MPF.Avalonia_net11.0_osx-arm64_debug.zip")
check("mpf-gui on its mirror: ok, GitHub not asked", level(mpf, never), "ok")
moved = dict(mpf, url="https://github.com/SabreTools/MPF/releases/download/rolling/x.zip")
check("mpf-gui moved off the mirror: judged again (red)", level(moved, never), "ERROR")
check("another cask with the same mirror URL is not excepted",
      level(cask(DX, "2.2.3", f"{MIRROR}/x.zip"), never), "ERROR")
for name in s.NO_UPSTREAM:
    token = name.rsplit("/", 1)[1]
    check(f"the exception for {token} has its cask", (HERE.parent / "Casks" / f"{token}.rb").is_file(), True)

# --- several casks: each judged on its own --------------------------------------
RG_URL = "https://github.com/Deterous/Redumper-GUI/releases/download/v1.2.1/Redumper-GUI-macOS-arm64.dmg"


def two(owner, repo):
    return [rel("v1.2.1", 500)] if repo == "Redumper-GUI" else [rel("v2.2.4", 3), OWN]


got = s.judge({"casks": [cask(), mpf, cask(RG, "1.2.1", RG_URL)]}, two, NOW)
check("one fresh, one excepted, one current", [(lvl, c) for lvl, c, _ in got],
      [("notice", DX), ("ok", MPF), ("ok", RG)])


# --- reading the releases -------------------------------------------------------
def urlopen_gives(result):
    asked = []

    def opener(req, timeout):
        asked.append(req.full_url)
        if isinstance(result, Exception):
            raise result
        return io.BytesIO(result)
    return opener, asked


def read(result):
    real = s.urllib.request.urlopen
    opener, asked = urlopen_gives(result)
    s.urllib.request.urlopen = opener
    try:
        return outcome(s.github_releases, "o", "r"), asked
    finally:
        s.urllib.request.urlopen = real


got, asked = read(b'[{"tag_name": "v1"}]')
check("read: the list", got, [{"tag_name": "v1"}])
check("read: 100 releases of the repository asked", asked,
      ["https://api.github.com/repos/o/r/releases?per_page=100"])
check("read: HTTP 403 -> Unmeasured", read(urllib.error.HTTPError("u", 403, "x", {}, None))[0], "Unmeasured")
try:
    s.urllib.request.urlopen, real = urlopen_gives(urllib.error.HTTPError("u", 403, "x", {}, None))[0], s.urllib.request.urlopen
    s.github_releases("o", "r")
except s.Unmeasured as e:
    check("read: the message names GitHub's status", "GitHub answered 403" in str(e), True)
finally:
    s.urllib.request.urlopen = real
check("read: no connection -> Unmeasured", read(urllib.error.URLError("x"))[0], "Unmeasured")
check("read: a timeout -> Unmeasured", read(TimeoutError())[0], "Unmeasured")
check("read: not JSON -> Unmeasured", read(b"<html>")[0], "Unmeasured")
check("read: an object instead of a list -> Unmeasured", read(b'{"message": "x"}')[0], "Unmeasured")


# --- the exit code ----------------------------------------------------------------
def run_main(casks, read_fn):
    real = s.github_releases
    s.github_releases = read_fn
    try:
        with tempfile.TemporaryDirectory() as t:
            path = pathlib.Path(t) / "info.json"
            path.write_text(json.dumps({"formulae": [], "casks": casks}))
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                rc = s.main(["cask-lag.py", str(path)])
        return rc, out.getvalue()
    finally:
        s.github_releases = real


def now_rel(tag, hours_ago):
    stamp = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(hours=hours_ago)
    return {"tag_name": tag, "published_at": stamp.strftime("%Y-%m-%dT%H:%M:%SZ"), "draft": False,
            "prerelease": False}


rc, out = run_main([cask()], lambda o, r: [now_rel("v2.2.4", 100), now_rel("v2.2.3", 500)])
check("main: an ERROR -> exit 1 with an annotation", (rc, "::error::" in out), (1, True))
rc, out = run_main([cask()], lambda o, r: [now_rel("v2.2.4", 1), now_rel("v2.2.3", 500)])
check("main: a notice -> exit 0 with an annotation", (rc, "::notice::" in out), (0, True))
check("main: no cask -> exit 1", run_main([], never)[0], 1)

if failures:
    print(f"{failures} case(s) disagree")
# homebrew.yml runs it on exactly one leg, chosen by a matrix property and not
# by a label repeated in the `if:` (2026-12-23: a matrix change alone would have
# skipped the step, green).
brew = yaml.safe_load((HERE.parent / ".github" / "workflows" / "homebrew.yml").read_text())["jobs"]["formulae"]
steps = [s for s in brew["steps"] if "cask-lag.py" in str(s.get("run", ""))]
check("homebrew.yml: one step runs cask-lag.py, on the leg that says cask_lag",
      [s.get("if") for s in steps], ["matrix.cask_lag"])
check("homebrew.yml: exactly one matrix leg says cask_lag",
      sum(bool(leg.get("cask_lag")) for leg in brew["strategy"]["matrix"].get("include", [])), 1)

sys.exit(1 if failures else 0)

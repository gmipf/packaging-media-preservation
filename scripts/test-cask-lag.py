#!/usr/bin/env python3
"""Decision tests for cask-lag.py -- run in CI on every push (scripts/lint.sh).

The judging function is the script's own, unmodified; brew's output is given as
fixtures in the shape `brew livecheck --json --full-name` and
`brew info --cask --json=v2` print, GitHub is replaced by a function. Exit 1 if
any case disagrees.

CASKLAG=<path> runs the cases against another copy of the script; each group was
seen to fail against a deliberately broken one (see the commit message).
"""
import datetime
import importlib.util
import os
import pathlib
import sys

sys.dont_write_bytecode = True
HERE = pathlib.Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("casklag", os.environ.get("CASKLAG", HERE / "cask-lag.py"))
s = importlib.util.module_from_spec(spec)
spec.loader.exec_module(s)

failures = 0
NOW = datetime.datetime(2026, 12, 21, 12, 0, tzinfo=datetime.timezone.utc)
DX = "gmipf/media-preservation/disc-xplorer"
# brew info names the URL of the version the cask has.
DX_URL = "https://github.com/whatever-industries/disc-xplorer/releases/download/v2.2.3/Disc.Xplorer_macOS_ARM_v2.2.3.zip"
MPF = "gmipf/media-preservation/mpf-gui"


def check(label, got, want):
    global failures
    ok = got == want
    failures += not ok
    print(f"{'ok  ' if ok else 'FAIL'} {label}: {got!r}" + ("" if ok else f" (expected {want!r})"))


def info(*pairs):
    return {"formulae": [], "casks": [{"token": t.rsplit("/", 1)[1], "full_token": t, "url": u} for t, u in pairs]}


def lc(cask, current, latest, outdated):
    return {"cask": cask, "version": {"current": current, "latest": latest, "outdated": outdated,
                                      "newer_than_upstream": False}}


def released(hours_ago):
    """A GitHub stand-in: every release was published `hours_ago` before NOW; records the asks."""
    asked = []

    def published(owner, repo, tag):
        asked.append((owner, repo, tag))
        return NOW - datetime.timedelta(hours=hours_ago)
    published.asked = asked
    return published


def never(owner, repo, tag):
    raise AssertionError("asked GitHub although nothing was behind")


def levels(livecheck, inf, published):
    return [(lvl, c) for lvl, c, _m in s.judge(livecheck, inf, published, NOW)]


# --- the race this exists for: a fresh release is the watcher's -------------
g = released(1)
check("2.2.4 one hour old: notice, not red", levels([lc(DX, "2.2.3", "2.2.4", True)], info((DX, DX_URL)), g),
      [("notice", DX)])
check("the release asked about: the cask URL's repository, its tag with the newer version", g.asked,
      [("whatever-industries", "disc-xplorer", "v2.2.4")])
check("71.9 h old: still notice",
      levels([lc(DX, "2.2.3", "2.2.4", True)], info((DX, DX_URL)), released(71.9)), [("notice", DX)])

# --- a watcher that did not take it in time ----------------------------------
check("72 h old: red", levels([lc(DX, "2.2.3", "2.2.4", True)], info((DX, DX_URL)), released(72)),
      [("ERROR", DX)])
check("ten days old: red", levels([lc(DX, "2.2.3", "2.2.4", True)], info((DX, DX_URL)), released(240)),
      [("ERROR", DX)])

# --- nothing behind ----------------------------------------------------------
check("same version: ok, GitHub not asked", levels([lc(DX, "2.2.3", "2.2.3", False)], info((DX, DX_URL)), never),
      [("ok", DX)])
check("livecheck skipped on purpose (mpf-gui): ok",
      levels([{"cask": MPF, "status": "skipped", "messages": ["watch-mpf-rolling moves the version"]}],
             info((MPF, "https://github.com/gmipf/packaging-media-preservation/releases/download/x/y.zip")), never),
      [("ok", MPF)])

# --- what is not a race and so is red at once --------------------------------
check("differs without being newer: red, GitHub not asked",
      levels([lc(DX, "2.2.3", "2.2.2", False)], info((DX, DX_URL)), never), [("ERROR", DX)])
check("livecheck error: red", levels([{"cask": DX, "status": "error", "messages": ["Unable to get versions"]}],
                                     info((DX, DX_URL)), never), [("ERROR", DX)])
check("livecheck left the cask out: red", levels([], info((DX, DX_URL)), never), [("ERROR", DX)])
check("no versions in the answer: red", levels([{"cask": DX, "version": {}}], info((DX, DX_URL)), never),
      [("ERROR", DX)])


# --- an age that cannot be measured is not young -----------------------------
def nodate(owner, repo, tag):
    raise s.NoDate("no release")


check("newer, but no GitHub release to date it: red",
      levels([lc(DX, "2.2.3", "2.2.4", True)], info((DX, DX_URL)), nodate), [("ERROR", DX)])
check("newer, and the URL is no GitHub release download: red, GitHub not asked",
      levels([lc(DX, "2.2.3", "2.2.4", True)], info((DX, "https://example.org/dx-2.2.3.zip")), never),
      [("ERROR", DX)])
check("newer, and the URL's tag does not carry the version: red, GitHub not asked",
      levels([lc(DX, "2.2.3", "2.2.4", True)],
             info((DX, "https://github.com/whatever-industries/disc-xplorer/releases/download/latest/dx.zip")), never),
      [("ERROR", DX)])
g = released(1)
levels([lc(DX, "2.2.3", "2.2.4", True)],
       info((DX, "https://github.com/o/r/releases/download/2.2.3/dx-2.2.3.zip")), g)
check("a tag without v: asked as it is", g.asked, [("o", "r", "2.2.4")])

# --- several casks: each judged on its own -----------------------------------
RG = "gmipf/media-preservation/redumper-gui"
RG_URL = "https://github.com/Deterous/Redumper-GUI/releases/download/v1.2.1/Redumper-GUI-macOS-arm64.dmg"
check("one fresh, one current, one skipped",
      levels([lc(DX, "2.2.3", "2.2.4", True), lc(RG, "1.2.1", "1.2.1", False),
              {"cask": MPF, "status": "skipped", "messages": ["x"]}],
             info((DX, DX_URL), (MPF, ""), (RG, RG_URL)), released(3)),
      [("notice", DX), ("ok", MPF), ("ok", RG)])

if failures:
    print(f"{failures} case(s) disagree")
sys.exit(1 if failures else 0)

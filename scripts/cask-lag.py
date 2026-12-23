#!/usr/bin/env python3
"""cask-lag.py -- a cask behind upstream for longer than its watcher needs.

Usage (homebrew.yml, on the Mac, after the casks were installed and audited):
  brew info --cask --json=v2 <casks> > info.json
  scripts/cask-lag.py info.json      exit 1 on any ERROR

Why this exists
---------------
`brew audit --online` compares a cask's version with what livecheck finds
upstream ("Version '2.2.3' differs from '2.2.4' retrieved by livecheck") and
fails at once. Every watcher calls homebrew.yml after its bump, and the audit
looks at every cask, so a release of one cask's upstream turned whichever
watcher ran first red -- before that cask's own watcher had run. GitHub
throttles schedules (12-14.5 h median gaps, 26.5 h at most, December 2026; see
schedule-health.py), so that window is long: on 2026-12-20 the redumper watcher
went red at 19:45 CET because Disc Xplorer had released 2.2.4 that evening.

homebrew.yml therefore skips that audit
(`--except=livecheck_version,hosting_with_livecheck`: the second makes the same
comparison for a cask without a livecheck block) and asks the same question
here with time in it. The cask's watcher owns a new release:
it bumps it, or it fails red itself, or it stops running and schedule-health.py
names it after its interval plus 72 h. A cask that has missed a release for
GRACE (those 72 h) is a watcher that is broken without saying so, and that is
red here.

The age is that of the OLDEST release the cask missed, not of the newest one:
Disc Xplorer released almost daily in December 2026, and the newest release of
such an upstream is never 72 h old, however long the watcher has been stuck.

It asks GitHub's releases, as the watchers do, not `brew livecheck`: without a
livecheck block Homebrew judges a github.com download by the repository's git
tags (livecheck/strategy/git.rb), so a tag pushed before its release was
published (Disc Xplorer builds for a quarter of an hour in between), a tag
without one, or a pre-release looked like a release the watcher had missed.

What it judges, per cask homebrew.yml passes
--------------------------------------------
  ok      no stable release is newer than the cask's version, or the cask is
          named in NO_UPSTREAM below
  notice  the oldest newer release is younger than GRACE
  ERROR   the oldest newer release is GRACE or older; the cask's own release is
          not among the stable ones any more (withdrawn, turned draft or
          pre-release, or more than 100 releases back); what cannot be judged
          (no GitHub release download URL, a tag in it without the cask's
          version, a version that is no plain number, no answer from GitHub):
          an age it cannot measure is not young

A release is stable when it is neither draft nor pre-release. It is newer when
its tag, read in the form of the cask's own (v<numbers>), has higher numbers;
a tag of another form counts when it was published after the cask's release,
since its numbers cannot be compared and a renamed tag form must not hide.
"""
import datetime
import json
import os
import re
import sys
import urllib.error
import urllib.request

GRACE = datetime.timedelta(hours=72)
GITHUB_DOWNLOAD = re.compile(r"^https://github\.com/([^/]+)/([^/]+)/releases/download/([^/]+)/")
NUMBERS = r"(\d+(?:\.\d+)*)"

# Casks whose version no upstream release stands for: the start of the URL that
# makes it so (the exception ends when the URL moves), and the reason.
NO_UPSTREAM = {
    "gmipf/media-preservation/mpf-gui": (
        "https://github.com/gmipf/packaging-media-preservation/releases/download/mpf-osx-",
        "MPF publishes one moving `rolling` tag; watch-mpf-rolling mirrors each build it takes and moves the version"),
}


class Unmeasured(Exception):
    """The releases could not be read."""


def github_releases(owner, repo):
    """The 100 newest releases of owner/repo."""
    req = urllib.request.Request(
        f"https://api.github.com/repos/{owner}/{repo}/releases?per_page=100",
        headers={"Accept": "application/vnd.github+json"},
    )
    token = os.environ.get("HOMEBREW_GITHUB_API_TOKEN") or os.environ.get("GITHUB_TOKEN")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            releases = json.load(r)
    except urllib.error.HTTPError as e:
        raise Unmeasured(f"GitHub answered {e.code} for the releases of {owner}/{repo}") from e
    except (urllib.error.URLError, TimeoutError, ValueError) as e:
        raise Unmeasured(f"no answer from GitHub for the releases of {owner}/{repo}: {e}") from e
    if not isinstance(releases, list):
        raise Unmeasured(f"GitHub's answer for the releases of {owner}/{repo} is no list")
    return releases


def vkey(version):
    """'2.8.0' -> (2, 8): trailing zeros do not count."""
    parts = [int(x) for x in version.split(".")]
    while len(parts) > 1 and parts[-1] == 0:
        parts.pop()
    return tuple(parts)


def published_at(release):
    return datetime.datetime.fromisoformat(release["published_at"].replace("Z", "+00:00"))


def missed(releases, tag, current):
    """The stable releases newer than the cask's (release `tag`, version `current`), oldest first;
    None if the cask's own release is not among the stable ones."""
    stable = [r for r in releases
              if not r.get("draft") and not r.get("prerelease") and r.get("published_at")]
    own = next((r for r in stable if r.get("tag_name") == tag), None)
    if own is None:
        return None
    prefix, _, suffix = tag.partition(current)
    form = re.compile(re.escape(prefix) + NUMBERS + re.escape(suffix))
    newer = []
    for r in stable:
        m = form.fullmatch(r.get("tag_name") or "")
        if vkey(m.group(1)) > vkey(current) if m else published_at(r) > published_at(own):
            newer.append(r)
    return sorted(newer, key=published_at)


def judge_cask(cask, url, current, releases, now):
    """-> (level, message) for one cask."""
    exception = NO_UPSTREAM.get(cask)
    if exception and url.startswith(exception[0]):
        return "ok", f"not compared: {exception[1]}"
    m = GITHUB_DOWNLOAD.match(url)
    if not m:
        return "ERROR", f"{url!r} is no GitHub release download, so nothing says whether {current} is behind"
    # The release is the cask's own tag with its version in it.
    owner, repo, tag = m.groups()
    if not re.fullmatch(NUMBERS, current):
        return "ERROR", f"the version {current!r} is no plain number this script can compare"
    if current not in tag:
        return "ERROR", f"the tag {tag!r} in the cask's URL does not carry its version {current}"
    try:
        newer = missed(releases(owner, repo), tag, current)
    except Unmeasured as err:
        return "ERROR", f"cannot tell whether {current} is behind: {err}"
    if newer is None:
        return "ERROR", (f"the cask's release {tag} of {owner}/{repo} is not among its stable releases: "
                         "withdrawn, turned draft or pre-release, or more than 100 back")
    if not newer:
        return "ok", f"{current}, no newer release"
    first, last = newer[0], max(newer, key=published_at)
    hours = (now - published_at(first)).total_seconds() / 3600
    limit = GRACE.total_seconds() / 3600
    which = first["tag_name"] if first is last else f"{first['tag_name']} (latest {last['tag_name']})"
    if now - published_at(first) < GRACE:
        return "notice", (f"upstream {which} is {hours:.1f} h old, the cask has {current}; "
                          f"its watcher has until {limit:.0f} h")
    return "ERROR", f"upstream {which} is {hours:.1f} h old, the cask still has {current}: its watcher did not take it"


def judge(info, releases, now):
    """[(level, cask, message)] for every cask in `info`; level ok, notice or ERROR."""
    out = []
    for c in info["casks"]:
        cask = c["full_token"]
        level, message = judge_cask(cask, c.get("url") or "", c.get("version") or "", releases, now)
        out.append((level, cask, message))
    return out


def main(argv):
    if len(argv) != 2:
        print(__doc__.split("\n\n")[1], file=sys.stderr)
        return 2
    with open(argv[1]) as f:
        info = json.load(f)
    if not info.get("casks"):
        print("::error::cask-lag.py: no cask to judge -- the layout moved")
        return 1
    verdicts = judge(info, github_releases, datetime.datetime.now(datetime.timezone.utc))
    bad = 0
    for level, cask, msg in verdicts:
        if level == "ERROR":
            bad += 1
            print(f"::error::{cask}: {msg}")
        elif level == "notice":
            print(f"::notice::{cask}: {msg}")
        else:
            print(f"ok      {cask}: {msg}")
    print(f"{len(verdicts)} cask(s) against upstream, {bad} in error")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))

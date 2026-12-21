#!/usr/bin/env python3
"""cask-lag.py -- a cask behind upstream for longer than its watcher needs.

Usage (homebrew.yml, on the Mac, after the casks were installed and audited):
  brew livecheck --cask --json --full-name <casks> > livecheck.json
  brew info --cask --json=v2 <casks>               > info.json
  scripts/cask-lag.py livecheck.json info.json      exit 1 on any ERROR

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
names it after its interval plus 72 h. A cask still behind a release that is
older than GRACE (those 72 h) is a watcher that is broken without saying so,
and that is red here.

What it judges, per cask homebrew.yml passes
--------------------------------------------
  ok      livecheck finds the cask's own version, or livecheck is skipped on
          purpose (mpf-gui: its own `skip` with the reason)
  notice  upstream is newer, and its release is younger than GRACE
  ERROR   upstream is newer and its release is GRACE or older; livecheck finds
          a version that differs without being newer (upstream withdrew ours?);
          livecheck failed or left the cask out; the newer release cannot be
          dated (no GitHub release download URL, a tag in it without the
          cask's version, no such release, no answer) -- an age it cannot
          measure is not young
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


class NoDate(Exception):
    """The newer release could not be dated."""


def github_published(owner, repo, tag):
    """When the GitHub release `tag` of owner/repo was published."""
    req = urllib.request.Request(
        f"https://api.github.com/repos/{owner}/{repo}/releases/tags/{tag}",
        headers={"Accept": "application/vnd.github+json"},
    )
    token = os.environ.get("HOMEBREW_GITHUB_API_TOKEN") or os.environ.get("GITHUB_TOKEN")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            published = json.load(r).get("published_at")
    except urllib.error.HTTPError as e:
        raise NoDate(f"GitHub answered {e.code} for the release {tag} of {owner}/{repo}") from e
    except (urllib.error.URLError, TimeoutError, ValueError) as e:
        raise NoDate(f"no answer from GitHub for the release {tag} of {owner}/{repo}: {e}") from e
    if not published:
        raise NoDate(f"the release {tag} of {owner}/{repo} has no publication time (a draft?)")
    return datetime.datetime.fromisoformat(published.replace("Z", "+00:00"))


def judge(livecheck, info, published, now):
    """[(level, cask, message)] for every cask in `info`; level ok, notice or ERROR."""
    urls = {c["full_token"]: c.get("url") or "" for c in info["casks"]}
    seen = {e.get("cask"): e for e in livecheck}
    out = []
    for cask, url in urls.items():
        e = seen.get(cask)
        if e is None:
            out.append(("ERROR", cask, "livecheck said nothing about it"))
            continue
        said = "; ".join(e.get("messages") or [])
        if e.get("status") == "skipped":
            out.append(("ok", cask, f"livecheck skipped: {said}"))
            continue
        # A failed check (status "error") carries no versions either.
        v = e.get("version") or {}
        current, latest = v.get("current"), v.get("latest")
        if not current or not latest:
            out.append(("ERROR", cask, f"livecheck found no versions ({e.get('status')}: {said})"))
            continue
        if current == latest:
            out.append(("ok", cask, f"{current}, as upstream"))
            continue
        if not v.get("outdated"):
            out.append(("ERROR", cask, f"cask {current}, upstream {latest}: differs, but is not newer"))
            continue
        m = GITHUB_DOWNLOAD.match(url)
        if not m:
            out.append(("ERROR", cask, f"upstream {latest} is newer than {current}, and {url!r} "
                                       "is no GitHub release download, so its age is unknown"))
            continue
        # The release is the cask's own tag with the newer version in it.
        owner, repo, tag = m.groups()
        if current not in tag:
            out.append(("ERROR", cask, f"upstream {latest} is newer than {current}, and the tag {tag!r} "
                                       "in the cask's URL does not carry its version, so its age is unknown"))
            continue
        try:
            when = published(owner, repo, tag.replace(current, latest))
        except NoDate as err:
            out.append(("ERROR", cask, f"upstream {latest} is newer than {current}: {err}"))
            continue
        age = now - when
        hours = age.total_seconds() / 3600
        if age < GRACE:
            out.append(("notice", cask, f"upstream {latest} is {hours:.1f} h old, the cask has {current}; "
                                        f"its watcher has until {GRACE.total_seconds() / 3600:.0f} h"))
        else:
            out.append(("ERROR", cask, f"upstream {latest} is {hours:.1f} h old, the cask still has {current}: "
                                       "its watcher did not take it"))
    return out


def main(argv):
    if len(argv) != 3:
        print(__doc__.split("\n\n")[1], file=sys.stderr)
        return 2
    with open(argv[1]) as f:
        livecheck = json.load(f)
    with open(argv[2]) as f:
        info = json.load(f)
    if not info.get("casks"):
        print("::error::cask-lag.py: no cask to judge -- the layout moved")
        return 1
    verdicts = judge(livecheck, info, github_published, datetime.datetime.now(datetime.timezone.utc))
    bad = 0
    for level, cask, msg in verdicts:
        if level == "ERROR":
            bad += 1
            print(f"::error::{cask}: {msg}")
        elif level == "notice":
            print(f"::notice::{cask}: {msg}")
        else:
            print(f"ok      {cask}: {msg}")
    print(f"{len(verdicts)} cask(s) against upstream, {bad} behind for {GRACE.total_seconds() / 3600:.0f} h or more")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))

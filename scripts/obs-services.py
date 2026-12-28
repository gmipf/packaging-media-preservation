#!/usr/bin/env python3
"""obs-services.py -- ask OBS again where a source service failed.

Usage:
  OBS_TOKEN=... scripts/obs-services.py <package> ...

obs-trigger.yml asks OBS to run the source services; whether OBS could then
fetch every Source: URL it did not look. One download that fails for a moment
leaves the package `broken` on every target until the next refresh, and the
health check in between mails a failure (dreamdump, 2026-12-28: codeberg did
not deliver a release file that was there before and after).

So this waits for the services and re-runs the failed ones, TRIES runs in all.
It does not judge: a package that still fails is a warning here and stays
`broken` on OBS, which obs-health.py turns red. Exit 0 unless it is called wrong.
"""
import os
import sys
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

import netretry

PROJECT = "home:gmipf:media-preservation"
API = "https://api.opensuse.org"
TRIES = 3     # service runs per package, the trigger's own included
SETTLE = 30   # s before the first look: OBS may still show the run before
POLL = 30     # s
LIMIT = 600   # s to wait for the services of one round
PAUSE = 60    # s times the round, before asking again


def state(pkg):
    """(code, error) of the package's last service run; ("", "") if none."""
    with netretry.urlopen(f"{API}/public/source/{PROJECT}/{pkg}") as r:
        doc = ET.fromstring(r.read())
    if doc.tag != "directory":
        raise ValueError(f"{pkg}: expected <directory>, got <{doc.tag}>")
    info = doc.find("serviceinfo")
    if info is None:
        return "", ""
    return info.get("code", ""), " ".join((info.findtext("error") or "").split())


def settled(packages):
    """{package: (code, error)} once none runs, or LIMIT s later."""
    end = time.monotonic() + LIMIT
    time.sleep(SETTLE)
    while True:
        got = {}
        for pkg in packages:
            try:
                got[pkg] = state(pkg)
            except (OSError, ET.ParseError, ValueError) as e:
                got[pkg] = ("unreadable", " ".join(str(e).split()))
        busy = any(code in ("running", "unreadable") for code, _ in got.values())
        if not busy or time.monotonic() >= end:
            return got
        time.sleep(POLL)


def ask(pkg, token):
    query = urllib.parse.urlencode({"project": PROJECT, "package": pkg})
    request = urllib.request.Request(f"{API}/trigger/runservice?{query}", method="POST",
                                     headers={"Authorization": f"Token {token}"})
    with netretry.urlopen(request):
        pass


def main(packages, token):
    if not packages or not token:
        print("usage: OBS_TOKEN=... obs-services.py <package> ...", file=sys.stderr)
        return 2
    todo = list(packages)
    for turn in range(1, TRIES + 1):
        got = settled(todo)
        for pkg in todo:
            code, error = got[pkg]
            if code not in ("", "succeeded", "failed"):
                print(f"::warning::{pkg}: source service {code} {error}".rstrip()
                      + " -- not asked again, obs-health judges it")
        todo = [p for p in todo if got[p][0] == "failed"]
        if not todo:
            print(f":: no failed source service left (round {turn})")
            return 0
        if turn == TRIES:
            break
        for pkg in todo:
            print(f":: {pkg} -- source service failed ({got[pkg][1]}), asking again")
        time.sleep(PAUSE * turn)
        for pkg in todo:
            try:
                ask(pkg, token)
            except OSError as e:
                print(f"::warning::{pkg}: OBS refused the re-run: {e}")
    for pkg in todo:
        print(f"::warning::{pkg}: source service failed {TRIES} times: {got[pkg][1]}"
              " -- obs-health judges it")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:], os.environ.get("OBS_TOKEN", "")))

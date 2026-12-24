#!/usr/bin/env python3
"""Decision tests for netretry.py. urlopen and sleep are fakes; no network."""

import sys
import time
import urllib.error
import urllib.request

import netretry

URL = "https://example.invalid/x"
failed = []


def http(code):
    return urllib.error.HTTPError(URL, code, "x", {}, None)


def run(request, *results):
    """(what came back or the error's name, number of tries, the pauses)."""
    left, tries, pauses = list(results), [], []

    def fake(_request, timeout):
        tries.append(timeout)
        result = left.pop(0)
        if isinstance(result, Exception):
            raise result
        return result

    real = urllib.request.urlopen, time.sleep
    urllib.request.urlopen, time.sleep = fake, pauses.append
    try:
        got = netretry.urlopen(request)
    except OSError as e:
        got = f"{type(e).__name__} {getattr(e, 'code', '')}".strip()
    finally:
        urllib.request.urlopen, time.sleep = real
    return got, len(tries), pauses


def check(name, got, want):
    if got != want:
        failed.append(name)
        print(f"FAIL {name}: want {want}, got {got}")


post = urllib.request.Request(URL, data=b"x", method="POST")
check("a 503 passes", run(URL, http(503), http(502), "ok"), ("ok", 3, [5, 20]))
check("no answer passes", run(URL, urllib.error.URLError("refused"), TimeoutError(), "ok"), ("ok", 3, [5, 20]))
check("a lasting 503 reaches the caller", run(URL, *[http(503)] * 4), ("HTTPError 503", 4, [5, 20, 60]))
check("404 is an answer", run(URL, http(404), "ok"), ("HTTPError 404", 1, []))
check("401 is an answer", run(URL, http(401), "ok"), ("HTTPError 401", 1, []))
check("a write is sent once", run(post, http(503), "ok"), ("HTTPError 503", 1, []))
check("a local file is asked once", run("file:///nonexistent", urllib.error.URLError("x"), "ok"),
      ("URLError", 1, []))

print(f"{len(failed)} of 7 checks failed" if failed else "all 7 checks passed")
sys.exit(1 if failed else 0)

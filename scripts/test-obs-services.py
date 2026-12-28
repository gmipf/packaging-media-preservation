#!/usr/bin/env python3
"""Decision tests for obs-services.py. OBS and the clock are fakes; no network."""

import contextlib
import importlib.util
import io
import os
import sys
import time

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location(
    "obs_services", os.path.join(os.path.dirname(os.path.abspath(__file__)), "obs-services.py"))
svc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(svc)

failed = []
total = [0]


def check(name, got, want):
    total[0] += 1
    if got != want:
        failed.append(name)
        print(f"FAIL {name}: want {want!r}, got {got!r}")


def run(answers, refuse=0, token="t"):
    """(exit code, the packages asked again, the output). answers: {package:
    [(code, error) or an exception, one per look]}, the last one repeats."""
    clock, asked, left = [0.0], [], {p: list(a) for p, a in answers.items()}
    refusals = [refuse]

    def state(pkg):
        a = left[pkg].pop(0) if len(left[pkg]) > 1 else left[pkg][0]
        if isinstance(a, Exception):
            raise a
        return a

    def ask(pkg, _token):
        asked.append(pkg)
        if refusals[0]:
            refusals[0] -= 1
            raise OSError("503")

    real = svc.state, svc.ask, time.sleep, time.monotonic
    svc.state, svc.ask = state, ask
    time.sleep = lambda s: clock.__setitem__(0, clock[0] + s)
    time.monotonic = lambda: clock[0]
    out = io.StringIO()
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            rc = svc.main(list(answers), token)
    finally:
        svc.state, svc.ask, time.sleep, time.monotonic = real
    return rc, asked, out.getvalue()


OK, RUN, BAD = ("succeeded", ""), ("running", ""), ("failed", "Failed to download x")

rc, asked, out = run({"a": [OK], "b": [("", "")]})
check("all fine: nobody asked again", (rc, asked), (0, []))
check("all fine: no warning", "::warning" in out, False)

rc, asked, out = run({"a": [OK], "b": [BAD, OK]})
check("failed once: only that one asked again, once", (rc, asked), (0, ["b"]))
check("failed once: healed, no warning", "::warning" in out, False)

rc, asked, out = run({"a": [BAD]})
check("lasting failure: TRIES runs in all", (rc, asked), (0, ["a"] * (svc.TRIES - 1)))
check("lasting failure: warning names package and reason",
      "::warning::a: source service failed 3 times: Failed to download x" in out, True)

rc, asked, out = run({"a": [RUN, RUN, OK]})
check("running is waited for", (rc, asked, "::warning" in out), (0, [], False))

rc, asked, out = run({"a": [RUN]})
check("running for ever: given up, not asked", (rc, asked), (0, []))
check("running for ever: says so", "::warning::a: source service running" in out, True)

rc, asked, out = run({"a": [OSError("no answer")]})
check("unreadable: not asked, not fatal", (rc, asked), (0, []))
check("unreadable: says so", "::warning::a: source service unreadable no answer" in out, True)

rc, asked, out = run({"a": [BAD, BAD, OK]}, refuse=1)
check("a refused re-run is tried again", (rc, asked), (0, ["a", "a"]))
check("a refused re-run is said", "OBS refused the re-run" in out, True)

check("no token is a usage error", run({"a": [OK]}, token="")[0], 2)
check("no package is a usage error", run({})[0], 2)


class Answer:
    def __init__(self, body):
        self.body = body

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def read(self):
        return self.body


def parsed(body):
    real = svc.netretry.urlopen
    svc.netretry.urlopen = lambda _url: Answer(body)
    try:
        return svc.state("p")
    except Exception as e:  # noqa: BLE001 -- the name is the result
        return type(e).__name__
    finally:
        svc.netretry.urlopen = real


check("state: a failed run with its error",
      parsed(b'<directory><serviceinfo code="failed"><error>service error:\n  ERROR: x</error></serviceinfo></directory>'),
      ("failed", "service error: ERROR: x"))
check("state: running", parsed(b'<directory><serviceinfo code="running"/></directory>'), ("running", ""))
check("state: no service run named", parsed(b"<directory/>"), ("", ""))
check("state: another document", parsed(b"<status code='404'/>"), "ValueError")
check("state: not XML", parsed(b"<html>"), "ParseError")

print(f"{len(failed)} of {total[0]} checks failed" if failed else f"all {total[0]} checks passed")
sys.exit(1 if failed else 0)

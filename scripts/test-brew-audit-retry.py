#!/usr/bin/env python3
"""Tests for scripts/brew-audit-retry.sh and for how homebrew.yml uses it.

Part 1 runs the script against a stub brew that answers with a given exit
code per call: green at once, red once and then green, red twice. It checks
the exit code, the number of calls, that the second call repeats the first
one's arguments word for word, and the warning or error line.

Part 2 reads homebrew.yml: every `brew audit` there goes through the script,
in the formula step and in the cask step.

BREW_AUDIT_RETRY_SH points part 1 at another copy of the script, so that a
broken copy can be shown to turn this test red.
"""
import os
import pathlib
import re
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
SCRIPT = pathlib.Path(os.environ.get("BREW_AUDIT_RETRY_SH", ROOT / "scripts" / "brew-audit-retry.sh"))
WORKFLOW = ROOT / ".github" / "workflows" / "homebrew.yml"

# Answers with the next exit code from STUB_RCS on every call and writes its
# arguments, one per line, then a separator, to STUB_LOG.
STUB = """#!/bin/sh
n=0
[ -f "$STUB_LOG" ] && n=$(grep -c '^--$' "$STUB_LOG")
for a in "$@"; do printf '%s\\n' "$a" >> "$STUB_LOG"; done
echo -- >> "$STUB_LOG"
set -- $STUB_RCS
shift "$n"
exit "${1:-99}"
"""

failures = []
count = 0


def check(name, ok, detail=""):
    global count
    count += 1
    if not ok:
        failures.append(f"{name}: {detail}")


def calls(log):
    if not log.exists():
        return []
    return [c.strip("\n").split("\n") for c in log.read_text().split("--\n") if c.strip("\n")]


def run(tmp, rcs, args):
    stubs = tmp / "bin"
    stubs.mkdir(exist_ok=True)
    brew = stubs / "brew"
    brew.write_text(STUB)
    brew.chmod(0o755)
    log = tmp / "log"
    log.unlink(missing_ok=True)
    env = dict(os.environ)
    env.update(PATH=f"{stubs}:{env['PATH']}", STUB_RCS=rcs, STUB_LOG=str(log),
               BREW_AUDIT_RETRY_DELAY="0")
    r = subprocess.run(["bash", str(SCRIPT), *args], env=env, capture_output=True, text=True)
    return r, calls(log)


ARGS = ["--cask", "--strict", "--online", "--except=min_os", "gmipf/media-preservation/a b"]
WANT = ["audit", *ARGS]


def part1():
    with tempfile.TemporaryDirectory() as t:
        t = pathlib.Path(t)
        r, c = run(t, "0", ARGS)
        check("green at once: exit 0", r.returncode == 0, f"exit {r.returncode}")
        check("green at once: one call", len(c) == 1, f"{len(c)} calls")
        check("green at once: arguments", c[:1] == [WANT], f"{c}")
        check("green at once: no warning", "::warning::" not in r.stdout, r.stdout)

        r, c = run(t, "1 0", ARGS)
        check("red, then green: exit 0", r.returncode == 0, f"exit {r.returncode}")
        check("red, then green: two calls", len(c) == 2, f"{len(c)} calls")
        check("red, then green: same arguments twice", c == [WANT, WANT], f"{c}")
        check("red, then green: warning", "::warning::brew audit" in r.stdout, r.stdout)
        check("red, then green: no error", "::error::" not in r.stdout, r.stdout)

        r, c = run(t, "1 1 0", ARGS)
        check("red twice: exit not 0", r.returncode != 0, f"exit {r.returncode}")
        check("red twice: two calls, no third", len(c) == 2, f"{len(c)} calls")
        check("red twice: error", "::error::brew audit" in r.stdout, r.stdout)


def part2():
    text = WORKFLOW.read_text()
    runs = re.findall(r"^ *(?:- )?run: \|\n((?:(?: {10,}.*)?\n)+)", text, re.M)
    lines = [ln.strip() for block in runs for ln in block.splitlines()]
    bare = [ln for ln in lines if re.search(r"\bbrew audit\b", ln) and not ln.startswith("#")]
    check("homebrew.yml: no brew audit outside the script", not bare, f"{bare}")
    via = [ln for ln in lines if "scripts/brew-audit-retry.sh" in ln and not ln.startswith("#")]
    formula = [ln for ln in via if "--cask" not in ln]
    cask = [ln for ln in via if "--cask" in ln]
    check("homebrew.yml: formulae audited through the script", len(formula) >= 1, f"{via}")
    check("homebrew.yml: casks audited through the script", len(cask) >= 1, f"{via}")


part1()
part2()
if failures:
    for f in failures:
        print(f"FAIL {f}")
    print(f"{len(failures)} of {count} checks failed")
    sys.exit(1)
print(f"ok: {count} checks")

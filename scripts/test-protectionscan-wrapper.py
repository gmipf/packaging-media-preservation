#!/usr/bin/env python3
"""Behaviour tests for the protectionscan launcher wrapper -- run by lint.sh
(pre-commit and check-repo.yml).

The wrapper is printed by fedora/protectionscan/protectionscan-build.sh
(`wrapper <binary>`), the one script every lane runs (lint.sh keeps the copies
byte-identical). Here it is printed for a stub target that echoes RAN and its
arguments, and run in a real POSIX shell, with `getconf GNU_LIBC_VERSION`
stubbed to the glibc each case asks for. Each case runs under every shell
found of dash and bash (Debian's /bin/sh is dash, Fedora's is bash).
PSBUILD=<path> runs the cases against another copy of the script. Exit 1 if any
case disagrees.

What is tested is PS-GLIBC-GUARD: below glibc 2.34 the wrapper refuses a scan
with archive scanning on, because ProtectionScan's archive library needs 2.34
and a protection inside an archive then goes unreported, with exit code 0
(measured on AlmaLinux 8, 2026-12-14). The parser facts the cases encode were
measured on ProtectionScan 3.10.0 (2026-12-14): -na/--no-archives counts
anywhere, also as -na=<anything>, never in upper case; `--` ends nothing; help
comes only without arguments or with -?/-h/--help FIRST (`x -h` scans).
"""
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
BUILD = pathlib.Path(os.environ.get("PSBUILD", ROOT / "fedora/protectionscan/protectionscan-build.sh"))
SHELLS = [s for s in ("dash", "bash") if shutil.which(s)] or ["sh"]
REFUSAL = "Add -na (--no-archives)"

# (label, glibc, args, expect) -- expect "run" or "refuse"
CASES = [
    ("2.28: a scan is refused", "2.28", ["disc"], "refuse"),
    ("2.28: two paths refused", "2.28", ["a", "b"], "refuse"),
    ("2.28: -na first runs", "2.28", ["-na", "disc"], "run"),
    ("2.28: -na last runs", "2.28", ["disc", "-na"], "run"),
    ("2.28: --no-archives runs", "2.28", ["--no-archives", "disc"], "run"),
    ("2.28: -na=false runs (it turns no-archives ON)", "2.28", ["-na=false", "disc"], "run"),
    ("2.28: --no-archives=0 runs", "2.28", ["--no-archives=0", "disc"], "run"),
    ("2.28: -NA refused (not a flag to ProtectionScan)", "2.28", ["-NA", "disc"], "refuse"),
    ("2.28: --NO-ARCHIVES refused", "2.28", ["--NO-ARCHIVES", "disc"], "refuse"),
    ("2.28: -- -na runs (-- ends nothing)", "2.28", ["--", "-na", "disc"], "run"),
    ("2.28: -nax refused (another word)", "2.28", ["-nax", "disc"], "refuse"),
    ("2.28: -d -nc refused (other flags)", "2.28", ["-d", "-nc", "disc"], "refuse"),
    ("2.28: no arguments runs (help)", "2.28", [], "run"),
    ("2.28: -h runs", "2.28", ["-h"], "run"),
    ("2.28: --help runs", "2.28", ["--help"], "run"),
    ("2.28: -? runs", "2.28", ["-?"], "run"),
    ("2.28: -h first, then a path runs (help only)", "2.28", ["-h", "disc"], "run"),
    ("2.28: a path, then -h refused (it scans)", "2.28", ["disc", "-h"], "refuse"),
    ("2.28: an empty argument refused", "2.28", [""], "refuse"),
    ("2.33: refused", "2.33", ["disc"], "refuse"),
    ("2.34: a scan runs", "2.34", ["disc"], "run"),
    ("2.39: a scan runs", "2.39", ["disc"], "run"),
    ("2.100: a scan runs (numeric, not text, comparison)", "2.100", ["disc"], "run"),
    ("2.3: refused (numeric comparison)", "2.3", ["disc"], "refuse"),
    ("2.28.9000: refused", "2.28.9000", ["disc"], "refuse"),
    ("unknown glibc runs", "", ["disc"], "run"),
    ("not a glibc version runs", "x.y", ["disc"], "run"),
]


def main():
    failures = 0
    with tempfile.TemporaryDirectory() as t:
        tmp = pathlib.Path(t)
        stub = tmp / "stub"
        stub.mkdir()
        getconf = stub / "getconf"
        getconf.write_text('#!/bin/sh\n[ "$1" = GNU_LIBC_VERSION ] && [ -n "$TEST_GLIBC" ] && echo "glibc $TEST_GLIBC"\n')
        getconf.chmod(0o755)
        target = tmp / "lib" / "protectionscan" / "ProtectionScan"
        target.parent.mkdir(parents=True)
        # One argument per line, so a split or a lost argument shows.
        target.write_text('#!/bin/sh\necho RAN\nfor a in "$@"; do printf "[%s]\\n" "$a"; done\n')
        target.chmod(0o755)
        r = subprocess.run(["sh", str(BUILD), "wrapper", str(target)], check=False, capture_output=True, text=True)
        if r.returncode != 0:
            print(f"FAIL: {BUILD} wrapper exited {r.returncode}: {r.stderr.strip()}", file=sys.stderr)
            return 1
        wrapper = tmp / "bin" / "protectionscan"
        wrapper.parent.mkdir()
        wrapper.write_text(r.stdout)
        wrapper.chmod(0o755)
        for shell in SHELLS:
            for label, glibc, args, expect in CASES:
                env = {"HOME": str(tmp), "PATH": f"{stub}:/usr/bin:/bin", "TEST_GLIBC": glibc}
                r = subprocess.run([shell, str(wrapper), *args], check=False, env=env, cwd=tmp,
                                   capture_output=True, text=True, timeout=30)
                lines = r.stdout.splitlines()
                ran = lines[:1] == ["RAN"]
                if expect == "run":
                    ok = r.returncode == 0 and ran and lines[1:] == [f"[{a}]" for a in args]
                    got = f"rc={r.returncode} stdout={lines!r}"
                else:
                    ok = r.returncode == 1 and not ran and REFUSAL in r.stderr and f"has {glibc}" in r.stderr
                    got = f"rc={r.returncode} ran={ran} stderr={r.stderr.strip()[:120]!r}"
                failures += not ok
                print(f"{'ok  ' if ok else 'FAIL'} [{shell}] {label}" + ("" if ok else f": {got}"))
    if failures:
        print(f"{failures} case(s) failed", file=sys.stderr)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())

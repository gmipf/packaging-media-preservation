#!/usr/bin/env python3
"""Tests for greaseweazle-try.sh and for how watch-greaseweazle.yml uses it --
run by lint.sh and in CI (check-repo.yml).

Part 1 runs the script in a scratch tree: the tarball script and the build
helper are stubs, and what the pins file says decides what builds. Part 2 reads
the workflow: what may write runs none of the fetched code, and what runs it may
not write. Exit 1 if any case disagrees. TRY_SH and WATCH_GW_YML point at other
copies.
"""
import hashlib
import lzma
import os
import pathlib
import re
import subprocess
import sys
import tempfile

import yaml

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
SCRIPT = pathlib.Path(os.environ.get("TRY_SH", HERE / "greaseweazle-try.sh"))
WORKFLOW = pathlib.Path(os.environ.get("WATCH_GW_YML", ROOT / ".github/workflows/watch-greaseweazle.yml"))

failures = 0


def check(label, got, want):
    global failures
    ok = got == want
    failures += not ok
    print(f"{'ok  ' if ok else 'FAIL'} {label}: {got!r}" + ("" if ok else f" (expected {want!r})"))


# --------------------------------------------------------------- 1. the script

# The "tarball" holds the pins it was packed with; UNPACKABLE pins do not pack.
TARBALL_STUB = """#!/usr/bin/env bash
set -euo pipefail
if command grep -q UNPACKABLE "$VENDOR_PINS"; then exit 1; fi
t=$(mktemp -d)
mkdir -p "$t/greaseweazle-$2"
cp "$VENDOR_PINS" "$t/greaseweazle-$2/pins"
printf 'old\\n' > "$t/greaseweazle-$2/setup.py"
tar -caf "greaseweazle-$2-vendored.tar.xz" -C "$t" "greaseweazle-$2"
"""
# fails the step its pins name, and only when the recipes' patch is in
HELPER_STUB = """#!/bin/sh
command grep -qx new setup.py || { echo "patch not applied"; exit 9; }
echo "$1" >> "$STEPS"
! command grep -q "BREAKS-$1" pins
"""
PATCH = "--- a/setup.py\n+++ b/setup.py\n@@ -1 +1 @@\n-old\n+new\n"


def run_try(pins, shipped, release, patch=PATCH):
    """(assemble rc, build rc, outputs, content sums of the tarballs, the helper's steps)"""
    with tempfile.TemporaryDirectory() as td:
        t = pathlib.Path(td)
        (t / "scripts").mkdir()
        pkg = t / "fedora/greaseweazle"
        pkg.mkdir(parents=True)
        (t / "scripts/greaseweazle-try.sh").write_bytes(SCRIPT.read_bytes())
        (t / "scripts/python-vendor-tarball.sh").write_text(TARBALL_STUB)
        (pkg / "greaseweazle-build.sh").write_text(HELPER_STUB)
        (pkg / "greaseweazle-no-td02imd.patch").write_text(patch)
        (pkg / "vendor-pins").write_text(pins + "\n")
        (pkg / ".vendored").write_text(shipped + "\n")
        out, steps = t / "output", t / "steps"
        out.write_text("")
        steps.write_text("")
        env = dict(os.environ, GITHUB_OUTPUT=str(out), STEPS=str(steps), TMPDIR=str(t))
        script = str(t / "scripts/greaseweazle-try.sh")
        a = subprocess.run(["bash", script, "assemble", "1.23", str(t / "d")], env=env, capture_output=True, text=True)
        sums = {p.stem.split(".")[0]: hashlib.sha256(lzma.decompress(p.read_bytes())).hexdigest()
                for p in (t / "d").glob("*.tar.xz")}
        b = subprocess.run(["bash", script, "build", "1.23", str(t / "d"), str(release)], env=env,
                           capture_output=True, text=True)
        outputs = dict(line.split("=", 1) for line in out.read_text().splitlines())
        return a.returncode, b.returncode, outputs, sums, steps.read_text().split()


def result(pins, shipped, release, **kw):
    """(assemble rc, build rc, use, adopt, broken)"""
    a, b, o, _, _ = run_try(pins, shipped, release, **kw)
    return a, b, o.get("use"), o.get("adopt"), o.get("broken")


check("a new release, the pins as shipped: built with them, nothing to adopt",
      result("good", "good", 1), (0, 0, "new", None, None))
check("new pins that pass: adopted", result("better", "good", 0), (0, 0, "new", "1", None))
check("... also with a new release", result("better", "good", 1), (0, 0, "new", "1", None))
check("new pins that do not build, a new release: the shipped pins, and said",
      result("BREAKS-install", "good", 1), (0, 0, "old", None, "1"))
check("... that fail the selftest", result("BREAKS-selftest", "good", 1), (0, 0, "old", None, "1"))
check("... whose help cannot be read", result("BREAKS-manpage", "good", 1), (0, 0, "old", None, "1"))
check("... that do not even pack", result("UNPACKABLE", "good", 1), (0, 0, "old", None, "1"))
check("new pins that do not build, no release: nothing to publish, said, and green here (red in publish)",
      result("BREAKS-install", "good", 0), (0, 0, None, None, "1"))
check("neither pins build: red", result("BREAKS-install", "BREAKS-install-too BREAKS-install", 1),
      (0, 1, None, None, "1"))
check("the shipped pins break a new release: red, no dependency to blame",
      result("BREAKS-selftest", "BREAKS-selftest", 1), (0, 1, None, None, None))
check("the shipped pins do not pack: red", result("UNPACKABLE", "UNPACKABLE", 1)[:2], (1, 1))
check("a patch that does not apply is red", result("good", "good", 1, patch=PATCH.replace("-old", "-other"))[:3],
      (0, 1, None))

a, b, o, sums, steps = run_try("better", "good", 1)
check("assemble prints the sum of each tarball's content", (o.get("new"), o.get("old"), sums["new"] != sums["old"]),
      (sums["new"], sums["old"], True))
check("the build is install, manpage, selftest", steps, ["install", "manpage", "selftest"])
a, b, o, sums, _ = run_try("good", "good", 0)
check("the pins as shipped: one tarball", sorted(sums), ["new"])


# ------------------------------------------------------------- 2. the workflow
wf = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
jobs = wf["jobs"]
steps = {j: jobs[j].get("steps", []) for j in ("watch", "publish")}


def step(job, part):
    hits = [s for s in steps[job] if part in s.get("run", "")]
    return hits[0] if len(hits) == 1 else {}


def names(job, *parts):
    found = [next((i for i, s in enumerate(steps[job]) if p in s.get("run", "")), -1) for p in parts]
    return found == sorted(found) and -1 not in found


def has_secret(value):
    return bool(re.search(r"secrets\.|github\.token", str(value)))


writers = [j for j, job in jobs.items() if (job.get("permissions") or {}).get("contents") == "write"]
check("only the publish job may write the repository; the default is read",
      (writers, wf["permissions"]), (["publish"], {"contents": "read"}))
checkout = [s for s in steps["watch"] if "actions/checkout" in s.get("uses", "")]
check("the watch job's checkout keeps no token",
      (len(checkout), checkout[0].get("with", {}).get("persist-credentials")), (1, False))
check("no job-wide or workflow-wide token", (has_secret(jobs["watch"].get("env")), has_secret(wf.get("env"))),
      (False, False))
build = step("watch", "greaseweazle-try.sh build")
check("the build is the watch job's last step and gets no token",
      (bool(build) and steps["watch"][-1] is build, has_secret(build)), (True, False))
check("the watch job neither publishes nor pushes",
      [s.get("name") for s in steps["watch"] if re.search(r"--publish|git push|gh release", s.get("run", ""))], [])
check("the publish job runs none of the fetched code",
      [s.get("name") for s in steps["publish"]
       if re.search(r"greaseweazle-try|greaseweazle-build|\bpip\b|setup\.py", s.get("run", ""))], [])
publish = step("publish", "--publish")
check("it publishes only the content the watch job summed",
      ('--tested "$CONTENT"' in publish.get("run", ""), (publish.get("env") or {}).get("CONTENT")),
      (True, "${{ needs.watch.outputs.content }}"))
check("that sum is assemble's, taken before the build",
      jobs["watch"]["outputs"]["content"],
      "${{ steps.build.outputs.use == 'old' && steps.assemble.outputs.old || steps.assemble.outputs.new }}")
check("assemble comes before the build", names("watch", "vendor-pins.py update", "greaseweazle-try.sh assemble",
                                               "greaseweazle-try.sh build"), True)
take = step("publish", "git diff --quiet")
check("a failed watch job publishes nothing",
      (take.get("if"), [k for k in ("TAG", "VERSION", "ADOPT") if k in (jobs["publish"].get("env") or {})]),
      ("needs.watch.result == 'success'", []))
check("what the watch job found is taken before anything uses it", names("publish", "git diff --quiet",
                                                                      "printf '%s\\n' \"$PINS\""), True)
check("the watch job says which commit it read", jobs["watch"]["outputs"].get("base"), "${{ steps.base.outputs.sha }}")


def taken(moved=(), base=None):
    """(rc, the lines the step wrote to $GITHUB_ENV) in a shallow clone of a main that moved `moved` since `base`."""
    with tempfile.TemporaryDirectory() as td:
        td = pathlib.Path(td)
        who = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t",
               "GIT_COMMITTER_EMAIL": "t@t"}

        def git(*args, cwd):
            return subprocess.run(["git", *args], cwd=cwd, env=os.environ | who, check=True,
                                  capture_output=True, text=True).stdout.strip()

        def commit(paths, text):
            for p in paths:
                f = td / "origin" / p
                f.parent.mkdir(parents=True, exist_ok=True)
                f.write_text(text)
            git("add", "-A", cwd=td / "origin")
            git("commit", "-qm", text, cwd=td / "origin")

        git("init", "-q", "-b", "main", str(td / "origin"), cwd=td)
        git("config", "uploadpack.allowReachableSHA1InWant", "true", cwd=td / "origin")
        commit(["fedora/greaseweazle/a", "opensuse/greaseweazle/a", "ubuntu/greaseweazle/a",
                "Formula/greaseweazle.rb", "README.md"], "one")
        read = git("rev-parse", "HEAD", cwd=td / "origin")
        if moved:
            commit(moved, "two")
        git("clone", "-q", "--depth=1", f"file://{td / 'origin'}", "work", cwd=td)
        (td / "env").write_text("")
        got = subprocess.run(["bash", "-c", take.get("run", "exit 99")], cwd=td / "work", capture_output=True,
                             env=os.environ | {"BASE": base or read, "GITHUB_ENV": str(td / "env"),
                                               "FOUND_TAG": "v9.9", "FOUND_VERSION": "9.9", "FOUND_ADOPT": "1"})
        return got.returncode, (td / "env").read_text()


FOUND = (0, "TAG=v9.9\nVERSION=9.9\nADOPT=1\n")
check("main unmoved: what watch found is taken", taken(), FOUND)
check("main moved elsewhere: taken", taken(["README.md", "fedora/redumper/a"]), FOUND)
for path in ("fedora/greaseweazle/a", "opensuse/greaseweazle/a", "ubuntu/greaseweazle/a", "Formula/greaseweazle.rb"):
    check(f"{path} moved: left to the next run", taken([path]), (0, ""))
rc, wrote = taken(base="0" * 40)
check("a commit that cannot be read fails the step", (rc != 0, wrote), (True, ""))
check("pins, rebuild, advance, publish, name, resources, commit -- in this order",
      names("publish", "printf '%s\\n' \"$PINS\"", "vendor-pins.py rebuild", "gen.py write", "--publish",
            "bash scripts/obs/gen-deb.sh", "brew-pypi.py --write", "git commit -m"), True)
check("a new release takes the new pins only when they passed",
      re.search(r'if \[ -n "\$ADOPT" \]; then\s+python3 scripts/vendor-pins\.py release greaseweazle\s+else\s+'
                r"python3 scripts/vendor-pins\.py release greaseweazle keep", step("publish", "gen.py write").get("run", ""))
      is not None, True)
# a failed check or a broken dependency holds nothing else back
check("a failed release check or dependency update does not stop the watch job",
      (step("watch", "upstream-version.py").get("continue-on-error"),
       step("watch", "vendor-pins.py update").get("continue-on-error")), (True, True))
check("the PyPI resources and the commit run after a failure too",
      (step("publish", "brew-pypi.py --write").get("if"), step("publish", "git commit -m").get("if"),
       jobs["publish"].get("if")), ("${{ !cancelled() }}",) * 3)
check("the recipes are committed only when published and named",
      'if [ "$NAMED" != success ]; then TAG=\'\' ADOPT=\'\'; fi' in step("publish", "git commit -m").get("run", ""),
      True)
check("a half-done recipe change is dropped", step("publish", "git checkout -q -- .").get("if"), "failure()")
# what went wrong ends the run red
red = {s.get("if") for s in steps["publish"] if re.search(r"(?m)^\s*exit 1$", s.get("run", ""))
       and "::error::" in s.get("run", "") and str(s.get("if", "")).startswith("always()")}
check("check, left behind, broken, brew-pypi: each ends the run red", red, {
    "always() && needs.watch.outputs.check == 'failure'", "always() && needs.watch.outputs.left == 'failure'",
    "always() && needs.watch.outputs.broken", "always() && steps.pypi.outcome == 'failure'"})
check("... from what the watch job says", (jobs["watch"]["outputs"]["check"], jobs["watch"]["outputs"]["left"]),
      ("${{ steps.check.outcome }}", "${{ steps.pins.outcome }}"))
check("obs, brew and check follow the publish job",
      [jobs[j]["needs"] for j in ("obs", "brew", "check")], ["publish"] * 3)

if failures:
    print(f"{failures} of the cases above disagree")
else:
    print("all cases agree")
sys.exit(1 if failures else 0)

#!/usr/bin/env python3
"""Decision tests for rerun-unacquired.py -- run by scripts/lint.sh (pre-commit and CI).

The functions under test are the script's own, unmodified; GitHub is replaced by a
fake `api`, the workflow tree by throwaway directories. The jobs below are the
fields GitHub reported for real runs of this repository (run ids in the labels),
read 2026-12-02. Exit 1 if any case disagrees.

RERUN=<path> runs the cases against another copy of the script; each group was
seen to fail against a deliberately broken one (see the commit message).
"""
import importlib.util
import os
import pathlib
import shutil
import sys
import tempfile
import urllib.error

sys.dont_write_bytecode = True
HERE = pathlib.Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("rerun", os.environ.get("RERUN", HERE / "rerun-unacquired.py"))
s = importlib.util.module_from_spec(spec)
spec.loader.exec_module(s)

failures = 0


def check(label, got, want):
    global failures
    ok = got == want
    failures += not ok
    print(f"{'ok  ' if ok else 'FAIL'} {label}: {got!r}" + ("" if ok else f" (expected {want!r})"))


def job(name, conclusion, runner=None, steps=7):
    """A job as the jobs API reports it. runner=None: never placed (GitHub sends '' and 0)."""
    return {"name": name, "status": "completed", "conclusion": conclusion,
            "runner_name": runner or "", "runner_id": 1000009254 if runner else 0,
            "steps": [{"number": i} for i in range(steps if runner else 0)]}


def run(attempt=1, conclusion="failure", status="completed"):
    return {"name": "homebrew", "status": status, "conclusion": conclusion, "run_attempt": attempt}


INTEL_OK = job("formulae (macos-15-intel)", "success", "GitHub Actions 1000009254")
ARM_NONE = job("formulae (macos-latest)", "cancelled")
ARM_RED = job("formulae (macos-latest)", "failure", "GitHub Actions 1000009313")
INTEL_RED = job("formulae (macos-15-intel)", "failure", "GitHub Actions 1000009312")
# A skipped job: GitHub sends runner_name None, runner_id None, no steps.
SKIPPED = {"name": "obs / wake-mpf", "status": "completed", "conclusion": "skipped",
           "runner_name": None, "runner_id": None, "steps": []}

# --- decide ------------------------------------------------------------------
D = [
    ("46701755447: Apple Silicon never placed, Intel green -> re-run the arm64 leg",
     run(), 1, [INTEL_OK, ARM_NONE], ("rerun", ["formulae (macos-latest)"])),
    ("43948538369: the same inside a watcher (called workflow)",
     run(), 1, [job("watch", "success", "r1"), job("obs / trigger", "success", "r2"),
                job("brew / formulae (macos-latest)", "cancelled"),
                job("brew / formulae (macos-15-intel)", "success", "r3")],
     ("rerun", ["brew / formulae (macos-latest)"])),
    ("46736784882: attempt 2 got no runner either -> one more",
     run(attempt=2), 2, [job("control", "cancelled")], ("rerun", ["control"])),
    ("a never-placed job may also end failure or timed_out",
     run(), 1, [job("a", "failure"), job("b", "timed_out")], ("rerun", ["a", "b"])),
    ("a skipped job is not red",
     run(), 1, [INTEL_OK, ARM_NONE, SKIPPED], ("rerun", ["formulae (macos-latest)"])),
]
for label, r, att, jobs, want in D:
    check(f"decide: {label}", s.decide(r, att, jobs), want)

LEAVE = [
    ("46741508297: both legs ran and failed", run(), 1, [INTEL_RED, ARM_RED], "a job ran and failed"),
    ("46813998630: arm64 ran and failed, a job skipped", run(), 1,
     [job("watch", "success", "r1"), job("brew / formulae (macos-latest)", "failure", "r2"), SKIPPED],
     "a job ran and failed"),
    ("one never placed, another ran and failed: a red result is never re-run", run(), 1,
     [ARM_NONE, INTEL_RED], "a job ran and failed"),
    ("a job that got a runner but failed before its first step", run(), 1,
     [job("x", "failure", "GitHub Actions 1", steps=0)], "a job ran and failed"),
    ("attempt 3 of 3, still no runner", run(attempt=3), 3, [ARM_NONE], "it stays red"),
    ("46742109366: attempt 1 completed, but attempt 2 exists", run(attempt=2, conclusion="success"), 1,
     [INTEL_OK, ARM_NONE], "is not the latest"),
    ("re-run already going", run(attempt=2, status="queued"), 1, [ARM_NONE], "someone re-ran it already"),
    ("this attempt still going (by hand)", run(status="in_progress", conclusion=None), 1, [ARM_NONE], "not failure"),
    ("no runner name, but steps ran: it ran", run(), 1,
     [dict(job("x", "failure", "GitHub Actions 1"), runner_name="")], "a job ran and failed"),
    ("the run was cancelled, not failed", run(conclusion="cancelled"), 1, [ARM_NONE], "not failure"),
    ("the run is green", run(conclusion="success"), 1, [INTEL_OK], "not failure"),
    ("red without a red job (a workflow error)", run(), 1, [], "no job ended red"),
    ("red with only skipped jobs", run(), 1, [SKIPPED], "no job ended red"),
]
for label, r, att, jobs, why in LEAVE:
    what, detail = s.decide(r, att, jobs)
    check(f"decide: {label}", (what, why in detail), ("leave", True))


# --- heal: what reaches GitHub -------------------------------------------------
class Fake:
    def __init__(self, run_obj, jobs, fail_get=False, fail_post=False):
        self.run, self.jobs, self.fail_get, self.fail_post = run_obj, jobs, fail_get, fail_post
        self.posts = []

    def __call__(self, path, method="GET"):
        if method == "POST":
            if self.fail_post:
                raise urllib.error.HTTPError(path, 403, "Forbidden", {}, None)
            self.posts.append(path)
            return {}
        if self.fail_get:
            raise urllib.error.URLError("no route")
        if "/jobs" in path:
            return {"total_count": len(self.jobs), "jobs": self.jobs}
        return self.run


def heal(fake, attempt=1):
    s.api = fake
    rc = s.heal(46701755447, attempt)
    return rc, fake.posts


check("heal: never placed -> one POST to rerun-failed-jobs, rc 0",
      heal(Fake(run(), [INTEL_OK, ARM_NONE])), (0, ["actions/runs/46701755447/rerun-failed-jobs"]))
check("heal: ran and failed -> no POST, rc 0 (the run is red already)",
      heal(Fake(run(), [INTEL_RED, ARM_RED])), (0, []))
check("heal: GitHub gave no answer -> rc 1, nothing posted",
      heal(Fake(run(), [ARM_NONE], fail_get=True)), (1, []))
check("heal: re-run refused -> rc 1",
      heal(Fake(run(), [ARM_NONE], fail_post=True)), (1, []))


class Paged(Fake):
    """100 jobs a page: 101 jobs, the never-placed one on page 2."""
    def __call__(self, path, method="GET"):
        if method == "GET" and "/jobs" in path:
            page = int(path.rsplit("page=", 1)[1])
            return {"total_count": len(self.jobs), "jobs": self.jobs[(page - 1) * 100:page * 100]}
        return super().__call__(path, method)


many = [job(f"ok {i}", "success", "r") for i in range(100)]
check("heal: reads every page (a real failure on page 2 is seen)",
      heal(Paged(run(), many + [ARM_RED])), (0, []))
check("heal: reads every page (a never-placed job on page 2 is re-run)",
      heal(Paged(run(), many + [ARM_NONE])), (0, ["actions/runs/46701755447/rerun-failed-jobs"]))

check("main: an id that is no number -> rc 2", s.main(["x", "1"]), 2)

# --- check: the workflow_run list ----------------------------------------------
REPO = HERE.parent
tmp = pathlib.Path(tempfile.mkdtemp(prefix="test-rerun-"))


def tree(edit=None, add=None):
    """A copy of this repository's workflows, edited."""
    root = tmp / f"t{len(list(tmp.iterdir()))}"
    shutil.copytree(REPO / ".github" / "workflows", root / ".github" / "workflows")
    wf = root / ".github" / "workflows"
    for name, (old, new) in (edit or {}).items():
        text = (wf / name).read_text()
        assert old in text, f"{name}: {old!r} not found -- the test is stale"
        (wf / name).write_text(text.replace(old, new, 1))
    for name, text in (add or {}).items():
        (wf / name).write_text(text)
    return root


H = "rerun-unacquired.yml"
MAC_JOB = "name: {n}\non: workflow_dispatch\njobs:\n  a:\n    runs-on: {r}\n    steps:\n      - run: true\n"
try:
    check("check: this repository as it is", s.check(tree()), 0)
    check("check: a watcher left out", s.check(tree({H: ("      - watch-dic-releases\n", "")})), 1)
    check("check: homebrew itself left out", s.check(tree({H: ("      - homebrew\n", "")})), 1)
    check("check: a name that is no workflow", s.check(tree({H: ("      - homebrew\n", "      - homebrew\n      - gone\n")})), 1)
    check("check: lists itself", s.check(tree({H: ("      - homebrew\n", "      - homebrew\n      - rerun-unacquired\n")})), 1)
    check("check: no workflow_run trigger", s.check(tree({H: ("  workflow_run:", "  workflow_runs:")})), 1)
    check("check: types other than [completed]", s.check(tree({H: ("types: [completed]", "types: [requested]")})), 1)
    check("check: a new workflow with a macOS job, not listed",
          s.check(tree(add={"cask.yml": MAC_JOB.format(n="cask", r="macos-14")})), 1)
    check("check: ... and listed",
          s.check(tree({H: ("      - homebrew\n", "      - homebrew\n      - cask\n")},
                       add={"cask.yml": MAC_JOB.format(n="cask", r="macos-14")})), 0)
    check("check: macOS only in a matrix",
          s.check(tree(add={"m.yml": MAC_JOB.format(n="m", r="${{ matrix.os }}").replace(
              "    steps:", "    strategy:\n      matrix:\n        os: [ubuntu-latest, macos-26]\n    steps:")})), 1)
    check("check: a workflow that calls homebrew.yml, not listed",
          s.check(tree(add={"w.yml": "name: w\non: workflow_dispatch\njobs:\n  b:\n"
                                     "    uses: ./.github/workflows/homebrew.yml\n"})), 1)
    check("check: a throwaway probe is exempt",
          s.check(tree(add={"x-macos-probe.yml": MAC_JOB.format(n="x-macos-probe", r="macos-latest")})), 0)
    check("check: an ubuntu-only workflow needs no entry",
          s.check(tree(add={"u.yml": MAC_JOB.format(n="u", r="ubuntu-latest")})), 0)
    gone = tree()
    (gone / ".github" / "workflows" / H).unlink()
    check("check: the healer itself is gone", s.check(gone), 1)
finally:
    shutil.rmtree(tmp)

print("all cases agree" if not failures else f"{failures} case(s) disagree")
sys.exit(1 if failures else 0)

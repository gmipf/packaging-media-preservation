#!/usr/bin/env python3
"""Decision tests for rerun-unacquired.py -- run by scripts/lint.sh (pre-commit and CI).

The functions under test are the script's own, unmodified; GitHub is replaced by a
fake `api`, the workflow tree by throwaway directories. The jobs below are the
fields GitHub reported for real runs of this repository (run ids in the labels),
read 2026-12-02. Exit 1 if any case disagrees.

RERUN=<path> runs the cases against another copy of the script; each group was
seen to fail against a deliberately broken one (see the commit message).
"""
import contextlib
import importlib.util
import io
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


HOMEBREW = ".github/workflows/homebrew.yml"
WATCHER = ".github/workflows/watch-disc-xplorer.yml"


def run(attempt=1, conclusion="failure", status="completed", event="push", path=HOMEBREW):
    return {"name": "homebrew", "status": status, "conclusion": conclusion, "run_attempt": attempt,
            "event": event, "path": path}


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
    ("attempt 3 of 3, still no runner", run(attempt=3), 3, [ARM_NONE], "not re-run"),
    ("46742109366: attempt 1 completed, but attempt 2 exists", run(attempt=2, conclusion="success"), 1,
     [INTEL_OK, ARM_NONE], "is not the latest"),
    ("re-run already going", run(attempt=2, status="queued"), 1, [ARM_NONE], "someone re-ran it already"),
    ("this attempt still going (by hand)", run(status="in_progress", conclusion=None), 1, [ARM_NONE], "not failure"),
    ("no runner name, but steps ran: it ran", run(), 1,
     [dict(job("x", "failure", "GitHub Actions 1"), runner_name="")], "a job ran and failed"),
    ("the run was cancelled, and has no gate", run(conclusion="cancelled"), 1, [ARM_NONE], "not by the runner gate"),
    ("the run is green", run(conclusion="success"), 1, [INTEL_OK], "not failure"),
    ("red without a red job (a workflow error)", run(), 1, [], "no job ended red"),
    ("red with only skipped jobs", run(), 1, [SKIPPED], "no job ended red"),
]
for label, r, att, jobs, why in LEAVE:
    what, detail = s.decide(r, att, jobs)
    check(f"decide: {label}", (what, why in detail), ("leave", True))

# --- decide: a run the gate cancelled (51022137300 would have been one) --------
GATE_OK = job("brew / runner-gate", "success", "GitHub Actions 1000010940", steps=4)
ARM = "brew / formulae (macos-latest)"
W_NONE = dict(job(ARM, "cancelled"), id=157524785071)
W_INTEL = job("brew / formulae (macos-15-intel)", "success", "GitHub Actions 1000010934")
CANC = run(conclusion="cancelled")
check("decide: cancelled by the gate, GitHub says not acquired -> re-run",
      s.decide(CANC, 1, [W_INTEL, W_NONE, GATE_OK], {ARM}), ("rerun", [ARM]))
check("decide: ... the same on attempt 2",
      s.decide(run(attempt=2, conclusion="cancelled"), 2, [W_INTEL, W_NONE, GATE_OK], {ARM}), ("rerun", [ARM]))
LEAVE_C = [
    ("cancelled by hand before any runner: no GitHub annotation", 1, [W_NONE, GATE_OK], set(),
     "not only for jobs GitHub found no runner for"),
    ("cancelled by hand while a leg ran", 1, [job(ARM, "cancelled", "GitHub Actions 1"), GATE_OK], set(),
     "not only for jobs GitHub found no runner for"),
    ("cancelled, no gate (a concurrency cancel)", 1, [W_NONE], {ARM}, "not by the runner gate"),
    ("cancelled, the gate never placed", 1, [W_NONE, job("brew / runner-gate", "cancelled")], {ARM},
     "not by the runner gate"),
    ("cancelled, the gate failed", 1, [W_NONE, job("brew / runner-gate", "failure", "r")], {ARM},
     "not by the runner gate"),
    ("cancelled with a gate but no red job", 1, [W_INTEL, GATE_OK], set(), "not only for jobs"),
    ("cancelled on attempt 3 -> left cancelled", 3, [W_NONE, GATE_OK], {ARM}, "not re-run"),
]
for label, att, jobs, noted, why in LEAVE_C:
    what, detail = s.decide(run(attempt=att, conclusion="cancelled"), att, jobs, noted)
    check(f"decide: {label}", (what, why in detail), ("leave", True))

# --- verdict: what the gate does ---------------------------------------------
GATE_GOING = {"name": "brew / runner-gate", "status": "in_progress", "conclusion": None,
              "runner_name": "GitHub Actions 2", "steps": [{"number": 1}]}
V = [
    ("all green", 1, [W_INTEL, job(ARM, "success", "r"), GATE_GOING], False, ("pass", "no job ended red")),
    ("a skipped job is not red", 1, [W_INTEL, SKIPPED, GATE_GOING], False, ("pass", "no job ended red")),
    ("arm64 never placed on attempt 1 -> cancel", 1, [W_INTEL, W_NONE, GATE_GOING], False, ("cancel", [ARM])),
    ("... on attempt 2 -> cancel", 2, [W_INTEL, W_NONE, GATE_GOING], False, ("cancel", [ARM])),
    ("the weekly run cancels before the last attempt", 2, [W_INTEL, W_NONE, GATE_GOING], True, ("cancel", [ARM])),
    ("attempt 3, not the weekly run -> cancel, no mail", 3, [W_INTEL, W_NONE, GATE_GOING], False, ("cancel", [ARM])),
]
for label, att, jobs, loud, want in V:
    check(f"verdict: {label}", s.verdict(att, jobs, loud), want)
VF = [
    ("attempt 3 of the weekly run -> red, one mail", 3, [W_INTEL, W_NONE, GATE_GOING], True, "nothing was tested"),
    ("arm64 ran and failed", 1, [W_INTEL, job(ARM, "failure", "r"), GATE_GOING], False, "a job ran and failed"),
    ("arm64 ran and failed on attempt 3 of a watcher", 3, [W_INTEL, job(ARM, "failure", "r"), GATE_GOING], False,
     "a job ran and failed"),
    ("one never placed, another ran and failed", 3, [W_NONE, INTEL_RED, GATE_GOING], False, "a job ran and failed"),
    ("another job of the watcher failed", 1, [W_INTEL, W_NONE, job("check / lint", "failure", "r")], False,
     "a job ran and failed"),
]
for label, att, jobs, loud, why in VF:
    what, detail = s.verdict(att, jobs, loud)
    check(f"verdict: {label}", (what, why in detail), ("fail", True))

# --- weekly: the one run that may go red for a missing runner -----------------
for label, r, want in [
    ("homebrew's schedule", run(event="schedule"), True),
    ("... with a ref on the path", run(event="schedule", path=HOMEBREW + "@main"), True),
    ("a watcher's schedule", run(event="schedule", path=WATCHER), False),
    ("a push to homebrew.yml", run(), False),
    ("a dispatch of homebrew.yml", run(event="workflow_dispatch"), False),
    ("a run object without these fields", {"name": "homebrew"}, False),
]:
    check(f"weekly: {label}", s.weekly(r), want)


# --- heal: what reaches GitHub -------------------------------------------------
class Fake:
    """jobs: one list, or several (each read of the jobs gets the next, the last
    one stays); notes: check run id -> its annotations."""
    def __init__(self, run_obj, jobs, fail_get=False, fail_post=False, notes=None):
        self.run, self.fail_get, self.fail_post = run_obj, fail_get, fail_post
        self.seq = jobs if jobs and isinstance(jobs[0], list) else [jobs]
        self.notes = notes or {}
        self.posts = []

    @property
    def jobs(self):
        return self.seq[0]

    def __call__(self, path, method="GET"):
        if method == "POST":
            if self.fail_post:
                raise urllib.error.HTTPError(path, 403, "Forbidden", {}, None)
            self.posts.append(path)
            return {}
        if self.fail_get:
            raise urllib.error.URLError("no route")
        if path.startswith("check-runs/"):
            return self.notes.get(int(path.split("/")[1]), [])
        if "/jobs" in path:
            jobs = self.seq.pop(0) if len(self.seq) > 1 else self.seq[0]
            return {"total_count": len(jobs), "jobs": jobs}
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

NOT_PLACED = [{"message": "The job was not acquired by Runner of type hosted even after multiple attempts"},
              {"message": "Due to capacity constraints, jobs targeting macOS arm64 runners may experience longer queue times."}]
check("heal: cancelled by the gate, GitHub's annotation -> re-run",
      heal(Fake(CANC, [W_INTEL, W_NONE, GATE_OK], notes={157524785071: NOT_PLACED})),
      (0, ["actions/runs/46701755447/rerun-failed-jobs"]))
check("heal: cancelled, without GitHub's annotation (by hand) -> no POST",
      heal(Fake(CANC, [W_INTEL, W_NONE, GATE_OK], notes={157524785071: NOT_PLACED[1:]})), (0, []))
check("heal: a red run reads no annotations (it needs none)",
      heal(Fake(run(), [INTEL_OK, ARM_NONE], notes=None)), (0, ["actions/runs/46701755447/rerun-failed-jobs"]))


# --- gate: what reaches GitHub -------------------------------------------------
class Hang(BaseException):
    """A gate that never gives up (not an Exception: the gate catches none of it)."""


class Clock:
    def __init__(self):
        self.t, self.slept = 0, 0

    def __call__(self):
        return self.t

    def sleep(self, n):
        self.t += n
        self.slept += 1
        if self.slept > 1000:
            raise Hang


def gate(fake, attempt=1, wait=600):
    s.api = fake
    c = Clock()
    try:
        rc = s.gate(51022137300, attempt, wait=wait, sleep=c.sleep, clock=c)
    except Hang:
        return "still waiting after 1000 sleeps", fake.posts, c.slept
    return rc, fake.posts, c.slept


INTEL_GOING = dict(W_INTEL, status="in_progress", conclusion=None)
CANCEL = ["actions/runs/51022137300/cancel"]
check("gate: arm64 never placed -> cancels its run, rc 0",
      gate(Fake(run(status="in_progress", conclusion=None), [W_INTEL, W_NONE, GATE_GOING])), (0, CANCEL, 0))
check("gate: waits while another job is going, then decides",
      gate(Fake(run(), [[INTEL_GOING, W_NONE, GATE_GOING], [INTEL_GOING, W_NONE, GATE_GOING],
                        [W_INTEL, W_NONE, GATE_GOING]])), (0, CANCEL, 2))
check("gate: still going at the deadline -> rc 1, no cancel",
      gate(Fake(run(), [INTEL_GOING, W_NONE, GATE_GOING]), wait=60), (1, [], 2))
check("gate: all green -> rc 0, no cancel", gate(Fake(run(), [W_INTEL, GATE_GOING])), (0, [], 0))
check("gate: a job ran and failed -> rc 1, no cancel",
      gate(Fake(run(), [W_INTEL, job(ARM, "failure", "r"), GATE_GOING])), (1, [], 0))
NEVER = [W_INTEL, W_NONE, GATE_GOING]
WEEK = run(attempt=3, event="schedule")
check("gate: attempt 3 of the weekly run -> rc 1, no cancel", gate(Fake(WEEK, NEVER), attempt=3), (1, [], 0))
check("gate: attempt 2 of the weekly run -> cancels",
      gate(Fake(run(attempt=2, event="schedule"), NEVER), attempt=2), (0, CANCEL, 0))
check("gate: attempt 3 of a watcher -> cancels, no mail",
      gate(Fake(run(attempt=3, event="schedule", path=WATCHER), NEVER), attempt=3), (0, CANCEL, 0))
check("gate: attempt 3 of a push run -> cancels", gate(Fake(run(attempt=3), NEVER), attempt=3), (0, CANCEL, 0))
check("gate: attempt 3 of a watcher, a job ran and failed -> rc 1",
      gate(Fake(run(attempt=3, event="schedule", path=WATCHER), [W_INTEL, job(ARM, "failure", "r"), GATE_GOING]),
           attempt=3), (1, [], 0))


class NoRun(Fake):
    """The jobs answer, the run does not."""
    def __call__(self, path, method="GET"):
        if method == "GET" and "/jobs" not in path and path.startswith("actions/runs/"):
            raise urllib.error.URLError("no route")
        return super().__call__(path, method)


check("gate: attempt 3, the run cannot be read -> rc 1", gate(NoRun(WEEK, NEVER), attempt=3), (1, [], 0))
check("gate: attempt 1 does not read the run", gate(NoRun(run(), NEVER)), (0, CANCEL, 0))

out = io.StringIO()
with contextlib.redirect_stdout(out):
    gate(Fake(run(attempt=3, event="schedule", path=WATCHER), NEVER), attempt=3)
said = out.getvalue()
check("gate: the last cancel says so",
      (said.startswith("::warning::"), "nothing was tested" in said, "weekly homebrew run" in said,
       "attempt 4" in said), (True, True, True, False))
check("gate: GitHub gave no answer -> rc 1, no cancel",
      gate(Fake(run(), [W_NONE], fail_get=True)), (1, [], 0))
check("gate: the cancel refused -> rc 1",
      gate(Fake(run(), [W_INTEL, W_NONE, GATE_GOING], fail_post=True)), (1, [], 0))

check("main: an id that is no number -> rc 2", s.main(["x", "1"]), 2)
check("main: gate without an attempt -> rc 2", s.main(["gate", "1"]), 2)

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
    check("check: homebrew.yml without the gate",
          s.check(tree({"homebrew.yml": ("  runner-gate:\n", "  other-gate:\n")})), 1)
    check("check: the gate only after a green formulae job",
          s.check(tree({"homebrew.yml": ("needs: formulae\n    if: always()", "needs: formulae\n    if: success()")})), 1)
    check("check: homebrew.yml without a schedule (nothing would go red for a missing runner)",
          s.check(tree({"homebrew.yml": ("  schedule:\n    - cron: '29 4 * * 0'\n", "")})), 1)
    check("check: the gate may not cancel",
          s.check(tree({"homebrew.yml": ("      # To read this run's jobs and to cancel it.\n      actions: write\n", "")})), 1)
    check("check: a watcher calls homebrew.yml without actions: write",
          s.check(tree({"watch-dic-releases.yml": ("      actions: write\n    uses: ./.github/workflows/homebrew.yml",
                                                   "    uses: ./.github/workflows/homebrew.yml")})), 1)
    check("check: ... with write-all",
          s.check(tree({"watch-dic-releases.yml": ("    permissions:\n      contents: read\n      actions: write\n"
                                                   "    uses: ./.github/workflows/homebrew.yml",
                                                   "    permissions: write-all\n"
                                                   "    uses: ./.github/workflows/homebrew.yml")})), 0)
    gone = tree()
    (gone / ".github" / "workflows" / H).unlink()
    check("check: the healer itself is gone", s.check(gone), 1)
finally:
    shutil.rmtree(tmp)

print("all cases agree" if not failures else f"{failures} case(s) disagree")
sys.exit(1 if failures else 0)

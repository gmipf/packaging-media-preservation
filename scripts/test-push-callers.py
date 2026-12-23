#!/usr/bin/env python3
"""Decision tests for push-callers.py -- run by scripts/lint.sh (pre-commit and CI).

The functions under test are the script's own, unmodified. The workflows are this
repository's own, read from the checkout, and copies of them with one thing
broken. Exit 1 if any case disagrees.

PUSHC=<path> runs the cases against another copy of the script; each group was
seen to fail against a deliberately broken one (see the commit message).
"""
import copy
import importlib.util
import os
import pathlib
import sys

sys.dont_write_bytecode = True
HERE = pathlib.Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("pushc", os.environ.get("PUSHC", HERE / "push-callers.py"))
s = importlib.util.module_from_spec(spec)
spec.loader.exec_module(s)
WF = HERE.parent / ".github" / "workflows"

failures = 0


def check(label, got, want):
    global failures
    ok = got == want
    failures += not ok
    print(f"{'ok  ' if ok else 'FAIL'} {label}: {got!r}" + ("" if ok else f" (expected {want!r})"))


def run(*lines):
    return {"steps": [{"run": "\n".join(lines)}]}


# --- which command is a push to main -------------------------------------------
for label, line, want in [
    ("the watchers' push", "if git push origin HEAD:main; then pushed=1; break; fi", ["w"]),
    ("a bare branch name", "git push -q origin main", ["w"]),
    ("a full ref", "git push origin HEAD:refs/heads/main", ["w"]),
    ("through push-retry.sh", 'bash scripts/push-retry.sh origin HEAD:main', ["w"]),
    ("push-retry.sh with a quoted ref", 'bash scripts/push-retry.sh -f origin "HEAD:main"', ["w"]),
    ("git -C", 'git -C "$GITHUB_WORKSPACE" push origin HEAD:main', ["w"]),
    ("over a line continuation", 'bash scripts/push-retry.sh origin \\\n  HEAD:main', ["w"]),
    ("a trigger branch", 'bash scripts/push-retry.sh -f origin trigger-tmp:build-aaru', []),
    ("a trigger branch, pushed by git", "git push -f origin trigger-tmp:build-mpf", []),
    ("a branch named after main", "git push origin HEAD:main-probe", []),
    ("main only in a comment", "git push origin HEAD:wip  # not main", []),
    ("main only in a message", 'echo "::error::could not push to main after 3 attempts"', []),
]:
    check(f"push: {label}", s.pushing_jobs({"jobs": {"w": run(line)}}), want)

# --- this repository ------------------------------------------------------------
real = {f.name: s.load(f) for f in sorted(WF.glob("*.yml"))}
probs, pushing = s.problems(real)
check("repo: no finding", probs, [])
# Every watcher pushes main; the 11 of 2026-12-16 are the floor, a new one adds to it.
check("repo: the watchers are recognised", pushing >= 11, True)


def broken(name, edit):
    files = copy.deepcopy(real)
    edit(files[name])
    return s.problems(files)[0]


W = "watch-greaseweazle.yml"
P = s.pushing_jobs(real[W])[0]  # greaseweazle's build job only reads; another one pushes


def drop_call(wf):
    del wf["jobs"]["check"]


def no_always(wf):
    wf["jobs"]["check"]["if"] = "needs.watch.outputs.brew == 'true'"


def wrong_ref(wf):
    wf["jobs"]["check"]["with"]["ref"] = "${{ github.sha }}"


def no_needs(wf):
    wf["jobs"]["check"]["needs"] = []


check("call: left out", broken(W, drop_call),
      [f"{W}: pushes to main ({P}) and never calls check-repo.yml: its commits go unchecked"])
check("call: no always()", broken(W, no_always),
      [f"{W}: calls check-repo.yml, but job check its if: does not start with always()"])
check("call: the sha the watcher started from", broken(W, wrong_ref),
      [f"{W}: calls check-repo.yml, but job check passes ref '${{{{ github.sha }}}}', not 'main'"])
check("call: does not wait for the push", broken(W, no_needs),
      [f"{W}: calls check-repo.yml, but job check does not need {P}"])


def no_input(wf):
    del wf[True]["workflow_call"]


check("callee: takes no ref", broken("check-repo.yml", no_input),
      ["check-repo.yml takes no workflow_call input `ref`: a watcher could check only the commit it "
       "started from"])

# --- one run at a time, on main -------------------------------------------------
def checkout(wf):
    return next(s for s in wf["jobs"][P]["steps"] if str(s.get("uses", "")).startswith("actions/checkout@"))


def no_group(wf):
    del wf["jobs"][P]["concurrency"]


def cancelling(wf):
    wf["jobs"][P]["concurrency"]["cancel-in-progress"] = True


def cancelling_expr(wf):
    wf["jobs"][P]["concurrency"]["cancel-in-progress"] = "${{ github.event_name == 'schedule' }}"


def no_ref(wf):
    del checkout(wf)["with"]


def branch_ref(wf):
    checkout(wf)["with"]["ref"] = "${{ github.ref }}"


def no_checkout(wf):
    wf["jobs"][P]["steps"].remove(checkout(wf))


NO_GROUP = f"{W}: job {P} has no concurrency group: a second run meets the first one's push"
CANCEL = f"{W}: job {P}: cancel-in-progress must stay false, or a run is cancelled between its push and its trigger push"
NOT_MAIN = f"{W}: job {P} does not check out `ref: main`: it pushes a stale commit, or a branch's"
check("serial: no group", broken(W, no_group), [NO_GROUP])
check("serial: cancels a run that is going", broken(W, cancelling), [CANCEL])
check("serial: cancels on a condition", broken(W, cancelling_expr), [CANCEL])
check("main: no ref", broken(W, no_ref), [NOT_MAIN])
check("main: the run's own ref", broken(W, branch_ref), [NOT_MAIN])
check("main: no checkout", broken(W, no_checkout), [NOT_MAIN])

# A group on the whole workflow counts too (watch-mpf-rolling does that).
whole = copy.deepcopy(real)
whole[W]["concurrency"] = whole[W]["jobs"][P].pop("concurrency")
check("serial: a group on the workflow", s.problems(whole)[0], [])

# A probe on a wip branch may push without the call; any other new file may not.
probe = copy.deepcopy(real)
probe["watch-x-probe.yml"] = {"jobs": {"watch": run("git push origin HEAD:main")}}
check("probe: exempt", s.problems(probe)[0], [])
probe["watch-x.yml"] = probe.pop("watch-x-probe.yml")
check("new watcher: found", s.problems(probe)[0],
      ["watch-x.yml: job watch has no concurrency group: a second run meets the first one's push",
       "watch-x.yml: job watch does not check out `ref: main`: it pushes a stale commit, or a branch's",
       "watch-x.yml: pushes to main (watch) and never calls check-repo.yml: its commits go unchecked"])

# The check must not pass on nothing: if no push is recognised any more, say so.
quiet = {n: wf for n, wf in real.items() if not s.pushing_jobs(wf)}
check("no pusher left: a finding", s.problems(quiet)[0],
      ["no workflow pushes to main -- the watchers' push is no longer recognised, so this check would "
       "pass on nothing"])
check("no check-repo.yml: a finding", s.problems({})[0], ["no check-repo.yml -- the layout moved"])

sys.exit(1 if failures else 0)

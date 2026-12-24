#!/usr/bin/env python3
"""rerun-unacquired.py -- re-run the jobs of a red run that never got a runner.

Since 2026-11-25 GitHub is often short of macOS arm64 runners. Such a job waits,
GitHub tries to place it three times, five minutes apart, and then cancels it:
no runner, no step, the annotation "The job was not acquired by Runner of type
hosted even after multiple attempts". The run is red, yet nothing was tested --
and nothing tests that formula on Apple Silicon again until somebody re-runs it
or the weekly homebrew run comes round.

Measured in this repository, 2026-11-01 to 2026-12-02, 70 macOS jobs. Apple
Silicon (macos-latest), 36: until 11-25, 13 of 14 started within 0.1 min and one
got no runner (11-16); from 11-25 on, 6 of 22 got none (all on 12-01) and 8 of
the other 16 waited 5 or 10 minutes for one. Intel (macos-15-intel), 34: every
one started within 0.1 min. Another arm64 label is no way out: other projects
report the same on macos-15, macos-26 and macos-latest alike, and GitHub's own
annotation names "macOS arm64 runners".

A red run also sends a failure mail, one per attempt: on 2026-12-22 a watcher
run got no Apple Silicon runner three times and sent three, for nothing tested.
A CANCELLED run sends none (the owner's notification setting: failed workflows
only; measured with a probe run, 51076174525). So homebrew.yml ends with a gate
job: once every other job of its attempt has ended, a job that ran and failed
fails it, and the run is red as before; jobs that never got a runner make it
cancel its own run instead, which then ends cancelled (a red job in it does not
change that; the gate itself runs on, `always()`). rerun-unacquired.yml re-runs
such a run, until attempt MAX.

On attempt MAX only the weekly homebrew.yml run (its schedule) still fails: one
mail a week at most, saying nothing was tested. Every other run cancels itself
once more and is left so: from 2026-12-22 on GitHub gave no arm64 runner to 9
of 9 attempts, and each watcher that had bumped something mailed on its third.
Such a version stays untested on Apple Silicon until the weekly run, which tests
every formula and goes red if one fails there.

  rerun-unacquired.py gate <run id> <attempt>
      the gate job of homebrew.yml, run inside that attempt: waits until every
      other job of it has ended, then decides as above.
      0 nothing red, or the run cancelled · 1 a job ran and failed, the weekly
      run got no runner on attempt MAX, or GitHub did not answer

  rerun-unacquired.py <run id> <attempt>
      reads that attempt of the run; if it failed only because jobs never got a
      runner, or the gate cancelled it for that, re-runs its failed jobs, until
      attempt MAX. A job that ran and failed is never re-run, and neither is
      anything in its run; nor is a run cancelled by anyone but the gate.
      0 re-run requested, or nothing to do (it says which) · 1 GitHub did not
      answer, or refused the re-run
      .github/workflows/rerun-unacquired.yml calls this when a listed workflow
      completes red or cancelled.

  rerun-unacquired.py check [<repo root>]
      offline: every workflow with a macOS job, or calling one, is listed in
      rerun-unacquired.yml's workflow_run trigger, and every listed name is a
      workflow; homebrew.yml has the gate and a schedule (the one run that
      still says when no runner comes), and every job that calls it grants the
      gate `actions: write` (without it the caller does not start).
      A new macOS workflow left out would go red on every shortage and
      stay red. Throwaway probes (*-probe.yml, on wip branches) are exempt.
      0 the list matches · 1 it does not, or cannot be read
"""
import json
import os
import pathlib
import subprocess
import sys
import time
import urllib.error
import urllib.request

REPO = os.environ.get("GITHUB_REPOSITORY", "gmipf/packaging-media-preservation")
API = "https://api.github.com"
# Attempts 1 and 2 may be re-run; the third stays as it ends. Each attempt can
# wait 15 minutes for a runner, so a run is given up after about 45.
MAX = 3
# The workflow whose scheduled run stays red when attempt MAX got no runner.
WEEKLY = ".github/workflows/homebrew.yml"
# A job that ended like this did not run.
ENDED_RED = ("failure", "cancelled", "timed_out", "startup_failure")
HEALER = "rerun-unacquired.yml"
# homebrew.yml's gate job; inside a watcher its name is "brew / runner-gate".
GATE = "runner-gate"
# GitHub's own annotation on a job it found no runner for. A job cancelled by
# hand, or by a newer run of its concurrency group, before it got a runner has
# no runner and no step either, but not this.
NOT_ACQUIRED = "was not acquired by Runner"
# How long the gate waits for the other jobs of its attempt, in seconds.
GATE_WAIT = 90 * 60


def unacquired(job):
    """A job GitHub never placed on a runner: no runner, no step. A job with a
    step ran, whatever else its record lacks, and is never re-run."""
    return not job.get("runner_name") and not (job.get("steps") or [])


def is_gate(job):
    return job.get("name") == GATE or job.get("name", "").endswith(" / " + GATE)


def weekly(run):
    """The weekly homebrew.yml run: started by its schedule. A watcher's run has
    the watcher's path, a push or a dispatch another event."""
    return run.get("event") == "schedule" and (run.get("path") or "").split("@")[0] == WEEKLY


def judge(attempt, jobs):
    """The red jobs of an attempt other than the gate: ('none', None),
    ('ran', [names]) if one of them ran, ('max', [names]) if none ran on
    attempt MAX, else ('unplaced', [names])."""
    red = [j for j in jobs if j.get("conclusion") in ENDED_RED and not is_gate(j)]
    if not red:
        return "none", None
    ran = [j["name"] for j in red if not unacquired(j)]
    if ran:
        return "ran", ran
    return ("max" if attempt >= MAX else "unplaced"), [j["name"] for j in red]


def verdict(attempt, jobs, loud):
    """What the gate does once every other job of its attempt has ended:
    ('pass', why), ('fail', why) or ('cancel', [names of the unplaced jobs]).
    loud: this run turns red when attempt MAX got no runner either."""
    what, names = judge(attempt, jobs)
    if what == "none":
        return "pass", "no job ended red"
    if what == "ran":
        return "fail", "a job ran and failed: " + ", ".join(names)
    if what == "max" and loud:
        return "fail", f"attempt {attempt} of {MAX}: GitHub gave no runner again to " + ", ".join(names) + " -- nothing was tested"
    return "cancel", names


def decide(run, attempt, jobs, noted=frozenset()):
    """('rerun', [job names]) or ('leave', why) for one attempt of a run.

    run is the run as GitHub reports it NOW, jobs those of `attempt`; noted the
    names of its jobs that carry GitHub's NOT_ACQUIRED annotation (read only
    for a cancelled run).
    """
    if run.get("run_attempt") != attempt:
        return "leave", f"attempt {attempt} is not the latest (attempt {run.get('run_attempt')}) -- someone re-ran it already"
    if run.get("conclusion") == "cancelled":
        # Only a run the gate cancelled: its gate ran and passed, and every red
        # job in it is one GitHub says it found no runner for.
        gate = [j for j in jobs if is_gate(j)]
        if not gate or gate[0].get("conclusion") != "success" or unacquired(gate[0]):
            return "leave", "the run was cancelled, and not by the runner gate"
        red = [j for j in jobs if j.get("conclusion") in ENDED_RED and not is_gate(j)]
        if not red or any(j["name"] not in noted for j in red):
            return "leave", "the run was cancelled, and not only for jobs GitHub found no runner for"
    elif run.get("conclusion") != "failure":
        return "leave", f"the run is {run.get('status')}, {run.get('conclusion')}, not failure"
    what, names = judge(attempt, jobs)
    if what == "none":
        return "leave", "no job ended red -- the run failed before its jobs (a workflow error), nothing to re-run"
    if what == "ran":
        return "leave", "a job ran and failed: " + ", ".join(names) + " -- a red result is never re-run"
    if what == "max":
        return "leave", f"attempt {attempt} of {MAX}: no runner again for " + ", ".join(names) + " -- not re-run"
    return "rerun", names


def api(path, method="GET"):
    token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    if not token:
        raise RuntimeError("no GH_TOKEN")
    req = urllib.request.Request(f"{API}/repos/{REPO}/{path}", method=method, headers={
        "Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
        "User-Agent": "packaging-media-preservation rerun-unacquired"})
    # A read is asked again on a passing server error; a write is sent once.
    # Inline, not netretry.py: the workflows check out this one file.
    pauses = [5, 20] if method == "GET" else []
    while True:
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                body = r.read()
            break
        except OSError as e:  # HTTPError and URLError are OSErrors
            code = getattr(e, "code", None)
            if not pauses or (code is not None and code < 500 and code != 429):
                raise
        time.sleep(pauses.pop(0))
    return json.loads(body) if body else {}


def jobs_of(run_id, attempt):
    jobs, page = [], 1
    while True:
        got = api(f"actions/runs/{run_id}/attempts/{attempt}/jobs?per_page=100&page={page}")
        jobs += got["jobs"]
        if len(jobs) >= got["total_count"] or not got["jobs"]:
            return jobs
        page += 1


def not_acquired(jobs):
    """Names of the red jobs without a runner that carry GitHub's NOT_ACQUIRED
    annotation (a job's check run has the job's id)."""
    noted = set()
    for j in jobs:
        if j.get("conclusion") in ENDED_RED and unacquired(j) and not is_gate(j):
            notes = api(f"check-runs/{j['id']}/annotations")
            if any(NOT_ACQUIRED in (n.get("message") or "") for n in notes):
                noted.add(j["name"])
    return noted


def gate(run_id, attempt, wait=GATE_WAIT, sleep=time.sleep, clock=time.monotonic):
    where = f"run {run_id} attempt {attempt}"
    deadline = clock() + wait
    try:
        while True:
            jobs = jobs_of(run_id, attempt)
            going = [j["name"] for j in jobs if not is_gate(j) and j.get("status") != "completed"]
            if not going:
                break
            if clock() >= deadline:
                print(f"::error::{where}: still going after {wait // 60} min: {', '.join(going)} -- nothing decided")
                return 1
            sleep(30)
        # Only on the last attempt does the verdict depend on which run this is.
        loud = judge(attempt, jobs)[0] == "max" and weekly(api(f"actions/runs/{run_id}"))
    except (urllib.error.URLError, RuntimeError, KeyError, ValueError) as e:
        print(f"::error::{where}: GitHub gave no answer ({e}) -- nothing decided")
        return 1
    what, detail = verdict(attempt, jobs, loud)
    if what == "pass":
        print(f"{where}: {detail}")
        return 0
    if what == "fail":
        print(f"::error::{where}: {detail}")
        return 1
    if attempt < MAX:
        level, then = "notice", f"{HEALER} re-runs it (attempt {attempt + 1} of {MAX})"
    else:
        level, then = "warning", (f"nothing was tested there: attempt {attempt} of {MAX} was the last, and the "
                                  "weekly homebrew run is the next to test it")
    print(f"::{level}::{where}: GitHub never gave {', '.join(detail)} a runner -- this run cancels itself, "
          f"so it sends no failure mail; {then}")
    try:
        api(f"actions/runs/{run_id}/cancel", method="POST")
    except (urllib.error.URLError, RuntimeError) as e:
        print(f"::error::{where}: the cancel was refused ({e}) -- the run stays red")
        return 1
    return 0


def heal(run_id, attempt):
    try:
        run = api(f"actions/runs/{run_id}")
        jobs = jobs_of(run_id, attempt)
        noted = not_acquired(jobs) if run.get("conclusion") == "cancelled" else frozenset()
    except (urllib.error.URLError, RuntimeError, KeyError, ValueError) as e:
        print(f"run {run_id} attempt {attempt}: GitHub gave no answer ({e}) -- nothing decided", file=sys.stderr)
        return 1
    what, detail = decide(run, attempt, jobs, noted)
    where = f"{run.get('name')} run {run_id} attempt {attempt}"
    if what == "leave":
        print(f"{where}: left as it is: {detail}")
        return 0
    try:
        api(f"actions/runs/{run_id}/rerun-failed-jobs", method="POST")
    except (urllib.error.URLError, RuntimeError) as e:
        print(f"::error::{where}: never got a runner for {', '.join(detail)}; the re-run was refused ({e})")
        return 1
    print(f"::notice::{where}: GitHub never gave {', '.join(detail)} a runner -- "
          f"re-run requested (attempt {attempt + 1} of {MAX})")
    return 0


# --- check -------------------------------------------------------------------
def load(path):
    import yaml
    return yaml.safe_load(path.read_text()) or {}


def triggers(wf):
    # YAML 1.1 reads the bare key `on` as True.
    return wf.get("on", wf.get(True)) or {}


def check(root):
    wf_dir = root / ".github" / "workflows"
    files = {f.name: load(f) for f in sorted(wf_dir.glob("*.yml"))}
    if HEALER not in files:
        print(f"no {HEALER} in {wf_dir} -- the layout moved", file=sys.stderr)
        return 1
    run_trigger = triggers(files[HEALER]).get("workflow_run") or {}
    listed = run_trigger.get("workflows") or []
    if run_trigger.get("types") != ["completed"]:
        print(f"{HEALER}: no workflow_run trigger with types [completed]", file=sys.stderr)
        return 1
    names = {f: (wf.get("name") or f) for f, wf in files.items()}

    def own_macos(wf):
        for job in (wf.get("jobs") or {}).values():
            job = job or {}
            if "macos" in json.dumps([job.get("runs-on"), job.get("strategy")]):
                return True
        return False

    def calls(wf):
        return [(job or {}).get("uses", "")[len("./.github/workflows/"):]
                for job in (wf.get("jobs") or {}).values()
                if (job or {}).get("uses", "").startswith("./.github/workflows/")]

    macos = {f for f, wf in files.items() if own_macos(wf)}
    grew = True
    while grew:  # whoever calls a workflow with a macOS job has one too
        before = len(macos)
        macos |= {f for f, wf in files.items() if any(c in macos for c in calls(wf))}
        grew = len(macos) > before
    need = {names[f] for f in macos if not f.endswith("-probe.yml") and f != HEALER}
    probs = []
    for n in sorted(need - set(listed)):
        probs.append(f"{n} has a macOS job but is not in {HEALER}'s workflow_run list: "
                     f"a run GitHub gives no runner would stay red")
    for n in sorted(set(listed) - set(names.values())):
        probs.append(f"{HEALER} lists {n}, which is no workflow here")
    if names[HEALER] in listed:
        probs.append(f"{HEALER} lists itself")
    # The gate: in homebrew.yml, after the macOS jobs, whatever they ended in,
    # allowed to cancel its run; and every caller of homebrew.yml grants that
    # (a called workflow gets no permission its caller's job lacks, and GitHub
    # then refuses to start the caller).
    def may_cancel(job):
        p = job.get("permissions")
        return p == "write-all" or (isinstance(p, dict) and p.get("actions") == "write")

    brew = files.get("homebrew.yml") or {}
    g = (brew.get("jobs") or {}).get(GATE) or {}
    if g.get("needs") not in ("formulae", ["formulae"]) or "always()" not in str(g.get("if", "")):
        probs.append(f"homebrew.yml: no {GATE} job that runs after formulae whatever it ended in (needs: "
                     f"formulae, if: always()) -- a run without a runner would send a failure mail")
    if not may_cancel(g):
        probs.append(f"homebrew.yml: {GATE} needs permissions actions: write to cancel its run")
    if "schedule" not in triggers(brew):
        probs.append("homebrew.yml: no schedule -- only its weekly run turns red when GitHub gave no runner "
                     "on every attempt; without it nothing would ever say so")
    for f, wf in files.items():
        for jid, job in (wf.get("jobs") or {}).items():
            job = job or {}
            if job.get("uses") == "./.github/workflows/homebrew.yml" and not may_cancel(job):
                probs.append(f"{f}: job {jid} calls homebrew.yml without permissions actions: write -- "
                             f"its {GATE} could not cancel, and GitHub would not start {f}")
    if probs:
        print("\n".join(probs), file=sys.stderr)
        return 1
    print(f"rerun-unacquired: all {len(need)} workflows with a macOS job are healed")
    return 0


def main(argv):
    if argv and argv[0] == "check":
        root = pathlib.Path(argv[1]) if len(argv) > 1 else pathlib.Path(
            subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True,
                           check=True).stdout.strip())
        return check(root)
    if argv and argv[0] == "gate":
        if len(argv) != 3 or not argv[1].isdigit() or not argv[2].isdigit():
            print(__doc__[__doc__.index("  rerun-unacquired.py gate"):], file=sys.stderr)
            return 2
        return gate(int(argv[1]), int(argv[2]))
    if len(argv) != 2 or not argv[0].isdigit() or not argv[1].isdigit():
        print(__doc__[__doc__.index("  rerun-unacquired.py <run id>"):], file=sys.stderr)
        return 2
    return heal(int(argv[0]), int(argv[1]))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

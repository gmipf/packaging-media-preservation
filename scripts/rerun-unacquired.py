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

  rerun-unacquired.py <run id> <attempt>
      reads that attempt of the run; if it failed only because jobs never got a
      runner, re-runs its failed jobs, until attempt MAX. A job that ran and
      failed is never re-run, and neither is anything in its run.
      0 re-run requested, or nothing to do (it says which) · 1 GitHub did not
      answer, or refused the re-run
      .github/workflows/rerun-unacquired.yml calls this when a listed workflow
      completes red.

  rerun-unacquired.py check [<repo root>]
      offline: every workflow with a macOS job, or calling one, is listed in
      rerun-unacquired.yml's workflow_run trigger, and every listed name is a
      workflow. A new macOS workflow left out would go red on every shortage and
      stay red. Throwaway probes (*-probe.yml, on wip branches) are exempt.
      0 the list matches · 1 it does not, or cannot be read
"""
import json
import os
import pathlib
import subprocess
import sys
import urllib.error
import urllib.request

REPO = os.environ.get("GITHUB_REPOSITORY", "gmipf/packaging-media-preservation")
API = "https://api.github.com"
# Attempts 1 and 2 may be re-run; the third stays as it ends. Each attempt can
# wait 15 minutes for a runner, so a run is given up after about 45.
MAX = 3
# A job that ended like this did not run.
ENDED_RED = ("failure", "cancelled", "timed_out", "startup_failure")
HEALER = "rerun-unacquired.yml"


def unacquired(job):
    """A job GitHub never placed on a runner: no runner, no step. A job with a
    step ran, whatever else its record lacks, and is never re-run."""
    return not job.get("runner_name") and not (job.get("steps") or [])


def decide(run, attempt, jobs):
    """('rerun', [job names]) or ('leave', why) for one attempt of a run.

    run is the run as GitHub reports it NOW, jobs those of `attempt`.
    """
    if run.get("run_attempt") != attempt:
        return "leave", f"attempt {attempt} is not the latest (attempt {run.get('run_attempt')}) -- someone re-ran it already"
    if run.get("conclusion") != "failure":
        return "leave", f"the run is {run.get('status')}, {run.get('conclusion')}, not failure"
    red = [j for j in jobs if j.get("conclusion") in ENDED_RED]
    if not red:
        return "leave", "no job ended red -- the run failed before its jobs (a workflow error), nothing to re-run"
    ran = [j["name"] for j in red if not unacquired(j)]
    if ran:
        return "leave", "a job ran and failed: " + ", ".join(ran) + " -- a red result is never re-run"
    names = [j["name"] for j in red]
    if attempt >= MAX:
        return "leave", f"attempt {attempt} of {MAX}: no runner again for " + ", ".join(names) + " -- it stays red"
    return "rerun", names


def api(path, method="GET"):
    token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    if not token:
        raise RuntimeError("no GH_TOKEN")
    req = urllib.request.Request(f"{API}/repos/{REPO}/{path}", method=method, headers={
        "Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
        "User-Agent": "packaging-media-preservation rerun-unacquired"})
    with urllib.request.urlopen(req, timeout=60) as r:
        body = r.read()
    return json.loads(body) if body else {}


def jobs_of(run_id, attempt):
    jobs, page = [], 1
    while True:
        got = api(f"actions/runs/{run_id}/attempts/{attempt}/jobs?per_page=100&page={page}")
        jobs += got["jobs"]
        if len(jobs) >= got["total_count"] or not got["jobs"]:
            return jobs
        page += 1


def heal(run_id, attempt):
    try:
        run = api(f"actions/runs/{run_id}")
        jobs = jobs_of(run_id, attempt)
    except (urllib.error.URLError, RuntimeError, KeyError, ValueError) as e:
        print(f"run {run_id} attempt {attempt}: GitHub gave no answer ({e}) -- nothing decided", file=sys.stderr)
        return 1
    what, detail = decide(run, attempt, jobs)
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
    if len(argv) != 2 or not argv[0].isdigit() or not argv[1].isdigit():
        print(__doc__[__doc__.index("  rerun-unacquired.py <run id>"):], file=sys.stderr)
        return 2
    return heal(int(argv[0]), int(argv[1]))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

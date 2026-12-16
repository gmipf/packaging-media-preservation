#!/usr/bin/env python3
"""push-callers.py -- does every workflow that pushes to main check what it pushed?

A push made with a workflow's own token starts no workflow, so check-repo.yml's
push trigger never sees a commit a watcher pushes. Until 2026-12-16 such a commit
was checked by the next push a person made: that day the greaseweazle watcher's
2794575 broke two decision tests, and the red showed hours later on an unrelated
push. check-repo.yml's schedule cannot stand in: GitHub fired the hourly watchers
here 1-3 times a day in December 2026 and skipped that cron's first slot. So every
workflow that pushes to main calls check-repo.yml after its push, and its run
turns red with it. A new watcher that left the call out would push unchecked
commits again, and nothing would say so; this says so.

  push-callers.py [<repo root>]
      0 every workflow that pushes to main calls check-repo.yml as below
      1 one does not, or the workflows cannot be read

As below: a job `uses: ./.github/workflows/check-repo.yml` `with: ref: main` (a
called workflow checks out its caller's sha, the commit before the push), that
`needs` every job that pushes, and whose `if:` starts with always() (the commit is
on main even when a later step of the pushing job failed). check-repo.yml must take
that input. Throwaway probes (*-probe.yml, on wip branches) are exempt. It reads
the `run:` blocks: a push to main inside a script a step calls would go unseen (none
does today; the watchers push inline, copr-reconcile.py pushes trigger branches).
"""
import pathlib
import re
import subprocess
import sys

CALLEE = "check-repo.yml"
USES = f"./.github/workflows/{CALLEE}"
# `git push origin HEAD:main`, `git push origin main`, `...:refs/heads/main`;
# not `trigger-tmp:build-mpf`, not a `main` after a comment sign.
PUSH_MAIN = re.compile(r"\bgit\s+push\b[^\n#]*?[\s:/]main(?![\w.-])")


def load(path):
    import yaml
    return yaml.safe_load(path.read_text()) or {}


def triggers(wf):
    # YAML 1.1 reads the bare key `on` as True.
    on = wf.get("on", wf.get(True)) or {}
    if isinstance(on, str):
        return {on: None}
    if isinstance(on, list):
        return dict.fromkeys(on)
    return on


def jobs(wf):
    return {jid: (job or {}) for jid, job in (wf.get("jobs") or {}).items()}


def pushing_jobs(wf):
    """The jobs with a step that runs a push to main."""
    return [jid for jid, job in jobs(wf).items()
            if any(PUSH_MAIN.search(str((step or {}).get("run", ""))) for step in job.get("steps") or [])]


def call_faults(jid, job, pushers):
    """What is wrong with one call of check-repo.yml; [] for nothing."""
    needs = job.get("needs") or []
    needs = [needs] if isinstance(needs, str) else needs
    faults = [f"does not need {p}" for p in pushers if p not in needs]
    if not re.match(r"^\s*(\$\{\{\s*)?always\(\)", str(job.get("if", ""))):
        faults.append("its if: does not start with always()")
    ref = (job.get("with") or {}).get("ref")
    if ref != "main":
        faults.append(f"passes ref {ref!r}, not 'main'")
    return [f"job {jid} {f}" for f in faults]


def problems(files):
    """-> (findings, number of workflows that push to main) for {file name: workflow}."""
    if CALLEE not in files:
        return [f"no {CALLEE} -- the layout moved"], 0
    probs = []
    call = triggers(files[CALLEE])
    if "workflow_call" not in call or "ref" not in ((call.get("workflow_call") or {}).get("inputs") or {}):
        probs.append(f"{CALLEE} takes no workflow_call input `ref`: a watcher could check only "
                     "the commit it started from")
    pushing = 0
    for name, wf in sorted(files.items()):
        if name == CALLEE or name.endswith("-probe.yml"):
            continue
        pushers = pushing_jobs(wf)
        if not pushers:
            continue
        pushing += 1
        calls = {jid: job for jid, job in jobs(wf).items() if job.get("uses") == USES}
        if not calls:
            probs.append(f"{name}: pushes to main ({', '.join(pushers)}) and never calls {CALLEE}: "
                         "its commits go unchecked")
            continue
        faults = [call_faults(jid, job, pushers) for jid, job in calls.items()]
        if all(faults):
            probs.append(f"{name}: calls {CALLEE}, but " + "; ".join(f for fs in faults for f in fs))
    if not pushing:
        probs.append("no workflow pushes to main -- the watchers' push is no longer recognised, "
                     "so this check would pass on nothing")
    return probs, pushing


def main(argv):
    try:
        root = pathlib.Path(argv[0]) if argv else pathlib.Path(
            subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True,
                           check=True).stdout.strip())
        wf_dir = root / ".github" / "workflows"
        files = {f.name: load(f) for f in sorted(wf_dir.glob("*.yml"))}
    except Exception as e:  # noqa: BLE001 -- any failure to read is a finding, not a pass
        print(f"push-callers: cannot read the workflows: {e}", file=sys.stderr)
        return 1
    probs, pushing = problems(files)
    if probs:
        print("\n".join(probs), file=sys.stderr)
        return 1
    print(f"pushes to main: all {pushing} workflows that push call {CALLEE} on main")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

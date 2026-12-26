#!/usr/bin/env python3
"""workflow-perms.py -- does every job that calls a workflow of this repository
grant the token permissions that workflow's jobs ask for?

A called workflow (`uses: ./.github/workflows/<x>.yml`) gets at most what its
calling job grants. A job in it that asks for more does not fail alone: GitHub
refuses the WHOLE calling workflow at startup, so a watcher whose obs job lacks
a permission stops watching altogether. actionlint does not check this
(measured 2026-12-01: rc 0 with `actions: write` missing in a caller), and
nothing else would say so before the push.

The same question for `gh workflow run <x>.yml` in a `run:` block: the target
must exist and take a workflow_dispatch, and the job must grant actions: write.
Such a start may end in a warning only (watch-mpf-rolling's job pins), so a
renamed target or a missing permission would otherwise never be heard of.

  workflow-perms.py [<repo root>]
      0 every call and start grants enough · 1 one does not, or cannot be
      checked (the job names no permissions and neither does its workflow:
      then the repository's default decides, which no file shows; a start
      whose target is not a literal file name).
"""
import pathlib
import re
import subprocess
import sys

import yaml

LEVEL = {"none": 0, "read": 1, "write": 2}
# The scopes `read-all` / `write-all` stand for (GitHub's list, 2026).
SCOPES = ("actions", "attestations", "checks", "contents", "deployments", "discussions", "id-token",
          "issues", "models", "packages", "pages", "pull-requests", "security-events", "statuses")


def perms(value):
    """Normalise a `permissions:` value to {scope: level}; None = not stated."""
    if value is None:
        return None
    if value == "read-all":
        return dict.fromkeys(SCOPES, 1)
    if value == "write-all":
        return dict.fromkeys(SCOPES, 2)
    if isinstance(value, dict):
        return {k: LEVEL[v] for k, v in value.items()}
    raise ValueError(f"unreadable permissions: {value!r}")


def load(path):
    return yaml.safe_load(path.read_text()) or {}


def takes_dispatch(wf):
    # YAML 1.1 reads the bare key `on` as True.
    on = wf.get("on", wf.get(True)) or {}
    return "workflow_dispatch" in ([on] if isinstance(on, str) else on)


def starts(job):
    """What each `gh workflow run` of this job names (comment lines aside)."""
    for step in job.get("steps") or []:
        script = str((step or {}).get("run", "")).replace("\\\n", " ")
        for line in script.splitlines():
            if not line.lstrip().startswith("#"):
                yield from re.findall(r"\bgh\s+workflow\s+run\s+(\S+)", line)


def start_faults(wf_dir, where, target, granted):
    """What keeps one `gh workflow run` from ever working; [] for nothing."""
    if not re.fullmatch(r"[\w.-]+\.ya?ml", target):
        return [f"{where}: `gh workflow run {target}` names no literal workflow file, so it cannot be checked"]
    faults = []
    path = wf_dir / target
    if not path.is_file():
        faults.append(f"{where}: starts {target}, which does not exist")
    elif not takes_dispatch(load(path)):
        faults.append(f"{where}: starts {target}, which has no workflow_dispatch trigger")
    if (granted or {}).get("actions", 0) < LEVEL["write"]:
        faults.append(f"{where}: starts {target} without stating actions: write")
    return faults


def main(argv):
    root = pathlib.Path(argv[0]) if argv else pathlib.Path(
        subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True,
                       check=True).stdout.strip())
    wf_dir = root / ".github" / "workflows"
    files = sorted(wf_dir.glob("*.yml"))
    if not files:
        print(f"no workflow in {wf_dir} -- the layout moved", file=sys.stderr)
        return 1
    probs, calls, dispatches = [], 0, 0
    for f in files:
        wf = load(f)
        top = perms(wf.get("permissions"))
        for job_id, job in (wf.get("jobs") or {}).items():
            own = perms((job or {}).get("permissions"))
            for target in starts(job or {}):
                dispatches += 1
                probs += start_faults(wf_dir, f"{f.name} job {job_id}", target, top if own is None else own)
            uses = (job or {}).get("uses", "")
            if not uses.startswith("./.github/workflows/"):
                continue
            calls += 1
            where = f"{f.name} job {job_id}"
            called_path = root / uses[2:]
            if not called_path.is_file():
                probs.append(f"{where}: calls {uses}, which does not exist")
                continue
            called = load(called_path)
            called_top = perms(called.get("permissions"))
            granted = perms(job.get("permissions"))
            if granted is None:
                granted = top
            if granted is None:
                probs.append(f"{where}: grants no stated permissions (neither the job nor {f.name}), "
                             f"so whether {called_path.name} may start cannot be told")
                continue
            for cid, cjob in (called.get("jobs") or {}).items():
                asked = perms((cjob or {}).get("permissions"))
                if asked is None:
                    asked = called_top or {}
                for scope, lvl in sorted(asked.items()):
                    if granted.get(scope, 0) < lvl:
                        have = {v: k for k, v in LEVEL.items()}[granted.get(scope, 0)]
                        need = {v: k for k, v in LEVEL.items()}[lvl]
                        probs.append(f"{where}: {called_path.name} job {cid} asks for {scope}: {need}, "
                                     f"the calling job grants {scope}: {have} -- GitHub would not start "
                                     f"{f.name} at all")
    if probs:
        print("\n".join(probs), file=sys.stderr)
        return 1
    print(f"workflow permissions: all {calls} calls of this repository's workflows grant what they ask for, "
          f"and all {dispatches} `gh workflow run` can work")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

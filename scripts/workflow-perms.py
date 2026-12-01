#!/usr/bin/env python3
"""workflow-perms.py -- does every job that calls a workflow of this repository
grant the token permissions that workflow's jobs ask for?

A called workflow (`uses: ./.github/workflows/<x>.yml`) gets at most what its
calling job grants. A job in it that asks for more does not fail alone: GitHub
refuses the WHOLE calling workflow at startup, so a watcher whose obs job lacks
a permission stops watching altogether. actionlint does not check this
(measured 2026-12-01: rc 0 with `actions: write` missing in a caller), and
nothing else would say so before the push.

  workflow-perms.py [<repo root>]
      0 every call grants enough · 1 a call grants less, or cannot be checked
      (the calling job names no permissions and neither does its workflow:
      then the repository's default decides, which no file shows).
"""
import pathlib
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


def main(argv):
    root = pathlib.Path(argv[0]) if argv else pathlib.Path(
        subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True,
                       check=True).stdout.strip())
    wf_dir = root / ".github" / "workflows"
    files = sorted(wf_dir.glob("*.yml"))
    if not files:
        print(f"no workflow in {wf_dir} -- the layout moved", file=sys.stderr)
        return 1
    probs, calls = [], 0
    for f in files:
        wf = load(f)
        top = perms(wf.get("permissions"))
        for job_id, job in (wf.get("jobs") or {}).items():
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
    print(f"workflow permissions: all {calls} calls of this repository's workflows grant what they ask for")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

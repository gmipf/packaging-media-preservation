#!/usr/bin/env python3
"""No package without a watcher, a COPR job or a build-tool.sh case, no lane
marker that disagrees -- run in lint.

Until 2026-12-23 only scripts/status.sh asked, so both waited for a person.
redumper-gui once had no watcher at all, and nothing said so for two days. The
package list comes from the filesystem (fedora/<pkg>/<pkg>.spec), never from a
list kept here.

copr-reconcile.py builds its list from .packit.yaml's jobs alone, so a job that
is missing, or lacks an architecture, was not seen: its chroots simply had
nothing to compare with.

  test-package-coverage.py [<repo root>]
      0 each package is named by a watch-*.yml (comments do not count), its
        .upstream-tag files agree across the lanes, and a copr_build job builds
        it for fedora-all on every ExclusiveArch of its spec, and for epel-all
        too (a Rust package with a rust-targets.tsv EPEL cell that says out:
        for the EPELs named one by one, or for none when no EPEL cell says
        ship; a package in EPEL_OUT: for every EPEL row but the ones declared
        there, named one by one); and every such job's package and branch have
        a case in scripts/build-tool.sh, whose usage line names each case;
        1 otherwise
"""
import pathlib
import re
import sys

import yaml

sys.dont_write_bytecode = True
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import rust_targets  # the one reader of rust-targets.tsv; after the path insert above

root = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else pathlib.Path(__file__).resolve().parent.parent)
# `#` to the end of the line, as status.sh strips it: a package only mentioned in
# prose is documented, not tracked.
watchers = [re.sub(r"#.*", "", w.read_text()) for w in sorted((root / ".github" / "workflows").glob("watch-*.yml"))]
packages = sorted(p.parent.name for p in (root / "fedora").glob("*/*.spec") if p.stem == p.parent.name)
packit = yaml.safe_load((root / ".packit.yaml").read_text())
targets = {pkg: set(job.get("targets") or []) for job in packit["jobs"]
           if job.get("job") == "copr_build" and job.get("trigger") == "commit" for pkg in job["packages"]}
table = rust_targets.Table(str(root / "scripts" / "rust-targets.tsv"))
rust = set(table.packages)
epels = [row["target"] for row in table.rows if row["lane"] == "copr" and row["target"].startswith("epel-")]
# Packages whose program does not start on an EPEL major, with the reason. They
# name the other majors one by one, so a new EPEL row still has to reach them.
EPEL_OUT = {
    "aaru": {"epel-8": "Aaru 6's bundled SQLite needs glibc 2.34, EL 8 has 2.28 (measured 2026-12-25)"},
    "aaru-tui": {"epel-8": "its embedded libaaruformat, compression and SQLite libraries need glibc 2.34"},
}
problems = []
if not watchers or len(packages) < 10:
    problems.append(f"{len(watchers)} watchers and {len(packages)} packages found -- the layout moved")
for pkg in packages:
    named = re.compile(rf"fedora/{re.escape(pkg)}/|(?:^|[^-]){re.escape(pkg)}\.spec", re.M)
    if not any(named.search(w) for w in watchers):
        problems.append(f"{pkg}: no watch-*.yml names it -- nothing follows its upstream")
    markers = {lane: m.read_text().split("\n", 1)[0]
               for lane in ("fedora", "opensuse", "ubuntu")
               if (m := root / lane / pkg / ".upstream-tag").is_file()}
    if len(set(markers.values())) > 1:
        problems.append(f"{pkg}: the lanes' .upstream-tag disagree: {markers}")
    if pkg not in targets:
        problems.append(f"{pkg}: no copr_build job in .packit.yaml -- COPR never builds it")
        continue
    spec = (root / "fedora" / pkg / f"{pkg}.spec").read_text()
    only = [w for line in re.findall(r"^ExclusiveArch:(.*)$", spec, re.M) for w in line.split()]
    # A Rust floor above every EPEL rustc leaves no EPEL cell that says ship, and
    # msrv-disable.sh then drops the EPEL targets: that state is not a gap.
    needs_epel = pkg not in rust or any(row["lane"] == "copr" and row["target"].startswith("epel-")
                                        and row[pkg] == "ship" for row in table.rows)
    for arch in [a for a in ("x86_64", "aarch64") if not only or a in only]:
        if f"fedora-all-{arch}" not in targets[pkg]:
            problems.append(f"{pkg}: its copr_build job lacks fedora-all-{arch}")
        if pkg in EPEL_OUT:
            if not epels:
                problems.append(f"{pkg}: no EPEL row in rust-targets.tsv to hold its targets to")
            for major in epels:
                named = f"{major}-{arch}" in targets[pkg]
                if major not in EPEL_OUT[pkg] and not named:
                    problems.append(f"{pkg}: its copr_build job lacks {major}-{arch}")
                if major in EPEL_OUT[pkg] and (named or f"epel-all-{arch}" in targets[pkg]):
                    problems.append(f"{pkg}: {major} is back for {arch}: {EPEL_OUT[pkg][major]}")
            continue
        epel = f"epel-all-{arch}" in targets[pkg] or (
            pkg in rust and any(re.fullmatch(rf"epel-\d+-{arch}", t) for t in targets[pkg]))
        if needs_epel and not epel:
            problems.append(f"{pkg}: its copr_build job lacks epel-all-{arch}")
# scripts/build-tool.sh is the one supported way to build by hand, and it keeps
# its own list of tools and trigger branches.
helper = (root / "scripts" / "build-tool.sh").read_text()
cases = re.findall(r"^\s*([\w-]+)\)\s+PKG=([\w-]+);\s+SPEC=(\S+);\s+BR=([\w-]+)\s*;;", helper, re.M)
usage = re.search(r"usage: \$0 <([^>]*)>", helper)
branches = {(pkg, (job.get("branch") or "").strip("^$")) for job in packit["jobs"]
            if job.get("job") == "copr_build" and job.get("trigger") == "commit" for pkg in job["packages"]}
if not cases or not usage:
    problems.append("scripts/build-tool.sh: no case lines or no usage line found -- the layout moved")
else:
    for tool, pkg, spec, branch in cases:
        if (pkg, branch) not in branches:
            problems.append(f"build-tool.sh {tool}: .packit.yaml has no copr_build job for {pkg} on {branch}")
        if pkg not in packages or spec != f"fedora/{pkg}/{pkg}.spec":
            problems.append(f"build-tool.sh {tool}: {spec} is not the spec of a package {pkg}")
    for pkg in sorted({pkg for pkg, _ in branches} - {case[1] for case in cases}):
        problems.append(f"{pkg}: scripts/build-tool.sh has no case for it -- it cannot be built by hand")
    if sorted(usage[1].split("|")) != sorted(case[0] for case in cases):
        problems.append("build-tool.sh: the usage line does not list exactly the tools of its cases")
if problems:
    print("\n".join(problems), file=sys.stderr)
    sys.exit(1)
print(f"ok   all {len(packages)} packages have a watcher, a COPR job, a build-tool.sh case and agreeing lane markers")

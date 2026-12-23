#!/usr/bin/env python3
"""obs-health.py -- turn red when an OBS build fails or OBS falls behind main.

Usage:
  scripts/obs-health.py      report; exit 1 on any ERROR
                             (CI: .github/workflows/obs-health.yml, every 6 h;
                             scripts/status.sh prints the same report)

Why this exists
---------------
OBS builds every lane except Fedora: openSUSE, Debian and Ubuntu. Until
2026-10-13 a failed OBS build turned nothing red. obs-trigger.yml only ASKS OBS
to refresh and returns before anything is built, and the one place that read
the results, status.sh, runs when somebody runs it. COPR has copr-reconcile.yml
for this; this is the OBS half. It reads OBS anonymously (/public/...), so it
needs no credential.

It does not heal. The heal for a lost trigger exists already: obs-trigger.yml
refreshes every package once a day, and refreshing an unchanged package is a
no-op. This is the red for when that was not enough.

What it judges
--------------
1. Every target (repository/arch/package) in the project's build result:
     ok        succeeded; disabled, excluded or locked where nothing expects
               a build (below)
     busy      building, scheduled, blocked, ... (BUSY below); part 2 catches a
               reference target that never finishes
     expected  a Rust package `unresolvable` where its rust-targets.tsv column
               lists the target as "out": below that package's Rust floor the
               resolver refusing the recipe IS the intended state, and it is
               read from the inventory, not waved through. Only `unresolvable`:
               a build that started there and `failed` got past a floor literal
               that should have stopped it, and `broken` is not about the floor
               at all -- both are ERRORs on an "out" target too
     ERROR     anything else (failed, unresolvable, broken); a package with an
               opensuse/<pkg>/_service on main that OBS does not build, or the
               other way round; a TSV row naming a repository OBS does not have
   And what each target should build, so that a package switched off where it
   should not be is red too (deb repositories are disabled for the whole
   project and each package enables them: a lost enable, or a new Ubuntu
   series whose packages were never enabled, built nothing and stayed green
   until 2026-12-23):
     expected  every package with ubuntu/<pkg>/debian/control builds in every
               Debian/Ubuntu repository on the architectures its Architecture:
               lines name; every opensuse/<pkg>/<pkg>.spec in every openSUSE
               repository on its ExclusiveArch. The only exceptions are the
               rust-targets.tsv cells that say "out"
     ERROR     disabled, excluded or locked there; the package not listed
               there; a repository that builds no x86_64 or aarch64 (one with a
               sibling <name>_ARM builds x86_64 only, the sibling aarch64); a
               repository no rule covers
2. Per package, the version OBS publishes for REF_REPO/x86_64 against the spec
   on origin/main (opensuse/<pkg>/<pkg>.spec; OBS's own Release is ignored):
     ok        the same version
     wait      behind, but only on versions main got less than GRACE ago
     ERROR     behind a version main already had GRACE ago; AHEAD of main;
               nothing published at all
   "Behind" is measured against main as it was GRACE ago, never against the age
   of the newest change: mpf bumps several times a day, so that age never
   reaches any grace, and a stuck OBS would wait forever.

Part 2 asks the published ARTIFACT, not the _service file: since every _service
became constant (URLs on main only) it cannot differ from git whatever the spec
says, and on 2026-07-24 OBS built an old mpf revision, green, for hours while a
check of the _service file said "in sync".

3. The _service OBS runs, against opensuse/<pkg>/_service on main: it reaches
   OBS only through `osc commit` by a person, so a forgotten one leaves OBS
   fetching what the old one names, green (only status.sh compared until
   2026-12-23). ERROR once main's has had its content for GRACE.

The reference is origin/main, never a working tree: OBS fetches the recipe from
main itself. A clone that is as old as a stale OBS agrees with it and reports
"ok" for exactly the lost trigger this is for (status.sh, 2026-07-25).

4. The same comparison for every expected target, from OBS's per-target
   versrel (the source's, so a Debian "+vendored" suffix is dropped): a
   succeeded target by what it built, a busy one (blocked, scheduled, ...) by
   its last successful build, so a target stuck on an old version is red
   however long it stays "busy" (one never built there waits: a new repository
   has to build first). A repository OBS reports as broken is red too.
   Not seen: a rebuild of the same version that never finishes, a Release-only
   change (OBS numbers releases itself), and the published repository lagging
   the build result.

Not measured is not fine: an OBS that does not answer, an answer that is not the
document asked for, or a git that cannot fetch is an ERROR too.
"""
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.request
import xml.etree.ElementTree as ET

import rpm

sys.dont_write_bytecode = True  # importing must not litter scripts/__pycache__
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rust_targets  # the one reader of rust-targets.tsv; after the path insert above

PROJECT = "home:gmipf:media-preservation"
PUBLIC = os.environ.get("OBS_PUBLIC", "https://api.opensuse.org/public")
REF = os.environ.get("OBS_REF_GIT", "origin/main")
REF_REPO = os.environ.get("OBS_REF_REPO", "16.0")
# obs-trigger.yml refreshes every package daily at 05:23 UTC. A trigger lost
# right after one refresh is picked up by the next, a day later, plus the build:
# still behind after 26 h is not late any more, it is stuck.
GRACE = 26 * 3600
GOOD = {"succeeded", "disabled", "excluded", "locked"}
BUSY = {"building", "scheduled", "blocked", "dispatching", "signing", "finished",
        "unknown", "outdated", "unpublished"}
# Codes that mean "nothing is built here": fine only where nothing is expected.
OFF = {"disabled", "excluded", "locked"}
ARCHES = ("x86_64", "aarch64")
DEB_ARCH = {"amd64": "x86_64", "arm64": "aarch64"}
# rust-targets.tsv spells Leap repositories openSUSE_Leap_<version>, OBS names
# them <version> (check-distro-lifecycle.sh finds our Leap targets by the word,
# and scripts/obs/add-repo.sh writes new rows that way). A rule, not a list: a
# one-entry list would have missed the next Leap. The result is checked against
# the repositories OBS reports, so a rotten spelling cannot quietly turn an
# expected failure into an unexpected one, or the other way round.
def obs_repo(target):
    m = re.fullmatch(r"openSUSE_Leap_(\d+\.\d+)", target)
    return m[1] if m else target


def git(*args):
    return subprocess.run(["git", *args], check=True, capture_output=True, text=True).stdout.strip()


def obs(path, root_tag):
    """The parsed document at PUBLIC+path; raises unless it is a <root_tag>."""
    with urllib.request.urlopen(PUBLIC + path, timeout=60) as r:
        doc = ET.fromstring(r.read())
    if doc.tag != root_tag:
        raise ValueError(f"{path}: expected <{root_tag}>, got <{doc.tag}>")
    return doc


def inventory(path):
    """{Rust package: {OBS repository: 'ship' | 'out'}} from rust-targets.tsv,
    read through rust_targets.py, the one reader of that table."""
    try:
        t = rust_targets.Table(path)
    except rust_targets.TableError as e:
        raise ValueError(str(e)) from e
    inv = {p: {obs_repo(r["target"]): r[p] for r in t.rows if r["lane"] == "obs"} for p in t.packages}
    if not any(inv.values()):
        raise ValueError(f"{path} has no obs rows")
    return inv


def family(repo):
    """Which recipe an OBS repository builds: 'deb', 'rpm', or None."""
    if re.match(r"(Debian|xUbuntu|Raspbian)_", repo):
        return "deb"
    return "rpm" if re.match(r"(openSUSE|SLE)|\d+\.\d+$", repo) else None


def repo_arches(repo, repos):
    if repo.endswith("_ARM"):
        return ("aarch64",)
    return ("x86_64",) if f"{repo}_ARM" in repos else ARCHES


def recipe_arches(control, spec, name):
    """{'deb': arches, 'rpm': arches} of one package from the text of its
    debian/control and openSUSE spec; a missing recipe (None) expects nothing
    of its family. Raises on an architecture this cannot read: a guess could
    wave a disabled target through."""
    out = {}
    if control is not None:
        words = [w for line in re.findall(r"^Architecture:(.*)$", control, re.M) for w in line.split()]
        if not words:
            raise ValueError(f"{name}: debian/control names no Architecture")
        got = set()
        for w in words:
            if w in ("all", "any", "linux-any"):
                got.update(ARCHES)
            elif w in DEB_ARCH:
                got.add(DEB_ARCH[w])
            else:
                raise ValueError(f"{name}: debian/control Architecture {w!r} is not one of ours")
        out["deb"] = got
    if spec is not None:
        only = [w for line in re.findall(r"^ExclusiveArch:(.*)$", spec, re.M) for w in line.split()]
        out_of = [w for line in re.findall(r"^ExcludeArch:(.*)$", spec, re.M) for w in line.split()]
        if any("%" in w for w in only + out_of):
            raise ValueError(f"{name}: {name}.spec writes ExclusiveArch/ExcludeArch with a macro")
        out["rpm"] = (set(only) if only else set(ARCHES)) - set(out_of)
    return out


def judge_targets(result, inv, packages, recipes):
    """-> (counts, errors, expected) for a <resultlist> document; recipes:
    {package: recipe_arches()}."""
    counts, errors, expected = {}, [], []
    repos, seen, codes = set(), set(), {}
    for r in result.findall("result"):
        repo, arch = r.get("repository"), r.get("arch")
        repos.add(repo)
        for s in r.findall("status"):
            pkg, code = s.get("package"), s.get("code")
            seen.add(pkg)
            codes[(repo, arch, pkg)] = code
            counts[code] = counts.get(code, 0) + 1
            if code in GOOD or code in BUSY:
                continue
            where = f"{pkg} {repo}/{arch}: {code}"
            if code == "unresolvable" and inv.get(pkg, {}).get(repo) == "out":
                expected.append(f"{where} (rust-targets.tsv: out, below the Rust floor)")
            else:
                errors.append(where)
    built_arches = {(r.get("repository"), r.get("arch")) for r in result.findall("result")}
    for repo in sorted(repos):
        fam = family(repo)
        if fam is None:
            errors.append(f"{repo}: no rule says which recipe this repository builds (obs-health.py family())")
            continue
        for arch in repo_arches(repo, repos):
            if (repo, arch) not in built_arches:
                errors.append(f"{repo}: OBS builds no {arch} there")
                continue
            for pkg in sorted(packages):
                # a package OBS does not build at all is one finding below, not
                # one per target
                if pkg not in seen or arch not in recipes.get(pkg, {}).get(fam, ()) \
                        or inv.get(pkg, {}).get(repo) == "out":
                    continue
                code = codes.get((repo, arch, pkg))
                if code is None:
                    errors.append(f"{pkg} {repo}/{arch}: not listed, but its {fam} recipe builds there")
                elif code in OFF:
                    errors.append(f"{pkg} {repo}/{arch}: {code}, but its {fam} recipe builds there")
    if not seen:
        errors.append("the build result lists no package at all")
    for pkg in sorted(set(packages) - seen):
        errors.append(f"{pkg} has opensuse/{pkg}/_service on {REF}, but OBS builds no {pkg}")
    for pkg in sorted(seen - set(packages)):
        errors.append(f"OBS builds {pkg}, which has no opensuse/{pkg}/_service on {REF}")
    for repo in sorted(set().union(*inv.values()) - repos):
        errors.append(f"rust-targets.tsv names {repo}, which OBS does not build: alias or inventory is stale")
    return counts, errors, expected


def published(binlist, pkg):
    """Version of <pkg>'s own RPM in a <binarylist>, or None. Subpackages
    (mpf-cli-..., redumper-mpf-... in redumper's list) do not count."""
    for b in binlist.findall("binary"):
        fn = b.get("filename", "")
        for suffix in (".x86_64.rpm", ".noarch.rpm"):
            if fn.startswith(pkg + "-") and fn.endswith(suffix):
                rest = fn[len(pkg) + 1:-len(suffix)]
                if rest[:1].isdigit() and "-" in rest:
                    return rest.rsplit("-", 1)[0]
    return None


def vcmp(a, b):
    return rpm.labelCompare(("0", a, "0"), ("0", b, "0"))


def judge_version(have, want, old, where=f"{REF_REPO}/x86_64"):
    """-> (state, detail). have: published on OBS; want: main now; old: main
    GRACE ago, None if the package did not exist on main then."""
    h = GRACE // 3600
    if have is None:
        if old is None:
            return "wait", f"nothing published yet; the package is on main for less than {h} h"
        return "ERROR", f"nothing published for {where}, main has {want}"
    c = vcmp(have, want)
    if c == 0:
        return "ok", have
    if c > 0:
        return "ERROR", f"OBS publishes {have}, NEWER than main's {want}"
    if old is not None and vcmp(have, old) < 0:
        return "ERROR", (f"OBS publishes {have}, but main has had {old} for more than {h} h (now {want}); "
                         "the daily obs-trigger refresh did not bring it either")
    return "wait", f"OBS publishes {have}, main has {want} for less than {h} h"


def show(commit, path):
    """The text of path at commit, None if the commit has no such file."""
    blob = f"{commit}:{path}"
    if subprocess.run(["git", "cat-file", "-e", blob], capture_output=True).returncode != 0:
        return None
    return git("show", blob)


def upstream_of(versrel):
    """The version in an OBS versrel without OBS's release; a Debian suffix
    such as +vendored (greaseweazle's .dsc) is not part of main's version."""
    return re.sub(r"\+[a-z]+$", "", versrel.rsplit("-", 1)[0] if versrel.count("-") else versrel)


def judge_lag(result, inv, recipes, wanted, history):
    """-> errors for a versrel <resultlist>. wanted: {package: (main's version
    now, GRACE ago)}; history(repo, arch, package): versrel of the last
    successful build there, None if there is none."""
    errors = []
    repos = {r.get("repository") for r in result.findall("result")}
    for r in result.findall("result"):
        repo, arch = r.get("repository"), r.get("arch")
        if "broken" in (r.get("code"), r.get("state")):
            errors.append(f"{repo}/{arch}: OBS reports the repository as broken")
        fam = family(repo)
        if fam is None or arch not in repo_arches(repo, repos):
            continue
        for s in r.findall("status"):
            pkg, code = s.get("package"), s.get("code")
            if pkg not in wanted or arch not in recipes.get(pkg, {}).get(fam, ()) \
                    or inv.get(pkg, {}).get(repo) == "out" or code not in BUSY | {"succeeded"}:
                continue
            versrel = s.get("versrel") if code == "succeeded" else history(repo, arch, pkg)
            if not versrel:
                if code == "succeeded":
                    errors.append(f"{pkg} {repo}/{arch}: succeeded, but OBS names no version")
                continue
            want, old = wanted[pkg]
            state, detail = judge_version(upstream_of(versrel), upstream_of(want),
                                          None if old is None else upstream_of(old), f"{repo}/{arch}")
            if state == "ERROR":
                errors.append(f"{pkg} {repo}/{arch} ({code}): {detail}")
    return errors


def obs_text(path):
    """The _service at PUBLIC+path as text; raises unless it is one."""
    with urllib.request.urlopen(PUBLIC + path, timeout=60) as r:
        body = r.read().decode()
    if "<services" not in body:
        raise ValueError(f"{path}: not a _service document")
    return body


def judge_service(obs_has, main_has, age):
    """-> (state, detail); age: seconds since main last changed the file."""
    h = GRACE // 3600
    if obs_has.rstrip("\n") == main_has.rstrip("\n"):
        return "ok", "_service as on main"
    if age < GRACE:
        return "wait", f"OBS runs another _service; main changed it less than {h} h ago"
    return "ERROR", f"OBS runs another _service than main has had for more than {h} h: `osc commit` it"


def spec_version(commit, pkg, tmp):
    """Version of opensuse/<pkg>/<pkg>.spec at commit, None if it has no such spec."""
    blob = f"{commit}:opensuse/{pkg}/{pkg}.spec"
    if subprocess.run(["git", "cat-file", "-e", blob], capture_output=True).returncode != 0:
        return None
    local = os.path.join(tmp, f"{pkg}.spec")
    with open(local, "w") as f:
        f.write(git("show", blob) + "\n")
    out = subprocess.run(["rpmspec", "-q", "--srpm", "--qf", "%{version}\n", local],
                         check=True, capture_output=True, text=True).stdout.split("\n")[0]
    if not out:
        raise ValueError(f"rpmspec gave no version for {blob}")
    return out


def main():
    # The clone this script lives in, not the caller's CWD (status.sh is run from
    # anywhere).
    os.chdir(git("-C", os.path.dirname(os.path.abspath(__file__)), "rev-parse", "--show-toplevel"))
    now = int(time.time())
    tally = {}

    def report(state, name, detail):
        tally[state] = tally.get(state, 0) + 1
        if state == "ERROR" and os.environ.get("GITHUB_ACTIONS"):
            print(f"::error::{name}: {detail}")
        print(f"{state:<9} {name:<17} {detail}")

    try:
        git("fetch", "-q", "origin")
        services = git("ls-tree", "-r", "--name-only", REF, "opensuse/").split("\n")
        packages = sorted(p.split("/")[1] for p in services if p.endswith("/_service"))
        if not packages:
            raise ValueError(f"no opensuse/*/_service on {REF}")
    except Exception as e:  # an unknown reference is no reference: stop here
        report("ERROR", "git", f"could not read {REF}: {type(e).__name__}: {e}")
        sys.exit(1)

    try:
        recipes = {p: recipe_arches(show(REF, f"ubuntu/{p}/debian/control"),
                                    show(REF, f"opensuse/{p}/{p}.spec"), p) for p in packages}
        inv = inventory("scripts/rust-targets.tsv")
        result = obs(f"/build/{PROJECT}/_result?view=status&view=versrel", "resultlist")
        counts, errors, expected = judge_targets(result, inv, packages, recipes)
        print(f"{'targets':<9} {'':<17} " + " · ".join(f"{v}x {k}" for k, v in sorted(counts.items())))
        for e in expected:
            report("expected", "targets", e)
        for e in errors:
            report("ERROR", "targets", e)
    except Exception as e:
        report("ERROR", "targets", f"could not measure: {type(e).__name__}: {e}")

    old_ref = git("rev-list", "-1", f"--before=@{now - GRACE}", REF) or None
    wanted = {}
    with tempfile.TemporaryDirectory() as tmp:
        for pkg in packages:
            try:
                want = spec_version(REF, pkg, tmp)
                if want is None:
                    raise ValueError(f"no opensuse/{pkg}/{pkg}.spec on {REF}")
                old = spec_version(old_ref, pkg, tmp) if old_ref else None
                wanted[pkg] = (want, old)
                have = published(obs(f"/build/{PROJECT}/{REF_REPO}/x86_64/{pkg}", "binarylist"), pkg)
                state, detail = judge_version(have, want, old)
            except Exception as e:
                state, detail = "ERROR", f"could not measure: {type(e).__name__}: {e}"
            report(state, pkg, detail)

    def last_success(repo, arch, pkg):
        jobs = obs(f"/build/{PROJECT}/{repo}/{arch}/_jobhistory?package={pkg}&code=succeeded&limit=1",
                   "jobhistlist").findall("jobhist")
        return jobs[-1].get("versrel") if jobs else None

    try:
        for e in judge_lag(result, inv, recipes, wanted, last_success):
            report("ERROR", "targets", e)
    except Exception as e:  # also a result the targets block above could not read
        report("ERROR", "targets", f"could not compare the targets' versions: {type(e).__name__}: {e}")

    same = 0
    for pkg in packages:
        path = f"opensuse/{pkg}/_service"
        try:
            age = now - int(git("log", "-1", "--format=%ct", REF, "--", path))
            state, detail = judge_service(obs_text(f"/source/{PROJECT}/{pkg}/_service"), show(REF, path), age)
        except Exception as e:
            state, detail = "ERROR", f"_service: could not measure: {type(e).__name__}: {e}"
        if state == "ok":
            same += 1
        else:
            report(state, pkg, detail)
    if same:
        print(f"{'ok':<9} {'_service':<17} {same} of {len(packages)} as on main")

    print("summary   " + " · ".join(f"{v}x {k}" for k, v in sorted(tally.items())))
    sys.exit(1 if tally.get("ERROR") else 0)


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""copr-reconcile.py -- make COPR catch up with main when a trigger got lost.

Usage:
  scripts/copr-reconcile.py          report only (safe anywhere, needs network)
  scripts/copr-reconcile.py --heal   also re-push the trigger branch of every
                                     package whose current version COPR never got
                                     (CI: .github/workflows/copr-reconcile.yml)

Why this exists
---------------
A COPR build starts when a watcher (or scripts/build-tool.sh) pushes the
package's trigger branch build-<tool> right after bumping the spec on main.
That push is the one step nothing ever repeats. On 2026-10-12 GitHub answered
pushes with 500s; push-retry.sh now retries, but if all attempts fail the
version sits on main and every later watcher run finds main already bumped and
has nothing left to do. The build is lost, not late. OBS has had the same
safety net since that day (obs-trigger.yml runs daily); this is the COPR one.

What it compares
----------------
Per copr_build job in .packit.yaml: the spec NEVRA on origin/main (rpmspec, the
same evaluation Packit uses) against the builds COPR has for that package.

  ok        COPR's latest successful build carries main's NEVRA, and main's
            recipe is what the trigger branch built it from
  running   a build of the package is queued or running -- wait for it
  fresh     main moved less than GRACE ago -- the watcher's own push may still
            be on its way to Packit
  heal      COPR has NO build of main's NEVRA at all, in any state: the trigger
            branch is pushed again (main's tree + the branch's own README)
  reheal    our own earlier re-push of this exact tree produced no build and is
            RETRY_AFTER old: pushed again, and the run is still red
  held      mpf only, instead of heal/reheal: MPF's rolling release no longer
            carries the zips main pins, so the build would fail its checksums.
            Not pushed; with --heal watch-mpf-rolling is started to take MPF's
            new build (its bump then pushes the trigger itself)
  ERROR     needs a look:
            - COPR has main's NEVRA, but main's recipe is not the one on the
              trigger branch and main has had it for GRACE: a change without a
              Release bump is never built. Compared is what reaches the SRPM
              (see recipe()): not comments, the changelog, a raised rust/cargo
              floor or files the spec does not name (watchers' markers)
            - COPR has main's NEVRA, but not in every chroot the job's targets
              name on the project (a new EPEL, a chroot a build skipped):
              nothing builds it there again by itself. Fedora chroots count
              while Bodhi lists the release as current or pending (and
              rawhide); COPR keeps an end-of-life one for a while
            - a build of main's NEVRA failed or was cancelled (a failed build
              can still have published some chroots, so a rebuild of the same
              NEVRA could swap packages under dnf's feet -- the same reason
              build-tool.sh bumps the Release instead); never retried here
            - COPR's latest success is NEWER than main; never retried here
            - our own earlier re-push of this exact tree produced no build and
              is younger than RETRY_AFTER (then: reheal)
            - mpf held while main's version is RETRY_AFTER old: the watcher is
              not following MPF; or whether MPF still carries the pinned zips
              could not be told; or starting the watcher failed
            - COPR or git did not answer (not measurable is not "fine")

Why mpf is held: its recipe names MPF's zips under the moving `rolling` tag,
and every build checks them against the sha256 pins on main. A re-push after
MPF published a new rolling build, but before watch-mpf-rolling took it, builds
main's version from other zips and fails -- and a failed NEVRA is never retried
here. So mpf is re-pushed only while scripts/mpf-pins.py fetchable says the
release still carries main's pinned zips: the question obs-trigger.yml asks
before it refreshes mpf on OBS.

Why reheal exists: from 2026-11-14 ~17:00 to 2026-11-16 ~20:00 UTC Packit
answered no push from a workflow (watcher pushes and our re-pushes alike), while
it did answer before and after. The one re-push this script allowed itself fell
into that window, so redumper, redumper-rgui and redumper-gui stayed unbuilt,
red every run, until a person pushed them. A re-push that produced nothing is
still a finding -- reheal never turns a run green -- but it no longer ends the
automation.

Whatever the state says, a package is red once COPR's latest success is older
than the version main had LAG ago. Without that, a new bump before every run
made each state new again (fresh, heal, running), and a build stuck in pending
counted as running for ever: green while COPR fell further behind. Such a run
still pushes and starts what it otherwise would.

It only ever pushes a version that COPR has never seen, so it cannot publish the
same NEVRA twice. Exit status: 1 if any package is ERROR or reheal (or a heal
push failed).
"""
import argparse
import functools
import io
import json
import os
import re
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.request

import rpm
import yaml

import netretry

OWNER, PROJECT = "gmipf", "media-preservation"
API = "https://copr.fedorainfracloud.org/api_3"
BUILD_URL = f"https://copr.fedorainfracloud.org/coprs/{OWNER}/{PROJECT}/build/"
BODHI = ("https://bodhi.fedoraproject.org/releases/?rows_per_page=100"
         "&state=current&state=pending&state=frozen")
REF = "origin/main"
# A watcher commits, pushes main, then pushes the trigger branch; Packit then
# needs a few minutes to submit. An hour keeps us clear of that window, which is
# what makes a duplicate submission of the same NEVRA impossible.
GRACE = 3600
# How long our own re-push may sit without a build before it is pushed again.
# Not every run: a push that keeps producing nothing would just repeat every six
# hours. A day lets an outage end and still heals the day after.
RETRY_AFTER = 24 * 3600
# How far COPR may lag main. The runs here were up to 28.7 h apart (December
# 2026, GitHub's throttling) and a build takes hours.
LAG = 48 * 3600
IN_FLIGHT = {"importing", "pending", "starting", "running", "waiting"}
HEAL_SUBJECT = "reconcile:"
# mpf: re-pushed only while MPF's release carries main's pinned zips (docstring).
MPF = "mpf"
MPF_WATCHER = "watch-mpf-rolling.yml"
# What `mpf-pins.py fetchable` reads, taken from REF like everything here.
MPF_FILES = ("scripts/mpf-pins.py", "fedora/mpf", "opensuse/mpf", "ubuntu/mpf/debian/rules")
FETCHABLE, MPF_MOVED = 0, 10
GH_REPO = os.environ.get("GITHUB_REPOSITORY", "gmipf/packaging-media-preservation")


def git(*args):
    return subprocess.run(["git", *args], check=True, capture_output=True, text=True).stdout.strip()


def copr(path):
    with netretry.urlopen(f"{API}/{path}") as r:
        return json.load(r)


def jobs(root):
    """(package, trigger branch, package dir, spec path, targets) for every
    copr_build job."""
    with open(os.path.join(root, ".packit.yaml")) as f:
        cfg = yaml.safe_load(f)
    out = []
    for job in cfg.get("jobs") or []:
        if job.get("job") != "copr_build" or job.get("trigger") != "commit":
            continue
        pattern = job.get("branch", "")
        branch = pattern[1:-1] if pattern.startswith("^") and pattern.endswith("$") else ""
        if not branch.startswith("build-") or any(c in branch for c in "^$*+?()[]|\\"):
            sys.exit(f"copr_build job with an unexpected branch pattern: {pattern!r}")
        # One package per trigger branch -- that IS the routing. Fail loudly on more.
        (pkg,) = job["packages"]
        p = cfg["packages"][pkg]
        (pkgdir,) = p["paths"]
        pkgdir = pkgdir.rstrip("/")
        targets = job.get("targets") or []
        targets = list(targets) if not isinstance(targets, str) else [targets]
        out.append((pkg, branch, pkgdir, f"{pkgdir}/{p['specfile_path']}", targets))
    if not out:
        sys.exit("no copr_build commit jobs in .packit.yaml")
    return out


def spec_nevra(spec_path, tmp, ref=None):
    """(name, 'version-release') of the spec as committed on ref (REF), dist stripped."""
    local = os.path.join(tmp, os.path.basename(spec_path))
    with open(local, "w") as f:
        f.write(git("show", f"{ref or REF}:{spec_path}") + "\n")
    out = subprocess.run(["rpmspec", "-q", "--srpm", "--qf", "%{name}\n%{version}\n%{release}\n", local],
                         check=True, capture_output=True, text=True).stdout.split("\n")
    name, version, release = out[0], out[1], out[2]
    return name, f"{version}-{release.split('.')[0]}"


def vr_cmp(a, b):
    av, ar = a.rsplit("-", 1)
    bv, br = b.rsplit("-", 1)
    return rpm.labelCompare(("0", av, ar), ("0", bv, br))


def norm_spec(text):
    """The spec as far as it decides what gets built. Dropped: comment lines
    (not a #! line, which a heredoc may write into a script), blank lines, the
    changelog, a macro the spec defines as empty and uses (%{name} -> nothing),
    and the version floor on rust and cargo (msrv-sync.sh raises it; the floor
    decides who can build, not what comes out)."""
    text = text.split("\n%changelog")[0]
    lines = [ln for ln in text.split("\n") if ln.strip()
             and (not ln.lstrip().startswith("#") or ln.lstrip().startswith("#!"))]
    text = "\n".join(lines)
    for name in re.findall(r"^%global (\w+) %\{nil\}\s*$", text, re.M):
        if f"%{{{name}}}" in text:
            text = re.sub(rf"^%global {name} %\{{nil\}}\s*\n?", "", text, flags=re.M).replace(f"%{{{name}}}", "")
    return re.sub(r"^(BuildRequires:\s*(?:rust|cargo))\s*>=\s*\S+", r"\1", text, flags=re.M)


def recipe(ref, pkgdir, spec):
    """{file: content} of what COPR builds from pkgdir at ref: the spec,
    normalised, and every local Source/Patch it names (their object ids). A name
    that holds a macro beyond %{name} cannot be resolved: then every file of
    pkgdir counts."""
    text = git("show", f"{ref}:{spec}")
    out = {os.path.basename(spec): norm_spec(text)}
    names = [v.strip() for v in re.findall(r"^(?:Source|Patch)\d*:(.*)$", norm_spec(text), re.M)]
    local = [v.replace("%{name}", os.path.basename(pkgdir)) for v in names if "://" not in v and "%{url}" not in v]
    if any("%" in v for v in local):
        local = [p[len(pkgdir) + 1:] for p in git("ls-tree", "-r", "--name-only", ref, f"{pkgdir}/").split("\n")
                 if p != spec]
    for name in local:
        r = subprocess.run(["git", "rev-parse", "--verify", "-q", f"{ref}:{pkgdir}/{name}"],
                           capture_output=True, text=True)
        out[name] = r.stdout.strip() or None
    return out


def unbuilt(branch, pkgdir, spec):
    """Files of the recipe that differ between the trigger branch and main."""
    built, main = recipe(f"origin/{branch}", pkgdir, spec), recipe(REF, pkgdir, spec)
    return sorted(n for n in set(built) | set(main) if built.get(n) != main.get(n))


def active_fedora():
    """{'44', '45', 'rawhide', ...}: the Fedora releases Packit's fedora-all
    means (Bodhi's current and pending ones, and rawhide)."""
    for attempt in (1, 2, 3):
        try:
            with urllib.request.urlopen(BODHI, timeout=60) as r:
                releases = json.load(r)["releases"]
            break
        except (OSError, ValueError, KeyError):
            if attempt == 3:
                raise
            time.sleep(10 * attempt)
    got = {x["version"] for x in releases if x.get("id_prefix") == "FEDORA" and x.get("version", "").isdigit()}
    if not got:
        raise ValueError("Bodhi lists no current Fedora release")
    return got | {"rawhide"}


def expected_chroots(targets, chroots, fedora):
    """The project's chroots the job's targets name. Raises on a target of a
    form this does not know: an unread target is not a covered one."""
    out = set()
    for target in targets:
        # rhel+epel is only ever named with a release; epel-all covers it too.
        m = re.fullmatch(r"(fedora|epel|rhel\+epel(?!-all))-(all|\d+)-(x86_64|aarch64)", target)
        if not m:
            raise ValueError(f"cannot read the packit target {target!r}")
        dist, rel, arch = m.groups()
        prefix = "(?:epel|rhel\\+epel)" if dist == "epel" and rel == "all" else re.escape(dist)
        for c in chroots:
            got = re.fullmatch(rf"{prefix}-(\d+|rawhide)-{arch}", c)
            if got and rel in ("all", got[1]) and (dist != "fedora" or got[1] in fedora):
                out.add(c)
    return out


@functools.lru_cache(maxsize=None)
def coverage_facts():
    """(project chroots, active Fedora releases, {package: {chroot: entry}}),
    read once per run, and only if some package gets that far."""
    query = f"ownername={OWNER}&projectname={PROJECT}"
    chroots = sorted(copr(f"project?{query}")["chroot_repos"])
    built = {p["name"]: p["chroots"] for p in copr(f"monitor?{query}")["packages"]}
    return chroots, active_fedora(), built


def lacking(want, expected, built):
    """The expected chroots that do not have want. A build in flight there
    counts as on its way."""
    out = []
    for c in sorted(expected):
        e = built.get(c) or {}
        if e.get("state") in IN_FLIGHT:
            continue
        if e.get("state") not in ("succeeded", "forked") or e.get("pkg_version") != want:
            out.append(c)
    return out


def uncovered(name, want, targets):
    chroots, fedora, built = coverage_facts()
    expected = expected_chroots(targets, chroots, fedora)
    if not expected:
        raise ValueError(f"targets {targets} name none of the project's chroots")
    return lacking(want, expected, built.get(name) or {})


def version_before(spec, tmp, when):
    """version-release of spec on REF as it was at `when`, None if REF had no such spec then."""
    old = git("rev-list", "-1", f"--before=@{when}", REF)
    if not old or not git("ls-tree", old, "--", spec):
        return None
    return spec_nevra(spec, tmp, old)[1]


def judge(pkg, branch, pkgdir, spec, targets, tmp, now):
    """-> (state, detail, main's version-release). Never raises for an expected condition."""
    name, want = spec_nevra(spec, tmp)
    changed = int(git("log", "-1", "--format=%ct", REF, "--", pkgdir))

    latest = copr(f"package?ownername={OWNER}&projectname={PROJECT}&packagename={name}"
                  "&with_latest_succeeded_build=True")
    ok_build = (latest.get("builds") or {}).get("latest_succeeded") or {}
    have = (ok_build.get("source_package") or {}).get("version")
    builds = copr(f"build/list?ownername={OWNER}&projectname={PROJECT}&packagename={name}"
                  "&limit=50&order=id&order_type=DESC")["items"]

    if have == want:
        drift = unbuilt(branch, pkgdir, spec)
        missing = [] if drift else uncovered(name, want, targets)
        if missing:
            said = (f"COPR has {want} (#{ok_build['id']}) but not in {', '.join(missing)}, and the same "
                    "version-release is not built twice")
            if now - changed < GRACE:
                return "fresh", f"{said}; main changed {(now - changed) // 60} min ago", want
            return "ERROR", f"{said}; bump the Release (scripts/build-tool.sh)", want
        if not drift:
            return "ok", f"copr {have} (#{ok_build['id']})", want
        said = (f"main's recipe differs ({', '.join(drift)}) from what {branch} built as {want} "
                f"(#{ok_build['id']}): a change without a new version-release is never built")
        if now - changed < GRACE:
            return "fresh", f"{said}; main changed {(now - changed) // 60} min ago", want
        return "ERROR", f"{said}; bump the Release (scripts/build-tool.sh)", want
    if have and vr_cmp(have, want) > 0:
        return "ERROR", f"COPR's latest success {have} (#{ok_build['id']}) is NEWER than main's {want}", want

    state, detail, _ = behind(pkg, branch, pkgdir, tmp, now, want, have, builds, changed)
    old = version_before(spec, tmp, now - LAG)
    # (old newer than want: main went back to an earlier version)
    if old and vr_cmp(old, want) <= 0 and (not have or vr_cmp(have, old) < 0):
        detail = (f"COPR has {have or 'nothing'}, but main has had {old} for more than {LAG // 3600} h "
                  f"(now {want}); {detail}")
        # heal and held go on as they would (push, start the watcher), red
        state = {"heal": "reheal", "held": "held-late"}.get(state, "reheal" if state == "reheal" else "ERROR")
    return state, detail, want


def behind(pkg, branch, pkgdir, tmp, now, want, have, builds, changed):
    """judge() for a COPR that has an older version than main, or none."""
    running = [b for b in builds if b["state"] in IN_FLIGHT]
    if running:
        return "running", f"#{running[0]['id']} is {running[0]['state']} (copr has {have or 'nothing'})", want

    # Every build that is, or may be, an attempt at main's NEVRA. A build whose
    # SRPM never got made carries no version at all -- count it if it came after
    # the change on main.
    tried = [b for b in builds
             if (b.get("source_package") or {}).get("version") == want
             or (not (b.get("source_package") or {}).get("version") and b["submitted_on"] >= changed)]
    if tried:
        b = tried[0]
        return "ERROR", (f"COPR build #{b['id']} of {want} ended '{b['state']}' -- {BUILD_URL}{b['id']}/ "
                         "(not re-pushed: the same NEVRA must not be built twice)"), want

    if now - changed < GRACE:
        return "fresh", f"main changed {(now - changed) // 60} min ago, copr has {have or 'nothing'}", want

    # The trigger branch already carries this tree: someone pushed it (a watcher
    # late, a human, or we ourselves on an earlier run). Recently -> wait for
    # Packit, never push twice. It was OUR re-push and it produced nothing ->
    # red; pushed again only once it is RETRY_AFTER old, never every run.
    tip_time, tip_subject = git("log", "-1", "--format=%ct%n%s", f"origin/{branch}").split("\n", 1)
    tip_age = now - int(tip_time)
    if git("rev-parse", f"origin/{branch}:{pkgdir}") == git("rev-parse", f"{REF}:{pkgdir}"):
        if tip_age < GRACE:
            return "fresh", f"{branch} got this tree {tip_age // 60} min ago, waiting for Packit", want
        if tip_subject.startswith(HEAL_SUBJECT):
            lost = (f"{branch} was re-pushed for {want} at "
                    f"{time.strftime('%Y-%m-%d %H:%M UTC', time.gmtime(int(tip_time)))} "
                    "and Packit never submitted a COPR build")
            if tip_age < RETRY_AFTER:
                return "ERROR", f"{lost}; pushed again once that is {RETRY_AFTER // 3600} h old", want
            return gate(pkg, "reheal", lost, want, tmp, now - changed)
    return gate(pkg, "heal", f"COPR never got {want} (has {have or 'nothing'}); "
                f"main changed {(now - changed) // 3600} h ago", want, tmp, now - changed)


def gate(pkg, state, detail, want, tmp, age):
    """A push is due. For mpf, first: would its build fetch the zips main pins?

    age: seconds since main last changed the package.
    """
    if pkg != MPF:
        return state, detail, want
    rc, said = mpf_fetchable(tmp)
    if rc == FETCHABLE:
        return state, detail, want
    if rc == MPF_MOVED:
        if age >= RETRY_AFTER:
            return "ERROR", (f"{detail}; not pushed: {said} Main has not followed MPF for {age // 3600} h: "
                             f"{MPF_WATCHER} is not taking MPF's builds"), want
        return "held", f"{detail}; not pushed: {said}", want
    return "ERROR", (f"{detail}; not pushed, what its build would fetch cannot be told "
                     f"(mpf-pins.py fetchable exit {rc}): {said}"), want


def mpf_fetchable(tmp):
    """-> (exit code, words) of scripts/mpf-pins.py fetchable, run on REF's files.

    REF's, never the working tree's: a CI checkout can sit before a watcher's
    bump, and status.sh runs this from a clone that may lag behind as well. So
    the script and the recipes it reads come out of REF into a scratch folder.
    """
    dest = tempfile.mkdtemp(dir=tmp)
    tar = subprocess.run(["git", "archive", "--format=tar", REF, "--", *MPF_FILES],
                         check=True, capture_output=True).stdout
    with tarfile.open(fileobj=io.BytesIO(tar)) as t:
        t.extractall(dest, filter="data")
    r = subprocess.run([sys.executable, os.path.join(dest, "scripts", "mpf-pins.py"), "fetchable"],
                       capture_output=True, text=True, timeout=600)
    return r.returncode, " ".join((r.stdout + r.stderr).replace("::error::", "").split())


def start_watcher():
    """Start watch-mpf-rolling on main (workflow_dispatch); True once GitHub took it."""
    token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    if not token:
        print(f"no GH_TOKEN: {MPF_WATCHER} cannot be started", file=sys.stderr)
        return False
    req = urllib.request.Request(
        f"https://api.github.com/repos/{GH_REPO}/actions/workflows/{MPF_WATCHER}/dispatches",
        data=json.dumps({"ref": "main"}).encode(), method="POST",
        headers={"Accept": "application/vnd.github+json", "Authorization": f"Bearer {token}",
                 "User-Agent": "packaging-media-preservation-copr-reconcile"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return 200 <= r.status < 300
    except OSError as e:  # HTTPError and URLError are OSErrors
        print(f"starting {MPF_WATCHER}: {e}", file=sys.stderr)
        return False


def act(state, detail, branch, heal_mode, push, wake):
    """judge()'s verdict -> (state, detail) this run reports. push() / wake() run at most once.

    A reheal stays red even when its push went through: the push before it
    produced nothing, and only a build on COPR ends that finding. A held mpf
    stays green once its watcher started: the watcher's bump is the new trigger.
    """
    if state == "held-late":
        if heal_mode and not wake():
            return "ERROR", f"{detail} -> starting {MPF_WATCHER} FAILED"
        return "ERROR", detail + (f" -> {MPF_WATCHER} started to take MPF's new build" if heal_mode else "")
    if state == "held":
        if not heal_mode:
            return state, detail
        if not wake():
            return "ERROR", f"{detail} -> starting {MPF_WATCHER} FAILED"
        return state, f"{detail} -> {MPF_WATCHER} started to take MPF's new build"
    if state not in ("heal", "reheal"):
        return state, detail
    again = state == "reheal"
    if not heal_mode:
        return ("ERROR", f"{detail}; due to be pushed again (report only)") if again else ("would-heal", detail)
    if not push():
        return "ERROR", f"{detail} -> re-push of {branch} FAILED"
    if again:
        return "ERROR", f"{detail} -> {branch} pushed again"
    return "healed", f"{detail} -> {branch} re-pushed"


def heal(pkg, branch, want):
    """Recreate the trigger branch as main's tree + its own README, force-push it."""
    readme = git("show", f"origin/{branch}:README.md")
    start = git("rev-parse", "HEAD")
    git("checkout", "-q", "-B", "reconcile-tmp", REF)
    try:
        with open("README.md", "w") as f:
            f.write(readme + "\n")
        git("add", "README.md")
        git("-c", "user.name=copr-reconcile", "-c", "user.email=actions@github.com",
            "commit", "-q", "-m", f"{HEAL_SUBJECT} {pkg} {want} -- COPR never got this version")
        return subprocess.run(["bash", "scripts/push-retry.sh", "-f", "origin",
                               f"reconcile-tmp:{branch}"]).returncode == 0
    finally:
        git("checkout", "-q", start)
        git("branch", "-D", "reconcile-tmp")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--heal", action="store_true", help="re-push trigger branches that COPR never built")
    args = ap.parse_args()

    # The clone this script lives in, not the caller's CWD: status.sh runs it
    # from anywhere, and from outside a clone this failed before measuring.
    root = git("-C", os.path.dirname(os.path.abspath(__file__)), "rev-parse", "--show-toplevel")
    os.chdir(root)
    # Tracked changes only: heal() checks out other trees, which untracked files
    # do not get in the way of (and CI leaves some, e.g. a __pycache__).
    if args.heal and git("status", "--porcelain", "--untracked-files=no"):
        sys.exit("tracked files are modified -- --heal checks out other trees, refusing")
    git("fetch", "-q", "--prune", "origin")

    now = int(time.time())
    tally = {}
    with tempfile.TemporaryDirectory() as tmp:
        for pkg, branch, pkgdir, spec, targets in jobs(root):
            try:
                state, detail, want = judge(pkg, branch, pkgdir, spec, targets, tmp, now)
            except Exception as e:  # any failure to measure is a finding, not a pass
                state, detail = "ERROR", f"could not measure: {type(e).__name__}: {e}"
            state, detail = act(state, detail, branch, args.heal, functools.partial(heal, pkg, branch, want),
                                start_watcher)
            tally[state] = tally.get(state, 0) + 1
            if state == "ERROR" and os.environ.get("GITHUB_ACTIONS"):
                print(f"::error::{pkg}: {detail}")
            print(f"{state:<11} {pkg:<15} {detail}")
    # The last line says an answer came (status.sh reads it: a crash exits 1
    # just like a finding).
    print("summary     " + " · ".join(f"{v}x {k}" for k, v in sorted(tally.items())))
    sys.exit(1 if tally.get("ERROR") else 0)


if __name__ == "__main__":
    main()

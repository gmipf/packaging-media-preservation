#!/usr/bin/env python3
"""Decision tests for copr-reconcile.py -- run before every reconcile in CI.

Every state judge() can return, with COPR and git replaced by fixtures (judge()
itself is the code under test, unmodified), plus heal() for real against a
throwaway bare repository. copr-reconcile.yml runs this first: a reconciler
whose own decisions are broken must not push anything.

Each case was seen to fail against a deliberately broken copy of the script
(2026-10-13: dropping the young-trigger wait, counting SRPM-less failures from
before the change, GRACE = 0 -> 2, 1 and 3 cases red; 2026-11-17, reheal: RETRY_AFTER = 0, a
RETRY_AFTER that never comes, a reheal that turns green after its push -> 2, 1
and 1 cases red), so it can go red.
"""
import importlib.util
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile

# No scripts/__pycache__: copr-reconcile.yml runs this right before --heal, and
# a stray file there once made the working tree look dirty to it.
sys.dont_write_bytecode = True
HERE = pathlib.Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("rec", os.environ.get("REC", HERE / "copr-reconcile.py"))
rec = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rec)

NOW = 2_000_000_000
H = 3600
WANT = "1.2-3"


def build(i, state, version, submitted):
    return {"id": i, "state": state, "submitted_on": submitted, "source_package": {"version": version}}


ASKED = []  # one entry per mpf_fetchable() call of the last judge()


def judge(*, pkg="pkg", fetchable=None, have=None, builds=(), changed=NOW - 5 * H, tip_age=10 * H,
          tip_subject="trigger: pkg", same_tree=False, drift=(), missing=(), old=None):
    """fetchable: what mpf-pins.py fetchable answers (exit, words); None = it must not be asked."""
    def fake_fetchable(tmp):
        ASKED.append(tmp)
        return fetchable if fetchable is not None else (99, "asked although no push was due")

    def fake_copr(path):
        if path.startswith("package?"):
            last = {"id": 99, "source_package": {"version": have}} if have else None
            return {"builds": {"latest_succeeded": last}}
        if path.startswith("build/list?"):
            return {"items": list(builds)}
        raise AssertionError(path)

    def fake_git(*a):
        if a[0] == "rev-list":
            return "OLDREF" if old else ""
        if a[0] == "ls-tree":
            return "blob"
        if a[:3] == ("log", "-1", "--format=%ct"):
            return str(changed)
        if a[:3] == ("log", "-1", "--format=%ct%n%s"):
            return f"{NOW - tip_age}\n{tip_subject}"
        if a[0] == "rev-parse":
            return "TREE-MAIN" if a[1].startswith(rec.REF) or same_tree else "TREE-OLD"
        raise AssertionError(a)

    saved = rec.copr, rec.git, rec.spec_nevra, rec.mpf_fetchable, rec.unbuilt, rec.uncovered
    rec.copr, rec.git = fake_copr, fake_git
    rec.spec_nevra = lambda s, t, ref=None: (pkg, old if ref else WANT)
    rec.mpf_fetchable = fake_fetchable
    rec.unbuilt = lambda *a: list(drift)
    rec.uncovered = lambda *a: list(missing)
    ASKED.clear()
    try:
        return rec.judge(pkg, f"build-{pkg}", f"fedora/{pkg}", f"fedora/{pkg}/{pkg}.spec", [], "/nonexistent", NOW)
    finally:
        rec.copr, rec.git, rec.spec_nevra, rec.mpf_fetchable, rec.unbuilt, rec.uncovered = saved


CASES = [
    ("copr has main's NEVRA", dict(have=WANT), "ok"),
    ("copr has main's NEVRA, but not main's recipe", dict(have=WANT, drift=["pkg.spec"]), "ERROR"),
    ("... and main changed 10 min ago", dict(have=WANT, drift=["pkg.spec"], changed=NOW - 600), "fresh"),
    ("copr has main's NEVRA, but not in every chroot", dict(have=WANT, missing=["epel-11-x86_64"]), "ERROR"),
    ("... and main changed 10 min ago", dict(have=WANT, missing=["epel-11-x86_64"], changed=NOW - 600), "fresh"),
    ("copr ahead of main (release)", dict(have="1.2-4"), "ERROR"),
    ("copr ahead of main (version)", dict(have="1.3-1"), "ERROR"),
    ("a build is running", dict(have="1.2-2", builds=[build(5, "running", None, NOW - 60)]), "running"),
    ("a build is pending", dict(have="1.2-2", builds=[build(5, "pending", None, NOW - 60)]), "running"),
    ("a build of main's NEVRA failed", dict(have="1.2-2", builds=[build(5, "failed", WANT, NOW - 2 * H)]), "ERROR"),
    ("a build of main's NEVRA was cancelled",
     dict(have="1.2-2", builds=[build(5, "canceled", WANT, NOW - 2 * H)]), "ERROR"),
    ("SRPM-less failure after the change", dict(have="1.2-2", builds=[build(5, "failed", None, NOW - 2 * H)]), "ERROR"),
    ("SRPM-less failure before the change is not ours",
     dict(have="1.2-2", builds=[build(5, "failed", None, NOW - 9 * H)]), "heal"),
    ("failure of an older NEVRA is not ours",
     dict(have="1.2-2", builds=[build(5, "failed", "1.2-1", NOW - 2 * H)]), "heal"),
    ("main changed 10 min ago", dict(have="1.2-2", changed=NOW - 600), "fresh"),
    ("lost trigger", dict(have="1.2-2"), "heal"),
    ("lost trigger of a brand-new package", dict(have=None), "heal"),
    ("trigger got this tree 10 min ago", dict(have="1.2-2", same_tree=True, tip_age=600), "fresh"),
    ("our own re-push 10 min ago", dict(have="1.2-2", same_tree=True, tip_age=600, tip_subject="reconcile: pkg"), "fresh"),
    ("our own re-push 10 h ago, still no build", dict(have="1.2-2", same_tree=True, tip_subject="reconcile: pkg"), "ERROR"),
    ("our own re-push 23 h ago, still no build",
     dict(have="1.2-2", same_tree=True, tip_age=23 * H, tip_subject="reconcile: pkg"), "ERROR"),
    ("our own re-push 25 h ago, still no build (Packit outage)",
     dict(have="1.2-2", same_tree=True, tip_age=25 * H, tip_subject="reconcile: pkg"), "reheal"),
    ("watcher push 25 h ago, Packit dropped it", dict(have="1.2-2", same_tree=True, tip_age=25 * H), "heal"),
    ("watcher push long ago, Packit dropped it", dict(have="1.2-2", same_tree=True), "heal"),
    ("our re-push was of an older tree", dict(have="1.2-2", tip_subject="reconcile: pkg"), "heal"),
    # mpf: a push is made only while MPF's release still carries main's pinned zips.
    ("mpf: lost trigger, MPF still carries the pinned zips",
     dict(pkg="mpf", have="1.2-2", fetchable=(0, "carries")), "heal"),
    ("mpf: lost trigger, MPF moved on", dict(pkg="mpf", have="1.2-2", fetchable=(10, "moved")), "held"),
    ("mpf: lost trigger, MPF moved on, main 23 h old",
     dict(pkg="mpf", have="1.2-2", changed=NOW - 23 * H, fetchable=(10, "moved")), "held"),
    ("mpf: lost trigger, MPF moved on, main 25 h old: the watcher is not following",
     dict(pkg="mpf", have="1.2-2", changed=NOW - 25 * H, fetchable=(10, "moved")), "ERROR"),
    ("mpf: lost trigger, GitHub unreadable", dict(pkg="mpf", have="1.2-2", fetchable=(1, "down")), "ERROR"),
    ("mpf: lost trigger, fetchable answered nothing known",
     dict(pkg="mpf", have="1.2-2", fetchable=(2, "usage")), "ERROR"),
    ("mpf: reheal due, MPF still carries the pinned zips",
     dict(pkg="mpf", have="1.2-2", same_tree=True, tip_age=25 * H, tip_subject="reconcile: mpf",
          fetchable=(0, "carries")), "reheal"),
    ("mpf: reheal due, MPF moved on",
     dict(pkg="mpf", have="1.2-2", same_tree=True, tip_age=25 * H, tip_subject="reconcile: mpf",
          fetchable=(10, "moved")), "held"),
    ("any other package is never held", dict(have="1.2-2", fetchable=(10, "moved")), "heal"),
    # COPR may not lag what main had LAG ago, however new each state looks.
    ("behind a version main had 48 h ago, but fresh", dict(have="1.2-1", old="1.2-2", changed=NOW - 600), "ERROR"),
    ("... a build running", dict(have="1.2-1", old="1.2-2", builds=[build(5, "running", None, NOW - 60)]), "ERROR"),
    ("... a build pending for weeks", dict(have="1.2-2", old=WANT, builds=[build(5, "pending", None, NOW - 60)]),
     "ERROR"),
    ("... a lost trigger: push, stay red", dict(have="1.2-1", old="1.2-2"), "reheal"),
    ("... mpf held: start the watcher, stay red",
     dict(pkg="mpf", have="1.2-1", old="1.2-2", fetchable=(10, "moved")), "held-late"),
    ("... a new package never built", dict(have=None, old=WANT, changed=NOW - 600), "ERROR"),
    ("COPR has the version main had 48 h ago", dict(have="1.2-2", old="1.2-2", changed=NOW - 600), "fresh"),
    ("main went back to an earlier version", dict(have="1.2-2", old="1.2-4"), "heal"),
    ("copr has main's NEVRA, main had it long ago", dict(have=WANT, old=WANT), "ok"),
]

# (name, judge kwargs, expected state, how often mpf-pins.py fetchable is asked):
# it costs GitHub reads, so only when a push is actually due.
ASK_CASES = [
    ("mpf: lost trigger asks once", dict(pkg="mpf", have="1.2-2", fetchable=(0, "carries")), "heal", 1),
    ("mpf: copr has main's NEVRA, not asked", dict(pkg="mpf", have=WANT), "ok", 0),
    ("mpf: main changed 10 min ago, not asked", dict(pkg="mpf", have="1.2-2", changed=NOW - 600), "fresh", 0),
    ("mpf: a build is running, not asked",
     dict(pkg="mpf", have="1.2-2", builds=[build(5, "running", None, NOW - 60)]), "running", 0),
    ("mpf: main's NEVRA failed, not asked",
     dict(pkg="mpf", have="1.2-2", builds=[build(5, "failed", WANT, NOW - 2 * H)]), "ERROR", 0),
    ("mpf: our re-push 10 h ago, not asked",
     dict(pkg="mpf", have="1.2-2", same_tree=True, tip_subject="reconcile: mpf"), "ERROR", 0),
    ("other package: lost trigger, not asked", dict(have="1.2-2"), "heal", 0),
]


def act_checks():
    """act(): what a verdict turns into, and whether it pushed or started the watcher."""
    def run(state, heal_mode, push_ok=True, wake_ok=True):
        pushes, wakes = [], []

        def push():
            pushes.append(1)
            return push_ok

        def wake():
            wakes.append(1)
            return wake_ok
        got, _ = rec.act(state, "d", "build-pkg", heal_mode, push, wake)
        return got, len(pushes), len(wakes)

    return {
        "heal pushes and goes green": run("heal", True) == ("healed", 1, 0),
        "reheal pushes and STAYS red": run("reheal", True) == ("ERROR", 1, 0),
        "failed push is red": run("heal", True, push_ok=False) == ("ERROR", 1, 0),
        "failed push again is red": run("reheal", True, push_ok=False) == ("ERROR", 1, 0),
        "report only: heal does not push": run("heal", False) == ("would-heal", 0, 0),
        "report only: reheal is red, does not push": run("reheal", False) == ("ERROR", 0, 0),
        "held starts the watcher, pushes nothing, stays green": run("held", True) == ("held", 0, 1),
        "held: a watcher that did not start is red": run("held", True, wake_ok=False) == ("ERROR", 0, 1),
        "report only: held starts nothing": run("held", False) == ("held", 0, 0),
        "held-late starts the watcher and is red": run("held-late", True) == ("ERROR", 0, 1),
        "held-late, report only: red, starts nothing": run("held-late", False) == ("ERROR", 0, 0),
        "other states pass through, never push or start": all(
            run(s, True) == (s, 0, 0) for s in ("ok", "fresh", "running", "ERROR")),
    }


FETCHABLE_STUB = """\
import pathlib, sys
root = pathlib.Path(__file__).resolve().parent.parent
read = ("fedora/mpf/.rolling-sha", "fedora/mpf/mpf.spec", "opensuse/mpf/mpf.spec", "ubuntu/mpf/debian/rules")
print(" ".join((root / p).read_text().strip() for p in read), *sys.argv[1:])
print("::error::said   on stderr", file=sys.stderr)
sys.exit({rc})
"""


def fetchable_checks(w):
    """mpf_fetchable() for real: it must run REF's script on REF's recipes, never the working tree's."""
    def sh(*a, cwd=None):
        return subprocess.run(a, cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()

    work = w / "work"
    sh("git", "init", "-q", "--bare", "-b", "main", str(w / "remote.git"))
    sh("git", "clone", "-q", str(w / "remote.git"), str(work))

    def g(*a):
        return sh("git", "-c", "user.name=t", "-c", "user.email=t@t", *a, cwd=work)

    def tree(tag, rc):
        files = {"scripts/mpf-pins.py": FETCHABLE_STUB.format(rc=rc), "fedora/mpf/.rolling-sha": f"{tag}-sha",
                 "fedora/mpf/mpf.spec": f"{tag}-fedora", "opensuse/mpf/mpf.spec": f"{tag}-opensuse",
                 "ubuntu/mpf/debian/rules": f"{tag}-rules"}
        for rel, text in files.items():
            (work / rel).parent.mkdir(parents=True, exist_ok=True)
            (work / rel).write_text(text + "\n")

    tree("main", 10)
    g("add", "-A")
    g("commit", "-q", "-m", "main")
    g("push", "-q", "origin", "main")
    g("fetch", "-q", "origin")
    # The clone moves on without pushing, then is edited without committing:
    # neither may be what the check reads.
    tree("local", 0)
    g("commit", "-q", "-am", "local, not pushed")
    tree("dirty", 0)
    cwd = os.getcwd()
    os.chdir(work)
    try:
        rc, said = rec.mpf_fetchable(str(w))
    finally:
        os.chdir(cwd)
    return {
        "exit code of REF's script": rc == 10,
        "REF's recipes, all four": said.startswith("main-sha main-fedora main-opensuse main-rules fetchable"),
        "stderr kept, ::error:: and runs of blanks dropped": said.endswith("said on stderr"),
        "working tree untouched": (work / "fedora/mpf/.rolling-sha").read_text() == "dirty-sha\n",
    }


SPEC = """\
%global rev %{nil}
%global debug_package %{nil}
# a comment
Name: pkg
Version: 1
BuildRequires:  rust >= 1.92
BuildRequires:  gcc
Source0: https://example.invalid/pkg-%{version}%{rev}.tar.gz
Source1: build.sh
Patch0: fix.patch
%install
./build.sh
%changelog
* old entry
"""


def recipe_checks(w):
    """unbuilt() for real: the trigger branch against main in a throwaway repo."""
    def sh(*a, cwd=None):
        return subprocess.run(a, cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()

    work = w / "work"
    sh("git", "init", "-q", "--bare", "-b", "main", str(w / "remote.git"))
    sh("git", "clone", "-q", str(w / "remote.git"), str(work))

    def g(*a):
        return sh("git", "-c", "user.name=t", "-c", "user.email=t@t", *a, cwd=work)

    pkg = work / "fedora/pkg"
    pkg.mkdir(parents=True)
    base = {"pkg.spec": SPEC, "build.sh": "cc\n", "fix.patch": "--- a\n", ".marker": "1\n"}

    def commit(files, ref):
        for name, text in files.items():
            (pkg / name).write_text(text)
        g("add", "-A")
        g("commit", "-q", "--allow-empty", "-m", "x")
        g("push", "-qf", "origin", f"HEAD:{ref}")

    commit(base, "build-pkg")
    commit(base, "main")

    def differs(files):
        commit({**base, **files}, "main")
        g("fetch", "-q", "origin")
        cwd = os.getcwd()
        os.chdir(work)
        try:
            return rec.unbuilt("build-pkg", "fedora/pkg", "fedora/pkg/pkg.spec")
        finally:
            os.chdir(cwd)

    def spec_with(old, new):
        assert old in SPEC, old
        return {"pkg.spec": SPEC.replace(old, new)}

    return {
        "same recipe": differs({}) == [],
        "comment, blank line, changelog": differs(spec_with("# a comment", "# another\n\n#  more")) == []
        and differs(spec_with("* old entry", "* new entry")) == [],
        "a raised rust floor": differs(spec_with("rust >= 1.92", "rust >= 1.93")) == [],
        "an empty macro that the spec uses": differs(
            {"pkg.spec": SPEC.replace("%global rev %{nil}\n", "").replace("%{rev}", "")}) == [],
        "a marker the spec does not name": differs({".marker": "2\n"}) == [],
        "%install": differs(spec_with("./build.sh", "./build.sh --fast")) == ["pkg.spec"],
        "another BuildRequires floor": differs(spec_with("BuildRequires:  gcc", "BuildRequires:  gcc >= 9")) == ["pkg.spec"],
        "a new BuildRequires": differs(spec_with("BuildRequires:  gcc", "BuildRequires:  gcc\nBuildRequires: zlib")) == ["pkg.spec"],
        "a Source file": differs({"build.sh": "cc -O2\n"}) == ["build.sh"],
        "a Patch": differs({"fix.patch": "--- b\n"}) == ["fix.patch"],
        "a #! line in a heredoc": differs(spec_with("./build.sh", "#!/bin/dash\n./build.sh")) == ["pkg.spec"],
        "an unused empty macro (debug_package) stays": differs(
            spec_with("%global debug_package %{nil}\n", "")) == ["pkg.spec"],
    }


def chroot_checks():
    """expected_chroots() and lacking(): pure."""
    chroots = ["fedora-43-x86_64", "fedora-44-x86_64", "fedora-44-aarch64", "fedora-rawhide-x86_64",
               "epel-8-x86_64", "epel-10-x86_64", "epel-11-x86_64", "rhel+epel-10-x86_64", "epel-10-aarch64"]
    fedora = {"44", "rawhide"}

    def got(*targets):
        return sorted(rec.expected_chroots(list(targets), chroots, fedora))

    built = {"fedora-44-x86_64": {"state": "succeeded", "pkg_version": WANT},
             "fedora-rawhide-x86_64": {"state": "forked", "pkg_version": WANT},
             "epel-8-x86_64": {"state": "succeeded", "pkg_version": "1.1-1"},
             "epel-10-x86_64": {"state": "running", "pkg_version": None},
             "epel-11-x86_64": {"state": "failed", "pkg_version": WANT}}
    def readable(target):
        try:
            rec.expected_chroots([target], chroots, fedora)
        except ValueError:
            return False
        return True

    # The script reads .packit.yaml only on a schedule: a target form it cannot
    # read would be red there, hours after the push that wrote it (25.12.2026).
    unreadable = sorted({t for job in rec.jobs(HERE.parent) for t in job[4] if not readable(t)})
    return {
        "every target in .packit.yaml can be read": unreadable == [],
        "rhel+epel-10 named: that one, not epel-10": readable("rhel+epel-10-x86_64")
        and got("rhel+epel-10-x86_64") == ["rhel+epel-10-x86_64"],
        "there is no rhel+epel-all alias": not readable("rhel+epel-all-x86_64"),
        "fedora-all: no end-of-life release, one arch": got("fedora-all-x86_64")
        == ["fedora-44-x86_64", "fedora-rawhide-x86_64"],
        "epel-all: every EPEL, rhel+epel too": got("epel-all-x86_64")
        == ["epel-10-x86_64", "epel-11-x86_64", "epel-8-x86_64", "rhel+epel-10-x86_64"],
        "epel-10: that one, not rhel+epel": got("epel-10-x86_64") == ["epel-10-x86_64"],
        "an unknown target form is refused": not readable("fedora-stable"),
        "lacking: old version, failed, never built; not the one in flight": rec.lacking(
            WANT, {"fedora-44-x86_64", "fedora-rawhide-x86_64", "epel-8-x86_64", "epel-10-x86_64",
                   "epel-11-x86_64", "rhel+epel-10-x86_64"}, built)
        == ["epel-11-x86_64", "epel-8-x86_64", "rhel+epel-10-x86_64"],
    }


def heal_checks(w):
    """heal() against a local bare remote: what lands on the trigger branch."""
    def sh(*a, cwd=None):
        return subprocess.run(a, cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()

    work = w / "work"
    sh("git", "init", "-q", "--bare", "-b", "main", str(w / "remote.git"))
    sh("git", "clone", "-q", str(w / "remote.git"), str(work))

    def g(*a):
        return sh("git", "-c", "user.name=t", "-c", "user.email=t@t", *a, cwd=work)

    (work / "scripts").mkdir()
    shutil.copy(HERE / "push-retry.sh", work / "scripts/push-retry.sh")
    (work / "fedora/pkg").mkdir(parents=True)
    (work / "fedora/pkg/pkg.spec").write_text("v1\n")
    (work / "README.md").write_text("main readme\n")
    g("add", "-A")
    g("commit", "-q", "-m", "v1")
    g("push", "-q", "origin", "main")
    (work / "README.md").write_text("# build-pkg landing page\n")
    g("commit", "-q", "-am", "trigger: pkg")
    g("push", "-q", "origin", "HEAD:build-pkg")
    g("reset", "-q", "--hard", "origin/main")
    (work / "fedora/pkg/pkg.spec").write_text("v2\n")
    g("commit", "-q", "-am", "bump to v2")
    g("push", "-q", "origin", "main")
    g("fetch", "-q", "origin")
    before = g("rev-parse", "HEAD")
    cwd = os.getcwd()
    os.chdir(work)
    try:
        pushed = rec.heal("pkg", "build-pkg", WANT)
    finally:
        os.chdir(cwd)
    g("fetch", "-q", "origin")
    return {
        "push succeeded": pushed,
        "back on the starting commit": g("rev-parse", "HEAD") == before,
        "temporary branch removed": "reconcile-tmp" not in g("branch", "--list"),
        "trigger carries main's spec": g("show", "origin/build-pkg:fedora/pkg/pkg.spec") == "v2",
        "trigger kept its own README": g("show", "origin/build-pkg:README.md") == "# build-pkg landing page",
        "subject marks our re-push": g("log", "-1", "--format=%s", "origin/build-pkg").startswith(rec.HEAL_SUBJECT),
        "main untouched": g("rev-parse", "origin/main") == before,
    }


def main():
    fails = total = 0
    for name, kw, expected in CASES:
        state, detail, _ = judge(**kw)
        total += 1
        fails += state != expected
        print(f"{'PASS' if state == expected else 'FAIL'}  {expected:<7} got {state:<7} {name}  [{detail}]")
    for name, kw, expected, asks in ASK_CASES:
        state, detail, _ = judge(**kw)
        ok = state == expected and len(ASKED) == asks
        total += 1
        fails += not ok
        print(f"{'PASS' if ok else 'FAIL'}  {expected:<7} got {state:<7} asked {len(ASKED)}x  {name}  [{detail}]")
    for name, ok in chroot_checks().items():
        total += 1
        fails += not ok
        print(f"{'PASS' if ok else 'FAIL'}  chroots: {name}")
    for name, ok in act_checks().items():
        total += 1
        fails += not ok
        print(f"{'PASS' if ok else 'FAIL'}  act(): {name}")
    with tempfile.TemporaryDirectory() as w:
        for name, ok in recipe_checks(pathlib.Path(w)).items():
            total += 1
            fails += not ok
            print(f"{'PASS' if ok else 'FAIL'}  unbuilt(): {name}")
    with tempfile.TemporaryDirectory() as w:
        for name, ok in heal_checks(pathlib.Path(w)).items():
            total += 1
            fails += not ok
            print(f"{'PASS' if ok else 'FAIL'}  heal(): {name}")
    with tempfile.TemporaryDirectory() as w:
        for name, ok in fetchable_checks(pathlib.Path(w)).items():
            total += 1
            fails += not ok
            print(f"{'PASS' if ok else 'FAIL'}  mpf_fetchable(): {name}")
    print(f"\n{total - fails}/{total} passed")
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()

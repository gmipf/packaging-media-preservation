#!/usr/bin/env python3
"""Decision tests for scripts/upstream-version.py, bump-pin.sh and the watchers'
version choice -- run by lint.sh and in CI (check-repo.yml).

Two things must never end green: an upstream version older than the one the
recipes ship, and a version named in a form the watcher does not read.

Part 1-3 run the script itself. Part 4 runs the workflows' own `run:` blocks,
unmodified, with `bash -e` in a scratch tree: gh and curl answer from fixtures,
git and the scripts a bump calls do nothing, so a case shows what the step
decided (exit status, its outputs, the marker or pin it wrote). Part 5 runs
bump-pin.sh in the same tree.

The releases are cut down from what the upstreams listed on 2026-12-23; the
markers come from those lists, never from the tree, which the watchers move.
"""
import base64
import datetime
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile

import yaml

sys.dont_write_bytecode = True
ROOT = pathlib.Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "upstream-version.py"

failures = 0
count = 0


def check(label, ok, detail=""):
    global failures, count
    count += 1
    failures += not ok
    print(f"{'ok  ' if ok else 'FAIL'} {label}" + ("" if ok else f": {detail}"))


def rel(tag, day, pre=False, draft=False):
    return {"tag_name": tag, "draft": draft, "prerelease": pre,
            "published_at": None if draft else f"{day}T12:00:00Z"}


LATER = "2026-12-23"
RELEASES = {
    "redumper": [rel("b785", "2026-12-22"), rel("b784", "2026-12-21"), rel("b783", "2026-12-20"),
                 rel("build_651", "2025-08-14"), rel("BUILD_2022.06.1", "2022-06-09", pre=True),
                 rel("BUILD", "2022-05-10", pre=True)],
    # (v6.0.1 and the two dates are made up: upstream has one stable 6 so far,
    # and LATER below has to be later than it)
    "aaru": [rel("v6.0.1", "2026-12-22"), rel("v6.0.0", "2026-12-21"),
             rel("v6.0.0-beta.4", "2026-12-03", pre=True), rel("v5.4.2", "2026-02-14"),
             rel("v5.4", "2025-08-14"), rel("v6.0.0-alpha9", "2022-12-23", pre=True),
             rel("v6.0.0.3215-alpha3", "2020-07-25", pre=True), rel("v2.2", "2014-08-28")],
    # (v3.0.1 is made up: upstream has one release with a v so far)
    "ps3dec": [rel("v3.0.1", "2026-10-06"), rel("v3.0.0", "2026-10-05"), rel("2.0.1", "2025-10-16"),
               rel("2.0.0", "2025-10-01"),
               rel("0.2.0", "2024-07-28"), rel("0.1.0", "2024-03-23")],
    "greaseweazle": [rel("v1.23", "2025-12-17"), rel("v1.22", "2025-03-10")],
    "redumper-gui": [rel("v1.2.1", "2026-12-02"), rel("v1.2.0", "2026-11-16")],
    "disc-xplorer": [rel("v2.2.7", "2026-12-22"), rel("v2.2.6", "2026-12-22"), rel("v2.2.5", "2026-12-21")],
}
# the next tag in upstream's own form
NEXT = {"redumper": "b786", "aaru": "v6.0.2", "ps3dec": "v3.0.2", "greaseweazle": "v1.23.1",
        "redumper-gui": "v1.2.2", "disc-xplorer": "v2.2.8"}
# forms the watcher does not read, as upstream might start to use them
ODD = {
    "redumper": ("v800", "b785.1", "b785a", "build_786", "786"),
    "aaru": ("v10.0.0", "v7.0.0", "v6.1", "v6.1.0-hotfix", "6.0.2"),
    "ps3dec": ("3.1.0", "v3.1", "ps3dec-3.1.0", "release-4"),
    "greaseweazle": ("1.24", "v1.23.0.1", "gw-1.24"),
    "redumper-gui": ("1.3.0", "v1.3", "v1.3.0-hotfix", "2027-01-05"),
    "disc-xplorer": ("v2.3", "2.3.0", "r300"),
}
# tags that name no version
CHANNELS = ("nightly", "latest", "continuous", "nightly-2026.12.23", "dev-20261223", "win7-tools")


# ------------------------------------------------------------- 1. release

def script(args, stdin="", env=None):
    r = subprocess.run([sys.executable, str(SCRIPT), *args], input=stdin, capture_output=True,
                       text=True, env=env, check=False)
    return r.returncode, r.stdout.strip(), r.stderr.strip()


def release(pkg, releases, marker):
    with tempfile.TemporaryDirectory() as t:
        m = pathlib.Path(t) / ".upstream-tag"
        if marker is not None:
            m.write_text(marker + "\n")
        return script(["release", pkg, str(m)], json.dumps(releases))


def takes(label, got, want):
    check(label, got[0] == 0 and got[1] == want, f"want {want}, got exit {got[0]} {got[1]} {got[2]}")


def refuses(label, got, says, rc=1):
    out = f"{got[1]} {got[2]}"
    check(label, got[0] == rc and says in out, f"want exit {rc} and {says!r}, got exit {got[0]} {out}")


def part1():
    for pkg, releases in RELEASES.items():
        top = releases[0]["tag_name"]
        new = NEXT[pkg]
        takes(f"{pkg}: today's releases", release(pkg, releases, top), top)
        takes(f"{pkg}: a newer release", release(pkg, [rel(new, LATER)] + releases, top), new)
        refuses(f"{pkg}: {top} withdrawn", release(pkg, releases[1:], top), "older than")
        refuses(f"{pkg}: {top} back to draft",
                release(pkg, [rel(top, LATER, draft=True)] + releases[1:], top), "older than")
        for tag in ODD[pkg]:
            refuses(f"{pkg}: new form {tag}", release(pkg, [rel(tag, LATER)] + releases, top),
                    f"released {tag} after")
        for tag in CHANNELS:
            takes(f"{pkg}: {tag} is no version", release(pkg, [rel(tag, LATER)] + releases, top), top)
        takes(f"{pkg}: a draft in a new form",
              release(pkg, [rel("99.0", LATER, draft=True)] + releases, top), top)
        refuses(f"{pkg}: no release in form", release(pkg, [rel("nightly", LATER)], top), "none of")
        refuses(f"{pkg}: marker in another form", release(pkg, releases, "none"), "cannot tell")
        rc, out, err = release(pkg, releases, None)
        check(f"{pkg}: marker missing", rc == 1 and not out, f"exit {rc} {out} {err}")

    for pkg in ("aaru", "ps3dec", "greaseweazle", "redumper-gui", "disc-xplorer"):
        releases = RELEASES[pkg]
        top = releases[0]["tag_name"]
        refuses(f"{pkg}: {top} marked a pre-release",
                release(pkg, [rel(top, LATER, pre=True)] + releases[1:], top), "older than")
        takes(f"{pkg}: a newer pre-release is not taken",
              release(pkg, [rel(NEXT[pkg], LATER, pre=True)] + releases, top), top)
    for pkg in ("aaru", "redumper", "ps3dec"):
        top = RELEASES[pkg][0]["tag_name"]
        takes(f"{pkg}: a pre-release in a new form",
              release(pkg, [rel("99.0-rc1", LATER, pre=True)] + RELEASES[pkg], top), top)
    # redumper has always taken a b<N> upstream marked a pre-release
    takes("redumper: a b<N> pre-release",
          release("redumper", [rel("b786", LATER, pre=True)] + RELEASES["redumper"], "b785"), "b786")

    a = RELEASES["aaru"]
    takes("aaru: a later 5.4 release is aaru5's business",
          release("aaru", [rel("v5.4.3", LATER)] + a, "v6.0.1"), "v6.0.1")
    takes("aaru: a 6.1 pre-release is not taken",
          release("aaru", [rel("v6.1.0-beta.1", LATER, pre=True)] + a, "v6.0.1"), "v6.0.1")
    takes("aaru: v6.10.0 above v6.9.0",
          release("aaru", [rel("v6.9.0", "2027-01-01"), rel("v6.10.0", "2027-01-02")], "v6.9.0"), "v6.10.0")
    # numbers, not text -- and the list's order says nothing about the version
    takes("disc-xplorer: v2.2.10 above v2.2.9",
          release("disc-xplorer", [rel("v2.2.9", "2026-12-24"), rel("v2.2.10", "2026-12-25")], "v2.2.9"), "v2.2.10")
    takes("greaseweazle: v1.100 above v1.99, a later v1.99.1 is no odd form",
          release("greaseweazle", [rel("v1.99.1", "2026-12-26"), rel("v1.100", "2026-12-25")], "v1.99"), "v1.100")
    takes("redumper: b1000 above b999",
          release("redumper", [rel("b999", "2026-12-24"), rel("b1000", "2026-12-25")], "b999"), "b1000")

    refuses("unknown package", script(["release", "nope", "/dev/null"], "[]"), "usage", rc=2)


# ------------------------------------------------------------- 2. bundle

def nix(redumper="b783", aaru="v5.4.2", dreamdump="0.6.2", extra=""):
    gh = "https://github.com"
    cb = "https://codeberg.org/MoriGM/dreamdump/releases/download"
    return f"""\
    DL_MAP["Aaru_linux-arm64"]="{gh}/aaru-dps/Aaru/releases/download/{aaru}/aaru_linux_arm64.tar.xz"
    #DL_MAP["Aaru_linux-armhf"]="{gh}/aaru-dps/Aaru/releases/download/{aaru}/aaru_linux_armhf.tar.xz"
    DL_MAP["Dreamdump_linux-arm64"]="{cb}/{dreamdump}/dreamdump-_linux_arm64"
    DL_MAP["Redumper_linux-arm64"]="{gh}/superg/redumper/releases/download/{redumper}/redumper-linux-arm64.zip"
{extra}"""


def part2():
    for name, want in (("redumper", "783"), ("aaru", "5.4.2"), ("dreamdump", "0.6.2")):
        takes(f"bundle {name}: today's lines", script(["bundle", name], nix()), want)
    old = ('    #DL_MAP["Redumper_linux-x86"]="https://github.com/superg/redumper/releases/download/'
           'build_1/redumper.zip"\n')
    takes("bundle: a commented line in an old form says nothing",
          script(["bundle", "redumper"], nix(extra=old)), "783")
    takes("bundle: the commented line is not the answer",
          script(["bundle", "redumper"], old.replace("build_1", "b1") + nix()), "783")
    for name, kw in (("redumper", "b783a"), ("redumper", "b784.1"), ("redumper", "v800"),
                     ("redumper", "${RD}"), ("aaru", "v5.4.2-hotfix"), ("aaru", "v5.4.2a"),
                     ("aaru", "5.5.0"), ("dreamdump", "0.6.2a"), ("dreamdump", "0.6.3-1"),
                     ("dreamdump", "v0.7.0"), ("dreamdump", "0.7")):
        refuses(f"bundle {name}: {kw}", script(["bundle", name], nix(**{name: kw})), "does not read")
    # an Aaru 6 is read whole, so the aaru5 guard names it
    takes("bundle aaru: 6.0.0-beta.4", script(["bundle", "aaru"], nix(aaru="v6.0.0-beta.4")), "6.0.0-beta.4")
    moved = ('    DL_MAP["Redumper_linux-x64"]="https://github.com/superg/redumper/releases/download/'
             'b784a/redumper-linux-x64.zip"\n')
    refuses("bundle: a later line in a new form", script(["bundle", "redumper"], nix(extra=moved)), "b784a")
    refuses("bundle: no download named", script(["bundle", "redumper"], "echo hello\n"), "names no")
    # All of the Linux lines, not the first one (2026-12-23): linux-x64 moving
    # alone read as "already at 783", green.
    x64 = ('    DL_MAP["Redumper_linux-x64"]="https://github.com/superg/redumper/releases/download/'
           'b784/redumper-linux-x64.zip"\n')
    r = script(["bundle", "redumper"], nix(extra=x64))
    refuses("bundle: the Linux lines name different builds", r, "different versions")
    check("bundle: ... and both are named", "b783, b784" in r[2], r[2])
    win = x64.replace("linux-x64", "windows-x64").replace("Redumper_linux-x64", "Redumper_win-x64")
    takes("bundle: a Windows line naming another build changes nothing",
          script(["bundle", "redumper"], nix(extra=win)), "783")
    retired = ('    #DL_MAP["Redumper_linux-arm64"]="https://github.com/superg/redumper/releases/download/'
               'b783/redumper-linux-arm64.zip"\n')
    takes("bundle: a retired Linux entry kept as a comment above the new one",
          script(["bundle", "redumper"], retired + nix(redumper="b784")), "784")
    takes("bundle: a trailing comment naming the old build",
          script(["bundle", "redumper"], nix(redumper="b784").replace(
              'linux-arm64.zip"', 'linux-arm64.zip"  # was releases/download/b700/linux')), "784")
    refuses("bundle: only Windows downloads left",
            script(["bundle", "redumper"], nix().replace("redumper-linux-arm64", "redumper-windows-arm64")
                   .replace("Redumper_linux-arm64", "Redumper_win-arm64")), "for Linux")


# ------------------------------------------------------------- 2b. snapshot

def part2b():
    shipped = ("3.9.0", "20261221000000")
    for label, ver, ts, says in (
        ("a later time", "3.9.0", "20261223100000", None),
        ("a higher version by numbers, not text", "3.12.0", "20261223100000", None),
        ("a higher version under an earlier time", "3.10.0", "20261220000000", None),
        ("a lower version", "3.8.3", "20261223100000", "would go down"),
        ("an earlier time", "3.9.0", "20261220000000", "would go down"),
        ("the same", "3.9.0", "20261221000000", "would go down"),
        ("a version with a suffix", "3.12.0-beta", "20261223100000", "cannot tell"),
        ("no time", "3.12.0", "null", "cannot tell"),
    ):
        got = script(["snapshot", *shipped, ver, ts])
        if says is None:
            takes(f"snapshot: {label}", got, "")
        else:
            refuses(f"snapshot: {label}", got, says)
    refuses("snapshot: no shipped time", script(["snapshot", "3.9.0", "", "3.12.0", "20261223100000"]),
            "cannot tell")


# ------------------------------------------------------------- 3. commit

GH = """#!/bin/sh
# gh api <path> [--jq <filter>], answered from $FIX
[ "$1" = api ] || exit 9
f="$FIX/$(printf '%s' "$2" | tr -c 'A-Za-z0-9' '_')"
[ -f "$f" ] || { echo "stub gh: no answer for $2" >&2; exit 1; }
if [ "${3:-}" = --jq ]; then jq -r "$4" <"$f"; else cat "$f"; fi
"""
CURL = """#!/bin/sh
# curl -fsSL --retry 4 [-A <sender>] <url>, answered from $FIX. The retry is
# part of the form: without it one failed name lookup is a failure mail.
[ "$1 $2 $3" = "-fsSL --retry 4" ] || { echo "stub curl: unexpected arguments: $*" >&2; exit 9; }
shift 3
[ "$1" != -A ] || shift 2
f="$FIX/$(printf '%s' "$1" | tr -c 'A-Za-z0-9' '_')"
[ -f "$f" ] || { echo "stub curl: no answer for $1" >&2; exit 22; }
cat "$f"
"""
GIT = """#!/bin/sh
case "$*" in *"rev-parse --show-toplevel"*) echo "$STUB_ROOT" ;; esac
exit 0
"""


def stub(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    path.chmod(0o755)


class Tree:
    """A scratch repository with the real decision scripts and stubs for the rest."""

    def __init__(self, t):
        self.t = pathlib.Path(t)
        self.fix = self.t / "api"
        self.fix.mkdir()
        bin_ = self.t / "bin"
        stub(bin_ / "gh", GH)
        stub(bin_ / "curl", CURL)
        stub(bin_ / "git", GIT)
        stub(bin_ / "rpmspec", "#!/bin/sh\nexit 0\n")
        stub(bin_ / "sudo", "#!/bin/sh\necho 'stub sudo: not in a test' >&2\nexit 1\n")
        s = self.t / "scripts"
        for name in ("upstream-version.py", "upstream-archived.sh", "bump-pin.sh"):
            if (ROOT / "scripts" / name).exists():
                s.mkdir(exist_ok=True)
                shutil.copy(ROOT / "scripts" / name, s / name)
        for name in ("opensuse-bump.sh", "deb/bump-changelog.sh", "obs/gen-deb.sh", "dreamdump-precheck.sh",
                     "push-retry.sh"):
            stub(s / name, "#!/bin/sh\nexit 0\n")
        stub(s / "dic-helpers.sh", '#!/bin/sh\n[ "$1" = get ] && printf "%s\\n" "$DIC_PINS"\nexit 0\n')
        stub(s / "brew-sync.py", "")
        stub(s / "completions" / "gen.py", 'import sys\nif sys.argv[1] == "has":\n    print("no")\n')
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        self.env.update(PATH=f"{bin_}:{os.environ['PATH']}", FIX=str(self.fix), STUB_ROOT=str(self.t),
                        GH_TOKEN="x", GITHUB_OUTPUT=str(self.t / "output"), RUNNER_TEMP=str(self.t))

    def write(self, rel_path, text):
        p = self.t / rel_path
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)

    def read(self, rel_path):
        return (self.t / rel_path).read_text()

    def answer(self, path, body):
        name = re.sub(r"[^A-Za-z0-9]", "_", path)
        (self.fix / name).write_text(body if isinstance(body, str) else json.dumps(body))

    def run(self, argv, **env):
        r = subprocess.run(argv, cwd=self.t, env={**self.env, **env}, capture_output=True,
                           text=True, check=False, timeout=120)
        return r.returncode, r.stdout + r.stderr

    def step(self, workflow, step_id, **env):
        doc = yaml.safe_load((ROOT / ".github" / "workflows" / workflow).read_text())
        runs = [s["run"] for s in doc["jobs"]["watch"]["steps"] if s.get("id") == step_id]
        assert len(runs) == 1, f"{workflow}: no single step with id {step_id}"
        (self.t / "step.sh").write_text(runs[0])
        (self.t / "output").write_text("")
        return self.run(["bash", "-e", "step.sh"], **env)


OLD_SHA, NEW_SHA = "a" * 40, "b" * 40


def part3():
    with tempfile.TemporaryDirectory() as t:
        tree = Tree(t)
        path = f"repos/o/r/compare/{OLD_SHA}...{NEW_SHA}"

        def commit(status, *ts):
            tree.answer(path, {"status": status})
            return script(["commit", "o/r", OLD_SHA, NEW_SHA, *ts], env=tree.env)

        takes("commit: ahead", commit("ahead"), "")
        takes("commit: ahead and dated later", commit("ahead", "20261216134706", "20261223090000"), "")
        for status in ("behind", "diverged", "identical"):
            refuses(f"commit: {status}", commit(status), "not ahead")
        for label, ts in (("an earlier date", ("20261216134706", "20261215085147")),
                          ("the same date", ("20261216134706", "20261216134706")),
                          ("no shipped date", ("", "20261223090000")),
                          ("no new date", ("20261216134706", "null"))):
            refuses(f"commit: ahead but {label}", commit("ahead", *ts), "would not go up")
        (tree.fix / re.sub(r"[^A-Za-z0-9]", "_", path)).unlink()
        refuses("commit: compare fails", script(["commit", "o/r", OLD_SHA, NEW_SHA], env=tree.env), "not ahead")


# ------------------------------------------------------------- 4. the watchers

# package: (workflow, step id, repository)
WATCHERS = {
    "redumper": ("watch-redumper-releases.yml", "sync", "superg/redumper"),
    "aaru": ("watch-aaru-releases.yml", "sync", "aaru-dps/Aaru"),
    "ps3dec": ("watch-ps3dec.yml", "check", "Redrrx/ps3dec"),
    "greaseweazle": ("watch-greaseweazle.yml", "check", "keirf/greaseweazle"),
    "redumper-gui": ("watch-redumper-gui.yml", "check", "Deterous/Redumper-GUI"),
    "disc-xplorer": ("watch-disc-xplorer.yml", "check", "whatever-industries/disc-xplorer"),
}
SPEC = "Version:        0\nRelease:        1%{?dist}\n%global aaruver 6.0.0\n%changelog\n"


def watched(pkg, releases):
    """(exit, output, the tag the step decided to ship or None)."""
    workflow, step_id, repo = WATCHERS[pkg]
    top = RELEASES[pkg][0]["tag_name"]
    with tempfile.TemporaryDirectory() as t:
        tree = Tree(t)
        marker = f"fedora/{pkg}/.upstream-tag"
        tree.write(marker, top + "\n")
        tree.write(f"fedora/{pkg}/{pkg}.spec", SPEC)
        tree.write(f"ubuntu/{pkg}/.upstream-tag", top + "\n")
        tree.answer(f"repos/{repo}", {"archived": False, "full_name": repo})
        tree.answer(f"repos/{repo}/releases?per_page=20", releases)
        rc, out = tree.step(workflow, step_id)
        if step_id == "check":
            found = re.findall(r"^tag=(.*)$", tree.read("output"), re.MULTILINE)
            took = found[0] if found else None
        else:
            now = tree.read(marker).strip()
            took = None if now == top else now
        return rc, out, took


def part4_releases():
    for pkg, (workflow, _, _) in WATCHERS.items():
        releases = RELEASES[pkg]
        new = NEXT[pkg]
        for label, listed, want_tag, says in (
            ("today", releases, None, None),
            ("a newer release", [rel(new, LATER)] + releases, new, None),
            ("the newest withdrawn", releases[1:], None, "older than"),
            ("a new tag form", [rel(ODD[pkg][0], LATER)] + releases, None, "does not read"),
        ):
            rc, out, took = watched(pkg, listed)
            ok = took == want_tag and (rc == 0 if says is None else rc != 0 and says in out)
            check(f"{workflow}: {label}", ok, f"exit {rc}, took {took}: {out.strip()[-300:]}")


def part4_tui():
    """watch-aaru-releases.yml, step tui: aaru-tui moves only to a release that
    has all four TUI builds; a release still without them a day after it was
    published is reported (output gap, which job tui-gap turns red)."""
    now = datetime.datetime.now(datetime.timezone.utc)
    builds = ["linux_amd64.tar.xz", "linux_arm64.tar.xz", "macos.zip", "macos_aarch64.zip"]
    for label, tag, have, age, want_marker, want_gap in (
        ("today", "v6.0.0", builds, 48, "v6.0.0", False),
        ("a newer release with all builds", "v6.0.1", builds, 1, "v6.0.1", False),
        ("a fresh release without them yet", "v6.0.1", [], 1, "v6.0.0", False),
        ("a day old release without them", "v6.0.1", [], 25, "v6.0.0", True),
        ("one build missing", "v6.0.1", builds[:3], 25, "v6.0.0", True),
    ):
        with tempfile.TemporaryDirectory() as t:
            tree = Tree(t)
            tree.write("fedora/aaru-tui/.upstream-tag", "v6.0.0\n")
            tree.write("fedora/aaru-tui/aaru-tui.spec", SPEC)
            tree.write("ubuntu/aaru-tui/.upstream-tag", "v6.0.0\n")
            when = (now - datetime.timedelta(hours=age)).strftime("%Y-%m-%dT%H:%M:%SZ")
            listed = [{"tag_name": tag, "draft": False, "prerelease": False, "published_at": when}]
            tree.answer("repos/aaru-dps/Aaru/releases?per_page=20", listed)
            tree.answer(f"repos/aaru-dps/Aaru/releases/tags/{tag}", {
                "published_at": when,
                "assets": [{"name": f"aaru-tui-{tag[1:]}_{b}"} for b in have] + [{"name": "Aaru.zip"}]})
            rc, out = tree.step("watch-aaru-releases.yml", "tui")
            took = tree.read("fedora/aaru-tui/.upstream-tag").strip()
            gap = "gap=" in tree.read("output")
            check(f"watch-aaru-releases.yml aaru-tui: {label}",
                  rc == 0 and took == want_marker and gap == want_gap,
                  f"exit {rc}, marker {took}, gap {gap}: {out.strip()[-300:]}")


def dic(master, date="2026-12-16T13:47:06Z", status="ahead", helper=None, helper_status="ahead"):
    """(exit, output, the marker afterwards) of the DIC step."""
    pinned, helpers = "e" * 40, {"EccEdc": "1" * 40, "DVDAuth": "2" * 40, "unscrambler": "3" * 40}
    with tempfile.TemporaryDirectory() as t:
        tree = Tree(t)
        tree.write("fedora/discimagecreator/.upstream-tag", pinned + "\n")
        tree.write("fedora/discimagecreator/discimagecreator.spec",
                   f"%global dicsnap      20261216134706.eeeeeeee\n%global diccommit    {pinned}\n"
                   "Release:        1%{?dist}\n%changelog\n")
        tree.write("ubuntu/discimagecreator/.upstream-tag", pinned + "\n")
        for repo in ("DiscImageCreator", *helpers):
            tree.answer(f"repos/saramibreak/{repo}", {"archived": False, "full_name": f"saramibreak/{repo}"})
        tree.answer("repos/saramibreak/DiscImageCreator/branches/master",
                    {"commit": {"sha": master, "commit": {"committer": {"date": date}}}})
        tree.answer(f"repos/saramibreak/DiscImageCreator/compare/{pinned}...{master}", {"status": status})
        # the step asks the pinned commit for its date, not master again
        tree.answer(f"repos/saramibreak/DiscImageCreator/commits/{master}",
                    {"commit": {"committer": {"date": date}}})
        tips = dict(helpers)
        if helper:
            tips["EccEdc"] = helper
            tree.answer(f"repos/saramibreak/EccEdc/compare/{helpers['EccEdc']}...{helper}",
                        {"status": helper_status})
        for repo, tip in tips.items():
            tree.answer(f"repos/saramibreak/{repo}/branches/master", {"commit": {"sha": tip}})
        rc, out = tree.step("watch-dic-releases.yml", "sync",
                            DIC_PINS="\n".join(f"{r} {s}" for r, s in helpers.items()))
        return rc, out, tree.read("fedora/discimagecreator/.upstream-tag").strip()


def part4_dic():
    pinned, moved, later = "e" * 40, "f" * 40, "2026-12-20T08:00:00Z"
    for label, kw, want_rc, want_marker, says in (
        ("today", {"master": pinned}, 0, pinned, "unchanged"),
        ("master moved on", {"master": moved, "date": later}, 0, moved, None),
        ("master reset", {"master": moved, "date": "2026-12-15T08:51:47Z", "status": "behind"},
         1, pinned, "not ahead"),
        ("history rewritten", {"master": moved, "date": later, "status": "diverged"}, 1, pinned, "not ahead"),
        ("ahead but dated earlier", {"master": moved, "date": "2026-12-15T08:51:47Z"}, 1, pinned,
         "would not go up"),
        ("a helper moved on", {"master": pinned, "helper": "4" * 40}, 0, pinned, None),
        ("a helper reset", {"master": pinned, "helper": "4" * 40, "helper_status": "behind"},
         1, pinned, "not ahead"),
    ):
        rc, out, marker = dic(**kw)
        ok = (rc != 0) == bool(want_rc) and marker == want_marker and (says is None or says in out)
        check(f"watch-dic-releases.yml: {label}", ok, f"exit {rc}, marker {marker[:8]}: {out.strip()[-300:]}")


PINS = {"redumper-mpf": ("rdbuild", "783"), "aaru5": ("aaruver", "5.4.2"), "dreamdump": ("ddver", "0.6.2"),
        "redumper-rgui": ("rdbuild", "778"), "redumper-dx": ("rdbuild", "785")}


def pinned_tree(t, **pins):
    tree = Tree(t)
    for name, (macro, version) in PINS.items():
        tree.write(f"fedora/{name}/{name}.spec",
                   f"%global {macro} {pins.get(name.replace('-', '_'), version)}\n"
                   "Release:        3%{?dist}\n%changelog\n")
        tree.write(f"ubuntu/{name}/.upstream-tag", "x\n")
    return tree


def pin(tree, name):
    return re.search(r"^%global \S+\s+(\S+)", tree.read(f"fedora/{name}/{name}.spec"), re.MULTILINE)[1]


def part4_consumers():
    shipped = "a" * 40  # what fedora/mpf/.rolling-sha names
    nix_url = f"https://raw.githubusercontent.com/SabreTools/MPF/{shipped}/publish-nix.sh"
    for label, kw, name, want_pin, says in (
        ("today", {}, "redumper-mpf", "783", None),
        ("MPF moved on", {"redumper": "b784"}, "redumper-mpf", "784", None),
        ("MPF lowers redumper", {"redumper": "b782"}, "redumper-mpf", "783", "back from 783 to 782"),
        ("MPF lowers dreamdump", {"dreamdump": "0.6.1"}, "dreamdump", "0.6.2", "back from 0.6.2 to 0.6.1"),
        ("redumper in a new form", {"redumper": "b783a"}, "redumper-mpf", "783", "does not read"),
        ("Aaru in a new form", {"aaru": "v5.4.2a"}, "aaru5", "5.4.2", "does not read"),
        ("dreamdump in a new form", {"dreamdump": "0.6.2a"}, "dreamdump", "0.6.2", "does not read"),
    ):
        with tempfile.TemporaryDirectory() as t:
            tree = pinned_tree(t)
            tree.write("fedora/mpf/.rolling-sha", shipped + "\n")
            tree.answer("https://codeberg.org/api/v1/repos/MoriGM/dreamdump", {"archived": False, "full_name": "MoriGM/dreamdump"})
            tree.answer(nix_url, nix(**kw))
            rc, out = tree.step("watch-consumer-pins.yml", "sync")
            ok = (rc == 0 if says is None else rc != 0 and says in out) and pin(tree, name) == want_pin
            check(f"watch-consumer-pins.yml: {label}", ok,
                  f"exit {rc}, {name} {pin(tree, name)}: {out.strip()[-300:]}")

    # the pins that move with an app's own release
    def b64(text):
        return {"content": base64.b64encode(text.encode()).decode()}

    for label, named, want_pin, says in (
        ("same dumper", "b778", "778", None),
        ("a newer dumper", "b779   # tested", "779", None),
        ("an older dumper", "b777", "778", "back from 778 to 777"),
        ("a dumper named in a new form", "b778a", "778", "could not read"),
    ):
        with tempfile.TemporaryDirectory() as t:
            tree = pinned_tree(t)
            tree.write("fedora/redumper-gui/redumper-gui.spec", SPEC)
            tree.write("ubuntu/redumper-gui/.upstream-tag", "v1.2.1\n")
            tree.answer("repos/Deterous/Redumper-GUI/contents/.github/workflows/build.yml?ref=v1.2.2",
                        b64(f"env:\n  REDUMPER_VERSION: {named}\n"))
            rc, out = tree.step("watch-redumper-gui.yml", "bump", TAG="v1.2.2", VERSION="1.2.2")
            ok = (rc == 0 if says is None else rc != 0 and says in out) and pin(tree, "redumper-rgui") == want_pin
            check(f"watch-redumper-gui.yml: {label}", ok,
                  f"exit {rc}, pin {pin(tree, 'redumper-rgui')}: {out.strip()[-300:]}")
    with tempfile.TemporaryDirectory() as t:
        tree = pinned_tree(t)
        tree.write("fedora/disc-xplorer/disc-xplorer.spec", SPEC)
        tree.write("ubuntu/disc-xplorer/.upstream-tag", "v2.2.7\n")
        tree.answer("repos/whatever-industries/disc-xplorer/contents/.redumper/upstream.json?ref=v2.2.8",
                    b64(json.dumps({"tag": "b784", "assets": {}})))
        rc, out = tree.step("watch-disc-xplorer.yml", "bump", TAG="v2.2.8", VERSION="2.2.8")
        check("watch-disc-xplorer.yml: an older dumper",
              rc != 0 and "back from 785 to 784" in out and pin(tree, "redumper-dx") == "785",
              f"exit {rc}, pin {pin(tree, 'redumper-dx')}: {out.strip()[-300:]}")


# ------------------------------------------------------------- 5. bump-pin.sh

def part5():
    for name, old, new, want_rc, says in (
        ("redumper-mpf", "783", "782", 1, "back from 783 to 782"),
        ("redumper-mpf", "783", "783", 0, "already at"),
        ("redumper-mpf", "783", "784", 0, "bumped"),
        ("redumper-rgui", "999", "1000", 0, "bumped"),
        ("redumper-dx", "1000", "999", 1, "back from"),
        ("aaru5", "5.9.0", "5.10.0", 0, "bumped"),
        ("aaru5", "5.10.0", "5.9.0", 1, "back from"),
        ("dreamdump", "0.6.2", "0.6.1", 1, "back from"),
        # a pin that is no number: `sort -V` alone would call 784 newer and bump
        ("redumper-mpf", "78x", "784", 1, "cannot tell"),
    ):
        with tempfile.TemporaryDirectory() as t:
            tree = pinned_tree(t, **{name.replace("-", "_"): old})
            rc, out = tree.run(["bash", "scripts/bump-pin.sh", name, new])
            after = pin(tree, name)
            want_pin = new if want_rc == 0 else old
            check(f"bump-pin.sh {name} {old} -> {new}", rc == want_rc and says in out and after == want_pin,
                  f"exit {rc}, pin {after}: {out.strip()[-300:]}")


for part in (part1, part2, part2b, part3, part4_releases, part4_tui, part4_dic, part4_consumers, part5):
    part()
if failures:
    print(f"{failures} of {count} checks failed")
    sys.exit(1)
print(f"ok: {count} checks")

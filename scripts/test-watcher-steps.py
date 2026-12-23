#!/usr/bin/env python3
"""Tests for the watchers' own sync steps -- run by scripts/lint.sh.

The `run:` block of a watcher's step, unchanged from the workflow, runs with
`bash -e` (as GitHub does) in a throwaway clone whose origin is a local bare
repository. Everything it calls that reaches outside is a stand-in that reads
its answers from the case: gh, curl, rpmspec and sudo on PATH, and the scripts
that bump, check and download. An unknown URL fails; nothing touches the net.

The exit code of a watcher run is its only report, so each case asks what the run
ended with, what reached origin/main, and which trigger branches were pushed.
Exit 1 if any case disagrees.
"""
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile

import yaml

sys.dont_write_bytecode = True
ROOT = pathlib.Path(__file__).resolve().parent.parent

failures = 0


def check(label, got, want):
    global failures
    ok = got == want
    failures += not ok
    print(f"{'ok  ' if ok else 'FAIL'} {label}: {got!r}" + ("" if ok else f" (expected {want!r})"))


def has(label, text, part):
    global failures
    ok = part in text
    failures += not ok
    print(f"{'ok  ' if ok else 'FAIL'} {label}" + ("" if ok else f": no {part!r} in:\n{text[-1500:]}"))


def workflow(name):
    return yaml.safe_load((ROOT / ".github" / "workflows" / name).read_text(encoding="utf-8"))


def step_of(name, step_id="sync"):
    return next(s for s in workflow(name)["jobs"]["watch"]["steps"] if s.get("id") == step_id)["run"]


# ------------------------------------------------------------------ stand-ins

GH = r'''#!/usr/bin/env python3
# gh api <path> [--jq <expr>], answered from $STUB/gh/<path>.json; a <path>.2.json
# from the second call of that path on.
import os, pathlib, subprocess, sys
stub = pathlib.Path(os.environ["STUB"])
assert sys.argv[1] == "api", sys.argv
path, expr = sys.argv[2], sys.argv[4] if sys.argv[3:4] == ["--jq"] else "."
key = "".join("_" if c in "/?=&" else c for c in path)
with open(stub / "calls.log", "a") as log:
    log.write(f"gh {path}\n")
nth = (stub / "calls.log").read_text().splitlines().count(f"gh {path}")
f = stub / "gh" / f"{key}.json"
if nth > 1 and (stub / "gh" / f"{key}.2.json").is_file():
    f = stub / "gh" / f"{key}.2.json"
if not f.is_file():
    sys.exit(f"gh stand-in: no answer for {path}")
sys.exit(subprocess.run(["jq", "-r", expr, str(f)]).returncode)
'''

CURL = r'''#!/usr/bin/env python3
# curl, answered from $STUB/curl.map ("<part of the URL>\t<file>"); else exit 22.
import os, pathlib, shutil, sys
stub = pathlib.Path(os.environ["STUB"])
url = next((a for a in sys.argv[1:] if a.startswith("http")), "")
out = sys.argv[sys.argv.index("-o") + 1] if "-o" in sys.argv else None
with open(stub / "calls.log", "a") as log:
    log.write(f"curl {url}\n")
for line in (stub / "curl.map").read_text().splitlines():
    part, _, name = line.partition("\t")
    if part and part in url:
        if out:
            shutil.copy(stub / name, out)
        else:
            sys.stdout.write((stub / name).read_text())
        sys.exit(0)
print(f"curl: (22) stand-in: no answer for {url}", file=sys.stderr)
sys.exit(22)
'''


# ------------------------------------------------------------------ the sandbox

def git(*args, cwd):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=cwd, check=True,
                          capture_output=True, text=True).stdout


class Sandbox:
    """A clone with `files` committed, its bare origin, the stand-ins, and the answers."""

    def __init__(self, tmp, files, answers, curl_map):
        self.t = pathlib.Path(tmp)
        self.origin, self.work = self.t / "origin.git", self.t / "work"
        self.stub = self.t / "stub"
        for d in (self.stub / "gh", self.t / "bin", self.t / "tmp", self.t / "home"):
            d.mkdir(parents=True)
        for name, body in (("gh", GH), ("curl", CURL), ("rpmspec", "#!/bin/sh\n"), ("sudo", "#!/bin/sh\n")):
            self.write(self.t / "bin" / name, body, 0o755)
        for name, body in answers.items():
            self.write(self.stub / name, body if isinstance(body, str) else json.dumps(body))
        self.write(self.stub / "curl.map", "".join(f"{u}\t{f}\n" for u, f in curl_map))
        seed = self.t / "seed"
        seed.mkdir()
        for rel, body in files.items():
            self.write(seed / rel, body, 0o755 if rel.startswith("scripts/") else 0o644)
        git("init", "-q", "-b", "main", cwd=seed)
        git("add", "-A", cwd=seed)
        git("commit", "-qm", "seed", cwd=seed)
        git("clone", "-q", "--bare", str(seed), str(self.origin), cwd=self.t)
        git("clone", "-q", str(self.origin), str(self.work), cwd=self.t)

    @staticmethod
    def write(path, body, mode=0o644):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body, encoding="utf-8")
        path.chmod(mode)

    def run(self, script, **env):
        step = self.t / "step.sh"
        step.write_text(script, encoding="utf-8")
        e = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        e.update(PATH=f"{self.t / 'bin'}:{os.environ['PATH']}", STUB=str(self.stub), HOME=str(self.t / "home"),
                 GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL="/dev/null", TMPDIR=str(self.t / "tmp"),
                 RUNNER_TEMP=str(self.t / "tmp"), GITHUB_OUTPUT=str(self.t / "output"), GH_TOKEN="x",
                 PYTHONDONTWRITEBYTECODE="1", **env)
        (self.t / "output").write_text("")
        r = subprocess.run(["bash", "-e", str(step)], cwd=self.work, env=e, capture_output=True, text=True,
                           timeout=60)
        self.log = r.stdout + r.stderr
        self.outputs = dict(line.split("=", 1) for line in (self.t / "output").read_text().splitlines())
        return r.returncode

    def move_main(self):
        other = self.t / "other"
        git("clone", "-q", str(self.origin), str(other), cwd=self.t)
        self.write(other / "OTHER.md", "someone else's commit\n")
        git("add", "OTHER.md", cwd=other)
        git("commit", "-qm", "another commit", cwd=other)
        git("push", "-q", "origin", "main", cwd=other)

    def calls(self):
        log = self.stub / "calls.log"
        return log.read_text() if log.is_file() else ""

    def main(self, rel):
        return git("show", f"main:{rel}", cwd=self.origin)

    def subjects(self):
        return git("log", "--format=%s", "main", cwd=self.origin).split("\n")[0]

    def triggers(self):
        return sorted(git("for-each-ref", "--format=%(refname:short)", "refs/heads/build-*", cwd=self.origin).split())

    def dirty(self):
        return git("status", "--porcelain", cwd=self.work).strip()


def copy_of(rel):
    return (ROOT / rel).read_text(encoding="utf-8")


# ------------------------------------------------------------------ consumer pins

PINS_WF = "watch-consumer-pins.yml"
SHIPPED = "a" * 40  # the MPF commit fedora/mpf/.rolling-sha names

BUMP_PIN = r'''#!/bin/bash
# Stand-in for bump-pin.sh: the macro moves, plus a changed and a new file in
# the other lanes -- also before it fails.
set -e
pin=$1 new=$2
[ "${STUB_NOOP_BUMP:-}" != 1 ] || exit 0
# the real bump-pin.sh, for the pins the case names: it refuses a lower version
if [[ " ${STUB_REAL_BUMP:-} " == *" $pin "* ]]; then exec bash scripts/bump-pin-real.sh "$@"; fi
sed -i -E "s/^(%global [a-z]+ +).*/\1$new/" "fedora/$pin/$pin.spec"
echo "$new" >"opensuse/$pin/marker"
echo "$new" >"ubuntu/$pin/new-file"
if [[ " ${STUB_FAIL_BUMP:-} " == *" $pin "* ]]; then echo "stand-in: bump-pin $pin fails"; exit 1; fi
'''
BREW = '''#!/usr/bin/env python3
import os, sys
if os.environ.get("STUB_NOOP_BUMP") != "1":
    with open("Formula/redumper-mpf.rb", "a") as f:
        f.write("moved\\n")
sys.exit(int(os.environ.get("STUB_BREW_RC", "0")))
'''
ARCHIVED = '''#!/bin/sh
[ "${STUB_ARCHIVED_RC:-0}" = 0 ] || echo "::error::stand-in: cannot tell whether it is archived"
exit "${STUB_ARCHIVED_RC:-0}"
'''
PRECHECK = '#!/bin/sh\nexit "${STUB_PRECHECK_RC:-0}"\n'
PUSH_RETRY = '#!/bin/sh\nexec git push "$@"\n'


def nix(rd="783", aa="5.4.2", dd="0.6.2", extra=()):
    """MPF's publish-nix.sh, cut to the shape the parser reads."""
    gh = "https://github.com"
    cb = "https://codeberg.org/MoriGM/dreamdump/releases/download"
    lines = ["#!/bin/bash", "declare -A DL_MAP", *extra]
    for arch in ("arm64", "x64"):
        lines += [f'    DL_MAP["Redumper_linux-{arch}"]="{gh}/superg/redumper/releases/download/b{rd}/redumper-b{rd}-linux-{arch}.zip"',
                  f'    DL_MAP["Aaru_linux-{arch}"]="{gh}/aaru-dps/Aaru/releases/download/v{aa}/aaru-{aa}_linux_{arch}.tar.xz"',
                  f'    DL_MAP["Dreamdump_linux-{arch}"]="{cb}/{dd}/dreamdump-_linux_{arch}"']
    lines += [f'    DL_MAP["Redumper_win-x64"]="{gh}/superg/redumper/releases/download/b1/redumper-b1-windows-x64.zip"']
    return "\n".join(lines) + "\n"


def pins_tree():
    files = {
        "scripts/bump-pin.sh": BUMP_PIN,
        "scripts/brew-sync.py": BREW,
        "scripts/upstream-archived.sh": ARCHIVED,
        "scripts/dreamdump-precheck.sh": PRECHECK,
        "scripts/push-retry.sh": PUSH_RETRY,
        "fedora/mpf/.rolling-sha": SHIPPED + "\n",
        "Formula/redumper-mpf.rb": "formula\n",
        "README.md": "readme\n",
    }
    files["scripts/upstream-version.py"] = copy_of("scripts/upstream-version.py")
    files["scripts/bump-pin-real.sh"] = copy_of("scripts/bump-pin.sh")
    for pin, macro, ver in (("redumper-mpf", "rdbuild", "783"), ("aaru5", "aaruver", "5.4.2"),
                            ("dreamdump", "ddver", "0.6.2")):
        files[f"fedora/{pin}/{pin}.spec"] = f"%global {macro}    {ver}\n"
        files[f"opensuse/{pin}/marker"] = ver + "\n"
        files[f"ubuntu/{pin}/marker"] = ver + "\n"
    return files


def pins(shipped, master=None, env=None, files=None, main_moves=False):
    """Run the consumer-pins step; publish-nix.sh at the shipped commit is `shipped`.
    main_moves: another commit reaches main after the checkout, so the push is rejected once."""
    with tempfile.TemporaryDirectory() as tmp:
        s = Sandbox(tmp, {**pins_tree(), **(files or {})}, {"nix-shipped": shipped, "nix-master": master or shipped},
                    [(f"SabreTools/MPF/{SHIPPED}/publish-nix.sh", "nix-shipped"),
                     ("SabreTools/MPF/master/publish-nix.sh", "nix-master")])
        if main_moves:
            s.move_main()
        rc = s.run(step_of(PINS_WF), **(env or {}))
        return {"rc": rc, "log": s.log, "changed": s.outputs.get("changed"), "main": s.subjects(),
                "triggers": s.triggers(), "dirty": s.dirty(), "calls": s.calls(),
                "rd": s.main("fedora/redumper-mpf/redumper-mpf.spec").split()[-1],
                "aa": s.main("fedora/aaru5/aaru5.spec").split()[-1],
                "dd": s.main("fedora/dreamdump/dreamdump.spec").split()[-1]}


def consumer_pins_reading():
    r = pins(nix())
    check("pins: nothing moved -> green, nothing pushed", (r["rc"], r["main"], r["triggers"]), (0, "seed", []))

    r = pins(nix(rd="784"))
    check("pins: redumper moved -> bumped, pushed, triggered",
          (r["rc"], r["rd"], r["changed"], r["triggers"]), (0, "784", "true", ["build-redumper-mpf"]))

    # What our mpf ships decides, not MPF's master.
    r = pins(nix(), master=nix(rd="784"))
    check("pins: master moved, the shipped MPF did not -> nothing", (r["rc"], r["rd"], r["main"]), (0, "783", "seed"))
    r = pins(nix(rd="784"), master=nix())
    check("pins: the shipped MPF moved, master shows another -> followed", (r["rc"], r["rd"]), (0, "784"))

    # One value from every Linux line, comments aside, or red with the reason.
    r = pins(nix().replace("b783/redumper-b783-linux-x64", "b784/redumper-b784-linux-x64"))
    check("pins: only linux-x64 moved -> red, nothing pushed", (r["rc"], r["main"]), (1, "seed"))
    has("pins: ... and it names both builds", r["log"], "b783, b784")
    old = '    #DL_MAP["Redumper_linux-arm64"]="https://github.com/superg/redumper/releases/download/b783/r-linux.zip"'
    r = pins(nix(rd="784", extra=(old,)))
    check("pins: a retired entry kept as a comment is not read", (r["rc"], r["rd"]), (0, "784"))
    r = pins(nix(rd="783a"))
    check("pins: a suffixed tag -> red, not 783", (r["rc"], r["main"]), (1, "seed"))
    has("pins: ... and it names the tag", r["log"], "b783a")

    # An own message, not a silent end of the step (an empty grep under pipefail).
    r = pins(nix().replace("redumper/releases/download/", "redumper/releases/assets/"))
    check("pins: no redumper download -> red", r["rc"], 1)
    has("pins: ... with an ::error:: that says so", r["log"],
        "::error::MPF's publish-nix.sh names no redumper release download for Linux")


def consumer_pins_one_at_a_time():
    both = ["build-dreamdump", "build-redumper-mpf"]
    r = pins(nix(rd="784", dd="0.6.3"))
    check("pins: two moved -> both pushed and triggered", (r["rc"], r["rd"], r["dd"], r["triggers"]),
          (0, "784", "0.6.3", both))

    def one_fails(label, shipped, env=None, moved=("784", "5.4.2", "0.6.2"), triggers=("build-redumper-mpf",),
                  says=""):
        r = pins(shipped, env=env)
        check(f"pins: {label}: red, the other pin still shipped",
              (r["rc"], (r["rd"], r["aa"], r["dd"]), r["triggers"], r["changed"]),
              (1, moved, list(triggers), "true"))
        has(f"pins: {label}: says which", r["log"], says)
        check(f"pins: {label}: nothing left over", r["dirty"], "")

    one_fails("aaru5 guard", nix(rd="784", aa="5.5.0"), says="MPF now bundles aaru5 5.5.0")
    one_fails("aaru 6 guard", nix(rd="784", aa="6.0.0-beta.4"), says="MPF now bundles aaru5 6.0.0-beta.4")
    one_fails("dreamdump guards fail", nix(rd="784", dd="0.6.3"), env={"STUB_PRECHECK_RC": "1"},
              says="dreamdump 0.6.3 fails")
    one_fails("Codeberg gives no answer", nix(rd="784", dd="0.6.3"), env={"STUB_ARCHIVED_RC": "1"},
              says="dreamdump is not moved")
    one_fails("redumper-mpf's formula fails", nix(rd="784", dd="0.6.3"), env={"STUB_BREW_RC": "1"},
              moved=("783", "5.4.2", "0.6.3"), triggers=("build-dreamdump",), says="brew-sync.py")
    one_fails("redumper's bump fails", nix(rd="784", dd="0.6.3"), env={"STUB_FAIL_BUMP": "redumper-mpf"},
              moved=("783", "5.4.2", "0.6.3"), triggers=("build-dreamdump",), says="bump-pin.sh redumper-mpf 784")
    one_fails("redumper unreadable", nix(rd="783a", dd="0.6.3"), moved=("783", "5.4.2", "0.6.3"),
              triggers=("build-dreamdump",), says="b783a")

    # bump-pin.sh refuses a lower version: that pin stays, the other one moves.
    one_fails("redumper goes back", nix(rd="782", dd="0.6.3"), env={"STUB_REAL_BUMP": "redumper-mpf"},
              moved=("783", "5.4.2", "0.6.3"), triggers=("build-dreamdump",), says="back from 783 to 782")
    one_fails("dreamdump goes back", nix(rd="784", dd="0.6.1"), env={"STUB_REAL_BUMP": "dreamdump"},
              says="back from 0.6.2 to 0.6.1")
    r = pins(nix(rd="784", dd="0.6.3"),
             files={"fedora/redumper-mpf/redumper-mpf.spec": "%global otherbuild    783\n"})
    check("pins: a spec without its macro: red, the other pin still shipped", (r["rc"], r["dd"], r["rd"]),
          (1, "0.6.3", "783"))
    has("pins: a spec without its macro: says which", r["log"], "has no '%global rdbuild' line")

    r = pins(nix(rd="784", aa="5.5.0"), env={"STUB_NOOP_BUMP": "1"})
    check("pins: a bump that changes nothing does not hide the failed pin", (r["rc"], r["main"]), (1, "seed"))

    # The rebase after a rejected push refuses a tree a failed pin left dirty.
    for label, env, moved in (("bump", {"STUB_FAIL_BUMP": "redumper-mpf"}, ("783", "0.6.3")),
                              ("formula", {"STUB_BREW_RC": "1"}, ("783", "0.6.3")),
                              ("guard", {"STUB_PRECHECK_RC": "1"}, ("784", "0.6.2"))):
        r = pins(nix(rd="784", dd="0.6.3"), env=env, main_moves=True)
        check(f"pins: main moved and the {label} failed: the other pin still reaches main",
              (r["rc"], (r["rd"], r["dd"])), (1, moved))

    r = pins(nix(aa="5.5.0"))
    check("pins: only the guarded pin moved: red, nothing pushed, no jobs after it",
          (r["rc"], r["main"], r["triggers"], r["changed"]), (1, "seed", [], None))

    # A red watch job must not skip the checks of what it did push.
    jobs = workflow(PINS_WF)["jobs"]
    for name in ("obs", "brew", "check"):
        check(f"pins: job {name} runs after a red watch job", str(jobs[name].get("if", "")).startswith("always()"),
              True)
    note = next(x for x in jobs["watch"]["steps"] if "COPR trigger" in x.get("name", ""))
    check("pins: the trigger note survives a red step", str(note["if"]).startswith("always()"), True)


def status_reads_the_same_way():
    """scripts/status.sh's MPF block, against the answers the watcher gets."""
    text = copy_of("scripts/status.sh")
    block = text[text.index('hr "MPF-Bundle'):]
    block = block[:block.index("\nfi\n") + 4]
    rpmspec = '#!/bin/sh\ncase "$*" in *redumper-mpf*) echo 783 ;; *aaru5*) echo 5.4.2 ;; *dreamdump*) echo 0.6.2 ;; esac\n'

    def status(shipped, master):
        with tempfile.TemporaryDirectory() as tmp:
            s = Sandbox(tmp, pins_tree(), {"nix-shipped": shipped, "nix-master": master},
                        [(f"SabreTools/MPF/{SHIPPED}/publish-nix.sh", "nix-shipped"),
                         ("SabreTools/MPF/master/publish-nix.sh", "nix-master")])
            s.write(s.t / "bin" / "rpmspec", rpmspec, 0o755)
            s.run(f'REPO="{s.work}"\nhr() {{ :; }}\n' + block)
            return s.log

    log = status(nix(), nix(rd="784"))
    has("status: compares with the MPF we ship", log, "redumper-mpf Version 783 == MPF-Bundle b783")
    log = status(nix(rd="783a"), nix())
    has("status: a version it cannot read is a finding with the reason", log, "names redumper b783a, a tag")


# ------------------------------------------------------------------ MPF rolling

MPF_WF = "watch-mpf-rolling.yml"
OLD, NEW = "a" * 40, "b" * 40
ZIPS = [f"MPF.{t}_net11.0_linux-{r}_debug.zip" for t in ("Check", "CLI", "Avalonia") for r in ("x64", "arm64")]

MPF_PINS = '''#!/usr/bin/env python3
# Stand-in for mpf-pins.py: answers each command with STUB_<COMMAND>.
import os, pathlib, sys
with open(pathlib.Path(os.environ["STUB"]) / "calls.log", "a") as f:
    f.write(f"mpf-pins {sys.argv[1]}\\n")
sys.exit(int(os.environ.get("STUB_" + sys.argv[1].upper(), "75" if sys.argv[1] == "take" else "0")))
'''


def release(names, published="2026-12-23T10:00:00Z"):
    return {"published_at": published,
            "assets": [{"name": n, "state": "uploaded"} for n in names]}


def mpf(tag, assets, again=None, env=None, hold=None, csproj="<VersionPrefix>3.12.0</VersionPrefix>\n",
        published="2026-12-23T10:00:00Z"):
    """Run the MPF sync step: the rolling tag names `tag`, the release lists `assets` (and `again`
    from the second read on)."""
    files = {
        "scripts/mpf-pins.py": MPF_PINS,
        "scripts/upstream-archived.sh": ARCHIVED,
        "fedora/mpf/mpf.spec": "%global mpfver         3.9.0\n%global mpfsnap        20261221000000.aaaaaaaa\n"
                               "%global mpfnet         net11.0\n%global mpfcfg         debug\n",
        "scripts/upstream-version.py": copy_of("scripts/upstream-version.py"),
        "fedora/mpf/.rolling-sha": OLD + "\n",
        "README.md": "readme\n",
    }
    if hold is not None:
        files["fedora/mpf/.hold"] = hold
    answers = {"gh/repos_SabreTools_MPF_git_refs_tags_rolling.json": {"object": {"sha": tag}},
               "gh/repos_SabreTools_MPF_releases_tags_rolling.json": release(assets, published),
               "ctx.cs": "class X { int F() { return 0; } }\n"}
    curl = [("BaseExecutionContext.cs", "ctx.cs")]
    if csproj is not None:
        answers["csproj"] = csproj
        curl.append(("MPF.Check/MPF.Check.csproj", "csproj"))
    if again is not None:
        answers["gh/repos_SabreTools_MPF_releases_tags_rolling.2.json"] = release(again)
    with tempfile.TemporaryDirectory() as tmp:
        s = Sandbox(tmp, files, answers, curl)
        s.write(s.t / "bin" / "readelf", "#!/bin/sh\n", 0o755)
        rc = s.run(step_of(MPF_WF), **(env or {}))
        return {"rc": rc, "log": s.log, "calls": s.calls(), "main": s.subjects()}


def called(r, command):
    return f"mpf-pins {command}\n" in r["calls"]


def mpf_upload_window():
    part = ZIPS[:4]
    for sha, label, says in ((NEW, "new commit", "has no complete Linux set"),
                             (OLD, "same commit", "no longer carries all six")):
        r = mpf(sha, part, env={"STUB_BUILDING": "75"})
        check(f"mpf {label}: set incomplete, MPF still uploading -> green, nothing taken",
              (r["rc"], called(r, "take"), r["main"]), (0, False, "seed"))
        r = mpf(sha, part)
        check(f"mpf {label}: set incomplete, MPF's run over -> red", r["rc"], 1)
        has(f"mpf {label}: ... saying so", r["log"], says)
        r = mpf(sha, part, env={"STUB_BUILDING": "1"})
        check(f"mpf {label}: set incomplete, MPF's runs unreadable -> red", r["rc"], 1)
        check(f"mpf {label}: ... without claiming the set is gone", says in r["log"], False)
    r = mpf(NEW, part, again=ZIPS)
    check("mpf new commit: the run ended after the first read -> the list is read again, taken",
          (r["rc"], called(r, "take")), (0, True))
    r = mpf(OLD, part, again=ZIPS)
    check("mpf same commit: the run ended after the first read -> read again, the pins compared",
          (r["rc"], called(r, "current"), called(r, "take")), (0, True, False))
    r = mpf(NEW, ZIPS)
    check("mpf: complete set -> MPF's runs are not asked", (r["rc"], called(r, "building")), (0, False))


def mpf_hold_and_messages():
    r = mpf(NEW, ZIPS, hold="held: MPF master is broken\n")
    check("mpf hold: with a reason -> red, nothing taken", (r["rc"], called(r, "take")), (1, False))
    r = mpf(NEW, ZIPS, hold="")
    check("mpf hold: an empty .hold file holds too", (r["rc"], called(r, "take")), (1, False))
    has("mpf hold: ... and says it is held", r["log"], "::error::mpf is held")

    r = mpf(NEW, ZIPS, csproj="<Version>3.12.0</Version>\n")
    check("mpf: no <VersionPrefix> -> red", r["rc"], 1)
    has("mpf: ... with an ::error:: that says so", r["log"], "::error::no <VersionPrefix>")
    r = mpf(NEW, ZIPS, csproj=None)
    check("mpf: csproj unreadable -> red", r["rc"], 1)
    has("mpf: ... with an ::error:: that says so", r["log"], "::error::Could not read")


# ------------------------------------------------------------------ DiscImageCreator

DIC_WF = "watch-dic-releases.yml"
DIC = "discimagecreator"
TIP, LATER = "c" * 40, "d" * 40
HELPER = "e" * 40


def dic_tree():
    ok = "#!/bin/sh\n"
    files = {
        "scripts/upstream-archived.sh": ARCHIVED,
        "scripts/upstream-version.py": copy_of("scripts/upstream-version.py"),
        "scripts/dic-helpers.sh": '#!/bin/sh\nfor r in EccEdc unscrambler DVDAuth; do echo "$r ' + HELPER + '"; done\n',
        "scripts/deb/bump-changelog.sh": ok,
        "scripts/opensuse-bump.sh": ok,
        "scripts/obs/gen-deb.sh": ok,
        "scripts/push-retry.sh": PUSH_RETRY,
        "scripts/completions/gen.py": "",
        "scripts/brew-sync.py": "",
        f"Formula/{DIC}.rb": "formula\n",
        f"fedora/{DIC}/{DIC}.spec": f"%global dicsnap      20261201000000.aaaaaaaa\n%global diccommit    {'a' * 40}\nRelease:        3\n%changelog\n",
        f"fedora/{DIC}/.upstream-tag": "a" * 40 + "\n",
        f"fedora/{DIC}/x.bash-completion": "x\n",
        f"opensuse/{DIC}/x.bash-completion": "x\n",
        f"ubuntu/{DIC}/debian/completions/x": "x\n",
        "README.md": "readme\n",
    }
    for rel in (f"opensuse/{DIC}/{DIC}.dsc", f"opensuse/{DIC}/debian.tar.gz", f"opensuse/{DIC}/_service",
                f"opensuse/{DIC}/{DIC}.spec", f"opensuse/{DIC}/.upstream-tag", f"ubuntu/{DIC}/.upstream-tag",
                f"ubuntu/{DIC}/debian/changelog", f"ubuntu/{DIC}/debian/rules"):
        files[rel] = "x\n"
    return files


def dic_timestamp_and_sha():
    def branch(sha, date):  # as GET branches/master answers
        return {"commit": {"sha": sha, "commit": {"committer": {"date": date}}}}

    answers = {
        "gh/repos_saramibreak_DiscImageCreator_branches_master.json": branch(TIP, "2026-12-16T08:51:47Z"),
        # master moved on between two reads
        "gh/repos_saramibreak_DiscImageCreator_branches_master.2.json": branch(LATER, "2026-12-23T09:00:00Z"),
        f"gh/repos_saramibreak_DiscImageCreator_commits_{TIP}.json":
            {"sha": TIP, "commit": {"committer": {"date": "2026-12-16T08:51:47Z"}}},
        f"gh/repos_saramibreak_DiscImageCreator_compare_{'a' * 40}...{TIP}.json": {"status": "ahead"},
    }
    for repo in ("EccEdc", "unscrambler", "DVDAuth"):
        answers[f"gh/repos_saramibreak_{repo}_branches_master.json"] = {"commit": {"sha": HELPER}}
    with tempfile.TemporaryDirectory() as tmp:
        s = Sandbox(tmp, dic_tree(), answers, [])
        rc = s.run(step_of(DIC_WF))
        check("dic: a newer commit between the two reads -> the pinned commit's own time",
              (rc, s.subjects()), (0, f"chore: {DIC} master {TIP[:8]} @ 20261216085147"))


def mpf_never_back():
    """The shipped package is 3.9.0~20261221000000.aaaaaaaa: nothing lower is taken."""
    def refused(label, says, **kw):
        r = mpf(kw.pop("tag", NEW), ZIPS, **kw)
        check(f"mpf never back: {label} -> red, nothing taken", (r["rc"], called(r, "take"), r["main"]),
              (1, False, "seed"))
        has(f"mpf never back: {label}: says why", r["log"], says)

    same = "<VersionPrefix>3.9.0</VersionPrefix>\n"
    refused("a lower <VersionPrefix>", "would go down", csproj="<VersionPrefix>3.8.3</VersionPrefix>\n")
    refused("an earlier publish time", "would go down", csproj=same, published="2026-12-20T10:00:00Z")
    refused("a new commit under the shipped publish time", "would go down", csproj=same,
            published="2026-12-21T00:00:00Z")
    refused("the shipped commit under an earlier time", "would go down", tag=OLD, env={"STUB_CURRENT": "10"},
            csproj=same, published="2026-12-20T10:00:00Z")
    refused("a version this cannot order", "cannot tell",
            csproj="<VersionPrefix>3.12.0-beta</VersionPrefix>\n")
    r = mpf(NEW, ZIPS)
    check("mpf never back: 3.12.0 above 3.9.0 (numbers, not text) -> taken", (r["rc"], called(r, "take")), (0, True))
    r = mpf(NEW, ZIPS, csproj="<VersionPrefix>3.9.0</VersionPrefix>\n")
    check("mpf never back: same version, later time -> taken", (r["rc"], called(r, "take")), (0, True))
    r = mpf(OLD, ZIPS, env={"STUB_CURRENT": "10"}, csproj=same, published="2026-12-21T00:00:00Z")
    check("mpf never back: the shipped commit re-uploaded, same time -> left to the check after take",
          (r["rc"], called(r, "take")), (0, True))


consumer_pins_reading()
consumer_pins_one_at_a_time()
mpf_never_back()
status_reads_the_same_way()
mpf_upload_window()
mpf_hold_and_messages()
dic_timestamp_and_sha()

if failures:
    print(f"{failures} check(s) failed")
    sys.exit(1)
print("ok: the watcher steps behave")

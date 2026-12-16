#!/usr/bin/env python3
"""Decision tests for texts-check.py -- run in CI on every push (check-repo.yml).

The functions under test are the script's own, unmodified, on the real texts
and the real tree of this repository, edited in memory; the live services are
replaced by their answers as of 2026-10-14, so these cases need no network.
Exit 1 if any case disagrees. TEXTSCHECK=<path> runs them against another copy.
"""
import importlib.util
import os
import pathlib
import sys

sys.dont_write_bytecode = True
HERE = pathlib.Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("textscheck", os.environ.get("TEXTSCHECK", HERE / "texts-check.py"))
t = importlib.util.module_from_spec(spec)
spec.loader.exec_module(t)
ROOT, DESCR = t.ROOT, t.DESCR

failures = 0


def check(label, got, want):
    global failures
    ok = got == want
    failures += not ok
    print(f"{'ok  ' if ok else 'FAIL'} {label}: {got!r}" + ("" if ok else f" (expected {want!r})"))


def has(findings, *words):
    return any(all(w in f for w in words) for f in findings)


REAL_READ, REAL_PACKAGES, REAL_GIT_FILES = t.read, t.packages, t.git_files


def with_text(rel, old, new):
    """read() with one text edited in memory."""
    body = REAL_READ(ROOT, rel)
    edited = body.replace(old, new)
    assert edited != body, f"test setup: {old!r} not found in {rel}"
    t.read = lambda root, r: edited if r == rel else REAL_READ(root, r)


def with_workflow(name):
    """git_files() with one more workflow in .github/workflows."""
    t.git_files = lambda root, *paths: REAL_GIT_FILES(root, *paths) + (
        [f".github/workflows/{name}"] if ".github/workflows" in paths else [])


def restore():
    t.read, t.packages, t.git_files = REAL_READ, REAL_PACKAGES, REAL_GIT_FILES


# --- the readers ---------------------------------------------------------------------
check("a name of its own", t.names("install redumper here", "redumper"), True)
check("not inside a longer package name", t.names("install redumper-mpf here", "redumper"), False)
check("not inside a word", t.names("home:gmipf:media", "mpf"), False)
check("any case", t.names("**DiscImageCreator**", "discimagecreator"), True)
check("units: bullets, headings and paragraphs",
      t.units("# Head\ntext one\ncontinued\n\n- a\n  b\n- c\n<!--\n- hidden 12\n-->\nlast\n"),
      ["# Head", "text one continued", "- a b", "- c", "last"])
check("a version needs its word in the same unit", t.mentions("- Fedora 43.\n- EPEL 44.\n", "Fedora", "44"), False)
check("... and is found there", t.mentions("- Fedora 43, 44 and rawhide.\n", "Fedora", "44"), True)
check("a version at a sentence end", t.mentions("EPEL 8, 9 and 10.", "EPEL", "10"), True)
check("a version is not a longer number", t.mentions("Debian 120", "Debian", "12"), False)
check("a version is not part of another", t.mentions("Ubuntu 24.04.1", "Ubuntu", "24.04"), False)
check("a slash list", t.mentions("Enterprise Linux 8/9/10 (enable EPEL there)", "EPEL", "9"), True)
check("line ends and trailing blanks are no drift", t.norm("a  \r\nb\n\n"), t.norm("a\nb"))

# --- the targets -------------------------------------------------------------------------
CHROOTS = sorted(f"{d}-{a}" for d in ("fedora-43", "fedora-44", "fedora-45", "fedora-rawhide", "epel-8", "epel-9",
                                      "epel-10", "rhel+epel-10") for a in ("x86_64", "aarch64"))
REPOS = {"16.0": ["x86_64", "aarch64"], "openSUSE_Tumbleweed": ["x86_64"], "openSUSE_Tumbleweed_ARM": ["aarch64"],
         "xUbuntu_22.04": ["x86_64", "aarch64"], "xUbuntu_24.04": ["x86_64", "aarch64"],
         "xUbuntu_26.04": ["x86_64", "aarch64"], "Debian_12": ["x86_64", "aarch64"], "Debian_13": ["x86_64", "aarch64"]}
rel, arches, unknown = t.targets(CHROOTS, REPOS)
check("13 releases today", len(rel), 13)
check("rawhide and rhel+epel are no release of their own", unknown, [])
check("both architectures", arches, {"x86_64", "aarch64"})
check("Tumbleweed and its ARM repository are one release", ("OBS", "openSUSE Tumbleweed", "") in rel, True)
check("an unknown chroot form", t.targets(["opensuse-leap-16.0-x86_64"], REPOS)[2],
      ["COPR chroot opensuse-leap-16.0-x86_64"])
check("an unknown repository", t.targets(CHROOTS, {"Arch": ["x86_64"]})[2], ["OBS repository Arch"])
check("an unknown architecture", t.targets(CHROOTS, {"Debian_13": ["riscv64"]})[2],
      ["OBS repository Debian_13: architecture riscv64"])


# --- offline: the real tree --------------------------------------------------------------
f, _ = t.offline()
check("the real tree: every package, lane and workflow named", f, [])
with_text("docs/how-it-works.md", "dreamdump", "gdtool")      # every mention, not only the first
f, _ = t.offline()
restore()
check("dreamdump gone from how-it-works", f, ["docs/how-it-works.md: does not name `dreamdump` (fedora/ builds it)",
                                              "docs/how-it-works.md: does not name `dreamdump` (opensuse/ builds it)",
                                              "docs/how-it-works.md: does not name `dreamdump` (ubuntu/ builds it)"])
t.packages = lambda root=ROOT: {k: v | ({"newtool"} if k == "opensuse" else set())
                                for k, v in REAL_PACKAGES(root).items()}
f, _ = t.offline()
restore()
check("a new openSUSE package nobody describes", sorted(x.split(":")[0] for x in f),
      ["README.md", f"{DESCR}/obs-description.txt", "docs/how-it-works.md", "opensuse/README.md"])
with_text(f"{DESCR}/github-about.txt", "macOS", "Mac")
f, _ = t.offline()
restore()
check("a lane missing from the About text", f, [f"{DESCR}/github-about.txt: does not name macOS (macos/ builds for it)"])
with_text("README.md", "gmipf/media-preservation/discimagecreator", "discimagecreator")
f, _ = t.offline()
restore()
check("a formula missing from the brew line", f,
      ["README.md: no `brew install gmipf/media-preservation/discimagecreator` (Formula/discimagecreator.rb)"])
check("the real tree: a cask is a macOS package", "redumper-gui" in REAL_PACKAGES()["macos"], True)
with_text("README.md", "--cask gmipf/media-preservation/redumper-gui", "gmipf/media-preservation/redumper-gui")
f, _ = t.offline()
restore()
check("a cask whose brew line lost --cask", f,
      ["README.md: no `brew install --cask gmipf/media-preservation/redumper-gui` (Casks/redumper-gui.rb)"])
with_text("docs/how-it-works.md", "obs-health.yml", "obs-health")
f, _ = t.offline()
restore()
check("a workflow missing from how-it-works", f, ["docs/how-it-works.md: does not name obs-health.yml"])
# A throwaway probe lives on a wip branch and goes with it (push-check-probe.yml,
# 2026-12-16, needed a line in how-it-works only to be committed); any other new
# workflow is described.
with_workflow("push-check-probe.yml")
f, _ = t.offline()
restore()
check("a throwaway probe needs no description", f, [])
with_workflow("push-check.yml")
f, _ = t.offline()
restore()
check("a new workflow nobody describes", f, ["docs/how-it-works.md: does not name push-check.yml"])
with_workflow("probe-watch.yml")
f, _ = t.offline()
restore()
check("probe at the front is no probe", f, ["docs/how-it-works.md: does not name probe-watch.yml"])
# A workflow is named as a name of its own: health.yml is not in obs-health.yml,
# probe.yml not in `*-probe.yml` (a substring match took both for named).
with_workflow("health.yml")
f, _ = t.offline()
restore()
check("a workflow only inside a longer name", f, ["docs/how-it-works.md: does not name health.yml"])
with_workflow("probe.yml")
f, _ = t.offline()
restore()
check("a workflow only inside the probe pattern", f, ["docs/how-it-works.md: does not name probe.yml"])
with_text("docs/how-it-works.md", "`obs-health.yml`", "obs-health.yml.")
f, _ = t.offline()
restore()
check("a workflow named at a sentence end", f, [])
with_text("docs/how-it-works.md", "`obs-health.yml`", "`.github/workflows/obs-health.yml`")
f, _ = t.offline()
restore()
check("a workflow named by its path", f, [])

# A description is written once; no bump rewrites it (ubuntu/redumper-mpf said b732 at b772).
DX_CONTROL = "ubuntu/redumper-dx/debian/control"
with_text(DX_CONTROL, "redumper build pinned by disc-xplorer", "redumper b779, the build pinned by disc-xplorer")
f, _ = t.offline()
restore()
check("a build in a Debian description", f, [f"{DX_CONTROL}: the description names b779 -- no bump rewrites it"])
with_text(DX_CONTROL, "the package version is the build number.", "the package version is the build number\n (b779).")
f, _ = t.offline()
restore()
check("... also in the long description", f, [f"{DX_CONTROL}: the description names b779 -- no bump rewrites it"])
with_text(DX_CONTROL, "Architecture: amd64 arm64", "# b779 is static\nArchitecture: amd64 arm64")
f, _ = t.offline()
restore()
check("a build in a control comment is no description", f, [])
with_text("ubuntu/redumper-dx/debian/rules", "build Disc Xplorer bundles", "build Disc Xplorer bundles (b779)")
f, _ = t.offline()
restore()
check("a build in debian/rules is no description", f, [])
with_text("ubuntu/aaru5/debian/control", "Aaru 5.x stable", "Aaru 5.4.2 stable")
f, _ = t.offline()
restore()
check("the package's own version in a Debian description", f,
      ["ubuntu/aaru5/debian/control: the description names 5.4.2 -- no bump rewrites it"])
with_text("ubuntu/aaru5/debian/control", "Aaru 5.x stable", "Aaru 5.4.20 stable")
f, _ = t.offline()
restore()
check("... not a longer version", f, [])
DX_SPEC = "fedora/redumper-dx/redumper-dx.spec"
with_text(DX_SPEC, "upstream build b%{rdbuild} as", "upstream build b779 as")
f, _ = t.offline()
restore()
check("a build in a %description", f, [f"{DX_SPEC}: the description names b779 -- no bump rewrites it"])
with_text("ubuntu/redumper-dx/debian/changelog", "redumper-dx (", "redumper-dx [")
check("a changelog whose version cannot be read is exit 2", t.main(["offline"]), 2)
restore()


def missing(root, rel):
    raise t.Unmeasured(f"{rel}: gone")


t.read = missing
check("offline: an unreadable text is exit 2", t.main(["offline"]), 2)
restore()

# --- live: the answers of 2026-10-14, with the git copies as the live texts ---------------------
GOT = {key: REAL_READ(ROOT, f"{DESCR}/{fname}") for fname, key in t.LIVE.items()}
GOT.update(copr_chroots=CHROOTS, obs_repos=REPOS)


def live_with(**changes):
    return t.live({**GOT, **changes})[0]


check("live: the git copies against themselves", live_with(), [])
f = live_with(copr_description=GOT["copr_description"].replace("Fedora 43+", "Fedora 44+"))
check("live: a description edited on COPR", has(f, f"{DESCR}/copr-description.md: the live text differs",
                                                "-Optical", "+Optical"), True)
f = live_with(github=GOT["github"] + "\n")
check("live: a trailing newline is no drift", f, [])
# The "new" releases are numbered 99 so that a real release never catches up with
# them: the Ubuntu case named 26.10 until 26.10 was added (2026-12-16) and the
# texts named it.
f = live_with(copr_chroots=CHROOTS + ["fedora-99-x86_64"])
check("live: a new Fedora only the CHANGELOG must name", f, ["CHANGELOG.md: does not name Fedora 99 (COPR builds it)"])
f = live_with(copr_chroots=CHROOTS + ["epel-99-x86_64"])
check("live: a new EPEL", sorted(x.split(":")[0] for x in f), ["CHANGELOG.md", f"{DESCR}/copr-description.md"])
f = live_with(obs_repos={**REPOS, "xUbuntu_99.04": ["x86_64"]})
check("live: a new Ubuntu", sorted(x.split(":")[0] for x in f),
      ["CHANGELOG.md", "README.md", f"{DESCR}/obs-description.txt"])
f = live_with(obs_repos={**REPOS, "Debian_13": ["x86_64", "riscv64"]})
check("live: an unknown architecture is a finding", has(f, "riscv64", "form not understood"), True)
f = live_with(copr_chroots=["fedora-44-ppc64le"])
check("live: an unknown chroot is a finding", has(f, "COPR chroot fedora-44-ppc64le", "form not understood"), True)
with_text("CHANGELOG.md", "aarch64", "arm")
f = live_with()
restore()
check("live: an architecture the CHANGELOG never names", f,
      ["CHANGELOG.md: does not name aarch64 (aarch64/x86_64 are built)"])

t.fetch = lambda: (_ for _ in ()).throw(t.Unmeasured("COPR: timed out"))
check("live: a service that does not answer is exit 2", t.main(["live"]), 2)
check("usage: an unknown mode is exit 2", t.main(["bogus"]), 2)

print(f"\n{'FAILED' if failures else 'all passed'}: {failures} case(s) disagree")
sys.exit(1 if failures else 0)

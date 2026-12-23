#!/usr/bin/env python3
"""vendor-pins.py -- the PyPI sdists vendored into a tool's source tarball.

Usage:
  scripts/vendor-pins.py update <tool>   move each pin to the newest release it
                                         can take; one line per move. 0 nothing
                                         newer is left behind · 1 something is
                                         (named; the moves are written), or
                                         PyPI could not be asked (nothing is)
  scripts/vendor-pins.py rebuild <tool>  same upstream release, other pins: the
                                         recipes move to a new tarball
  scripts/vendor-pins.py release <tool> [keep]
                                         a new upstream release is being
                                         packaged: its tarball has no suffix,
                                         and takes the pins -- with keep, the
                                         ones shipped so far (.vendored)
  scripts/vendor-pins.py check <tool>    offline form check

Why this exists
---------------
python-vendor-tarball.sh puts pinned sdists into greaseweazle's tarball (most
targets lack bitarray 3 and no build root has network). No distribution updates
those files, and until 2026-12-23 nothing asked PyPI about them: a security fix
reached no lane while every run was green. watch-greaseweazle.yml runs `update`
every hour.

Two files per tool, both lines of name==version=sha256:
  fedora/<tool>/vendor-pins   what the next tarball is to be built from
  fedora/<tool>/.vendored     what the tarball the recipes name was built from
When they differ the watcher builds and tests a tarball with vendor-pins and,
if it passes, publishes it (scripts/greaseweazle-try.sh). For the same
upstream release that tarball is another file under another name (the specs'
`%global vendorrev -2`, -3, ...), and the Fedora Release, the Debian revision
and the formula's revision count up (rebuild), so installs take it. A change
made to vendor-pins by hand goes the same way.

What `update` takes on its own: a newer release of the same major version that
has a .tar.gz sdist, is not yanked, admits the oldest and the newest Python the
package is built with, needs no further package, and was uploaded at least
COOLDOWN ago. Anything newer that is left behind is named and exit 1: a new
major version (upstream greaseweazle only asks for bitarray>=3, and the selftest
does not reach pyserial), no sdist, a Python floor, a new requirement, a version
form; so is a pinned release PyPI has yanked.

COOLDOWN is seven days, longer than brew-pypi.py's one: these sdists are
compiled into packages of our own, on every distribution, and nothing between us
and a user would hold a bad one back. Most malicious releases of the recent
incidents were gone within a week (8 of 10 in W. Woodruff's survey, November
2025), and the three libraries read local files and a USB adapter, so a week is
little to wait for a fix. An urgent one is taken at once by editing
vendor-pins: the watcher builds whatever differs from .vendored.

A pin is held by a line `name reason` in fedora/<tool>/vendor-holds: `update`
leaves it where it is, says so every run with what it holds back, and stays
green. A held pin PyPI has yanked is still red. To go back to an older release,
put it in vendor-pins and hold it; the recipes move forward to a new tarball
with it (do not revert the watcher's commit: Release and revision must not go
back).
"""
import datetime
import importlib.util
import pathlib
import re
import subprocess
import sys

sys.dont_write_bytecode = True
HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
# PyPI's index, PEP 440 and the cooldown: brew-pypi.py has them.
_spec = importlib.util.spec_from_file_location("brewpypi", HERE / "brew-pypi.py")
pypi = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(pypi)
Stop = pypi.Stop

TOOLS = {
    "greaseweazle": {
        "pins": "fedora/greaseweazle/vendor-pins",
        "built": "fedora/greaseweazle/.vendored",
        "fedora": "fedora/greaseweazle/greaseweazle.spec",
        "opensuse": "opensuse/greaseweazle/greaseweazle.spec",
        "debian": "ubuntu/greaseweazle",
        # The newest Python the tool is built with is the formula's.
        "formula": "Formula/greaseweazle.rb",
        # EL9's python3; EL8 builds with python3.12.
        "oldest_python": "3.9",
        "holds": "fedora/greaseweazle/vendor-holds",
    },
}

COOLDOWN = datetime.timedelta(days=7)  # see the header
HOLD_LINE = re.compile(r"([a-z0-9][a-z0-9-]*)[ \t]+(\S.*)")

PIN_LINE = re.compile(r"([a-z0-9][a-z0-9-]*)==(\d+(?:\.\d+)*(?:\.post\d+)?)=([0-9a-f]{64})")
REV_LINE = re.compile(r"^%global vendorrev (?:%\{nil\}|-([2-9]|[1-9]\d+))$", re.M)
VERSION_TAG = re.compile(r"^Version:[ \t]+(\S+)$", re.M)
RELEASE_TAG = re.compile(r"^Release:[ \t]+(\d+)%\{\?dist\}$", re.M)


# ---------------------------------------------------------------------- files

def read_pins(path):
    """[(name, version, sha256)] in file order."""
    lines = path.read_text(encoding="utf-8").splitlines()
    pins = []
    for line in lines:
        m = PIN_LINE.fullmatch(line)
        if not m:
            raise Stop(f"{path}: not a name==version=sha256 line: {line!r}")
        pins.append(m.groups())
    if not pins or len({p[0] for p in pins}) != len(pins):
        raise Stop(f"{path}: no pins, or a name twice")
    return pins


def write_pins(path, pins):
    path.write_text("".join(f"{n}=={v}={s}\n" for n, v, s in pins), encoding="utf-8")


def read_holds(path, names):
    """{name: reason} of the holds file; no file, no holds. A hold on a name that
    is not pinned holds nothing, so it stops."""
    if not path.exists():
        return {}
    holds = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        m = HOLD_LINE.fullmatch(line)
        if not m or m[1] in holds:
            raise Stop(f"{path}: not a `name reason` line, or a name twice: {line!r}")
        if m[1] not in names:
            raise Stop(f"{path}: {m[1]!r} is held, but not one of the pins {sorted(names)}")
        holds[m[1]] = m[2].strip()
    return holds


def one(rx, text, what):
    found = list(rx.finditer(text))
    if len(found) != 1:
        raise Stop(f"{len(found)} {what} lines, expected 1")
    return found[0]


# ------------------------------------------------------------------------ PyPI

def files_of(name, j):
    """{version: [(file, is a .tar.gz sdist, serves Linux or a Mac)]}, yanked files left out."""
    out = {}
    for f in j.get("files", []):
        fn = f.get("filename", "")
        archive = pypi.ARCHIVE.fullmatch(fn)
        if archive:
            project, version, takes, serves = archive[1], archive[2], fn.endswith(".tar.gz"), True
        elif fn.endswith(".whl") and len(fn[:-4].split("-")) >= 5:
            parts = fn[:-4].split("-")
            project, version, takes = parts[0], parts[1], False
            serves = any(t == "any" or t.startswith(("macosx", "manylinux", "musllinux", "linux"))
                         for t in parts[-1].split("."))
        else:
            continue
        if pypi.norm(project) == name and not f.get("yanked"):
            out.setdefault(version, []).append((f, takes, serves))
    return out


def uploaded(files):
    return max(f["upload-time"] for f, _, _ in files)


def young(files, now):
    return now - datetime.datetime.fromisoformat(uploaded(files).replace("Z", "+00:00")) < COOLDOWN


def refusal(name, current, version, files, pythons, requires):
    """Why `version` is not taken on its own, or (None, sha256) for the release that is."""
    if version.split(".")[0] != current.split(".")[0]:
        return "a new major version: a person checks it against the tool and moves the pin", None
    sdists = [f for f, takes, _ in files if takes]
    if not sdists:
        return "it has no .tar.gz sdist", None
    f = sdists[0]
    for python in pythons:
        if not pypi.satisfies(python, f.get("requires-python") or ""):
            return f"it requires Python {f['requires-python']}, and packages are built with {python}", None
    sha = (f.get("hashes") or {}).get("sha256", "")
    if not pypi.PYPI_URL.fullmatch(f.get("url", "")) or not re.fullmatch(r"[0-9a-f]{64}", sha):
        return f"its sdist has a url or sha256 of another form ({f.get('url')!r})", None
    needs = [line for line in requires(name, version) if not re.search(r";.*\bextra\s*==", line)]
    if needs:
        return f"it needs further packages, which would have to be vendored too: {', '.join(needs)}", None
    return None, sha


def pin_status(name, current, sha, j, pythons, requires, now):
    """-> ((version, sha256) to pin, [lines for what is left behind])."""
    status = (j.get("project-status") or {}).get("status", "active")
    if status != "active":
        raise Stop(f"{name}: PyPI marks the project {status}")
    releases = files_of(name, j)
    left = []
    if current not in releases:
        left.append(f"{name} {current}, the pinned release, is yanked or gone from PyPI")
    newer, odd = [], []
    for version, files in releases.items():
        if pypi.PRE.match(version) or not any(serves for _, _, serves in files) or young(files, now):
            continue
        if pypi.FINAL.fullmatch(version):
            if pypi.vkey(version) > pypi.vkey(current):
                newer.append(version)
        elif current in releases and uploaded(files) > uploaded(releases[current]):
            odd.append(version)
    pick, refused = (current, sha), []
    for version in sorted(newer, key=pypi.vkey, reverse=True):
        why, digest = refusal(name, current, version, releases[version], pythons, requires)
        if why is None:
            pick = (version, digest)
            break
        refused.append((version, why))
    refused += [(v, "its version has a form this script cannot compare") for v in sorted(odd)]
    newest = {}  # one line per reason, with the newest release it holds back
    for version, why in refused:
        newest.setdefault(why, version)
    left += [f"{name} {v} is not taken (pinned: {pick[0]}): {why}" for why, v in newest.items()]
    return pick, left


# ------------------------------------------------------------------- commands

def update(cfg, root, index, requires, now):
    """-> (lines for the moves, lines for what is left behind, lines for the holds);
    writes the pins when all were judged."""
    pins = read_pins(root / cfg["pins"])
    holds = read_holds(root / cfg["holds"], {p[0] for p in pins})
    formula = one(pypi.PY_DEP, (root / cfg["formula"]).read_text(encoding="utf-8"), 'depends_on "python@3.x"')
    pythons = [cfg["oldest_python"], formula[1]]
    new, moves, left, held = [], [], [], []
    for name, version, sha in pins:
        j = index(name)
        (v, s), rest = pin_status(name, version, sha, j, pythons, requires, now)
        if name in holds:
            newer = [x for x, files in files_of(name, j).items()
                     if pypi.FINAL.fullmatch(x) and pypi.vkey(x) > pypi.vkey(version) and not young(files, now)]
            back = f", holding back {max(newer, key=pypi.vkey)}" if newer else ""
            held.append(f"{name} is held at {version}{back}: {holds[name]} ({cfg['holds']})")
            # a yanked release is no release to hold on to
            left += [x for x in rest if "yanked or gone" in x]
            v, s, rest = version, sha, []
        new.append((name, v, s))
        left += rest
        if v != version:
            moves.append(f"{name} {version} -> {v}")
    if moves:
        write_pins(root / cfg["pins"], new)
    return moves, left, held


def specs(cfg, root):
    """-> (Fedora text, openSUSE text, Version, vendorrev number) of two specs in step."""
    fedora = (root / cfg["fedora"]).read_text(encoding="utf-8")
    suse = (root / cfg["opensuse"]).read_text(encoding="utf-8")
    seen = []
    for text in (fedora, suse):
        rev = one(REV_LINE, text, "%global vendorrev")
        seen.append((one(VERSION_TAG, text, "Version:")[1], rev[1]))
    if seen[0] != seen[1]:
        raise Stop(f"the specs differ: Version and vendorrev {seen[0]} (Fedora), {seen[1]} (openSUSE)")
    return fedora, suse, seen[0][0], int(seen[0][1] or 1)


def add_entry(text, entry):
    head = one(re.compile(r"^%changelog\n", re.M), text, "%changelog")
    return text[:head.end()] + entry + text[head.end():]


def moved_line(cfg, root):
    old = {n: v for n, v, _ in read_pins(root / cfg["built"])}
    new = {n: v for n, v, _ in read_pins(root / cfg["pins"])}
    out = [f"{n} {old.get(n, 'none')} -> {new.get(n, 'none')}" for n in sorted(old.keys() | new.keys())
           if old.get(n) != new.get(n)]
    return ", ".join(out) or "same versions, other files"


def rebuild(cfg, root, now):
    """The recipes of the same upstream release, moved to a tarball with the new pins."""
    if (root / cfg["pins"]).read_bytes() == (root / cfg["built"]).read_bytes():
        raise Stop(f"{cfg['pins']} is what the recipes' tarball was built from: nothing to rebuild")
    fedora, suse, version, rev = specs(cfg, root)
    msg = f"Vendored dependencies moved: {moved_line(cfg, root)}."
    rev += 1
    release = int(one(RELEASE_TAG, fedora, "Release:")[1]) + 1
    stamp = f"* {now:%a %b %d %Y} gmipf <gmipf64@gmail.com>"
    fedora = REV_LINE.sub(f"%global vendorrev -{rev}", fedora)
    fedora = RELEASE_TAG.sub(f"Release:        {release}%{{?dist}}", fedora)
    fedora = add_entry(fedora, f"{stamp} - {version}-{release}\n- {msg}\n\n")
    suse = add_entry(REV_LINE.sub(f"%global vendorrev -{rev}", suse), f"{stamp} - {version}-0\n- {msg}\n\n")
    changelog = root / cfg["debian"] / "debian" / "changelog"
    top = re.match(r"\S+ \(" + re.escape(f"{version}+vendored") + r"-(\d+)\)", changelog.read_text(encoding="utf-8"))
    if not top:
        raise Stop(f"{changelog}: the top entry is not {version}+vendored-<n>")
    subprocess.run(["bash", str(HERE / "deb" / "bump-changelog.sh"), str(root / cfg["debian"]),
                    f"{version}+vendored", msg, str(int(top[1]) + 1)], check=True, stdout=subprocess.DEVNULL)
    (root / cfg["fedora"]).write_text(fedora, encoding="utf-8")
    (root / cfg["opensuse"]).write_text(suse, encoding="utf-8")
    (root / cfg["built"]).write_bytes((root / cfg["pins"]).read_bytes())
    return msg


def release(cfg, root, keep=False):
    """A new upstream release: no suffix. Its tarball takes the pins, or with
    `keep` the ones shipped so far (the new ones did not build)."""
    read_pins(root / cfg["built" if keep else "pins"])
    texts = {key: (root / cfg[key]).read_text(encoding="utf-8") for key in ("fedora", "opensuse")}
    for text in texts.values():
        one(REV_LINE, text, "%global vendorrev")
    for key, text in texts.items():
        (root / cfg[key]).write_text(REV_LINE.sub("%global vendorrev %{nil}", text), encoding="utf-8")
    if not keep:
        (root / cfg["built"]).write_bytes((root / cfg["pins"]).read_bytes())


def check(cfg, root):
    probs = []
    for key in ("pins", "built"):
        try:
            pins = read_pins(root / cfg[key])
            if key == "pins":
                read_holds(root / cfg["holds"], {p[0] for p in pins})
        except (Stop, OSError) as e:
            probs.append(str(e))
    try:
        fedora, suse, _, _ = specs(cfg, root)
        for key, text in (("fedora", fedora), ("opensuse", suse)):
            if not re.search(r"^Source0:\s+\S+/%\{name\}-vendored-%\{version\}%\{vendorrev\}/", text, re.M):
                probs.append(f"{cfg[key]}: Source0 does not name the release with %{{vendorrev}}")
    except Stop as e:
        probs.append(str(e))
    return probs


def main(argv):
    keep = argv[1:2] == ["release"] and argv[3:] == ["keep"]
    if (len(argv) != (4 if keep else 3) or argv[1] not in ("update", "rebuild", "release", "check")
            or argv[2] not in TOOLS):
        print(__doc__.split("\n\n")[1], file=sys.stderr)
        return 2
    command, cfg = argv[1], TOOLS[argv[2]]
    now = datetime.datetime.now(datetime.timezone.utc)
    try:
        if command == "update":
            moves, left, held = update(cfg, ROOT, pypi.simple_index, pypi.release_requires, now)
            for line in moves:
                print(line)
            if not moves:
                print("vendored dependencies already the newest it can take")
            for line in held:
                print(f"::warning::vendor-pins: {line}")
            for line in left:
                print(f"::error::vendor-pins: {line}", file=sys.stderr)
            return 1 if left else 0
        if command == "rebuild":
            print(rebuild(cfg, ROOT, now))
        elif command == "release":
            release(cfg, ROOT, keep)
        else:
            probs = check(cfg, ROOT)
            for p in probs:
                print(p, file=sys.stderr)
            return 1 if probs else 0
    except Stop as e:
        print(f"::error::vendor-pins: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))

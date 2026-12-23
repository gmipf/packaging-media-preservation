#!/usr/bin/env python3
"""brew-pypi.py -- keep a formula's PyPI resources at their newest releases.

Usage:
  scripts/brew-pypi.py --check [<name> ...]   offline: exit 1 if a formula's
                                              PyPI resources or its Python are
                                              not in the form --write writes
  scripts/brew-pypi.py --write <name> ...     resolve each formula's roots on
                                              PyPI, rewrite its resources and
                                              its Python, and set `revision`;
                                              one line per change on stdout

brew-sync.py keeps a formula's sources in step with its Fedora spec. A Python
formula also installs packages from PyPI that no spec names: the Linux lanes
take them from the distribution, which updates them. Homebrew installs exactly
the files a formula names, so these would stay where they were written -- the
one part of the tap that never takes a security fix, while everything stays
green. watch-greaseweazle.yml runs --write every hour.

--write starts from the formula's ROOTS (what the program imports from PyPI)
and follows the requires_dist of each release it picks:
  - it picks the newest final release (a .postN one included) that has a
    .tar.gz sdist, is not yanked, admits the formula's Python, satisfies every
    requirement on it, and was uploaded at least COOLDOWN ago -- as long as
    Homebrew's own pip waits (`--uploaded-prior-to=P1D`), so that a compromised
    release is likely gone again before it reaches a Mac;
  - a newer release that all of this admits but that has no .tar.gz sdist
    (wheels a Mac could install, or another archive), or whose version this
    script cannot compare, is not passed over in silence: everything else is
    written, then exit 1 names it, until upstream publishes something this
    script can take;
  - a requirement behind an extra is left out; one with a marker this script
    cannot evaluate, a requirement no release satisfies, or a project PyPI
    does not call active stops it: exit 1, nothing written;
  - a package a Homebrew formula provides (certifi) is a `depends_on`, not a
    resource. The certifi formula carries Homebrew's CA store. Its version has
    to satisfy what the packages require of it.
The formula's Python is the one Homebrew builds certifi for: certifi's
formula installs it per Python version, and a virtualenv on another Python
would not find it. So --write moves the formula to the Python certifi moved
to, as soon as certifi no longer builds for the old one.

Existing installs take a change only when the version or the `revision`
grows. --write compares with the formula as committed (git HEAD): resources
or Python changed under the same url, or the url changed but not the file's
name (another tarball of the same release, written by brew-sync.py) -> HEAD's
revision + 1; another file name (a new release) -> no revision line.
"""
import datetime
import http.client
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request

PYPI_SIMPLE = "https://pypi.org/simple/{}/"
PYPI_RELEASE = "https://pypi.org/pypi/{}/{}/json"
BREW_FORMULA = "https://formulae.brew.sh/api/formula/{}.json"
# Homebrew::RELEASE_COOLDOWN_DAYS (Library/Homebrew/release_cooldown.rb).
COOLDOWN = datetime.timedelta(days=1)

FORMULAE = {
    "greaseweazle": {
        # greaseweazle's install_requires without the three it carries in
        # vendor/: scripts/python-vendor-tarball.sh stops a release whose
        # install_requires change.
        "roots": ["requests"],
        # Packages Homebrew formulae provide. The first one also names the
        # Python (see the header).
        "provided": ["certifi"],
    },
}

# What a marker may ask about: the Mac the formula is installed on. The
# architecture (platform_machine) differs between the two kinds of Mac, so a
# requirement that depends on it stops the run.
MARKER_ENV = {
    "sys_platform": "darwin",
    "platform_system": "Darwin",
    "os_name": "posix",
    "platform_python_implementation": "CPython",
    "implementation_name": "cpython",
}

# PEP 440 in the shapes PyPI's filenames take. A .postN release is a final one;
# PRE marks what is not meant for users yet and is passed over on purpose.
FINAL = re.compile(r"\d+(?:\.\d+)*(?:\.post\d+)?")
PRE = re.compile(r"\d+(?:\.\d+)*[._-]?(?:a|b|c|rc|alpha|beta|pre|preview|dev)(?![a-z])|.*[._-]dev\d*$", re.I)
ARCHIVE = re.compile(r"(.+)-([^-]+?)\.(?:tar\.gz|tar\.bz2|tgz|zip)")
PYPI_URL = re.compile(r"https://files\.pythonhosted\.org/packages/[0-9a-f]{2}/[0-9a-f]{2}/[0-9a-f]{60}/"
                      r"([A-Za-z0-9._-]+)\.tar\.gz")
RES_LINE = re.compile(r'^  resource "([^"]+)" do$')
URL_LINE = re.compile(r'^    url "([^"]+)"$')
SHA_LINE = re.compile(r'^    sha256 "([0-9a-f]{64})"$')
PY_DEP = re.compile(r'^  depends_on "python@(3\.\d+)"$', re.M)
PY_USE = re.compile(r'"python(3\.\d+)"')
TOP_URL = re.compile(r'^  url "([^"]+)"$', re.M)
REVISION = re.compile(r"^  revision (\d+)\n", re.M)
LICENSE = re.compile(r'^  license [^\n]*["\]]\n', re.M)


class Stop(Exception):
    """Something this script will not decide: exit 1, nothing written."""


def norm(name):
    """PEP 503: the name PyPI and a resource go by."""
    return re.sub(r"[-_.]+", "-", name).lower()


def release_of(v):
    """'2.8.1.post2' -> '2.8.1'."""
    return v.split(".post")[0]


def vkey(v):
    """'2.8.0' -> ((2, 8), -1): trailing zeros do not count (2.8 == 2.8.0); a
    .postN release sorts between its release and the next one."""
    parts = [int(x) for x in release_of(v).split(".")]
    while len(parts) > 1 and parts[-1] == 0:
        parts.pop()
    post = v.partition(".post")[2]
    return tuple(parts), int(post) if post else -1


def satisfies(version, spec):
    """Does the final release `version` satisfy the PEP 440 specifier `spec`?"""
    for clause in (c.strip() for c in spec.split(",")):
        if not clause:
            continue
        m = re.fullmatch(r"(~=|==|!=|<=|>=|<|>)\s*(\d+(?:\.\d+)*(?:\.post\d+)?)(\.\*)?", clause)
        if not m:
            raise Stop(f"a version specifier this script cannot evaluate: {clause!r}")
        op, v, star = m.groups()
        if star:
            if op not in ("==", "!=") or release_of(v) != v:
                raise Stop(f"a version specifier this script cannot evaluate: {clause!r}")
            prefix = tuple(int(x) for x in v.split("."))
            have = tuple(int(x) for x in release_of(version).split("."))
            have += (0,) * (len(prefix) - len(have))
            ok = (have[:len(prefix)] == prefix) == (op == "==")
        elif op == "~=":
            if "." not in release_of(v):
                raise Stop(f"a version specifier this script cannot evaluate: {clause!r}")
            ok = vkey(version) >= vkey(v) and satisfies(version, "==" + release_of(v).rsplit(".", 1)[0] + ".*")
        else:
            a, b = vkey(version), vkey(v)
            # >2.8 does not admit 2.8.post1 (PEP 440), >2.8.post1 admits 2.8.post2.
            above = a > b and not (a[0] == b[0] and b[1] == -1)
            ok = {"==": a == b, "!=": a != b, "<=": a <= b, ">=": a >= b, "<": a < b, ">": above}[op]
        if not ok:
            return False
    return True


def marker_applies(marker, python):
    """True or False for a requirement's marker; None for one behind an extra."""
    if "(" in marker or re.search(r"\bor\b", marker):
        raise Stop(f"a marker this script cannot evaluate: {marker!r}")
    clauses = [c.strip() for c in re.split(r"\band\b", marker)]
    if any(re.fullmatch(r"""extra\s*==\s*(["'])[^"']+\1""", c) for c in clauses):
        return None
    env = dict(MARKER_ENV, python_version=python)
    ok = True
    for c in clauses:
        m = re.fullmatch(r"""(\w+)\s*(==|!=|<=|>=|<|>|not in|in)\s*(["'])([^"']*)\3""", c)
        if not m or m.group(1) not in env:
            raise Stop(f"a marker this script cannot evaluate: {marker!r}")
        var, op, _, val = m.groups()
        have = env[var]
        if op == "in":
            ok = ok and have in val
        elif op == "not in":
            ok = ok and have not in val
        elif var == "python_version":
            ok = ok and satisfies(have, op + val)
        elif op in ("==", "!="):
            ok = ok and (have == val) == (op == "==")
        else:
            raise Stop(f"a marker this script cannot evaluate: {marker!r}")
    return ok


def requirement(line):
    """'urllib3<3,>=1.26; extra == "x"' -> (name, specifier, marker or None)."""
    m = re.fullmatch(r"\s*([A-Za-z0-9][A-Za-z0-9._-]*)\s*(\[[^\]]*\])?\s*\(?([^;()@]*?)\)?\s*(?:;\s*(.+?))?\s*", line)
    if not m:
        raise Stop(f"a requirement this script cannot read: {line!r}")
    name, extras, spec, marker = m.groups()
    if extras and (marker is None or marker_applies(marker, "3") is not None):
        raise Stop(f"a requirement with extras: {line!r}")
    return norm(name), spec.strip(), marker


def fetch_json(url, accept="application/json"):
    """GET a JSON document; three tries for what may be transient."""
    req = urllib.request.Request(url, headers={"Accept": accept, "User-Agent": "brew-pypi.py (urllib)"})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code < 500 or attempt == 2:
                raise Stop(f"{url}: HTTP {e.code}") from e
        # A refused or broken connection, a timeout, a body cut short
        # (IncompleteRead, measured 2026-12-15 on PyPI's simple index).
        except (http.client.HTTPException, OSError) as e:
            if attempt == 2:
                raise Stop(f"{url}: {e}") from e
        time.sleep(10 * (attempt + 1))
    raise AssertionError("unreachable")


def simple_index(name):
    return fetch_json(PYPI_SIMPLE.format(name), "application/vnd.pypi.simple.v1+json")


def release_requires(name, version):
    return fetch_json(PYPI_RELEASE.format(name, version))["info"].get("requires_dist") or []


def brew_formula(name):
    return fetch_json(BREW_FORMULA.format(name))


def newest(name, reqs, python, index, now):
    """The release of `name` to install: a dict with version, url, sha256."""
    j = index(name)
    status = (j.get("project-status") or {}).get("status", "active")
    if status != "active":
        raise Stop(f"{name}: PyPI marks the project {status}")
    candidates = []
    for f in j.get("files", []):
        fn = f.get("filename", "")
        if not fn.endswith(".tar.gz"):
            continue
        project, _, version = fn[:-len(".tar.gz")].rpartition("-")
        if norm(project) != name or not FINAL.fullmatch(version) or f.get("yanked"):
            continue
        uploaded = datetime.datetime.fromisoformat(f["upload-time"].replace("Z", "+00:00"))
        if now - uploaded < COOLDOWN:
            continue
        candidates.append((vkey(version), version, f))
    for _, version, f in sorted(candidates, key=lambda c: c[0], reverse=True):
        if not satisfies(python, f.get("requires-python") or ""):
            continue
        if not all(satisfies(version, spec) for spec, _ in reqs):
            continue
        url, sha = f.get("url", ""), (f.get("hashes") or {}).get("sha256", "")
        if not PYPI_URL.fullmatch(url) or not re.fullmatch(r"[0-9a-f]{64}", sha):
            raise Stop(f"{name} {version}: an sdist url or sha256 of another form: {url!r} {sha!r}")
        return {"version": version, "url": url, "sha256": sha}
    wants = ", ".join(f"{spec or 'any'} ({by})" for spec, by in reqs)
    raise Stop(f"{name}: no release older than {COOLDOWN.days} day(s) with an sdist for Python {python} "
               f"satisfies {wants}")


def unreachable(name, pick, reqs, python, j, now):
    """One line for every release of `name` newer than `pick` that only the lack
    of a .tar.gz sdist, or the form of its version, keeps from being picked."""
    releases = {}
    for f in j.get("files", []):
        fn = f.get("filename", "")
        archive = ARCHIVE.fullmatch(fn)
        if archive:
            project, version, takes, on_a_mac = archive[1], archive[2], fn.endswith(".tar.gz"), True
        elif fn.endswith(".whl") and len(fn[:-4].split("-")) >= 5:
            parts = fn[:-4].split("-")
            project, version, takes = parts[0], parts[1], False
            on_a_mac = any(t == "any" or t.startswith("macosx") for t in parts[-1].split("."))
        else:
            continue
        if norm(project) == name and not f.get("yanked"):
            releases.setdefault(version, []).append((f, takes, on_a_mac))
    sdist_times = [f["upload-time"] for f, takes, _ in releases.get(pick["version"], []) if takes]
    out = []
    for version, files in sorted(releases.items()):
        usable = [f for f, _, on_a_mac in files if on_a_mac and satisfies(python, f.get("requires-python") or "")]
        if not usable or PRE.match(version):
            continue
        uploaded = max(f["upload-time"] for f in usable)
        if now - datetime.datetime.fromisoformat(uploaded.replace("Z", "+00:00")) < COOLDOWN:
            continue
        if FINAL.fullmatch(version):
            if vkey(version) <= vkey(pick["version"]) or not all(satisfies(version, s) for s, _ in reqs):
                continue
            if any(takes for _, takes, _ in files):
                continue  # takeable, so the newest release passes it by for its age alone
            why = "it has no .tar.gz sdist"
        else:
            if not sdist_times or uploaded <= max(sdist_times):
                continue
            why = "its version has a form this script cannot compare"
        out.append(f"{name} {version} is not taken (the formula stays at {pick['version']}): {why}")
    return out


def python_for(cfg, current, brew):
    """The Python the first provided formula is built for: the current one while it still is."""
    j = brew(cfg["provided"][0])
    built = sorted({d.split("@", 1)[1] for d in j.get("build_dependencies", []) + j.get("dependencies", [])
                    if re.fullmatch(r"python@3\.\d+", d)}, key=vkey)
    if current in built:
        return current
    if len(built) != 1:
        raise Stop(f"the {cfg['provided'][0]} formula builds for {built or 'no Python'}, not for "
                   f"python@{current}: cannot tell which one to move to")
    return built[0]


def resolve(cfg, python, index, requires, brew, now, skipped=None):
    """-> {name: {version, url, sha256}}, the resources the formula needs.
    `skipped` takes a line for every newer release left behind (unreachable)."""
    pages = {}

    def page(name):
        if name not in pages:
            pages[name] = index(name)
        return pages[name]

    provided = {norm(p): brew(p)["versions"]["stable"] for p in cfg["provided"]}
    wanted = {norm(r): [("", "the formula")] for r in cfg["roots"]}
    queue = list(wanted)
    chosen = {}
    while queue:
        name = queue.pop(0)
        if name in chosen:
            continue
        pick = chosen[name] = newest(name, wanted[name], python, page, now)
        by = f"{name} {pick['version']}"
        for line in requires(name, pick["version"]):
            dep, spec, marker = requirement(line)
            if marker is not None and not marker_applies(marker, python):
                continue
            if dep in provided:
                if not satisfies(provided[dep], spec):
                    raise Stop(f"{by} requires {dep}{spec}; Homebrew's formula is {provided[dep]}")
                continue
            wanted.setdefault(dep, []).append((spec, by))
            if dep not in chosen and dep not in queue:
                queue.append(dep)
    # A requirement found after the package it names was picked.
    for name, reqs in wanted.items():
        for spec, by in reqs:
            if not satisfies(chosen[name]["version"], spec):
                raise Stop(f"{by} requires {name}{spec}, but {chosen[name]['version']} was picked before")
    # Now that every requirement is known.
    if skipped is not None:
        for name, pick in chosen.items():
            skipped += unreachable(name, pick, wanted[name], python, pages[name], now)
    return chosen


def blocks(text):
    """-> [(first line, last line, name, url, sha256)] of the PyPI resources, in file order."""
    lines = text.split("\n")
    out = []
    for i, line in enumerate(lines):
        m = RES_LINE.match(line)
        if not m or i + 1 >= len(lines) or "files.pythonhosted.org" not in lines[i + 1]:
            continue
        u = URL_LINE.match(lines[i + 1])
        s = SHA_LINE.match(lines[i + 2]) if i + 2 < len(lines) else None
        if not (u and PYPI_URL.fullmatch(u.group(1)) and s and i + 3 < len(lines) and lines[i + 3] == "  end"):
            raise Stop(f"line {i + 1}: resource {m.group(1)!r} is not one url, one sha256 and end")
        out.append((i, i + 3, m.group(1), u.group(1), s.group(1)))
    owned = {i + 1 for b in out for i in range(b[0], b[1] + 1)}
    stray = [n for n, line in enumerate(lines, 1) if "files.pythonhosted.org" in line and n not in owned]
    if stray:
        raise Stop(f"line(s) {stray} name PyPI outside a resource block of this script's form")
    return out


def check_form(cfg, text):
    """List of findings: what --write would not have written."""
    out = []
    bl = blocks(text)
    names = [b[2] for b in bl]
    for first, _, name, url, _ in bl:
        project, _, version = PYPI_URL.fullmatch(url).group(1).rpartition("-")
        if norm(project) != name:
            out.append(f"line {first + 1}: resource {name!r} names {project}'s sdist")
        if not FINAL.fullmatch(version):
            out.append(f"line {first + 1}: {name} {version} is not a final release")
    for a, b in zip(bl, bl[1:], strict=False):  # neighbours: one pair fewer than blocks
        if b[0] != a[1] + 2 or text.split("\n")[a[1] + 1] != "":
            out.append(f"line {b[0] + 1}: the PyPI resources are not one run, one blank line apart")
    if names != sorted(set(names)):
        out.append(f"PyPI resources not sorted or not unique: {names}")
    for r in cfg["roots"]:
        if norm(r) not in names:
            out.append(f"no resource for the root {norm(r)}")
    for p in cfg["provided"]:
        if norm(p) in names:
            out.append(f"{norm(p)} is a resource; a formula provides it (depends_on \"{p}\")")
        if not re.search(rf'^  depends_on "{re.escape(p)}"$', text, re.M):
            out.append(f'no depends_on "{p}"')
    deps, uses = PY_DEP.findall(text), PY_USE.findall(text)
    if len(deps) != 1:
        out.append(f'{len(deps)} depends_on "python@3.x" lines, expected 1')
    elif not uses or set(uses) != set(deps):
        out.append(f"python@{deps[0]} in depends_on, python{'/'.join(sorted(set(uses))) or ' nowhere'} in install")
    return out


def rewrite(text, chosen, python):
    """-> the formula with these resources, in name order, on this Python."""
    bl = blocks(text)
    if not bl:
        raise Stop("no PyPI resource to replace: write the first one by hand")
    lines = text.split("\n")
    new = []
    for name in sorted(chosen):
        c = chosen[name]
        new += [f'  resource "{name}" do', f'    url "{c["url"]}"', f'    sha256 "{c["sha256"]}"', "  end", ""]
    lines[bl[0][0]:bl[-1][1] + 1] = new[:-1]
    text = "\n".join(lines)
    old = PY_DEP.findall(text)
    if len(old) != 1:
        raise Stop(f'{len(old)} depends_on "python@3.x" lines, expected 1')
    text = PY_DEP.sub(f'  depends_on "python@{python}"', text)
    return PY_USE.sub(f'"python{python}"', text)


def owned(text):
    """What this script writes: the resources and the Python."""
    return [b[2:] for b in blocks(text)], PY_DEP.findall(text)


def revise(text, base):
    """-> text with the revision the change from `base` (HEAD's formula, or None) calls for."""
    if base is None:
        return text
    base_rev = int((REVISION.findall(base) or ["0"])[0])

    def names(t):
        return [u.rsplit("/", 1)[-1] for u in TOP_URL.findall(t)]
    if names(text) != names(base):
        want = 0
    elif TOP_URL.findall(text) != TOP_URL.findall(base) or owned(text) != owned(base):
        want = base_rev + 1
    else:
        want = base_rev
    text = REVISION.sub("", text)
    if want:
        lic = list(LICENSE.finditer(text))
        if len(lic) != 1:
            raise Stop(f"{len(lic)} one-line license lines: no place for the revision line")
        text = text[:lic[0].end()] + f"  revision {want}\n" + text[lic[0].end():]
    return text


def changes(old, new):
    """Lines that say what moved, for the log and the commit message."""
    def table(t):
        return {b[2]: PYPI_URL.fullmatch(b[3]).group(1).rpartition("-")[2] for b in blocks(t)}
    a, b = table(old), table(new)
    out = [f"{n} {a[n]} -> {b[n]}" for n in sorted(a.keys() & b.keys()) if a[n] != b[n]]
    out += [f"{n} {b[n]} added" for n in sorted(b.keys() - a.keys())]
    out += [f"{n} {a[n]} dropped" for n in sorted(a.keys() - b.keys())]
    pa, pb = PY_DEP.findall(old), PY_DEP.findall(new)
    if pa != pb:
        out.append(f"python@{'/'.join(pa)} -> python@{'/'.join(pb)}")
    ra, rb = REVISION.findall(old), REVISION.findall(new)
    if ra != rb:
        out.append(f"revision {ra[0] if ra else 'none'} -> {rb[0] if rb else 'none'}")
    return out


def committed(path):
    """The formula as HEAD has it, or None for a new one."""
    r = subprocess.run(["git", "show", f"HEAD:{path}"], capture_output=True, text=True)
    return r.stdout if r.returncode == 0 else None


def main(argv):
    if len(argv) < 2 or argv[1] not in ("--check", "--write"):
        print(__doc__.split("\n\n")[0], file=sys.stderr)
        return 2
    mode, names = argv[1], argv[2:]
    os.chdir(subprocess.run(["git", "-C", os.path.dirname(os.path.abspath(__file__)), "rev-parse",
                             "--show-toplevel"], check=True, capture_output=True, text=True).stdout.strip())
    if mode == "--write" and not names:
        print("--write needs at least one formula name", file=sys.stderr)
        return 2
    if mode == "--check":
        # A formula with PyPI resources this script does not know would never move.
        with_pypi = sorted(f[:-3] for f in os.listdir("Formula")
                           if f.endswith(".rb") and "files.pythonhosted.org" in open(f"Formula/{f}", encoding="utf-8").read())
        if with_pypi != sorted(FORMULAE):
            print(f"STALE: Formula/ has PyPI resources in {with_pypi}, this script knows {sorted(FORMULAE)}")
            return 1
        names = names or sorted(FORMULAE)
    rc = 0
    for name in names:
        if name not in FORMULAE:
            print(f"unknown formula {name}", file=sys.stderr)
            return 2
        cfg, path = FORMULAE[name], f"Formula/{name}.rb"
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
        try:
            if mode == "--check":
                for finding in check_form(cfg, text):
                    print(f"STALE: {path}: {finding}")
                    rc = 1
                continue
            python = python_for(cfg, PY_DEP.findall(text)[0] if PY_DEP.findall(text) else "", brew_formula)
            now = datetime.datetime.now(datetime.timezone.utc)
            skipped = []
            chosen = resolve(cfg, python, simple_index, release_requires, brew_formula, now, skipped)
            new = revise(rewrite(text, chosen, python), committed(path))
            left = check_form(cfg, new)
            if left:
                raise AssertionError(f"the rewrite is not in the form --check wants: {left}")
        except Stop as e:
            print(f"brew-pypi: {path}: {e}", file=sys.stderr)
            return 1
        if new == text:
            print(f"{path}: PyPI resources already the newest" + (" it can take" if skipped else ""))
        else:
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(new)
            for line in changes(text, new):
                print(f"{path}: {line}")
        # After the write: what can move does, and the run is red for the rest.
        for line in skipped:
            print(f"brew-pypi: {path}: {line}", file=sys.stderr)
            rc = 1
    if mode == "--check" and rc == 0:
        print(f"brew-pypi --check: {len(names)} formula(e) with PyPI resources in the form --write writes")
    return rc


if __name__ == "__main__":
    sys.exit(main(sys.argv))

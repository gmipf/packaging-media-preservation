#!/usr/bin/env python3
"""mpf-pins.py -- the six MPF zips we repackage, pinned by sha256 in all three recipes.

mpf repackages MPF's rolling release: six zips, MPF.{Check,CLI,Avalonia} for
linux-x64 and linux-arm64, behind one tag that every MPF commit moves. Two gaps
follow from how MPF publishes it (.github/workflows/build_and_test.yml, read
2026-11-17): "Update rolling tag" runs BEFORE "Upload to rolling", so for some
minutes the tag names the new commit while the release still holds the old zips,
or a mix; and every later rebuild (copr-reconcile, OBS's daily service run)
downloads what is there THEN, under the version written earlier.

So the zips are taken only from MPF's own run for exactly the commit the tag
names, and the recipes carry the sha256 of each one: both specs check it in
%prep, debian/rules before it unpacks anything. A zip that is not the one taken
fails the build instead of shipping under the wrong version.

  mpf-pins.py check
      offline: the Fedora spec, the openSUSE spec and debian/rules carry the
      same well-formed pins (lint.sh).
  mpf-pins.py current <net> <cfg>
      do the zips on the rolling release still match the pins?
      0 yes · 10 no, MPF uploaded others for the same commit · 1 cannot tell.
  mpf-pins.py fetchable
      may OBS re-run mpf's source services now (obs-trigger.yml)? They download
      the zips by name, whatever is on the release at that moment, and the
      build then checks them against the pins.
      0 yes: the rolling tag still names the commit we ship and the release
      still carries the six pinned zips · 10 no: the tag moved (an upload is
      coming or under way) or a zip is other, missing or listed without a
      digest; watch-mpf-rolling has something to take or to report · 1 cannot
      tell (GitHub unreadable, the recipes inconsistent).
  mpf-pins.py building <sha>
      is MPF's "Build and Test" run for commit <sha> still going, so that the
      rolling release may hold only part of its zips (watch-mpf-rolling.yml asks
      this when a set is incomplete)?
      75 yes · 0 no · 1 cannot tell.
  mpf-pins.py take <sha> <net> <cfg> <dir>
      take the zips of MPF commit <sha>, the six Linux ones and the six macOS
      ones of mpf-cli, mpf-check and the GUI: only once MPF's "Build and Test" run for
      that commit has completed with success, and only if every zip was
      uploaded while that run ran. Downloads them into <dir>, checks each
      against the sha256 digest GitHub lists, measures which glibc the bundled
      libGrindCore needs against the wrappers' EL8 guard (grind_glibc in
      ubuntu/mpf/debian/mpf-wrapper.in), then writes the Linux pins.
      0 written · 3 written, but the guard asks for more glibc than MPF now
      needs (a session lowers or removes it) · 75 not yet: MPF's run is still
      going, or the tag moved while this read the release · 1 refused, nothing
      written · 2 usage.
  mpf-pins.py mirror <dir>
      copy the six macOS zips `take` left in <dir> to this repository's
      release mpf-osx-<mpfsnap> (mpfsnap, mpfnet and mpfcfg from the Fedora
      spec, so run it after the spec is bumped). Formula/mpf.rb and
      Casks/mpf-gui.rb name these copies: MPF's own URL serves whatever MPF
      built last, so a checksum on it breaks with every MPF build. A file
      missing from the release (an earlier run died, or the release is older
      than the GUI zips in it) is uploaded; one that is there with other bytes
      is never replaced. GitHub lists new uploads late, so the release is read
      again for up to {settle} s before a file counts as missing. 0 the release
      holds exactly these six files · 1 refused.
  mpf-pins.py prune
      delete the oldest mpf-osx-* releases, keeping the newest {keep} and every
      one a formula or cask of this tap names. 0 done · 1 refused, nothing
      deleted.

Debian carries one pin the specs do not. MPF.Check for linux-x64 is the .orig
tarball there, so dpkg-source has unpacked it before debian/rules runs and the
zip itself is not in the tree: debian/rules checks the MPF.Check binary from it
instead (MPF_SHA256_Check_x64_binary).

The macOS zips are not pinned in a recipe: Formula/mpf.rb and Casks/mpf-gui.rb
name this repository's copies, and scripts/brew-sync.py writes their sha256
there.
"""
import hashlib
import http.client
import json
import os
import pathlib
import re
import struct
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request
import zipfile
from datetime import datetime, timezone

ROOT = pathlib.Path(__file__).resolve().parent.parent
FEDORA = "fedora/mpf/mpf.spec"
OPENSUSE = "opensuse/mpf/mpf.spec"
RULES = "ubuntu/mpf/debian/rules"
TEMPLATE = "ubuntu/mpf/debian/mpf-wrapper.in"
MARKER = "fedora/mpf/.rolling-sha"  # the MPF commit the recipes ship
REPO = "SabreTools/MPF"
WORKFLOW = "build_and_test.yml"
# GitHub cancels a job after six hours; a run "in progress" for longer is stuck.
STUCK_SECONDS = 6 * 3600
EL8_GLIBC = 28

# (tool in the asset name, key in the spec macros, the single-file bundle in the zip)
TOOLS = (("Check", "check", "MPF.Check"), ("CLI", "cli", "MPF.CLI"), ("Avalonia", "gui", "MPF"))
RIDS = ("x64", "arm64")
KEYS = [(t, r) for t, _, _ in TOOLS for r in RIDS]
SPEC_KEY = {t: k for t, k, _ in TOOLS}
BUNDLE = {t: b for t, _, b in TOOLS}
DEB_BINARY = ("Check", "x64")  # in Debian the .orig tarball: pinned by its binary
# The macOS zips the tap installs: Check and CLI in Formula/mpf.rb, Avalonia in Casks/mpf-gui.rb.
OSX_KEYS = [(t, r) for t, _, _ in TOOLS for r in RIDS]
OWN = "gmipf/packaging-media-preservation"
FORMULA = "Formula/mpf.rb"
MIRROR_RE = re.compile(r"mpf-osx-[0-9]{14}\.[0-9a-f]{8}")
# A cask cannot name the release literally (`brew audit` wants the version in its url), so it
# names it through its version "<mpfver>,<mpfsnap>"; prune reads that form and no other.
MIRROR_TEMPLATE = "/releases/download/mpf-osx-#{version.csv.second}/"
CASK_SNAP_RE = re.compile(r'^[ \t]*version "[^",]+,([0-9]{14}\.[0-9a-f]{8})"[ \t]*$', re.M)
MIRROR_KEEP = 10
# GitHub lists a release's new assets late. Run 46950048638 uploaded six (19:18:34Z to 19:19:01Z) and
# read the release list at 19:19:02Z: none of them in it; a later read had all six, with digests. The
# check after the uploads waits these seconds between reads before it calls a file missing.
MIRROR_SETTLE = (5, 10, 15, 30, 60)
SNAP_RE = re.compile(r"^%global[ \t]+mpfsnap[ \t]+([0-9]{14}\.[0-9a-f]{8})[ \t]*$", re.M)

SPEC_RE = re.compile(r"^%global[ \t]+mpfsha_(check|cli|gui)_(x64|arm64)[ \t]+(\S*)[ \t]*$", re.M)
MACRO_RE = re.compile(r"^%global[ \t]+mpf(net|cfg)[ \t]+(\S+)[ \t]*$", re.M)
RULES_RE = re.compile(r"^MPF_SHA256_(Check|CLI|Avalonia)_(x64|arm64)(_binary)?[ \t]*:=[ \t]*(\S*)[ \t]*$", re.M)
HEX = re.compile(r"[0-9a-f]{64}")
WAIT, REFUSED, OBSOLETE, CHANGED = 75, 1, 3, 10


def asset(tool, rid, net, cfg):
    return f"MPF.{tool}_{net}_linux-{rid}_{cfg}.zip"


def osx_asset(tool, rid, net, cfg):
    return f"MPF.{tool}_{net}_osx-{rid}_{cfg}.zip"


def error(msg):
    print(f"::error::{msg}")


# ------------------------------------------------------------------ recipes

def read_spec(text):
    pins, dup = {}, []
    by_key = {k: t for t, k, _ in TOOLS}
    for key, rid, value in SPEC_RE.findall(text):
        k = (by_key[key], rid)
        if k in pins:
            dup.append(k)
        pins[k] = value
    return pins, dup


def read_rules(text):
    zips, binary, dup, stray = {}, None, [], []
    for tool, rid, is_bin, value in RULES_RE.findall(text):
        k = (tool, rid)
        if is_bin:
            if k != DEB_BINARY:
                stray.append(f"MPF_SHA256_{tool}_{rid}_binary")
            elif binary is not None:
                dup.append(f"MPF_SHA256_{tool}_{rid}_binary")
            binary = value
        elif k == DEB_BINARY:
            stray.append(f"MPF_SHA256_{tool}_{rid} (its zip is the .orig tarball here; "
                         f"pin the binary as MPF_SHA256_{tool}_{rid}_binary)")
        else:
            if k in zips:
                dup.append(f"MPF_SHA256_{tool}_{rid}")
            zips[k] = value
    return zips, binary, dup, stray


def check(root):
    """Problems with the pins in the three recipes; empty = consistent."""
    probs = []
    specs = {}
    for rel in (FEDORA, OPENSUSE):
        pins, dup = read_spec((root / rel).read_text())
        specs[rel] = pins
        for t, r in dup:
            probs.append(f"{rel}: mpfsha_{SPEC_KEY[t]}_{r} is set twice")
        for t, r in KEYS:
            v = pins.get((t, r))
            if v is None:
                probs.append(f"{rel}: no %global mpfsha_{SPEC_KEY[t]}_{r}")
            elif not HEX.fullmatch(v):
                probs.append(f"{rel}: mpfsha_{SPEC_KEY[t]}_{r} is not a sha256 ({v!r})")
    fed = specs[FEDORA]
    for k in KEYS:
        if k in fed and k in specs[OPENSUSE] and fed[k] != specs[OPENSUSE][k]:
            probs.append(f"{OPENSUSE}: mpfsha_{SPEC_KEY[k[0]]}_{k[1]} differs from {FEDORA}")
    zips, binary, dup, stray = read_rules((root / RULES).read_text())
    probs += [f"{RULES}: {d} is set twice" for d in dup]
    probs += [f"{RULES}: unexpected {s}" for s in stray]
    for t, r in KEYS:
        if (t, r) == DEB_BINARY:
            continue
        v = zips.get((t, r))
        if v is None:
            probs.append(f"{RULES}: no MPF_SHA256_{t}_{r}")
        elif v != fed.get((t, r)):
            probs.append(f"{RULES}: MPF_SHA256_{t}_{r} differs from mpfsha_{SPEC_KEY[t]}_{r} in {FEDORA}")
    if binary is None:
        probs.append(f"{RULES}: no MPF_SHA256_{DEB_BINARY[0]}_{DEB_BINARY[1]}_binary")
    elif not HEX.fullmatch(binary):
        probs.append(f"{RULES}: MPF_SHA256_{DEB_BINARY[0]}_{DEB_BINARY[1]}_binary is not a sha256 ({binary!r})")
    return probs


def _set(text, pattern, value, where):
    new, n = re.subn(pattern, lambda m: m.group(1) + value + m.group(2), text, flags=re.M)
    if n != 1:
        raise SystemExit(f"{where}: expected one line matching {pattern!r}, found {n}")
    return new


def write(root, zips, binary):
    """Write the six zip pins into both specs and debian/rules, plus Debian's binary pin."""
    for rel in (FEDORA, OPENSUSE):
        p = root / rel
        text = p.read_text()
        for t, r in KEYS:
            text = _set(text, rf"^(%global[ \t]+mpfsha_{SPEC_KEY[t]}_{r}[ \t]+)\S*([ \t]*)$", zips[(t, r)], rel)
        p.write_text(text)
    p = root / RULES
    text = p.read_text()
    for t, r in KEYS:
        if (t, r) != DEB_BINARY:
            text = _set(text, rf"^(MPF_SHA256_{t}_{r}[ \t]*:=[ \t]*)\S*([ \t]*)$", zips[(t, r)], RULES)
    t, r = DEB_BINARY
    text = _set(text, rf"^(MPF_SHA256_{t}_{r}_binary[ \t]*:=[ \t]*)\S*([ \t]*)$", binary, RULES)
    p.write_text(text)
    probs = check(root)
    if probs or read_spec((root / FEDORA).read_text())[0] != zips:
        raise SystemExit("pins did not land:\n  " + "\n  ".join(probs or ["values differ after writing"]))


def guard_glibc(root):
    m = re.search(r"^grind_glibc=(\d+)$", (root / TEMPLATE).read_text(), re.M)
    return int(m.group(1)) if m else None


# ----------------------------------------------------------------- binaries

def _readelf(flag, path):
    r = subprocess.run(["readelf", "-W", flag, str(path)], capture_output=True, text=True,
                       env={**os.environ, "LC_ALL": "C"}, check=False)
    return r.stdout


# grind_need's answer for a zip that does not hold the program at all (MPF a2de6a8b,
# 2026-12-04: its trimmed publish failed, the run still ended 'success').
NO_PROGRAM = "no program"


def grind_need(zip_path, member):
    """Highest GLIBC_2.<n> the libGrindCore.so inside the bundle needs; None if there is none,
    NO_PROGRAM if the zip has no bundle to look in.

    The bundle is a .NET single-file host with its native libraries appended.
    Each embedded ELF is cut out by its own header (section headers end it) and
    asked for its SONAME; readelf reads x86-64 and aarch64 alike.
    """
    with zipfile.ZipFile(zip_path) as z:
        try:
            data = z.read(member)
        except KeyError:
            return NO_PROGRAM
    with tempfile.TemporaryDirectory() as td:
        elf = pathlib.Path(td) / "embedded.so"
        for m in re.finditer(rb"\x7fELF\x02\x01\x01", data):
            o = m.start()
            if o + 0x40 > len(data):
                continue
            (shoff,) = struct.unpack_from("<Q", data, o + 0x28)
            shentsize, shnum = struct.unpack_from("<HH", data, o + 0x3A)
            size = shoff + shentsize * shnum
            if size <= 0x40 or o + size > len(data):
                continue
            elf.write_bytes(data[o:o + size])
            if "Library soname: [libGrindCore.so]" not in _readelf("-d", elf):
                continue
            need = [int(n) for n in re.findall(r"\bGLIBC_2\.(\d+)", _readelf("-V", elf))]
            return max(need) if need else None
    return None


def member_sha(zip_path, member):
    with zipfile.ZipFile(zip_path) as z:
        return hashlib.sha256(z.read(member)).hexdigest()


# ------------------------------------------------------------------- GitHub

ATTEMPTS = 4


class Truncated(http.client.HTTPException):
    pass


def retrying(what, fn):
    """fn(), again after 5, 10 and 15 s while the failure may pass by itself: no
    answer, a timeout, a cut body, a 5xx or 429 (as completions/gen.py fetch).
    Run 50433299609 (2026-12-19) ended on one TLS handshake that timed out."""
    for attempt in range(ATTEMPTS):
        time.sleep(5 * attempt)
        try:
            return fn()
        except (OSError, http.client.HTTPException) as e:  # HTTPError and URLError are OSErrors
            code = getattr(e, "code", None)
            if attempt == ATTEMPTS - 1 or (code is not None and code < 500 and code != 429):
                raise
            print(f"{what}: {e} -- trying again", file=sys.stderr)

class GitHub:
    """The four reads `take` and `current` need; tests pass their own."""

    def _get(self, path):
        req = urllib.request.Request(f"https://api.github.com/{path}", headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": "packaging-media-preservation-mpf-pins"})
        token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
        if token:
            req.add_header("Authorization", f"Bearer {token}")

        def once():
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.load(r)
        return retrying(path, once)

    def tag_sha(self):
        return self._get(f"repos/{REPO}/git/refs/tags/rolling")["object"]["sha"]

    def release(self):
        return self._get(f"repos/{REPO}/releases/tags/rolling")

    def runs(self, sha):
        return self._get(f"repos/{REPO}/actions/workflows/{WORKFLOW}/runs"
                         f"?head_sha={sha}&event=push&per_page=50")["workflow_runs"]

    def download(self, url, dest):
        req = urllib.request.Request(url, headers={"User-Agent": "packaging-media-preservation-mpf-pins"})

        def once():
            h, got = hashlib.sha256(), 0
            with urllib.request.urlopen(req, timeout=300) as r, open(dest, "wb") as f:
                length = r.headers.get("Content-Length")
                while chunk := r.read(1 << 20):
                    h.update(chunk)
                    f.write(chunk)
                    got += len(chunk)
            # read(n) just ends when the connection closes early.
            if length is not None and got != int(length):
                raise Truncated(f"{got} of the {length} bytes announced")
            return h.hexdigest()
        return retrying(url, once)


class Mirror:
    """This repository's own releases, which `mirror` and `prune` write; tests pass their own."""

    def __init__(self, repo=OWN):
        self.repo = repo

    def _call(self, method, url, data=None, ctype="application/json"):
        if data is not None and not isinstance(data, bytes):
            data = json.dumps(data).encode()
        req = urllib.request.Request(url, data=data, method=method, headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": "packaging-media-preservation-mpf-pins"})
        if data is not None:
            req.add_header("Content-Type", ctype)
        token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
        if token:
            req.add_header("Authorization", f"Bearer {token}")

        def once():
            with urllib.request.urlopen(req, timeout=600) as r:
                body = r.read()
            return json.loads(body) if body else None
        # A POST or DELETE that may have arrived is not sent again.
        return retrying(url, once) if method == "GET" else once()

    def releases(self):
        out, page = [], 1
        while True:
            got = self._call("GET", f"https://api.github.com/repos/{self.repo}/releases?per_page=100&page={page}")
            out += got
            if len(got) < 100:
                return out
            page += 1

    def create(self, tag, title, notes):
        return self._call("POST", f"https://api.github.com/repos/{self.repo}/releases", {
            "tag_name": tag, "target_commitish": "main", "name": title, "body": notes,
            "make_latest": "false"})

    def upload(self, rel, path):
        name = urllib.parse.quote(path.name)
        return self._call("POST", f"https://uploads.github.com/repos/{self.repo}/releases/{rel['id']}/assets"
                          f"?name={name}", path.read_bytes(), "application/zip")

    def delete_asset(self, a):
        self._call("DELETE", f"https://api.github.com/repos/{self.repo}/releases/assets/{a['id']}")

    def delete(self, rel):
        self._call("DELETE", f"https://api.github.com/repos/{self.repo}/releases/{rel['id']}")
        self._call("DELETE", f"https://api.github.com/repos/{self.repo}/git/refs/tags/{rel['tag_name']}")


def _when(stamp):
    return datetime.fromisoformat(stamp.replace("Z", "+00:00"))


def _digest(a):
    d = (a or {}).get("digest") or ""
    return d[7:] if d.startswith("sha256:") and HEX.fullmatch(d[7:]) else None


def mpf_run(gh, sha):
    """MPF's newest push run of its Build and Test workflow on master for this commit, or None."""
    runs = [r for r in gh.runs(sha) if r.get("head_branch") == "master" and r.get("event") == "push"]
    return max(runs, key=lambda r: (r["created_at"], r["id"])) if runs else None


def run_started(run):
    return run.get("run_started_at") or run["created_at"]


def stuck(run, now):
    return (now - _when(run_started(run))).total_seconds() > STUCK_SECONDS


# ---------------------------------------------------------------- commands

def take(gh, root, sha, net, cfg, outdir, now=None, need_of=grind_need):
    now = now or datetime.now(timezone.utc)
    short = sha[:8]
    run = mpf_run(gh, sha)
    if run is None:
        error(f"MPF has no '{WORKFLOW}' push run on master for {short}, the commit its rolling tag "
              f"names: nothing proves that the zips there were built from it. Not taken.")
        return REFUSED
    url = run.get("html_url", "")
    started = run_started(run)
    if run["status"] != "completed":
        if stuck(run, now):
            error(f"MPF's Build and Test run for {short} has been '{run['status']}' since {started} "
                  f"({url}): it never finished uploading. Not taken.")
            return REFUSED
        print(f"MPF's Build and Test run for {short} is still '{run['status']}' ({url}); its zips are "
              f"not all uploaded yet. A later run takes them.")
        return WAIT
    if run["conclusion"] != "success":
        error(f"MPF's Build and Test run for {short} ended '{run['conclusion']}' ({url}); the rolling "
              f"release may hold a partial upload. Not taken; mpf moves by itself once MPF publishes "
              f"a commit whose run succeeds.")
        return REFUSED
    ended = run["updated_at"]

    by_name = {a.get("name"): a for a in gh.release().get("assets", [])}
    probs, want = [], {}
    names = [asset(t, r, net, cfg) for t, r in KEYS] + [osx_asset(t, r, net, cfg) for t, r in OSX_KEYS]
    for name in names:
        a = by_name.get(name)
        if a is None:
            probs.append(f"{name}: not on the release")
            continue
        if a.get("state") != "uploaded":
            probs.append(f"{name}: state '{a.get('state')}'")
        up = a.get("updated_at") or ""
        if not up or not _when(started) <= _when(up) <= _when(ended):
            probs.append(f"{name}: uploaded {up or '(no time)'}, not during MPF's run for {short} "
                         f"({started} .. {ended})")
        digest = _digest(a)
        if digest is None:
            probs.append(f"{name}: GitHub lists no sha256 digest for it")
        want[name] = (a.get("browser_download_url"), digest)
    if not probs:
        outdir.mkdir(parents=True, exist_ok=True)
        for name in names:
            link, digest = want[name]
            got = gh.download(link, outdir / name)
            if got != digest:
                probs.append(f"{name}: downloaded sha256 {got} is not the digest GitHub lists ({digest})")
    moved = gh.tag_sha()
    if moved != sha:
        print(f"MPF's rolling tag moved from {short} to {moved[:8]} while this read the release; "
              f"a later run takes the new commit.")
        return WAIT
    if probs:
        error(f"The zips on MPF's rolling release are not the ones its run for {short} built "
              f"({url}). Not taken:\n  " + "\n  ".join(probs))
        return REFUSED

    guard = guard_glibc(root)
    if guard is None:
        error(f"{TEMPLATE} has no grind_glibc= line: the EL8 guard cannot be checked. Not taken.")
        return REFUSED
    linux = {k: asset(*k, net, cfg) for k in KEYS}
    needs = {k: need_of(outdir / linux[k], BUNDLE[k[0]]) for k in KEYS}
    empty = [f"{linux[k]} has no {BUNDLE[k[0]]}" for k, v in needs.items() if v == NO_PROGRAM]
    if empty:
        error(f"MPF {short}'s zips do not hold the program: {'; '.join(empty)}. Its run ended "
              f"'success' ({url}), so read its publish step: a failed publish there still zips what "
              f"lies around it. Not taken; mpf moves by itself once MPF uploads zips with the "
              f"program in them.")
        return REFUSED
    blind = [linux[k] for k, v in needs.items() if v is None]
    if blind:
        error(f"No libGrindCore.so with a GLIBC_2.x need found in {', '.join(blind)} (MPF {short}). "
              f"MPF compresses its logs with it, and the wrappers' guard (grind_glibc={guard} in "
              f"{TEMPLATE}) is measured against it: read what MPF uses now before taking this build. "
              f"Not taken.")
        return REFUSED
    top = max(needs.values())
    shown = ", ".join(f"{linux[k]} 2.{v}" for k, v in needs.items())
    if top > guard:
        gap = f"2.{guard}" if top - 1 == guard else f"2.{guard} to 2.{top - 1}"
        error(f"libGrindCore in MPF {short} needs glibc 2.{top}, but the wrappers' guard assumes "
              f"2.{guard} (grind_glibc in {TEMPLATE}): on glibc {gap} MPF would "
              f"write empty log archives and extract them as 0-byte files, unguarded. Not taken. "
              f"Raise grind_glibc to {top}, run scripts/mpf-wrapper-sync.py write, and update the "
              f"texts that name 2.{guard} (docs/how-it-works.md, docs/descriptions/). Measured: {shown}.")
        return REFUSED

    write(root, {k: want[linux[k]][1] for k in KEYS},
          member_sha(outdir / linux[DEB_BINARY], BUNDLE[DEB_BINARY[0]]))
    print(f"Pinned the six Linux zips of MPF {short} and took its six macOS zips (run {url}); "
          f"libGrindCore needs glibc 2.{top}.")
    if top < guard:
        todo = (f"remove the MPF-GLIBC-GUARD blocks from {TEMPLATE}" if top <= EL8_GLIBC
                else f"lower grind_glibc in {TEMPLATE} to {top}")
        error(f"libGrindCore in MPF {short} needs only glibc 2.{top}, the wrappers' guard still asks "
              f"for 2.{guard}: it refuses log archives on systems where MPF can read them. MPF was "
              f"packaged anyway. A session should {todo}, run scripts/mpf-wrapper-sync.py write, and "
              f"update the texts that name 2.{guard}. Measured: {shown}.")
        return OBSOLETE
    return 0


def building(gh, sha, now=None):
    """Is MPF still building this commit, so that its zips may be half uploaded?
    75 yes · 0 no (the run is over, stuck, or there is none) · 1 cannot tell."""
    now = now or datetime.now(timezone.utc)
    try:
        run = mpf_run(gh, sha)
    except (OSError, ValueError, KeyError, http.client.HTTPException) as e:
        error(f"MPF's runs for {sha[:8]} could not be read ({e}): whether its zips are still uploading "
              f"cannot be told.")
        return REFUSED
    if run and run["status"] != "completed" and not stuck(run, now):
        print(f"MPF's Build and Test run for {sha[:8]} is still '{run['status']}' ({run.get('html_url', '')}); "
              f"its zips are not all uploaded yet. A later run looks again.")
        return WAIT
    print(f"No run of MPF for {sha[:8]} is still going.")
    return 0


def current(gh, root, net, cfg):
    probs = check(root)
    if probs:
        error("The mpf pins are inconsistent:\n  " + "\n  ".join(probs))
        return REFUSED
    pins = read_spec((root / FEDORA).read_text())[0]
    by_name = {a.get("name"): a for a in gh.release().get("assets", [])}
    differ = []
    for t, r in KEYS:
        name = asset(t, r, net, cfg)
        digest = _digest(by_name.get(name))
        if digest is None:
            error(f"{name}: GitHub lists no sha256 digest for it, so whether it is still the zip we "
                  f"pinned cannot be told.")
            return REFUSED
        if digest != pins[(t, r)]:
            differ.append(name)
    if differ:
        print(f"MPF uploaded other zips for the commit we ship: {', '.join(differ)}.")
        return CHANGED
    print("The six zips on MPF's rolling release are the ones pinned.")
    return 0


def fetchable(gh, root):
    """May OBS fetch mpf's zips now? Asked by obs-trigger.yml before every refresh.

    OBS's download_files fetches each zip by its name on the rolling release,
    whatever MPF uploaded there last, and %prep / debian/rules then check it
    against the pins. A refresh after MPF published a new rolling build but
    before watch-mpf-rolling took it therefore failed every mpf build on OBS
    ("checksums did NOT match", 25./26.11. and 01.12.2026) until the watcher
    ran, which GitHub starts hours late. So the refresh is skipped unless the
    fetch would get exactly the pinned zips, and the watcher is woken instead.
    The tag is asked as well as the digests: MPF moves it BEFORE it uploads, so
    a moved tag means other zips are coming even while the old ones still match.
    """
    probs = check(root)
    if probs:
        error("The mpf pins are inconsistent:\n  " + "\n  ".join(probs))
        return REFUSED
    spec = (root / OPENSUSE).read_text()
    macros = dict(MACRO_RE.findall(spec))
    marker = root / MARKER
    pinned = marker.read_text().strip() if marker.is_file() else ""
    if set(macros) != {"net", "cfg"} or not re.fullmatch(r"[0-9a-f]{40}", pinned):
        error(f"{OPENSUSE} names no single %global mpfnet / mpfcfg, or {MARKER} holds no commit "
              f"({pinned!r}): which zips a refresh fetches cannot be told.")
        return REFUSED
    pins = read_spec(spec)[0]
    try:
        tag = gh.tag_sha()
        assets = gh.release().get("assets", [])
    except (OSError, ValueError, KeyError, http.client.HTTPException) as e:
        error(f"MPF's rolling release could not be read ({e}): whether a refresh would fetch the "
              f"pinned zips cannot be told.")
        return REFUSED
    if tag != pinned:
        print(f"MPF's rolling tag names {tag[:8]}, the recipes pin {pinned[:8]}: other zips are on the "
              f"release or on their way.")
        return CHANGED
    by_name = {a.get("name"): a for a in assets}
    off = []
    for t, r in KEYS:
        name = asset(t, r, macros["net"], macros["cfg"])
        a = by_name.get(name)
        if a is None or a.get("state") != "uploaded" or _digest(a) != pins[(t, r)]:
            off.append(name)
    if off:
        print(f"MPF's rolling tag still names {pinned[:8]}, but these zips on the release are not the "
              f"pinned ones (other, missing, or listed without a digest): {', '.join(off)}.")
        return CHANGED
    print(f"MPF's rolling release still carries the six pinned zips of {pinned[:8]}.")
    return 0


def file_sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(1 << 20):
            h.update(chunk)
    return h.hexdigest()


def mirror(m, root, outdir, sleep=time.sleep):
    """Give this repository's release mpf-osx-<mpfsnap> exactly the six macOS zips in outdir."""
    spec = (root / FEDORA).read_text()
    macros = dict(MACRO_RE.findall(spec))
    snaps = SNAP_RE.findall(spec)
    marker = root / MARKER
    commit = marker.read_text().strip() if marker.is_file() else ""
    if set(macros) != {"net", "cfg"} or len(snaps) != 1 or not re.fullmatch(r"[0-9a-f]{40}", commit):
        error(f"{FEDORA} names no single mpfsnap / mpfnet / mpfcfg, or {MARKER} holds no commit: which "
              f"release the formula will name cannot be told. Nothing mirrored.")
        return REFUSED
    tag = f"mpf-osx-{snaps[0]}"
    files = {}
    for t, r in OSX_KEYS:
        path = outdir / osx_asset(t, r, macros["net"], macros["cfg"])
        if not path.is_file():
            error(f"{path.name} is not in {outdir}: `take` fetches it with the Linux zips. Nothing mirrored.")
            return REFUSED
        files[path.name] = (path, file_sha(path))

    rel = next((x for x in m.releases() if x.get("tag_name") == tag), None)
    if rel is None:
        rel = m.create(tag, f"mpf {snaps[0]} -- macOS builds", (
            f"Build input, not a download for users. Byte-identical copies of the macOS zips "
            f"{REPO} published under its rolling tag for commit {commit} (snapshot {snaps[0]}). MPF "
            f"replaces the files under rolling with every build, so a checksum on its own URL would "
            f"break with the next one; {FORMULA} and Casks/mpf-gui.rb name these copies instead. Each file's sha256 "
            f"equals the digest MPF's release listed for it (scripts/mpf-pins.py take)."))
        print(f"Created the release {tag}.")
    elif rel.get("draft"):
        error(f"The release {tag} is a draft: this script never makes one, so someone did by hand. "
              f"Nothing mirrored.")
        return REFUSED
    have = {a.get("name"): a for a in rel.get("assets", [])}
    extra = sorted(set(have) - set(files))
    if extra:
        error(f"The release {tag} holds files this script does not put there: {', '.join(extra)}. "
              f"Nothing mirrored.")
        return REFUSED
    for name, (path, _) in files.items():
        a = have.get(name)
        if a is not None and a.get("state") != "uploaded":
            print(f"{name}: an unfinished upload ('{a.get('state')}') from an earlier run, replaced.")
            m.delete_asset(a)
            a = None
        if a is None:
            m.upload(rel, path)
            print(f"{name}: uploaded.")
    # What GitHub lists now, not what the uploads answered. A file not (yet) listed in full may
    # still turn up (MIRROR_SETTLE); other bytes or a foreign file never do.
    for wait in (*MIRROR_SETTLE, None):
        rel = next((x for x in m.releases() if x.get("tag_name") == tag), {})
        listed = {a.get("name"): a for a in rel.get("assets", [])}
        late, wrong = [], []
        for name, (_, digest) in files.items():
            a, got = listed.get(name), _digest(listed.get(name))
            if a is None:
                late.append(f"{name}: not listed")
            elif a.get("state") != "uploaded":
                late.append(f"{name}: not fully uploaded ('{a.get('state')}')")
            elif got is None:
                late.append(f"{name}: GitHub lists no sha256 digest for it")
            elif got != digest:
                wrong.append(f"{name}: the release holds sha256 {got}, MPF built {digest}")
        extra = sorted(set(listed) - set(files))
        if extra:
            wrong.append(f"the release also lists {', '.join(extra)}")
        if wrong or not late or wait is None:
            break
        sleep(wait)
    if wrong:
        error(f"The release {tag} holds other files than the six macOS zips `take` checked. It is "
              f"never overwritten: a session finds out why, deletes it, and the next run makes it "
              f"again.\n  " + "\n  ".join(wrong + late))
        return REFUSED
    if late:
        error(f"GitHub still lists the release {tag} without all six macOS zips, {sum(MIRROR_SETTLE)} s "
              f"after the uploads. Nothing is committed; the next run uploads what is missing, "
              f"replaces what is unfinished, and checks again.\n  " + "\n  ".join(late))
        return REFUSED
    print(f"The release {tag} holds the six macOS zips of MPF {commit[:8]}, byte for byte.")
    return 0


def named_mirrors(root):
    """The mpf-osx-* releases the tap's formulae and casks name, and what could not be read."""
    named, probs = set(), []
    if not (root / FORMULA).is_file():
        probs.append(f"{FORMULA} is missing")
    for path in sorted((root / "Formula").glob("*.rb")) + sorted((root / "Casks").glob("*.rb")):
        rel, text = path.relative_to(root), path.read_text()
        found = set(re.findall(r"/releases/download/(" + MIRROR_RE.pattern + r")/", text))
        if rel.as_posix() == FORMULA and not found:
            probs.append(f"{FORMULA} names no mpf-osx-* release")
        if "mpf-osx-#{" in text:
            snaps = CASK_SNAP_RE.findall(text)
            if MIRROR_TEMPLATE not in text or len(snaps) != 1:
                probs.append(f"{rel} names an mpf-osx-* release through a template, but not as "
                             f"\"...{MIRROR_TEMPLATE}...\" with one version \"<mpfver>,<mpfsnap>\"")
            else:
                found.add(f"mpf-osx-{snaps[0]}")
        named |= found
    return named, probs


def prune(m, root, keep=MIRROR_KEEP):
    """Delete the oldest mpf-osx-* releases: keep the newest `keep` and every one the tap names."""
    named, probs = named_mirrors(root)
    if probs:
        error("Which mpf-osx-* releases users still download cannot be told. Nothing pruned.\n  "
              + "\n  ".join(probs))
        return REFUSED
    ours = sorted((x for x in m.releases() if MIRROR_RE.fullmatch(x.get("tag_name", ""))),
                  key=lambda x: x["tag_name"])
    old = [x for x in ours[:max(len(ours) - keep, 0)] if x["tag_name"] not in named]
    for x in old:
        m.delete(x)
        print(f"Deleted the release {x['tag_name']}.")
    print(f"{len(ours) - len(old)} mpf-osx-* release(s) kept, {len(old)} deleted.")
    return 0


def main(argv):
    if argv[:1] == ["check"] and len(argv) == 1:
        probs = check(ROOT)
        for p in probs:
            print(p, file=sys.stderr)
        if not probs:
            print("mpf pins: both specs and debian/rules carry the same six")
        return 1 if probs else 0
    if argv[:1] == ["current"] and len(argv) == 3:
        return current(GitHub(), ROOT, argv[1], argv[2])
    if argv == ["fetchable"]:
        return fetchable(GitHub(), ROOT)
    if argv[:1] == ["building"] and len(argv) == 2 and re.fullmatch(r"[0-9a-f]{40}", argv[1]):
        return building(GitHub(), argv[1])
    if argv[:1] == ["take"] and len(argv) == 5 and re.fullmatch(r"[0-9a-f]{40}", argv[1]):
        return take(GitHub(), ROOT, argv[1], argv[2], argv[3], pathlib.Path(argv[4]))
    if argv[:1] == ["mirror"] and len(argv) == 2:
        return mirror(Mirror(), ROOT, pathlib.Path(argv[1]))
    if argv == ["prune"]:
        return prune(Mirror(), ROOT)
    print(__doc__.replace("{keep}", str(MIRROR_KEEP)).replace("{settle}", str(sum(MIRROR_SETTLE))),
          file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

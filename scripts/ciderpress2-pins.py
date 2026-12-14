#!/usr/bin/env python3
"""ciderpress2-pins.py -- the CiderPress II release the recipes ship, and the sha256 of its zips.

ciderpress2 repackages the self-contained builds CiderPress II attaches to each
release, cp2_<version>_<rid>_sc.zip: linux-x64 for the Linux lanes, osx-x64 for
Formula/ciderpress2.rb (upstream builds no arm64). Upstream uploads to a draft,
publishes it, and may go on uploading afterwards (1.2.0: both zips by 18:19:30,
published 18:20:58, cp2wine_1.2.0_mac.zip at 18:44:17 UTC); a release asset can
also be replaced under its name. So the Linux zip is pinned by sha256 in PINS of
ciderpress2-build.sh (fedora/ and its byte-identical Debian copy), which every
lane runs before it unpacks anything, and the macOS zip by the sha256 of the
formula's resource (scripts/brew-sync.py writes it).

Upstream tags v<major>.<minor>.<patch>. The specs carry the version without the
v (cp2ver); the .upstream-tag markers carry the tag as upstream spells it, like
every other v-tagged package here (status.sh strips the v to compare).

  ciderpress2-pins.py check
      offline: PINS names exactly the linux-x64 zip of cp2ver in the Fedora
      spec, the openSUSE spec carries the same cp2ver, the Debian copy of the
      helper is identical, the formula pins the osx-x64 zip of cp2ver, the
      three .upstream-tag files name v<cp2ver> and the Debian changelog
      cp2ver. 0 ok · 1 not.
  ciderpress2-pins.py latest
      print the tag of upstream's latest release: v<major>.<minor>.<patch>,
      not older than cp2ver, with both zips uploaded. 0 printed · 75 not
      complete yet, published less than {grace} min ago · 1 refused.
  ciderpress2-pins.py take <version> <dir>
      download the Linux zip of release v<version> into <dir>, check it
      against the sha256 digest GitHub lists and that it holds cp2, let the
      helper's own `verify` accept it under the new pin, then write PINS into
      both copies of the helper. 0 written · 1 refused, nothing written · 2
      usage.
  ciderpress2-pins.py current
      are the zips on the release we ship still the pinned ones (the Linux
      zip against PINS, the macOS zip against the formula)? 0 yes · 10 no,
      other or missing zips under the same version · 1 cannot tell.
"""
import hashlib
import json
import os
import pathlib
import re
import subprocess
import sys
import urllib.request
import zipfile
from datetime import UTC, datetime

ROOT = pathlib.Path(__file__).resolve().parent.parent
REPO = "fadden/CiderPress2"
HELPER = "fedora/ciderpress2/ciderpress2-build.sh"
DEB_HELPER = "ubuntu/ciderpress2/debian/ciderpress2-build.sh"
FEDORA = "fedora/ciderpress2/ciderpress2.spec"
OPENSUSE = "opensuse/ciderpress2/ciderpress2.spec"
CHANGELOG = "ubuntu/ciderpress2/debian/changelog"
FORMULA = "Formula/ciderpress2.rb"
MARKERS = ("fedora/ciderpress2/.upstream-tag", "opensuse/ciderpress2/.upstream-tag",
           "ubuntu/ciderpress2/.upstream-tag")
LINUX, MACOS = "linux-x64", "osx-x64"
RIDS = (LINUX, MACOS)
MEMBER = "cp2"                 # the program inside each zip (the zips are flat)
GRACE_SECONDS = 2 * 3600

VERSION_RE = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+")
TAG_RE = re.compile(r"v([0-9]+\.[0-9]+\.[0-9]+)")
PINS_RE = re.compile(r"^PINS='([^']*)'$", re.MULTILINE)
PIN_LINE = re.compile(r"([0-9a-f]{64})  (\S+)")
FORMULA_ZIP = re.compile(r'^[ \t]*url "([^"]*_osx-x64_sc\.zip)"\n[ \t]*sha256 "([0-9a-f]{64})"$', re.MULTILINE)
HEX = re.compile(r"[0-9a-f]{64}")

REFUSED, USAGE, CHANGED, WAIT = 1, 2, 10, 75

sys.dont_write_bytecode = True


def asset(version, rid):
    return f"cp2_{version}_{rid}_sc.zip"


def tag(version):
    return f"v{version}"


def zip_url(version, rid):
    return f"https://github.com/{REPO}/releases/download/{tag(version)}/{asset(version, rid)}"


def error(msg):
    print(f"::error::{msg}", file=sys.stderr)


def vkey(version):
    return tuple(int(n) for n in version.split("."))


def _digest(a):
    d = (a or {}).get("digest") or ""
    return d[7:] if d.startswith("sha256:") and HEX.fullmatch(d[7:]) else None


def _when(stamp):
    return datetime.fromisoformat(stamp)


# ------------------------------------------------------------------- recipes

def macro(text, name):
    found = re.findall(rf"^%global[ \t]+{name}[ \t]+(\S+)[ \t]*$", text, re.MULTILINE)
    return found[0] if len(found) == 1 else None


def read_pins(text):
    """{name: sha256} of the PINS block, or None if it is not one well-formed block."""
    blocks = PINS_RE.findall(text)
    if len(blocks) != 1:
        return None
    pins = {}
    for line in blocks[0].split("\n"):
        m = PIN_LINE.fullmatch(line)
        if not m or m.group(2) in pins:
            return None
        pins[m.group(2)] = m.group(1)
    return pins


def formula_pin(text):
    """(url, sha256) of the formula's osx-x64 zip, or None unless there is exactly one."""
    found = FORMULA_ZIP.findall(text)
    return found[0] if len(found) == 1 else None


def check(root):
    probs = []
    ver = macro((root / FEDORA).read_text(), "cp2ver")
    if ver is None:
        return [f"{FEDORA}: cp2ver must be set exactly once"]
    suse = macro((root / OPENSUSE).read_text(), "cp2ver")
    if suse != ver:
        probs.append(f"{OPENSUSE}: cp2ver {suse}, {FEDORA} has {ver}")
    helper = (root / HELPER).read_bytes()
    if (root / DEB_HELPER).read_bytes() != helper:
        probs.append(f"{DEB_HELPER} differs from {HELPER}")
    pins = read_pins(helper.decode())
    want = {asset(ver, LINUX)}
    if pins is None:
        probs.append(f"{HELPER}: no single PINS='...' block of '<sha256>  <zip>' lines")
    elif set(pins) != want:
        probs.append(f"{HELPER}: PINS names {sorted(pins)}, the spec ships {sorted(want)}")
    mac = formula_pin((root / FORMULA).read_text())
    if mac is None:
        probs.append(f"{FORMULA}: no single osx-x64 zip url followed by its sha256 "
                     f"(current reads the pin from there)")
    elif mac[0] != zip_url(ver, MACOS):
        probs.append(f"{FORMULA}: the resource is {mac[0]}, the spec ships {zip_url(ver, MACOS)}")
    for m in MARKERS:
        got = (root / m).read_text().strip() if (root / m).exists() else "(missing)"
        if got != tag(ver):
            probs.append(f"{m}: {got}, the spec ships {tag(ver)}")
    top = re.match(r"ciderpress2 \(([^)]+)\)", (root / CHANGELOG).read_text())
    deb = top.group(1).rsplit("-", 1)[0] if top else "(unreadable)"
    if deb != ver:
        probs.append(f"{CHANGELOG}: top entry is {deb}, the spec ships {ver}")
    return probs


def holds_program(path):
    try:
        with zipfile.ZipFile(path) as z:
            return MEMBER in z.namelist()
    except zipfile.BadZipFile:
        return False


def helper_verify(helper, zip_path):
    """(rc, output) of the helper's own `verify` -- the check every lane runs first."""
    r = subprocess.run(["sh", str(helper), "verify", str(zip_path)], check=False, capture_output=True, text=True)
    return r.returncode, (r.stdout + r.stderr).strip()


# -------------------------------------------------------------------- GitHub

class GitHub:
    """The reads the commands need; the tests pass their own."""

    def _get(self, path):
        req = urllib.request.Request(f"https://api.github.com/{path}", headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": "packaging-media-preservation-ciderpress2-pins"})
        token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
        if token:
            req.add_header("Authorization", f"Bearer {token}")
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.load(r)

    def latest(self):
        return self._get(f"repos/{REPO}/releases/latest")

    def release(self, tag_name):
        return self._get(f"repos/{REPO}/releases/tags/{tag_name}")

    def download(self, url, dest):
        h = hashlib.sha256()
        req = urllib.request.Request(url, headers={"User-Agent": "packaging-media-preservation-ciderpress2-pins"})
        with urllib.request.urlopen(req, timeout=300) as r, open(dest, "wb") as f:
            while chunk := r.read(1 << 20):
                h.update(chunk)
                f.write(chunk)
        return h.hexdigest()


# ------------------------------------------------------------------ commands

def latest(gh, root, now=None):
    now = now or datetime.now(UTC)
    rel = gh.latest()
    name = rel.get("tag_name") or ""
    m = TAG_RE.fullmatch(name)
    if not m:
        error(f"CiderPress II's latest release is tagged {name!r}, not v<major>.<minor>.<patch>: "
              f"the Source: URLs and the zip names are built from that form. Not taken.")
        return REFUSED
    version = m.group(1)
    shipped = macro((root / FEDORA).read_text(), "cp2ver")
    if shipped is None or not VERSION_RE.fullmatch(shipped):
        error(f"{FEDORA} has no cp2ver of the form <major>.<minor>.<patch>. Not taken.")
        return REFUSED
    if vkey(version) < vkey(shipped):
        error(f"CiderPress II's latest release is {name}, older than {tag(shipped)}, which the recipes "
              f"ship: upstream withdrew a release or marked an old one latest. Not taken; ciderpress2 "
              f"stays at {shipped}.")
        return REFUSED
    want = {asset(version, rid) for rid in RIDS}
    have = {a.get("name") for a in rel.get("assets", []) if a.get("state") == "uploaded"}
    missing = sorted(want - have)
    if missing:
        seen = sorted(a.get("name") or "" for a in rel.get("assets", []))
        published = rel.get("published_at") or rel.get("created_at") or ""
        if published and (now - _when(published)).total_seconds() < GRACE_SECONDS:
            print(f"CiderPress II {name} (published {published}) lacks {', '.join(missing)} yet; "
                  f"a later run takes it. Assets: {' '.join(seen)}")
            return WAIT
        error(f"CiderPress II {name} has no {', '.join(missing)} uploaded. Not taken; ciderpress2 stays "
              f"at {shipped} and moves by itself once upstream publishes both zips. "
              f"Assets: {' '.join(seen)}")
        return REFUSED
    print(name)
    return 0


def take(gh, root, version, outdir):
    rel = gh.release(tag(version))
    if rel.get("draft") or rel.get("prerelease"):
        error(f"CiderPress II {tag(version)} is a draft or a pre-release. Not taken.")
        return REFUSED
    name = asset(version, LINUX)
    a = {x.get("name"): x for x in rel.get("assets", [])}.get(name)
    probs, digest, got = [], None, None
    if a is None:
        probs.append(f"{name}: not on the release")
    else:
        if a.get("state") != "uploaded":
            probs.append(f"{name}: state '{a.get('state')}'")
        digest = _digest(a)
        if digest is None:
            probs.append(f"{name}: GitHub lists no sha256 digest for it")
    if not probs:
        outdir.mkdir(parents=True, exist_ok=True)
        got = gh.download(a.get("browser_download_url"), outdir / name)
        if got != digest:
            probs.append(f"{name}: downloaded sha256 {got} is not the digest GitHub lists ({digest})")
        elif not holds_program(outdir / name):
            probs.append(f"{name}: not a zip with {MEMBER} in it")
    if probs:
        error(f"The Linux zip of CiderPress II {tag(version)} cannot be pinned. Not taken:\n  "
              + "\n  ".join(probs))
        return REFUSED

    # The sha256 of the bytes downloaded (equal to the listed digest, as just
    # checked), and the helper's own verify has to accept the zip under it.
    block = f"PINS='{got}  {name}'"
    new, n = PINS_RE.subn(lambda _: block, (root / HELPER).read_text())
    if n != 1:
        error(f"{HELPER} has no single PINS='...' block to write. Not taken.")
        return REFUSED
    staged = outdir / pathlib.Path(HELPER).name
    staged.write_text(new)
    rc, out = helper_verify(staged, outdir / name)
    if rc != 0:
        error(f"{HELPER} verify, with {name} pinned, refuses the zip it was pinned from (exit {rc}). "
              f"Not taken:\n  {out}")
        return REFUSED
    for rel_path in (HELPER, DEB_HELPER):
        (root / rel_path).write_text(new)
    print(f"Pinned {name} ({got}).")
    return 0


def current(gh, root):
    ver = macro((root / FEDORA).read_text(), "cp2ver")
    pins = read_pins((root / HELPER).read_text())
    mac = formula_pin((root / FORMULA).read_text())
    if ver is None or pins is None or mac is None:
        error(f"{FEDORA}, {HELPER} or {FORMULA} is unreadable (scripts/ciderpress2-pins.py check says where).")
        return REFUSED
    want = dict(pins)
    want[mac[0].rsplit("/", 1)[-1]] = mac[1]
    by_name = {a.get("name"): a for a in gh.release(tag(ver)).get("assets", [])}
    probs, blind = [], []
    for name, sha in want.items():
        a = by_name.get(name)
        if a is None:
            probs.append(f"{name}: no longer on the release")
            continue
        digest = _digest(a)
        if digest is None:
            blind.append(name)
        elif digest != sha:
            probs.append(f"{name}: GitHub lists sha256 {digest}, pinned is {sha}")
    if probs:
        error(f"CiderPress II {tag(ver)}, the release ciderpress2 ships, no longer carries the pinned "
              f"zips; every build of the recipes as they are fails from now on (`verify` in the Linux "
              f"lanes, the formula's sha256 on macOS):\n  " + "\n  ".join(probs))
        return CHANGED
    if blind:
        error(f"GitHub lists no sha256 digest for {', '.join(blind)}: cannot tell whether "
              f"CiderPress II {tag(ver)} still carries the pinned zips.")
        return REFUSED
    print(f"CiderPress II {tag(ver)} still carries the pinned zips: {', '.join(sorted(want))}.")
    return 0


def main(argv):
    if argv == ["check"]:
        probs = check(ROOT)
        for p in probs:
            print(p, file=sys.stderr)
        if not probs:
            print("ciderpress2 pins: the helper and the formula pin the zips of the release every lane ships")
        return REFUSED if probs else 0
    if argv == ["latest"]:
        return latest(GitHub(), ROOT)
    if argv[:1] == ["take"] and len(argv) == 3 and VERSION_RE.fullmatch(argv[1]):
        return take(GitHub(), ROOT, argv[1], pathlib.Path(argv[2]))
    if argv == ["current"]:
        return current(GitHub(), ROOT)
    print(__doc__.replace("{grace}", str(GRACE_SECONDS // 60)), file=sys.stderr)
    return USAGE


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

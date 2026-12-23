#!/usr/bin/env python3
"""protectionscan-pins.py -- the ProtectionScan release the recipes ship, and the sha256 of its zips.

protectionscan repackages the self-contained builds BinaryObjectScanner attaches
to each release, ProtectionScan_<version>_<net>_<rid>_release.zip: linux-x64 and
linux-arm64 for the Linux lanes, osx-x64 and osx-arm64 for
Formula/protectionscan.rb. Upstream uploads them to a draft and publishes it
afterwards (3.10.0: last upload 21:24:15, published 21:24:25 UTC), but a release
asset can still be replaced under its name. So the two Linux zips are pinned by
sha256 in PINS of protectionscan-build.sh (fedora/ and its byte-identical Debian
copy), which every lane runs before it unpacks anything, and the bundled
libGrindCore's glibc need is measured against GRIND_GLIBC there, the floor of
the wrapper's EL8 guard. What `take` measured is kept in NEED, next to the
helper: `take` runs only when upstream releases, so a guard that no longer
fits has to be read from the tree on every run to stay red until someone moves
it.

  protectionscan-pins.py check
      offline: PINS names exactly the linux-x64 and linux-arm64 zips of psver
      and psnet in the Fedora spec, the openSUSE spec carries the same two
      macros, the Debian copy of the helper is identical, the three
      .upstream-tag files and the Debian changelog name psver, and GRIND_GLIBC
      is not below the need in NEED. 0 ok · 1 not.
  protectionscan-pins.py guard
      offline: is GRIND_GLIBC still the need in NEED? 0 yes · 1 no, or one of
      them is unreadable. watch-protectionscan.yml runs it every hour.
  protectionscan-pins.py latest
      print "<version> <net>" of upstream's latest release: a tag of the form
      <major>.<minor>.<patch>, not older than psver, with all four zips under
      one .NET version (the highest, if there are several). 0 printed · 75 not
      complete yet, published less than {grace} min ago · 1 refused.
  protectionscan-pins.py take <version> <net> <dir>
      download both Linux zips of release <version> into <dir>, check each
      against the sha256 digest GitHub lists, measure the glibc the libGrindCore
      in each binary needs against GRIND_GLIBC, then write PINS into both copies
      of the helper and the need into NEED. 0 written · 3 written, but GRIND_GLIBC asks for more glibc
      than the binaries need (a session lowers or removes the guard) · 1
      refused, nothing written · 2 usage.
  protectionscan-pins.py current
      are the Linux zips on the release we ship still the pinned ones?
      0 yes · 10 no, other or missing zips under the same version · 1 cannot
      tell.
"""
import hashlib
import importlib.util
import json
import os
import pathlib
import re
import sys
import urllib.request
from datetime import datetime, timezone

ROOT = pathlib.Path(__file__).resolve().parent.parent
REPO = "SabreTools/BinaryObjectScanner"
HELPER = "fedora/protectionscan/protectionscan-build.sh"
DEB_HELPER = "ubuntu/protectionscan/debian/protectionscan-build.sh"
NEED = "fedora/protectionscan/.grind-need"
FEDORA = "fedora/protectionscan/protectionscan.spec"
OPENSUSE = "opensuse/protectionscan/protectionscan.spec"
CHANGELOG = "ubuntu/protectionscan/debian/changelog"
MARKERS = ("fedora/protectionscan/.upstream-tag", "opensuse/protectionscan/.upstream-tag",
           "ubuntu/protectionscan/.upstream-tag")
LINUX = ("linux-x64", "linux-arm64")
RIDS = LINUX + ("osx-x64", "osx-arm64")
MEMBER = "ProtectionScan"      # the binary inside each zip
GRACE_SECONDS = 2 * 3600

VERSION_RE = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+")
PINS_RE = re.compile(r"^PINS='([^']*)'$", re.M)
PIN_LINE = re.compile(r"([0-9a-f]{64})  (\S+)")
GRIND_RE = re.compile(r"^GRIND_GLIBC=([0-9]+)$", re.M)
HEX = re.compile(r"[0-9a-f]{64}")

REFUSED, USAGE, OBSOLETE, CHANGED, WAIT = 1, 2, 3, 10, 75

# The libGrindCore measurement is mpf's: the same library, cut out of the same
# kind of .NET single-file bundle. No __pycache__ for it in scripts/.
sys.dont_write_bytecode = True
_mpf = importlib.util.spec_from_file_location("mpfpins", ROOT / "scripts" / "mpf-pins.py")
mpfpins = importlib.util.module_from_spec(_mpf)
_mpf.loader.exec_module(mpfpins)
grind_need, NO_PROGRAM = mpfpins.grind_need, mpfpins.NO_PROGRAM


def asset(version, net, rid):
    return f"ProtectionScan_{version}_{net}_{rid}_release.zip"


def error(msg):
    print(f"::error::{msg}", file=sys.stderr)


def vkey(version):
    return tuple(int(n) for n in version.split("."))


def _digest(a):
    d = (a or {}).get("digest") or ""
    return d[7:] if d.startswith("sha256:") and HEX.fullmatch(d[7:]) else None


def _when(stamp):
    return datetime.fromisoformat(stamp.replace("Z", "+00:00"))


# ------------------------------------------------------------------- recipes

def macro(text, name):
    found = re.findall(rf"^%global[ \t]+{name}[ \t]+(\S+)[ \t]*$", text, re.M)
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


def guard_glibc(root):
    found = GRIND_RE.findall((root / HELPER).read_text())
    return int(found[0]) if len(found) == 1 else None


def measured_need(root):
    """The glibc 2.<n> need `take` measured for the shipped release, or None."""
    try:
        text = (root / NEED).read_text().strip()
    except OSError:
        return None
    return int(text) if re.fullmatch(r"[0-9]+", text) else None


def check(root):
    probs = []
    fedora = (root / FEDORA).read_text()
    ver, net = macro(fedora, "psver"), macro(fedora, "psnet")
    if ver is None or net is None:
        return [f"{FEDORA}: psver and psnet must each be set exactly once"]
    suse = (root / OPENSUSE).read_text()
    if (macro(suse, "psver"), macro(suse, "psnet")) != (ver, net):
        probs.append(f"{OPENSUSE}: psver/psnet {macro(suse, 'psver')}/{macro(suse, 'psnet')}, "
                     f"{FEDORA} has {ver}/{net}")
    helper = (root / HELPER).read_bytes()
    if (root / DEB_HELPER).read_bytes() != helper:
        probs.append(f"{DEB_HELPER} differs from {HELPER}")
    pins = read_pins(helper.decode())
    want = {asset(ver, net, rid) for rid in LINUX}
    if pins is None:
        probs.append(f"{HELPER}: no single PINS='...' block of '<sha256>  <zip>' lines")
    elif set(pins) != want:
        probs.append(f"{HELPER}: PINS names {sorted(pins)}, the spec ships {sorted(want)}")
    guard_at, need = guard_glibc(root), measured_need(root)
    if guard_at is None:
        probs.append(f"{HELPER}: no single GRIND_GLIBC=<n> line")
    if need is None:
        probs.append(f"{NEED}: missing or no number")
    elif guard_at is not None and need > guard_at:
        probs.append(f"{HELPER}: GRIND_GLIBC={guard_at} is below the {need} {NEED} measured: the guard "
                     f"misses systems that lose archive results")
    for m in MARKERS:
        got = (root / m).read_text().strip() if (root / m).exists() else "(missing)"
        if got != ver:
            probs.append(f"{m}: {got}, the spec ships {ver}")
    top = re.match(r"protectionscan \(([^)]+)\)", (root / CHANGELOG).read_text())
    deb = top.group(1).rsplit("-", 1)[0] if top else "(unreadable)"
    if deb != ver:
        probs.append(f"{CHANGELOG}: top entry is {deb}, the spec ships {ver}")
    return probs


def write_pins(root, pins):
    block = "PINS='" + "\n".join(f"{pins[n]}  {n}" for n in pins) + "'"
    text = (root / HELPER).read_text()
    new, n = PINS_RE.subn(lambda _: block, text)
    if n != 1:
        raise SystemExit(f"{HELPER}: no single PINS block to replace")
    for rel in (HELPER, DEB_HELPER):
        (root / rel).write_text(new)


# -------------------------------------------------------------------- GitHub

class GitHub:
    """The reads the commands need; the tests pass their own."""

    def _get(self, path):
        req = urllib.request.Request(f"https://api.github.com/{path}", headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": "packaging-media-preservation-protectionscan-pins"})
        token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
        if token:
            req.add_header("Authorization", f"Bearer {token}")
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.load(r)

    def latest(self):
        return self._get(f"repos/{REPO}/releases/latest")

    def release(self, tag):
        return self._get(f"repos/{REPO}/releases/tags/{tag}")

    def download(self, url, dest):
        h = hashlib.sha256()
        req = urllib.request.Request(url, headers={"User-Agent": "packaging-media-preservation-protectionscan-pins"})
        with urllib.request.urlopen(req, timeout=300) as r, open(dest, "wb") as f:
            while chunk := r.read(1 << 20):
                h.update(chunk)
                f.write(chunk)
        return h.hexdigest()


# ------------------------------------------------------------------ commands

def latest(gh, root, now=None):
    now = now or datetime.now(timezone.utc)
    rel = gh.latest()
    tag = rel.get("tag_name") or ""
    if not VERSION_RE.fullmatch(tag):
        error(f"BinaryObjectScanner's latest release is tagged {tag!r}, not <major>.<minor>.<patch>: "
              f"the Source: URLs and the zip names are built from that form. Not taken.")
        return REFUSED
    shipped = macro((root / FEDORA).read_text(), "psver")
    if shipped is None or not VERSION_RE.fullmatch(shipped):
        error(f"{FEDORA} has no psver of the form <major>.<minor>.<patch>. Not taken.")
        return REFUSED
    if vkey(tag) < vkey(shipped):
        error(f"BinaryObjectScanner's latest release is {tag}, older than {shipped}, which the recipes "
              f"ship: upstream withdrew a release or marked an old one latest. Not taken; protectionscan "
              f"stays at {shipped}.")
        return REFUSED
    form = re.compile(rf"ProtectionScan_{re.escape(tag)}_(net[0-9]+\.[0-9]+)_"
                      rf"({'|'.join(map(re.escape, RIDS))})_release\.zip")
    have = {}
    for a in rel.get("assets", []):
        m = form.fullmatch(a.get("name") or "")
        if m and a.get("state") == "uploaded":
            have.setdefault(m.group(1), set()).add(m.group(2))
    complete = [n for n, rids in have.items() if rids == set(RIDS)]
    if not complete:
        seen = sorted(a.get("name") for a in rel.get("assets", []))
        published = rel.get("published_at") or rel.get("created_at") or ""
        if published and (now - _when(published)).total_seconds() < GRACE_SECONDS:
            print(f"BinaryObjectScanner {tag} (published {published}) has no complete set of the four "
                  f"ProtectionScan zips yet; a later run takes it. Assets: {' '.join(seen)}")
            return WAIT
        error(f"BinaryObjectScanner {tag} has no .NET version with all four zips "
              f"({', '.join(asset(tag, '<net>', r) for r in RIDS)}) uploaded. Not taken; protectionscan "
              f"stays at {shipped} and moves by itself once upstream publishes a complete set. "
              f"Assets: {' '.join(seen)}")
        return REFUSED
    net = max(complete, key=lambda n: vkey(n[3:]))
    print(f"{tag} {net}")
    return 0


def take(gh, root, version, net, outdir, need_of=grind_need):
    rel = gh.release(version)
    if rel.get("draft") or rel.get("prerelease"):
        error(f"BinaryObjectScanner {version} is a draft or a pre-release. Not taken.")
        return REFUSED
    by_name = {a.get("name"): a for a in rel.get("assets", [])}
    names = [asset(version, net, rid) for rid in LINUX]
    probs, want = [], {}
    for name in names:
        a = by_name.get(name)
        if a is None:
            probs.append(f"{name}: not on the release")
            continue
        if a.get("state") != "uploaded":
            probs.append(f"{name}: state '{a.get('state')}'")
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
    if probs:
        error(f"The Linux zips of BinaryObjectScanner {version} cannot be pinned. Not taken:\n  "
              + "\n  ".join(probs))
        return REFUSED

    guard = guard_glibc(root)
    if guard is None:
        error(f"{HELPER} has no single GRIND_GLIBC= line: the EL8 guard cannot be checked. Not taken.")
        return REFUSED
    needs = {name: need_of(outdir / name, MEMBER) for name in names}
    empty = [n for n, v in needs.items() if v == NO_PROGRAM]
    if empty:
        error(f"{', '.join(empty)} hold no {MEMBER} binary. Not taken; protectionscan moves by itself "
              f"once upstream publishes zips with the program in them.")
        return REFUSED
    blind = [n for n, v in needs.items() if v is None]
    if blind:
        error(f"No libGrindCore.so with a GLIBC_2.x need found in {', '.join(blind)}. ProtectionScan "
              f"opens archives with it, and the wrapper's guard (GRIND_GLIBC={guard} in {HELPER}) is "
              f"measured against it: read what this release bundles before taking it. Not taken.")
        return REFUSED
    top = max(needs.values())
    shown = ", ".join(f"{n} 2.{v}" for n, v in needs.items())
    if top > guard:
        error(f"libGrindCore in ProtectionScan {version} needs glibc 2.{top}, but the wrapper's guard "
              f"assumes 2.{guard} (GRIND_GLIBC in {HELPER}): on glibc 2.{guard} to 2.{top - 1} a "
              f"protection inside an archive would go unreported, unguarded. Not taken. A session raises "
              f"GRIND_GLIBC to {top} in both copies of the helper and updates the texts that name "
              f"2.{guard} (both specs' description, docs/how-it-works.md, docs/descriptions/). "
              f"Measured: {shown}.")
        return REFUSED

    write_pins(root, {name: want[name][1] for name in names})
    (root / NEED).write_text(f"{top}\n")
    print(f"Pinned the two Linux zips of ProtectionScan {version} ({net}); libGrindCore needs "
          f"glibc 2.{top}.")
    if top < guard:
        error(f"libGrindCore in ProtectionScan {version} needs only glibc 2.{top}, the wrapper's guard "
              f"still asks for 2.{guard}: it refuses archive scans on systems that can do them. "
              f"protectionscan was packaged anyway. A session lowers GRIND_GLIBC to {top} in both "
              f"copies of {HELPER} (or removes the PS-GLIBC-GUARD block once the need is 2.28 or less) "
              f"and updates the texts that name 2.{guard}. Measured: {shown}.")
        return OBSOLETE
    return 0


def guard(root):
    at, need = guard_glibc(root), measured_need(root)
    if at is None or need is None:
        error(f"Cannot tell whether the wrapper's glibc guard still fits: GRIND_GLIBC in {HELPER} is "
              f"{at}, the measured need in {NEED} is {need}.")
        return REFUSED
    if at != need:
        error(f"The wrapper's guard asks for glibc 2.{at} (GRIND_GLIBC in {HELPER}), but the libGrindCore in "
              f"the ProtectionScan release we ship needs 2.{need} ({NEED}). A session moves GRIND_GLIBC to "
              f"{need} in both copies of the helper (or removes the PS-GLIBC-GUARD block once the need is "
              f"2.28 or less) and updates the texts that name 2.{at}.")
        return REFUSED
    print(f"The glibc guard (2.{at}) is what ProtectionScan's libGrindCore needs.")
    return 0


def current(gh, root):
    fedora = (root / FEDORA).read_text()
    ver, net = macro(fedora, "psver"), macro(fedora, "psnet")
    pins = read_pins((root / HELPER).read_text())
    if ver is None or net is None or pins is None:
        error(f"{FEDORA} or {HELPER} is unreadable (scripts/protectionscan-pins.py check says where).")
        return REFUSED
    by_name = {a.get("name"): a for a in gh.release(ver).get("assets", [])}
    probs, blind = [], []
    for name, sha in pins.items():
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
        error(f"BinaryObjectScanner {ver}, the release protectionscan ships, no longer carries the "
              f"pinned zips; every build of the recipes as they are fails `verify` from now on:\n  "
              + "\n  ".join(probs))
        return CHANGED
    if blind:
        error(f"GitHub lists no sha256 digest for {', '.join(blind)}: cannot tell whether "
              f"BinaryObjectScanner {ver} still carries the pinned zips.")
        return REFUSED
    print(f"BinaryObjectScanner {ver} still carries the two pinned Linux zips.")
    return 0


def main(argv):
    if argv == ["check"]:
        probs = check(ROOT)
        for p in probs:
            print(p, file=sys.stderr)
        if not probs:
            print("protectionscan pins: the helper pins the zips both specs ship, all lanes at one version")
        return REFUSED if probs else 0
    if argv == ["guard"]:
        return guard(ROOT)
    if argv == ["latest"]:
        return latest(GitHub(), ROOT)
    if argv[:1] == ["take"] and len(argv) == 4 and VERSION_RE.fullmatch(argv[1]) \
            and re.fullmatch(r"net[0-9]+\.[0-9]+", argv[2]):
        return take(GitHub(), ROOT, argv[1], argv[2], pathlib.Path(argv[3]))
    if argv == ["current"]:
        return current(GitHub(), ROOT)
    print(__doc__.replace("{grace}", str(GRACE_SECONDS // 60)), file=sys.stderr)
    return USAGE


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

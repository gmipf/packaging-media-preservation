#!/usr/bin/env python3
"""brew-sync.py -- keep Formula/ and Casks/ in step with the Fedora specs.

Usage:
  scripts/brew-sync.py --check [<name> ...]      offline: exit 1 if a formula
                                                  or cask names other upstream
                                                  sources than its spec
  scripts/brew-sync.py --write <name> ...        rewrite urls and version from
                                                  the spec, download every
                                                  changed source for its sha256,
                                                  and count `revision` up when a
                                                  source changed under the same
                                                  version

The spec is the one source of truth: the watchers bump it (and the openSUSE and
Debian recipes) on every upstream change. A formula is a second copy of the same
facts -- which upstream file, which version -- and a second copy that nothing
compares drifts silently: the Linux packages move on, the Mac users keep the old
build, and every check stays green. So the watchers call --write before they
commit, and check-repo.yml runs --check on every push.

Each formula has SLOTS: one url line each, recognised by its shape whatever the
version, and the first sha256 line after it and before the next url. Every slot must match exactly one
url line and every url line must belong to a slot, so a url this script does not
know about is an error, not a line it quietly leaves alone. --write downloads a
source only when its url changed; an unchanged url keeps its checksum.

A formula with a version line can change a source without changing its version:
DiscImageCreator's helpers (EccEdc, DVDAuth, unscrambler) track their own master
commits, and the version names DIC's commit only. Homebrew upgrades a keg only
when version or `revision` grows, so --write counts `revision` up when it
rewrote a url under the same version and drops the line when the version moves.
--check cannot judge the revision (it depends on what came before), only the
urls and the version. A formula whose url gives the version gets a `revision`
only from brew-pypi.py (below); --write drops it with a new url.

A formula marked "pypi" also installs packages from PyPI that no spec names
(greaseweazle: requests and what it needs). Their url lines belong to
brew-pypi.py, which keeps them at the newest releases and checks their form;
this script skips them. Any other formula's PyPI url is an unknown url.

A formula's "spec" may be several files, read as one text: mpf's commit is in
fedora/mpf/.rolling-sha, not in the spec (the spec names MPF's rolling tag).

mpf's binaries do not come from MPF's own release. MPF publishes every build
under one moving `rolling` tag, so a formula naming that download would fail its
checksum with every new MPF build until watch-mpf-rolling took it. The watcher
copies the osx zips of each build it takes, byte for byte, to a release of this
repository (tag mpf-osx-<snapshot>, scripts/mpf-pins.py mirror) before it
commits, and the formula names that copy.

A cask (Casks/) is checked the same way; its layout is described at CASKS.

A download is tried up to four times while the failure may pass by itself (a
timeout, a cut connection, a 5xx or 429). Its length must be the one the server
announced, and a release asset must also have the sha256 GitHub lists for it
(the API, with GH_TOKEN): a sum of half a file would be written into the
formula and never be looked at again, since the url did not change.
"""
import hashlib
import http.client
import json
import os
import re
import subprocess
import sys
import time
import urllib.request

GH = "https://github.com"
# PyPI's file host: the resources brew-pypi.py writes.
PYPI_HOST = "https://files.pythonhosted.org/"
# redumper's upstream sources, for redumper and for the pinned redumper-mpf.
REDUMPER_SLOTS = [
    (r"https://github\.com/superg/redumper/archive/refs/tags/b\d+\.tar\.gz",
     GH + "/superg/redumper/archive/refs/tags/b{V}.tar.gz"),
    (r"https://github\.com/superg/redumper/releases/download/b\d+/redumper-b\d+-macos-arm64\.zip",
     GH + "/superg/redumper/releases/download/b{V}/redumper-b{V}-macos-arm64.zip"),
    (r"https://github\.com/superg/redumper/releases/download/b\d+/redumper-b\d+-macos-x64\.zip",
     GH + "/superg/redumper/releases/download/b{V}/redumper-b{V}-macos-x64.zip"),
]
# Our copy of MPF's osx zips, one release per MPF build (see the header).
MPF_MIRROR = GH + "/gmipf/packaging-media-preservation/releases/download/mpf-osx-{SNAP}"
MPF_MIRROR_RX = r"https://github\.com/gmipf/packaging-media-preservation/releases/download/mpf-osx-[0-9]{14}\.[0-9a-f]{8}"
# Aaru's release of one stable tag (v6.0.0).
AARU_DL = GH + "/aaru-dps/Aaru/releases/download/v{VER}"
AARU_DL_RX = r"https://github\.com/aaru-dps/Aaru/releases/download/v[0-9][0-9a-z.-]*"
FORMULAE = {
    "aaru": {
        "spec": "fedora/aaru/aaru.spec",
        "fields": {"VER": r"^%global\s+aaruver\s+([0-9.]+)\s*$"},
        "version": None,  # the url gives it: 6.0.0
        "slots": [
            (AARU_DL_RX + r"/aaru-src-[0-9][0-9a-z.-]*\.tar\.xz", AARU_DL + "/aaru-src-{VER}.tar.xz"),
            (AARU_DL_RX + r"/aaru-[0-9][0-9a-z.-]*_macos_aarch64\.zip",
             AARU_DL + "/aaru-{VER}_macos_aarch64.zip"),
            (AARU_DL_RX + r"/aaru-[0-9][0-9a-z.-]*_macos\.zip", AARU_DL + "/aaru-{VER}_macos.zip"),
        ],
    },
    # Aaru's text user interface, same releases, its own zips.
    "aaru-tui": {
        "spec": "fedora/aaru-tui/aaru-tui.spec",
        "fields": {"VER": r"^%global\s+aaruver\s+([0-9.]+)\s*$"},
        "version": None,  # the url gives it
        "slots": [
            (AARU_DL_RX + r"/aaru-src-[0-9][0-9a-z.-]*\.tar\.xz", AARU_DL + "/aaru-src-{VER}.tar.xz"),
            (AARU_DL_RX + r"/aaru-tui-[0-9][0-9a-z.-]*_macos_aarch64\.zip",
             AARU_DL + "/aaru-tui-{VER}_macos_aarch64.zip"),
            (AARU_DL_RX + r"/aaru-tui-[0-9][0-9a-z.-]*_macos\.zip", AARU_DL + "/aaru-tui-{VER}_macos.zip"),
        ],
    },
    "redumper": {
        "spec": "fedora/redumper/redumper.spec",
        "fields": {"V": r"^Version:\s*(\d+)\s*$"},
        "version": None,  # the url gives it
        "slots": REDUMPER_SLOTS,
    },
    # The build MPF bundles, under its own name (fedora/redumper-mpf/).
    "redumper-mpf": {
        "spec": "fedora/redumper-mpf/redumper-mpf.spec",
        "fields": {"V": r"^%global\s+rdbuild\s+(\d+)\s*$"},
        "version": None,
        "slots": REDUMPER_SLOTS,
    },
    "mpf": {
        "spec": ("fedora/mpf/mpf.spec", "fedora/mpf/.rolling-sha"),
        "fields": {
            "VER": r"^%global\s+mpfver\s+(\S+)\s*$",
            "SNAP": r"^%global\s+mpfsnap\s+([0-9]{14}\.[0-9a-f]{8})\s*$",
            "NET": r"^%global\s+mpfnet\s+(\S+)\s*$",
            "CFG": r"^%global\s+mpfcfg\s+(\S+)\s*$",
            "COMMIT": r"^([0-9a-f]{40})\s*$",
        },
        "version": "{VER}-{SNAP}",
        "slots": [
            (r"https://github\.com/SabreTools/MPF/archive/[0-9a-f]{40}\.tar\.gz",
             GH + "/SabreTools/MPF/archive/{COMMIT}.tar.gz"),
        ] + [
            (MPF_MIRROR_RX + rf"/MPF\.{tool}_net[0-9.]+_osx-{rid}_(?:debug|release)\.zip",
             MPF_MIRROR + f"/MPF.{tool}_{{NET}}_osx-{rid}_{{CFG}}.zip")
            for tool in ("CLI", "Check") for rid in ("arm64", "x64")
        ],
    },
    # BinaryObjectScanner's release: its source archive (LICENSE, README) and
    # upstream's osx builds of ProtectionScan.
    "protectionscan": {
        "spec": "fedora/protectionscan/protectionscan.spec",
        "fields": {
            "V": r"^%global\s+psver\s+([0-9.]+)\s*$",
            "NET": r"^%global\s+psnet\s+(net[0-9.]+)\s*$",
        },
        "version": None,  # the url gives it
        "slots": [
            # refs/tags/: brew style (FormulaAudit/Urls) rejects a bare tag
            # name in a GitHub archive URL.
            (r"https://github\.com/SabreTools/BinaryObjectScanner/archive/refs/tags/[0-9.]+\.tar\.gz",
             GH + "/SabreTools/BinaryObjectScanner/archive/refs/tags/{V}.tar.gz"),
        ] + [
            (rf"https://github\.com/SabreTools/BinaryObjectScanner/releases/download/[0-9.]+"
             rf"/ProtectionScan_[0-9.]+_net[0-9.]+_osx-{rid}_release\.zip",
             GH + f"/SabreTools/BinaryObjectScanner/releases/download/{{V}}/ProtectionScan_{{V}}_{{NET}}_osx-{rid}_release.zip")
            for rid in ("arm64", "x64")
        ],
    },
    # CiderPress II's release: upstream's osx-x64 build of cp2 and nothing else
    # (its source archive cannot be unpacked on macOS, Formula/ciderpress2.rb
    # says why). Upstream builds no osx-arm64.
    "ciderpress2": {
        "spec": "fedora/ciderpress2/ciderpress2.spec",
        "fields": {"V": r"^%global\s+cp2ver\s+([0-9.]+)\s*$"},
        "version": None,  # the url gives it
        "slots": [
            (r"https://github\.com/fadden/CiderPress2/releases/download/v[0-9.]+/cp2_[0-9.]+_osx-x64_sc\.zip",
             GH + "/fadden/CiderPress2/releases/download/v{V}/cp2_{V}_osx-x64_sc.zip"),
        ],
    },
    # ps3dec's release: its source archive and upstream's two darwin builds
    # (unversioned file names; the tag in the path carries the version).
    "ps3dec": {
        "spec": "fedora/ps3dec/ps3dec.spec",
        "fields": {"V": r"^Version:\s*([0-9.]+)\s*$"},
        "version": None,  # the url gives it
        "slots": [
            (r"https://github\.com/Redrrx/ps3dec/archive/refs/tags/v[0-9.]+\.tar\.gz",
             GH + "/Redrrx/ps3dec/archive/refs/tags/v{V}.tar.gz"),
        ] + [
            (rf"https://github\.com/Redrrx/ps3dec/releases/download/v[0-9.]+/ps3dec-{arch}-apple-darwin\.tar\.gz",
             GH + f"/Redrrx/ps3dec/releases/download/v{{V}}/ps3dec-{arch}-apple-darwin.tar.gz")
            for arch in ("aarch64", "x86_64")
        ],
    },
    # Our tarball of greaseweazle's release (scripts/python-vendor-tarball.sh).
    # Its PyPI resources are no spec's: brew-pypi.py writes them ("pypi").
    "greaseweazle": {
        "spec": "fedora/greaseweazle/greaseweazle.spec",
        # R: -2, -3, ... for another tarball of the same release (vendor-pins.py).
        "fields": {"V": r"^Version:\s*([0-9.]+)\s*$", "R": r"^%global\s+vendorrev\s+(?:%\{nil\}|(-\d+))\s*$"},
        "version": None,  # the url gives it
        "slots": [
            (r"https://github\.com/gmipf/packaging-media-preservation/releases/download/greaseweazle-vendored-[0-9.]+"
             r"(?:-[0-9]+)?/greaseweazle-[0-9.]+-vendored\.tar\.xz",
             GH + "/gmipf/packaging-media-preservation/releases/download/greaseweazle-vendored-{V}{R}/greaseweazle-{V}-vendored.tar.xz"),
        ],
        "pypi": True,
    },
    "discimagecreator": {
        "spec": "fedora/discimagecreator/discimagecreator.spec",
        "fields": {
            "SNAP": r"^%global\s+dicsnap\s+(\S+)\s*$",
            "COMMIT": r"^%global\s+diccommit\s+([0-9a-f]{40})\s*$",
            "ECC": r"^%global\s+eccedccommit\s+([0-9a-f]{40})\s*$",
            "DVD": r"^%global\s+dvdauthcommit\s+([0-9a-f]{40})\s*$",
            "UNSC": r"^%global\s+unscramblcommit\s+([0-9a-f]{40})\s*$",
        },
        "version": "{SNAP}",
        "slots": [
            (r"https://github\.com/saramibreak/DiscImageCreator/archive/[0-9a-f]{40}\.tar\.gz",
             GH + "/saramibreak/DiscImageCreator/archive/{COMMIT}.tar.gz"),
            # The helpers' slots know a tag archive as well as a commit archive:
            # until 2026-10-14 they were built from release tags.
            (r"https://github\.com/saramibreak/EccEdc/archive/(?:refs/tags/)?[^\"/]+\.tar\.gz",
             GH + "/saramibreak/EccEdc/archive/{ECC}.tar.gz"),
            (r"https://github\.com/saramibreak/DVDAuth/archive/(?:refs/tags/)?[^\"/]+\.tar\.gz",
             GH + "/saramibreak/DVDAuth/archive/{DVD}.tar.gz"),
            (r"https://github\.com/saramibreak/unscrambler/archive/(?:refs/tags/)?[^\"/]+\.tar\.gz",
             GH + "/saramibreak/unscrambler/archive/{UNSC}.tar.gz"),
        ],
    },
}
# Casks (Casks/<name>.rb) are written the way Homebrew writes them: one url line
# that names the version and the architecture through #{version} and #{arch},
# an `arch arm: ..., intel: ...` line, one version line and one sha256 line with
# a checksum per architecture. So the url line is compared as it stands, a Ruby
# template ("url"; {FIELD} is a spec field, {{ }} a literal brace), and resolved
# per architecture only for the download ("download"). A cask has no `revision`:
# every source change here comes with a new version.
# A cask for Apple silicon only ("arch" names arm alone) has no arch line, one
# plain `sha256 "…"` line and `depends_on arch: :arm64`; its url names the file
# as it stands.
CASKS = {
    # Upstream's disk image, which carries the redumper build it pins.
    "redumper-gui": {
        "spec": "fedora/redumper-gui/redumper-gui.spec",
        "fields": {"V": r"^Version:\s*([0-9.]+)\s*$"},
        "version": "{V}",
        "url": GH + "/Deterous/Redumper-GUI/releases/download/v#{{version}}/Redumper-GUI-macOS-#{{arch}}.dmg",
        "download": GH + "/Deterous/Redumper-GUI/releases/download/v{version}/Redumper-GUI-macOS-{arch}.dmg",
        "arch": {"arm": "arm64", "intel": "x64"},
    },
    # Upstream's zipped app, which carries the redumper build it pins; Apple
    # silicon is "ARM" in upstream's file names. Apple silicon only: upstream
    # dropped its Intel build in 2.2.1.
    "disc-xplorer": {
        "spec": "fedora/disc-xplorer/disc-xplorer.spec",
        "fields": {"V": r"^Version:\s*([0-9.]+)\s*$"},
        "version": "{V}",
        "url": GH + "/whatever-industries/disc-xplorer/releases/download/v#{{version}}"
               "/Disc.Xplorer_macOS_ARM_v#{{version}}.zip",
        "download": GH + "/whatever-industries/disc-xplorer/releases/download/v{version}"
                    "/Disc.Xplorer_macOS_{arch}_v{version}.zip",
        "arch": {"arm": "ARM"},
    },
    # MPF's GUI from our copy of its osx zips, like the formula mpf. The version is
    # "<mpfver>,<mpfsnap>" and the url takes the release from its second part: a
    # url without #{version} fails `brew audit` (and scripts/mpf-pins.py prune reads
    # the release the same way).
    "mpf-gui": {
        "spec": "fedora/mpf/mpf.spec",
        "fields": {
            "VER": r"^%global\s+mpfver\s+(\S+)\s*$",
            "SNAP": r"^%global\s+mpfsnap\s+([0-9]{14}\.[0-9a-f]{8})\s*$",
            "NET": r"^%global\s+mpfnet\s+(\S+)\s*$",
            "CFG": r"^%global\s+mpfcfg\s+(\S+)\s*$",
        },
        "version": "{VER},{SNAP}",
        "url": (GH + "/gmipf/packaging-media-preservation/releases/download/mpf-osx-#{{version.csv.second}}"
                "/MPF.Avalonia_{NET}_osx-#{{arch}}_{CFG}.zip"),
        "download": MPF_MIRROR + "/MPF.Avalonia_{NET}_osx-{arch}_{CFG}.zip",
        "arch": {"arm": "arm64", "intel": "x64"},
    },
}
URL_LINE = re.compile(r'^(\s*)url "([^"]+)"\s*$')
CASK_URL_LINE = re.compile(r'^(\s*)url "([^"]+)"(,\s*verified: "[^"]+")?\s*$')
ARCH_LINE = re.compile(r'^\s*arch arm: "([^"]+)", intel: "([^"]+)"\s*$')
CASK_SHA = re.compile(r'^(\s*)sha256 arm:(\s+)"([0-9a-f]{64})",\n(\s*)intel: "([0-9a-f]{64})"[ \t]*$', re.M)
CASK_SHA_ARM = re.compile(r'^(\s*)sha256 "([0-9a-f]{64})"[ \t]*$', re.M)
DEPENDS_ARM = re.compile(r"^\s*depends_on arch: :arm64\s*$", re.M)
SHA_LINE = re.compile(r'^(\s*)sha256 "([0-9a-f]{64})"\s*$')
VERSION_LINE = re.compile(r'^(\s*)version "([^"]+)"\s*$')
REVISION_LINE = re.compile(r'^(\s*)revision (\d+)\s*$')
LICENSE_LINE = re.compile(r'^(\s*)license ')


def spec_text(cfg):
    """The spec file(s) of a formula as one text."""
    paths = cfg["spec"] if isinstance(cfg["spec"], tuple) else (cfg["spec"],)
    parts = []
    for p in paths:
        with open(p, encoding="utf-8") as fh:
            parts.append(fh.read())
    return "\n".join(parts)


def spec_fields(text, fields):
    """{name: value} from the spec text; every field exactly once."""
    out = {}
    for name, rx in fields.items():
        hits = re.findall(rx, text, re.M)
        if len(hits) != 1:
            raise ValueError(f"spec: {len(hits)} matches for {name} ({rx}), expected 1")
        out[name] = hits[0]
    return out


def expected(cfg, spec_text):
    """-> (urls in slot order, version or None) the spec asks for."""
    f = spec_fields(spec_text, cfg["fields"])
    urls = [tmpl.format(**f) for _, tmpl in cfg["slots"]]
    version = cfg["version"].format(**f) if cfg["version"] else None
    return urls, version


def parse(cfg, text):
    """-> (lines, {slot: (url line index, sha line index)}, version line index or None)."""
    lines = text.split("\n")
    slots, owned = {}, set()
    url_lines = [i for i, line in enumerate(lines) if URL_LINE.match(line)]
    # A formula marked "pypi" leaves its PyPI resources to brew-pypi.py, which
    # checks their form; any other formula has none.
    if cfg.get("pypi"):
        owned = {i for i in url_lines if URL_LINE.match(lines[i]).group(2).startswith(PYPI_HOST)}
    for k, (rx, _) in enumerate(cfg["slots"]):
        hits = [i for i in url_lines if i not in owned and re.fullmatch(rx, URL_LINE.match(lines[i]).group(2))]
        if len(hits) != 1:
            raise ValueError(f"slot {k} ({rx}): {len(hits)} url lines match, expected 1")
        i = hits[0]
        # Its sha256 is the first one after it and before the next url (Homebrew
        # puts a `version` line between them at the top of a formula).
        nxt = min([j for j in url_lines if j > i], default=len(lines))
        shas = [j for j in range(i + 1, nxt) if SHA_LINE.match(lines[j])]
        if not shas:
            raise ValueError(f"line {i + 1}: url without a sha256 line before the next url")
        slots[k] = (i, shas[0])
        owned.add(i)
    stray = [i + 1 for i in url_lines if i not in owned]
    if stray:
        raise ValueError(f"url line(s) {stray} belong to no slot: unknown source, refusing to guess")
    vers = [i for i, line in enumerate(lines) if VERSION_LINE.match(line)]
    if cfg["version"] is None:
        if vers:
            raise ValueError("has a version line, but the url gives the version")
        return lines, slots, None
    if len(vers) != 1:
        raise ValueError(f"{len(vers)} version lines, expected 1")
    return lines, slots, vers[0]


def drift(cfg, formula_text, spec_text):
    """List of differences between formula and spec; empty when in step."""
    want_urls, want_version = expected(cfg, spec_text)
    lines, slots, vi = parse(cfg, formula_text)
    out = []
    for k, (ui, _) in slots.items():
        have = URL_LINE.match(lines[ui]).group(2)
        if have != want_urls[k]:
            out.append(f"url {have} -- spec says {want_urls[k]}")
    if vi is not None:
        have = VERSION_LINE.match(lines[vi]).group(2)
        if have != want_version:
            out.append(f"version {have} -- spec says {want_version}")
    return out


ATTEMPTS = 4
ASSET_URL = re.compile(r"https://github\.com/([^/]+/[^/]+)/releases/download/([^/]+)/([^/]+)")


class Truncated(http.client.HTTPException):
    pass


def retrying(what, fn):
    """fn(), again after 5, 10 and 15 s while the failure may pass by itself: no
    answer, a timeout, a cut body, a 5xx or 429 (as completions/gen.py fetch)."""
    for attempt in range(ATTEMPTS):
        time.sleep(5 * attempt)
        try:
            return fn()
        except (OSError, http.client.HTTPException) as e:  # HTTPError and URLError are OSErrors
            code = getattr(e, "code", None)
            if attempt == ATTEMPTS - 1 or (code is not None and code < 500 and code != 429):
                raise
            print(f"{what}: {e} -- trying again", file=sys.stderr)


def body_sha(url):
    h, got = hashlib.sha256(), 0
    with urllib.request.urlopen(url, timeout=120) as r:
        length = r.headers.get("Content-Length")
        for chunk in iter(lambda: r.read(1 << 16), b""):
            h.update(chunk)
            got += len(chunk)
    # read(n) just ends when the connection closes early; a chunked body (a
    # source archive) raises IncompleteRead by itself.
    if length is not None and got != int(length):
        raise Truncated(f"{got} of the {length} bytes announced")
    return h.hexdigest()


def listed_sha(url):
    """The sha256 GitHub lists for a release asset; None for another url, or none listed."""
    m = ASSET_URL.fullmatch(url)
    if not m:
        return None
    repo, tag, name = m.groups()
    req = urllib.request.Request(f"https://api.github.com/repos/{repo}/releases/tags/{tag}", headers={
        "Accept": "application/vnd.github+json", "User-Agent": "packaging-media-preservation-brew-sync"})
    token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    with urllib.request.urlopen(req, timeout=60) as r:
        assets = json.load(r).get("assets", [])
    digest = next((a.get("digest") or "" for a in assets if a.get("name") == name), "")
    return digest[len("sha256:"):] if digest.startswith("sha256:") else None


def sha256_of(url):
    got = retrying(url, lambda: body_sha(url))
    listed = retrying(f"GitHub's digest for {url}", lambda: listed_sha(url))
    if listed and listed != got:
        raise ValueError(f"{url}: downloaded sha256 {got}, GitHub lists {listed}")
    return got


def rewrite(cfg, formula_text, spec_text, fetch=sha256_of):
    """-> new formula text in step with the spec; fetch(url) -> sha256 for changed urls."""
    want_urls, want_version = expected(cfg, spec_text)
    lines, slots, vi = parse(cfg, formula_text)
    url_moved = False
    for k, (ui, si) in slots.items():
        m = URL_LINE.match(lines[ui])
        if m.group(2) == want_urls[k]:
            continue
        url_moved = True
        digest = fetch(want_urls[k])
        if not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise ValueError(f"{want_urls[k]}: no sha256 ({digest!r})")
        lines[ui] = f'{m.group(1)}url "{want_urls[k]}"'
        lines[si] = f'{SHA_LINE.match(lines[si]).group(1)}sha256 "{digest}"'
    if vi is not None:
        version_moved = VERSION_LINE.match(lines[vi]).group(2) != want_version
        lines[vi] = f'{VERSION_LINE.match(lines[vi]).group(1)}version "{want_version}"'
        lines = revise(lines, version_moved, url_moved)
    elif url_moved:
        # The url gives the version, in the file's name: a new name is a new
        # version, the same name from another place a new source of it
        # (greaseweazle's tarball with other dependencies).
        def names(urls):
            return [u.rsplit("/", 1)[1] for u in urls]
        old = [URL_LINE.match(formula_text.split("\n")[ui]).group(2) for ui, _ in slots.values()]
        lines = revise(lines, names(old) != names(want_urls), True)
    new = "\n".join(lines)
    left = drift(cfg, new, spec_text)
    if left:
        raise AssertionError(f"rewrite left drift behind: {left}")
    return new


def revise(lines, version_moved, url_moved):
    """-> lines with `revision` dropped (new version) or counted up (new source, same version)."""
    revs = [i for i, line in enumerate(lines) if REVISION_LINE.match(line)]
    if len(revs) > 1:
        raise ValueError(f"{len(revs)} revision lines, expected at most 1")
    if version_moved:
        return [line for i, line in enumerate(lines) if i not in revs]
    if not url_moved:
        return lines
    if revs:
        m = REVISION_LINE.match(lines[revs[0]])
        lines[revs[0]] = f"{m.group(1)}revision {int(m.group(2)) + 1}"
        return lines
    lic = [i for i, line in enumerate(lines) if LICENSE_LINE.match(line)]
    if len(lic) != 1:
        raise ValueError(f"{len(lic)} license lines: no place for a first revision line (Homebrew puts it after license)")
    indent = LICENSE_LINE.match(lines[lic[0]]).group(1)
    return lines[:lic[0] + 1] + [f"{indent}revision 1"] + lines[lic[0] + 1:]


def expected_cask(cfg, spec_text):
    """-> (url line, version, {arch: download url}) the spec asks for."""
    f = spec_fields(spec_text, cfg["fields"])
    version = cfg["version"].format(**f)
    downloads = {a: cfg["download"].format(**f, version=version, arch=v) for a, v in cfg["arch"].items()}
    return cfg["url"].format(**f), version, downloads


def parse_cask(cfg, text):
    """-> (url line index, version line index, sha256 match); refuses any other layout."""
    lines = text.split("\n")
    urls = [i for i, line in enumerate(lines) if CASK_URL_LINE.match(line)]
    if len(urls) != 1:
        raise ValueError(f"{len(urls)} url lines, expected 1 (one url for both architectures)")
    vers = [i for i, line in enumerate(lines) if VERSION_LINE.match(line)]
    if len(vers) != 1:
        raise ValueError(f"{len(vers)} version lines, expected 1")
    if "intel" not in cfg["arch"]:
        if re.search(r"^\s*arch ", text, re.M):
            raise ValueError("an arch line in a cask for Apple silicon only")
        if len(DEPENDS_ARM.findall(text)) != 1:
            raise ValueError("a cask for Apple silicon only needs one `depends_on arch: :arm64`")
        shas = list(CASK_SHA_ARM.finditer(text))
        if len(shas) != 1 or len(re.findall(r"^\s*sha256 ", text, re.M)) != 1:
            raise ValueError("expected exactly one sha256 line, as `sha256 \"…\"`")
        return urls[0], vers[0], shas[0]
    arches = [ARCH_LINE.match(line).groups() for line in lines if ARCH_LINE.match(line)]
    if arches != [(cfg["arch"]["arm"], cfg["arch"]["intel"])]:
        raise ValueError(f"arch line(s) {arches}, expected one naming {cfg['arch']}")
    shas = list(CASK_SHA.finditer(text))
    if len(shas) != 1 or len(re.findall(r"^\s*sha256 ", text, re.M)) != 1:
        raise ValueError("expected exactly one sha256 line, as `sha256 arm: \"…\",` + `intel: \"…\"`")
    return urls[0], vers[0], shas[0]


def drift_cask(cfg, text, spec_text):
    """List of differences between cask and spec; empty when in step."""
    want_url, want_version, _ = expected_cask(cfg, spec_text)
    ui, vi, _ = parse_cask(cfg, text)
    lines = text.split("\n")
    out = []
    have = CASK_URL_LINE.match(lines[ui]).group(2)
    if have != want_url:
        out.append(f"url {have} -- spec says {want_url}")
    have = VERSION_LINE.match(lines[vi]).group(2)
    if have != want_version:
        out.append(f"version {have} -- spec says {want_version}")
    return out


def rewrite_cask(cfg, text, spec_text, fetch=sha256_of):
    """-> new cask text in step with the spec; downloads both architectures when anything moved."""
    if not drift_cask(cfg, text, spec_text):
        return text
    want_url, want_version, downloads = expected_cask(cfg, spec_text)
    digests = {}
    for a, url in downloads.items():
        digests[a] = fetch(url)
        if not re.fullmatch(r"[0-9a-f]{64}", digests[a]):
            raise ValueError(f"{url}: no sha256 ({digests[a]!r})")
    ui, vi, sha = parse_cask(cfg, text)
    lines = text.split("\n")
    m = CASK_URL_LINE.match(lines[ui])
    lines[ui] = f'{m.group(1)}url "{want_url}"{m.group(3) or ""}'
    lines[vi] = f'{VERSION_LINE.match(lines[vi]).group(1)}version "{want_version}"'
    new = "\n".join(lines)
    if "intel" not in cfg["arch"]:
        i = sha.group(1)
        new = CASK_SHA_ARM.sub(lambda _: f'{i}sha256 "{digests["arm"]}"', new, count=1)
    else:
        i, sp, j = sha.group(1), sha.group(2), sha.group(4)
        new = CASK_SHA.sub(lambda _: f'{i}sha256 arm:{sp}"{digests["arm"]}",\n{j}intel: "{digests["intel"]}"', new,
                           count=1)
    left = drift_cask(cfg, new, spec_text)
    if left:
        raise AssertionError(f"rewrite left drift behind: {left}")
    return new


def main(argv):
    if len(argv) < 2 or argv[1] not in ("--check", "--write"):
        print(__doc__.split("\n\n")[0], file=sys.stderr)
        return 2
    mode, names = argv[1], argv[2:] or (sorted(FORMULAE) + sorted(CASKS) if argv[1] == "--check" else [])
    if not names:
        print("--write needs at least one formula or cask name", file=sys.stderr)
        return 2
    os.chdir(subprocess.run(["git", "-C", os.path.dirname(os.path.abspath(__file__)), "rev-parse",
                             "--show-toplevel"], check=True, capture_output=True, text=True).stdout.strip())
    for folder, known in (("Formula", FORMULAE), ("Casks", CASKS)):
        present = sorted(f[:-3] for f in os.listdir(folder) if f.endswith(".rb")) if os.path.isdir(folder) else []
        if mode == "--check" and present != sorted(known):
            print(f"STALE: {folder}/ holds {present}, this script knows {sorted(known)}")
            return 1
    rc = 0
    for name in names:
        if name in FORMULAE:
            cfg, path, do_drift, do_rewrite = FORMULAE[name], f"Formula/{name}.rb", drift, rewrite
        elif name in CASKS:
            cfg, path, do_drift, do_rewrite = CASKS[name], f"Casks/{name}.rb", drift_cask, rewrite_cask
        else:
            print(f"unknown formula or cask {name}", file=sys.stderr)
            return 2
        spec = spec_text(cfg)
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
        if mode == "--write":
            new = do_rewrite(cfg, text, spec)
            if new != text:
                with open(path, "w", encoding="utf-8") as fh:
                    fh.write(new)
                print(f"{path}: rewritten from {cfg['spec']}")
            else:
                print(f"{path}: already in step")
            continue
        try:
            diffs = do_drift(cfg, text, spec)
        except ValueError as e:
            diffs = [f"cannot read: {e}"]
        for d in diffs:
            print(f"STALE: {path}: {d} -- run scripts/brew-sync.py --write {name}")
            rc = 1
    if mode == "--check" and rc == 0:
        print(f"brew-sync --check: {len(names)} formula(e) and cask(s) name the sources their specs name")
    return rc


if __name__ == "__main__":
    sys.exit(main(sys.argv))

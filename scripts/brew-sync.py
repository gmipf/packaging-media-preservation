#!/usr/bin/env python3
"""brew-sync.py -- keep Formula/ in step with the Fedora specs.

Usage:
  scripts/brew-sync.py --check [<formula> ...]   offline: exit 1 if a formula
                                                  names other upstream sources
                                                  than its spec
  scripts/brew-sync.py --write <formula> ...     rewrite urls and version from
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
urls and the version.

A formula's "spec" may be several files, read as one text: mpf's commit is in
fedora/mpf/.rolling-sha, not in the spec (the spec names MPF's rolling tag).

mpf's binaries do not come from MPF's own release. MPF publishes every build
under one moving `rolling` tag, so a formula naming that download would fail its
checksum with every new MPF build until watch-mpf-rolling took it. The watcher
copies the osx zips of each build it takes, byte for byte, to a release of this
repository (tag mpf-osx-<snapshot>, scripts/mpf-pins.py mirror) before it
commits, and the formula names that copy.
"""
import hashlib
import os
import re
import subprocess
import sys
import urllib.request

GH = "https://github.com"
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
# Aaru's release of one pre-release tag (v6.0.0-beta.3). A stable v6.0.0 drops
# the -<prerel> part from tag and file names; watch-aaru-releases stops at that
# for a human, and the PRE field below would find no aaruprerel line either.
AARU_DL = GH + "/aaru-dps/Aaru/releases/download/v{VER}-{PRE}"
AARU_DL_RX = r"https://github\.com/aaru-dps/Aaru/releases/download/v[0-9.]+-[a-z]+\.[0-9.]+"
FORMULAE = {
    "aaru": {
        "spec": "fedora/aaru/aaru.spec",
        "fields": {
            "VER": r"^%global\s+aaruver\s+([0-9.]+)\s*$",
            "PRE": r"^%global\s+aaruprerel\s+([a-z]+\.[0-9.]+)\s*$",
        },
        "version": None,  # the url gives it: 6.0.0-beta.3
        "slots": [
            (AARU_DL_RX + r"/aaru-src-[0-9.]+-[a-z]+\.[0-9.]+\.tar\.xz",
             AARU_DL + "/aaru-src-{VER}-{PRE}.tar.xz"),
            (AARU_DL_RX + r"/aaru-[0-9.]+-[a-z]+\.[0-9.]+_macos_aarch64\.zip",
             AARU_DL + "/aaru-{VER}-{PRE}_macos_aarch64.zip"),
            (AARU_DL_RX + r"/aaru-[0-9.]+-[a-z]+\.[0-9.]+_macos\.zip",
             AARU_DL + "/aaru-{VER}-{PRE}_macos.zip"),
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
URL_LINE = re.compile(r'^(\s*)url "([^"]+)"\s*$')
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
    for k, (rx, _) in enumerate(cfg["slots"]):
        hits = [i for i in url_lines if re.fullmatch(rx, URL_LINE.match(lines[i]).group(2))]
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


def sha256_of(url):
    h = hashlib.sha256()
    with urllib.request.urlopen(url, timeout=120) as r:
        for chunk in iter(lambda: r.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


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


def main(argv):
    if len(argv) < 2 or argv[1] not in ("--check", "--write"):
        print(__doc__.split("\n\n")[0], file=sys.stderr)
        return 2
    mode, names = argv[1], argv[2:] or (sorted(FORMULAE) if argv[1] == "--check" else [])
    if not names:
        print("--write needs at least one formula name", file=sys.stderr)
        return 2
    os.chdir(subprocess.run(["git", "-C", os.path.dirname(os.path.abspath(__file__)), "rev-parse",
                             "--show-toplevel"], check=True, capture_output=True, text=True).stdout.strip())
    present = sorted(f[:-3] for f in os.listdir("Formula") if f.endswith(".rb"))
    if mode == "--check" and present != sorted(FORMULAE):
        print(f"STALE: Formula/ holds {present}, this script knows {sorted(FORMULAE)}")
        return 1
    rc = 0
    for name in names:
        if name not in FORMULAE:
            print(f"unknown formula {name}", file=sys.stderr)
            return 2
        cfg = FORMULAE[name]
        path = f"Formula/{name}.rb"
        spec = spec_text(cfg)
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
        if mode == "--write":
            new = rewrite(cfg, text, spec)
            if new != text:
                with open(path, "w", encoding="utf-8") as fh:
                    fh.write(new)
                print(f"{path}: rewritten from {cfg['spec']}")
            else:
                print(f"{path}: already in step")
            continue
        try:
            diffs = drift(cfg, text, spec)
        except ValueError as e:
            diffs = [f"cannot read: {e}"]
        for d in diffs:
            print(f"STALE: {path}: {d} -- run scripts/brew-sync.py --write {name}")
            rc = 1
    if mode == "--check" and rc == 0:
        print(f"brew-sync --check: {len(names)} formula(e) name the sources their specs name")
    return rc


if __name__ == "__main__":
    sys.exit(main(sys.argv))

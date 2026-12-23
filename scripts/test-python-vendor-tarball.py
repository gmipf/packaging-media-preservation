#!/usr/bin/env python3
"""Tests for python-vendor-tarball.sh -- run by lint.sh and in CI (check-repo.yml).

The script itself, unmodified, in a scratch tree: a small upstream tree and
small sdists; curl and gh are stubs that serve them and keep "releases" as
directories. Exit 1 if any case disagrees. VENDOR_TARBALL_SH=<path> runs the
cases against another copy of the script.
"""
import hashlib
import io
import json
import lzma
import os
import pathlib
import subprocess
import sys
import tarfile
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
SCRIPT = pathlib.Path(os.environ.get("VENDOR_TARBALL_SH", HERE / "python-vendor-tarball.sh"))
PKG = "https://github.com/gmipf/packaging-media-preservation/releases/download"
UPSTREAM = "https://github.com/keirf/greaseweazle/archive/refs/tags/v1.23.tar.gz"

failures = 0


def check(label, got, want):
    global failures
    ok = got == want
    failures += not ok
    print(f"{'ok  ' if ok else 'FAIL'} {label}: {got!r}" + ("" if ok else f" (expected {want!r})"))


CURL = """#!/usr/bin/env python3
import os, pathlib, shutil, sys
args = sys.argv[1:]
url = next(a for a in args if a.startswith("https://"))
fix = pathlib.Path(os.environ["FIX"])
with open(fix / "curl.log", "a") as f:
    f.write(url + "\\n")
if url.startswith("https://github.com/gmipf/packaging-media-preservation/releases/download/"):
    src = fix / "releases" / url.split("/download/", 1)[1]
else:
    src = fix / "urls" / url.replace("https://", "").replace("/", "_")
if not src.is_file():
    sys.exit(22)
if "-o" in args:
    shutil.copyfile(src, args[args.index("-o") + 1])
else:
    sys.stdout.buffer.write(src.read_bytes())
"""

GH = """#!/usr/bin/env python3
import os, pathlib, shutil, sys
a = sys.argv[1:]
fix = pathlib.Path(os.environ["FIX"])
rel = fix / "releases"
with open(fix / "gh.log", "a") as f:
    f.write(" ".join(a[:3]) + "\\n")
if "--clobber" in a:
    sys.exit("stub gh: --clobber overwrites a published asset")
if a[0] == "api":
    assert a[1] == "repos/keirf/greaseweazle/releases/tags/v1.23", a[1]
    print("2025-12-17T09:54:59Z")
    sys.exit(0)
assert a[0] == "release", a
verb, tag = a[1], a[2]
d = rel / tag
if verb == "view":
    if not d.is_dir():
        sys.exit(1)
    if "--json" in a:
        print("\\n".join(sorted(p.name for p in d.iterdir() if p.name != "NOTES")))
elif verb == "download":
    out = pathlib.Path(a[a.index("--dir") + 1])
    out.mkdir(parents=True, exist_ok=True)
    shutil.copy(d / a[a.index("--pattern") + 1], out)
elif verb in ("create", "upload"):
    if verb == "create":
        d.mkdir()
        (d / "NOTES").write_text(a[a.index("--notes") + 1])
    dest = d / os.path.basename(a[3])
    if dest.exists():
        sys.exit("stub gh: asset exists")
    shutil.copy(a[3], dest)
else:
    sys.exit("stub gh: " + verb)
"""


def tgz(files, path):
    with tarfile.open(path, "w:gz") as t:
        for name, data in files.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            info.mtime = 1000000
            t.addfile(info, io.BytesIO(data))
    return hashlib.sha256(path.read_bytes()).hexdigest()


class Tree:
    """A scratch repository with the script, its stubs and what they serve."""

    def __init__(self, t):
        self.t = pathlib.Path(t)
        for d in ("scripts", "fedora/greaseweazle", "Formula", "bin", "fix/urls", "fix/releases", "out", "tmp"):
            (self.t / d).mkdir(parents=True, exist_ok=True)
        (self.t / "scripts/python-vendor-tarball.sh").write_bytes(SCRIPT.read_bytes())
        for name, body in (("curl", CURL), ("gh", GH)):
            (self.t / "bin" / name).write_text(body)
            (self.t / "bin" / name).chmod(0o755)
        self.fix = self.t / "fix"
        tgz({"greaseweazle-1.23/setup.py":
             b"setup(install_requires=['bitarray>=3', 'crcmod', 'pyserial', 'requests'])\n",
             "greaseweazle-1.23/src/greaseweazle/optimised/td0_lzss.c": b"/* left out */\n",
             "greaseweazle-1.23/README.md": b"gw\n"}, self.url(UPSTREAM))
        self.pins = {}
        for name, ver in (("bitarray", "3.12.5"), ("bitarray", "3.13.0"), ("crcmod", "1.7"), ("pyserial", "3.5")):
            fn = f"{name}-{ver}.tar.gz"
            url = f"https://files.pythonhosted.org/packages/x/{fn}"
            sha = tgz({f"{name}-{ver}/PKG-INFO": f"{name} {ver}\n".encode()}, self.url(url))
            self.url(f"https://pypi.org/pypi/{name}/{ver}/json").write_text(
                json.dumps({"urls": [{"packagetype": "sdist", "url": url}]}))
            self.pins[name, ver] = f"{name}=={ver}={sha}"
        self.spec("1.23")
        self.formula("greaseweazle-vendored-1.22/greaseweazle-1.22-vendored.tar.xz", "0" * 64)
        self.pin("3.12.5")

    def url(self, url):
        return self.fix / "urls" / url.replace("https://", "").replace("/", "_")

    def spec(self, version, rev="%{nil}"):
        (self.t / "fedora/greaseweazle/greaseweazle.spec").write_text(
            f"%global vendorrev {rev}\nVersion:        {version}\n")

    def formula(self, path, sha):
        (self.t / "Formula/greaseweazle.rb").write_text(
            f'class Greaseweazle < Formula\n  url "{PKG}/{path}"\n  sha256 "{sha}"\n\n'
            '  resource "idna" do\n    url "https://files.pythonhosted.org/x.tar.gz"\n'
            f'    sha256 "{"f" * 64}"\n  end\nend\n')

    def pin_lines(self, bitarray):
        return "".join(self.pins[n, v] + "\n" for n, v in (("bitarray", bitarray), ("crcmod", "1.7"),
                                                          ("pyserial", "3.5")))

    def pin(self, bitarray, rel="fedora/greaseweazle/.vendored"):
        """The pins the script builds with by default: those of the recipes' tarball."""
        (self.t / rel).write_text(self.pin_lines(bitarray))

    def run(self, *args, **env):
        """(exit, output); the tarball lands in out/, the logs start empty."""
        for log in ("curl.log", "gh.log"):
            (self.fix / log).write_text("")
        for old in (self.t / "out").iterdir():
            old.unlink()
        e = {**os.environ, "PATH": f"{self.t / 'bin'}:{os.environ['PATH']}", "FIX": str(self.fix),
             "TMPDIR": str(self.t / "tmp"), **env}
        r = subprocess.run(["bash", str(self.t / "scripts/python-vendor-tarball.sh"), "greaseweazle", "1.23", *args],
                           cwd=self.t / "out", env=e, capture_output=True, text=True, timeout=300)
        return r.returncode, r.stdout + r.stderr

    def log(self, name):
        return (self.fix / f"{name}.log").read_text().splitlines()

    def releases(self):
        return sorted(p.name for p in (self.fix / "releases").iterdir())

    def asset(self, tag):
        return self.fix / "releases" / tag / "greaseweazle-1.23-vendored.tar.xz"

    def members(self, path):
        with tarfile.open(path) as t:
            return {m.name: (t.extractfile(m).read() if m.isfile() else None) for m in t.getmembers()}


def content(path):
    return hashlib.sha256(lzma.decompress(path.read_bytes())).hexdigest()


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


FIRST = "greaseweazle-vendored-1.23"
SECOND = "greaseweazle-vendored-1.23-2"
VENDOR = "greaseweazle-1.23/vendor/"

with tempfile.TemporaryDirectory() as td:
    t = Tree(td)
    rc, out = t.run("--publish")
    check("a new release: built from upstream and published", (rc, t.releases()), (0, [FIRST]))
    got = t.members(t.asset(FIRST))
    check("... upstream's tree without the excluded file, the pinned sdists in vendor/",
          ("greaseweazle-1.23/setup.py" in got, any("td0_lzss" in n for n in got),
           sorted(n[len(VENDOR):] for n in got if n.startswith(VENDOR))),
          (True, False, ["bitarray-3.12.5.tar.gz", "crcmod-1.7.tar.gz", "pyserial-3.5.tar.gz"]))
    notes = (t.fix / "releases" / FIRST / "NOTES").read_text()
    check("the release notes carry the pins, how to rebuild from them, and the content's sum",
          (all(line in notes for line in t.pin_lines("3.12.5").split()), "--from-upstream" in notes,
           "VENDOR_PINS=pins.txt" in notes, content(t.asset(FIRST)) in notes), (True, True, True, True))

    before = t.asset(FIRST).read_bytes()
    rc, out = t.run("--publish")
    check("the same name with the same content: left as it is, exit 0",
          (rc, "already published with this content" in out, t.asset(FIRST).read_bytes() == before,
           any(x.startswith("release upload") or x.startswith("release create") for x in t.log("gh"))),
          (0, True, True, False))

    t.pin("3.13.0")
    rc, out = t.run("--publish")
    check("the same name with other content: refused, the asset untouched",
          (rc, "never overwritten" in out, t.asset(FIRST).read_bytes() == before), (1, True, True))

    t.asset(FIRST).unlink()
    rc, out = t.run("--publish")
    check("a release without the asset (an upload that failed): uploaded",
          (rc, t.asset(FIRST).is_file()), (0, True))

with tempfile.TemporaryDirectory() as td:
    t = Tree(td)
    rc, out = t.run("--publish", "--tested", "0" * 64)
    check("not the content that was tested: nothing published",
          (rc, "not the one that was built and tested" in out, t.releases()), (1, True, []))
    t.run()
    tested = content(t.t / "out/greaseweazle-1.23-vendored.tar.xz")
    rc, out = t.run("--publish", "--tested", tested)
    check("the content that was tested: published", (rc, t.releases()), (0, [FIRST]))
    rc, out = t.run("--bogus")
    check("an unknown option: usage", rc, 2)

# --- another tarball of a release that already shipped ---------------------------
with tempfile.TemporaryDirectory() as td:
    t = Tree(td)
    t.run("--publish")
    shipped = t.asset(FIRST)
    t.formula(f"{FIRST}/greaseweazle-1.23-vendored.tar.xz", sha(shipped))
    t.spec("1.23", "-2")
    t.pin("3.13.0")
    rc, out = t.run("--publish")
    check("same release, new pins: published under the suffixed name", (rc, t.releases()), (0, [FIRST, SECOND]))
    check("... upstream not asked: neither its archive nor its release date",
          ([u for u in t.log("curl") if "keirf" in u], [x for x in t.log("gh") if x.startswith("api")]), ([], []))
    old, new = t.members(shipped), t.members(t.asset(SECOND))
    check("... the shipped source tree, byte for byte, with the new vendor/",
          ({n: d for n, d in old.items() if not n.startswith(VENDOR)} ==
           {n: d for n, d in new.items() if not n.startswith(VENDOR)},
           sorted(n[len(VENDOR):] for n in new if n.startswith(VENDOR))),
          (True, ["bitarray-3.13.0.tar.gz", "crcmod-1.7.tar.gz", "pyserial-3.5.tar.gz"]))
    reused = content(t.asset(SECOND))
    rc, out = t.run("--from-upstream")
    check("--from-upstream: upstream's tree again, and the same content",
          (rc, [u for u in t.log("curl") if "keirf" in u], content(t.t / "out/greaseweazle-1.23-vendored.tar.xz")),
          (0, [UPSTREAM], reused))

    # vendor-pins holds what is to be tried next: not read unless asked for
    t.pin("3.12.5", "fedora/greaseweazle/vendor-pins")
    rc, out = t.run()
    check("by default the pins of the recipes' tarball (.vendored), not the candidate",
          (rc, sorted(n[len(VENDOR):] for n in t.members(t.t / "out/greaseweazle-1.23-vendored.tar.xz")
                      if n.startswith(VENDOR))[0]), (0, "bitarray-3.13.0.tar.gz"))

    other = t.t / "other-pins"
    other.write_text(t.pin_lines("3.12.5"))
    rc, out = t.run(VENDOR_PINS=str(other))
    check("VENDOR_PINS names the pins",
          (rc, sorted(n[len(VENDOR):] for n in t.members(t.t / "out/greaseweazle-1.23-vendored.tar.xz")
                      if n.startswith(VENDOR))[0]), (0, "bitarray-3.12.5.tar.gz"))

    t.formula(f"{FIRST}/greaseweazle-1.23-vendored.tar.xz", "1" * 64)
    rc, out = t.run()
    check("the shipped tarball is not the one the formula names: refused",
          (rc, "replaced?" in out), (1, True))

    t.formula("greaseweazle-vendored-1.22/greaseweazle-1.22-vendored.tar.xz", "0" * 64)
    t.spec("1.22", "-2")
    t.pin("3.12.5")
    rc, out = t.run("--publish")
    check("a new release has no suffix, whatever the spec still says",
          (rc, f"(tag {FIRST})" in out), (0, True))

if failures:
    print(f"{failures} of the cases above disagree")
else:
    print("all cases agree")
sys.exit(1 if failures else 0)

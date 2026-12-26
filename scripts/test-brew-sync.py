#!/usr/bin/env python3
"""Decision tests for brew-sync.py -- run in CI on every push (check-repo.yml).

The functions under test are the script's own, unmodified, on the real formulae
and specs of this repository, edited in memory; downloads are replaced by a fake
fetch, and the download function itself (sha256_of) runs against stand-in
answers and one server on the loopback that cuts its body short. Exit 1 if any
case disagrees. BREWSYNC=<path> runs the cases against another copy of the
script.
"""
import contextlib
import hashlib
import http.client
import importlib.util
import io
import json
import os
import pathlib
import re
import socket
import sys
import threading
import time
import urllib.error
import urllib.request

sys.dont_write_bytecode = True
HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
spec = importlib.util.spec_from_file_location("brewsync", os.environ.get("BREWSYNC", HERE / "brew-sync.py"))
b = importlib.util.module_from_spec(spec)
spec.loader.exec_module(b)

failures = 0


def check(label, got, want):
    global failures
    ok = got == want
    failures += not ok
    print(f"{'ok  ' if ok else 'FAIL'} {label}: {got!r}" + ("" if ok else f" (expected {want!r})"))


def outcome(fn, *args, **kw):
    try:
        return fn(*args, **kw)
    except Exception as e:
        return type(e).__name__


def read(rel):
    return (ROOT / rel).read_text(encoding="utf-8")


R, D = b.FORMULAE["redumper"], b.FORMULAE["discimagecreator"]
r_rb, r_spec = read("Formula/redumper.rb"), read(R["spec"])
d_rb, d_spec = read("Formula/discimagecreator.rb"), read(D["spec"])
V = b.spec_fields(r_spec, R["fields"])["V"]
f = b.spec_fields(d_spec, D["fields"])
r_next = r_spec.replace(f"Version:        {V}\n", f"Version:        {int(V) + 1}\n")
d_next = (d_spec.replace(f["SNAP"], "20991231235959.deadbeef")
          .replace(f["COMMIT"], "deadbeef" + "0" * 32))
d_ecc = d_spec.replace(f["ECC"], "e" * 40)
assert r_next != r_spec and d_next != d_spec and d_ecc != d_spec, "fixtures did not apply"

# mpf reads two files as one spec (spec_text): the version, snapshot and file
# names in mpf.spec, the commit in .rolling-sha.
M, RM = b.FORMULAE["mpf"], b.FORMULAE["redumper-mpf"]
os.chdir(ROOT)
m_rb, m_spec = read("Formula/mpf.rb"), b.spec_text(M)
rm_rb, rm_spec = read("Formula/redumper-mpf.rb"), b.spec_text(RM)
fm = b.spec_fields(m_spec, M["fields"])
m_next = (m_spec.replace(fm["SNAP"], "20991231235959.deadbeef")
          .replace(fm["COMMIT"], "deadbeef" + "0" * 32))
m_sha_only = m_spec.replace(fm["COMMIT"], "deadbeef" + "0" * 32)
m_rebuilt = m_spec.replace(fm["SNAP"], "20991231235959." + fm["COMMIT"][:8])
RB = b.spec_fields(rm_spec, RM["fields"])["V"]
rm_next = rm_spec.replace(f"%global rdbuild {RB}\n", f"%global rdbuild {int(RB) + 1}\n")
assert len({m_spec, m_next, m_sha_only, m_rebuilt}) == 4 and rm_next != rm_spec, "fixtures did not apply"

# aaru: the release tag is the spec's aaruver.
A = b.FORMULAE["aaru"]
a_rb, a_spec = read("Formula/aaru.rb"), read(A["spec"])
a_line = next(x for x in a_spec.split("\n") if x.startswith("%global aaruver"))
a_next = a_spec.replace(a_line, "%global aaruver       6.0.9")
a_none = a_spec.replace(a_line + "\n", "")
assert len({a_spec, a_next, a_none}) == 3, "fixtures did not apply"

# --- drift ----------------------------------------------------------------------
check("drift: redumper as committed", b.drift(R, r_rb, r_spec), [])
check("drift: discimagecreator as committed", b.drift(D, d_rb, d_spec), [])
check("drift: redumper spec one build ahead -> all three urls", len(b.drift(R, r_rb, r_next)), 3)
check("drift: DIC new master commit -> source url and version", len(b.drift(D, d_rb, d_next)), 2)
check("drift: DIC helper commit moved -> only that url", len(b.drift(D, d_rb, d_ecc)), 1)
check("drift: mpf as committed", b.drift(M, m_rb, m_spec), [])
check("drift: redumper-mpf as committed", b.drift(RM, rm_rb, rm_spec), [])
check("drift: new MPF build -> source, four mirror urls and version", len(b.drift(M, m_rb, m_next)), 6)
check("drift: MPF rebuilt the same commit -> four mirror urls and version", len(b.drift(M, m_rb, m_rebuilt)), 5)
check("drift: only .rolling-sha moved -> the source url (the second file is read)",
      [d.split()[1].split("/")[4] for d in b.drift(M, m_rb, m_sha_only)], ["MPF"])
check("drift: MPF's redumper pin moved -> all three redumper-mpf urls", len(b.drift(RM, rm_rb, rm_next)), 3)
check("drift: aaru as committed", b.drift(A, a_rb, a_spec), [])
check("drift: next Aaru release -> source and both zips", len(b.drift(A, a_rb, a_next)), 3)
check("drift: a spec without aaruver is an error, not a guess", outcome(b.drift, A, a_rb, a_none),
      "ValueError")

# --- refusing what it does not understand ----------------------------------------
stray = d_rb.replace('  def install',
                     '  resource "x" do\n    url "https://example.org/x.tar.gz"\n'
                     '    sha256 "' + "0" * 64 + '"\n  end\n\n  def install', 1)
nosha = r_rb.replace('    sha256 "', '    # sha256 "', 1)
withver = r_rb.replace('  license "GPL-3.0-only"', '  version "761"\n  license "GPL-3.0-only"')
assert stray != d_rb and nosha != r_rb and withver != r_rb, "fixtures did not apply"
check("parse refuses a url that belongs to no slot", outcome(b.drift, D, stray, d_spec), "ValueError")
check("parse refuses a url without a sha256", outcome(b.drift, R, nosha, r_spec), "ValueError")
check("parse refuses a version line where the url gives it", outcome(b.drift, R, withver, r_spec), "ValueError")
twice = r_spec + f"\nVersion:        {V}\n"
check("spec field present twice is an error", outcome(b.drift, R, r_rb, twice), "ValueError")

# --- rewrite ----------------------------------------------------------------------
calls = []


def fake(url):
    calls.append(url)
    return "ab" * 32


new = b.rewrite(R, r_rb, r_next, fetch=fake)
check("rewrite: redumper in step afterwards", b.drift(R, new, r_next), [])
check("rewrite: redumper downloads each changed url once", len(calls), 3)
check("rewrite: redumper keeps everything else", new.count("\n"), r_rb.count("\n"))
calls.clear()
new = b.rewrite(D, d_rb, d_ecc, fetch=fake)
check("rewrite: DIC helper bump downloads only that url", [u.split("/")[4] for u in calls], ["EccEdc"])
check("rewrite: DIC other checksums untouched", sum(1 for x in new.split("\n") if ("ab" * 32) in x), 1)
calls.clear()
m_new = b.rewrite(M, m_rb, m_next, fetch=fake)
check("rewrite: mpf in step afterwards", b.drift(M, m_new, m_next), [])
check("rewrite: mpf binaries come from this repo's mirror release of that build",
      sorted({u.split("/download/")[1].split("/")[0] for u in calls if "/releases/download/" in u}),
      ["mpf-osx-20991231235959.deadbeef"])
check("rewrite: mpf downloads source and four zips", len(calls), 5)
calls.clear()
check("rewrite: MPF rebuilt the same commit -> the source keeps its checksum",
      (b.rewrite(M, m_rb, m_rebuilt, fetch=fake).count("ab" * 32), len(calls)), (4, 4))
calls.clear()
a_new = b.rewrite(A, a_rb, a_next, fetch=fake)
check("rewrite: aaru in step afterwards", b.drift(A, a_new, a_next), [])
check("rewrite: aaru downloads the source and both zips of the new tag",
      sorted(u.rsplit("/", 1)[1] for u in calls),
      ["aaru-6.0.9_macos.zip", "aaru-6.0.9_macos_aarch64.zip", "aaru-src-6.0.9.tar.xz"])

# aaru-tui: the same tag form, its own zips.
T = b.FORMULAE["aaru-tui"]
t_rb, t_spec = read("Formula/aaru-tui.rb"), read(T["spec"])
t_line = next(x for x in t_spec.split("\n") if x.startswith("%global aaruver"))
t_next = t_spec.replace(t_line, "%global aaruver            6.0.9")
assert t_next != t_spec, "fixture did not apply"
check("drift: aaru-tui as committed", b.drift(T, t_rb, t_spec), [])
check("drift: next Aaru release -> source and both TUI zips", len(b.drift(T, t_rb, t_next)), 3)
calls.clear()
t_new = b.rewrite(T, t_rb, t_next, fetch=fake)
check("rewrite: aaru-tui in step afterwards", b.drift(T, t_new, t_next), [])
check("rewrite: aaru-tui downloads the source and both TUI zips",
      sorted(u.rsplit("/", 1)[1] for u in calls),
      ["aaru-src-6.0.9.tar.xz", "aaru-tui-6.0.9_macos.zip", "aaru-tui-6.0.9_macos_aarch64.zip"])
calls.clear()

# --- revision: a source moved under the same version ----------------------------------
def revision(text):
    revs = [int(m.group(2)) for m in map(b.REVISION_LINE.match, text.split("\n")) if m]
    return revs[0] if len(revs) == 1 else (0 if not revs else revs)


r0 = revision(d_rb)
check("revision: helper commit moved, same version -> counted up", revision(new), r0 + 1)
plain = "\n".join(x for x in d_rb.split("\n") if not b.REVISION_LINE.match(x))
first = b.rewrite(D, plain, d_ecc, fetch=fake)
check("revision: the first one is 1", revision(first), 1)
lic = [i for i, x in enumerate(first.split("\n")) if b.LICENSE_LINE.match(x)][0]
check("revision: ... and stands right after license", first.split("\n")[lic + 1], "  revision 1")
check("revision: new DIC version -> dropped", revision(b.rewrite(D, d_rb, d_next, fetch=fake)), 0)
check("revision: nothing moved -> formula untouched", b.rewrite(D, d_rb, d_spec, fetch=fake) == d_rb, True)
twice_rev = d_rb.replace("  license ", "  revision 7\n  license ", 1)
if r0 == 0:
    twice_rev = twice_rev.replace("  license ", "  revision 8\n  license ", 1)
check("revision: two revision lines are an error", outcome(b.rewrite, D, twice_rev, d_ecc, fetch=fake), "ValueError")
nolic = "\n".join(x for x in plain.split("\n") if not b.LICENSE_LINE.match(x))
check("revision: no license line, no place for it -> error", outcome(b.rewrite, D, nolic, d_ecc, fetch=fake),
      "ValueError")
check("revision: redumper (the url is the version) never gets one",
      revision(b.rewrite(R, r_rb, r_next, fetch=fake)), 0)
check("revision: aaru (the url is the version) never gets one either", revision(a_new), 0)
calls.clear()
calls.clear()
check("rewrite: nothing to do downloads nothing", (b.rewrite(R, r_rb, r_spec, fetch=fake) == r_rb, calls),
      (True, []))
check("rewrite: a fetch that returns no sha256 is an error",
      outcome(b.rewrite, R, r_rb, r_next, fetch=lambda u: "<html>"), "ValueError")

# --- greaseweazle: our tarball in a slot, PyPI resources left to brew-pypi.py -------
GW = b.FORMULAE["greaseweazle"]
gw_rb, gw_spec = read("Formula/greaseweazle.rb"), read(GW["spec"])
check("greaseweazle: as committed", b.drift(GW, gw_rb, gw_spec), [])
# The cases below start from one state, whatever the automation left in the
# recipes today: the release's first tarball, no revision.
gw_spec = re.sub(r"(?m)^%global vendorrev .*$", "%global vendorrev %{nil}", gw_spec)
gw_rb = "\n".join(x for x in b.rewrite(GW, gw_rb, gw_spec, fetch=fake).split("\n") if not b.REVISION_LINE.match(x))
GWV = b.spec_fields(gw_spec, GW["fields"])["V"]
gw_next = gw_spec.replace(f"Version:        {GWV}\n", "Version:        9.99\n")
gw_nopypi = {k: v for k, v in GW.items() if k != "pypi"}
gw_other = r_rb.replace("  def install",
                        '  resource "idna" do\n    url "https://files.pythonhosted.org/packages/00/00/'
                        + "0" * 60 + '/idna-3.22.tar.gz"\n    sha256 "' + "0" * 64 + '"\n  end\n\n  def install', 1)
assert gw_next != gw_spec and gw_other != r_rb and "files.pythonhosted.org" in gw_rb, "fixtures did not apply"
check("greaseweazle: the start state is in step", b.drift(GW, gw_rb, gw_spec), [])
check("greaseweazle: new release -> the tarball url", [d.rsplit("/", 1)[1] for d in
      b.drift(GW, gw_rb, gw_next)], ["greaseweazle-9.99-vendored.tar.xz"])
check("greaseweazle: without the pypi mark its resources are unknown urls",
      outcome(b.drift, gw_nopypi, gw_rb, gw_spec), "ValueError")
check("a formula without the pypi mark refuses a PyPI resource", outcome(b.drift, R, gw_other, r_spec), "ValueError")
calls.clear()
gw_new = b.rewrite(GW, gw_rb, gw_next, fetch=fake)
check("greaseweazle rewrite: downloads the new tarball only", [u.rsplit("/", 1)[1] for u in calls],
      ["greaseweazle-9.99-vendored.tar.xz"])
check("greaseweazle rewrite: the PyPI resources untouched",
      [x for x in gw_new.split("\n") if "pythonhosted" in x or x.startswith("    sha256")],
      [x for x in gw_rb.split("\n") if "pythonhosted" in x or x.startswith("    sha256")])
# (from the formula without its revision line: brew-pypi.py writes one whenever
# PyPI moves under the same release)
gw_plain = "\n".join(x for x in gw_rb.split("\n") if not b.REVISION_LINE.match(x))
gw_rev = gw_plain.replace("  license ", "  revision 2\n  license ", 1)
assert "revision" not in gw_plain and gw_rev != gw_plain, "fixtures did not apply"
check("greaseweazle: a new release drops brew-pypi.py's revision", revision(b.rewrite(GW, gw_rev, gw_next, fetch=fake)),
      0)
check("greaseweazle: the same release keeps it", b.rewrite(GW, gw_rev, gw_spec, fetch=fake) == gw_rev, True)
# The same release with other vendored dependencies (vendor-pins.py): the url
# moves, the file's name does not, and installs have to take it.
gw_redo = gw_spec.replace("%global vendorrev %{nil}", "%global vendorrev -2")
assert gw_redo != gw_spec, "fixtures did not apply"
check("greaseweazle: other dependencies -> the other tarball's url", [d.split(" -- spec says ")[1].split("/download/")[1]
      for d in b.drift(GW, gw_rb, gw_redo)], [f"greaseweazle-vendored-{GWV}-2/greaseweazle-{GWV}-vendored.tar.xz"])
redone = b.rewrite(GW, gw_rev, gw_redo, fetch=fake)
check("greaseweazle: ... and the revision counts up", revision(redone), 3)
check("greaseweazle: ... from none, to 1", revision(b.rewrite(GW, gw_plain, gw_redo, fetch=fake)), 1)
check("greaseweazle: ... and back in step", b.drift(GW, redone, gw_redo), [])
check("greaseweazle: a new release after it drops the revision and the suffix",
      (revision(b.rewrite(GW, redone, gw_next, fetch=fake)),
       "vendored-9.99/greaseweazle-9.99-" in b.rewrite(GW, redone, gw_next, fetch=fake)), (0, True))

# --- casks: one url template, a version line, one checksum per architecture ---------
G = b.CASKS["redumper-gui"]
g_rb, g_spec = read("Casks/redumper-gui.rb"), read(G["spec"])
GV = b.spec_fields(g_spec, G["fields"])["V"]
g_next = g_spec.replace(f"Version:        {GV}\n", "Version:        9.8.7\n")
g_renamed = g_rb.replace("Redumper-GUI-macOS-#{arch}.dmg", "Redumper-GUI-mac-#{arch}.dmg")
g_onesha = g_rb.replace('sha256 arm:   "', 'sha256 "', 1)
g_noarch = g_rb.replace('  arch arm: "arm64", intel: "x64"\n', "")
g_twourl = g_rb.replace("  name ", '  url "https://example.org/x.dmg"\n  name ', 1)
assert len({g_rb, g_renamed, g_onesha, g_noarch, g_twourl}) == 5 and g_next != g_spec, "fixtures did not apply"
check("cask drift: redumper-gui as committed", b.drift_cask(G, g_rb, g_spec), [])
check("cask drift: new GUI release -> the version only (the url names it by #{version})",
      [d.split()[0] for d in b.drift_cask(G, g_rb, g_next)], ["version"])
check("cask drift: upstream file name changed in the cask -> url", [d.split()[0] for d in
      b.drift_cask(G, g_renamed, g_spec)], ["url"])
check("cask parse refuses a single sha256 for two architectures", outcome(b.drift_cask, G, g_onesha, g_spec),
      "ValueError")
check("cask parse refuses a missing arch line", outcome(b.drift_cask, G, g_noarch, g_spec), "ValueError")
check("cask parse refuses a second url", outcome(b.drift_cask, G, g_twourl, g_spec), "ValueError")
calls.clear()
g_new = b.rewrite_cask(G, g_rb, g_next, fetch=fake)
check("cask rewrite: in step afterwards", b.drift_cask(G, g_new, g_next), [])
check("cask rewrite: downloads both disk images of the new version",
      sorted(u.split("/download/")[1] for u in calls),
      ["v9.8.7/Redumper-GUI-macOS-arm64.dmg", "v9.8.7/Redumper-GUI-macOS-x64.dmg"])
check("cask rewrite: both checksums replaced, nothing else",
      (g_new.count("ab" * 32), g_new.count("\n"), g_new.replace("ab" * 32, "").count("sha256")),
      (2, g_rb.count("\n"), 1))
calls.clear()
check("cask rewrite: nothing to do downloads nothing", (b.rewrite_cask(G, g_rb, g_spec, fetch=fake) == g_rb, calls),
      (True, []))
check("cask rewrite: a fetch that returns no sha256 is an error",
      outcome(b.rewrite_cask, G, g_rb, g_next, fetch=lambda u: "<html>"), "ValueError")

# disc-xplorer: the url names the version twice (folder and file name), and
# upstream calls Apple silicon "ARM". Since 2.2.1 there is no Intel build, so
# the cask has no arch line, one checksum and `depends_on arch: :arm64`.
DX = b.CASKS["disc-xplorer"]
dx_rb, dx_spec = read("Casks/disc-xplorer.rb"), read(DX["spec"])
DXV = b.spec_fields(dx_spec, DX["fields"])["V"]
dx_next = dx_spec.replace(f"Version:        {DXV}\n", "Version:        9.8.7\n")
dx_arm64 = dx_rb.replace("_macOS_ARM_v#{version}", "_macOS_arm64_v#{version}")
dx_twoarch = dx_rb.replace('  version "', '  arch arm: "ARM", intel: "x64"\n\n  version "', 1)
dx_twosha = re.sub(r'sha256 "([0-9a-f]{64})"', r'sha256 arm:   "\1",\n         intel: "\1"', dx_rb, count=1)
dx_anyarch = dx_rb.replace("  depends_on arch: :arm64\n", "")
assert len({dx_rb, dx_arm64, dx_twoarch, dx_twosha, dx_anyarch}) == 5 and dx_next != dx_spec, \
    "fixtures did not apply"
check("cask drift: disc-xplorer as committed", b.drift_cask(DX, dx_rb, dx_spec), [])
check("cask drift: disc-xplorer, new release -> the version only",
      [d.split()[0] for d in b.drift_cask(DX, dx_rb, dx_next)], ["version"])
check("cask drift: disc-xplorer, arm64 for upstream's ARM -> url",
      [d.split()[0] for d in b.drift_cask(DX, dx_arm64, dx_spec)], ["url"])
check("cask parse: Apple-silicon-only cask refuses an arch line", outcome(b.drift_cask, DX, dx_twoarch, dx_spec),
      "ValueError")
check("cask parse: Apple-silicon-only cask refuses two checksums", outcome(b.drift_cask, DX, dx_twosha, dx_spec),
      "ValueError")
check("cask parse: Apple-silicon-only cask refuses a missing depends_on arch",
      outcome(b.drift_cask, DX, dx_anyarch, dx_spec), "ValueError")
calls.clear()
dx_new = b.rewrite_cask(DX, dx_rb, dx_next, fetch=fake)
check("cask rewrite: disc-xplorer in step afterwards", b.drift_cask(DX, dx_new, dx_next), [])
check("cask rewrite: disc-xplorer downloads the one zip of the new version",
      sorted(u.split("/download/")[1] for u in calls), ["v9.8.7/Disc.Xplorer_macOS_ARM_v9.8.7.zip"])
check("cask rewrite: disc-xplorer, the checksum replaced, nothing else",
      (dx_new.count("ab" * 32), dx_new.count("\n"), dx_new.replace("ab" * 32, "").count("sha256")),
      (1, dx_rb.count("\n"), 1))

# mpf-gui: the version is "<mpfver>,<mpfsnap>", and the url names our mirror release
# through its second part, so a new MPF build moves the version line only.
MG = b.CASKS["mpf-gui"]
mg_rb, mg_spec = read("Casks/mpf-gui.rb"), read(MG["spec"])
fg = b.spec_fields(mg_spec, MG["fields"])
mg_next = mg_spec.replace(fg["SNAP"], "20991231235959.deadbeef")
mg_net = mg_spec.replace(f"%global mpfnet         {fg['NET']}\n", "%global mpfnet         net12.0\n")
assert len({mg_spec, mg_next, mg_net}) == 3, "fixtures did not apply"
check("cask drift: mpf-gui as committed", b.drift_cask(MG, mg_rb, mg_spec), [])
check("cask drift: mpf-gui, new MPF build -> the version only (the url names the release by it)",
      [d.split()[0] for d in b.drift_cask(MG, mg_rb, mg_next)], ["version"])
check("cask drift: mpf-gui, MPF moved to another .NET -> the url only",
      [d.split()[0] for d in b.drift_cask(MG, mg_rb, mg_net)], ["url"])
calls.clear()
mg_new = b.rewrite_cask(MG, mg_rb, mg_next, fetch=fake)
check("cask rewrite: mpf-gui in step afterwards", b.drift_cask(MG, mg_new, mg_next), [])
check("cask rewrite: mpf-gui downloads both Avalonia zips from the mirror release of the new build",
      sorted(u.split("/download/")[1] for u in calls),
      [f"mpf-osx-20991231235959.deadbeef/MPF.Avalonia_{fg['NET']}_osx-{a}_{fg['CFG']}.zip" for a in ("arm64", "x64")])
check("cask: mpf-gui names the mirror release the formula mpf names",
      {u.split("/download/")[1].split("/")[0] for u in calls},
      {u.split("/download/")[1].split("/")[0] for u in b.expected(M, m_next)[0] if "/gmipf/" in u})

# --- sha256_of: the downloads ------------------------------------------------------
FULL = b"a release zip " * 100
FULL_SHA = hashlib.sha256(FULL).hexdigest()
ASSET = "https://github.com/o/r/releases/download/v1.2/tool-1.2-macos.zip"
ARCHIVE = "https://github.com/o/r/archive/refs/tags/v1.2.tar.gz"


class Answer:
    def __init__(self, body, length=None, broken=None):
        self.headers = {} if length is None else {"Content-Length": str(length)}
        self.body, self.broken = io.BytesIO(body), broken

    def read(self, amt=None):
        if self.broken:
            raise self.broken
        return self.body.read(amt)

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def whole():
    return Answer(FULL, len(FULL))


def short():
    return Answer(FULL[:10], len(FULL))


def chunked_short():
    return Answer(b"", broken=http.client.IncompleteRead(b"abc"))


def status(code):
    return urllib.error.HTTPError("u", code, "x", {}, None)


def listed(*digests):
    """The release as GitHub's API answers: the asset with each digest in turn."""
    return [lambda d=d: Answer(json.dumps({"assets": [{"name": "tool-1.2-macos.zip", "digest": d}]}).encode())
            for d in digests]


def fetched(downloads, url=ASSET, api=None):
    """-> (outcome of sha256_of(url), number of downloads, number of API reads, seconds slept).
    Each download takes the next of `downloads` (the last one again and again), each API read
    the next of `api`."""
    downloads, api = list(downloads), list(api if api is not None else listed(None))
    seen, waits = {"dl": 0, "api": 0}, []

    def opener(req, timeout=None):
        u = getattr(req, "full_url", req)
        kind = "api" if u.startswith("https://api.github.com/") else "dl"
        seq = api if kind == "api" else downloads
        seen[kind] += 1
        a = seq.pop(0) if len(seq) > 1 else seq[0]
        if isinstance(a, BaseException):
            raise a
        return a()

    real_open, real_sleep = urllib.request.urlopen, time.sleep
    urllib.request.urlopen, time.sleep = opener, waits.append
    try:
        with contextlib.redirect_stderr(io.StringIO()):
            got = outcome(b.sha256_of, url)
    finally:
        urllib.request.urlopen, time.sleep = real_open, real_sleep
    return got, seen["dl"], seen["api"], sum(waits)


check("download: whole body", fetched([whole])[:2], (FULL_SHA, 1))
check("download: cut short, then whole", fetched([short, whole])[:2], (FULL_SHA, 2))
got = fetched([short])
check("download: cut short every time -> an error, not the sum of what came",
      (got[0] == hashlib.sha256(FULL[:10]).hexdigest(), got[0], got[1]), (False, "Truncated", 4))
check("download: ... after waiting 5, 10 and 15 s", got[3], 30)
check("download: a TLS timeout, then whole", fetched([TimeoutError("handshake"), whole])[:2], (FULL_SHA, 2))
check("download: no connection, then whole", fetched([urllib.error.URLError("reset"), whole])[:2], (FULL_SHA, 2))
check("download: a chunked body cut short, then whole", fetched([chunked_short, whole])[:2], (FULL_SHA, 2))
check("download: 503, then whole", fetched([status(503), whole])[:2], (FULL_SHA, 2))
check("download: 429, then whole", fetched([status(429), whole])[:2], (FULL_SHA, 2))
check("download: 404 is not tried again", fetched([status(404)])[:2], ("HTTPError", 1))
check("digest: GitHub lists the same", fetched([whole], api=listed("sha256:" + FULL_SHA))[::2], (FULL_SHA, 1))
check("digest: GitHub lists another -> refused",
      fetched([whole], api=listed("sha256:" + "0" * 64))[0], "ValueError")
check("digest: none listed (an old release)", fetched([whole], api=listed(None))[0], FULL_SHA)
check("digest: asset not listed (yet)",
      fetched([whole], api=[lambda: Answer(b'{"assets": []}')])[0], FULL_SHA)
check("digest: API 502, then the answer",
      fetched([whole], api=[status(502)] + listed("sha256:" + "0" * 64))[0::2], ("ValueError", 2))
check("digest: API never answers -> an error, not unchecked",
      fetched([whole], api=[status(502)])[0::2], ("HTTPError", 4))
check("digest: a source archive is no release asset, GitHub is not asked",
      fetched([whole], url=ARCHIVE)[0::2], (FULL_SHA, 0))


def asked_with(token):
    """The Authorization header of the API read, with GH_TOKEN = token."""
    seen = []

    def opener(req, timeout=None):
        if isinstance(req, str):
            return whole()
        seen.append((req.full_url, req.get_header("Authorization")))
        return listed(None)[0]()

    real, old = urllib.request.urlopen, {k: os.environ.pop(k, None) for k in ("GH_TOKEN", "GITHUB_TOKEN")}
    urllib.request.urlopen = opener
    if token:
        os.environ["GH_TOKEN"] = token
    try:
        b.sha256_of(ASSET)
    finally:
        urllib.request.urlopen = real
        os.environ.pop("GH_TOKEN", None)
        os.environ.update({k: v for k, v in old.items() if v is not None})
    return seen


check("digest: the release by tag, with the token", asked_with("t0k"),
      [("https://api.github.com/repos/o/r/releases/tags/v1.2", "Bearer t0k")])


def cut_server():
    """A server that announces 1000 bytes, sends 10 and closes -- on every connection."""
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    s.listen(8)

    def serve():
        while True:
            try:
                c, _ = s.accept()
            except OSError:
                return
            c.recv(4096)
            c.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 1000\r\nConnection: close\r\n\r\n" + b"x" * 10)
            c.close()

    threading.Thread(target=serve, daemon=True).start()
    return s


os.environ["no_proxy"] = "127.0.0.1"
srv = cut_server()
real_sleep, time.sleep = time.sleep, lambda _: None
try:
    with contextlib.redirect_stderr(io.StringIO()):
        got = outcome(b.sha256_of, f"http://127.0.0.1:{srv.getsockname()[1]}/redumper.zip")
finally:
    time.sleep = real_sleep
    srv.close()
check("download: a real connection closed early -> an error", got, "Truncated")

# The API read needs a token, or it shares 60 requests an hour with the runner's address.
import yaml  # noqa: E402

lacking = []
for wf in sorted((ROOT / ".github" / "workflows").glob("*.yml")):
    doc = yaml.safe_load(wf.read_text(encoding="utf-8"))
    for name, job in (doc.get("jobs") or {}).items():
        for step in (job or {}).get("steps") or []:
            env = {**(doc.get("env") or {}), **((job or {}).get("env") or {}), **(step.get("env") or {})}
            if "brew-sync.py --write" in str(step.get("run", "")) and "GH_TOKEN" not in env:
                lacking.append(f"{wf.name}: {step.get('name')}")
check("every step that runs brew-sync --write has GH_TOKEN", lacking, [])

print(f"\n{failures} of the cases above disagree" if failures else "\nall cases agree")
sys.exit(1 if failures else 0)

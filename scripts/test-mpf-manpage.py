#!/usr/bin/env python3
"""Tests for the mpf manpage generator (fedora/mpf/mpf-manpage.sh).

Part 1 runs the generator against a stub binary that prints a page the way
`MPF.CLI man` and `MPF.Check man` print theirs (the text below is their
output at 3.12.0 06590c11). The stub refuses to answer unless the generator
gave it a throwaway HOME, invariant globalization and the C locale, and only
to `man`. Green: the real templates of the package. Red: a binary that fails,
prints nothing, has no OPTIONS list or fewer than five entries, names no
version, or is the other program; a template with the options line missing
or twice, a placeholder left over or none for the version. A red run must
print nothing on stdout, so the recipe cannot install half a page.

Part 2 reads the recipes: the three copies of each template are the same
file, and every lane runs the generator for both pages and installs what it
wrote, not a template.

MPF_MANPAGE_SH points part 1 at another copy of the generator, so that a
broken copy can be shown to turn this test red. Part 1 runs in every POSIX
shell found of sh and dash (Debian builds with dash).
"""
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
SCRIPT = pathlib.Path(os.environ.get("MPF_MANPAGE_SH", ROOT / "fedora" / "mpf" / "mpf-manpage.sh"))
LANES = [ROOT / "fedora" / "mpf", ROOT / "opensuse" / "mpf", ROOT / "ubuntu" / "mpf" / "debian"]
EPOCH = "1764720000"  # 2025-12-03 00:00:00 UTC
DATE = "2025-12-03"
SHA = "06590c119d9e66edad374924e1187cde0fa8f879"

STUB = """#!/bin/sh
printf '%s\\n' "$HOME" > "$STUB_SEEN"
[ "$1" = man ] && [ $# -eq 1 ] || { echo "stub: called with: $*" >&2; exit 9; }
[ "$HOME" != "$STUB_REAL_HOME" ] || { echo "stub: the builder's HOME" >&2; exit 7; }
[ "${DOTNET_SYSTEM_GLOBALIZATION_INVARIANT:-}" = 1 ] || { echo "stub: not invariant" >&2; exit 7; }
[ "${LC_ALL:-}" = C ] || { echo "stub: LC_ALL is not C" >&2; exit 7; }
case ${DOTNET_BUNDLE_EXTRACT_BASE_DIR:-} in "$HOME"*|"${TMPDIR:-/tmp}"/*) ;; *) echo "stub: extract dir" >&2; exit 7 ;; esac
case ${XDG_CONFIG_HOME:-} in "$HOME"/*) ;; *) echo "stub: XDG_CONFIG_HOME" >&2; exit 7 ;; esac
mkdir -p "$HOME/.config/mpf" && echo '{}' > "$HOME/.config/mpf/config.json"
cat "$STUB_PAGE"
exit "${STUB_RC:-0}"
"""

HEAD = '''.\\" Generated from the command-line model. Do not edit by hand.
.TH "{title}" "1" "" "{version}" "User Commands"
.SH NAME
{name} \\- CLI frontend for various dumping programs
.SH SYNOPSIS
.B {name}
[options]
.SH DESCRIPTION
{name} [standalone|system] [options]
'''

ENTRIES = [
    (".B ?, h, help", "Show this help\n.sp\nBuilt\\-in to most of the programs is a basic help text."),
    (".B man", "Generate a man page"),
    (".B version", "Display the program version"),
    (".B lc, listcodes", "List supported comment/content site codes"),
    (".B lp, listprograms", "List supported dumping program outputs"),
    (".B \\-u=, \\-\\-use=", "Override configured dumping program name"),
    (".B \\-d=, \\-\\-device=", "Physical drive path (Required if no custom parameters set)"),
]

TAIL = """.SH NOTES
Dumping program paths and other settings can be found in the config.json file
generated next to the program by default.
"""


def page(title="MPF.CLI", name="MPF.CLI", version=f"3.12.0-{SHA}", entries=ENTRIES, options=True):
    s = HEAD.format(title=title, name=name, version=version)
    if options:
        s += ".SH OPTIONS\n"
        for head, text in entries:
            s += f".TP\n{head}\n{text}\n"
    return s + TAIL


TEMPLATE = """.TH MPF-CLI 1 "@DATE@" "MPF @VERSION@" "User Commands"
.SH NAME
mpf-cli \\- test
.SH OPTIONS
Intro.
@MPF_OPTIONS@
.SH FILES
.I @LIBDIR@/mpf-cli/MPF.CLI
"""

failures = []
count = 0


def check(name, ok, detail=""):
    global count
    count += 1
    if not ok:
        failures.append(f"{name}: {detail}")


def run(tmp, shell, upstream, template, libdir="/usr/lib64", rc=0):
    stub = tmp / "MPF.CLI"
    stub.write_text(STUB)
    stub.chmod(0o755)
    pg = tmp / "page.1"
    pg.write_text(upstream)
    if isinstance(template, str):
        tp = tmp / "mpf-cli.1.in"
        tp.write_text(template)
    else:
        tp = template
    seen = tmp / "seen"
    seen.unlink(missing_ok=True)
    work = tmp / "work"
    work.mkdir(exist_ok=True)
    env = dict(os.environ)
    env.update(STUB_PAGE=str(pg), STUB_RC=str(rc), STUB_SEEN=str(seen),
               STUB_REAL_HOME=env.get("HOME", ""), SOURCE_DATE_EPOCH=EPOCH, TMPDIR=str(work))
    r = subprocess.run([shell, str(SCRIPT), str(stub), str(tp), libdir],
                       env=env, capture_output=True, text=True)
    home = seen.read_text().strip() if seen.exists() else ""
    left = sorted(p.name for p in work.iterdir())
    return r, home, left


def red(name, r, left):
    check(f"{name}: exit not 0", r.returncode != 0, f"exit {r.returncode}")
    check(f"{name}: nothing on stdout", r.stdout == "", r.stdout[:200])
    check(f"{name}: says why", "mpf-manpage.sh:" in r.stderr, r.stderr[-300:])
    check(f"{name}: work dir removed", left == [], f"{left}")


def part1(shell):
    with tempfile.TemporaryDirectory() as t:
        t = pathlib.Path(t)
        s = f"[{shell}]"

        # Green: the package's own templates, both programs.
        for prog, title, tmpl, lib in (("cli", "MPF.CLI", "mpf-cli.1.in", "/usr/lib64"),
                                       ("check", "MPF.CHECK", "mpf-check.1.in", "/usr/lib")):
            r, home, left = run(t, shell, page(title=title, name=title), LANES[0] / tmpl, libdir=lib)
            n = f"{s} {prog} page"
            check(f"{n}: exit 0", r.returncode == 0, f"exit {r.returncode}: {r.stderr[-300:]}")
            out = r.stdout
            th = f'.TH MPF-{prog.upper()} 1 "{DATE}" "MPF 3.12.0 ({SHA[:8]})" "User Commands"'
            check(f"{n}: .TH line", out.splitlines()[:1] == [th], out.splitlines()[:1])
            check(f"{n}: every entry", out.count("\n.TP\n") >= len(ENTRIES), out.count("\n.TP\n"))
            check(f"{n}: no placeholder left", not re.search(r"@[A-Z_]+@", out), "")
            check(f"{n}: libdir", f"{lib}/mpf-{prog}/MPF." in out, "")
            sec = re.search(r"^\.SH OPTIONS\n(.*?)^\.SH ", out, re.S | re.M)
            body = sec.group(1) if sec else ""
            check(f"{n}: entries inside OPTIONS", body.count(".TP\n") == len(ENTRIES), body[-200:])
            check(f"{n}: upstream NOTES not taken", "config.json file\ngenerated next" not in out, "")
            check(f"{n}: HOME was a throwaway", home and home != os.environ.get("HOME"), home)
            check(f"{n}: HOME removed", home and not os.path.exists(home), home)
            check(f"{n}: work dir removed", left == [], f"{left}")
            if shutil.which("groff"):
                g = subprocess.run(["groff", "-ww", "-z", "-man"], input=out, capture_output=True,
                                   text=True, env=dict(os.environ, LC_ALL="C"))
                check(f"{n}: groff -ww clean", g.returncode == 0 and not g.stderr, g.stderr)

        # A version that is not <version>-<commit> is kept as it is.
        r, _, _ = run(t, shell, page(version="3.13.0"), TEMPLATE)
        check(f"{s} plain version: kept", '"MPF 3.13.0"' in r.stdout, r.stdout[:120])

        # Red.
        r, _, left = run(t, shell, page(), TEMPLATE, rc=1)
        red(f"{s} binary exits 1", r, left)
        r, _, left = run(t, shell, "", TEMPLATE)
        red(f"{s} binary prints nothing", r, left)
        r, _, left = run(t, shell, page(entries=ENTRIES[:4]), TEMPLATE)
        red(f"{s} four entries", r, left)
        r, _, left = run(t, shell, page(options=False), TEMPLATE)
        red(f"{s} no OPTIONS section", r, left)
        r, _, left = run(t, shell, page(version=""), TEMPLATE)
        red(f"{s} no version", r, left)
        r, _, left = run(t, shell, page(version="3.12.0 beta"), TEMPLATE)
        red(f"{s} version with a space", r, left)
        r, _, left = run(t, shell, page(title="MPF.CHECK", name="MPF.Check"), TEMPLATE)
        red(f"{s} the other program", r, left)
        r, _, left = run(t, shell, page(), TEMPLATE.replace("@MPF_OPTIONS@\n", ""))
        red(f"{s} template without the options line", r, left)
        r, _, left = run(t, shell, page(), TEMPLATE.replace("@MPF_OPTIONS@\n", "@MPF_OPTIONS@\n" * 2))
        red(f"{s} template with the options line twice", r, left)
        r, _, left = run(t, shell, page(), TEMPLATE + "@MPF_SOMETHING@\n")
        red(f"{s} unknown placeholder", r, left)
        r, _, left = run(t, shell, page(), TEMPLATE.replace("@VERSION@", "3.12.0"))
        red(f"{s} template without @VERSION@", r, left)
        r, _, left = run(t, shell, page(), TEMPLATE, libdir="usr/lib64")
        red(f"{s} relative libdir", r, left)


def part2():
    for tmpl in ("mpf-cli.1.in", "mpf-check.1.in"):
        texts = [(lane / tmpl).read_bytes() if (lane / tmpl).exists() else None for lane in LANES]
        check(f"{tmpl}: in all three lanes", None not in texts, f"{[t is not None for t in texts]}")
        check(f"{tmpl}: three identical copies", len(set(texts)) == 1, "")
    for page_ in ("mpf-cli.1", "mpf-check.1"):
        for lane in LANES:
            check(f"{lane.relative_to(ROOT)}/{page_}: no hand-written copy left",
                  not (lane / page_).exists(), "")
    recipes = [ROOT / "fedora/mpf/mpf.spec", ROOT / "opensuse/mpf/mpf.spec",
               ROOT / "ubuntu/mpf/debian/rules"]
    for rec in recipes:
        text = rec.read_text()
        lines = [ln for ln in text.splitlines() if not ln.lstrip().startswith("#")]
        gen = [ln for ln in lines if "mpf-manpage.sh" in ln or "SOURCE9}" in ln]
        name = rec.relative_to(ROOT)
        check(f"{name}: runs the generator for MPF.CLI",
              any(re.search(r"cli/MPF\.CLI\s", ln) and "mpf-cli.1.in" in ln or
                  re.search(r"cli/MPF\.CLI\s.*SOURCE5", ln) for ln in gen), f"{gen}")
        check(f"{name}: runs the generator for MPF.Check",
              any(re.search(r"MPF\.Check\s", ln) and "mpf-check.1.in" in ln or
                  re.search(r"MPF\.Check\s.*SOURCE4", ln) for ln in gen), f"{gen}")
        raw = [ln for ln in lines if re.search(r"install\b.*(SOURCE[45]\}|\.1\.in)", ln)]
        check(f"{name}: installs no template", not raw, f"{raw}")
    spec_sources = {}
    for rec in recipes[:2]:
        src = dict(re.findall(r"^Source(\d+):\s+(\S+)", rec.read_text(), re.M))
        spec_sources[rec] = src
        check(f"{rec.relative_to(ROOT)}: Source4 is the check template",
              src.get("4", "").endswith("/mpf-check.1.in") or src.get("4") == "mpf-check.1.in", src.get("4"))
        check(f"{rec.relative_to(ROOT)}: Source5 is the cli template",
              src.get("5", "").endswith("/mpf-cli.1.in") or src.get("5") == "mpf-cli.1.in", src.get("5"))
        check(f"{rec.relative_to(ROOT)}: Source9 is the generator",
              src.get("9", "").endswith("/mpf-manpage.sh") or src.get("9") == "mpf-manpage.sh", src.get("9"))


shells = [sh for sh in ("sh", "dash") if shutil.which(sh)]
for sh in shells:
    part1(sh)
part2()
if failures:
    for f in failures:
        print(f"FAIL {f}")
    print(f"{len(failures)} of {count} checks failed")
    sys.exit(1)
print(f"ok: {count} checks ({', '.join(shells)})")

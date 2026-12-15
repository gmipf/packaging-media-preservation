#!/bin/sh
# Build helper of the greaseweazle package, for every lane.
#
#   greaseweazle-build.sh install <python> <version> <dir>
#       In the unpacked source tree: compile and install the vendored
#       dependencies and greaseweazle into <dir>, the package's private
#       directory as staged in the build tree.
#   greaseweazle-build.sh compile <python> <dir> <libdir>
#       Byte-compile <dir>, which the package installs as <libdir>.
#   greaseweazle-build.sh wrapper <python> <libdir>
#       Print the gw command, which runs greaseweazle from <libdir>.
#   greaseweazle-build.sh manpage <python> <dir> <version>
#       Print gw(1), from the help of each action.
#   greaseweazle-build.sh selftest <python> <dir>
#       Convert test images to flux and back, and compare.
#
# fedora/greaseweazle/ holds the original. The openSUSE spec fetches it through
# its URL, the Debian lane carries a byte-identical copy in debian/, and lint.sh
# fails when the copy differs.
#
# WHY A PRIVATE DIRECTORY
# Greaseweazle needs bitarray 3 or newer, which most of our targets do not
# ship (scripts/python-vendor-tarball.sh lists them), and some lack crcmod or
# pyserial. The source tarball carries pinned sdists of all three in vendor/;
# they are compiled here, for the Python of the build root, and installed next
# to greaseweazle in a directory only gw reads. Nothing lands in the system's
# site-packages, so no other program sees these versions. Only Python and
# requests (used by `gw info` and `gw update`) come from the distribution.
#
# Nothing here falls back. A vendored package that does not build its C
# extension, an action whose help this script cannot read, or a test image
# that does not come back byte for byte fails the build.
set -eu

me=greaseweazle-build.sh
fail() {
    echo "$me: $*" >&2
    exit 1
}

# The private directory holds exactly these, each with its C extension (crcmod
# without one would quietly fall back to pure Python).
PACKAGES="bitarray crcmod greaseweazle serial"
EXTENSIONS="bitarray/_bitarray crcmod/_crcfunext greaseweazle/optimised/optimised"

absolute() {
    case $1 in
        /*) printf '%s\n' "$1" ;;
        *) printf '%s/%s\n' "$PWD" "$1" ;;
    esac
}

workdir() {
    WORK=$(mktemp -d "${TMPDIR:-/tmp}/greaseweazle-build.XXXXXX")
    trap 'rm -rf "$WORK"' EXIT
}

check_python() {
    [ -x "$1" ] || fail "'$1' is not an executable file"
    case $1 in
        /*) ;;
        *) fail "the interpreter goes into gw's first line, so it must be an absolute path: '$1'" ;;
    esac
}

check_version() {
    case $1 in
        '' | *[!0-9.]* | .* | *.) fail "not a release version this script writes into setup.py: '$1'" ;;
    esac
}

# The gw command. -s: no user site-packages, so a bitarray or requests a user
# installed with pip cannot shadow the ones this package was built and tested
# with. The private directory goes first on the path for the same reason.
wrapper_text() {
    cat <<EOF
#!$1 -s
# gw, the Greaseweazle command line, as packaged: greaseweazle and the
# dependencies it was built with live in $2.
import sys
sys.path.insert(0, "$2")
from greaseweazle.cli import main
sys.exit(main())
EOF
}

cmd_install() {
    [ $# -eq 3 ] || fail "usage: install <python> <version> <dir>"
    py=$1 version=$2 dest=$(absolute "$3")
    check_python "$py"
    check_version "$version"
    [ -f setup.py ] && [ -d vendor ] && [ -d src/greaseweazle ] ||
        fail "run this in the unpacked source tree (setup.py, vendor/, src/greaseweazle/)"
    [ ! -e "$dest" ] || fail "'$dest' exists already"

    # setup.py asks setuptools_scm for the version, which reads it from git.
    # The tarball has no .git, and EL8's python3.12 has no setuptools_scm; the
    # version is known, so it is handed over directly. setup.py writes it into
    # greaseweazle/__init__.py, from where gw prints it and stamps it into the
    # images it writes.
    sed -i "s/^from setuptools_scm import get_version\$/get_version = lambda: '$version'/" setup.py
    grep -qx "get_version = lambda: '$version'" setup.py ||
        fail "setup.py no longer imports get_version from setuptools_scm on a line of its own"

    # pip, not setup.py: every lane has it, and with these options it builds
    # from the directory given and nothing else. No index, no dependency
    # resolution (the vendored versions are the dependencies), no isolated
    # build environment (it would have to download setuptools). The vendored
    # sdists are unpacked inside the build tree, so the compiler sees their
    # sources where the build root's debug and lint tools look for them.
    home=$(mktemp -d "${TMPDIR:-/tmp}/greaseweazle-home.XXXXXX")
    rm -rf vendor-build
    mkdir vendor-build
    for s in vendor/*.tar.gz; do
        tar -xzf "$s" -C vendor-build
    done
    # Their licenses, for the package to ship next to greaseweazle's own, as
    # vendor-licenses/<name>-<version>-LICENSE*.
    rm -rf vendor-licenses
    mkdir vendor-licenses
    for d in vendor-build/*/; do
        n=$(basename "$d")
        set -- "$d"LICENSE*
        [ -e "$1" ] || fail "no LICENSE file in $n"
        for l in "$@"; do
            cp "$l" "vendor-licenses/$n-$(basename "$l")"
        done
    done
    for d in vendor-build/*/ ./; do
        echo "$me: installing $d"
        HOME=$home PIP_NO_INPUT=1 PIP_DISABLE_PIP_VERSION_CHECK=1 \
            "$py" -m pip install --no-index --no-deps --no-build-isolation \
            --no-cache-dir --no-compile --target "$dest" "$d" ||
            fail "pip could not build and install $d"
    done
    rm -rf "$home"

    # pip's own records: bin/ holds console scripts for the build root's
    # interpreter (gw comes from `wrapper`), and *.dist-info would tell
    # dependency generators that read them that this package needs the
    # distribution's bitarray, crcmod and pyserial.
    rm -rf "${dest:?}/bin" "${dest:?}"/*.dist-info
    # And what rpmlint and lintian object to in a directory of modules: most
    # of pyserial's start with a "#!" line, though none is run as a script
    # (and some name plain python or jython), and bitarray installs its C
    # headers and a py.typed marker, for extensions compiled against it and
    # for type checkers. gw needs none of it.
    "$py" -I - "$dest" <<'PY' || fail "could not tidy $dest"
import os, sys
shebangs = dropped = 0
for root, dirs, files in os.walk(sys.argv[1]):
    for name in files:
        path = os.path.join(root, name)
        if name.endswith('.h') or name == 'py.typed':
            os.remove(path)
            dropped += 1
        elif name.endswith('.py'):
            with open(path, 'rb') as f:
                data = f.read()
            if data.startswith(b'#!'):
                # A coding line second becomes first, where it still counts.
                with open(path, 'wb') as f:
                    f.write(data.partition(b'\n')[2])
                shebangs += 1
print('greaseweazle-build.sh: removed %d "#!" lines from modules, %d headers and markers'
      % (shebangs, dropped))
PY
    found=$(cd "$dest" && printf '%s\n' * | LC_ALL=C sort | tr '\n' ' ' | sed 's/ $//')
    [ "$found" = "$PACKAGES" ] ||
        fail "$dest holds '$found', expected '$PACKAGES'"
    for e in $EXTENSIONS; do
        set -- "$dest/$e".*.so
        [ -e "$1" ] && [ $# -eq 1 ] ||
            fail "no single built $e.*.so in $dest: the C extension did not build"
    done
    got=$(cat "$dest/greaseweazle/__init__.py")
    [ "$got" = "__version__ = '$version'" ] ||
        fail "greaseweazle/__init__.py says '$got', expected version $version"
    echo "$me: installed $PACKAGES into $dest"
}

cmd_compile() {
    [ $# -eq 3 ] || fail "usage: compile <python> <dir> <libdir>"
    py=$1 dir=$2 libdir=$3
    check_python "$py"
    [ -d "$dir/greaseweazle" ] || fail "'$dir' holds no greaseweazle"
    # checked-hash: the .pyc records a hash of its source instead of the
    # source's mtime, which rpm and dpkg may change after this runs.
    "$py" -m compileall -q -d "$libdir" --invalidation-mode checked-hash "$dir" ||
        fail "byte-compiling $dir failed"
}

cmd_wrapper() {
    [ $# -eq 2 ] || fail "usage: wrapper <python> <libdir>"
    check_python "$1"
    wrapper_text "$1" "$2"
}

# A gw that runs from <dir> in the build tree, written by the same function as
# the one the package installs, so the manpage and the selftest run that code.
# It is called gw because argparse names every action after the script.
build_gw() {
    mkdir -p "$WORK/bin" "$WORK/home"
    wrapper_text "$1" "$(absolute "$2")" > "$WORK/bin/gw"
    chmod +x "$WORK/bin/gw"
}

# Everything gw prints goes to stderr (cli.py points stdout there).
run_gw() {
    HOME=$WORK/home LC_ALL=C LANG=C COLUMNS=80 "$WORK/bin/gw" "$@" < /dev/null 2>&1
}

# roff-escape one line of text: backslashes and hyphens, and a leading dot or
# quote that would make the line a request.
roff() {
    printf '%s\n' "$1" | sed -e 's/\\/\\e/g' -e 's/-/\\-/g' -e "s/^\([.']\)/\\\\\&\1/"
}

# The help of one action, verbatim, as a no-fill block.
help_block() {
    echo ".nf"
    while IFS= read -r line; do
        roff "$line"
    done < "$1"
    echo ".fi"
}

cmd_manpage() {
    [ $# -eq 3 ] || fail "usage: manpage <python> <dir> <version>"
    py=$1 dir=$2 version=$3
    check_python "$py"
    check_version "$version"
    workdir
    build_gw "$py" "$dir"

    # `gw --help` lists the actions and exits 1: it is the usage cli.py prints
    # for anything that is not an action.
    rc=0
    run_gw --help > "$WORK/usage" || rc=$?
    [ "$rc" -eq 1 ] || { cat "$WORK/usage" >&2; fail "'gw --help' exited $rc, expected 1"; }
    # "  convert     Convert between image formats.": the actions follow
    # "Actions:", one per line, the name and its description.
    sed -n '/^Actions:$/,$p' "$WORK/usage" | sed 1d > "$WORK/actions"
    if grep -qvE '^  [a-z]+ +[A-Z].*\.$' "$WORK/actions"; then
        cat "$WORK/usage" >&2
        fail "an action line this script cannot read"
    fi
    n=$(wc -l < "$WORK/actions")
    [ "$n" -ge 10 ] || { cat "$WORK/usage" >&2; fail "$n actions listed, at least 10 expected"; }

    # Each action's help: `gw <action> --help` exits 0, and starts with its
    # usage line. One that dispatches to sub-actions instead prints
    # "usage: gw pin get|set [-h] ..." and exits 1; then each sub-action's.
    : > "$WORK/sections"
    while read -r action desc; do
        rc=0
        run_gw "$action" --help > "$WORK/h" || rc=$?
        first=$(head -n 1 "$WORK/h")
        subs=""
        if [ "$rc" -eq 0 ]; then
            case $first in
                "usage: gw $action "* | "usage: gw $action") ;;
                *) cat "$WORK/h" >&2; fail "'gw $action --help' does not start with its usage line" ;;
            esac
        else
            subs=$(printf '%s\n' "$first" | sed -n "s/^usage: gw $action \([a-z|]*\) \[-h\] \.\.\.\$/\1/p" | tr '|' ' ')
            [ -n "$subs" ] || { cat "$WORK/h" >&2; fail "'gw $action --help' exited $rc"; }
        fi
        {
            printf '.SS %s\n' "$action"
            if [ -z "$subs" ]; then
                # The help repeats the description from the list of actions.
                help_block "$WORK/h"
            else
                roff "$desc"
                for sub in $subs; do
                    rc=0
                    run_gw "$action" "$sub" --help > "$WORK/hs" || rc=$?
                    [ "$rc" -eq 0 ] || { cat "$WORK/hs" >&2; fail "'gw $action $sub --help' exited $rc"; }
                    case $(head -n 1 "$WORK/hs") in
                        "usage: gw $action $sub "*) ;;
                        *) cat "$WORK/hs" >&2; fail "'gw $action $sub --help' does not start with its usage line" ;;
                    esac
                    help_block "$WORK/hs"
                done
            fi
        } >> "$WORK/sections"
    done < "$WORK/actions"

    date=$(date -u -d "@${SOURCE_DATE_EPOCH:-$(date +%s)}" +%Y-%m-%d)
    {
        printf '.TH GW 1 "%s" "greaseweazle %s" "User Commands"\n' "$date" "$version"
        cat <<'ROFF'
.SH NAME
gw \- read and write floppy disks with a Greaseweazle
.SH SYNOPSIS
.B gw
[\fB\-\-time\fR] \fIaction\fR [\fIoptions\fR] ...
.br
.B gw
\fIaction\fR \fB\-\-help\fR
.SH DESCRIPTION
.B gw
is the host tool of the Greaseweazle, a USB adapter that connects a PC
floppy drive, or a Shugart drive of an older machine, to a computer and
reads and writes the disk's magnetic flux directly.
.PP
.B gw read
reads a disk into an image file and
.B gw write
writes one back. A flux image (such as
.BR .scp ,
.B .hfe
or KryoFlux
.BR .raw )
keeps the disk as the drive saw it, copy protection and all; a sector
image (such as
.BR .img ,
.BR .adf ,
.B .d64
or
.BR .imd )
keeps only the data, decoded with the format given by
.BR \-\-format .
.B gw convert
converts between image types without a Greaseweazle attached. The other
actions control the drive and the adapter, and update the adapter's
firmware.
.PP
The output of every action goes to standard error. The exit status is 0
on success and 1 otherwise.
.PP
This build cannot read Teledisk
.RB ( .td0 )
images that use "advanced compression": the decompressor upstream ships
for them is not freely licensed and is left out, as in Debian's package.
Every other Teledisk image can be read.
.SH ACCESS TO THE ADAPTER
The package installs a udev rule that grants the user logged in at the
seat access to a connected Greaseweazle, so
.B gw
needs neither
.B sudo
nor membership in a group such as
.BR dialout .
The rule also links the adapter's serial device to
.IR /dev/greaseweazle ,
and keeps ModemManager from probing it.
.SH OPTIONS
.TP
.B \-\-time
Print the time the action took.
.TP
.BR \-h ", " \-\-help
After an action: print the help of that action, as below.
.SH ACTIONS
ROFF
        cat "$WORK/sections"
        cat <<'ROFF'
.SH ENVIRONMENT
.TP
.B GW_OPT
If set to a value that does not start with
.BR y ,
.B gw
does not use its compiled routines and runs slower.
.SH FILES
.TP
.I /usr/lib/udev/rules.d/49\-greaseweazle.rules
The udev rule above.
.SH SEE ALSO
.UR https://github.com/keirf/greaseweazle/wiki
The Greaseweazle wiki
.UE
ROFF
    } > "$WORK/page.1"
    cat "$WORK/page.1"
}

# One round trip: a deterministic image of the given size, converted to a flux
# image and back with the given disk format. The decoded image must equal the
# original byte for byte.
roundtrip() {
    fmt=$1 ext=$2 size=$3 flux=$4
    "$PY" -c "
import random, sys
r = random.Random(1923)
sys.stdout.buffer.write(bytes(r.getrandbits(8) for _ in range($size)))
" > "$WORK/in.$ext"
    rc=0
    run_gw convert --format="$fmt" "$WORK/in.$ext" "$WORK/mid.$flux" > "$WORK/log" || rc=$?
    [ "$rc" -eq 0 ] || { cat "$WORK/log" >&2; fail "$fmt: $ext -> $flux exited $rc"; }
    rc=0
    run_gw convert --format="$fmt" "$WORK/mid.$flux" "$WORK/back.$ext" > "$WORK/log" || rc=$?
    [ "$rc" -eq 0 ] || { cat "$WORK/log" >&2; fail "$fmt: $flux -> $ext exited $rc"; }
    # The red control: the flux image is not the sector image under another name.
    [ "$(wc -c < "$WORK/mid.$flux")" -gt "$size" ] ||
        fail "$fmt: the flux image is no larger than the sector image"
    a=$(sha256sum < "$WORK/in.$ext") b=$(sha256sum < "$WORK/back.$ext")
    [ "$a" = "$b" ] || { cat "$WORK/log" >&2; fail "$fmt: the image did not come back byte for byte"; }
    echo "$me: $fmt: $ext -> $flux -> $ext, byte for byte"
    rm -f "$WORK/in.$ext" "$WORK/mid.$flux" "$WORK/back.$ext"
}

cmd_selftest() {
    [ $# -eq 2 ] || fail "usage: selftest <python> <dir>"
    PY=$1 dir=$2
    check_python "$PY"
    workdir
    build_gw "$PY" "$dir"
    # The compiled routines must load: without them gw only warns, and runs.
    "$PY" -s -c "
import importlib, sys
sys.path.insert(0, sys.argv[1])
from greaseweazle import optimised
from greaseweazle.optimised import optimised as ext
import bitarray, serial
# The submodule itself: the package's __init__ rebinds the name crcmod.crcmod.
crc = importlib.import_module('crcmod.crcmod')
assert optimised.enabled, 'greaseweazle: compiled routines not loaded'
assert crc._usingExtension, 'crcmod: C extension not loaded'
for m in (ext, bitarray, crc, serial):
    assert m.__file__.startswith(sys.argv[1] + '/'), m.__file__ + ' is not from ' + sys.argv[1]
print('$me: compiled routines loaded; bitarray', bitarray.__version__, '- crcmod and pyserial from', sys.argv[1])
" "$(absolute "$dir")" || fail "the private directory does not load as built"
    # IBM PC MFM, Amiga and Commodore 64 GCR (as 40 tracks, the size gw
    # writes for this format): three decoders of the compiled
    # routines, with crcmod and bitarray in the path.
    roundtrip ibm.1440 img 1474560 scp
    roundtrip amiga.amigados adf 901120 scp
    roundtrip commodore.1541 d64 196608 scp
    echo "$me: selftest passed"
}

[ $# -ge 1 ] || fail "usage: $me install|compile|wrapper|manpage|selftest ..."
sub=$1
shift
case $sub in
    install) cmd_install "$@" ;;
    compile) cmd_compile "$@" ;;
    wrapper) cmd_wrapper "$@" ;;
    manpage) cmd_manpage "$@" ;;
    selftest) cmd_selftest "$@" ;;
    *) fail "unknown command '$sub'" ;;
esac

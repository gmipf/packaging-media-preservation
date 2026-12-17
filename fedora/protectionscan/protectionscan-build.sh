#!/bin/sh
# Build helper of the protectionscan package, for every lane.
#
#   protectionscan-build.sh verify <zip> ...                  each zip is a pinned one
#   protectionscan-build.sh wrapper <binary>                  print /usr/bin/protectionscan
#   protectionscan-build.sh manpage <binary> <version> <dir>  print protectionscan(1)
#   protectionscan-build.sh selftest <binary>                 run it: --help and one scan
#
# fedora/protectionscan/ holds the original. The openSUSE spec fetches it
# through its URL, the Debian lane carries a byte-identical copy in debian/,
# and lint.sh fails when the copy differs.
#
# Nothing here falls back. A zip that is not pinned, a binary that does not
# start, a help text without its option list, a scan that finds nothing: each
# one fails the build, before anything reaches stdout.
set -eu

# The sha256 of upstream's release zips, as GitHub records them for the release
# assets. The version is part of each name, so a spec bumped without new pins
# fails `verify` by name, not by a checksum nobody can explain.
# watch-protectionscan.yml writes this block.
PINS='0db354a306c982ce04276a1fccd6901d22ca31d653c052b0d9e49d4dd2e7efb2  ProtectionScan_3.10.1_net11.0_linux-x64_release.zip
f51551cb9559b36fd8967955dbf98733bef4cf32701e7c0fe5faa8917742d4ec  ProtectionScan_3.10.1_net11.0_linux-arm64_release.zip'

# The glibc minor the libGrindCore inside the binary needs (GLIBC_2.34 in
# 3.10.0, both arches). The wrapper's guard compares against it, and
# watch-protectionscan.yml measures every release it takes and goes red when
# the library needs another one.
GRIND_GLIBC=34

me=protectionscan-build.sh
fail() {
    echo "$me: $*" >&2
    exit 1
}

# A run of the binary that reads and writes nothing of the builder's. The
# single-file bundle unpacks its native library under $HOME/.net unless told
# otherwise, and a HOME it cannot write ends the program before main (exit 159).
# Invariant globalization keeps ICU out of the build root: the package depends
# on ICU, the build does not need it. LC_ALL=C keeps the text English.
# run_bin <workdir> <binary> <args...>, from inside the directory it should write to.
run_bin() {
    w=$1
    shift
    mkdir -p "$w/home"
    HOME=$w/home DOTNET_BUNDLE_EXTRACT_BASE_DIR=$w/extract \
        DOTNET_SYSTEM_GLOBALIZATION_INVARIANT=1 LC_ALL=C LANG=C TERM=dumb "$@"
}

# The binary runs from inside the work directory, so a relative path is
# resolved against the directory this script was called from (the specs and
# debian/rules pass the unpacked binary relative to the build tree).
absolute() {
    case $1 in
        /*) printf '%s\n' "$1" ;;
        *) printf '%s/%s\n' "$PWD" "$1" ;;
    esac
}

workdir() {
    WORK=$(mktemp -d "${TMPDIR:-/tmp}/protectionscan-build.XXXXXX")
    trap 'rm -rf "$WORK"' EXIT
}

cmd_verify() {
    [ $# -ge 1 ] || fail "usage: verify <zip> ..."
    for z in "$@"; do
        [ -f "$z" ] || fail "no file '$z'"
        name=${z##*/}
        want=$(printf '%s\n' "$PINS" | awk -v n="$name" '$2 == n { print $1 }')
        case $want in
            '') fail "$name is not pinned in $me (pinned: $(printf '%s\n' "$PINS" | awk '{ printf "%s ", $2 }'))" ;;
            *[!0-9a-f]*) fail "$name is pinned more than once, or not as a sha256" ;;
        esac
        [ ${#want} -eq 64 ] || fail "the pin of $name is not a sha256: '$want'"
        got=$(sha256sum < "$z" | awk '{ print $1 }')
        [ "$got" = "$want" ] || fail "$name has sha256 $got, pinned is $want"
        echo "$me: $name matches its pin"
    done
}

cmd_wrapper() {
    [ $# -eq 1 ] || fail "usage: wrapper <binary as installed>"
    case $1 in
        /*) ;;
        *) fail "the binary must be an absolute path: '$1'" ;;
    esac
    case $1 in
        *[!A-Za-z0-9/._-]*) fail "the path holds a character the wrapper does not quote: '$1'" ;;
    esac
    cat <<EOF
#!/bin/sh
# protectionscan: starts ProtectionScan, $1.
# Written by protectionscan-build.sh when the package was built.
#
# PS-GLIBC-GUARD: ProtectionScan opens some compressed archives through the
# libGrindCore library it bundles, which needs glibc 2.$GRIND_GLIBC or newer. On an
# older glibc (Enterprise Linux 8 has 2.28) that library does not load, and
# ProtectionScan does not say so. Measured on AlmaLinux 8 (2026-12-14): a file
# SafeDisc is detected by went unreported inside a .tar.gz, with exit code 0
# and nothing on stderr, while the same file in a folder or a .zip was found.
# Below that glibc this wrapper does not start a scan that opens archives;
# -na/--no-archives turns archive scanning off and is let through.
#
# ProtectionScan's parser, measured on 3.10.0: -na and --no-archives count
# anywhere on the command line, also as -na=<anything> (even -na=false turns it
# on), and only in lower case; -- ends nothing. Help is printed without
# arguments and when the FIRST argument is -?, -h or --help.
grind_glibc=$GRIND_GLIBC
glibc=\$(getconf GNU_LIBC_VERSION 2>/dev/null)
glibc=\${glibc#glibc }
grind_ok=1
case "\$glibc" in
    2.*)
        gmin=\${glibc#2.}
        gmin=\${gmin%%.*}
        case "\$gmin" in
            ''|*[!0-9]*) ;;
            *) [ "\$gmin" -lt "\$grind_glibc" ] && grind_ok=0 ;;
        esac
        ;;
esac
if [ "\$grind_ok" = 0 ] && [ \$# -gt 0 ]; then
    scan=1
    case "\$1" in -\\?|-h|--help) scan=0 ;; esac
    for a in "\$@"; do
        case "\$a" in -na|--no-archives|-na=*|--no-archives=*) scan=0 ;; esac
    done
    if [ "\$scan" = 1 ]; then
        cat >&2 <<MSG
\${0##*/}: not scanning: the library ProtectionScan opens compressed archives
with needs glibc 2.\$grind_glibc, and this system has \$glibc. A protection inside
such an archive would go unreported, without an error.
Add -na (--no-archives) to scan without opening archives.
MSG
        exit 1
    fi
fi
exec $1 "\$@"
EOF
}

# roff-escape one line of text: backslashes and hyphens, and a leading dot or
# quote that would make the line a request.
roff() {
    printf '%s\n' "$1" | sed -e 's/\\/\\e/g' -e 's/-/\\-/g' -e "s/^\([.']\)/\\\\\&\1/"
}

cmd_manpage() {
    [ $# -eq 3 ] || fail "usage: manpage <binary> <version> <libdir>"
    bin=$(absolute "$1") version=$2 libdir=$3
    case $libdir in
        /*) ;;
        *) fail "the libdir must be an absolute path: '$libdir'" ;;
    esac
    case $version in
        '' | *[!A-Za-z0-9.+~-]*) fail "a version this script does not write into a page: '$version'" ;;
    esac
    workdir
    rc=0
    (cd "$WORK" && run_bin "$WORK" "$bin" --help) > "$WORK/help" 2> "$WORK/stderr" || rc=$?
    cat "$WORK/stderr" >&2
    [ "$rc" -eq 0 ] || fail "'$bin --help' exited $rc"
    help_fail() {
        echo "$me: '$bin --help' printed:" >&2
        cat "$WORK/help" >&2
        fail "$*"
    }
    [ "$(head -n 1 "$WORK/help")" = "Protection Scanner" ] || help_fail "not the help of ProtectionScan"

    # "  -nc, --no-contents          Disable scanning for content checks": the
    # flags, two or more blanks, the description. Only below "Available options:".
    awk '
        /^Available options:$/ { on = 1; next }
        on && /^  -/ {
            line = substr($0, 3)
            if (!match(line, /  +/)) { bad = 1; exit }
            flags = substr(line, 1, RSTART - 1)
            desc = substr(line, RSTART + RLENGTH)
            if (desc == "") { bad = 1; exit }
            print flags "\t" desc
            n++
            next
        }
        on && /[^ ]/ { bad = 1; exit }
        END { if (bad || !on) exit 1 }
    ' "$WORK/help" > "$WORK/options" || help_fail "an option line this script cannot read"
    entries=$(wc -l < "$WORK/options")
    [ "$entries" -ge 5 ] || help_fail "$entries options listed, at least 5 expected"

    date=$(date -u -d "@${SOURCE_DATE_EPOCH:-$(date +%s)}" +%Y-%m-%d)
    {
        printf '.TH PROTECTIONSCAN 1 "%s" "protectionscan %s" "User Commands"\n' "$date" "$version"
        cat <<'ROFF'
.SH NAME
protectionscan \- find copy protection, DRM and packers in files and folders
.SH SYNOPSIS
.B protectionscan
[\fIoptions\fR] \fIfile\fR|\fIdirectory\fR ...
.SH DESCRIPTION
.B protectionscan
runs ProtectionScan, the reference program of BinaryObjectScanner, the
library MPF uses to detect protections on a disc. It reads each file given,
and every file below each directory given, and reports the copy
protections, DRM and executable packers it recognizes: by the content of a
file, by its path, and inside the archives it can open.
.PP
Progress goes to standard output, followed by one line per file with a
finding:
.IP
\fIpath\fR: \fIprotection\fR[, \fIprotection\fR ...]
.PP
The same lines are written to a file in the current directory, one file per
path given:
.BI protection\- YYYY\-MM\-DD_HHMMSS.ffff .txt\fR,
and with
.BR \-j ,
a
.B .json
file of the same name. An error during a scan is written to
.BI exception\- YYYY\-MM\-DD_HHMMSS.ffff .txt
there instead. A path that does not exist is skipped with a message. The
exit status is 0 either way.
.PP
Without arguments, or with \-h as the first argument, the option list is
printed.
.SH OPTIONS
ROFF
        while IFS="$(printf '\t')" read -r flags desc; do
            echo ".TP"
            printf '.B %s\n' "$(roff "$flags")"
            roff "$desc"
        done < "$WORK/options"
        cat <<ROFF
.SH ENTERPRISE LINUX 8
ProtectionScan opens some compressed archives through a native library it
carries, which needs glibc 2.$GRIND_GLIBC or newer. With an older glibc, as on
Enterprise Linux 8, that library does not load and a protection inside such
an archive goes unreported, without an error. There
.B protectionscan
refuses to start a scan that opens archives; with
.B \\-na
it scans everything else.
.SH FILES
.TP
.I $libdir/protectionscan/ProtectionScan
The program.
.B protectionscan
is a shell script that checks the glibc and starts it.
.TP
.I ~/.net/
ProtectionScan is a .NET single\\-file program: at its first start it
unpacks the native library it carries here. The environment variable
.B DOTNET_BUNDLE_EXTRACT_BASE_DIR
names another directory; without a writable one the program does not start.
.SH SEE ALSO
.UR https://github.com/SabreTools/BinaryObjectScanner
.UE
ROFF
    } > "$WORK/page.1"
    cat "$WORK/page.1"
}

cmd_selftest() {
    [ $# -eq 1 ] || fail "usage: selftest <binary>"
    bin=$(absolute "$1")
    [ -x "$bin" ] || fail "'$bin' is not an executable file"
    workdir
    rc=0
    (cd "$WORK" && run_bin "$WORK" "$bin" --help) > "$WORK/help" 2>&1 || rc=$?
    [ "$rc" -eq 0 ] || { cat "$WORK/help" >&2; fail "'$bin --help' exited $rc"; }
    [ "$(head -n 1 "$WORK/help")" = "Protection Scanner" ] || { cat "$WORK/help" >&2; fail "'$bin --help' is not ProtectionScan's help"; }

    # A real scan. An empty CLOKSPL.EXE is SafeDisc by its path alone (no
    # content, no archive), so this runs the scanner on every glibc we build for.
    mkdir -p "$WORK/disc" "$WORK/run"
    : > "$WORK/disc/CLOKSPL.EXE"
    rc=0
    (cd "$WORK/run" && run_bin "$WORK" "$bin" "$WORK/disc") > "$WORK/scan" 2>&1 || rc=$?
    [ "$rc" -eq 0 ] || { cat "$WORK/scan" >&2; fail "the scan exited $rc"; }
    found=$(cat "$WORK"/run/protection-*.txt 2>/dev/null | grep -c 'CLOKSPL.EXE: SafeDisc' || true)
    [ "$found" -eq 1 ] || { cat "$WORK/scan" >&2; fail "the scan did not report CLOKSPL.EXE as SafeDisc in a protection-*.txt"; }
    echo "$me: selftest passed: --help, and a scan that found SafeDisc"
}

[ $# -ge 1 ] || fail "usage: $me verify|wrapper|manpage|selftest ..."
sub=$1
shift
case $sub in
    verify) cmd_verify "$@" ;;
    wrapper) cmd_wrapper "$@" ;;
    manpage) cmd_manpage "$@" ;;
    selftest) cmd_selftest "$@" ;;
    *) fail "unknown command '$sub'" ;;
esac

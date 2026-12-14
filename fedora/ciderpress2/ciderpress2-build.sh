#!/bin/sh
# Build helper of the ciderpress2 package, for every lane.
#
#   ciderpress2-build.sh verify <zip> ...                 each zip is a pinned one
#   ciderpress2-build.sh install <unpacked> <dest>        copy the program files
#   ciderpress2-build.sh same <unpacked> <dest>           <dest> holds them unchanged
#   ciderpress2-build.sh wrapper <cp2>                    print /usr/bin/cp2
#   ciderpress2-build.sh manpage <cp2> <version> <dir>    print cp2(1)
#   ciderpress2-build.sh selftest <cp2> <TestData>        run upstream's tests
#
# fedora/ciderpress2/ holds the original. The openSUSE spec fetches it through
# its URL, the Debian lane carries a byte-identical copy in debian/, and
# lint.sh fails when the copy differs.
#
# Nothing here falls back. A zip that is not pinned, a program file missing, a
# help text without its command list, a failed test: each one fails the build,
# before anything reaches stdout.
set -eu

# The sha256 of upstream's release zip, as GitHub records it for the release
# asset. The version is part of the name, so a spec bumped without a new pin
# fails `verify` by name, not by a checksum nobody can explain.
# watch-ciderpress2.yml writes this block.
PINS='8c8748a0b484b4a778354146ffe4b6b44527f066b440a2e7bccebf4050948981  cp2_1.2.0_linux-x64_sc.zip'

# The files of the zip that are documentation, not program: the specs and
# debian/rules install them as docs, `install` leaves them out of the program
# directory.
DOCS='LegalStuff.txt Manual-cp2.md README.md sample.cp2rc'

me=ciderpress2-build.sh
fail() {
    echo "$me: $*" >&2
    exit 1
}

# A run of cp2 that reads and writes nothing of the builder's: cp2 reads its
# settings from $HOME/.cp2rc. LC_ALL=C keeps the text English.
# run_bin <workdir> <cp2> <args...>, from inside the directory it should work in.
run_bin() {
    w=$1
    shift
    mkdir -p "$w/home"
    HOME=$w/home LC_ALL=C LANG=C TERM=dumb "$@"
}

# The binary runs from inside the work directory, so a relative path is
# resolved against the directory this script was called from (the specs and
# debian/rules pass paths relative to the build tree).
absolute() {
    case $1 in
        /*) printf '%s\n' "$1" ;;
        *) printf '%s/%s\n' "$PWD" "$1" ;;
    esac
}

workdir() {
    WORK=$(mktemp -d "${TMPDIR:-/tmp}/ciderpress2-build.XXXXXX")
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

# The program files of an unpacked zip, one name per line, sorted: everything
# but the docs. The zip is flat; a directory in it is a layout this script has
# not seen and fails, as does a file name it would have to quote.
program_files() {
    [ -d "$1" ] || fail "no directory '$1'"
    sub=$(find "$1" -mindepth 1 ! -type f -printf '%P\n')
    [ -z "$sub" ] || fail "'$1' holds more than plain files: $sub"
    find "$1" -mindepth 1 -maxdepth 1 -type f -printf '%f\n' | LC_ALL=C sort | while read -r f; do
        case $f in
            *[!A-Za-z0-9._-]*) fail "a file name this script does not handle: '$f'" ;;
        esac
        case " $DOCS " in
            *" $f "*) ;;
            *) printf '%s\n' "$f" ;;
        esac
    done
}

cmd_install() {
    [ $# -eq 2 ] || fail "usage: install <unpacked zip> <dest dir>"
    src=$1 dest=$2
    files=$(program_files "$src")
    # What a broken or rearranged zip would lose first.
    for f in cp2 cp2.dll cp2.runtimeconfig.json DiskArc.dll FileConv.dll libcoreclr.so libhostfxr.so; do
        printf '%s\n' "$files" | grep -qx "$f" || fail "the zip has no $f"
    done
    for d in $DOCS; do
        [ -f "$src/$d" ] || fail "the zip has no $d"
    done
    n=$(printf '%s\n' "$files" | wc -l)
    [ "$n" -ge 150 ] || fail "$n program files in the zip, at least 150 expected"
    mkdir -p "$dest"
    printf '%s\n' "$files" | while read -r f; do
        case $f in
            cp2 | createdump | *.so) mode=0755 ;;
            *) mode=0644 ;;
        esac
        install -p -m "$mode" "$src/$f" "$dest/$f"
    done
    echo "$me: installed $n program files to $dest" >&2
}

cmd_same() {
    [ $# -eq 2 ] || fail "usage: same <unpacked zip> <dest dir>"
    a=$(program_files "$1")
    b=$(find "$2" -mindepth 1 -printf '%P\n' | LC_ALL=C sort)
    [ "$a" = "$b" ] || fail "'$2' does not hold exactly the program files of '$1'"
    printf '%s\n' "$a" | while read -r f; do
        cmp -s "$1/$f" "$2/$f" || fail "$2/$f differs from the file in the zip"
    done
    echo "$me: $2 holds the $(printf '%s\n' "$a" | wc -l) program files of the zip, unchanged"
}

cmd_wrapper() {
    [ $# -eq 1 ] || fail "usage: wrapper <cp2 as installed>"
    case $1 in
        /*) ;;
        *) fail "the program must be an absolute path: '$1'" ;;
    esac
    case $1 in
        *[!A-Za-z0-9/._-]*) fail "the path holds a character the wrapper does not quote: '$1'" ;;
    esac
    cat <<EOF
#!/bin/sh
# cp2: starts CiderPress II, $1.
# Written by ciderpress2-build.sh when the package was built.
exec $1 "\$@"
EOF
}

# roff-escape one line of text: backslashes and hyphens, and a leading dot or
# quote that would make the line a request.
roff() {
    printf '%s\n' "$1" | sed -e 's/\\/\\e/g' -e 's/-/\\-/g' -e "s/^\([.']\)/\\\\\&\1/"
}

cmd_manpage() {
    [ $# -eq 3 ] || fail "usage: manpage <cp2> <version> <libdir>"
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
    (cd "$WORK" && run_bin "$WORK" "$bin" help) > "$WORK/help" 2> "$WORK/stderr" || rc=$?
    cat "$WORK/stderr" >&2
    [ "$rc" -eq 0 ] || fail "'$bin help' exited $rc"
    help_fail() {
        echo "$me: '$bin help' printed:" >&2
        cat "$WORK/help" >&2
        fail "$*"
    }
    case $(head -n 1 "$WORK/help") in
        "CiderPress II Command-Line Utility v"*) ;;
        *) help_fail "not the help of cp2" ;;
    esac

    # "  add | a : adds files to an archive": the names, " : ", the summary.
    # Only below "Commands:", up to the blank line.
    awk '
        /^Commands:$/ { on = 1; next }
        on && /^$/ { exit }
        on {
            if (!match($0, /^  [a-z][a-z0-9-]*( [|] [a-z][a-z0-9-]*)* : /)) { bad = 1; exit }
            names = substr($0, 3, RLENGTH - 5)
            print names "\t" substr($0, RLENGTH + 1)
            n++
        }
        END { if (bad || !n) exit 1 }
    ' "$WORK/help" > "$WORK/commands" || help_fail "a command line this script cannot read"
    entries=$(wc -l < "$WORK/commands")
    [ "$entries" -ge 30 ] || help_fail "$entries commands listed, at least 30 expected"

    # "  --[no-]add-ext                          true": the option, two or more
    # blanks, the default (which may be empty). Only below "Options:".
    awk '
        /^Options: +Default:$/ { on = 1; next }
        on && /^  -/ {
            line = substr($0, 3)
            if (match(line, /  +/)) {
                opt = substr(line, 1, RSTART - 1)
                def = substr(line, RSTART + RLENGTH)
            } else {
                opt = line
                def = ""
            }
            sub(/ +$/, "", def)
            print opt "\t" def
            n++
            next
        }
        on && /[^ ]/ { bad = 1; exit }
        END { if (bad || !on || !n) exit 1 }
    ' "$WORK/help" > "$WORK/options" || help_fail "an option line this script cannot read"
    entries=$(wc -l < "$WORK/options")
    [ "$entries" -ge 20 ] || help_fail "$entries options listed, at least 20 expected"

    # Each command's usage line, from `cp2 help <command>`.
    : > "$WORK/usages"
    while IFS="$(printf '\t')" read -r names summary; do
        name=${names%% *}
        (cd "$WORK" && run_bin "$WORK" "$bin" help "$name") > "$WORK/one" 2>&1 \
            || { cat "$WORK/one" >&2; fail "'$bin help $name' failed"; }
        [ "$(grep -c '^Usage: cp2 ' "$WORK/one" || true)" -eq 1 ] \
            || { cat "$WORK/one" >&2; fail "'$bin help $name' gave not one usage line"; }
        usage=$(sed -n 's/^Usage: cp2 //p' "$WORK/one")
        printf '%s\t%s\n' "$usage" "$summary" >> "$WORK/usages"
    done < "$WORK/commands"

    date=$(date -u -d "@${SOURCE_DATE_EPOCH:-$(date +%s)}" +%Y-%m-%d)
    {
        printf '.TH CP2 1 "%s" "ciderpress2 %s" "User Commands"\n' "$date" "$version"
        cat <<'ROFF'
.SH NAME
cp2 \- work with disk images and file archives of vintage Apple computers
.SH SYNOPSIS
.B cp2
\fIcommand\fR [\fIoptions\fR] [\fIargs\fR ...]
.SH DESCRIPTION
.B cp2
is the command\-line program of CiderPress II. It works with the disk images
and file archives of the Apple II line and of early Macintoshes: it lists,
adds, extracts, imports, exports, copies, renames, moves, deletes and tests
files in them, creates new disk images, reads and writes metadata, blocks
and sectors, and copies whole partitions.
.PP
An archive argument (\fIext\-archive\fR) names a disk image or file archive
on the host, and may continue with a colon into an archive or partition
inside it. The manual describes this, the file formats, and the options of
each command in detail.
.PP
.B cp2 help
lists the commands and options;
.B cp2 help
\fIcommand\fR prints the usage of one command.
.SH COMMANDS
ROFF
        while IFS="$(printf '\t')" read -r usage summary; do
            echo ".TP"
            printf '.B %s\n' "$(roff "$usage")"
            roff "$summary"
        done < "$WORK/usages"
        cat <<'ROFF'
.SH OPTIONS
Each boolean option has a \fB\-\-no\-\fR form that turns it off. Options
apply to the commands they make sense for. The default stands after the
option, as cp2 lists it.
ROFF
        while IFS="$(printf '\t')" read -r opt def; do
            echo ".TP"
            printf '.B %s\n' "$(roff "$opt")"
            if [ -n "$def" ]; then
                roff "Default: $def."
            else
                echo "No default."
            fi
        done < "$WORK/options"
        cat <<ROFF
.SH FILES
.TP
.I ~/.cp2rc
Settings: options that apply to every run. The package's documentation
holds a sample.cp2rc.
.TP
.I $libdir/ciderpress2/
The program: a self\\-contained .NET application. The
.B cp2
command is a shell script that starts it.
.SH SEE ALSO
The CiderPress II manual, Manual\\-cp2.md in the package's documentation, and
.UR https://ciderpress2.com/
.UE
ROFF
    } > "$WORK/page.1"
    cat "$WORK/page.1"
}

# Upstream's own tests, built into cp2 as hidden commands: debug-test runs the
# commands (add, extract, copy ...), debug-test-da the DiskArc library on the
# disk images and archives of TestData/ (from the source archive). Each test
# command exits non-zero when a test fails (measured on 1.2.0 with a truncated
# TestData/2img/dos33-disk.2mg: exit 1, "227 of 229 tests passed").
cmd_selftest() {
    [ $# -eq 2 ] || fail "usage: selftest <cp2> <TestData dir>"
    bin=$(absolute "$1") data=$(absolute "$2")
    [ -x "$bin" ] || fail "'$bin' is not an executable file"
    [ -d "$data" ] || fail "no TestData directory '$data'"
    workdir
    rc=0
    (cd "$WORK" && run_bin "$WORK" "$bin" version) > "$WORK/version" 2>&1 || rc=$?
    [ "$rc" -eq 0 ] || { cat "$WORK/version" >&2; fail "'$bin version' exited $rc"; }
    head -n 1 "$WORK/version" | grep -q '^CiderPress II Command-Line Utility v' \
        || { cat "$WORK/version" >&2; fail "'$bin version' is not cp2's"; }
    # The tests look for TestData/ in the current directory and write into
    # TestTmp/ there.
    ln -s "$data" "$WORK/TestData"
    for t in debug-test debug-test-da debug-test-fc; do
        rc=0
        (cd "$WORK" && run_bin "$WORK" "$bin" "$t") > "$WORK/$t.log" 2>&1 || rc=$?
        [ "$rc" -eq 0 ] || { cat "$WORK/$t.log" >&2; fail "'cp2 $t' exited $rc"; }
        echo "$me: cp2 $t: $(grep -E '^(Success|All [0-9]+ tests passed)' "$WORK/$t.log" || echo '?')"
    done
    echo "$me: selftest passed: version, and upstream's program and library tests"
}

[ $# -ge 1 ] || fail "usage: $me verify|install|same|wrapper|manpage|selftest ..."
sub=$1
shift
case $sub in
    verify) cmd_verify "$@" ;;
    install) cmd_install "$@" ;;
    same) cmd_same "$@" ;;
    wrapper) cmd_wrapper "$@" ;;
    manpage) cmd_manpage "$@" ;;
    selftest) cmd_selftest "$@" ;;
    *) fail "unknown command '$sub'" ;;
esac

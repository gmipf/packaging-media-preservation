#!/bin/sh
# Build helper of the ps3dec package, for every lane.
#
#   ps3dec-build.sh manpage <binary> <version>   print ps3dec(1)
#   ps3dec-build.sh selftest <binary>            decrypt a test image, two ways
#
# fedora/ps3dec/ holds the original. The openSUSE spec fetches it through its
# URL, the Debian lane carries a byte-identical copy in debian/, and lint.sh
# fails when the copy differs.
#
# Nothing here falls back. A help text this script cannot read, or a test
# image that does not come back byte for byte, fails the build before
# anything reaches stdout.
set -eu

me=ps3dec-build.sh
fail() {
    echo "$me: $*" >&2
    exit 1
}

# A run of the binary that reads and writes nothing of the builder's. ps3dec
# creates log/<date>.log in the current directory on every run that decrypts,
# and looks up keys in keys/ there, so each run starts inside the work
# directory. stdin is /dev/null: without -s it waits for Enter when done.
# run_bin <workdir> <binary> <args...>, from inside the directory it should write to.
run_bin() {
    w=$1
    shift
    mkdir -p "$w/home"
    HOME=$w/home LC_ALL=C LANG=C TERM=dumb NO_COLOR=1 "$@" < /dev/null
}

# The binary runs from inside the work directory, so a relative path is
# resolved against the directory this script was called from (the specs and
# debian/rules pass the built binary relative to the build tree).
absolute() {
    case $1 in
        /*) printf '%s\n' "$1" ;;
        *) printf '%s/%s\n' "$PWD" "$1" ;;
    esac
}

workdir() {
    WORK=$(mktemp -d "${TMPDIR:-/tmp}/ps3dec-build.XXXXXX")
    trap 'rm -rf "$WORK"' EXIT
}

# roff-escape one line of text: backslashes and hyphens, and a leading dot or
# quote that would make the line a request.
roff() {
    printf '%s\n' "$1" | sed -e 's/\\/\\e/g' -e 's/-/\\-/g' -e "s/^\([.']\)/\\\\\&\1/"
}

cmd_manpage() {
    [ $# -eq 2 ] || fail "usage: manpage <binary> <version>"
    bin=$(absolute "$1") version=$2
    case $version in
        '' | *[!A-Za-z0-9.+~-]*) fail "a version this script does not write into a page: '$version'" ;;
    esac
    workdir
    rc=0
    # -h, not --help: clap prints one line per option there, and the same text.
    (cd "$WORK" && run_bin "$WORK" "$bin" -h) > "$WORK/help" 2> "$WORK/stderr" || rc=$?
    cat "$WORK/stderr" >&2
    [ "$rc" -eq 0 ] || fail "'$bin -h' exited $rc"
    help_fail() {
        echo "$me: '$bin -h' printed:" >&2
        cat "$WORK/help" >&2
        fail "$*"
    }
    # The SYNOPSIS below is written for exactly this command line.
    grep -qx 'Usage: ps3dec \[OPTIONS\] \[ISO\]\.\.\.' "$WORK/help" ||
        help_fail "not the usage line of ps3dec 3.0.0: the SYNOPSIS needs a look"

    # "  -k, --dk <DK>                    Decryption key (32 hex).": the flags,
    # two or more blanks, the description. Only below "Options:". The default
    # of --tc is the CPU count of whatever machine runs this; it does not go
    # into the page, and a --tc without it means the help changed shape.
    awk '
        /^Options:$/ { on = 1; next }
        on && /^  (-|    --)/ {
            line = $0
            sub(/^ +/, "", line)
            if (!match(line, /  +/)) { bad = 1; exit }
            flags = substr(line, 1, RSTART - 1)
            desc = substr(line, RSTART + RLENGTH)
            if (desc == "" || flags !~ /^(-[A-Za-z], )?--[a-z][a-z-]*( <[A-Z_]+>)?$/) { bad = 1; exit }
            if (flags ~ /^-t, --tc /) {
                if (!sub(/ \[default: [0-9]+\]$/, " [default: the number of CPUs]", desc)) { bad = 1; exit }
                tc = 1
            }
            print flags "\t" desc
            n++
            next
        }
        on && /[^ ]/ { bad = 1; exit }
        END { if (bad || !on || !tc) exit 1 }
    ' "$WORK/help" > "$WORK/options" || help_fail "an option line this script cannot read"
    entries=$(wc -l < "$WORK/options")
    [ "$entries" -ge 8 ] || help_fail "$entries options listed, at least 8 expected"

    date=$(date -u -d "@${SOURCE_DATE_EPOCH:-$(date +%s)}" +%Y-%m-%d)
    {
        printf '.TH PS3DEC 1 "%s" "ps3dec %s" "User Commands"\n' "$date" "$version"
        cat <<'ROFF'
.SH NAME
ps3dec \- decrypt PlayStation 3 disc images
.SH SYNOPSIS
.B ps3dec
[\fIoptions\fR] \fIimage\fB.iso\fR ...
.br
.B ps3dec
[\fIoptions\fR]
.SH DESCRIPTION
.B ps3dec
decrypts the image of a PlayStation 3 disc, as dumped for Redump, with the
disc's data key. Sector 0 of the image holds its region map. Every sector of
an encrypted region is decrypted with AES\-128 in CBC mode, the sector number
as its IV; every other sector, and every sector that is all zeros, is copied
as it is. The input is never modified.
.PP
The key is 32 hexadecimal digits, given with
.BR \-\-dk ,
or looked up in the directory
.B keys
in the current directory: the first file there whose name contains the
image's name without
.BR .iso ,
such as
.I keys/Game (USA).dkey
for
.IR "Game (USA).iso" .
Its content is the key; line breaks are ignored. The lookup happens with
.BR \-\-auto ,
with one image and no option at all, and with more than one image;
.B \-\-dk
and
.B \-\-output\-name
take a single image.
.PP
One image is decrypted on the command line, with a progress bar on standard
error. More than one image, or none, in a terminal opens a full\-screen queue,
which also takes every
.B .iso
file in the current directory, and each one that appears there while it
runs, except those ending in
.BR _decrypted.iso .
Outside a terminal, ps3dec needs at least one image.
.PP
The decrypted image is written next to its input, named after the input
with
.B _decrypted.iso
appended
.RI ( "Game.iso_decrypted.iso" ).
With
.BR \-\-output\-dir ,
it goes to that directory as
.IR Game _decrypted.iso;
with
.BR \-\-output\-name ,
it is named
.IR name .iso.
.PP
While it writes, the output is
.IB output .part\fR.
Its progress is kept in
.IB output .resume\fR,
which stays after the run: started again on the same image with the same
output, ps3dec continues an interrupted run where it stopped, and does not
write a finished output again. To decrypt an image again, delete the output
together with its
.B .resume
file; a
.B .resume
without its output stops ps3dec with an error.
.PP
Without
.BR \-\-skip ,
ps3dec waits for Enter before it exits. The exit status is 0 when every image
was decrypted and 1 otherwise, with the reason on standard error.
.SH OPTIONS
ROFF
        while IFS="$(printf '\t')" read -r flags desc; do
            echo ".TP"
            printf '.B %s\n' "$(roff "$flags")"
            roff "$desc"
        done < "$WORK/options"
        cat <<'ROFF'
.SH FILES
.TP
.I keys/
In the current directory: the keys for the lookup, one file per disc.
.TP
.I log/YYYY\-MM\-DD_HH\-MM\-SS.log
In the current directory: every run that decrypts writes a log there. Without
a writable current directory, ps3dec does not start.
.SH SEE ALSO
.UR https://github.com/Redrrx/ps3dec
.UE
ROFF
    } > "$WORK/page.1"
    cat "$WORK/page.1"
}

# A 16-sector test image. Sector 0 is the region map: two plain regions,
# sectors 0-3 and 8-15, so 4-7 are encrypted. Every sector carries its own
# number, so a sector written to the wrong place does not compare equal.
sector() {
    awk -v s="$1" 'BEGIN { for (i = 0; i < 128; i++) printf "sector %08d ", s }'
}

cmd_selftest() {
    [ $# -eq 1 ] || fail "usage: selftest <binary>"
    bin=$(absolute "$1")
    [ -x "$bin" ] || fail "'$bin' is not an executable file"
    workdir
    key=000102030405060708090a0b0c0d0e0f
    mkdir -p "$WORK/plain" "$WORK/enc"
    {
        printf '\000\000\000\002\000\000\000\000'
        printf '\000\000\000\000\000\000\000\003'
        printf '\000\000\000\010\000\000\000\017'
        head -c 2024 /dev/zero
    } > "$WORK/plain/00"
    s=1
    while [ $s -lt 16 ]; do
        sector $s > "$WORK/plain/$(printf %02d $s)"
        if [ $s -ge 4 ] && [ $s -le 7 ]; then
            openssl enc -aes-128-cbc -nopad -K "$key" -iv "$(printf %032x $s)" \
                -in "$WORK/plain/$(printf %02d $s)" -out "$WORK/enc/$(printf %02d $s)"
        else
            cp "$WORK/plain/$(printf %02d $s)" "$WORK/enc/$(printf %02d $s)"
        fi
        s=$((s + 1))
    done
    cp "$WORK/plain/00" "$WORK/enc/00"
    cat "$WORK"/plain/?? > "$WORK/plain.iso"
    mkdir -p "$WORK/run"
    cat "$WORK"/enc/?? > "$WORK/run/selftest.iso"
    [ "$(wc -c < "$WORK/plain.iso")" -eq 32768 ] || fail "the test image is not 16 sectors"
    # The red control: what ps3dec gets is not already the answer.
    if cmp -s "$WORK/plain.iso" "$WORK/run/selftest.iso"; then
        fail "the encrypted test image equals the plain one"
    fi

    # The key on the command line, output by --output-dir and --output-name.
    rc=0
    (cd "$WORK/run" && run_bin "$WORK" "$bin" selftest.iso --dk "$key" --tc 2 --skip -o out -n dec) \
        > "$WORK/log1" 2>&1 || rc=$?
    [ "$rc" -eq 0 ] || { cat "$WORK/log1" >&2; fail "decrypting with --dk exited $rc"; }
    cmp "$WORK/plain.iso" "$WORK/run/out/dec.iso" ||
        { cat "$WORK/log1" >&2; fail "--dk: out/dec.iso is not the plain image"; }

    # The key from keys/, output next to the input under its default name.
    mkdir -p "$WORK/run/keys"
    echo "$key" > "$WORK/run/keys/selftest.dkey"
    rc=0
    (cd "$WORK/run" && run_bin "$WORK" "$bin" selftest.iso --auto --tc 2 --skip) \
        > "$WORK/log2" 2>&1 || rc=$?
    [ "$rc" -eq 0 ] || { cat "$WORK/log2" >&2; fail "decrypting with --auto exited $rc"; }
    cmp "$WORK/plain.iso" "$WORK/run/selftest.iso_decrypted.iso" ||
        { cat "$WORK/log2" >&2; fail "--auto: selftest.iso_decrypted.iso is not the plain image"; }

    # What ps3dec(1) says a finished run leaves behind: a log in the current
    # directory, and a .resume next to each output, but no .part.
    logs=$(find "$WORK/run/log" -name '*.log' -type f | wc -l)
    [ "$logs" -ge 1 ] || fail "no log/*.log in the current directory"
    for f in out/dec.iso selftest.iso_decrypted.iso; do
        [ -f "$WORK/run/$f.resume" ] || fail "no $f.resume after a finished run"
    done
    left=$(find "$WORK/run" -name '*.part' | wc -l)
    [ "$left" -eq 0 ] || fail "a finished run left a .part file"
    echo "$me: selftest passed: the test image decrypted with --dk and with --auto"
}

[ $# -ge 1 ] || fail "usage: $me manpage|selftest ..."
sub=$1
shift
case $sub in
    manpage) cmd_manpage "$@" ;;
    selftest) cmd_selftest "$@" ;;
    *) fail "unknown command '$sub'" ;;
esac

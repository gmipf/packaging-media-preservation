#!/bin/sh
# Build-time helper for the mpf package.
#
#   mpf-build.sh selftest <version> <MPF.Check> <MPF.CLI> <MPF.Avalonia>
#
# <version> is the package version, <release>~<timestamp>.<commit>.
# selftest runs the three packaged binaries on the builder's own CPU:
#
#   MPF.Check version   print <release>-<full commit>; ICU is loaded, as on a
#   MPF.CLI version     user's system (mpf-manpage.sh runs them without it)
#
#   MPF.Avalonia        has no command line. Without a display it gets as far as
#                       opening one -- the runtime, ICU, libX11, fontconfig and
#                       Skia have loaded by then -- and aborts naming the display
#                       ("XOpenDisplay failed"). Only that word is asked for, so a
#                       reworded message does not fail a build. This proves that
#                       the program starts, not that it draws a window.
#
# HOME is a scratch directory and the environment is cleared (so no DISPLAY),
# nothing of the builder's is read or written.
set -eu

fail() { echo "mpf-build.sh: $*" >&2; exit 1; }

[ "${1:-}" = selftest ] && [ $# -eq 5 ] \
    || fail "usage: mpf-build.sh selftest <version> <MPF.Check> <MPF.CLI> <MPF.Avalonia>"
case $2 in
    *"~"*.*) ;;
    *) fail "selftest: unexpected version form '$2'" ;;
esac
want=${2%%"~"*}-${2##*.}
for bin in "$3" "$4" "$5"; do [ -f "$bin" ] || fail "selftest: $bin not found"; done

dir=$(mktemp -d)
trap 'rm -rf "$dir"' EXIT
# The GUI's abort is expected: leave no core file behind. (Every sh of the
# build farms, bash and dash, knows -c.)
# shellcheck disable=SC3045
ulimit -c 0

run() {
    env -i HOME="$dir" PATH="$PATH" LC_ALL=C TERM=dumb timeout 600 "$@" </dev/null 2>&1
}
nl='
'

for bin in "$3" "$4"; do
    rc=0
    out=$(run "$bin" version) || rc=$?
    case "$rc:$nl$out" in
        0:*"$nl$want"*) ;;
        *) printf '%s\n' "$out" >&2
           fail "selftest: $bin version exited $rc, expected 0 and a line $want..." ;;
    esac
done

rc=0
out=$(run "$5") || rc=$?
case $out in
    *DllNotFoundException* | *"Unable to load"* | *"cannot open shared object"*)
        printf '%s\n' "$out" >&2
        fail "selftest: $5 lacks a library (exit status $rc)" ;;
    *[Dd]isplay*) ;;
    *) printf '%s\n' "$out" >&2
       fail "selftest: $5 did not get as far as opening the display (exit status $rc)" ;;
esac
echo "selftest ok: MPF.Check, MPF.CLI and MPF.Avalonia ($want) start on $(uname -m)" >&2

#!/bin/sh
# Build-time helper for the discimagecreator package.
#
#   discimagecreator-build.sh selftest <directory of the four programs>
#
# selftest runs the four programs this package builds, on the builder's own CPU.
# DiscImageCreator prints its version for /v. The three helpers have no such
# option: called without arguments they print their usage, EccEdc and DVDAuth
# with exit status 1. None of these calls opens a drive.
set -eu

fail() { echo "discimagecreator-build.sh: $*" >&2; exit 1; }

[ "${1:-}" = selftest ] && [ $# -eq 2 ] \
    || fail "usage: discimagecreator-build.sh selftest <directory>"
libexec=$2

check() {  # <program> <text its output must hold> [argument]
    name=$1
    marker=$2
    shift 2
    [ -f "$libexec/$name" ] || fail "selftest: $libexec/$name not found"
    rc=0
    out=$(timeout 60 "$libexec/$name" "$@" </dev/null 2>&1) || rc=$?
    case $out in
        *"$marker"*) ;;
        *) printf '%s\n' "$out" >&2
           fail "selftest: $name did not print '$marker' (exit status $rc)" ;;
    esac
    # 124 and up: timed out, could not be run or died of a signal.
    [ "$rc" -lt 124 ] || fail "selftest: $name exited $rc"
}

check DiscImageCreator.out AppVersion /v
check EccEdc.out 'check <Type> <InFileName>'
check DVDAuth.out '<DriveLetter> <ProtectType> <OutFile>'
check unscrambler.out 'GOD/WOD/DVD unscrambler'
echo "selftest ok: DiscImageCreator, EccEdc, DVDAuth and unscrambler run on $(uname -m)" >&2

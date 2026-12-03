#!/bin/sh
# Build-time generator for mpf-cli(1) and mpf-check(1).
#
#   Usage: mpf-manpage.sh <MPF binary> <template.in> <libdir> > page.1
#
# MPF.CLI and MPF.Check print a manual page of their own (`man`), made from the
# command model they parse their arguments with. Its OPTIONS section replaces
# the line @MPF_OPTIONS@ of our template, so the option list in the package is
# the one of the binary next to it. Written by hand it went stale: mpf-check(1)
# still listed --create-ird when the packaged build no longer took it.
#
# The rest of the page is the template's: the wrapper, the configuration file,
# drive access and the paths of this package, none of which upstream's page
# knows. @VERSION@ becomes the version upstream's page names, @DATE@ the date of
# SOURCE_DATE_EPOCH, @LIBDIR@ the third argument.
#
# There is NO fallback. A binary that does not start, a page without at least
# five option entries, a version it does not name, a template that does not fit
# the binary: each one fails the build. aaru5-manpage.sh had a fallback, and the
# build stayed green while shipping a page without its reference (OBS,
# 2026-07-13). Nothing reaches stdout before every check has passed.
set -eu

[ $# -eq 3 ] || { echo "usage: mpf-manpage.sh <MPF binary> <template.in> <libdir>" >&2; exit 2; }
BIN=$1
TEMPLATE=$2
LIBDIR=$3

fail() {
    echo "mpf-manpage.sh: $*" >&2
    exit 1
}

case $LIBDIR in
    /*) ;;
    *) fail "the libdir must be an absolute path: '$LIBDIR'" ;;
esac
case $LIBDIR in
    *[!A-Za-z0-9/._-]*) fail "the libdir holds a character this script does not substitute: '$LIBDIR'" ;;
esac
[ -r "$TEMPLATE" ] || fail "no template '$TEMPLATE'"

WORKDIR=$(mktemp -d "${TMPDIR:-/tmp}/mpf-manpage.XXXXXX")
trap 'rm -rf "$WORKDIR"' EXIT
mkdir "$WORKDIR/home"

# A throwaway HOME, so the build reads and writes no configuration of the
# builder's (MPF looks for ~/.config/mpf/config.json). The single-file bundle
# unpacks its native library under $HOME/.net unless told otherwise.
# Invariant globalization: without it .NET loads ICU, which the build root does
# not carry, and aborts (measured: SIGABRT, empty output). With it `man` loads
# nothing beyond glibc, libgcc_s and libstdc++. LC_ALL=C keeps the text English.
rc=0
HOME=$WORKDIR/home XDG_CONFIG_HOME=$WORKDIR/home/.config \
    DOTNET_BUNDLE_EXTRACT_BASE_DIR=$WORKDIR/extract \
    DOTNET_SYSTEM_GLOBALIZATION_INVARIANT=1 \
    LC_ALL=C LANG=C TERM=dumb \
    "$BIN" man > "$WORKDIR/upstream.1" 2> "$WORKDIR/stderr" || rc=$?
cat "$WORKDIR/stderr" >&2
[ "$rc" -eq 0 ] || fail "'$BIN man' exited $rc"

# Upstream's page, shown when it does not have what this script needs.
upstream_fail() {
    echo "mpf-manpage.sh: the page '$BIN man' printed:" >&2
    cat "$WORKDIR/upstream.1" >&2
    fail "$*"
}

# .TH "MPF.CLI" "1" "" "3.12.0-<commit>" "User Commands": split on the quotes,
# the title is field 2 and the version field 8.
TITLE=$(awk -F'"' '/^\.TH /{ print $2; exit }' "$WORKDIR/upstream.1")
VERSION=$(awk -F'"' '/^\.TH /{ print $8; exit }' "$WORKDIR/upstream.1")

# The template's .TH title is the packaged name (MPF-CLI), upstream's the
# program's (MPF.CLI). Compared without punctuation, they must name the same
# program: a page of MPF.Check spliced into mpf-cli(1) would otherwise build.
norm() { printf '%s' "$1" | tr -cd 'A-Za-z0-9' | tr 'a-z' 'A-Z'; }
WANT=$(awk '/^\.TH /{ print $2; exit }' "$TEMPLATE")
[ -n "$TITLE" ] || upstream_fail "no title in its .TH line"
[ "$(norm "$TITLE")" = "$(norm "$WANT")" ] \
    || fail "'$BIN man' is the page of $TITLE, the template '$TEMPLATE' is for $WANT"

case $VERSION in
    '') upstream_fail "no version in its .TH line" ;;
    *[!A-Za-z0-9.+~-]*) upstream_fail "a version this script does not substitute: '$VERSION'" ;;
esac
# 3.12.0-<40 hex digits> is shown as 3.12.0 (<first 8>), the form the commit
# takes everywhere else in the package. Any other form is kept as it is.
case $VERSION in
    *-*)
        sha=${VERSION##*-}
        case $sha in
            *[!0-9a-f]*) ;;
            ????????*) VERSION="${VERSION%-*} ($(printf '%.8s' "$sha"))" ;;
        esac
        ;;
esac

awk '/^\.SH /{ on = ($2 == "OPTIONS"); next } on' "$WORKDIR/upstream.1" > "$WORKDIR/options.roff"
entries=$(grep -c '^\.TP' "$WORKDIR/options.roff" || true)
[ "$entries" -ge 5 ] || upstream_fail "its OPTIONS section has $entries entries, at least 5 expected"

markers=$(grep -c '^@MPF_OPTIONS@$' "$TEMPLATE" || true)
[ "$markers" -eq 1 ] || fail "the template must hold the line @MPF_OPTIONS@ once, '$TEMPLATE' holds it $markers times"
for p in @VERSION@ @DATE@ @LIBDIR@; do
    grep -q "$p" "$TEMPLATE" || fail "the template '$TEMPLATE' has no $p"
done

DATE=$(date -u -d "@${SOURCE_DATE_EPOCH:-$(date +%s)}" +%Y-%m-%d)

# The options are read from their file, not passed with awk -v, which would
# turn the roff escapes (\-) into something else.
awk -v opts="$WORKDIR/options.roff" -v version="$VERSION" -v date="$DATE" -v libdir="$LIBDIR" '
    $0 == "@MPF_OPTIONS@" {
        while ((getline line < opts) > 0) print line
        close(opts)
        next
    }
    { gsub(/@VERSION@/, version); gsub(/@DATE@/, date); gsub(/@LIBDIR@/, libdir); print }
' "$TEMPLATE" > "$WORKDIR/page.1"

if grep -n '@[A-Z_][A-Z_]*@' "$WORKDIR/page.1" >&2; then
    fail "a placeholder is left in the page (the lines above)"
fi

cat "$WORKDIR/page.1"

#!/usr/bin/env bash
# greaseweazle-try.sh -- greaseweazle's tarball, built and tested before anything
# is published (watch-greaseweazle.yml, job watch).
#
#   greaseweazle-try.sh assemble <version> <dir>
#       <dir>/new.tar.xz with fedora/greaseweazle/vendor-pins and, when those
#       differ from .vendored (the pins of the tarball the recipes name),
#       <dir>/old.tar.xz with .vendored. Runs no code of theirs. Prints
#       new=<sum> and old=<sum>, the sum of the uncompressed tar.
#   greaseweazle-try.sh build <version> <dir> <0|1: a new upstream release>
#       Build and selftest offline, as every lane does: new.tar.xz first. If it
#       does not pass and there are other pins: broken=1, and for a new release
#       old.tar.xz is tried. Prints use=new|old (the tarball that passed),
#       adopt=1 (new pins passed and differ from .vendored), broken=1. Exit 1
#       when nothing that has to be published passed.
#
# Outputs go to $GITHUB_OUTPUT (stdout without one).
#
# `build` runs setup.py of greaseweazle and of the vendored sdists, and gw
# itself: code nobody here has read. It runs in a job that can only read, and
# nothing it makes is published. The publish job packs its own tarball from the
# pinned sha256 sums and refuses one whose content is not the sum `assemble`
# printed -- before any of that code had run.
#
# A new dependency that does not build must not hold back a new greaseweazle
# release: that one is then packaged with the pins shipped so far, and the run is
# red until the pin is held or a release of the dependency passes.
set -euo pipefail

usage="usage: greaseweazle-try.sh assemble <version> <dir> | build <version> <dir> <0|1>"
ROOT=$(cd "$(dirname "$0")/.." && pwd)
PKG=$ROOT/fedora/greaseweazle
VERSION=${2:?$usage}
DIR=${3:?$usage}
DIR=$(mkdir -p "$DIR" && cd "$DIR" && pwd)

out() { echo "$1" >> "${GITHUB_OUTPUT:-/dev/stdout}"; }

pack() {    # pack new|old <pins file>
    rm -f "$DIR/$1.tar.xz"
    env -C "$DIR" VENDOR_PINS="$2" bash "$ROOT/scripts/python-vendor-tarball.sh" greaseweazle "$VERSION" || return 1
    mv "$DIR/greaseweazle-${VERSION}-vendored.tar.xz" "$DIR/$1.tar.xz"
    local sum
    sum=$(xz -dc "$DIR/$1.tar.xz" | sha256sum | cut -d' ' -f1)
    out "$1=$sum"
}

build_and_test() {     # <tarball>: the way the recipes build and test it
    local t
    t=$(mktemp -d)
    tar -xf "$1" -C "$t"
    env -C "$t/greaseweazle-${VERSION}" patch -p1 --no-backup-if-mismatch -i "$PKG/greaseweazle-no-td02imd.patch" \
        || { echo "::error::greaseweazle ${VERSION}: the recipes' patch no longer applies (setup.py's source list changed?) -- see above"; return 1; }
    env -C "$t/greaseweazle-${VERSION}" sh "$PKG/greaseweazle-build.sh" install /usr/bin/python3 "$VERSION" _stage \
        || { echo "::error::greaseweazle ${VERSION} does not build with these vendored dependencies -- see above"; return 1; }
    env -C "$t/greaseweazle-${VERSION}" sh "$PKG/greaseweazle-build.sh" manpage /usr/bin/python3 _stage "$VERSION" > "$t/gw.1" \
        || { echo "::error::greaseweazle ${VERSION}: its help no longer has the shape greaseweazle-build.sh renders the manpage from -- see above"; return 1; }
    env -C "$t/greaseweazle-${VERSION}" sh "$PKG/greaseweazle-build.sh" selftest /usr/bin/python3 _stage \
        || { echo "::error::greaseweazle ${VERSION} fails the selftest (test images to flux and back) -- see above"; return 1; }
    rm -rf "${t:?}"
}

case ${1:?$usage} in
    assemble)
        differ=
        cmp -s "$PKG/vendor-pins" "$PKG/.vendored" || differ=1
        # The candidate may not even pack (a sum PyPI no longer serves, excluded
        # code in a new sdist): that is a broken dependency too.
        pack new "$PKG/vendor-pins" || { [ -n "$differ" ] || exit 1; }
        if [ -n "$differ" ]; then
            pack old "$PKG/.vendored"
        fi
        ;;
    build)
        release=${4:?$usage}
        differ=
        cmp -s "$PKG/vendor-pins" "$PKG/.vendored" || differ=1
        if [ -f "$DIR/new.tar.xz" ] && build_and_test "$DIR/new.tar.xz"; then
            out use=new
            [ -z "$differ" ] || out adopt=1
            exit 0
        fi
        [ -n "$differ" ] || exit 1
        out broken=1
        # Without a new release there is nothing to publish: the shipped tarball stays.
        [ "$release" = 1 ] || exit 0
        build_and_test "$DIR/old.tar.xz"
        out use=old
        ;;
    *) echo "$usage" >&2; exit 2 ;;
esac

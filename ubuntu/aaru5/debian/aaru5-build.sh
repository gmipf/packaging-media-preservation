#!/bin/sh
# Build-time helper for the aaru5 package.
#
#   aaru5-build.sh selftest <aaru-binary> <version>
#
# selftest runs the packaged binary on the builder's own CPU and fails the build
# unless it names this version and checksums a small raw image correctly. The
# checksum also needs what the binary loads only while it runs: ICU, OpenSSL and
# the SQLite library next to it. `aaru --version` alone would not notice a
# missing OpenSSL.
#
# The settings file answers Aaru's first-run consent questions, all declined:
# without it, and with no terminal, the binary aborts (SIGABRT). XDG_CONFIG_HOME
# is set because Aaru looks there before $HOME/.config. HOME is a scratch
# directory and the environment is cleared, so nothing of the builder's is read
# or written. With no network the database update of the first run fails, and
# Aaru carries on.
set -eu

fail() { echo "aaru5-build.sh: $*" >&2; exit 1; }

[ "${1:-}" = selftest ] && [ $# -eq 3 ] || fail "usage: aaru5-build.sh selftest <aaru-binary> <version>"
BIN=$2
WANT=$(printf '%s' "$3" | tr '~' '-')
[ -f "$BIN" ] || fail "selftest: $BIN not found"

dir=$(mktemp -d)
trap 'rm -rf "$dir"' EXIT
mkdir "$dir/.config"
cat > "$dir/.config/Aaru.xml" <<'XML'
<?xml version="1.0" encoding="utf-8"?>
<DicSettings xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" xmlns:xsd="http://www.w3.org/2001/XMLSchema">
  <EnableDecryption>false</EnableDecryption>
  <GdprCompliance>2147483647</GdprCompliance>
  <SaveReportsGlobally>false</SaveReportsGlobally>
  <ShareReports>false</ShareReports>
  <Stats>
    <BenchmarkStats>false</BenchmarkStats>
    <CommandStats>false</CommandStats>
    <DeviceStats>false</DeviceStats>
    <FilesystemStats>false</FilesystemStats>
    <FilterStats>false</FilterStats>
    <MediaImageStats>false</MediaImageStats>
    <MediaScanStats>false</MediaScanStats>
    <MediaStats>false</MediaStats>
    <PartitionStats>false</PartitionStats>
    <ShareStats>false</ShareStats>
    <VerifyStats>false</VerifyStats>
  </Stats>
</DicSettings>
XML
# A raw image of 8 sectors, and its SHA-1.
yes aaru | tr -d '\n' | head -c 16384 > "$dir/test.iso"
sha1=961018abada9a1f752ec55fcaa2aeacd9b7af189

run() {
    env -i HOME="$dir" XDG_CONFIG_HOME="$dir/.config" PATH="$PATH" LC_ALL=C TERM=dumb \
        timeout 600 "$BIN" "$@" </dev/null 2>&1
}
nl='
'

rc=0
out=$(run --version) || rc=$?
case "$rc:$nl$out" in
    0:*"$nl$WANT+"*) ;;
    *) printf '%s\n' "$out" >&2
       fail "selftest: --version exited $rc, expected 0 and a line $WANT+<commit>" ;;
esac

rc=0
out=$(run image checksum "$dir/test.iso") || rc=$?
case "$rc:$out" in
    0:*"$sha1"*) ;;
    *) printf '%s\n' "$out" >&2
       fail "selftest: image checksum exited $rc, expected 0 and the SHA-1 $sha1" ;;
esac
echo "selftest ok: $BIN is $WANT and checksums the test image on $(uname -m)" >&2

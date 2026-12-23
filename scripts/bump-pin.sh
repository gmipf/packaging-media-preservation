#!/bin/bash
#
# bump-pin.sh <redumper-mpf|redumper-rgui|redumper-dx|aaru5|dreamdump> <version>
#
# Advance a CONSUMER PIN to the upstream revision its consumer now bundles, in all
# three lanes at once. Every pin has a FIXED package name and a moving version
# driven by one macro, so this is a plain in-place bump -- redumper-mpf 732 -> 733,
# aaru5 5.4.2 -> 5.5.0 -- that `dnf/zypper/apt upgrade` carries across installed
# machines. No new package, no orphan.
#
# Called by .github/workflows/watch-consumer-pins.yml, watch-redumper-gui.yml and
# watch-disc-xplorer.yml.
# Split out as a script so it can be run and verified locally before it ever runs
# in CI -- measure the mechanism, do not trust that it works.
#
# aaru5 was HAND-BUMPED until 2026-07-19, on the stated grounds that it is "a
# NativeAOT tree with a static manpage, not a zip". Both halves were wrong: its
# manpage is generated at build time from aaru5-manpage.sh, exactly like the
# rolling aaru package, and the rolling one is a tarball tree too (neither is
# NativeAOT: both are self-contained single-file .NET) and is bumped
# automatically. What actually differed was one macro name and one line -- `Version:`
# repeated the literal 5.4.2 instead of following %{aaruver}. A reason written down
# once and never re-checked kept a package on manual maintenance for weeks.
#
# Every rewrite is verified; a silent sed no-op fails loudly. A version lower
# than the pinned one is refused.
set -euo pipefail

PIN=${1:?usage: bump-pin.sh <redumper-mpf|redumper-rgui|redumper-dx|aaru5|dreamdump> <version>}
NEW=${2:?usage: bump-pin.sh <pin> <version>}

# Per pin: which macro drives the version, what an acceptable value looks like,
# how the upstream tag is spelled, and what to say in the changelog.
case "$PIN" in
    redumper-mpf|redumper-rgui|redumper-dx)
        MACRO=rdbuild
        PATTERN='^[0-9]+$'
        TAG="b${NEW}"
        WHAT="redumper build b${NEW}" ;;
    aaru5)
        MACRO=aaruver
        PATTERN='^[0-9]+\.[0-9]+\.[0-9]+$'
        TAG="v${NEW}"
        WHAT="Aaru release ${NEW}" ;;
    dreamdump)
        # Plain name, not a -mpf pin: MPF has followed every dreamdump release
        # the same day, so a second package would carry the same version.
        MACRO=ddver
        PATTERN='^[0-9]+\.[0-9]+\.[0-9]+$'
        TAG="${NEW}"
        WHAT="dreamdump release ${NEW}" ;;
    *)  echo "unknown pin: $PIN" >&2; exit 2 ;;
esac
[[ "$NEW" =~ $PATTERN ]] || { echo "version '$NEW' does not match $PATTERN for $PIN" >&2; exit 2; }

REPO=$(git -C "$(dirname "$0")" rev-parse --show-toplevel)
cd "$REPO"
FSPEC="fedora/$PIN/$PIN.spec"
[ -f "$FSPEC" ] || { echo "no spec: $FSPEC" >&2; exit 1; }

OLD=$(grep -oP "^%global[[:space:]]+${MACRO}[[:space:]]+\K\S+" "$FSPEC")
[ -n "$OLD" ] || { echo "$FSPEC has no '%global $MACRO' line" >&2; exit 1; }
if [ "$OLD" = "$NEW" ]; then echo "$PIN already at $NEW — nothing to do"; exit 0; fi
# Never back: dnf, zypper, apt and brew keep the higher version installed, so a
# lower pin reaches new installs only and leaves the others on what the
# consumer has just dropped.
[[ "$OLD" =~ $PATTERN ]] || { echo "::error::$FSPEC has '%global $MACRO $OLD', not of the form $PATTERN: cannot tell whether $NEW is newer. $PIN not bumped." >&2; exit 1; }
[ "$(printf '%s\n%s\n' "$OLD" "$NEW" | sort -V | tail -n1)" = "$NEW" ] \
    || { echo "::error::$PIN would go back from $OLD to $NEW, and installed systems do not downgrade. Not bumped." >&2; exit 1; }
echo "bumping $PIN: $OLD -> $NEW"

MSG="Automated: consumer moved its bundled ${WHAT}; the pin follows."

# ---- fedora: the macro drives Version + Source; reset Release, prepend changelog ----
# Rewrite only the VALUE, keeping the column alignment the specs use. Same shape as
# opensuse-bump.sh -- replacing the whole line would work and would silently
# reformat every spec it touched.
sed -i -E "s|^(%global[[:space:]]+${MACRO}[[:space:]]+).*|\1${NEW}|" "$FSPEC"
grep -Eq "^%global[[:space:]]+${MACRO}[[:space:]]+${NEW}$" "$FSPEC" \
    || { echo "fedora $MACRO rewrite did not land" >&2; exit 1; }
sed -i "s/^Release:.*/Release:        1%{?dist}/" "$FSPEC"
CL=$(mktemp)
{
  printf '* %s gmipf <gmipf64@gmail.com> - %s-1\n' "$(LC_ALL=C date -u +'%a %b %d %Y')" "$NEW"
  printf -- '- %s Release reset to 1.\n\n' "$MSG"
} > "$CL"
sed -i "/^%changelog/r $CL" "$FSPEC"; rm -f "$CL"

# ---- openSUSE: verified helper, sets the macro + marker (Version follows) ----
bash scripts/opensuse-bump.sh "$PIN" "$NEW" "$TAG" "$MSG" "${MACRO}=${NEW}"

# ---- debian: new UNRELEASED stanza ----
bash scripts/deb/bump-changelog.sh "ubuntu/$PIN" "$NEW" "$MSG"
# ...and its marker. Left out until 2026-07-19, which is why ubuntu/redumper-rgui
# still read b729 while the other two lanes were at b733. Nothing caught it: the
# opensuse/ and ubuntu/ markers are written by every bump path and read by none,
# and state nobody reads cannot go red -- it just drifts. status.sh now compares
# the three lanes against each other, which is what makes this line testable.
printf '%s\n' "$TAG" > "ubuntu/$PIN/.upstream-tag"

# ---- the bash completion, from the upstream source at the new pin. It travels
#      in debian.tar.gz, so it is written BEFORE gen-deb.sh packs that. A parser
#      that changed shape upstream stops the bump here, loudly. ----
has=$(python3 scripts/completions/gen.py has "$PIN")
case "$has" in
    yes) python3 scripts/completions/gen.py write "$PIN" ;;
    no) ;;
    *) echo "scripts/completions/gen.py has $PIN answered '$has'" >&2; exit 1 ;;
esac

# ---- regenerate the openSUSE deb artifacts (the .dsc names the upstream archive) ----
command -v rpmspec >/dev/null || { echo "rpmspec required" >&2; exit 1; }
bash scripts/obs/gen-deb.sh "$PIN"

echo "bumped $PIN to $NEW in fedora/opensuse/ubuntu."

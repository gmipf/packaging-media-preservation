#!/bin/bash
#
# test-deb.sh <debian:12|debian:13|ubuntu:24.04|...> <tool> [<tool> ...]
#
# Replay locally, exactly, what OBS does to build a .deb -- before pushing:
#
#   1. download the spec's remote Source: URLs   (OBS: the download_files service)
#   2. take <tool>.dsc, debian.tar.gz, debian.changelog from git
#                                                (OBS: the download_url services)
#   3. run debtransform over that directory      (OBS: the build script does this)
#   4. dpkg-buildpackage it in the target's container -- WITHOUT -b, because that
#      is what obs-build runs (`dpkg-buildpackage -us -uc`). A binary-only build
#      skips dpkg-source -b, and with it the whole class of errors about extra
#      files in the tree. A gate milder than the build farm is not a gate.
#
# Step 3 is the one worth having: debtransform is where a .dsc that names a source
# wrongly, or a debian/ that lost a mode bit, turns into a package that is broken
# but still builds. Finding that out from a red OBS build costs a push and ten
# minutes; finding it here costs neither.
#
# The container is NOT a substitute for a VM when the question is whether the
# packaged tool RUNS: a binary carrying cap_sys_rawio cannot even be exec'd in a
# default container (CAP_SYS_RAWIO is absent from the bounding set, so the kernel
# refuses the execve outright). That is a property of the container, not a bug in
# the package -- see the drive-access-verification skill.
set -euo pipefail

REPO=$(git -C "$(dirname "$0")" rev-parse --show-toplevel)
IMAGE=${1:?image, e.g. debian:13}
shift
[ $# -gt 0 ] || { echo "usage: test-deb.sh <image> <tool>..." >&2; exit 1; }

WORK=$(mktemp -d)
# The container writes into $WORK as root, so a plain rm cannot remove what it
# left behind -- and a test harness that litters /tmp with root-owned trees is a
# harness people stop running. podman unshare enters the user namespace where
# those files are ours.
cleanup() { rm -rf "$WORK" 2>/dev/null || podman unshare rm -rf "$WORK"; }
trap cleanup EXIT

cat > "$WORK/build.sh" <<'EOF'
set -e
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq build-essential debhelper devscripts equivs >/dev/null 2>&1
# Our own packages come from this series' OBS repository, as in the build farm,
# whose build roots have the project itself in their path: redumper-gui
# Build-Depends on redumper-rgui.
if [ -n "${OBS_REPO:-}" ]; then
    apt-get install -y -qq curl gpg ca-certificates >/dev/null 2>&1
    curl -fsSL "$OBS_REPO/Release.key" | gpg --dearmor > /usr/share/keyrings/media-preservation.gpg
    echo "deb [signed-by=/usr/share/keyrings/media-preservation.gpg] $OBS_REPO/ /" \
        > /etc/apt/sources.list.d/media-preservation.list
    apt-get update -qq
fi
cd /work
dsc=$(ls out/*.dsc)
dpkg-source -x "$dsc" tree >/dev/null 2>&1
cd tree
echo "   debian/rules: $(stat -c %A debian/rules)"
mk-build-deps -i -r -t "apt-get -y -qq --no-install-recommends" debian/control >/dev/null 2>&1
# mk-build-deps on Ubuntu 22.04 leaves the .buildinfo and .changes of the
# build-deps package in the tree, and dpkg-source -b then refuses them as
# "unexpected upstream changes". OBS installs build deps without it.
rm -f ./*-build-deps_*.buildinfo ./*-build-deps_*.changes
if dpkg-buildpackage -us -uc --source-option=--include-binaries > /work/log 2>&1; then
    echo "   BUILD OK"
    for d in /work/*.deb; do
        printf '     %-34s %s\n' "$(basename "$d")" "$(du -h "$d" | cut -f1)"
    done
else
    echo "   BUILD FAILED"
    tail -15 /work/log | sed 's/^/     /'
    exit 1
fi
EOF

# The OBS repository of the image's series: debian:13 -> Debian_13,
# ubuntu:26.04 -> xUbuntu_26.04.
case "$IMAGE" in
    *debian:*) SERIES="Debian_${IMAGE##*:}" ;;
    *ubuntu:*) SERIES="xUbuntu_${IMAGE##*:}" ;;
    *) SERIES="" ;;
esac
OBS_REPO=${SERIES:+https://download.opensuse.org/repositories/home:/gmipf:/media-preservation/$SERIES}

rc=0
for tool in "$@"; do
    echo "== $tool  ($IMAGE)"

    # debian.tar.gz is GENERATED from ubuntu/<tool>/debian/. Edit the recipe,
    # forget to regenerate, and this harness would faithfully test the OLD one and
    # report green -- which is precisely how a rename that WAS in debian/rules
    # still came out as "dh_install: cannot find bin/redumper732". Refuse to test
    # a stale blob rather than lie about it. gen-deb.sh is deterministic, so this
    # is a byte comparison, not a guess -- and the generator itself answers it.
    if ! bash "$REPO/scripts/obs/gen-deb.sh" --check "$tool" | sed 's/^/   /'; then
        rc=1; continue
    fi

    d="$WORK/$tool"; mkdir -p "$d/pkg" "$d/out"

    # 1. the upstream artefacts, straight from the spec -- what download_files does
    rpmspec -P "$REPO/fedora/$tool/$tool.spec" 2>/dev/null \
      | sed -n 's/^Source[0-9]*:[[:space:]]*//p' | grep -E '^[a-z]+://' \
      | while read -r url; do
            name=${url##*#/}; [ "$name" = "$url" ] && name=${url##*/}
            curl -fsSL -o "$d/pkg/$name" "${url%%#*}"
        done

    # 2. our three files -- what the download_url services fetch from git
    cp "$REPO/opensuse/$tool/$tool.dsc"      "$d/pkg/"
    cp "$REPO/opensuse/$tool/debian.tar.gz"  "$d/pkg/"
    cp "$REPO/ubuntu/$tool/debian/changelog" "$d/pkg/debian.changelog"

    # 3. debtransform (its helpers live next to it and are not in PATH)
    # --release as OBS passes it: the .dsc asks for it in the version
    # (DEBTRANSFORM-RELEASE), so the replay builds a suffixed version too
    PATH="/usr/lib/build:$PATH" /usr/lib/build/debtransform --release 1.1 \
        "$d/pkg" "$d/pkg/$tool.dsc" "$d/out" > "$d/debtransform.log" 2>&1 || {
            echo "   DEBTRANSFORM FAILED"; tail -5 "$d/debtransform.log" | sed 's/^/     /'
            rc=1; continue; }

    # 4. the real oracle
    podman run --rm -e OBS_REPO="$OBS_REPO" -v "$d:/work:z" "$IMAGE" bash /work/../build.sh 2>/dev/null \
      || podman run --rm -e OBS_REPO="$OBS_REPO" -v "$d:/work:z" -v "$WORK/build.sh:/build.sh:z" "$IMAGE" \
             bash /build.sh || rc=1
done
exit $rc

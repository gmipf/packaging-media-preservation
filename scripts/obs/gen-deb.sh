#!/bin/bash
#
# gen-deb.sh <tool> [<tool> ...]        (no args = every Debian/Ubuntu tool)
# gen-deb.sh --check [<tool> ...]       write nothing; exit 1 if a committed file
#                                       is not what the recipe generates
#
# Generate the three files OBS needs to build the .debs of <tool>:
#
#   opensuse/<tool>/<tool>.dsc      the debtransform template
#   opensuse/<tool>/debian.tar.gz   the debian/ dir, MINUS the changelog
#   opensuse/<tool>/_service        the deb block, rewritten between markers
#
# --check is what lint.sh (pre-commit hook and CI), status.sh and test-deb.sh
# ask. The watchers regenerate on every bump, but a HAND edit to
# ubuntu/<tool>/debian/ has nobody to regenerate for it: OBS then builds the old
# blob, green, and nothing anywhere turns red. That check used to live only in
# status.sh and test-deb.sh -- both run by hand -- each with its own copy of the
# tar line below. One generator now, and everybody asks it.
#
#
# EVERY LANE BUILDS STRAIGHT FROM UPSTREAM. NOBODY RE-HOSTS ANYBODY'S BYTES.
#
# An RPM spec lists Source0:, Source1:, Source2: ... and rpmbuild assembles the
# tree in %prep. A Debian source package has ONE orig tarball, and the build root
# has no network -- which looks like it forces someone to pre-assemble a tarball
# and host it somewhere. It does not:
#
#   Debtransform-Tar:    the FIRST upstream archive  -> becomes the .orig tarball
#   Debtransform-Files:  every OTHER upstream file   -> dropped into the source tree
#   Debtransform-Files-Tar: our debian/ dir
#
# Debtransform-Files is the .dsc's answer to Source1:/Source2:, and debian/rules
# is its %prep (aaru unpacks the src tarball, mpf the CLI and GUI zips, dic the
# three sibling projects). Measured: dpkg-source accepts the non-debian/ paths and
# the resulting .deb is byte-for-byte what the pre-assembled orig produced.
#
# So the Debian lane needs NO assembled tarball and NO release asset of our own.
# It briefly took its orig from a Launchpad PPA, because that PPA assembled one
# anyway -- convenient, and wrong: it chained one lane's health to another's, and
# would have left us re-hosting 88 MB of MPF binaries several times a day the day
# that PPA went away. Which it since has. Every lane stands on its own.
#
#
# EVERY OBS BUILD GETS ITS OWN .deb VERSION (DEBTRANSFORM-RELEASE: 1)
#
# OBS rebuilds a package when something it builds against changes, without any
# change of ours. Without this header the new .deb keeps the old file name with
# other content; a mirror then serves one build while the index describes the
# other, and apt stops on "unexpected size" and installs nothing (measured
# 2026-12-23, discimagecreator on three Ubuntu series). With it debtransform
# appends OBS's release, so 1.0-1 becomes 1.0-1+<check-in>.<build>: a new file
# name per build, and newer for dpkg than what was published before.
# The suffix is counted per architecture. An `Architecture: all` package that
# depends on an architecture-specific one with `=` can therefore end up naming
# a version the other architecture does not have; this script refuses to
# generate that (and so does --check, which lint.sh runs).
#
#
# THE SOURCE LIST IS READ OUT OF THE SPEC, NOT WRITTEN DOWN TWICE
#
# OBS already downloads those very files: `download_files` reads the generated
# spec and fetches its Source: URLs. The .dsc only has to NAME them. Deriving the
# names from the spec means the two cannot drift -- a Source: added there is in
# the .dsc on the next run, and a list maintained by hand is a list that will be
# wrong. Local sources (manpages, udev rules, icons) carry no URL and are skipped:
# they belong to the RPM, and the deb has its own copies under debian/.
#
#
# WHY debian/ TRAVELS AS A TARBALL AND THE CHANGELOG DOES NOT
#
# debtransform also accepts debian/ as flat `debian.<file>` files, one per
# download_url. That is WRONG: HTTP carries no mode bit, so debian/rules would
# arrive 0644 and land 0644 INSIDE the source package. It still builds on Debian
# 12 and 13 -- their dpkg-source silently chmods debian/rules on extract -- but
# dpkg 1.23.7 does not, so the package is malformed and merely happens to work.
# A tarball carries the mode and is correct by construction.
#
# The changelog is the one file in debian/ that moves with every version bump and
# it needs no mode bit. Leaving it out of the tarball keeps that BINARY blob in
# git stable across bumps (mpf alone bumps ~4x a day); it is fetched flat instead.
# debtransform accepts the mix -- it only refuses a file present in BOTH places.
set -euo pipefail

REPO=$(git -C "$(dirname "$0")" rev-parse --show-toplevel)

# redumper-gui IS generated, but it is not BUILT for every repository: below its
# Rust floor (scripts/rust-targets.tsv, its column says `out`: Debian 12, Ubuntu
# 22.04/24.04) there is no toolchain the recipe can use. That is a per-repository
# `build enable` in its OBS package meta, not an omission here -- generating its
# .dsc costs nothing and the day a target catches up, only the meta has to change.
#
# Its Source0 is a tarball of OUR making (cargo vendor: the build root has no
# network, so the crates must travel with the source) published on OUR release.
# That is not a re-host of someone else's bytes -- it is this lane's own build
# input, and the RPM spec names the very same file.
DEB_TOOLS=(redumper redumper-rgui redumper-mpf aaru aaru5 discimagecreator mpf redumper-gui dreamdump protectionscan ciderpress2 ps3dec greaseweazle redumper-dx disc-xplorer aaru-tui)

gen_one() {   # gen_one <tool> [<output dir>, default opensuse/<tool>]
    local tool=$1
    local recipe="$REPO/ubuntu/$tool"
    local obsdir=${2:-$REPO/opensuse/$tool}
    local spec="$REPO/fedora/$tool/$tool.spec"
    [ -d "$recipe/debian" ] || { echo "no debian/ recipe: $tool" >&2; return 1; }
    [ -f "$spec" ]          || { echo "no spec to read sources from: $tool" >&2; return 1; }

    local fullver
    fullver=$(dpkg-parsechangelog -l "$recipe/debian/changelog" -SVersion)

    # ---- the upstream archives, straight out of the spec ----
    # rpmspec -P expands the macros, so this sees the same URLs download_files
    # will fetch. `#/name` overrides the saved filename -- honour it, that IS the
    # name the file lands under.
    local sources
    sources=$(rpmspec -P "$spec" 2>/dev/null \
        | sed -n 's/^Source[0-9]*:[[:space:]]*//p' \
        | grep -E '^[a-z]+://' \
        | sed 's|.*#/||; s|.*/||')
    [ -n "$sources" ] || { echo "$tool: no remote Source: in the spec" >&2; return 1; }

    local main others
    main=$(head -1 <<<"$sources")
    others=$(tail -n +2 <<<"$sources" | tr '\n' ' ' | sed 's/ *$//')

    # ---- debian.tar.gz (deterministic: same recipe -> same bytes, so a stale
    #      blob is a byte diff and --check can see it) ----
    # --mode maps every entry onto what git records -- 0755 or 0644 for a file,
    # 0755 for a directory -- so the bytes cannot depend on a umask or a local
    # chmod. 2026-10-13: ubuntu/redumper-mpf/debian was 0770 in one clone, its
    # contents identical, and status.sh called the committed blob stale. Running
    # this script there would have baked 0770 into the blob, and the next
    # watcher run on GitHub would have flipped it back.
    tar -C "$recipe" --sort=name --owner=0 --group=0 --numeric-owner \
        --mode='u=rwX,go=rX' --mtime=@0 --format=gnu --exclude=debian/changelog \
        -cf - debian | gzip -n9 > "$obsdir/debian.tar.gz"

    # ---- <tool>.dsc ----
    python3 - "$recipe/debian/control" "$obsdir/$tool.dsc" "$fullver" "$main" "$others" <<'PY'
import re
import sys
control, out, fullver, main, others = sys.argv[1:6]

# deb822: fold continuations, drop comments. dpkg allows '#' lines in control;
# a parser that does not skip them silently corrupts Build-Depends.
stanzas, cur, key = [], {}, None
for line in open(control):
    line = line.rstrip('\n')
    if line.startswith('#'):
        continue
    if not line.strip():
        if cur:
            stanzas.append(cur); cur, key = {}, None
        continue
    if line[0] in ' \t' and key:
        cur[key] += ' ' + line.strip(); continue
    k, _, v = line.partition(':')
    key = k.strip(); cur[key] = v.strip()
if cur:
    stanzas.append(cur)

src, bins = stanzas[0], stanzas[1:]

indep = {b['Package'] for b in bins if b.get('Architecture', '').split() == ['all']}
for b in bins:
    if b['Package'] not in indep:
        continue
    for name, rel in re.findall(r'([a-z0-9][a-z0-9+.-]*)\s*\(\s*(=)\s*\$\{(?:source|binary):Version\}', b.get('Depends', '')):
        if name not in indep:
            sys.exit(f"{b['Package']}: Architecture: all with '= ${{...:Version}}' on {name}: "
                     "the OBS build suffix differs between architectures, make it arch-specific")

archs = []
for b in bins:
    for a in b.get('Architecture', '').split():
        if a not in archs:
            archs.append(a)

fields = [
    ('Format',                 '3.0 (quilt)'),
    ('Source',                 src['Source']),
    ('Binary',                 ', '.join(b['Package'] for b in bins)),
    ('Architecture',           ' '.join(archs)),
    ('Version',                fullver),
    ('Maintainer',             src.get('Maintainer', '')),
    ('Homepage',               src.get('Homepage', '')),
    ('Standards-Version',      src.get('Standards-Version', '')),
    ('Build-Depends',          src.get('Build-Depends', '')),
    # one file name per OBS build, see the header of this script
    ('DEBTRANSFORM-RELEASE',   '1'),
    # UPPERCASE, and that is load-bearing. debtransform reads these headers
    # case-insensitively, but obs-build greps the .dsc for a literal
    # '^DEBTRANSFORM-FILES:' to decide whether to pass --include-binaries to
    # dpkg-source. Spell it 'Debtransform-Files:' and the transform still works
    # -- and then dpkg-source refuses the extra upstream archives with
    # "cannot represent change ... add it to debian/source/include-binaries".
    # One header, two readers, only one of them case-blind.
    ('DEBTRANSFORM-TAR',       main),
    ('DEBTRANSFORM-FILES',     others),
    ('DEBTRANSFORM-FILES-TAR', 'debian.tar.gz'),
]
with open(out, 'w') as f:
    for k, v in fields:
        if v:
            f.write(f'{k}: {v}\n')
PY

    # ---- _service: the deb block. Only OUR three files -- the upstream archives
    #      are already there, download_files fetched them for the spec. ----
    local raw="https://raw.githubusercontent.com/gmipf/packaging-media-preservation/main"
    local block
    block=$(cat <<EOF
  <!-- BEGIN deb · generated by scripts/obs/gen-deb.sh · do not edit by hand.
       Keep double hyphens out of this comment: XML forbids them inside a
       comment, and OBS then rejects the whole _service file, not just it.

       No upstream archive is fetched here. download_files above already pulled
       the spec's Source: URLs, and the .dsc names those very files: the RPM and
       the .deb are built from the same upstream bytes, downloaded once. -->
  <service name="download_url">
    <param name="url">${raw}/opensuse/${tool}/${tool}.dsc</param>
    <param name="filename">${tool}.dsc</param>
  </service>
  <service name="download_url">
    <param name="url">${raw}/opensuse/${tool}/debian.tar.gz</param>
    <param name="filename">debian.tar.gz</param>
  </service>
  <service name="download_url">
    <param name="url">${raw}/ubuntu/${tool}/debian/changelog</param>
    <param name="filename">debian.changelog</param>
  </service>
  <!-- END deb -->
EOF
)
    python3 - "$obsdir/_service" "$block" <<'PY'
import sys, re
path, block = sys.argv[1], sys.argv[2]
s = open(path).read()
if '  <!-- BEGIN deb' in s:
    s = re.sub(r'  <!-- BEGIN deb.*?  <!-- END deb -->\n', block + '\n', s, flags=re.S)
else:
    s = s.replace('</services>', block + '\n</services>')
open(path, 'w').write(s)
PY

    printf '  %-18s %-32s tar=%s\n' "$tool" "$fullver" "$main"
    [ -n "$others" ] && printf '  %-18s %-32s files=%s\n' "" "" "$others"
    return 0
}

CHECK=0
if [ "${1:-}" = --check ]; then CHECK=1; shift; fi

tools=("$@")
[ ${#tools[@]} -gt 0 ] || tools=("${DEB_TOOLS[@]}")

if [ "$CHECK" = 0 ]; then
    for t in "${tools[@]}"; do gen_one "$t"; done
    exit 0
fi

# ---- --check: generate into a scratch dir, compare bytes ----
# check_one is called as a plain statement, never behind `||` or `if`: in that
# position bash switches errexit off inside the function, a generator that fails
# halfway would carry on, and its half-written output would be compared instead.
# This way a failing generator stops the run -- red, with its own error -- and
# cannot read as "nothing stale".
STALE=0
scratch=$(mktemp -d)
trap 'rm -rf "$scratch"' EXIT

check_one() {
    local tool=$1 f
    local obsdir="$REPO/opensuse/$tool"
    if [ ! -f "$obsdir/_service" ]; then
        echo "STALE: opensuse/$tool/_service is missing -- run scripts/obs/gen-deb.sh $tool"
        STALE=1; return 0
    fi
    mkdir "$scratch/$tool"
    cp "$obsdir/_service" "$scratch/$tool/_service"
    gen_one "$tool" "$scratch/$tool" >/dev/null
    for f in "$tool.dsc" debian.tar.gz _service; do
        if ! cmp -s "$scratch/$tool/$f" "$obsdir/$f"; then
            echo "STALE: opensuse/$tool/$f -- run scripts/obs/gen-deb.sh $tool"
            STALE=1
        fi
    done
}

# With no tool named, the search space is part of the check: DEB_TOOLS, the
# recipes under ubuntu/ and the .dsc files under opensuse/ must name the same
# packages. A recipe missing from DEB_TOOLS would otherwise never be compared,
# and a .dsc whose recipe was deleted would keep shipping.
if [ $# -eq 0 ]; then
    listed=$(printf '%s\n' "${DEB_TOOLS[@]}" | sort)
    recipes=$(for d in "$REPO"/ubuntu/*/debian; do basename "$(dirname "$d")"; done | sort)
    dscs=$(for d in "$REPO"/opensuse/*/*.dsc; do basename "$(dirname "$d")"; done | sort)
    if [ "$listed" != "$recipes" ]; then
        echo "STALE: DEB_TOOLS in gen-deb.sh ($(tr '\n' ' ' <<<"$listed")) != recipes in ubuntu/*/debian ($(tr '\n' ' ' <<<"$recipes"))"
        STALE=1
    fi
    if [ "$dscs" != "$recipes" ]; then
        echo "STALE: opensuse/*/*.dsc ($(tr '\n' ' ' <<<"$dscs")) != recipes in ubuntu/*/debian ($(tr '\n' ' ' <<<"$recipes"))"
        STALE=1
    fi
fi

for t in "${tools[@]}"; do check_one "$t"; done
[ "$STALE" = 0 ] && echo "gen-deb --check: ${#tools[@]} package(s), every .dsc, debian.tar.gz and _service matches its recipe"
exit "$STALE"

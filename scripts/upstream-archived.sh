#!/bin/bash
# upstream-archived.sh github|codeberg OWNER/REPO PACKAGE_DIR
#
# Asks an upstream repository whether it is archived. A watcher otherwise asks
# only for the newest release, tag or commit, and an archived project never has
# a new one: its watcher would stay green for ever although nothing will come
# again. So every watcher runs this for each repository it follows, before it
# asks for anything else (scripts/test-upstream-archived.py checks that).
#
# The same answer says under which name the repository is now. GitHub and
# Codeberg redirect a renamed or transferred one, so every other request of the
# watcher still works, and whoever takes the old name afterwards is followed
# instead, sources and all. A `full_name` other than OWNER/REPO (compared
# without case, as both treat names) is red.
#
# The marker is PACKAGE_DIR/.upstream-archived.REPO (REPO without the owner):
# one package can follow several repositories (discimagecreator follows four),
# and a marker for one must not speak for another.
#
#   the answer names another repository (renamed, transferred)     exit 1
#   upstream archived    marker     exit
#   no                   absent     0
#   yes                  present    0  known; the package is kept on purpose
#   yes                  absent     1  new: keep, replace or retire the package
#   no                   present    1  the marker is wrong: upstream is active again
#   no answer            either     1  never taken for "not archived"
#
# To keep a package whose upstream is archived, commit the marker saying since
# when and why; its content is for people, only its presence counts.
set -euo pipefail

if [ $# -ne 3 ]; then
  echo "::error::usage: upstream-archived.sh github|codeberg OWNER/REPO PACKAGE_DIR"
  exit 1
fi
kind=$1 project=$2 dir=$3
marker=$dir/.upstream-archived.${project#*/}

# Codeberg answers its API with 403 to a client that does not say who it is
# ("use non-generic UA and include contact details", 2026-12-31, run
# 52867244139), so the request names this repository.
contact='packaging-media-preservation (+https://github.com/gmipf/packaging-media-preservation)'

case $kind in
  github) fetch() { gh api "repos/$project"; } ;;
  codeberg) fetch() { curl -fsSL --retry 4 -A "$contact" "https://codeberg.org/api/v1/repos/$project"; } ;;
  *) echo "::error::upstream-archived.sh: unknown kind '$kind' (github or codeberg)"; exit 1 ;;
esac

# A failed request, a body that is not JSON and an answer without the fields all
# end up as something other than true or false, and no name, and that is red
# below.
answer=$(fetch) || answer=
archived=$(jq -r '.archived' <<<"$answer") || archived=unreadable
name=$(jq -r '.full_name // empty' <<<"$answer") || name=

case $archived:$name in
  true:?* | false:?*)
    if [ "${name,,}" != "${project,,}" ]; then
      echo "::error::Upstream $project answers as $name: renamed or transferred. Follow the new name (this watcher's upstream-archived.sh line, its requests, the URLs in the recipes and WIRING in scripts/test-upstream-archived.py): whoever takes the old name would be followed instead"
      exit 1
    fi
    ;;
  *)
    echo "::error::Could not tell whether upstream $project is archived, or under which name it is now (archived: ${archived:-empty}, full_name: ${name:-empty})"
    exit 1
    ;;
esac

case $archived in
  true)
    if [ -f "$marker" ]; then
      echo "Upstream $project is archived; $marker keeps the package on purpose"
      exit 0
    fi
    echo "::error::Upstream $project is archived: nothing new will come. Keep the package (commit $marker saying since when and why), package a successor, or retire it"
    exit 1
    ;;
  false)
    if [ -f "$marker" ]; then
      echo "::error::$marker says $project is archived, but upstream is active again: remove the file"
      exit 1
    fi
    echo "Upstream $project is not archived"
    ;;
esac

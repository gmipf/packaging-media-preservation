#!/usr/bin/env python3
"""No package without a watcher, no lane marker that disagrees -- run in lint.

Until 2026-12-23 only scripts/status.sh asked, so both waited for a person.
redumper-gui once had no watcher at all, and nothing said so for two days. The
package list comes from the filesystem (fedora/<pkg>/<pkg>.spec), never from a
list kept here.

  test-watcher-coverage.py [<repo root>]
      0 each package is named by a watch-*.yml (comments do not count) and its
        .upstream-tag files agree across the lanes; 1 otherwise
"""
import pathlib
import re
import sys

root = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else pathlib.Path(__file__).resolve().parent.parent)
# `#` to the end of the line, as status.sh strips it: a package only mentioned in
# prose is documented, not tracked.
watchers = [re.sub(r"#.*", "", w.read_text()) for w in sorted((root / ".github" / "workflows").glob("watch-*.yml"))]
packages = sorted(p.parent.name for p in (root / "fedora").glob("*/*.spec") if p.stem == p.parent.name)
problems = []
if not watchers or len(packages) < 10:
    problems.append(f"{len(watchers)} watchers and {len(packages)} packages found -- the layout moved")
for pkg in packages:
    named = re.compile(rf"fedora/{re.escape(pkg)}/|(?:^|[^-]){re.escape(pkg)}\.spec", re.M)
    if not any(named.search(w) for w in watchers):
        problems.append(f"{pkg}: no watch-*.yml names it -- nothing follows its upstream")
    markers = {lane: m.read_text().split("\n", 1)[0]
               for lane in ("fedora", "opensuse", "ubuntu")
               if (m := root / lane / pkg / ".upstream-tag").is_file()}
    if len(set(markers.values())) > 1:
        problems.append(f"{pkg}: the lanes' .upstream-tag disagree: {markers}")
if problems:
    print("\n".join(problems), file=sys.stderr)
    sys.exit(1)
print(f"ok   all {len(packages)} packages have a watcher and agreeing lane markers")

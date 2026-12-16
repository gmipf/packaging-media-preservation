#!/usr/bin/env python3
"""The effective MSRV of a Rust build: the highest rust-version that any crate
on its resolved dependency graph declares.

    cargo-msrv.py META.json...               print it (MAJOR.MINOR) on stdout
    cargo-msrv.py --floor X.Y META.json...   exit 1 if it is above X.Y

META.json is `cargo metadata --format-version 1` output, one file per platform
the package builds for, each made with --filter-platform and the build's
features: the graph the build resolves, not every crate in the lockfile. The
answer is the highest over all files. The crates that set it go to stderr.

WHY. A package's floor (scripts/rust-targets.tsv, per package) decides which
targets it ships to, and a release that needs more switches the targets below
it off (scripts/msrv-disable.sh). The watchers used to feed that from upstream's
own rust-version alone. But the lockfile is upstream's too, and
rust-vendor-tarball.sh keeps it: every crate pinned there declares its own.
Measured 2026-12-16 on the published tarballs: disc-xplorer 2.1.17 declares
none, and lofty 0.25.5 on its graph needs 1.89; redumper-gui 1.2.1's egui 0.35
needs 1.92 (floor 1.93). A release whose lockfile moves one such crate above the
floor builds red on the lowest targets instead of switching them off, and then a
person has to do what the floor exists to do.

What this cannot see: a crate that declares no rust-version (47 of 253 crates on
redumper-gui's graph, 143 of 464 on disc-xplorer's), or one lower than it really
needs. Those still go red on the build farms; this narrows that gap and does not
close it. A patch level counts as its minor (1.91.1 as 1.91): the floor and the
target rows are MAJOR.MINOR.

Exit codes:
  0  printed, or at or below the floor
  1  above the floor
  2  bad usage, a file that is not cargo metadata with a resolved graph, a
     rust-version of another shape, or no crate on the graph declares one --
     nothing measured is not the same as nothing above the floor
"""
import json
import re
import sys

VERSION = re.compile(r"(\d+)\.(\d+)(?:\.\d+)?")


def die(msg):
    print(f"cargo-msrv: {msg}", file=sys.stderr)
    sys.exit(2)


args = sys.argv[1:]
floor = None
if args[:1] == ["--floor"]:
    if len(args) < 2 or not re.fullmatch(r"\d+\.\d+", args[1]):
        die("--floor takes MAJOR.MINOR")
    floor = tuple(int(x) for x in args[1].split("."))
    args = args[2:]
if not args:
    die("usage: cargo-msrv.py [--floor X.Y] META.json...")

by_version = {}  # (major, minor) -> {"name version", ...}
on_graph, silent = set(), set()
for path in args:
    try:
        with open(path, encoding="utf-8") as f:
            meta = json.load(f)
        packages = {p["id"]: p for p in meta["packages"]}
        nodes = {n["id"]: n for n in meta["resolve"]["nodes"]}
        needed, todo = set(), [meta["resolve"]["root"]]
        while todo:
            pkg = todo.pop()
            if pkg not in needed:
                needed.add(pkg)
                todo.extend(d["pkg"] for d in nodes[pkg]["deps"])
        crates = [packages[pkg] for pkg in needed]
    except (OSError, ValueError, KeyError, TypeError) as e:
        die(f"{path}: not cargo metadata with a resolved graph ({e!r})")
    for p in crates:
        crate = f'{p["name"]} {p["version"]}'
        on_graph.add(crate)
        rv = p.get("rust_version")
        if not rv:
            silent.add(crate)
            continue
        m = VERSION.fullmatch(rv)
        if not m:
            die(f"{crate}: rust-version {rv!r} is not MAJOR.MINOR[.PATCH]")
        by_version.setdefault((int(m[1]), int(m[2])), set()).add(crate)

if not by_version:
    die(f"none of the {len(on_graph)} crates on the graph declares a rust-version: nothing measured")
top = max(by_version)
need = f"{top[0]}.{top[1]}"
print(f"cargo-msrv: the graph needs rustc {need}, set by {', '.join(sorted(by_version[top]))} "
      f"({len(on_graph)} crates on the graph, {len(silent)} declare no rust-version)", file=sys.stderr)
if floor is None:
    print(need)
elif top > floor:
    print(f"cargo-msrv: {need} is above the floor {floor[0]}.{floor[1]}", file=sys.stderr)
    sys.exit(1)

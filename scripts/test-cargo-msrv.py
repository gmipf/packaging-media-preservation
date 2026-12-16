#!/usr/bin/env python3
"""Decision tests for scripts/cargo-msrv.py: which crates count toward a build's
effective MSRV, how versions compare, and when the answer is "not measurable"
rather than a number.

Each case writes `cargo metadata`-shaped JSON (only the fields the script reads)
and runs the script unmodified. CARGO_MSRV=<file> runs another copy, so that a
broken one can be shown to turn this test red. Exit 1 if any case disagrees.
"""
import itertools
import json
import os
import pathlib
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
HERE = pathlib.Path(__file__).resolve().parent
SCRIPT = os.environ.get("CARGO_MSRV", str(HERE / "cargo-msrv.py"))

failures = 0


def check(label, got, want):
    global failures
    ok = got == want
    failures += not ok
    print(f"{'ok  ' if ok else 'FAIL'} {label}: {got!r}" + ("" if ok else f" (expected {want!r})"))


def meta(graph, rust, extra=()):
    """graph: {crate: [deps]}, the first key is the root; rust: {crate: rust_version}.
    extra: crates in the lockfile but not on this platform's graph."""
    names = list(graph) + list(extra)
    pid = {n: f"registry+https://github.com/rust-lang/crates.io-index#{n}@1.0.0" for n in names}
    return {
        "packages": [{"id": pid[n], "name": n, "version": "1.0.0", "rust_version": rust.get(n)}
                     for n in names],
        "resolve": {"root": pid[names[0]],
                    "nodes": [{"id": pid[n], "deps": [{"pkg": pid[d]} for d in graph.get(n, [])]}
                              for n in names]},
    }


TMPDIR = tempfile.TemporaryDirectory(prefix="test-cargo-msrv-")  # removed at exit
FILES = itertools.count()


def run(*docs, floor=None, raw=None):
    """rc, stdout -- one metadata file per doc (raw: the literal text of one file)."""
    files = []
    for d in docs if raw is None else [raw]:
        f = pathlib.Path(TMPDIR.name) / f"meta-{next(FILES)}.json"
        f.write_text(d if raw is not None else json.dumps(d))
        files.append(str(f))
    args = (["--floor", floor] if floor is not None else []) + files
    r = subprocess.run([sys.executable, SCRIPT, *args], capture_output=True, text=True, check=False)
    run.stderr = r.stderr
    return r.returncode, r.stdout.strip()


# The root declares nothing (disc-xplorer); a dependency does, one more is two
# levels down, one declares nothing, and one in the lockfile is not on this
# platform's graph (a windows-only crate).
APP = {"app": ["lofty", "serde"], "lofty": ["ogg"], "serde": [], "ogg": []}
RUST = {"lofty": "1.89", "ogg": "1.85.0", "winapi": "1.99.0"}
m = meta(APP, RUST, extra=["winapi"])

check("the highest rust-version on the graph", run(m), (0, "1.89"))
check("a crate off the graph does not count",
      run(meta(APP, {"winapi": "1.99.0", "ogg": "1.80"}, extra=["winapi"])), (0, "1.80"))
check("two levels down counts", run(meta(APP, {"ogg": "1.93.0", "lofty": "1.89"})), (0, "1.93"))
check("the root's own rust-version counts", run(meta(APP, {"app": "1.91", "lofty": "1.89"})), (0, "1.91"))
check("minor versions compare as numbers", run(meta(APP, {"lofty": "1.100.0", "ogg": "1.99.0"})),
      (0, "1.100"))
check("the highest over every platform's graph",
      run(m, meta({"app": ["lofty", "neon"], "lofty": [], "neon": []}, {"neon": "1.92"})), (0, "1.92"))

check("--floor: above it", run(m, floor="1.88")[0], 1)
check("--floor: at it", run(m, floor="1.89")[0], 0)
check("--floor: below it", run(m, floor="1.91")[0], 0)
check("--floor: a patch level is not above its minor", run(meta(APP, {"lofty": "1.91.1"}), floor="1.91")[0], 0)

check("nothing on the graph declares one: not measurable", run(meta(APP, {"winapi": "1.99"}, extra=["winapi"]))[0], 2)
check("not JSON", run(raw="{")[0], 2)
check("no resolved graph (cargo metadata --no-deps)", run(raw=json.dumps({"packages": [], "resolve": None}))[0], 2)
check("a rust-version of another shape", run(meta(APP, {"lofty": "1.89-beta"}))[0], 2)
check("--floor not MAJOR.MINOR", run(m, floor="1.89.0")[0], 2)
check("no metadata file: a usage error, not an empty graph",
      (run(floor="1.89")[0], "usage" in run.stderr), (2, True))

print(f"{'FAILED' if failures else 'passed'}: {failures} of the cases above disagree")
sys.exit(1 if failures else 0)

#!/usr/bin/env python3
"""upstream-version.py -- may a watcher take the version upstream names now?

Two ways a watcher ships the wrong thing and stays green, both refused here
(exit 1 and an ::error:: line, nothing written):

  an older version  A release is withdrawn, drafted or marked a pre-release,
                    a branch is reset: "not the one in the marker" would build
                    the older one. dnf, zypper, apt and brew do not downgrade,
                    so installed systems keep the withdrawn version and new
                    ones get the old one.
  a new form        Upstream names a version in a form the watcher's pattern
                    does not match: the pattern skips it, and the watcher reads
                    "unchanged" for ever.

(scripts/bump-pin.sh refuses the older version for the pinned packages.)

  upstream-version.py release <package> <marker>
      stdin: `gh api repos/<owner>/<repo>/releases?per_page=20`. Prints the
      highest tag of the package's form. Refused: none has that form, it is
      older than the tag in <marker>, or a release published after it has a
      version for a tag that is not of that form.
  upstream-version.py bundle redumper|aaru|dreamdump
      stdin: MPF's publish-nix.sh. Prints the version its Linux downloads name.
      Refused: there is none, they name different ones, or a download (of any
      platform) is named in another form. Comments are not read.
  upstream-version.py snapshot <shipped ver> <shipped ts> <new ver> <new ts>
      For a rolling build versioned <ver>~<ts> (MPF). Refused unless the new
      pair is higher: a higher version by its numbers, or the same one with a
      later time (YYYYMMDDHHMMSS).
  upstream-version.py commit <owner/repo> <shipped sha> <new sha> [<shipped ts> <new ts>]
      Refused unless GitHub says <new sha> is ahead of <shipped sha>, and, with
      the two times (YYYYMMDDHHMMSS), unless the new one is later.

Exit 0 take it, 1 refused, 2 usage. scripts/test-upstream-version.py holds the
cases.
"""
import json
import pathlib
import re
import subprocess
import sys

# package: (the tag form, its groups are the version;
#           a pre-release of that form is taken;
#           a pre-release of another form is judged: Aaru's whole track is one;
#           tags of a line this watcher does not follow)
RELEASES = {
    "aaru": (r"v6\.0\.0-(alpha|beta|rc)\.([0-9]+)(?:\.([0-9]+))?", True, True, r"v5\."),
    "disc-xplorer": (r"v([0-9]+)\.([0-9]+)\.([0-9]+)", False, False, None),
    "greaseweazle": (r"v([0-9]+)\.([0-9]+)(?:\.([0-9]+))?", False, False, None),
    "ps3dec": (r"v([0-9]+)\.([0-9]+)\.([0-9]+)", False, False, None),
    "redumper": (r"b([0-9]+)", True, False, None),
    "redumper-gui": (r"v([0-9]+)\.([0-9]+)\.([0-9]+)", False, False, None),
}
TRACK = {"alpha": 0, "beta": 1, "rc": 2}

# A tag that names a version: a dotted number anywhere, or a number at the
# start, bare or behind a usual prefix. A moving channel (nightly-2026.12.23)
# is none.
VERSION_LIKE = re.compile(r"[0-9]\.[0-9]|^(?:v|b|r|build|release|rel|version|ver)?[-_ ]?[0-9]", re.IGNORECASE)
CHANNEL = re.compile(r"(?:nightly|continuous|rolling|latest|snapshot|canary|weekly|daily|dev)(?![a-z])",
                     re.IGNORECASE)

# name in publish-nix.sh's URL, the form of the tag behind releases/download/
BUNDLES = {
    "redumper": ("redumper", r"b([0-9]+)"),
    # a 6.x pre-release is read whole, so that the aaru5 guard can name it
    "aaru": ("Aaru", r"v([0-9]+\.[0-9]+(?:\.[0-9]+)?(?:-(?:alpha|beta|rc)\.[0-9]+(?:\.[0-9]+)?)?)"),
    "dreamdump": ("dreamdump", r"([0-9]+\.[0-9]+\.[0-9]+)"),
}
TIME = re.compile(r"[0-9]{14}")


class Refused(Exception):
    pass


def version(match):
    return tuple(TRACK[g] if g in TRACK else int(g) for g in match.groups() if g is not None)


def release(package, releases, shipped):
    form, take_pre, judge_pre, other = RELEASES[package]
    public = [r for r in releases if not r["draft"]]
    fitting = [(version(m), r) for r in public
               if (take_pre or not r["prerelease"]) and (m := re.fullmatch(form, r["tag_name"]))]
    if not fitting:
        raise Refused(f"{package}: none of upstream's {len(releases)} newest releases has a tag of the form "
                      f"{form}: upstream may have changed its tag naming. Not taken.")
    newest, best = max(fitting, key=lambda f: f[0])
    tag = best["tag_name"]
    odd = [r["tag_name"] for r in public
           if (judge_pre or not r["prerelease"])
           and not re.fullmatch(form, r["tag_name"])
           and not (other and re.match(other, r["tag_name"]))
           and VERSION_LIKE.search(r["tag_name"]) and not CHANNEL.match(r["tag_name"])
           and r["published_at"] > best["published_at"]]
    if odd:
        raise Refused(f"{package}: upstream released {', '.join(odd)} after {tag}, a tag this watcher does not "
                      f"read (it reads {form}). Teach scripts/upstream-version.py the new form. Not taken.")
    held = re.fullmatch(form, shipped)
    if not held:
        raise Refused(f"{package}: the marker holds {shipped!r}, no tag of the form {form}: cannot tell "
                      f"whether {tag} is newer. Not taken.")
    if newest < version(held):
        raise Refused(f"{package}: upstream's newest release is {tag}, older than {shipped}, which the recipes "
                      f"ship: a release was withdrawn, drafted or marked a pre-release. Installed systems do "
                      f"not downgrade. Not taken; {package} stays at {shipped}.")
    return tag


def bundle(name, script):
    project, form = BUNDLES[name]
    # Every live line, not the first that fits: that one is the linux-arm64 line,
    # and the pin is for both architectures.
    live = [re.sub(r"(^|\s)#.*$", "", line) for line in script.splitlines()]
    url = rf"{project}/releases/download/([^/\"'\s]+)/"
    named = [tag for line in live for tag in re.findall(url, line)]
    linux = [tag for line in live if "linux" in line.lower() for tag in re.findall(url, line)]
    if not linux:
        raise Refused(f"MPF's publish-nix.sh names no {project} release download for Linux: upstream changed "
                      f"its layout.")
    odd = sorted({tag for tag in named if not re.fullmatch(form, tag)})
    if odd:
        raise Refused(f"MPF's publish-nix.sh names {project} {', '.join(odd)}, a tag this watcher does not read "
                      f"(it reads {form}): the bundled version may have moved. Not read.")
    if len(set(linux)) != 1:
        raise Refused(f"MPF's Linux downloads of {project} name different versions "
                      f"({', '.join(sorted(set(linux)))}): our one package fits only one of them. Not read.")
    return re.fullmatch(form, linux[0])[1]


def snapshot(shipped_ver, shipped_ts, ver, ts):
    for v, t in ((shipped_ver, shipped_ts), (ver, ts)):
        if not (re.fullmatch(r"[0-9]+(?:\.[0-9]+)*", v) and TIME.fullmatch(t)):
            raise Refused(f"cannot tell whether {ver}~{ts} is newer than {shipped_ver}~{shipped_ts}, which the "
                          f"recipes ship: {v!r} and {t!r} are no dotted number and time. Not taken.")
    numbers = lambda v: tuple(int(n) for n in v.split("."))  # noqa: E731
    if (numbers(ver), ts) <= (numbers(shipped_ver), shipped_ts):
        raise Refused(f"the package version would go down or stay: upstream names {ver}~{ts}, the recipes ship "
                      f"{shipped_ver}~{shipped_ts}, and installed systems do not downgrade. Not taken.")


def commit(repo, shipped, new, times):
    r = subprocess.run(["gh", "api", f"repos/{repo}/compare/{shipped}...{new}", "--jq", ".status"],
                       capture_output=True, text=True, stdin=subprocess.DEVNULL, check=False)
    status = r.stdout.strip()
    if status != "ahead":
        raise Refused(f"{repo}: {new[:8]} is not ahead of {shipped[:8]}, which the recipes ship (compare says "
                      f"{status or r.stderr.strip()!r}): the branch was reset or its history rewritten. "
                      f"Not taken.")
    if times:
        old_time, new_time = times
        if not (TIME.fullmatch(old_time) and TIME.fullmatch(new_time) and new_time > old_time):
            raise Refused(f"{repo}: {new[:8]} is dated {new_time!r}, the snapshot the recipes ship "
                          f"{old_time!r}: the version would not go up. Not taken.")


def main(argv):
    try:
        if len(argv) == 3 and argv[0] == "release" and argv[1] in RELEASES:
            shipped = pathlib.Path(argv[2]).read_text().strip()
            print(release(argv[1], json.load(sys.stdin), shipped))
        elif len(argv) == 2 and argv[0] == "bundle" and argv[1] in BUNDLES:
            print(bundle(argv[1], sys.stdin.read()))
        elif len(argv) == 5 and argv[0] == "snapshot":
            snapshot(*argv[1:])
        elif len(argv) in (4, 6) and argv[0] == "commit":
            commit(argv[1], argv[2], argv[3], argv[4:])
        else:
            print(__doc__, file=sys.stderr)
            return 2
    except Refused as e:
        print(f"::error::{e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

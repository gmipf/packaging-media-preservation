"""protectionscan: read the command line out of the source, render a bash completion.

ProtectionScan (BinaryObjectScanner's ProtectionScan/) parses with
SabreTools.CommandLine. Program.cs hands the first word to its command set,
which knows one feature, Help (-?, -h, --help): help is only ever the FIRST
word. Everything else goes to MainFeature.ProcessArgs(args, 0), which takes its
flag inputs anywhere on the line and every other word as a file or folder to
scan. No input takes a value. Measured on 3.10.0 (2026-12-14): a flag after a
path counts, `--` ends nothing, an unknown flag is scanned as a path.

MainFeature takes more flags than its --help lists (-f/--file at 3.10.0). The
completion offers every flag MainFeature takes, and names the unlisted ones.
"""
import re

import clex

FILES = ["ProtectionScan/Program.cs", "ProtectionScan/Features/MainFeature.cs"]

# Every #if condition in FILES, and whether the release build compiles its
# branch. The zips are .NET builds (net11.0 at 3.10.0), so NETCOREAPP is
# defined and the .NET Framework / .NET Standard symbols are not. A condition
# not listed stops the run: guessing would offer a flag the build lacks, or
# hide one it has.
CONDITIONS = {
    "NETCOREAPP": True,
    "NET462_OR_GREATER || NETCOREAPP || NETSTANDARD2_0_OR_GREATER": True,
}
# directives that do not change what is compiled
INERT = {"region", "endregion", "pragma", "nullable"}

SMOKE = [
    ("{cmd} -", {"-h", "--help", "-d", "--debug", "-f", "--file", "-j", "--json", "-n", "--nested",
                 "-na", "--no-archives", "-nc", "-np", "-ns"}, {"-?"}),
    ("{cmd} disc -", {"-na", "--no-archives", "-f", "-d"}, {"-h", "--help", "-?"}),
    ("{cmd} --no-", {"--no-archives", "--no-contents", "--no-paths", "--no-subdirs"}, set()),
    ("{cmd} fedora/protectionscan/protectionscan.s", {"fedora/protectionscan/protectionscan.spec"}, set()),
]


class ParseError(Exception):
    pass


def die(msg):
    raise ParseError(f"protectionscan: {msg}")


def compiled(name, text):
    """text as the release build compiles it: the branches CONDITIONS rules
    out, and every directive line, blanked (line numbers kept)."""
    out, stack = [], []
    for line in text.split("\n"):
        d = re.match(r"\s*#\s*(\w+)\s*(.*?)\s*$", line)
        if not d:
            out.append(line if all(stack) else "")
            continue
        word, arg = d.group(1), d.group(2)
        if word == "if":
            if arg not in CONDITIONS:
                die(f"{name}: #if {arg} -- add to CONDITIONS whether the release build compiles it")
            stack.append(CONDITIONS[arg])
        elif word == "else" and stack:
            stack[-1] = not stack[-1]
        elif word == "endif" and stack:
            stack.pop()
        elif word not in INERT:
            die(f"{name}: preprocessor line the generator does not know: {line.strip()!r}")
        out.append("")
    if stack:
        die(f"{name}: unbalanced #if")
    return "\n".join(out)


def strings(s):
    return re.findall(r'"([^"]*)"', s)


def body(name, text, bl, signature):
    """The text inside the braces of the one method whose header matches signature."""
    hits = list(re.finditer(signature, bl))
    if len(hits) != 1:
        die(f"{name}: {len(hits)} matches for {signature!r}, expected 1")
    rest = re.match(r"[^;{]*?\{", bl[hits[0].end():])
    if not rest:
        die(f"{name}: no body after {signature!r}")
    open_at = hits[0].end() + rest.end() - 1
    end = clex.match(bl, open_at)
    return text[open_at + 1:end - 1], bl[open_at + 1:end - 1]


def extract(src):
    pn, mn = FILES
    pt = compiled(pn, src[pn])
    mt = compiled(mn, src[mn])
    pb, mb = clex.blank(pt), clex.blank(mt)

    # the inputs MainFeature declares: field -> (type, flags)
    decl = {}
    for m in re.finditer(r"\breadonly\s+(\w+Input)\s+(\w+)\s*=\s*new\s*\(", mb):
        close = clex.match(mb, m.end() - 1, "(", ")")
        arr = re.search(r"\[([^\]]*)\]", mb[m.end():close])
        if not arr:
            die(f"{mn}: {m.group(2)} has no flag list")
        flags = strings(mt[m.end() + arr.start(1):m.end() + arr.end(1)])
        if not flags or any(not re.fullmatch(r"--?[a-z][a-z0-9-]*", f) for f in flags):
            die(f"{mn}: {m.group(2)} has odd flags {flags}")
        decl[m.group(2)] = (m.group(1), flags)
    if len(re.findall(r"\breadonly\s+\w+Input\s+\w+\s*=", mb)) != len(decl) or len(decl) < 5:
        die(f"{mn}: inputs parsed {sorted(decl)} do not match the declarations")
    for field, (typ, _flags) in decl.items():
        if typ != "FlagInput":
            die(f"{mn}: {field} is a {typ} -- an input that takes a value needs a completion for "
                "the value; teach protectionscan.py")

    # the ones its constructor adds; Add() on an added input makes a child it also takes
    _, ctor_bl = body(mn, mt, mb, r"\bpublic\s+MainFeature\s*\(\s*\)")
    taken = []
    for parent, child in re.findall(r"(?:\b(\w+)\.)?\bAdd\(\s*(\w+)\s*\)\s*;", ctor_bl):
        if child not in decl or (parent and parent not in decl):
            die(f"{mn}: the constructor adds {parent + '.' if parent else ''}{child}, not a declared input")
        taken.append(child)
    if set(taken) != set(decl):
        die(f"{mn}: declared but not added: {sorted(set(decl) - set(taken))}")
    if not re.search(r"\bVerifyInputs\(\)\s*=>\s*Inputs\.Count\s*>\s*0\s*;", mb):
        die(f"{mn}: VerifyInputs is no longer 'any input at all': what a plain word is changed")

    # Program.cs: help as the first word, the rest to MainFeature from word 0
    main, _ = body(pn, pt, pb, r"\bpublic\s+static\s+void\s+Main\s*\(\s*string\[\]\s+args\s*\)")
    for frag in ("string featureName = args[0];", "commandSet.GetTopLevel(featureName)",
                 "case Help help:", "mainFeature.ProcessArgs(args, 0)"):
        if frag not in main:
            die(f"{pn}: Main no longer contains {frag!r}: the command line changed shape")
    create, create_bl = body(pn, pt, pb, r"\bCommandSet\s+CreateCommands\s*\(")
    adds = re.findall(r"\bcommandSet\.Add\(", create_bl)
    help_m = list(re.finditer(r"\bcommandSet\.Add\(\s*new\s+Help\s*\(\s*\[([^\]]*)\]\s*\)\s*\)\s*;", create_bl))
    listed = re.findall(r"\bcommandSet\.Add\(\s*mainFeature\.(\w+)\s*\)\s*;", create_bl)
    if len(help_m) != 1 or len(adds) != 1 + len(listed):
        die(f"{pn}: the command set has another feature than Help and MainFeature's inputs")
    helpflags = strings(create[help_m[0].start(1):help_m[0].end(1)])
    if "-h" not in helpflags or "--help" not in helpflags:
        die(f"{pn}: help flags {helpflags}")
    for f in listed:
        if f not in decl:
            die(f"{pn}: --help lists {f}, which MainFeature does not take")

    flags = [f for field in dict.fromkeys(taken) for f in decl[field][1]]
    hidden = [f for field in dict.fromkeys(taken) if field not in listed for f in decl[field][1]]
    # -? is a glob pattern to the shell; -h and --help do the same
    help_words = [f for f in helpflags if re.fullmatch(r"--?[a-z][a-z0-9-]*", f)]
    return {"flags": flags, "help": help_words, "hidden": hidden}


def render(model, cmd, origin, names):
    fn = "_mediapres_" + re.sub(r"[^A-Za-z0-9]", "_", cmd)
    return f"""# bash completion for {cmd}                                  -*- shell-script -*-
# shellcheck shell=bash
#
# GENERATED by scripts/completions/gen.py from {origin}.
# Do not edit: change the generator, then run `scripts/completions/gen.py write`.
#
# Help ({" ".join(model["help"])}) only works as the first word; every other flag
# counts anywhere, and any other word is a file or folder to scan.
# Not in its --help: {" ".join(model["hidden"]) or "-"}

{fn}()
{{
    # shellcheck disable=SC2034  # words is filled in by _init_completion
    local cur prev words cword
    _init_completion || return

    if [[ $cur == -* ]]; then
        local opts='{" ".join(model["flags"])}'
        ((cword == 1)) && opts="{" ".join(model["help"])} $opts"
        mapfile -t COMPREPLY < <(compgen -W "$opts" -- "$cur")
        return
    fi
    _filedir
}} &&
    complete -F {fn} {" ".join(names)}

# ex: filetype=sh
"""

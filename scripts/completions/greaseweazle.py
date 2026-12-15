"""greaseweazle: read gw's command line out of the source, render a bash completion.

gw takes an action first: one of the list `actions` in src/greaseweazle/cli.py,
after any of the options main() there compares argv[1] with (--time, --bt).
Each action is a module src/greaseweazle/tools/<action>.py that parses the rest
of the line with an argparse parser of its own: a function builds a
util.ArgumentParser (argparse with allow_abbrev=False; argparse adds -h/--help)
and calls add_argument on it and on its mutually exclusive groups. An action
with more than one such function takes a second word, which its main()
compares argv[2] with to pick one: pin get, pin set. A value follows its option
as the next word or after '='.

--format takes a disk format: every "disk <name>" in the bundled
src/greaseweazle/data/diskdefs*.cfg, behind the prefix of the "import" line in
diskdefs.cfg that names its file (amiga.amigados), casefolded as codec.py
matches them. --drive and a pin level take what util.Drive and util.level
accept.

The source is parsed with Python's ast module, which reads it and runs nothing.
Measured on 1.23 (2026-12-15).
"""
import ast
import re

ACTIONS = ["info", "read", "write", "convert", "erase", "clean", "seek", "delays",
           "update", "pin", "reset", "bandwidth", "rpm"]

CLI = "src/greaseweazle/cli.py"
UTIL = "src/greaseweazle/tools/util.py"
CODEC = "src/greaseweazle/codec/codec.py"
DATA = "src/greaseweazle/data/"
TOP = DATA + "diskdefs.cfg"
# The files TOP imports come from more_files(): upstream adds one now and then
# (1.23: diskdefs_datageneral.cfg), and a new disk format is no new shape.
FILES = [CLI, UTIL, CODEC] + [f"src/greaseweazle/tools/{a}.py" for a in ACTIONS] + [TOP]
# one import line of a definition file: import <prefix> "<file>"
IMPORT_RE = re.compile(r'import\s+([\w,.-]*)\s*"([^"]+)"')

# What a value completes, by the type= it is converted with: "drive" and
# "level" the values those types accept, None nothing (a count, a speed, a
# track list, a PLL or precompensation spec).
TYPES = {"util.Drive()": "drive", "util.level": "level", "util.uint": None,
         "util.period": None, "util.TrackSet": None, "track.PLL": None, "PrecompSpec": None}
MIN_INT = re.compile(r"util\.min_int\(\d+\)")
# ... and for a value without type=, by its option or argument name: "file" a
# file name, "format" a disk format, None nothing (a device, a release tag).
# A value that is in neither stops the run: guessing would offer files where a
# count goes.
VALUES = {"--device": None, "--diskdefs": "file", "--format": "format", "--file": "file",
          "--tag": None, "file": "file", "in_file": "file", "out_file": "file"}

# The add_argument keywords this generator reads, or knows do not change what
# the command line accepts; the actions that take no value. Anything else
# stops the run.
ARG_KEYS = {"help", "type", "default", "metavar", "action", "required"}
FLAG_ACTIONS = {"store_true", "store_false"}
PARSER_KEYS = {"usage", "epilog", "description"}
# what a function may do with its parser and groups besides add_argument
METHODS = {"add_argument", "add_mutually_exclusive_group", "add_argument_group",
           "parse_args", "print_help", "error"}
ATTRS = {"description", "prog", "epilog", "usage"}

SMOKE = [
    ("{cmd} ", {"--time", *ACTIONS}, {"get", "set", "--device"}),
    ("{cmd} --time r", {"read", "reset", "rpm"}, {"info", "--time"}),
    ("{cmd} read -", {"--device", "--drive", "--diskdefs", "--format", "--revs", "--tracks",
                      "--raw", "--fake-index", "--hard-sectors", "--adjust-speed", "--retries",
                      "--seek-retries", "-n", "--no-clobber", "--pll", "--densel", "--dd",
                      "--gen-tg43", "--reverse", "-h", "--help"},
     {"--bootloader", "--pre-erase", "--time"}),
    ("{cmd} info --", {"--device", "--bootloader", "--help"}, {"--drive", "--format"}),
    ("{cmd} read --format ibm.14", {"ibm.1440"}, {"ibm.720"}),
    ("{cmd} write --format=amiga.amigados", {"amiga.amigados", "amiga.amigados_hd"}, set()),
    ("{cmd} read --drive ", {"A", "B", "0", "1", "2", "3"}, set()),
    ("{cmd} write --dd ", {"H", "L"}, set()),
    ("{cmd} read --revs ", set(), "*"),
    ("{cmd} read --device ", set(), "*"),
    ("{cmd} read fedora/greasew", {"fedora/greaseweazle"}, set()),
    ("{cmd} read --tracks c=0-9 --revs 3 fedora/greasew", {"fedora/greaseweazle"}, set()),
    ("{cmd} convert fedora/greaseweazle/gw.bash-completion fedora/greasew", {"fedora/greaseweazle"}, set()),
    ("{cmd} update --file fedora/greasew", {"fedora/greaseweazle"}, set()),
    ("{cmd} seek ", set(), "*"),
    ("{cmd} pin ", {"get", "set"}, {"--device"}),
    ("{cmd} pin set -", {"--device", "--help"}, {"--drive"}),
    ("{cmd} pin get -", {"--device", "--drive", "--help"}, set()),
    ("{cmd} pin set 34 ", {"H", "L"}, set()),
    ("{cmd} pin get 34 ", set(), "*"),
]


class ParseError(Exception):
    pass


def die(msg):
    raise ParseError(f"greaseweazle: {msg}")


def parse(name, text):
    try:
        return ast.parse(text, filename=name)
    except SyntaxError as e:
        die(f"{name}: {e}")


def const_str(node):
    return node.value if isinstance(node, ast.Constant) and isinstance(node.value, str) else None


def argv_compares(func, index):
    """(word, node) for every `argv[index] == '<word>'` in the function."""
    out = []
    for n in ast.walk(func):
        if (isinstance(n, ast.Compare) and len(n.ops) == 1 and isinstance(n.ops[0], ast.Eq)
                and ast.unparse(n.left) == f"argv[{index}]" and const_str(n.comparators[0]) is not None):
            out.append((const_str(n.comparators[0]), n))
    return out


def functions(tree):
    return {f.name: f for f in tree.body if isinstance(f, ast.FunctionDef)}


def cli(text):
    tree = parse(CLI, text)
    actions = [ast.literal_eval(s.value) for s in tree.body if isinstance(s, ast.Assign)
               and [ast.unparse(t) for t in s.targets] == ["actions"]]
    if len(actions) != 1 or not isinstance(actions[0], list):
        die(f"{CLI}: no list `actions`")
    if actions[0] != ACTIONS:
        die(f"{CLI}: the actions are {actions[0]}, ACTIONS here {ACTIONS} -- a new action "
            "needs its module in FILES, a gone one out of it")
    if "'greaseweazle.tools.' + argv[1]" not in text.replace('"', "'"):
        die(f"{CLI}: no longer loads the action's module as greaseweazle.tools.<argv[1]>")
    main = functions(tree).get("main")
    if main is None:
        die(f"{CLI}: no main()")
    flags = [w for w, _ in argv_compares(main, 1)]
    if not flags or not all(re.fullmatch(r"--[a-z][a-z0-9-]*", w) for w in flags):
        die(f"{CLI}: main() compares argv[1] with {flags}, not with options")
    return flags


def value_sets(text):
    """What util.Drive and util.level accept: the keys of their dicts."""
    tree = parse(UTIL, text)
    found = {}
    for n in tree.body:
        if isinstance(n, ast.ClassDef) and n.name == "Drive":
            calls = [f for f in n.body if isinstance(f, ast.FunctionDef) and f.name == "__call__"]
            where, kind, var = calls[0] if calls else None, "drive", "types"
        elif isinstance(n, ast.FunctionDef) and n.name == "level":
            where, kind, var = n, "level", "levels"
        else:
            continue
        dicts = [a.value for a in ast.walk(where) if isinstance(a, ast.Assign)
                 and [ast.unparse(t) for t in a.targets] == [var] and isinstance(a.value, ast.Dict)] if where else []
        keys = [const_str(k) for k in dicts[0].keys] if len(dicts) == 1 else []
        if not keys or not all(k and re.fullmatch(r"[A-Za-z0-9]", k) for k in keys):
            die(f"{UTIL}: {var} in {n.name} is not a dict of one-character strings")
        if "upper()" not in ast.unparse(where):
            die(f"{UTIL}: {n.name} no longer matches case-insensitively")
        found[kind] = keys
    if set(found) != {"drive", "level"}:
        die(f"{UTIL}: found the values of {sorted(found)}, expected drive and level")
    return found


def statements(name, text):
    """(line number, statement) of a definition file, comments and blanks left out."""
    for nr, line in enumerate(text.splitlines(), start=1):
        t = re.match(r"\s*([^#]*)", line).group(1).strip()
        if t:
            yield nr, t


def more_files(src):
    """The definition files diskdefs.cfg imports, fetched at the same revision."""
    if src[TOP] is None:
        die(f"{TOP}: missing")
    names = [i.group(2) for _, t in statements(TOP, src[TOP]) if (i := IMPORT_RE.match(t))]
    for n in names:
        # the name becomes part of a URL: nothing but a sibling file
        if not re.fullmatch(r"diskdefs_[a-z0-9_]+\.cfg", n):
            die(f"{TOP} imports {n!r}, not a diskdefs_<name>.cfg next to it")
    if len(names) < 10 or len(set(names)) != len(names):
        die(f"{TOP} imports {len(names)} files, {len(names) - len(set(names))} of them twice; expected 10 or more, each once")
    return [DATA + n for n in names]


def formats(src):
    """Every disk format, in the order of the files, as codec.py reads them."""
    tree = parse(CODEC, src[CODEC])
    strings = {n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str)}
    code = ast.unparse(tree)
    for pattern in (r"disk\s+([\w,.-]+)", r'import\s+([\w,.-]*)\s*"([^"]+)"'):
        if pattern not in strings:
            die(f"{CODEC}: no longer reads the definitions with {pattern!r}")
    for expr in ("prefix + disk_match.group(1).casefold()", "prefix + import_match.group(1).casefold()"):
        if expr not in code:
            die(f"{CODEC}: no longer names a format by {expr}")
    out = []

    def walk(name, prefix, top):
        mode = "outer"
        if src.get(DATA + name) is None:
            die(f"{DATA + name}: missing")
        for nr, t in statements(name, src[DATA + name]):
            if mode == "outer":
                d = re.match(r"disk\s+([\w,.-]+)", t)
                i = IMPORT_RE.match(t)
                if d:
                    mode = "disk"
                    out.append((prefix + d.group(1)).casefold())
                elif i and top:
                    imports.append(i.group(2))
                    walk(i.group(2), prefix + i.group(1), False)
                else:
                    die(f"{name}:{nr}: {t!r} outside a disk definition")
            elif t == "end":
                mode = {"disk": "outer", "track": "disk"}[mode]
            elif mode == "disk" and re.match(r"tracks\s", t):
                mode = "track"
        if mode != "outer":
            die(f"{name}: ends inside a definition")

    imports = []
    walk("diskdefs.cfg", "", True)
    # what more_files() had fetched, read the same way
    if [DATA + i for i in imports] != more_files(src):
        die(f"{TOP}: the imports walked differ from the files fetched for them")
    if len(out) < 100 or len(set(out)) != len(out):
        die(f"{len(out)} disk formats, {len(out) - len(set(out))} of them twice; expected 100 or more, each once")
    for f in out:
        if not re.fullmatch(r"[a-z0-9_][a-z0-9_.,-]*", f):
            die(f"a disk format this completion cannot offer as it is: {f!r}")
    return out


def kind_of(name, node, where):
    """What the value of an option or argument completes."""
    if node is not None:
        t = ast.unparse(node)
        if t in TYPES:
            return TYPES[t]
        if MIN_INT.fullmatch(t):
            return None
        die(f"{where}: {name} converts its value with {t} -- add to TYPES what it completes")
    if name not in VALUES:
        die(f"{where}: {name} takes a value -- add to VALUES what it completes")
    return VALUES[name]


def parser_of(func, where):
    """The options and arguments one function's parser declares."""
    bound, made = set(), []
    for n in ast.walk(func):
        if isinstance(n, ast.Call) and ast.unparse(n.func).endswith("ArgumentParser"):
            if ast.unparse(n.func) != "util.ArgumentParser":
                die(f"{where}: a parser made by {ast.unparse(n.func)}, not util.ArgumentParser")
            made.append(n)
            for k in n.keywords:
                if k.arg not in PARSER_KEYS:
                    die(f"{where}: ArgumentParser({k.arg}=...), which this generator does not know")
            if n.args:
                die(f"{where}: ArgumentParser with positional arguments")
    assigns = [n for n in ast.walk(func) if isinstance(n, ast.Assign) and len(n.targets) == 1
               and isinstance(n.targets[0], ast.Name)]
    for a in assigns:
        if a.value in made:
            bound.add(a.targets[0].id)
    if len(made) != 1 or len(bound) != 1:
        die(f"{where}: {len(made)} parsers, {len(bound)} of them named; expected one")
    grew = True
    while grew:
        grew = False
        for a in assigns:
            v = a.value
            if (a.targets[0].id not in bound and isinstance(v, ast.Call) and isinstance(v.func, ast.Attribute)
                    and ast.unparse(v.func.value) in bound
                    and v.func.attr in ("add_mutually_exclusive_group", "add_argument_group")):
                bound.add(a.targets[0].id)
                grew = True
    seen = set()
    for n in ast.walk(func):
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and isinstance(n.func.value, ast.Name) \
                and n.func.value.id in bound:
            if n.func.attr not in METHODS:
                die(f"{where}: calls {n.func.value.id}.{n.func.attr}(), which this generator does not know")
            seen.add(id(n.func.value))
        elif isinstance(n, (ast.Assign, ast.AugAssign)):
            for t in n.targets if isinstance(n, ast.Assign) else [n.target]:
                if isinstance(t, ast.Name) and t.id in bound:
                    seen.add(id(t))
                elif isinstance(t, ast.Attribute) and isinstance(t.value, ast.Name) and t.value.id in bound:
                    if t.attr not in ATTRS:
                        die(f"{where}: sets {t.value.id}.{t.attr}, which this generator does not know")
                    seen.add(id(t.value))
    for n in ast.walk(func):
        if isinstance(n, ast.Name) and n.id in bound and id(n) not in seen:
            die(f"{where}: hands {n.id} on (line {n.lineno}), where this generator cannot follow it")

    calls = sorted((n for n in ast.walk(func) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
                    and isinstance(n.func.value, ast.Name) and n.func.value.id in bound
                    and n.func.attr == "add_argument"), key=lambda n: (n.lineno, n.col_offset))
    options, positionals = [], []
    for c in calls:
        names = [const_str(a) for a in c.args]
        if not names or None in names:
            die(f"{where}: add_argument at line {c.lineno} names something that is not a string")
        keys = {k.arg: k.value for k in c.keywords}
        for k in keys:
            if k not in ARG_KEYS:
                die(f"{where}: {names[0]} has {k}=, which this generator does not know")
        action = keys.get("action")
        if action is not None and const_str(action) not in FLAG_ACTIONS:
            die(f"{where}: {names[0]} has action={ast.unparse(action)}")
        if all(n.startswith("-") for n in names):
            for n in names:
                if not re.fullmatch(r"-[A-Za-z]|--[a-z][a-z0-9-]*", n):
                    die(f"{where}: an option named {n!r}")
            long = [n for n in names if n.startswith("--")]
            if action is not None:
                kind = "flag"
            else:
                kind = kind_of(long[0] if long else names[0], keys.get("type"), where)
            options.append({"names": names, "kind": kind})
        elif len(names) == 1 and re.fullmatch(r"[a-z_]+", names[0]):
            if action is not None:
                die(f"{where}: argument {names[0]} has action=")
            positionals.append(kind_of(names[0], keys.get("type"), where))
        else:
            die(f"{where}: add_argument{tuple(names)} is neither an option nor an argument")
    have = {n for o in options for n in o["names"]}
    if have & {"-h", "--help"}:
        die(f"{where}: declares -h or --help, which argparse adds itself")
    options.append({"names": ["-h", "--help"], "kind": "flag"})
    return {"options": options, "positionals": positionals}


def extract(src):
    globals_ = cli(src[CLI])
    values = value_sets(src[UTIL])
    fmts = formats(src)
    parsers = {}
    for a in ACTIONS:
        name = f"src/greaseweazle/tools/{a}.py"
        tree = parse(name, src[name])
        funcs = functions(tree)
        makers = {f: funcs[f] for f in funcs if "ArgumentParser" in ast.unparse(funcs[f])}
        main = funcs.get("main")
        if main is None:
            die(f"{name}: no main()")
        words = argv_compares(main, 2)
        if len(makers) == 1 and not words:
            parsers[a] = parser_of(next(iter(makers.values())), name)
            continue
        # a second word: main() calls the function that word picks
        picks = {}
        for word, cmp in words:
            ifs = [n for n in ast.walk(main) if isinstance(n, ast.If) and n.test is cmp]
            called = [ast.unparse(s.value.func) for s in (ifs[0].body if ifs else [])
                      if isinstance(s, ast.Expr) and isinstance(s.value, ast.Call)]
            if len(called) != 1 or called[0] not in makers or not re.fullmatch(r"[a-z]+", word):
                die(f"{name}: main() picks {word!r} without calling one parser function")
            picks[word] = called[0]
        if sorted(picks.values()) != sorted(makers):
            die(f"{name}: parser functions {sorted(makers)}, of which main() picks {sorted(picks.values())}")
        for word, f in picks.items():
            parsers[f"{a} {word}"] = parser_of(makers[f], f"{name} {f}()")

    # one option, one meaning: the arms of the completion are shared
    kinds = {}
    for key, p in parsers.items():
        for o in p["options"]:
            for n in o["names"]:
                if kinds.setdefault(n, o["kind"]) != o["kind"]:
                    die(f"{key}: {n} completes {o['kind']}, elsewhere {kinds[n]}")
    if len(parsers) < len(ACTIONS) + 1 or len(kinds) < 40:
        die(f"parsed {len(parsers)} parsers with {len(kinds)} option names; expected {len(ACTIONS) + 1} "
            "and 40 or more")
    return {"globals": globals_, "parsers": parsers, "kinds": kinds, "values": values, "formats": fmts}


def wrap(words, indent, width=96):
    lines, line = [], ""
    for w in words:
        if line and len(indent) + len(line) + 1 + len(w) > width:
            lines.append(indent + line)
            line = w
        else:
            line = f"{line} {w}" if line else w
    lines.append(indent + line)
    return "\n".join(lines)


def render(model, cmd, origin, names):
    fn = "_mediapres_" + re.sub(r"[^A-Za-z0-9]", "_", cmd)
    kinds, values = model["kinds"], model["values"]
    parsers = model["parsers"]
    subs = sorted({k.split(" ")[0] for k in parsers if " " in k})
    sub_words = {a: sorted(k.split(" ")[1] for k in parsers if k.startswith(a + " ")) for a in subs}
    firsts = model["globals"] + [a for a in ACTIONS]

    def compgen(words):
        return f"mapfile -t COMPREPLY < <(compgen -W '{' '.join(words)}' -- \"$cur\")"

    def by_kind(kind):
        return "|".join(n for n in kinds if kinds[n] == kind)
    arms = []
    for kind in ("drive", "level"):
        if by_kind(kind):
            arms.append(f"        {by_kind(kind)})\n            {compgen(values[kind])}\n            return\n            ;;")
    arms.append(f"        {by_kind('format')})\n            mapfile -t COMPREPLY < <(compgen -W '\n"
                f"{wrap(model['formats'], ' ' * 16)}' -- \"$cur\")\n            return\n            ;;")
    arms.append(f"        {by_kind('file')})\n            _filedir\n            return\n            ;;")
    arms.append(f"        {by_kind(None)})\n            return\n            ;;")
    takes = "|".join(n for n in kinds if kinds[n] != "flag")

    opt_arms = []
    for key, p in parsers.items():
        words = " ".join(n for o in p["options"] for n in o["names"])
        opt_arms.append(f"        '{key}') opts='{words}' ;;")
    pos = {}
    for key, p in parsers.items():
        for i, kind in enumerate(p["positionals"]):
            if kind is not None:
                pos.setdefault(kind, []).append(f"'{key} {i}'")
    pos_arms = []
    for kind, keys in pos.items():
        action = "_filedir" if kind == "file" else compgen(values[kind])
        pos_arms.append(f"        {' | '.join(keys)})\n            {action}\n            ;;")
    sub_arm = ""
    if subs:
        sub_arm = "\n".join(
            f"""    if [[ $action == {a} ]]; then
        ((i++))
        if ((i == cword)); then
            {compgen(sub_words[a])}
            return
        fi
        action+=" ${{words[i]}}"
    fi""" for a in subs) + "\n"

    seconds = "; ".join(f"{a} takes {' or '.join(sub_words[a])}" for a in subs)
    return f"""# bash completion for {cmd}                                  -*- shell-script -*-
# shellcheck shell=bash
#
# GENERATED by scripts/completions/gen.py from {origin}.
# Do not edit: change the generator, then run `scripts/completions/gen.py write`.
#
# {cmd} [--time] <action> [options] [arguments], and {seconds}
# before the options. A value follows its option as the next word or after
# '='. Completed: the actions, each action's options, the disk formats gw
# carries, drives, pin levels and file names; not a device, a count, a speed
# or a track list.

{fn}()
{{
    local cur prev words cword split
    _init_completion -s || return

    # the action: the first word after gw's own options
    local i=1
    while ((i < cword)) && [[ ${{words[i]}} == -* ]]; do
        ((i++))
    done
    if ((i == cword)); then
        {compgen(firsts)}
        return
    fi
    local action=${{words[i]}}
{sub_arm}
    case $prev in
{chr(10).join(arms)}
    esac
    $split && return

    local opts
    case $action in
{chr(10).join(opt_arms)}
        *) return ;;
    esac
    if [[ $cur == -* ]]; then
        mapfile -t COMPREPLY < <(compgen -W "$opts" -- "$cur")
        return
    fi

    # which argument this is: count the words since the action that are
    # neither an option nor an option's value
    local n=0
    for ((i++; i < cword; i++)); do
        case ${{words[i]}} in
            --*=*) ;;
            {takes}) ((i++)) ;;
            -*) ;;
            *) ((n++)) ;;
        esac
    done
    case "$action $n" in
{chr(10).join(pos_arms)}
    esac
}} &&
    complete -F {fn} {" ".join(names)}

# ex: filetype=sh
"""

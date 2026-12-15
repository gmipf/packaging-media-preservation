"""ps3dec: read the command line out of the source, render a bash completion.

ps3dec parses with clap's derive API: one struct in src/args.rs, no
subcommands (src/main.rs calls <struct>::parse()). A field with `short` or
`long` is an option, the one field without either is the list of images.
clap adds -h/--help, and -V/--version when the struct says `version`. A value
follows its option as the next word or after '=' (--dk KEY, --dk=KEY).
Measured on 3.0.0 (2026-12-15).
"""
import re

import clex

FILES = ["src/args.rs", "src/main.rs"]

# What the value of an option is, by field: "dir" completes a directory, None
# nothing (a key, a count, a name). A field that takes a value and is not
# listed stops the run: guessing would offer files where a key goes.
VALUES = {"dk": None, "tc": None, "output_dir": "dir", "output_name": None,
          "chunk_size": None, "jobs": None}

# The attribute keys this generator reads, or knows do not change what the
# command line accepts. Any other key stops the run.
STRUCT_KEYS = {"author", "version", "about", "long_about"}
FIELD_KEYS = {"short", "long", "help", "num_args", "conflicts_with", "default_value_t", "action"}
VALUE_TYPES = {"String", "usize", "Option<String>", "Option<usize>"}

SMOKE = [
    ("{cmd} -", {"-k", "--dk", "-t", "--tc", "-a", "--auto", "-s", "--skip", "-o", "--output-dir",
                 "-n", "--output-name", "--chunk-size", "--jobs", "--sequential", "-h", "--help",
                 "-V", "--version"}, set()),
    ("{cmd} --dk ", set(), "*"),
    ("{cmd} -t ", set(), "*"),
    ("{cmd} --output-dir fedora/ps3", {"fedora/ps3dec"}, set()),
    ("{cmd} --output-dir=fedora/ps3", {"fedora/ps3dec"}, set()),
    ("{cmd} fedora/ps3", {"fedora/ps3dec"}, set()),
    ("{cmd} fedora/ps3dec/ps3dec.s", set(), {"fedora/ps3dec/ps3dec.spec"}),
]


class ParseError(Exception):
    pass


def die(msg):
    raise ParseError(f"ps3dec: {msg}")


def blank(name, text):
    try:
        return clex.blank(text)
    except clex.CError as e:
        die(f"{name}: {e}")


def items(text, bl):
    """The comma-separated items of an attribute's argument list, split at the
    top level only: (key, value-or-None), the value as source text."""
    out, depth, start = [], 0, 0
    for i, ch in enumerate(bl + ","):
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
        elif ch == "," and depth == 0:
            part = text[start:i].strip()
            start = i + 1
            if not part:
                continue
            m = re.fullmatch(r"(\w+)\s*(?:=\s*(.+))?", part, re.DOTALL)
            if not m:
                die(f"an attribute item this generator cannot read: {part!r}")
            out.append((m.group(1), m.group(2).strip() if m.group(2) else None))
    return out


def attributes(name, text, bl, start, end):
    """Every #[clap(...)] / #[arg(...)] / #[command(...)] between start and
    end, as one item list. Any other attribute there stops the run."""
    found = []
    for m in re.finditer(r"#\s*\[", bl[start:end]):
        at = start + m.end() - 1
        close = clex.match(bl, at, "[", "]")
        a = re.fullmatch(r"\[\s*(\w+)\s*\((.*)\)\s*\]", bl[at:close], re.DOTALL)
        if not a or a.group(1) not in ("clap", "arg", "command"):
            die(f"{name}: an attribute this generator does not know: {text[at - 1:close].strip()!r}")
        found += items(text[at + a.start(2):at + a.end(2)], a.group(2))
    return found


def literal(name, field, key, value, quote):
    m = re.fullmatch(quote + r"(.+)" + quote, value or "")
    if not m:
        die(f"{name}: {field}: {key} = {value!r} is not a {quote} literal")
    return m.group(1)


def extract(src):
    an, mn = FILES
    at, mt = src[an], src[mn]
    ab, mb = blank(an, at), blank(mn, mt)

    derive = list(re.finditer(r"#\s*\[\s*derive\s*\(([^)]*)\)\s*\]", ab))
    parsers = [d for d in derive if re.search(r"\b(clap::)?Parser\b", at[d.start(1):d.end(1)])]
    if len(parsers) != 1:
        die(f"{an}: {len(parsers)} structs derive clap's Parser, expected 1")
    if re.search(r"\b(Subcommand|Args|ValueEnum)\b", " ".join(at[d.start(1):d.end(1)] for d in derive)):
        die(f"{an}: derives Subcommand, Args or ValueEnum: the command line grew a level")
    s = re.compile(r"\bpub\s+struct\s+(\w+)\s*\{").search(ab, parsers[0].end())
    if not s:
        die(f"{an}: no struct after the Parser derive")
    struct = s.group(1)
    head = attributes(an, at, ab, parsers[0].end(), s.start())
    for key, _value in head:
        if key not in STRUCT_KEYS:
            die(f"{an}: {struct} has `{key}`, which this generator does not know")
    version = any(key == "version" for key, _ in head)

    body_end = clex.match(ab, s.end() - 1)
    options, positional, pos = [], [], s.end()
    for f in re.finditer(r"\bpub\s+(\w+)\s*:\s*([^,]+?)\s*,", ab[s.end():body_end - 1]):
        fstart, fend = s.end() + f.start(), s.end() + f.end()
        field, ftype = f.group(1), re.sub(r"\s+", "", at[s.end() + f.start(2):s.end() + f.end(2)])
        attrs = attributes(an, at, ab, pos, fstart)
        pos = fend
        keys = dict(attrs)
        for key, _value in attrs:
            if key not in FIELD_KEYS:
                die(f"{an}: {field} has `{key}`, which this generator does not know")
        short = long = None
        if "short" in keys:
            short = field[0] if keys["short"] is None else literal(an, field, "short", keys["short"], "'")
        if "long" in keys:
            long = field.replace("_", "-") if keys["long"] is None else literal(an, field, "long", keys["long"], '"')
        action = keys.get("action")
        if action is not None and not re.fullmatch(r"(clap::)?ArgAction::SetTrue", action):
            die(f"{an}: {field} has action = {action}")
        if short is None and long is None:
            if ftype != "Vec<String>":
                die(f"{an}: positional {field} is a {ftype}, not the Vec<String> of images")
            positional.append(field)
            continue
        if ftype == "bool":
            takes = None
        elif ftype in VALUE_TYPES:
            if action is not None:
                die(f"{an}: {field} is a {ftype} with action = {action}")
            if field not in VALUES:
                die(f"{an}: {field} takes a value -- add to VALUES what it completes")
            takes = VALUES[field] or "none"
        else:
            die(f"{an}: {field} is a {ftype}, which this generator does not know")
        if short and not re.fullmatch(r"[A-Za-z]", short) or long and not re.fullmatch(r"[a-z][a-z0-9-]*", long):
            die(f"{an}: {field} has odd names -{short} --{long}")
        options.append({"short": short, "long": long, "takes": takes})
    if ab[pos:body_end - 1].strip():
        die(f"{an}: {struct} has text after its last field that is not a field")
    if positional != ["iso"] or len(options) < 8:
        die(f"{an}: parsed positionals {positional} and {len(options)} options; expected the images and 8 or more")

    if not re.search(r"\b" + struct + r"::parse\(\)", mt) or re.search(r"\b(try_parse|parse_from|Command::new)\b", mb):
        die(f"{mn}: no longer parses the command line with {struct}::parse() alone")

    clap_names = [("h", "help")] + ([("V", "version")] if version else [])
    names = {o["short"] for o in options} | {o["long"] for o in options}
    for sh, lo in clap_names:
        if sh in names or lo in names:
            die(f"{an}: a field takes -{sh} or --{lo}, which clap adds itself")
        options.append({"short": sh, "long": lo, "takes": None})
    return {"options": options}


def render(model, cmd, origin, names):
    fn = "_mediapres_" + re.sub(r"[^A-Za-z0-9]", "_", cmd)
    opts = model["options"]

    def words(o):
        return [w for w in (f"-{o['short']}" if o["short"] else None, f"--{o['long']}" if o["long"] else None) if w]
    flags = " ".join(w for o in opts for w in words(o))
    arms = []
    for takes, action in (("none", "return"), ("dir", "_filedir -d\n            return")):
        pattern = "|".join(w for o in opts if o["takes"] == takes for w in words(o))
        if pattern:
            arms.append(f"        {pattern})\n            {action}\n            ;;")
    arms = "\n".join(arms)
    return f"""# bash completion for {cmd}                                  -*- shell-script -*-
# shellcheck shell=bash
#
# GENERATED by scripts/completions/gen.py from {origin}.
# Do not edit: change the generator, then run `scripts/completions/gen.py write`.
#
# The arguments are images (.iso files). A value follows its option as the
# next word or after '='; only a directory is completed, not a key, a count
# or a name.

{fn}()
{{
    # shellcheck disable=SC2034  # words is filled in by _init_completion
    local cur prev words cword split
    _init_completion -s || return

    case $prev in
{arms}
    esac
    $split && return

    if [[ $cur == -* ]]; then
        mapfile -t COMPREPLY < <(compgen -W '{flags}' -- "$cur")
        return
    fi
    _filedir iso
}} &&
    complete -F {fn} {" ".join(names)}

# ex: filetype=sh
"""

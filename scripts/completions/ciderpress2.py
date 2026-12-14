"""ciderpress2: read cp2's command line out of the source, render a bash completion.

cp2 (CiderPress II, cp2/) parses argv by hand. CP2Main.Main takes the FIRST
word as the command and matches it exactly against every name and alias in
sCommands. ParamsBag.ParseOptions then reads options from the second word up
to the first word that does not start with '-', or up to '--', which it eats.
Every word from there on is an argument, and Main counts them against the
command (needsArchive: at least one; acceptsMultipleArgs false: no more).

Measured with upstream's release build of 1.2.0 (cp2_1.2.0_linux-x64_sc.zip)
on 2026-12-14; the options were read back with the hidden `cp2 debug-args`:
- The command is always the first word. `cp2 --wide list x.po` is "Unknown
  command '--wide' (commands don't start with "--")", exit 2; so are -h,
  --help, LIST and lis (no case folding, no abbreviation).
- Options only go between the command and the first argument. After it an
  option is an argument: `cp2 list x.po --wide` prints the usage (exit 2),
  `cp2 extract x.po --wide` looks for a file named --wide in the archive
  (exit 1), `cp2 add x.po -f a` tries to add a host file named -f (exit 1).
  `--` ends the options and is no argument; a lone `-` in the option run is
  eaten as an empty option.
- A value only follows '=' (split at the first one): --depth=max,
  --exdir=out, --exdir=a=b, --set-int=name:value. `--depth max` leaves the
  default ("Unknown scan depth ''") and makes max the first argument;
  `--exdir out` sets an empty exdir; `--set-int name:5` fails (exit 2). An
  unknown --depth/--preserve/--sectors value warns and keeps the default
  (exit 0). Option names and the depth and preserve values are case-folded
  (--WIDE, --depth=MAX, --preserve=NAPS work).
- Every --[no-]x line of `cp2 help --debug` (25: 23 flags, --debug and the
  meta-option --from-any) takes both --x and --no-x: each one set and
  cleared its value, exit 0. A value after a flag is ignored: --wide=false
  turns wide ON, --no-wide=true turns it off.
- Short options, not in `cp2 help` (Manual-cp2.md lists them): -f -i -j -0
  and -p0 -pa -pd -ph -pn, also bundled (-fij0, -fpa). A bare -p crashes
  (IndexOutOfRangeException, exit 134), so only the two-letter forms exist.
- `cp2 help <command>` takes any name or alias (`cp2 help a`).

The completion: the first word is a command, names AND aliases. Options are
offered only in the option run. The values after --depth=, --preserve= and
--sectors= are the cases of the parser's switch (which must be the set `cp2
help` prints for the option); --exdir= takes a directory; --set-int= gets
nothing (its names are option keys of the DiskArc library, which cp2 does not
list). Every argument is completed as a host file (an ext-archive may continue
with ':' into a nested archive; that part is not completed), up to as many as
the command takes; help's argument is a command, version takes none.

Not offered: the commands whose first name starts with "debug-", which `cp2
help` only lists with --debug, and --debug (with --no-debug) itself. Upstream
hides that option with the same switch (GetOptionDescriptions(debugEnabled)),
so cp2(1), which the package builds from `cp2 help`, does not describe it,
and in the other commands it only adds diagnostics. Typed, all of them still
work. Also not offered: the --no- spelling of the options that take a value,
which the parser accepts by accident (`--no-depth=shallow` sets shallow).
"""
import re
import textwrap

import clex

FILES = ["cp2/CP2Main.cs", "cp2/ParamsBag.cs"]

# Every #if condition in FILES, and whether the release build compiles its
# branch. Upstream's zips are Release builds: `cp2 version` prints no
# " (DEBUG)" (APP_DEBUG_STR, measured on 1.2.0). A condition not listed stops
# the run: guessing would offer an option the build lacks, or hide one it has.
CONDITIONS = {
    "DEBUG": False,
}
# directives that do not change what is compiled
INERT = {"region", "endregion", "pragma", "nullable"}

# What the value of an option is when the parser does not switch over a fixed
# set: "dir", "file" or "none" (not completed). An option of that kind that is
# not listed here stops the run.
VALUE_KINDS = {
    "exdir": "dir",      # the directory extract/export write into
    "set-int": "none",   # name:value, the names are DiskArc option keys
}

SMOKE = [
    ("{cmd} ", {"add", "a", "list", "l", "move", "rename", "mv", "help", "version", "un-binscii", "unbsc"},
     {"debug-args", "debug-test", "--wide", "-f"}),
    ("{cmd} debug", set(), "*"),
    ("{cmd} --", set(), "*"),
    ("{cmd} list -", {"--wide", "--no-wide", "--from-any", "--no-from-any", "--depth=", "--exdir=",
                      "--preserve=", "--sectors=", "--set-int=", "-f", "-i", "-j", "-0", "-p0", "-pa", "-pn"},
     {"--debug", "--no-debug", "--no-depth=", "-p", "--"}),
    ("{cmd} catalog --depth=", {"shallow", "subvol", "max"}, set()),
    ("{cmd} x --preserve=", {"none", "adf", "as", "host", "naps"}, set()),
    ("{cmd} cdi --sectors=", {"13", "16", "32"}, set()),
    ("{cmd} x --exdir=fed", {"fedora"}, {"fedora/ciderpress2/ciderpress2.spec"}),
    ("{cmd} list --set-int=dos-vtoc-track:", set(), "*"),
    ("{cmd} list --wide=", set(), "*"),
    # no value after a blank: --depth leaves its value empty, s is an argument
    ("{cmd} list --depth s", {"scripts"}, {"shallow", "subvol"}),
    ("{cmd} list fedora/ciderpress2/ciderpress2.s", {"fedora/ciderpress2/ciderpress2.spec"}, set()),
    ("{cmd} list fedora/ciderpress2/ciderpress2.spec ", set(), "*"),
    ("{cmd} extract fedora/ciderpress2/ciderpress2.spec -", set(), {"--wide", "-f"}),
    ("{cmd} add -f -- -", set(), {"--wide", "-f"}),
    ("{cmd} add -f fedora/ciderpress2/ciderpress2.spec fedora/ciderpress2/ciderpress2.s",
     {"fedora/ciderpress2/ciderpress2.spec"}, set()),
    ("{cmd} help ", {"add", "a", "list", "l", "version"}, {"debug-args", "debug-test"}),
    ("{cmd} help add ", set(), "*"),
    ("{cmd} version ", set(), "*"),
    ("{cmd} version --w", {"--wide"}, set()),
    ("{cmd} debug-args ", set(), "*"),
]


class ParseError(Exception):
    pass


def die(msg):
    raise ParseError(f"ciderpress2: {msg}")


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


def views(name, text):
    """(code, blanked): code has the comments blanked and the literals kept,
    blanked has both blanked (clex). Same length, so positions carry over.
    clex reads C: a C# literal it would end elsewhere than C# does stops the
    run (a verbatim @"..." with a backslash before a quote, an interpolated
    $"..." with a quote in a hole, a raw \"\"\"...)."""
    try:
        bl = clex.blank(text)
    except clex.CError as e:
        die(f"{name}: {e}")
    code = list(bl)
    for m in re.finditer(r'"[^"\n]*"|\'[^\'\n]*\'', bl):
        lit, pre = text[m.start():m.end()], bl[max(0, m.start() - 2):m.start()]
        if lit[0] == '"' and bl.startswith('"""', m.start()):
            die(f"{name}: a raw string literal at {m.start()}; clex cannot read it")
        if "@" in pre and '\\"' in lit[1:-1]:
            die(f"{name}: verbatim string {lit!r} has a backslash before a quote; clex cannot read it")
        if "$" in pre and re.sub(r"\{\{|\}\}", "", lit).count("{") != re.sub(r"\{\{|\}\}", "", lit).count("}"):
            die(f"{name}: interpolated string {lit!r} has a quote in a hole; clex cannot read it")
        code[m.start():m.end()] = lit
    return "".join(code), bl


def norm(s):
    return " ".join(s.split())


def need(name, where, text, *frags):
    """Each fragment (whitespace-insensitive) is in text, or the shape changed."""
    have = norm(text)
    for f in frags:
        if norm(f) not in have:
            die(f"{name}: {where} no longer contains {f!r}: the command line changed shape")


def block(name, code, bl, head, what):
    """(code, blanked) inside the braces after the one match of head in code."""
    hits = list(re.finditer(head, code))
    if len(hits) != 1:
        die(f"{name}: {len(hits)} matches for {what}, expected 1")
    rest = re.match(r"[^;{]*?\{", bl[hits[0].end():])
    if not rest:
        die(f"{name}: no body after {what}")
    open_at = hits[0].end() + rest.end() - 1
    end = clex.match(bl, open_at)
    return code[open_at + 1:end - 1], bl[open_at + 1:end - 1]


def cases(name, code, bl, what):
    """The arms of a switch body: [(labels, code, blanked)]; a label is the
    literal or member text, or 'default'. Stacked labels share the arm."""
    heads = [m for m in re.finditer(r"\b(?:case\b[^:]*|default\s*):", bl) if clex.depth_at(bl, m.start()) == 0]
    if not heads:
        die(f"{name}: {what} has no case")
    if bl[:heads[0].start()].strip():
        die(f"{name}: {what} has code before its first case")
    arms, labels = [], []
    for k, m in enumerate(heads):
        lab = norm(code[m.start():m.end() - 1])
        labels.append("default" if lab == "default" else lab[len("case "):])
        end = heads[k + 1].start() if k + 1 < len(heads) else len(code)
        if bl[m.end():end].strip():
            arms.append((labels, code[m.end():end], bl[m.end():end]))
            labels = []
    if labels:
        die(f"{name}: {what} ends with a label without code")
    return arms


def literal(name, lab, quote):
    m = re.fullmatch(quote + r"([^\\" + quote + r"]+)" + quote, lab)
    if not m:
        die(f"{name}: case label {lab!r} is not a plain {quote}-literal")
    return m.group(1)


def extract_commands(mn, mc, mb):
    """sCommands: [(names, needsArchive, acceptsMultipleArgs, handler)]."""
    code, bl = block(mn, mc, mb, r"\bCommand\[\]\s+sCommands\s*=", "the sCommands table")
    item = re.compile(r'names:\s*new\s+string\[\]\s*\{\s*((?:"[a-z][a-z0-9-]*"\s*,\s*)*"[a-z][a-z0-9-]*")\s*,?\s*\}\s*,'
                      r'\s*summary:\s*"(?:[^"\\]|\\.)*"\s*,\s*usage:\s*"(?:[^"\\]|\\.)*"\s*,'
                      r"\s*needsArchive:\s*(true|false)\s*,\s*acceptsMultipleArgs:\s*(true|false)\s*,"
                      r"\s*handler:\s*([\w.]+)\s*")
    out, gaps, pos = [], [], 0
    for m in re.finditer(r"\bnew\s+Command\s*\(", bl):
        if m.start() < pos:
            die(f"{mn}: a Command inside a Command in sCommands")
        gaps.append(bl[pos:m.start()])
        close = clex.match(bl, m.end() - 1, "(", ")")
        args = code[m.end():close - 1]
        f = item.fullmatch(args)
        if not f:
            die(f"{mn}: a Command in sCommands of a form the generator does not know: {norm(args)[:160]!r}")
        out.append((re.findall(r'"([^"]+)"', f.group(1)), f.group(2) == "true", f.group(3) == "true", f.group(4)))
        pos = close
    gaps.append(bl[pos:])
    if gaps[0].strip() or any(not re.fullmatch(r"\s*,\s*", g) for g in gaps[1:-1]) \
            or not re.fullmatch(r"\s*,?\s*", gaps[-1]):
        die(f"{mn}: sCommands holds something else than `new Command(...)` entries")
    if len(out) < 30:
        die(f"{mn}: {len(out)} commands in sCommands, at least 30 expected")
    every = [n for c in out for n in c[0]]
    if len(every) != len(set(every)):
        die(f"{mn}: a command name twice in sCommands")
    return out


def extract(src):
    mn, pn = FILES
    mc, mb = views(mn, compiled(mn, src[mn]))
    pc, pb = views(pn, compiled(pn, src[pn]))

    # --- CP2Main.cs: the command is word 0, the options start at word 1
    main, _ = block(mn, mc, mb, r"\bstatic\s+void\s+Main\s*\(\s*string\[\]\s+args\s*\)", "Main(string[] args)")
    need(mn, "Main", main,
         "string cmdName = args[0];",
         "foreach (Command cmdEntry in sCommands) { foreach (string name in cmdEntry.Names) { if (cmdName == name) {",
         "int argStart = parms.ParseOptions(args, 1);",
         "if (cmd.NeedsArchive) { minArgs++; }",
         "if (!cmd.AcceptsMultipleArgs) { maxArgs = minArgs; }",
         "if (extraArgs.Length < minArgs || extraArgs.Length > maxArgs) {")
    cmds = extract_commands(mn, mc, mb)

    # `cp2 help` skips the commands whose first name has the debug prefix,
    # and `cp2 help <name>` takes any name
    hhelp, _ = block(mn, mc, mb, r"\bstatic\s+bool\s+HandleHelp\s*\(", "HandleHelp()")
    need(mn, "HandleHelp", hhelp, "if (args.Length > 0) { ShowUsage(args[0]);")
    hid = re.findall(r'foreach \(Command cmd in sCommands\) \{ if \(!parms\.Debug && cmd\.Names\[0\]\.StartsWith\('
                     r'"([a-z]+-)"\)\) \{ continue; \}', norm(hhelp))
    if len(hid) != 1 or norm(hhelp).count("continue;") != 1:
        die(f"{mn}: HandleHelp no longer hides exactly the commands with one name prefix")
    prefix = hid[0]
    shows, _ = block(mn, mc, mb, r"\bstatic\s+void\s+ShowUsage\s*\(\s*string\s+cmdName\s*\)", "ShowUsage()")
    need(mn, "ShowUsage", shows,
         "foreach (Command cmd in sCommands) { foreach (string name in cmd.Names) { if (name == cmdName) {")

    commands, hidden_cmds = [], []
    for names, archive, multi, handler in cmds:
        if names[0].startswith(prefix):
            hidden_cmds += names
            continue
        if handler == "HandleHelp":
            if archive:
                die(f"{mn}: help needs an archive")
            kind, most = "command", 1  # help reads args[0] only
        elif not archive and not multi:
            kind, most = "none", 0
        elif archive:
            kind, most = "file", -1 if multi else 1
        else:
            die(f"{mn}: {names[0]} takes arguments but no archive -- teach ciderpress2.py what they are")
        commands.append({"names": names, "kind": kind, "max": most})
    if [c["kind"] for c in commands].count("command") != 1:
        die(f"{mn}: not exactly one help command (handler HandleHelp)")
    if not hidden_cmds:
        die(f"{mn}: no {prefix}* command -- HandleHelp's filter hides nothing, look again")

    # --- ParamsBag.cs: the option run, long and short options
    parse, _ = block(pn, pc, pb, r"\bint\s+ParseOptions\s*\(\s*string\[\]\s+args\s*,\s*int\s+optIndex\s*\)",
                     "ParseOptions()")
    need(pn, "ParseOptions", parse,
         "while (optIndex < args.Length) { string optStr = args[optIndex]; if (!optStr.StartsWith(\"-\")) {",
         "break; } else if (optStr == \"--\") { optIndex++; break; } if (!ProcessOption(optStr)) {")
    proc, _ = block(pn, pc, pb, r"\bbool\s+ProcessOption\s*\(\s*string\s+optStr\s*\)", "ProcessOption()")
    need(pn, "ProcessOption", proc,
         "if (optStr.StartsWith(\"--\")) { return ProcessLongOption(optStr); } "
         "else if (optStr.StartsWith(\"-\")) {", "return ProcessShortOption(optStr);")

    # the options: field -> (name, type), and the ones InitOptions takes
    decl = {}
    for m in re.finditer(r'\bprivate\s+static\s+Option\s+(\w+)\s*=\s*new\s+Option\s*\(\s*"([a-z][a-z0-9-]*)"\s*,'
                         r"\s*OptionType\.(\w+)\s*,", pc):
        decl[m.group(1)] = (m.group(2), m.group(3))
    if len(re.findall(r"\bnew\s+Option\s*\(", pb)) != len(decl) or len(decl) < 20:
        die(f"{pn}: options parsed {sorted(decl)} do not match the `new Option(` declarations")
    init, init_bl = block(pn, pc, pb, r"\bstatic\s+Dictionary<string,\s*Option>\s+InitOptions\s*\(\s*\)",
                          "InitOptions()")
    dic, dic_bl = block(pn, init, init_bl, r"\bnew\s+Dictionary<string,\s*Option>\s*", "the option dictionary")
    taken = re.findall(r"\{\s*(\w+)\.Name\s*,\s*(\w+)\s*\}", dic)
    if any(a != b or a not in decl for a, b in taken) \
            or not re.fullmatch(r"\s*(?:\{[^{}]*\}\s*,\s*)*(?:\{[^{}]*\}\s*,?\s*)?", dic_bl) \
            or len(re.findall(r"\{", dic_bl)) != len(taken):
        die(f"{pn}: InitOptions holds something else than {{ OptX.Name, OptX }} entries")
    if {a for a, _ in taken} != set(decl):
        die(f"{pn}: declared but not in InitOptions: {sorted(set(decl) - {a for a, _ in taken})}")
    options = [decl[a] for a, _ in taken]

    # ProcessLongOption: --name[=value], --no-name; the meta-options first
    plong, plong_bl = block(pn, pc, pb, r"\bbool\s+ProcessLongOption\s*\(\s*string\s+optStr\s*\)",
                            "ProcessLongOption()")
    need(pn, "ProcessLongOption", plong,
         "int equalIndex = optStr.IndexOf('='); if (equalIndex >= 0) { optArg = optStr.Substring(equalIndex + 1); "
         "optStr = optStr.Substring(0, equalIndex); }",
         "if (optStr.StartsWith(\"--no-\")) { name = optStr.Substring(5).ToLowerInvariant(); boolVal = false; } "
         "else { name = optStr.Substring(2).ToLowerInvariant(); boolVal = true; }",
         "mOptions.TryGetValue(name, out Option? opt)",
         "Console.Error.WriteLine(\"Unknown option '\" + optStr + \"'\"); return false;")
    consts = dict(re.findall(r'\bconst\s+string\s+(\w+)\s*=\s*"([^"\\]*)"\s*;', pc))
    meta = []
    for c in re.findall(r"\bname\s*==\s*(\w+)\s*\)", plong):
        if c not in consts or not re.fullmatch(r"[a-z][a-z0-9-]*", consts[c]):
            die(f"{pn}: ProcessLongOption tests name == {c}, not a constant option name")
        meta.append(consts[c])
    tcode, tbl = block(pn, plong, plong_bl, r"\bswitch\s*\(\s*opt\.Type\s*\)",
                       "switch (opt.Type) in ProcessLongOption")
    how = {}
    for labels, acode, abl in cases(pn, tcode, tbl, "switch (opt.Type)"):
        for lab in labels:
            if lab == "default":
                continue
            t = re.fullmatch(r"OptionType\.(\w+)", lab)
            if not t:
                die(f"{pn}: case {lab!r} in switch (opt.Type)")
            how[t.group(1)] = (acode, abl)
    descs, descs_bl = block(pn, pc, pb, r"\bstatic\s+List<string>\s+GetOptionDescriptions\s*\(\s*bool\s+"
                            r"debugEnabled\s*\)", "GetOptionDescriptions()")
    scode, sbl = block(pn, descs, descs_bl, r"\bswitch\s*\(\s*opt\.Type\s*\)",
                       "switch (opt.Type) in GetOptionDescriptions")
    helpform = {}
    for labels, acode, _abl in cases(pn, scode, sbl, "the help's switch (opt.Type)"):
        for lab in labels:
            if lab != "default":
                helpform[lab.removeprefix("OptionType.")] = norm(acode)

    # the one option the help hides unless --debug is given
    hidden_flds = re.findall(r"foreach \(Option opt in opts\.Values\) \{ if \(!debugEnabled && opt == (\w+)\) "
                             r"\{ continue; \}", norm(descs))
    if len(hidden_flds) != 1 or norm(descs).count("continue;") != 1 or hidden_flds[0] not in decl:
        die(f"{pn}: GetOptionDescriptions no longer hides exactly one declared option")
    hidden_opts = [decl[hidden_flds[0]][0]]

    # each option's kind: a flag, a fixed set of values, or a free value
    kinds = {}
    for oname, otype in options:
        if otype not in how:
            die(f"{pn}: ProcessLongOption has no case for OptionType.{otype} ({oname})")
        acode, abl = how[otype]
        arm = norm(acode)
        form = helpform.get(otype)
        if form is None:
            die(f"{pn}: the help has no case for OptionType.{otype} ({oname})")
        if arm == "opt.CurValue = boolVal; break;":
            if not form.startswith('sb.Append("--[no-]"); sb.Append(opt.Name);'):
                die(f"{pn}: the help no longer shows a flag as --[no-]x: {form!r}")
            kinds[oname] = ("flag", None)
            continue
        if not form.startswith('sb.Append("--"); sb.Append(opt.Name); sb.Append("=");'):
            die(f"{pn}: the help no longer shows OptionType.{otype} as --x=: {form!r}")
        if re.match(r"switch \(optArg(?:\.ToLowerInvariant\(\))?\) \{", arm):
            if not arm.endswith("} break;"):
                die(f"{pn}: something follows the value switch of OptionType.{otype}")
            vcode, vbl = block(pn, acode, abl, r"\bswitch\s*\(\s*optArg\b", f"the value switch of OptionType.{otype}")
            vals = []
            for labels, varm, _vbl in cases(pn, vcode, vbl, f"the value switch of OptionType.{otype}"):
                if labels == ["default"]:
                    if re.search(r"\bCurValue\s*=(?!=)", varm):
                        die(f"{pn}: an unknown {oname} value no longer keeps the default")
                    continue
                if not re.fullmatch(r"opt\.CurValue = [\w.]+; break;", norm(varm)):
                    die(f"{pn}: a {oname} value arm of a form the generator does not know: {norm(varm)!r}")
                vals += [literal(pn, lab, '"') for lab in labels]
            listed = re.findall(r'sb\.Append\("\{([^{}"]*)\}"\);', form)
            if len(listed) != 1 or listed[0].split(",") != vals or len(vals) < 2:
                die(f"{pn}: {oname} takes {vals}, its help shows {listed} -- one of them changed")
            kinds[oname] = ("enum", vals)
            continue
        if "optArg" not in arm:
            die(f"{pn}: OptionType.{otype} ({oname}) is no flag and does not read a value: {arm!r}")
        if oname not in VALUE_KINDS:
            die(f"{pn}: {oname} takes a value nobody classified -- add it to VALUE_KINDS in ciderpress2.py")
        kinds[oname] = (VALUE_KINDS[oname], None)
    for k in VALUE_KINDS:
        if k not in kinds or kinds[k][0] in ("flag", "enum"):
            die(f"{pn}: VALUE_KINDS names {k}, which is no option with a free value any more")

    flags, values, dirs, files, free = [], {}, [], [], []
    for oname, (kind, vals) in kinds.items():
        if oname in hidden_opts:
            if kind != "flag":
                die(f"{pn}: the hidden option {oname} takes a value")
            continue
        if kind == "flag":
            flags += [f"--{oname}", f"--no-{oname}"]
        elif kind == "enum":
            values[f"--{oname}"] = vals
        elif kind == "dir":
            dirs.append(f"--{oname}")
        elif kind == "file":
            files.append(f"--{oname}")
        else:
            free.append(f"--{oname}")
    shown_meta = re.findall(r'\bresult\.Add\(\s*"--\[no-\]"\s*\+\s*(\w+)\s*\)\s*;', descs)
    if sorted(consts.get(c, c) for c in shown_meta) != sorted(meta) or not meta:
        die(f"{pn}: meta-options taken {meta}, the help shows {shown_meta}")
    for m in meta:
        flags += [f"--{m}", f"--no-{m}"]

    # ProcessShortOption: -c, and -p<c> through an inner switch
    pshort, pshort_bl = block(pn, pc, pb, r"\bbool\s+ProcessShortOption\s*\(\s*string\s+optStr\s*\)",
                              "ProcessShortOption()")
    need(pn, "ProcessShortOption", pshort, "for (int i = 1; i < optStr.Length; i++) {")
    ocode, obl = block(pn, pshort, pshort_bl, r"\bswitch\s*\(\s*optStr\[i\]\s*\)", "switch (optStr[i])")
    short = {}
    call = r'ProcessLongOption\("(--[a-z0-9-]+(?:=[a-z0-9]+)?)"\); break;'
    for labels, acode, abl in cases(pn, ocode, obl, "switch (optStr[i])"):
        if labels == ["default"]:
            if "return false;" not in norm(acode):
                die(f"{pn}: an unknown short option is no longer an error")
            continue
        chars = [literal(pn, lab, "'") for lab in labels]
        one = re.fullmatch(call, norm(acode))
        if one:
            short.update({f"-{c}": one.group(1) for c in chars})
            continue
        if not re.match(r"switch \(optStr\[\+\+i\]\) \{", norm(acode)) or not norm(acode).endswith("} break;"):
            die(f"{pn}: a short option arm of a form the generator does not know: {norm(acode)[:160]!r}")
        icode, ibl = block(pn, acode, abl, r"\bswitch\s*\(\s*optStr\[\+\+i\]\s*\)", "the inner short-option switch")
        for ilabels, iarm, _ibl in cases(pn, icode, ibl, "the inner short-option switch"):
            if ilabels == ["default"]:
                if "return false;" not in norm(iarm):
                    die(f"{pn}: an unknown -{''.join(chars)}<x> option is no longer an error")
                continue
            two = re.fullmatch(call, norm(iarm))
            if not two:
                die(f"{pn}: a short option arm of a form the generator does not know: {norm(iarm)[:160]!r}")
            short.update({f"-{c}{literal(pn, x, chr(39))}": two.group(1) for c in chars for x in ilabels})
    for s, target in short.items():
        long_name, _eq, val = target.partition("=")
        bare = long_name[2:].removeprefix("no-")
        if (val and val in values.get(long_name, [])) \
                or (not val and kinds.get(bare, ("", None))[0] == "flag" and bare not in hidden_opts):
            continue
        die(f"{pn}: short option {s} stands for {target}, which the long options do not offer")
    if len(short) < 5:
        die(f"{pn}: {len(short)} short options, at least 5 expected")

    return {"commands": commands, "hidden_commands": hidden_cmds, "flags": flags, "values": values,
            "dirs": dirs, "files": files, "free": free, "short": list(short), "hidden_options": hidden_opts}


def wrap(words, indent, width=78):
    """The words in single quotes, broken into lines of at most width."""
    lines, line = [], ""
    for w in words:
        if line and len(indent) + len(line) + 1 + len(w) > width:
            lines.append(line)
            line = w
        else:
            line = f"{line} {w}" if line else w
    lines.append(line)
    return "'" + ("\n" + indent).join(lines) + "'"


def render(model, cmd, origin, names):
    fn = "_mediapres_" + re.sub(r"[^A-Za-z0-9]", "_", cmd)
    cmdwords = [n for c in model["commands"] for n in c["names"]]
    opts = model["flags"] + [f"{o}=" for o in [*model["values"], *model["dirs"], *model["files"], *model["free"]]] \
        + model["short"]
    arity = "\n".join(f"        {'|'.join(c['names'])}) kind={c['kind']} max={c['max']} ;;" for c in model["commands"])
    vcases = [f"                {o})\n                    mapfile -t COMPREPLY < <(compgen -W '{' '.join(v)}' -- "
              "\"$cur\")\n                    ;;" for o, v in model["values"].items()]
    if model["dirs"]:
        vcases.append(f"                {'|'.join(model['dirs'])})\n                    _filedir -d\n                    ;;")
    if model["files"]:
        vcases.append(f"                {'|'.join(model['files'])})\n                    _filedir\n                    ;;")
    paras = [
        (f"The command is the first word ({len(model['commands'])} commands, {len(cmdwords)} names with the "
         "aliases). Its options go between it and the first argument, `--` ends them; after that every word is "
         "an argument, completed as a host file, as many as the command takes (help: a command; version: "
         "none). A value only follows '=' (--depth=max), and every flag takes --x and --no-x."),
        f"Offered, not in `cp2 help` (Manual-cp2.md lists them): {' '.join(model['short'])}",
        "Not offered: what `cp2 help` only lists with --debug (" + " ".join(model["hidden_commands"]) + " "
        + " ".join(f"--{o} --no-{o}" for o in model["hidden_options"]) + "); a value for "
        + " ".join(f"{o}=" for o in model["free"]) + " (DiskArc option keys); what lies inside an archive.",
    ]
    head = [f"# bash completion for {cmd}".ljust(64) + "-*- shell-script -*-", "# shellcheck shell=bash", "#",
            f"# GENERATED by scripts/completions/gen.py from {origin}.",
            "# Do not edit: change the generator, then run `scripts/completions/gen.py write`."]
    for para in paras:
        head += ["#"] + textwrap.wrap(para, 78, initial_indent="# ", subsequent_indent="# ",
                                      break_on_hyphens=False, break_long_words=False)
    nl = "\n"
    return nl.join(head) + f"""

{fn}()
{{
    local cur prev words cword split
    _init_completion -s -n : || return

    local cmds={wrap(cmdwords, " " * 15)}
    if ((cword == 1)); then
        mapfile -t COMPREPLY < <(compgen -W "$cmds" -- "$cur")
        return
    fi

    # what the command's arguments are, and at most how many (-1: no limit)
    local kind max
    case ${{words[1]}} in
{arity}
        *) return ;;
    esac

    # the options run from the second word to the first argument or `--`
    local i nargs=0 inopts=1
    for ((i = 2; i < cword; i++)); do
        if ((inopts)) && [[ ${{words[i]}} == -* ]]; then
            [[ ${{words[i]}} == -- ]] && inopts=0
            continue
        fi
        inopts=0
        ((nargs++))
    done

    if ((inopts)); then
        # a value only follows '='
        if $split; then
            case $prev in
{nl.join(vcases)}
            esac
            return
        fi
        if [[ $cur == -* ]]; then
            local opts={wrap(opts, " " * 23)}
            mapfile -t COMPREPLY < <(compgen -W "$opts" -- "$cur")
            [[ ${{COMPREPLY-}} == *= ]] && compopt -o nospace
            return
        fi
    fi
    # an argument that looks like --x=y: nothing (the shell completes after '=')
    $split && return

    ((max >= 0 && nargs >= max)) && return
    if [[ $kind == command ]]; then
        mapfile -t COMPREPLY < <(compgen -W "$cmds" -- "$cur")
        return
    fi
    _filedir
    __ltrim_colon_completions "$cur"
}} &&
    complete -F {fn} {" ".join(names)}

# ex: filetype=sh
"""

#!/bin/bash
#
# lint.sh -- every offline lint rule of this repository, in one place.
#
#   scripts/lint.sh          CI (check-repo.yml): every tool must be installed;
#                            a missing one fails the run (not measured != clean)
#   scripts/lint.sh --hook   pre-commit: a tool that is not installed here is
#                            named and skipped -- CI still runs it
#
# Every rule was measured clean before it was switched on and seen red on a
# planted defect (2026-10-13). A finding fails the run; nothing here only warns.
#
#   whitespace      text files: no trailing blanks, no CR, a final newline
#                   (.editorconfig tells editors the same)
#   shell scripts   shellcheck on every *.sh AND every file with a shell shebang --
#                   the postinst scripts, the git hook and the mpf wrapper
#                   template had never been linted (-S warning)
#   xmllint         every OBS _service and *.xml is well-formed (a `--` inside
#                   an XML comment once broke a _service on OBS)
#   desktop-file-validate   every .desktop file, errors and warnings
#   yamllint        workflows, .packit.yaml (rules: .yamllint)
#   actionlint      workflows: expressions, contexts, needs/outputs references,
#                   and shellcheck on every `run:` block (style level -- found 9
#                   on 2026-10-13, all fixed or disabled with a reason)
#   workflow perms  every job calling a workflow of this repo grants the token
#                   permissions that workflow's jobs ask for (workflow-perms.py;
#                   actionlint does not check it, and GitHub then refuses the
#                   whole calling workflow at startup)
#   macOS re-runs   every workflow with a macOS job is in rerun-unacquired.yml's
#                   list (rerun-unacquired.py check): one left out stays red each
#                   time GitHub has no arm64 runner for it
#   pushes to main  every workflow that pushes to main calls check-repo.yml on
#                   main after the push (push-callers.py): its own push starts
#                   no workflow, so its commits would go unchecked
#   packit          .packit.yaml against Packit's own schema
#   rpmlint         the specs of both RPM lanes, errors and warnings; one
#                   declared exception list (NO_CHECK, below), checked both ways
#   groff           every tracked manpage and template, -ww (groff exits 0 on
#                   a warning, so any output is a finding)
#   Debian lane     opensuse/<tool>/{.dsc,debian.tar.gz,_service} are what
#                   gen-deb.sh generates from ubuntu/<tool>/debian/ right now
#   macOS lane      Formula/*.rb name the upstream sources their Fedora spec
#                   names (brew-sync.py --check), their PyPI resources are in
#                   the form brew-pypi.py writes (--check), and a patch after
#                   __END__ is a Fedora patch of the same package, byte for byte
#   CHANGELOG.md    every recipe has a line that added it, and nothing the log
#                   still ships has lost its recipe (changelog-check.py)
#   DIC helpers     EccEdc, DVDAuth and unscrambler pinned to the same commits in
#                   both specs and debian/rules (dic-helpers.sh check)
#   mpf wrappers    both specs' wrapper heredoc is the Debian template
#                   ubuntu/mpf/debian/mpf-wrapper.in (mpf-wrapper-sync.py check)
#   mpf pins        the sha256 of MPF's six zips is the same in both specs and
#                   debian/rules (mpf-pins.py check)
#   protectionscan pins  the helper pins the two Linux zips both specs ship, and
#                   every lane names that release (protectionscan-pins.py check)
#   ciderpress2 pins  the helper pins the Linux zip and the formula the macOS
#                   zip of the release every lane names (ciderpress2-pins.py check)
#   texts           every package named in each text of its lanes, every lane
#                   and formula in the README, every workflow in how-it-works
#                   (texts-check.py offline; the live half runs in check-repo.yml)
#   completions     the generated bash completions: three identical copies per
#                   command, at the revision the spec pins, installed by every
#                   recipe, and each answers its smoke lines in a real bash
#                   (completions/gen.py lint + smoke; whether they are still what
#                   the generator makes needs the source: check-repo.yml, and
#                   --hook for a commit that touches them)
#   Rust floor      every recipe that declares a Rust floor states its
#                   package's floor, and debian/control the versioned
#                   toolchains, as rust-targets.tsv derives them; where it
#                   names one, debian/rules puts it on PATH; each
#                   package's packit targets build exactly its copr rows
#                   (msrv-sync.sh --check)
#   generator copies  the build and manpage scripts the openSUSE and Debian
#                   lanes carry as copies are byte-identical to fedora/'s
#   decision tests  every scripts/test-*.py: the cases the checks above and the
#                   watchers' own checks must decide
#
# The last three were steps of check-repo.yml's check job alone until 2026-12-02,
# so a commit could pass this hook and go red on GitHub.
set -uo pipefail

ROOT=$(git rev-parse --show-toplevel) || exit 2
cd "$ROOT" || exit 2
HOOK=0
[ "${1:-}" = --hook ] && HOOK=1

rc=0
skipped=""
bad() { echo "lint: $*" >&2; rc=1; }
ok() { echo "lint: ok   $*"; }
have() {
    command -v "$1" >/dev/null 2>&1 && return 0
    if [ "$HOOK" = 1 ]; then skipped="$skipped $1"; else bad "$1 is not installed -- not measured is not clean"; fi
    return 1
}

# git grep: 0 = found (a finding), 1 = nothing found (clean), else = it failed.
none() {
    local label=$1 out
    shift
    out=$(git grep "$@")
    case $? in
        0) bad "$label:"; printf '%s\n' "$out" >&2 ;;
        1) ok "$label" ;;
        *) bad "$label: git grep failed" ;;
    esac
}

# --- whitespace -------------------------------------------------------------
none "no trailing whitespace" -I -nE '[[:blank:]]+$'
none "no CR line endings" -I -l $'\r'
texts=$(git grep -I -l '') || { bad "could not list text files"; texts=""; }
[ -n "$texts" ] || bad "no text files found -- the check would pass on nothing"
missing=""
while IFS= read -r f; do
    [ -n "$f" ] && [ -n "$(tail -c1 "$f")" ] && missing="$missing $f"
done <<<"$texts"
if [ -n "$missing" ]; then bad "no newline at end of:$missing"; else ok "final newline ($(wc -l <<<"$texts") text files)"; fi

# --- shellcheck -------------------------------------------------------------
if have shellcheck; then
    shebang=$(git grep -I -n -E '^#!(/usr)?/bin/(env +)?(ba|da|k)?sh\b' -- ':!*.sh' | sed -n 's/:1:#!.*//p')
    # the completions carry `# shellcheck shell=bash` instead of a shebang; the
    # Debian copies are byte-identical to these (completions/gen.py lint)
    mapfile -t sh < <({ git ls-files '*.sh' '*.bash-completion'; printf '%s\n' "$shebang"; } | sed '/^$/d' | sort -u)
    if [ "${#sh[@]}" -lt 10 ]; then
        bad "shellcheck: only ${#sh[@]} scripts found -- the layout moved"
    elif shellcheck -S warning -f gcc "${sh[@]}"; then
        ok "shellcheck (${#sh[@]} scripts, $(wc -w <<<"$shebang") of them by shebang)"
    else
        bad "shellcheck found the above"
    fi
fi

# --- xmllint ----------------------------------------------------------------
if have xmllint; then
    mapfile -t xml < <(git ls-files '*_service' '*.xml')
    if [ "${#xml[@]}" -eq 0 ]; then bad "xmllint: no _service found -- the layout moved"
    elif xmllint --noout "${xml[@]}"; then ok "xmllint (${#xml[@]} files)"
    else bad "xmllint found the above"; fi
fi

# --- desktop files ----------------------------------------------------------
if have desktop-file-validate; then
    mapfile -t desk < <(git ls-files '*.desktop')
    # It exits 0 on warnings; hints ("can be extended with ...") are advice.
    out=$(desktop-file-validate "${desk[@]}" 2>&1)
    drc=$?
    if [ "${#desk[@]}" -eq 0 ]; then bad "desktop-file-validate: no .desktop found -- the layout moved"
    elif [ "$drc" -ne 0 ] || grep -qE ': (error|warning): ' <<<"$out"; then
        bad "desktop-file-validate:"; grep -E ': (error|warning): ' <<<"$out" >&2
    else ok "desktop-file-validate (${#desk[@]} files)"; fi
fi

# --- yamllint ---------------------------------------------------------------
if have yamllint; then
    mapfile -t yml < <(git ls-files '*.yml' '*.yaml' .yamllint)
    if yamllint -s -f parsable "${yml[@]}"; then ok "yamllint (${#yml[@]} files)"
    else bad "yamllint found the above"; fi
fi

# --- actionlint -------------------------------------------------------------
# actionlint (1.7.12, process.go: cmdExecution.run) writes each run: script
# into the stdin pipe of shellcheck BEFORE it starts it. Linux gives a new pipe
# 64 KiB, but only 8 KiB once all pipes of the user together pass
# /proc/sys/fs/pipe-user-pages-soft, and several of our run: blocks are longer
# than 8 KiB. actionlint then waits for a reader that it never starts, without a
# word (measured 2026-12-16: container builds running as the same user pushed
# the user over the limit; a goroutine dump showed the blocked write, holding
# extra pipes open reproduced it, releasing them cured it). The timeout turns
# that hang into a failure that names the cause; it normally takes under a
# second.
if have actionlint; then
    timeout 120 actionlint -oneline; al_rc=$?
    if [ "$al_rc" = 0 ]; then ok "actionlint ($(git ls-files '.github/workflows/*.yml' | wc -l) workflows)"
    elif [ "$al_rc" = 124 ]; then
        pipe=$(python3 -I -c 'import fcntl, os; r, w = os.pipe(); print(fcntl.fcntl(w, 1032))' 2>/dev/null) || pipe=unknown
        if [ "$pipe" = 65536 ]; then
            bad "actionlint hung for 120 s, and a new pipe here still gets 64 KiB: cause unknown"
        else
            bad "actionlint hung for 120 s: a new pipe here gets $pipe bytes, not 64 KiB, so this user's pipes are over /proc/sys/fs/pipe-user-pages-soft (see the comment above this check). Run the lint again once fewer pipes are open."
        fi
    else bad "actionlint found the above"; fi
fi

# --- workflow permissions ----------------------------------------------------
# A called workflow gets at most what its calling job grants; a job in it that
# asks for more stops the WHOLE calling workflow at startup -- a watcher that
# never starts watches nothing. actionlint passes it (measured 2026-12-01).
if have python3; then
    if out=$(python3 scripts/workflow-perms.py 2>&1); then ok "$out"
    else bad "workflow permissions:"; printf '%s\n' "$out" >&2; fi
fi

# --- macOS re-runs ------------------------------------------------------------
# GitHub cancels a macOS arm64 job it finds no runner for; rerun-unacquired.yml
# re-runs it, but only for the workflows it lists.
if have python3; then
    if out=$(python3 scripts/rerun-unacquired.py check 2>&1); then ok "$out"
    else bad "macOS re-runs:"; printf '%s\n' "$out" >&2; fi
fi

# --- pushes to main -------------------------------------------------------------
# A watcher's push starts no workflow; each one calls check-repo.yml itself.
if have python3; then
    if out=$(python3 scripts/push-callers.py 2>&1); then ok "$out"
    else bad "pushes to main:"; printf '%s\n' "$out" >&2; fi
fi

# --- packit -----------------------------------------------------------------
if have packit; then
    # Its log is long and full of harmless dist-git warnings; shown only on failure.
    if out=$(packit validate . 2>&1); then ok "packit validate (.packit.yaml)"
    else bad "packit validate:"; printf '%s\n' "$out" | tail -20 >&2; fi
fi

# --- rpmlint ----------------------------------------------------------------
# 2026-10-13: 59 warnings, 0 errors. 45 were macros in comments and %changelog
# text -- rpm expands those too, and the changelogs really did render wrong
# (%license became the license string). Escaped as %%, now 0. The other 14 are
# no-%check-section: these packages repackage upstream binaries and nothing
# runs them at build time yet (dreamdump shows the shape: a selftest in
# %check). They are DECLARED here instead of filtered blindly, and the list is
# checked both ways -- a spec that gains a %check must leave it, and a new spec
# without one is red.
NO_CHECK="aaru aaru5 discimagecreator mpf redumper redumper-dx redumper-mpf redumper-rgui"
if have rpmlint; then
    mapfile -t specs < <(git ls-files 'fedora/*.spec' 'opensuse/*.spec')
    out=$(rpmlint "${specs[@]}" 2>&1)
    findings=$(grep -E ': [EW]: ' <<<"$out" | grep -v ': W: no-%check-section$')
    if [ "${#specs[@]}" -eq 0 ]; then bad "rpmlint: no spec found -- the layout moved"
    elif ! grep -qE "${#specs[@]} specfiles checked" <<<"$out"; then
        bad "rpmlint did not report checking ${#specs[@]} specs:"; tail -5 <<<"$out" >&2
    elif [ -n "$findings" ]; then bad "rpmlint:"; printf '%s\n' "$findings" >&2
    else ok "rpmlint (${#specs[@]} specs)"; fi
    for s in "${specs[@]}"; do
        n=$(basename "$s" .spec)
        case " $NO_CHECK " in *" $n "*) listed=1 ;; *) listed=0 ;; esac
        if grep -q '^%check' "$s"; then
            [ "$listed" = 0 ] || bad "$s has a %check now -- remove $n from NO_CHECK in scripts/lint.sh"
        else
            [ "$listed" = 1 ] || bad "$s has no %check section and $n is not in NO_CHECK"
        fi
    done
fi

# --- groff ------------------------------------------------------------------
if have groff; then
    mapfile -t man < <(git ls-files '*.[1-8]' '*.[1-8].in')
    warn=""
    for m in "${man[@]}"; do
        w=$(LC_ALL=C groff -ww -z -man "$m" 2>&1) || w="${w:-groff failed}"
        [ -z "$w" ] || warn="$warn$m: $w"$'\n'
    done
    if [ "${#man[@]}" -eq 0 ]; then bad "groff: no manpage found -- the layout moved"
    elif [ -n "$warn" ]; then bad "groff:"; printf '%s' "$warn" >&2
    else ok "groff -ww (${#man[@]} manpages)"; fi
fi

# --- Debian lane ------------------------------------------------------------
# The watchers regenerate these files on a bump; a hand edit to a recipe has
# nobody to do it, and OBS then builds the old blob, green. Until 2026-10-13 only
# status.sh and test-deb.sh looked, and both are run by hand.
if have dpkg-parsechangelog && have rpmspec; then
    if out=$(bash scripts/obs/gen-deb.sh --check 2>&1); then ok "Debian lane: generated files match their recipes"
    else bad "Debian lane:"; printf '%s\n' "$out" >&2; fi
fi

# --- macOS lane ---------------------------------------------------------------
# Formula/ names the same upstream sources as the Fedora specs. The watchers
# rewrite both in one commit; a hand edit to a spec would leave the formula
# behind, and nothing on the Mac side would ever say so.
if have python3; then
    if out=$(python3 scripts/brew-sync.py --check 2>&1); then ok "macOS lane: formulae name the sources their specs name"
    else bad "macOS lane:"; printf '%s\n' "$out" >&2; fi
    # The resources brew-pypi.py moves every hour: a hand edit it would not
    # have written stops the next run, so it is refused here first.
    if out=$(python3 scripts/brew-pypi.py --check 2>&1); then ok "macOS lane: PyPI resources in the form brew-pypi.py writes"
    else bad "macOS lane:"; printf '%s\n' "$out" >&2; fi
fi
# A formula carries its patch after __END__ (patch :DATA): a third copy of the
# fix next to fedora/ and debian/patches/, which drifts the same way.
if have cmp; then
    n=0 differ=""
    for f in Formula/*.rb; do
        grep -qx '__END__' "$f" || continue
        n=$((n + 1)) same=""
        for p in fedora/"$(basename "$f" .rb)"/*.patch; do
            [ -e "$p" ] && cmp -s "$p" <(sed '1,/^__END__$/d' "$f") && same=1
        done
        [ -n "$same" ] || differ="$differ $f"
    done
    if [ "$n" -eq 0 ]; then bad "formula patches: no formula with __END__ -- the layout moved"
    elif [ -n "$differ" ]; then bad "formula patch after __END__ is no fedora/<formula>/*.patch byte for byte:$differ"
    else ok "formula patches identical to fedora/ ($n formulae)"; fi
fi

# --- DIC helpers --------------------------------------------------------------
# Each helper's commit is written in three recipes. One that differs builds a
# lane from another commit -- or, in debian/rules, unpacks a directory the .dsc
# never delivered, and OBS goes red only after the push.
if out=$(bash scripts/dic-helpers.sh check 2>&1); then ok "$out"
else bad "DIC helpers:"; printf '%s\n' "$out" >&2; fi

# --- mpf wrappers -------------------------------------------------------------
# One launcher script, three copies: the Debian template and a heredoc in each
# spec. A fix made in one copy alone ships to one lane, and every lane still
# builds green.
if have python3; then
    if out=$(python3 scripts/mpf-wrapper-sync.py check 2>&1); then ok "$out"
    else bad "mpf wrappers:"; printf '%s\n' "$out" >&2; fi
fi

# --- mpf pins -----------------------------------------------------------------
# Each build checks MPF's zips against a sha256 written into three recipes. A
# hand edit to one of them makes that lane alone fail every build, or pass
# zips the other two refuse.
if have python3; then
    if out=$(python3 scripts/mpf-pins.py check 2>&1); then ok "$out"
    else bad "mpf pins:"; printf '%s\n' "$out" >&2; fi
fi

# --- protectionscan pins --------------------------------------------------------
# Same failure, other package: the zips are pinned in protectionscan-build.sh by
# a name built from psver and psnet. A spec bumped without new pins fails every
# build at `verify`; this says so before the push.
if have python3; then
    if out=$(python3 scripts/protectionscan-pins.py check 2>&1); then ok "$out"
    else bad "protectionscan pins:"; printf '%s\n' "$out" >&2; fi
fi

# --- ciderpress2 pins -----------------------------------------------------------
# The same, for cp2_<cp2ver>_linux-x64_sc.zip in ciderpress2-build.sh, and the
# osx-x64 zip in the formula, whose sha256 the watcher compares with upstream's
# every hour (ciderpress2-pins.py current).
if have python3; then
    if out=$(python3 scripts/ciderpress2-pins.py check 2>&1); then ok "$out"
    else bad "ciderpress2 pins:"; printf '%s\n' "$out" >&2; fi
fi

# --- CHANGELOG.md -------------------------------------------------------------
# The log says which package reached which distribution when. No watcher adds or
# drops a package; a person does, and the log is the step a person forgets.
if have python3; then
    if out=$(python3 scripts/changelog-check.py 2>&1); then ok "$out"
    else bad "CHANGELOG.md:"; printf '%s\n' "$out" >&2; fi
fi

# --- the texts a reader sees ----------------------------------------------------
# A new package reaches the recipes; the README, how-it-works, the lane READMEs
# and the live descriptions only if someone remembers. This asks instead.
if have python3; then
    if out=$(python3 scripts/texts-check.py offline 2>&1); then ok "$out"
    else bad "texts:"; printf '%s\n' "$out" >&2; fi
fi
# --- bash completions ---------------------------------------------------------
# Generated from each upstream source at the revision its spec pins, in three
# copies per command. A copy edited by hand, a spec bumped without regenerating,
# or a recipe that never installs the file would all build green.
if have python3; then
    if out=$(python3 scripts/completions/gen.py lint 2>&1); then ok "$out"
    else bad "completions:"; printf '%s\n' "$out" >&2; fi
    if [ -f /usr/share/bash-completion/bash_completion ]; then
        if out=$(python3 scripts/completions/gen.py smoke 2>&1); then ok "$out"
        else bad "completions smoke:"; printf '%s\n' "$out" >&2; fi
    elif [ "$HOOK" = 1 ]; then skipped="$skipped bash-completion"
    else bad "bash-completion is not installed -- not measured is not clean"; fi
fi

# check-repo.yml regenerates every completion from the source its spec pins, on
# every push (network, about 30 s). The hook does it only for a commit that
# touches the generator or a completion: a generator change that was never
# written out, or the same hand edit to all three copies, is what the offline
# lint above cannot see.
if [ "$HOOK" = 1 ] && have python3; then
    touched=$(git diff --cached --name-only -- scripts/completions/ '*.bash-completion' 'ubuntu/*/debian/completions/*')
    if [ -n "$touched" ]; then
        if out=$(python3 scripts/completions/gen.py check 2>&1); then ok "$out"
        else bad "completions against the generator:"; printf '%s\n' "$out" >&2; fi
    fi
fi

# --- Rust floor ---------------------------------------------------------------
# Each Rust package's floor is a literal in its recipes (rpm and debian/control
# cannot read rust-targets.tsv), and its debian/control names the versioned
# toolchains (rustc-X.Y) it builds with; msrv-sync.sh writes both and --check
# compares. A versioned toolchain sits off PATH in /usr/lib/rust-X.Y/bin, so
# --check also runs that package's debian/rules through make to see that it puts
# the installed one first, and holds each package's packit targets: to its copr
# cells (exit 4). The first line of its output names every package's floor.
if out=$(bash scripts/msrv-sync.sh --check 2>&1); then ok "Rust floor: $(head -n1 <<<"$out")"
else bad "Rust floor:"; printf '%s\n' "$out" >&2; fi

# --- generator copies ---------------------------------------------------------
# A build or manpage script the openSUSE and Debian lanes carry as a COPY (they
# cannot fetch it by URL) has to stay byte-identical to the Fedora one, or one
# lane quietly runs an older guard. Only the scripts: the manpage templates
# (*.1.in) differ on purpose (Debian installs to /usr/lib, uses a symlink, keeps
# the license under /usr/share/doc). A Fedora patch whose Debian copy sits in
# debian/patches/ under the same name is held to the same rule: two copies of a
# fix drift apart the same way.
if have cmp; then
    n=0 differ=""
    for f in fedora/*/*-build.sh fedora/*/*-manpage.sh fedora/*/*.patch; do
        [ -e "$f" ] || continue
        pkg=$(basename "$(dirname "$f")") name=$(basename "$f")
        for c in "opensuse/$pkg/$name" "ubuntu/$pkg/debian/$name" "ubuntu/$pkg/debian/patches/$name"; do
            [ -e "$c" ] || continue
            n=$((n + 1))
            cmp -s "$f" "$c" || differ="$differ $c"
        done
    done
    if [ "$n" -eq 0 ]; then bad "generator copies: compared nothing -- the layout moved"
    elif [ -n "$differ" ]; then bad "generator copies differ from their fedora/ original:$differ"
    else ok "generator copies identical to fedora/ ($n copies)"; fi
fi

# debian/rules travels in debian.tar.gz WITH its mode -- the reason it travels as
# a tarball at all (gen-deb.sh's header): a 0644 rules is a malformed source
# package that builds only because older dpkg-source chmods it. Two of nine had
# lost the bit in a rename (4634b0c, 2026-07-17) and nothing said so for three
# months. Read from the index: that is the mode the blob and every clone get.
mapfile -t rules < <(git ls-files -s 'ubuntu/*/debian/rules')
recipes=$(git ls-files 'ubuntu/*/debian/control' | wc -l)
notx=$(printf '%s\n' "${rules[@]}" | awk '$1 != "100755" {print $4}')
if [ "${#rules[@]}" -eq 0 ]; then bad "debian/rules: none found -- the layout moved"
elif [ "${#rules[@]}" -ne "$recipes" ]; then bad "debian/rules: ${#rules[@]} found for $recipes recipes"
elif [ -n "$notx" ]; then bad "debian/rules not executable in git (chmod +x, then regenerate the blob):"; printf '%s\n' "$notx" >&2
else ok "debian/rules executable (${#rules[@]} recipes)"; fi

# --- decision tests -------------------------------------------------------------
# Every scripts/test-*.py: the cases the checks above, and the watchers' own
# checks, must decide. Found, not listed: a new test runs here without an edit to
# this file. Some of them read the real tree, and one that still counted 47
# entries in CHANGELOG.md let a commit with two new formulae pass this hook and
# go red on GitHub (2026-12-01).
#
# Several build throwaway git repositories. git exports GIT_INDEX_FILE to the
# hook, an absolute path for `commit -a` and `commit <path>`, and a test's
# `git add` then wrote its throwaway files into the commit being made: the
# commit died on "invalid object ... for 'docs/how-it-works.md'" (measured
# 2026-12-02). So the tests run without git's repository variables, as
# githooks(5) advises.
if have python3; then
    have dash # test-mpf-wrapper.py runs the wrapper in dash (Debian's /bin/sh) only if it is there
    have jq   # test-upstream-archived.py: upstream-archived.sh reads the answers with jq
    mapfile -t tests < <(git ls-files 'scripts/test-*.py')
    gitvars=$(git rev-parse --local-env-vars)
    failed=""
    for t in "${tests[@]}"; do
        # shellcheck disable=SC2086 # one variable name per word
        if ! out=$(unset $gitvars; python3 "$t" 2>&1); then
            failed="$failed $t"
            printf '%s\n' "$out" | grep -v '^ok' >&2
        fi
    done
    if [ "${#tests[@]}" -lt 10 ]; then bad "decision tests: only ${#tests[@]} found -- the layout moved"
    elif [ -n "$failed" ]; then bad "decision tests failed:$failed"
    else ok "decision tests (${#tests[@]} scripts)"; fi
fi

if [ -n "$skipped" ]; then
    echo "lint: NOT RUN here (not installed):$skipped -- CI runs them" >&2
fi
exit $rc

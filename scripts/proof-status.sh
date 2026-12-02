#!/usr/bin/env bash
#
# proof-status.sh — turn "I proved drive access works here" from a sentence into
# a machine-checked fact. Companion to status.sh, same spirit: it does not just
# state that something is proven, it names when the proof went SILENTLY stale.
#
# A drive-access proof (groupless, sudoless dumping) hangs on recipe fragments:
#   * node access (uaccess ACL)     -> the udev *.rules file + the %post/postinst
#                                       that reloads & re-triggers udev
#   * vendor SCSI (cap_sys_rawio)    -> Fedora  %caps() directive
#                                       Debian  setcap in postinst
#                                       openSUSE permissions-framework profile
#                                       (a here-doc in %install + %set_permissions)
#
# proof-ledger.tsv records, per proof, a fingerprint of exactly those fragments.
# This script recomputes it from the live tree and shouts if it moved. It is keyed
# on the MECHANISM, never the version: a redumper b731->b732 bump leaves the cap
# and udev fragments untouched, so the proof correctly still holds; touching the
# scriptlet moves the hash and voids it.
#
# Two independent checks:
#   1. DRIFT      — a ledgered proof whose fragments changed since it was recorded.
#   2. COVERAGE   — a mechanism fragment in the tree that NO proof entry references.
#                   This is the completeness half: you cannot add a %caps() or a
#                   *.rules file and leave it silently unproven.
#
# Three evidence states, and nothing else:
#   not-yet                        open obligation. Never proven. Not drift-checked.
#   log:<path>                     proven by a real red+green run; <path> must exist.
#   blocked:<version>:<path>       red is proven (the mechanism is delivered and
#                                  load-bearing), green is blocked BY UPSTREAM at
#                                  exactly <version>. Passes through: not counted as
#                                  open, not counted as proven. The moment the tool's
#                                  Version differs from <version> the entry FAILS
#                                  loudly -- upstream moved, the blockade must be
#                                  re-judged. That auto-recheck is the whole point:
#                                  a plain 'proven' would sit green forever and
#                                  nobody would ever measure it again.
#
# Both log: and blocked: MUST point at a file that exists. Until 2026-07-17 this
# field was never opened -- any string that was not 'not-yet' counted as a proof.
# Measured: a row pointing at log:proofs/DOES-NOT-EXIST.log reported "bewiesen &
# frisch" and the script exited 0. It verified the recipe it HASHES and not the
# proof it CLAIMS.
#
# Usage:
#   scripts/proof-status.sh            verify (drift + coverage); exit 1 on any problem
#   scripts/proof-status.sh --refresh  recompute mech_hash for every entry and rewrite
#                                      the ledger. Run this ONLY right after you have
#                                      RE-MEASURED and want to record the new mechanism
#                                      state (also update date + evidence by hand).
#
# Runs fully offline -- it only reads files in the repo. Safe in the sandbox.
set -uo pipefail

REPO=$(cd "$(dirname "$0")/.." && pwd)
LEDGER="$REPO/scripts/proof-ledger.tsv"

# Guard: if REPO misresolves (e.g. this file gets sourced instead of run), the
# coverage find below would sweep the whole filesystem. Refuse unless the ledger
# is actually here.
[ -f "$LEDGER" ] || { echo "proof-status.sh: ledger not found at $LEDGER -- run it, do not source it." >&2; exit 2; }

hr()   { printf '\n\033[1m== %s\033[0m\n' "$1"; }
red()  { printf '\033[31m%s\033[0m\n' "$1"; }
grn()  { printf '\033[32m%s\033[0m\n' "$1"; }
ylw()  { printf '\033[33m%s\033[0m\n' "$1"; }

# --- Slice a .spec down to just the fragments that DELIVER a drive-access
# mechanism, so a version/changelog bump does not move the hash. Captured:
#   * real %caps() directives          (Fedora vendor cap) -- not %%caps, not comments
#   * permissions-framework profile     (openSUSE) -- the here-doc that writes
#     .../permissions.d/<tool> with `+capabilities`, plus %set_permissions /
#     %verify_permissions. Bare `cap_sys_rawio` is NOT a keyword (it appears in
#     prose); `+capabilities` is the profile syntax and does not.
#   * %post / %postun scriptlet bodies  (udev reload+trigger; openSUSE set_permissions)
mech_slice_spec() {
    local spec="$1" slice
    slice=$(awk '
      # %description AND %changelog are free prose that NAME the mechanism ("...the
      # permissions.d profile...", "- cap_sys_rawio granted through..."). Exclude
      # both, or (a) a doc reword and (b) EVERY version bump (which appends a
      # changelog entry) would flag drift -- the tool would cry wolf and, worse,
      # re-introduce the version coupling this whole design avoids.
      /^%(description|changelog)/                                     { prose=1; cap=0; next }
      /^%(post|postun)([[:space:]]|$)/                                { cap=1; prose=0; print; next }
      /^%[A-Za-z]/                                                    { cap=0; prose=0 }
      !prose && /%caps\(/ && $0 !~ /%%caps/ && $0 !~ /^[[:space:]]*#/ { print; next }
      !prose && /permissions\.d|\+capabilities|%set_permissions|%verify_permissions/ \
                                       && $0 !~ /^[[:space:]]*#/       { print; next }
      cap                                                            { print }
    ' "$spec")

    # --- The slice above is RAW spec text, and that was a hole (found 2026-07-17).
    # The cap directives are written through macros:
    #     redumper729:  %caps(cap_sys_rawio=ep) %{_bindir}/redumper%{rdbuild}
    #     redumper732:  %caps(cap_sys_rawio=ep) %{_bindir}/redumper%{rdbuild}
    # Byte-identical. What tells them apart is `%global rdbuild 729` vs `732`, and
    # that line lived OUTSIDE the slice -- so aaru/aaru5 and redumper729/redumper732
    # carried the same fingerprint, and editing `%global rdbuild` would have moved
    # the capability onto a different binary without the ledger ever noticing.
    # Same macro blind spot that once made a grep for `Requires: redumper%{rdpin}`
    # come up empty; fixed there with rpmspec -P, missed here.
    #
    # Fix: also hash the %global/%define lines the slice ACTUALLY references, to a
    # fixed point (a definition may reference further macros). Deliberately NOT all
    # %global lines: discimagecreator carries `%global commit <sha>`, which moves on
    # every upstream snapshot and is untouched by the mechanism -- hashing it would
    # cry wolf on every bump, the exact coupling this design exists to avoid.
    # Macros with no %global in the spec (%{_bindir}, %{name}, ...) resolve to
    # nothing and are skipped, which is why a version bump still does not drift.
    local defs="" seen=" " work="$slice" names newdefs n line
    for _ in 1 2 3 4 5; do        # bounded; our specs nest one level at most
        names=$(printf '%s\n' "$work" | grep -oE '%\{\??[A-Za-z_][A-Za-z0-9_]*\}|%[A-Za-z_][A-Za-z0-9_]*' \
                | tr -d '%{}?' | sort -u)
        newdefs=""
        for n in $names; do
            case "$seen" in *" $n "*) continue ;; esac
            seen="$seen$n "
            line=$(awk -v n="$n" '($1=="%global"||$1=="%define") && $2==n {print; exit}' "$spec")
            [ -n "$line" ] && { defs="$defs$line"$'\n'; newdefs="$newdefs$line"$'\n'; }
        done
        [ -z "$newdefs" ] && break
        work="$newdefs"
    done
    # sorted -> stable regardless of discovery order
    [ -n "$defs" ] && printf '%s' "$defs" | sort
    printf '%s\n' "$slice"
}

# --- Slice a Homebrew formula (macOS). Nothing in it GRANTS drive access: macOS
# lets a plain user reach an optical drive through IOKit (SCSITask), without
# root, a capability or a group. What the formula does decide is WHICH program
# reaches the drive and how it is started -- `def install` unpacks or builds it
# and writes the launcher -- so that method is the slice. Its comments and blank
# lines are left out, so rewording one does not cry wolf; url, sha256 and version
# sit outside it, so a version bump does not either (the same keying as above).
# No `def install` -> nothing printed, and mech_hash refuses (below).
mech_slice_formula() {
    awk '
      /^  def install$/                      { on=1 }
      on && $0 !~ /^[[:space:]]*(#|$)/       { print }
      on && /^  end$/                        { exit }
    ' "$1"
}

# --- Slice a Homebrew cask (macOS). A cask builds nothing and grants nothing
# either: it puts upstream's own app in place. What it decides is which program
# lands where and how it is started -- the artifact stanzas (app, binary, ...),
# the arch mapping, depends_on, any preflight/postflight block. So the slice is
# the whole cask MINUS what a version bump moves or what only describes it:
# comments, blank lines, version, sha256 and url (each with its continuation
# lines), name, desc, homepage and the caveats text. Exclusion, not a list of
# stanzas, so a stanza added later counts until someone decides it may not.
# No artifact stanza -> nothing to prove, and mech_hash refuses (below).
mech_slice_cask() {
    awk '
      heredoc { if ($0 ~ "^[[:space:]]*" tag "[[:space:]]*$") heredoc = 0; next }
      cont    { if ($0 !~ /,[[:space:]]*$/) cont = 0; next }
      /^[[:space:]]*(#|$)/                                        { next }
      /^  caveats[[:space:]]+<<[~-]?[A-Z_]+[[:space:]]*$/          { tag = $NF; sub(/^<<[~-]?/, "", tag)
                                                                     heredoc = 1; next }
      /^  (version|sha256|url|name|desc|homepage)[[:space:]]/     { if ($0 ~ /,[[:space:]]*$/) cont = 1; next }
                                                                   { print }
    ' "$1"
}

# --- Fingerprint one entry: concatenate its fragment sources (spec, formula,
# cask -> sliced, everything else -> whole) in listed order, sha256.
# A file that is gone, or a formula without `def install`, prints MISSING:<file>
# and returns 1 -- no fingerprint. Until 2026-12-02 the missing file's NAME was
# hashed instead: verify then said "DRIFT" (red, but naming the wrong cause; the
# "Mechanismus-Datei fehlt" branch could never fire), and --refresh stamped that
# hash into the ledger, after which the row read "bewiesen & frisch" for a file
# that did not exist (measured in a throwaway copy). The check comes first and the
# hashing is unchanged, so every recorded fingerprint stays byte-identical.
mech_hash() {   # $1 = comma-separated repo-relative files
    local files="$1" f abs
    IFS=',' read -ra arr <<< "$files"
    for f in "${arr[@]}"; do
        abs="$REPO/$f"
        [ -f "$abs" ] || { printf 'MISSING:%s\n' "$f"; return 1; }
        case "$f" in
            Formula/*.rb) [ -n "$(mech_slice_formula "$abs")" ] \
                              || { printf 'MISSING:%s (no def install)\n' "$f"; return 1; } ;;
            Casks/*.rb)   grep -qE '^  (app|binary|pkg|installer|artifact|suite)[[:space:]]' <<< "$(mech_slice_cask "$abs")" \
                              || { printf 'MISSING:%s (no artifact stanza)\n' "$f"; return 1; } ;;
        esac
    done
    {
        for f in "${arr[@]}"; do
            abs="$REPO/$f"
            case "$f" in
                *.spec)       mech_slice_spec "$abs" ;;
                Formula/*.rb) mech_slice_formula "$abs" ;;
                Casks/*.rb)   mech_slice_cask "$abs" ;;
                *)            cat "$abs" ;;
            esac
        done
    } | sha256sum | cut -c1-16
}

# Read data rows (skip comments, blank, and the header line).
data_rows() { grep -v -e '^#' -e '^[[:space:]]*$' -e '^tool|lane|' "$LEDGER"; }

# ---------------------------------------------------------------- refresh mode
if [ "${1:-}" = "--refresh" ]; then
    tmp="$LEDGER.tmp"
    : > "$tmp"
    while IFS= read -r line; do
        case "$line" in
            '#'*|''|'tool|lane|'*) printf '%s\n' "$line" >> "$tmp"; continue ;;
        esac
        IFS='|' read -r tool lane arch prop date oldhash ev files <<< "$line"
        # Only compute for a freshly-proven row (mech_hash=AUTO). Leave not-yet
        # rows ('-') and already-recorded proofs untouched -- we do NOT silently
        # re-baseline a standing proof, that would hide the very drift we watch for.
        if [ "$oldhash" = "AUTO" ]; then
            if ! h=$(mech_hash "$files"); then
                rm -f "$tmp"
                red "  ✗ $tool/$lane/$arch/$prop — ${h#MISSING:} fehlt: nichts gestempelt, Ledger unverändert."
                exit 1
            fi
        else h="$oldhash"; fi
        printf '%s|%s|%s|%s|%s|%s|%s|%s\n' "$tool" "$lane" "$arch" "$prop" "$date" "$h" "$ev" "$files" >> "$tmp"
    done < "$LEDGER"
    mv "$tmp" "$LEDGER"
    grn "proof-ledger.tsv refreshed — mech_hash filled for AUTO (freshly proven) rows."
    exit 0
fi

# ---------------------------------------------------------------- verify mode
fail=0; proven=0; open=0; blocked=0

hr "Beweis-Ledger — offen vs. bewiesen, und Drift"
while IFS='|' read -r tool lane arch prop date hash ev files; do
    [ -n "${tool:-}" ] || continue
    tag="$tool/$lane/$arch/$prop"
    # not-yet: an OPEN obligation. Nothing to drift-check -- it was never proven.
    # Listed loudly so the backlog is visible, but it is NOT a failure.
    if [ "$ev" = "not-yet" ]; then
        ylw "  ☐ $tag — offen (im neuen System noch nicht bewiesen)"; open=$((open+1)); continue
    fi

    # Parse the evidence field. Unknown shape -> fail closed: a state we cannot
    # interpret must never silently pass as a proof.
    art=""; bver=""
    case "$ev" in
        log:*)     art=${ev#log:} ;;
        blocked:*) rest=${ev#blocked:}; bver=${rest%%:*}; art=${rest#*:}
                   if [ -z "$bver" ] || [ "$art" = "$rest" ]; then
                       red "  ✗ $tag — kaputtes blocked-Feld: '$ev' (erwartet blocked:<version>:<pfad>)"; fail=1; continue
                   fi ;;
        *)         red "  ✗ $tag — unbekannter evidence-Zustand: '$ev'"
                   red "      erlaubt: not-yet | log:<pfad> | blocked:<version>:<pfad>"; fail=1; continue ;;
    esac

    # The artifact must exist. This is the check whose absence let a phantom log
    # stand as a proof for two days.
    if [ ! -f "$REPO/$art" ]; then
        red "  ✗ $tag — Beleg-Artefakt fehlt: $art"; fail=1; continue
    fi

    # ...and it must carry the RED half. "green != proven" was doctrine and nothing
    # checked it: a green-only log passed exactly like a real A/B. A measurement
    # that could not have failed proves nothing -- twice over on 2026-07-17 a
    # control here reported success while doing nothing at all. So the ledger now
    # asks the artifact for the failure, not just for the success.
    # Both log conventions in proofs/ are accepted, because both are real:
    #     --- RED (A/B: cap stripped ...) ---     (long form, own section)
    #     RED (setcap -r): "not permitted" ...    (compact form, inline in --- A/B ---)
    # A blockade is NOT asked for a GREEN -- that is precisely what is blocked --
    # but it IS asked for its RED, or "red is proven" would be a bare assertion.
    if ! grep -qE '^(--- )?RED[[:space:]:(]' "$REPO/$art"; then
        red "  ✗ $tag — Beleg ohne RED-Hälfte: $art"
        red "      Ein Lauf, der nicht scheitern konnte, ist kein Beweis. Gegenversuch nachtragen oder auf not-yet setzen."
        fail=1; continue
    fi
    if [ -z "$bver" ]; then
        if ! grep -qE '^(--- )?GREEN[[:space:]:(]' "$REPO/$art"; then
            red "  ✗ $tag — Beleg ohne GREEN-Hälfte: $art"; fail=1; continue
        fi
        if ! grep -qE '^VERDICT:' "$REPO/$art"; then
            red "  ✗ $tag — Beleg ohne VERDICT-Zeile: $art"; fail=1; continue
        fi
    fi

    # A blockade is pinned to an exact upstream version. Any change -- up OR down --
    # voids it; we compare for INEQUALITY on purpose, so no version-sorting logic
    # (and no tilde/Epoch subtlety) can get this wrong. The version source is the
    # tool's Fedora spec: the debian lane's mech_files is a postinst, which carries
    # no version at all, so the row cannot answer this question by itself.
    if [ -n "$bver" ]; then
        vspec="$REPO/fedora/$tool/$tool.spec"
        if [ ! -f "$vspec" ]; then
            red "  ✗ $tag — blocked, aber die Versionsquelle fehlt: fedora/$tool/$tool.spec"; fail=1; continue
        fi
        # rpmspec, NOT an awk for '^Version:'. A spec may drive its version from a
        # macro -- aaru5 does since 2026-07-19, so that a bump touches one line
        # instead of two -- and then the raw line reads "%{aaruver}". This awk
        # compared that against 5.4.2 and reported every blocked aaru5 row as
        # "upstream has moved". Every other version reader in this repo (status.sh,
        # all eight get-current-version actions) already used rpmspec; this was the
        # last one that did not. A checker must read what rpm reads.
        if ! command -v rpmspec >/dev/null; then
            red "  ✗ $tag — rpmspec fehlt, die Blockade-Version ist nicht pruefbar"; fail=1; continue
        fi
        cur=$(rpmspec -q --queryformat '%{version}\n' "$vspec" 2>/dev/null | head -1)
        if [ -z "$cur" ]; then
            red "  ✗ $tag — blocked, aber rpmspec liest aus fedora/$tool/$tool.spec keine Version"; fail=1; continue
        fi
        if [ "$cur" != "$bver" ]; then
            red "  ✗ $tag — $tool steht auf $cur, blockiert war $bver: UPSTREAM HAT SICH BEWEGT."
            red "      Blockade neu bewerten — messen und auf log:<pfad> setzen, oder blocked: auf $cur nachziehen."
            fail=1; continue
        fi
    fi

    if ! live=$(mech_hash "$files"); then
        red "  ✗ $tag — Mechanismus-Datei fehlt: ${live#MISSING:}"; fail=1; continue
    fi
    if [ "$hash" = "AUTO" ]; then
        ylw "  ? $tag — als bewiesen markiert, aber mech_hash=AUTO -> --refresh"; fail=1; continue
    fi
    if [ "$live" != "$hash" ]; then
        red "  ✗ $tag — DRIFT: Rezept ($hash -> $live). Beweis veraltet, NEU MESSEN."
        fail=1; continue
    fi
    if [ -n "$bver" ]; then
        ylw "  ⊘ $tag — blockiert bei $tool $bver: Rot bewiesen, Grün fremdverschuldet ($art)"
        blocked=$((blocked+1))
    else
        grn "  ✓ $tag — bewiesen & frisch ($ev)"; proven=$((proven+1))
    fi
done < <(data_rows)

# ---------------------------------------------------------------- coverage
hr "Mechanismus-Abdeckung — kein Fragment ohne Beweis"
# Every proof's referenced files, flattened, for membership tests.
referenced=$(data_rows | cut -d'|' -f8 | tr ',' '\n' | sort -u)
is_ref() { printf '%s\n' "$referenced" | grep -qxF "$1"; }

# 1) every udev rule (node access) must be referenced
while IFS= read -r r; do
    rel=${r#$REPO/}
    is_ref "$rel" || { red "  ✗ udev-Regel ohne Beweis: $rel"; fail=1; }
done < <(find "$REPO" -name '*.rules' -not -path '*/.deb-out/*' | sort)

# 2) every REAL %caps() spec (Fedora vendor cap) must be referenced
while IFS= read -r s; do
    rel=${s#$REPO/}
    if awk '/%caps\(/ && $0 !~ /%%caps/ && $0 !~ /^[[:space:]]*#/{h=1} END{exit !h}' "$s"; then
        is_ref "$rel" || { red "  ✗ %caps()-Spec ohne Beweis: $rel"; fail=1; }
    fi
done < <(find "$REPO/fedora" -name '*.spec' | sort)

# 3) every setcap postinst (Debian vendor cap) must be referenced
while IFS= read -r p; do
    rel=${p#$REPO/}
    if grep -q 'setcap' "$p"; then
        is_ref "$rel" || { red "  ✗ setcap-postinst ohne Beweis: $rel"; fail=1; }
    fi
done < <(find "$REPO/ubuntu" -name '*postinst' -not -path '*/.deb-out/*' | sort)

# 4) every openSUSE spec with a REAL %set_permissions directive (permissions-
#    framework vendor cap) must be referenced. Anchored ^%set_permissions, one %,
#    so the escaped %%set_permissions in mpf's comments/changelog does NOT count --
#    mpf carries no cap on any lane, and a naive `grep -l` would falsely demand one.
while IFS= read -r s; do
    rel=${s#$REPO/}
    if awk '/^%set_permissions[[:space:]]/{h=1} END{exit !h}' "$s"; then
        is_ref "$rel" || { red "  ✗ openSUSE permissions-Spec ohne Beweis: $rel"; fail=1; }
    fi
done < <(find "$REPO/opensuse" -name '*.spec' | sort)

# 5) every Homebrew formula of a tool that reaches drives on Linux (the tool has a
#    Linux row here) must be referenced by a macOS row. A formula holds no access
#    mechanism to search for (see mech_slice_formula), so the demand comes from the
#    tool: a dumper on Linux is a dumper on macOS. mpf, a front end, has no Linux
#    row and is not asked for a macOS one either -- the same policy as on Linux.
#    aaru is the one exception: its macOS build has no device layer ("Platform
#    MacOSX not yet supported", measured 2026-12-02 on both architectures), so the
#    formula ships an image tool and there is no drive access to prove. Its test in
#    Formula/aaru.rb fails the day that changes, and then this exemption goes.
macos_no_drive="aaru"
linux_tools=$(data_rows | awk -F'|' '$2 != "macos" { print $1 }' | sort -u)
while IFS= read -r fm; do
    t=$(basename "$fm" .rb); rel=${fm#$REPO/}
    [[ $'\n'"$linux_tools"$'\n' == *$'\n'"$t"$'\n'* ]] || continue
    [ "$t" = "$macos_no_drive" ] && continue
    data_rows | awk -F'|' -v f="$rel" '$2 == "macos" { n = split($8, a, ","); for (i = 1; i <= n; i++) if (a[i] == f) h = 1 }
                                       END { exit !h }' \
        || { red "  ✗ Formel ohne macOS-Beweiszeile: $rel"; fail=1; }
done < <(find "$REPO/Formula" -name '*.rb' 2>/dev/null | sort)

# 6) every Homebrew cask must be referenced by a macOS row. The demand cannot come
#    from a Linux row as in 5): a GUI has none there, its dumper has one under the
#    dumper's own name. On macOS that dumper is inside the cask's app -- Redumper
#    GUI runs the redumper in its own bundle, the build the Linux lanes ship as
#    redumper-rgui, so that row is redumper-rgui|macos with this cask as its file.
#    So every cask is asked. One that reaches no drive itself (a front end for
#    dumpers installed beside it) is named here, with the reason.
#    mpf-gui: MPF's GUI, a front end like the formula mpf in 5). Its launcher
#    points it at redumper-mpf and discimagecreator of this tap, whose formulae
#    have macOS rows of their own (homebrew.yml checks the config it writes).
macos_cask_no_drive="mpf-gui"
while IFS= read -r ck; do
    t=$(basename "$ck" .rb); rel=${ck#$REPO/}
    [[ " $macos_cask_no_drive " == *" $t "* ]] && continue
    data_rows | awk -F'|' -v f="$rel" '$2 == "macos" { n = split($8, a, ","); for (i = 1; i <= n; i++) if (a[i] == f) h = 1 }
                                       END { exit !h }' \
        || { red "  ✗ Cask ohne macOS-Beweiszeile: $rel"; fail=1; }
done < <(find "$REPO/Casks" -name '*.rb' 2>/dev/null | sort)

grn "  Abdeckung geprüft: udev-Regeln · Fedora %caps() · Debian setcap · openSUSE %set_permissions · Homebrew-Formeln und -Casks"

# ------------------------------------------------------- architecture coverage
# Which architectures do we SHIP, and which have a drive-access proof? Derived,
# not maintained: shipped arches come out of the specs' ExclusiveArch, proven
# arches out of the ledger's arch column. Add riscv64 to a spec tomorrow and this
# reports it unproven the same day -- a hand-written list would not.
#
# This does NOT fail the run. An unproven arch is an open obligation, and open
# obligations never blocked here (that decoupling is what let the gate close at
# all). It is stated so nobody reads "24 proven" as "every arch we ship".
hr "Architektur-Abdeckung — bewiesen vs. nur gebaut"
shipped=$(grep -rhE '^ExclusiveArch:' "$REPO"/fedora/*/*.spec 2>/dev/null \
          | sed 's/^ExclusiveArch:[[:space:]]*//' | tr ' ' '\n' | grep -v '^$' | sort -u)
# Only rows that actually carry evidence count. A not-yet row is an OPEN
# obligation, not a proof -- counting it here reported an architecture as proven
# the moment someone wrote down that it still had to be measured. Caught by the
# control that added exactly such a row and expected it NOT to turn green.
provenarch=$(data_rows | awk -F'|' '$7 != "not-yet" { print $3 }' | sort -u)
while IFS= read -r a; do
    [ -n "$a" ] || continue
    if printf '%s\n' "$provenarch" | grep -qxF "$a"; then
        grn "  $a — Laufwerksbeweise im Ledger"
    else
        ylw "  $a — ausgeliefert, aber KEIN Laufwerksbeweis (nur build-bewiesen)"
        ylw "      Mechanismus ist arch-neutral (dieselben Dateien), das ist aber kein Beweis."
    fi
done <<< "$shipped"

# ---------------------------------------------------------------- verdict
hr "Fazit"
printf '  bewiesen & frisch: %d   blockiert (upstream): %d   offen (noch zu messen): %d\n' \
       "$proven" "$blocked" "$open"
if [ "$fail" -eq 0 ]; then
    grn "Kein Drift, jedes Mechanismus-Fragment hat eine Ledger-Zeile."
    [ "$open" -gt 0 ] && ylw "  $open offen — im neuen System noch nichts bewiesen; das ist die Backlog, kein Fehler."
    [ "$blocked" -gt 0 ] && ylw "  $blocked blockiert — Rot bewiesen, Grün wartet auf Upstream. Fällt automatisch auf, sobald sich die Version bewegt."
    exit 0
else
    red "Ein Beweis ist veraltet, unfertig (AUTO) oder ein Fragment fehlt im Ledger — oben."
    exit 1
fi

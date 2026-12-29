%global mpfver         4.0.0
%global mpfsnap        20261229204213.f08ef773
%global rolltag        rolling
# Which build of the rolling release we repackage, as it appears in the asset
# names (MPF.Check_<mpfnet>_linux-x64_<mpfcfg>.zip). Since MPF 207dedba
# (2026-11-13) rolling carries only .NET 11 DEBUG builds; tagged releases have
# no Linux GUI at all, so rolling is the only source of all three tools (user,
# 2026-11-17). watch-mpf-rolling.yml checks that all six zips exist before it
# moves the version, and rewrites these two when upstream renames them.
%global mpfnet         net11.0
%global mpfcfg         debug
# The sha256 of each of the six zips, taken from MPF's own "Build and Test" run
# for the commit in mpfsnap. The rolling URLs serve whatever MPF uploaded last:
# MPF moves the tag before it uploads, and a rebuild after MPF moved on would
# fetch newer zips under this version. %%prep fails on any other zip. Written by
# watch-mpf-rolling.yml through scripts/mpf-pins.py, together with the openSUSE
# spec and debian/rules; lint.sh fails when the three differ.
%global mpfsha_check_x64    4f0aed4ad094e1d71239e937af53181fd99b1103ecfabdd3a1ba9696285b44e8
%global mpfsha_cli_x64      20a865ef5898b0bb849299cd08ef72184bc912d3cd8376ad4496fa2d29a6c9f4
%global mpfsha_gui_x64      ae168061275029ec9992a5489ffa4b60b39aaf0c4a9802a94ff21475ff556f18
%global mpfsha_check_arm64  988f8662770b876d84b685ebaee4b2c246d36107aacc193331900b4d76220d22
%global mpfsha_cli_arm64    eebbd0d894cc75fd48f1c14213ddccd7faa515ec68bda2245c3b7d22fe428c79
%global mpfsha_gui_arm64    4486515360135f969decc2f12e18a54c4bd18c2bf5c99897eda7f6806c7c0155

%global debug_package      %{nil}
%global __strip            /bin/true
%global __os_install_post  %{nil}
%global _build_id_links    none

Name:           mpf
Version:        %{mpfver}~%{mpfsnap}
# watch-mpf-rolling.yml resets this to 1 on every new upstream rolling
# snapshot: a fresh %%{mpfsnap} is a new identity, so the packaging
# iteration counter starts over (RPM sorts on Version first, so -1 still
# supersedes the previous snapshot's -N). Bump manually only for
# spec-only changes that keep the same snapshot; per-change rationale
# lives in the changelog. (Stuck at 5 here from pre-fix manual bumps of
# the 71dafe3d snapshot — already shipped as -5, so left as-is to avoid
# a downgrade; the next snapshot resets it.)
Release:        1%{?dist}
Summary:        Media Preservation Frontend suite (mpf-check, mpf-cli, mpf-gui)

License:        MIT
URL:            https://github.com/SabreTools/MPF

Source0:        %{url}/releases/download/%{rolltag}/MPF.Check_%{mpfnet}_linux-x64_%{mpfcfg}.zip
Source1:        %{url}/releases/download/%{rolltag}/MPF.CLI_%{mpfnet}_linux-x64_%{mpfcfg}.zip
Source2:        %{url}/releases/download/%{rolltag}/MPF.Avalonia_%{mpfnet}_linux-x64_%{mpfcfg}.zip

# arm64 counterparts of Source0-2. All three arch pairs are bundled because
# packit builds ONE SRPM that COPR/OBS then build across every arch chroot -- an
# arch-conditional Source: would bake one arch's binaries into the SRPM and the
# aarch64 build would ship x86 binaries. The matching trio is unzipped in %%prep
# via %%ifarch. Same %%{rolltag} as the x64 set, so the rolling watcher picks up
# both in one go. On the Debian lane they travel as Debtransform-Files extras.
Source15:       %{url}/releases/download/%{rolltag}/MPF.Check_%{mpfnet}_linux-arm64_%{mpfcfg}.zip
Source16:       %{url}/releases/download/%{rolltag}/MPF.CLI_%{mpfnet}_linux-arm64_%{mpfcfg}.zip
Source17:       %{url}/releases/download/%{rolltag}/MPF.Avalonia_%{mpfnet}_linux-arm64_%{mpfcfg}.zip

Source3:        mpf-gui.desktop
# mpf-check(1) and mpf-cli(1) are templates: %%build runs Source9 on each
# binary, which puts the option list the binary prints (`man`) into the page.
# mpf-gui(1) is written by hand.
Source4:        mpf-check.1.in
Source5:        mpf-cli.1.in
Source6:        mpf-gui.1
Source9:        mpf-manpage.sh

# Bash completions, generated from the MPF source at %%{mpfsnap}'s commit
# (scripts/completions/gen.py); the watcher regenerates them on every snapshot.
Source7:        mpf-check.bash-completion
Source8:        mpf-cli.bash-completion
# Older rpm configs (EL8) do not define %%{bash_completions_dir}; this is the
# path it stands for everywhere it does.
%{!?bash_completions_dir:%global bash_completions_dir %{_datadir}/bash-completion/completions}

# %%check runs the packaged binaries with it (mpf-build.sh selftest).
Source10:       mpf-build.sh

# ONE icon master. The smaller hicolor sizes are rendered from it at build time
# (see %%install) instead of being committed here as pre-rendered copies: five
# files that have to be kept in lockstep are five chances to update four of them.
# Checked before dropping the others: mpf-32/64/128/256.png were plain downscales
# of this 512 (RMSE < 0.02 against a fresh Lanczos resample), not hand-tuned
# artwork -- so nothing is lost, and 16/22/24/48 are gained.
Source14:       mpf-512.png

ExclusiveArch:  x86_64 aarch64
BuildRequires:  unzip
# Renders the hicolor icon sizes from Source14 (see %%install).
BuildRequires:  ImageMagick
# %%build runs MPF.CLI and MPF.Check (see Source9). With invariant
# globalization they load nothing beyond glibc, libgcc_s and libstdc++
# (measured with LD_DEBUG, 2026-12-03), so %%build needs no ICU (%%check does).
%if 0%{?suse_version}
BuildRequires:  libstdc++6
%else
BuildRequires:  libstdc++
%endif
BuildRequires:  gawk
# %%check runs the three binaries: ICU for all of them, and libX11 and
# fontconfig for the GUI to get as far as opening the display.
BuildRequires:  libicu
%if 0%{?suse_version}
BuildRequires:  libX11-6
BuildRequires:  libfontconfig1
%else
BuildRequires:  libX11
BuildRequires:  fontconfig
%endif
AutoReqProv:    no

# Meta-package: pulls in all three subpackages.
Requires:       %{name}-check = %{version}-%{release}
Requires:       %{name}-cli   = %{version}-%{release}
Requires:       %{name}-gui   = %{version}-%{release}

%description
Media Preservation Frontend (MPF) is a suite of tools that drives the
optical-media dumping workflow used by the Redump preservation project.
Each tool wraps a specific role in the workflow:

  * mpf-check  log validator + submission-info writer
  * mpf-cli    headless dump orchestrator
  * mpf-gui    Avalonia desktop frontend

This meta-package installs all three. Install the individual subpackages
if you only need part of the suite.

# ---------------------------------------------------------------- check

%package check
Summary:        Validator that generates Redump !submissionInfo.txt from disc-dump logs
Requires:       libicu
%if 0%{?suse_version}
Requires:       krb5
Requires:       libopenssl3
Requires:       libz1
Requires:       libunwind.so.8()(64bit)
%else
Requires:       krb5-libs
Requires:       libunwind
Requires:       openssl-libs
Requires:       zlib
%endif
Requires:       jq

%description check
MPF.Check reads the log files next to a finished optical-media dump and
writes a !submissionInfo.txt alongside in the Redump submission format.
Supported dump sources include Redumper, Aaru, DiscImageCreator, Cleanrip
and UmdImageCreator.

Optional copy-protection scanning is available via --path/--scan; it
inspects the files on the mounted medium and needs no privileges beyond
read access to them.

Self-contained .NET binary (%{mpfnet} %{mpfcfg} build), repackaged
unmodified from the upstream rolling release.

# ------------------------------------------------------------------ cli

%package cli
Summary:        Headless dump orchestrator (drives redumper, aaru, discimagecreator)
Requires:       libicu
%if 0%{?suse_version}
Requires:       krb5
Requires:       libopenssl3
Requires:       libz1
Requires:       libunwind.so.8()(64bit)
%else
Requires:       krb5-libs
Requires:       libunwind
Requires:       openssl-libs
Requires:       zlib
%endif
Requires:       jq
# The three backends, and why two of them are PINNED and one is not:
#
#   redumper-mpf  PINNED to the build MPF's publish-nix.sh bundles. NOT the rolling
#                `redumper` -- not even on a day when the rolling package carries
#                the very same build (it does right now: both are b732). The
#                rolling package MOVES. The day b733 lands, an MPF pointed at it
#                would silently dump with a build MPF was never tested against, and
#                MPF has no version check of any kind to notice -- it just reads
#                whatever version it finds out of the log and writes it into the
#                submission. Today's equality is an accident of timing.
#                ⇒ When MPF bundles a new build, GENERATE redumper<N> and repoint
#                  here. Never collapse this back to the rolling package.
#   aaru5        PINNED. MPF supports only the latest STABLE Aaru; the rolling
#                `aaru` is a 6.0 alpha with a different command line and does not
#                run in MPF at all.
#   dic          NOT pinned, deliberately. DiscImageCreator's command-line surface
#                is effectively frozen -- what still lands upstream is bugfixes and
#                new disc types, not features that could break a frontend. A pin
#                would guard against a risk that does not exist.
#
# scripts/status.sh compares MPF's bundled builds against these and goes red on
# drift. The wrapper below seeds the same names into MPF's config.
Recommends:     redumper-mpf
Recommends:     aaru5
Recommends:     discimagecreator
Recommends:     dreamdump

%description cli
MPF.CLI orchestrates the disc-dumping workflow from a terminal: it drives
the selected backend (redumper, aaru or discimagecreator) through the
dump, post-processes the output and writes the submission info.

MPF itself needs no elevated privileges: it never talks to the drive
directly. The raw SCSI access belongs to the backend dumper, which
carries the cap_sys_rawio capability on its own binary and receives it
regardless of who starts it.

The bundled Programs/Creator/ folder from the upstream ZIP is dropped at
package build time in favor of the system-installed dumpers; mpf-cli
resolves the backend binary via PATH.

Self-contained .NET binary (%{mpfnet} %{mpfcfg} build), repackaged
from the upstream rolling release.

# ------------------------------------------------------------------ gui

%package gui
Summary:        Avalonia desktop frontend for the MPF disc-dumping workflow
Requires:       libicu
%if 0%{?suse_version}
Requires:       krb5
Requires:       libopenssl3
Requires:       libz1
Requires:       libunwind.so.8()(64bit)
%else
Requires:       krb5-libs
Requires:       libunwind
Requires:       openssl-libs
Requires:       zlib
%endif
Requires:       jq
Requires:       hicolor-icon-theme
Requires:       desktop-file-utils
# Same three backends as mpf-cli, same reasons -- see the block above it. In
# short: redumper-mpf and aaru5 are PINNED to the builds MPF bundles and must not
# be collapsed into the rolling packages; dic is deliberately not pinned.
Recommends:     redumper-mpf
Recommends:     aaru5
Recommends:     discimagecreator
Recommends:     dreamdump
# Avalonia 11.x ships only the X11 backend; on Wayland sessions the GUI
# runs through Xwayland. Recommends are library-level so the same set
# covers both X11 and XWayland-on-Wayland setups.
Recommends:     libX11
Recommends:     libICE
Recommends:     libSM
Recommends:     libXext
Recommends:     libXi
Recommends:     libXrandr
Recommends:     libXcursor
Recommends:     mesa-libGL
Recommends:     fontconfig
Recommends:     freetype

%description gui
MPF.Avalonia is the desktop GUI of the MPF suite. It drives the disc-
dumping workflow with a graphical interface built on Avalonia (.NET
cross-platform UI toolkit).

The GUI runs unprivileged: it never talks to the drive directly, and the
backend dumper it spawns carries the cap_sys_rawio capability on its own
binary. Granting the capability to the GUI itself would break every file
dialog, because a process with file capabilities is non-dumpable and
xdg-desktop-portal then cannot identify it.

The bundled Programs/Creator/ folder from the upstream ZIP is dropped at
package build time in favor of the system-installed dumpers, resolved
via PATH.

On Wayland sessions the GUI runs through Xwayland (Avalonia 11.x has no
native Wayland backend yet); on X11 sessions it runs natively.

Self-contained .NET binary (%{mpfnet} %{mpfcfg} build), repackaged
from the upstream rolling release.

# =====================================================================

%prep
%setup -q -c -T

# Each zip must be the one pinned at the top (mpfsha_*), before anything is
# unpacked. Both trios are checked: the SRPM carries both.
sha256sum --check --strict --quiet - <<'PINS'
%{mpfsha_check_x64}  %{SOURCE0}
%{mpfsha_cli_x64}  %{SOURCE1}
%{mpfsha_gui_x64}  %{SOURCE2}
%{mpfsha_check_arm64}  %{SOURCE15}
%{mpfsha_cli_arm64}  %{SOURCE16}
%{mpfsha_gui_arm64}  %{SOURCE17}
PINS

# Unpack the arch-matching trio (see the Source15-17 block above).
%ifarch aarch64
unzip -q %{SOURCE15}

mkdir cli
pushd cli
unzip -q %{SOURCE16}
popd

mkdir gui
pushd gui
unzip -q %{SOURCE17}
popd
%else
unzip -q %{SOURCE0}

mkdir cli
pushd cli
unzip -q %{SOURCE1}
popd

mkdir gui
pushd gui
unzip -q %{SOURCE2}
popd
%endif

# Drop the bundled Programs/Creator/ folder (~1.5 MB code + data) from
# CLI and GUI zips. The Fedora package relies on the system-installed
# redumper / aaru / discimagecreator, resolved via PATH instead.
rm -rf cli/Programs gui/Programs

%build
# Self-contained binaries; nothing to compile. The OPTIONS lists of mpf-cli(1)
# and mpf-check(1) come from the binaries themselves: Source9 runs `man` on
# each and fails the build rather than write a page without them.
sh %{SOURCE9} cli/MPF.CLI %{SOURCE5} %{_libdir} > mpf-cli.1
sh %{SOURCE9} ./MPF.Check %{SOURCE4} %{_libdir} > mpf-check.1

%install
# --- check: real binary + wrapper ---
install -d %{buildroot}%{_libdir}/mpf-check
install -m 0755 MPF.Check %{buildroot}%{_libdir}/mpf-check/MPF.Check

# --- cli: real binary + wrapper ---
install -d %{buildroot}%{_libdir}/mpf-cli
install -m 0755 cli/MPF.CLI %{buildroot}%{_libdir}/mpf-cli/MPF.CLI

# --- gui: upstream zip names the binary "MPF"; we install it as
#         MPF.Avalonia to make the role obvious on disk.
install -d %{buildroot}%{_libdir}/mpf-gui
install -m 0755 gui/MPF %{buildroot}%{_libdir}/mpf-gui/MPF.Avalonia

# --- /usr/bin/ wrappers ---
# The wrappers seed AND heal ~/.config/mpf/config.json so the four
# dumper-path keys and the output path are always present and usable. We
# seed BARE tool names (aaru5, DiscImageCreator.out, dreamdump, redumper-mpf) rather than
# absolute paths: MPF (SabreTools/MPF#979) resolves a bare name through its
# runtime directory and $PATH, so the config stays valid no matter where
# the distro installs the dumpers and keeps working after the user
# deletes config.json. Upstream MPF otherwise defaults to relative bundle
# paths ("Programs/Creator/DiscImageCreator.out") that don't exist in a
# /usr-tree install.
#
# The same mismatch applies to DefaultOutputPath, whose upstream default is
# the RELATIVE "ISO". For the portable Windows bundle that means "an ISO
# folder next to the executable"; in a /usr-tree install there is no such
# place, and a relative path resolves against the process's working
# directory instead -- so dumps land wherever the app happened to be
# started from, and the Browse dialog opens there. We point it at an
# absolute directory in the user's home; MPF creates it on first dump.
#
# Behavior at every launch:
#   * config missing/empty  -> write a minimal 5-key seed
#   * config exists         -> reset each Aaru/DIC/Dreamdump/Redumper key IFF its
#                              value no longer resolves (empty, a bare
#                              name not on $PATH, or a path that no longer
#                              exists), and reset DefaultOutputPath IFF it
#                              is empty or relative; an absolute path the
#                              user chose is kept
#   * glibc older than 2.34 -> keep CompressLogFiles off and refuse to run
#                              MPF on a log archive (*_logs.zip): the library
#                              MPF handles them with needs 2.34, and Enterprise
#                              Linux 8 has 2.28 (MPF-GLIBC-GUARD in the script)
# The config lives in $HOME/.config/mpf, where MPF reads it; MPF ignores
# XDG_CONFIG_HOME, so the wrapper does too.
# Atomicity: heal writes to a sibling tmp file via mktemp + mv so a
# crashed jq never leaves a half-written config behind.
install -d %{buildroot}%{_bindir}

# All three wrappers are one script with a different exec target, written
# in a loop. The heredoc body is generated from the Debian lane's template
# ubuntu/mpf/debian/mpf-wrapper.in by scripts/mpf-wrapper-sync.py, and
# lint.sh fails when they differ: edit the template, never the heredoc.
for pair in \
    "mpf-check:/usr/lib64/mpf-check/MPF.Check" \
    "mpf-cli:/usr/lib64/mpf-cli/MPF.CLI" \
    "mpf-gui:/usr/lib64/mpf-gui/MPF.Avalonia" ; do
    name=${pair%%:*}
    target=${pair#*:}
    cat > %{buildroot}%{_bindir}/$name <<EOF
#!/bin/sh
# MPF launcher wrapper. Seeds AND heals ~/.config/mpf/config.json so the four
# dumper-path keys and the output path are always present and usable. Bare tool
# names are seeded (aaru5, DiscImageCreator.out, dreamdump, redumper-mpf): MPF resolves a bare
# name through its runtime directory and \$PATH, so the config stays valid
# wherever the distro installs the dumpers and keeps working after the user
# deletes config.json. The exec target at the end is filled in per role when
# the package is built. The RPM specs write this same script from a heredoc;
# edit only this file, then run scripts/mpf-wrapper-sync.py write.
#
# The same mismatch applies to DefaultOutputPath, whose upstream default is the
# RELATIVE "ISO". For the portable Windows bundle that means "an ISO folder next
# to the executable"; in a /usr-tree install there is no such place, and a
# relative path resolves against the process's working directory instead -- so
# dumps land wherever the app happened to be started from, and the Browse dialog
# opens there. We point it at an absolute directory in the user's home; MPF
# creates it on the first dump.
#
# MPF reads \$HOME/.config/mpf/config.json on Linux and ignores XDG_CONFIG_HOME
# (OptionsLoader.GetUserConfigurationPath), so the wrapper writes there too: a
# seed under a custom XDG_CONFIG_HOME would never be read.
config_dir="\$HOME/.config/mpf"
config="\$config_dir/config.json"
# Two of the three backends are PINNED to the build MPF bundles, and are named
# after it. Never seed the rolling \`redumper\` here -- not even while it carries
# the same build (it does today): the rolling package moves, MPF has no version
# check, and an untested dumper build would go unnoticed. dic is deliberately not
# pinned (its CLI surface is frozen). See debian/control and scripts/status.sh.
aaru_p=aaru5
dic_p=DiscImageCreator.out
red_p=redumper-mpf
dd_p=dreamdump
# Without a HOME there is no sane home-relative output directory; leave the key
# alone rather than rewriting it to a root-owned "/ISO".
out_p=""
[ -n "\$HOME" ] && out_p="\$HOME/ISO"
mkdir -p "\$config_dir" 2>/dev/null

# MPF-GLIBC-GUARD: MPF writes and reads its log archives (*_logs.zip) through
# the libGrindCore it bundles, which needs glibc 2.34 or newer. On an older
# glibc (Enterprise Linux 8 has 2.28) that library does not load, and MPF fails
# two ways (measured on AlmaLinux 8, 2026-11-17): compressing the logs prints
# FAILURE and leaves an empty _logs.zip; extracting an archive writes every
# file from it as 0 bytes, over the logs already in the folder, and still
# reports SUCCESS. Below that glibc the
# wrapper keeps log compression off in the config and refuses to run MPF on an
# archive. watch-mpf-rolling.yml measures the glibc libGrindCore needs in every
# MPF build it takes (scripts/mpf-pins.py) and goes red when it is not this one.
grind_glibc=34
glibc=\$(getconf GNU_LIBC_VERSION 2>/dev/null)
glibc=\${glibc#glibc }
grind_ok=1
case "\$glibc" in
    2.*)
        gmin=\${glibc#2.}
        gmin=\${gmin%%%%.*}
        case "\$gmin" in
            ''|*[!0-9]*) ;;
            *) [ "\$gmin" -lt "\$grind_glibc" ] && grind_ok=0 ;;
        esac
        ;;
esac
cl_seed=""
[ "\$grind_ok" = 0 ] && cl_seed='
  "CompressLogFiles": "False",'

# Does a configured tool value resolve the way MPF resolves it? A value with a
# separator must exist as a file; a bare name must be found on \$PATH.
resolves() {
    case "\$1" in
        "")  return 1 ;;
        */*) [ -e "\$1" ] ;;
        *)   command -v "\$1" >/dev/null 2>&1 ;;
    esac
}

# The output path must be absolute: a relative one resolves against the working
# directory, which for a /usr-installed app is wherever it was started from. The
# directory need not exist -- MPF creates it.
is_abs() {
    case "\$1" in /*) return 0 ;; *) return 1 ;; esac
}

if [ ! -s "\$config" ]; then
    cat > "\$config" <<JSON
{\$cl_seed
  "AaruPath": "\$aaru_p",
  "DiscImageCreatorPath": "\$dic_p",
  "DreamdumpPath": "\$dd_p",
  "RedumperPath": "\$red_p",
  "DefaultOutputPath": "\${out_p:-ISO}"
}
JSON
elif command -v jq >/dev/null 2>&1; then
    ca=\$(jq -r '.AaruPath // ""' "\$config" 2>/dev/null)
    cd_=\$(jq -r '.DiscImageCreatorPath // ""' "\$config" 2>/dev/null)
    cr=\$(jq -r '.RedumperPath // ""' "\$config" 2>/dev/null)
    cdd=\$(jq -r '.DreamdumpPath // ""' "\$config" 2>/dev/null)
    co=\$(jq -r '.DefaultOutputPath // ""' "\$config" 2>/dev/null)
    ccl=\$(jq -r '.CompressLogFiles | if . == null then "" else tostring end' "\$config" 2>/dev/null)
    fa=0; fd=0; fr=0; fdd=0; fo=0; fcl=0
    resolves "\$ca"  || fa=1
    resolves "\$cd_" || fd=1
    resolves "\$cr"  || fr=1
    resolves "\$cdd" || fdd=1
    [ -n "\$out_p" ] && { is_abs "\$co" || fo=1; }
    # MPF parses the value case-insensitively; a missing key means "on".
    if [ "\$grind_ok" = 0 ]; then
        case "\$ccl" in [Ff][Aa][Ll][Ss][Ee]) ;; *) fcl=1 ;; esac
    fi
    if [ \$((fa + fd + fr + fdd + fo + fcl)) -gt 0 ]; then
        tmp=\$(mktemp -p "\$config_dir" .config.json.XXXXXX 2>/dev/null)
        if [ -n "\$tmp" ] && jq \\
            --arg ap "\$aaru_p" --arg dp "\$dic_p" --arg rp "\$red_p" --arg ddp "\$dd_p" \\
            --arg op "\$out_p" \\
            --argjson fa "\$fa" --argjson fd "\$fd" --argjson fr "\$fr" --argjson fdd "\$fdd" \\
            --argjson fo "\$fo" --argjson fcl "\$fcl" '
            (if \$fa == 1 then .AaruPath = \$ap else . end)
            | (if \$fd == 1 then .DiscImageCreatorPath = \$dp else . end)
            | (if \$fr == 1 then .RedumperPath = \$rp else . end)
            | (if \$fdd == 1 then .DreamdumpPath = \$ddp else . end)
            | (if \$fo == 1 then .DefaultOutputPath = \$op else . end)
            | (if \$fcl == 1 then .CompressLogFiles = "False" else . end)
            ' "\$config" > "\$tmp" 2>/dev/null; then
            if mv "\$tmp" "\$config" && [ "\$fcl" = 1 ]; then
                echo "\${0##*/}: turned log compression off in \$config: MPF cannot compress logs with glibc \$glibc (it needs 2.\$grind_glibc)." >&2
            fi
        else
            [ -n "\$tmp" ] && rm -f "\$tmp"
        fi
    fi
fi

# Refuse to hand MPF a log archive it cannot read (MPF-GLIBC-GUARD above). MPF
# extracts <name>_logs.zip whenever it lies next to the file it is given, not
# only when the archive itself is the argument. MPF extracts the entries the
# archive's end record lists; one that lists none is what MPF leaves when
# compression fails (77 bytes on AlmaLinux 8: a file header, no entry), and
# extracting it writes nothing. An archive whose last 22 bytes are not such an
# end record (a comment, or no zip at all) counts as one with entries.
# MPF.Check also takes a flag written as flag=anything (so --zip=false turns
# compression ON), and the last of --zip and --no-zip wins.
if [ "\$grind_ok" = 0 ]; then
    me=\${0##*/}
    mpf_target=$target
    zip=0
    for a in "\$@"; do
        case "\$a" in
            -z|--zip|-z=*|--zip=*) zip=1; continue ;;
            --no-zip|--no-zip=*) zip=0; continue ;;
            -*=*) a=\${a#*=} ;;
            -*) continue ;;
        esac
        d=""
        case "\$a" in */*) d=\${a%%/*}/ ;; esac
        f=\${a##*/}
        case "\$f" in
            *_[Ll][Oo][Gg][Ss].[Zz][Ii][Pp])
                z=\$a
                todo="Extract it with unzip, move it out of the folder, and run \$me on the extracted files." ;;
            *)
                case "\$f" in *.*) f=\${f%%.*} ;; esac
                z="\$d\${f}_logs.zip"
                todo="Move it out of the folder (extract it with unzip first if the logs exist only in there) and run \$me again." ;;
        esac
        [ -f "\$z" ] || continue
        case "\$(tail -c 22 "\$z" 2>/dev/null | od -An -tx1 | tr -d ' \\n')" in
            504b0506????????00000000*) continue ;;
        esac
        cat >&2 <<MSG
\$me: not running: MPF would extract \$z,
but the library it reads log archives with needs glibc 2.\$grind_glibc and this
system has \$glibc. MPF would write every file from the archive as 0 bytes, over
any copy already in the folder, and still report SUCCESS.
\$todo
MSG
        exit 1
    done
    case "\$zip:\$mpf_target" in
        1:*/MPF.Check)
            echo "\$me: not running: -z/--zip makes MPF compress the logs, which needs glibc 2.\$grind_glibc (this system has \$glibc); MPF would leave an empty _logs.zip. Run it without -z." >&2
            exit 1 ;;
    esac
fi

exec $target "\$@"
EOF
    chmod 0755 %{buildroot}%{_bindir}/$name
done

# --- desktop entry (gui only) ---
install -d %{buildroot}%{_datadir}/applications
install -m 0644 %{SOURCE3} %{buildroot}%{_datadir}/applications/mpf-gui.desktop

# --- hicolor icons (gui only) ---
# We used to ship 32/64/128/256/512 only. The sizes a panel or dock actually
# reaches for -- 16, 22, 24, 48 -- were missing, so the desktop had to downscale
# the 32 (or worse, the 512) on the fly for every taskbar slot. Render the full
# standard set once here, with a proper Lanczos filter.
#
# ImageMagick 7 renamed the CLI to `magick` and deprecated `convert`; EL8 still
# ships ImageMagick 6, which has only `convert`. Pick whichever exists in the
# buildroot instead of assuming a version.
if command -v magick >/dev/null 2>&1; then IM=magick; else IM=convert; fi
for sz in 16 22 24 32 48 64 128 256; do
  install -d %{buildroot}%{_datadir}/icons/hicolor/${sz}x${sz}/apps
  $IM %{SOURCE14} -filter Lanczos -resize ${sz}x${sz} \
      %{buildroot}%{_datadir}/icons/hicolor/${sz}x${sz}/apps/mpf.png
done
# The 512 is the master itself -- installed as-is, never resampled.
install -d %{buildroot}%{_datadir}/icons/hicolor/512x512/apps
install -m 0644 %{SOURCE14} %{buildroot}%{_datadir}/icons/hicolor/512x512/apps/mpf.png

# A hicolor directory that exists but holds no icon is worse than none: the
# launcher silently comes up blank. Fail the build instead.
for sz in 16 22 24 32 48 64 128 256 512; do
  test -s %{buildroot}%{_datadir}/icons/hicolor/${sz}x${sz}/apps/mpf.png \
      || { echo "icon ${sz}x${sz} missing or empty"; exit 1; }
done

# --- manpages ---
install -d %{buildroot}%{_mandir}/man1
install -m 0644 mpf-check.1 %{buildroot}%{_mandir}/man1/mpf-check.1
install -m 0644 mpf-cli.1 %{buildroot}%{_mandir}/man1/mpf-cli.1
install -m 0644 %{SOURCE6} %{buildroot}%{_mandir}/man1/mpf-gui.1

# --- bash completions (mpf-gui takes no arguments) ---
install -D -p -m 0644 %{SOURCE7} %{buildroot}%{bash_completions_dir}/mpf-check
install -D -p -m 0644 %{SOURCE8} %{buildroot}%{bash_completions_dir}/mpf-cli

%check
# Run the three binaries just installed, on this builder's CPU: on aarch64 the
# only run of the arm64 binaries before a user's (selftest in mpf-build.sh).
sh %{SOURCE10} selftest '%{version}' \
    %{buildroot}%{_libdir}/mpf-check/MPF.Check \
    %{buildroot}%{_libdir}/mpf-cli/MPF.CLI \
    %{buildroot}%{_libdir}/mpf-gui/MPF.Avalonia

# =====================================================================

%files
# meta-package: no files, only Requires above

# DO NOT add %%caps(cap_sys_rawio=ep) to the MPF binaries. It is not merely
# unnecessary, it is actively harmful:
#
#   * Unnecessary: MPF never issues a raw SCSI command. Its whole device
#     interaction is enumerating drives and reading files off the mounted
#     medium (the copy-protection scanner takes a filesystem *path*). The raw
#     I/O happens in redumper / aaru / discimagecreator, and those carry the
#     capability on their own binaries -- the kernel grants file capabilities
#     from the executed file, so a capability-less MPF still spawns a fully
#     privileged dumper. Drive nodes are reachable via the uaccess ACL those
#     packages install.
#
#   * Harmful: executing a file with capabilities makes the process
#     non-dumpable (AT_SECURE), which flips /proc/<pid>/root to root:root.
#     xdg-desktop-portal reads exactly that path to identify the calling app;
#     it fails with "Portal operation not allowed: Unable to open
#     /proc/<pid>/root" and refuses the request. Every file dialog in the GUI
#     then throws a DBusException out of an async void click handler, which
#     terminates the process. Measured: same binary, capability set -> portal
#     denies; capability removed -> portal accepts.
%files check
%{_bindir}/mpf-check
%attr(0755,root,root) %{_libdir}/mpf-check/MPF.Check
%dir %{_libdir}/mpf-check
%{_mandir}/man1/mpf-check.1*
%{bash_completions_dir}/mpf-check

%files cli
%{_bindir}/mpf-cli
%attr(0755,root,root) %{_libdir}/mpf-cli/MPF.CLI
%dir %{_libdir}/mpf-cli
%{_mandir}/man1/mpf-cli.1*
%{bash_completions_dir}/mpf-cli

%files gui
%{_bindir}/mpf-gui
%attr(0755,root,root) %{_libdir}/mpf-gui/MPF.Avalonia
%dir %{_libdir}/mpf-gui
%{_mandir}/man1/mpf-gui.1*
%{_datadir}/applications/mpf-gui.desktop
%{_datadir}/icons/hicolor/*/apps/mpf.png

%changelog
* Tue Dec 29 2026 gmipf <gmipf64@gmail.com> - 4.0.0~20261229204213.f08ef773-1
- Automated rolling-snapshot sync to upstream MPF commit f08ef773
  (rolling tag, published 20261229204213 UTC); Release reset to 1.

* Tue Dec 29 2026 gmipf <gmipf64@gmail.com> - 4.0.0~20261228231023.46e058b6-1
- Automated rolling-snapshot sync to upstream MPF commit 46e058b6
  (rolling tag, published 20261228231023 UTC); Release reset to 1.

* Mon Dec 28 2026 gmipf <gmipf64@gmail.com> - 4.0.0~20261228003108.53150fc7-1
- Automated rolling-snapshot sync to upstream MPF commit 53150fc7
  (rolling tag, published 20261228003108 UTC); Release reset to 1.

* Fri Dec 25 2026 gmipf <gmipf64@gmail.com> - 4.0.0~20261225131828.764ca885-1
- Automated rolling-snapshot sync to upstream MPF commit 764ca885
  (rolling tag, published 20261225131828 UTC); Release reset to 1.

* Thu Dec 24 2026 gmipf <gmipf64@gmail.com> - 3.12.0~20261224232208.dd92bbb6-1
- Automated rolling-snapshot sync to upstream MPF commit dd92bbb6
  (rolling tag, published 20261224232208 UTC); Release reset to 1.

* Thu Dec 24 2026 gmipf <gmipf64@gmail.com> - 3.12.0~20261224014321.e91833d5-1
- Automated rolling-snapshot sync to upstream MPF commit e91833d5
  (rolling tag, published 20261224014321 UTC); Release reset to 1.

* Wed Dec 23 2026 gmipf <gmipf64@gmail.com> - 3.12.0~20261223151122.b4d8e0c4-2
- mpf-gui.desktop: StartupWMClass=MPF, so GNOME shows MPF's icon for the
  running window instead of a gear.

* Wed Dec 23 2026 gmipf <gmipf64@gmail.com> - 3.12.0~20261223151122.b4d8e0c4-1
- Automated rolling-snapshot sync to upstream MPF commit b4d8e0c4
  (rolling tag, published 20261223151122 UTC); Release reset to 1.

* Mon Dec 21 2026 gmipf <gmipf64@gmail.com> - 3.12.0~20261221024305.f650d773-1
- Automated rolling-snapshot sync to upstream MPF commit f650d773
  (rolling tag, published 20261221024305 UTC); Release reset to 1.

* Sun Dec 20 2026 gmipf <gmipf64@gmail.com> - 3.12.0~20261220032553.80d6efc5-1
- Automated rolling-snapshot sync to upstream MPF commit 80d6efc5
  (rolling tag, published 20261220032553 UTC); Release reset to 1.

* Tue Dec 15 2026 gmipf <gmipf64@gmail.com> - 3.12.0~20261215164934.19ce39d9-1
- Automated rolling-snapshot sync to upstream MPF commit 19ce39d9
  (rolling tag, published 20261215164934 UTC); Release reset to 1.

* Thu Dec 10 2026 gmipf <gmipf64@gmail.com> - 3.12.0~20261210135644.401ed194-1
- Automated rolling-snapshot sync to upstream MPF commit 401ed194
  (rolling tag, published 20261210135644 UTC); Release reset to 1.

* Mon Dec 07 2026 gmipf <gmipf64@gmail.com> - 3.12.0~20261207140007.5e8128c2-1
- Automated rolling-snapshot sync to upstream MPF commit 5e8128c2
  (rolling tag, published 20261207140007 UTC); Release reset to 1.

* Fri Dec 04 2026 gmipf <gmipf64@gmail.com> - 3.12.0~20261204151229.c18e8700-1
- Automated rolling-snapshot sync to upstream MPF commit c18e8700
  (rolling tag, published 20261204151229 UTC); Release reset to 1.

* Thu Dec 03 2026 gmipf <gmipf64@gmail.com> - 3.12.0~20261203180013.39b132d5-1
- Automated rolling-snapshot sync to upstream MPF commit 39b132d5
  (rolling tag, published 20261203180013 UTC); Release reset to 1.

* Thu Dec 03 2026 gmipf <gmipf64@gmail.com> - 3.12.0~20261203011306.06590c11-2
- mpf-cli(1) and mpf-check(1) take their OPTIONS list from the packaged
  binaries at build time (MPF.CLI man, MPF.Check man), so it cannot fall
  behind them: the hand-written mpf-check(1) still listed --create-ird.
  The rest of each page stays written for the package. MPF.CLI's own list
  does not name -r/--retries, which the program takes (mpf-cli help lists
  it).

* Thu Dec 03 2026 gmipf <gmipf64@gmail.com> - 3.12.0~20261203011306.06590c11-1
- Automated rolling-snapshot sync to upstream MPF commit 06590c11
  (rolling tag, published 20261203011306 UTC); Release reset to 1.

* Wed Dec 02 2026 gmipf <gmipf64@gmail.com> - 3.12.0~20261202182905.c63b0040-1
- Automated rolling-snapshot sync to upstream MPF commit c63b0040
  (rolling tag, published 20261202182905 UTC); Release reset to 1.

* Wed Dec 02 2026 gmipf <gmipf64@gmail.com> - 3.12.0~20261202005651.74d2aedf-1
- Automated rolling-snapshot sync to upstream MPF commit 74d2aedf
  (rolling tag, published 20261202005651 UTC); Release reset to 1.

* Wed Dec 02 2026 gmipf <gmipf64@gmail.com> - 3.12.0~20261201235754.f1d66770-1
- Automated rolling-snapshot sync to upstream MPF commit f1d66770
  (rolling tag, published 20261201235754 UTC); Release reset to 1.

* Tue Dec 01 2026 gmipf <gmipf64@gmail.com> - 3.12.0~20261201190327.51bd9a3f-1
- Automated rolling-snapshot sync to upstream MPF commit 51bd9a3f
  (rolling tag, published 20261201190327 UTC); Release reset to 1.

* Tue Dec 01 2026 gmipf <gmipf64@gmail.com> - 3.12.0~20261201172238.f9a59f79-1
- Automated rolling-snapshot sync to upstream MPF commit f9a59f79
  (rolling tag, published 20261201172238 UTC); Release reset to 1.

* Tue Dec 01 2026 gmipf <gmipf64@gmail.com> - 3.12.0~20261201030606.3cbbc25c-1
- Automated rolling-snapshot sync to upstream MPF commit 3cbbc25c
  (rolling tag, published 20261201030606 UTC); Release reset to 1.

* Mon Nov 30 2026 gmipf <gmipf64@gmail.com> - 3.12.0~20261130003635.b7910da3-1
- Automated rolling-snapshot sync to upstream MPF commit b7910da3
  (rolling tag, published 20261130003635 UTC); Release reset to 1.

* Sun Nov 29 2026 gmipf <gmipf64@gmail.com> - 3.12.0~20261129231413.7950088e-1
- Automated rolling-snapshot sync to upstream MPF commit 7950088e
  (rolling tag, published 20261129231413 UTC); Release reset to 1.

* Sun Nov 29 2026 gmipf <gmipf64@gmail.com> - 3.12.0~20261129052558.c9a90a7a-1
- Automated rolling-snapshot sync to upstream MPF commit c9a90a7a
  (rolling tag, published 20261129052558 UTC); Release reset to 1.

* Sun Nov 29 2026 gmipf <gmipf64@gmail.com> - 3.12.0~20261128224806.3737ebb7-1
- Automated rolling-snapshot sync to upstream MPF commit 3737ebb7
  (rolling tag, published 20261128224806 UTC); Release reset to 1.

* Sat Nov 28 2026 gmipf <gmipf64@gmail.com> - 3.12.0~20261128154713.3ff986fc-1
- Automated rolling-snapshot sync to upstream MPF commit 3ff986fc
  (rolling tag, published 20261128154713 UTC); Release reset to 1.

* Fri Nov 27 2026 gmipf <gmipf64@gmail.com> - 3.12.0~20261127042343.b5574eab-1
- Automated rolling-snapshot sync to upstream MPF commit b5574eab
  (rolling tag, published 20261127042343 UTC); Release reset to 1.

* Thu Nov 26 2026 gmipf <gmipf64@gmail.com> - 3.12.0~20261125192105.c12e7601-1
- Automated rolling-snapshot sync to upstream MPF commit c12e7601
  (rolling tag, published 20261125192105 UTC); Release reset to 1.

* Tue Nov 24 2026 gmipf <gmipf64@gmail.com> - 3.12.0~20261123234900.e88fc060-1
- Automated rolling-snapshot sync to upstream MPF commit e88fc060
  (rolling tag, published 20261123234900 UTC); Release reset to 1.

* Mon Nov 23 2026 gmipf <gmipf64@gmail.com> - 3.12.0~20261123024734.9c82c961-1
- Automated rolling-snapshot sync to upstream MPF commit 9c82c961
  (rolling tag, published 20261123024734 UTC); Release reset to 1.

* Fri Nov 20 2026 gmipf <gmipf64@gmail.com> - 3.11.1~20261120020520.4046b40f-1
- Automated rolling-snapshot sync to upstream MPF commit 4046b40f
  (rolling tag, published 20261120020520 UTC); Release reset to 1.

* Thu Nov 19 2026 gmipf <gmipf64@gmail.com> - 3.11.1~20261119141659.1217ed66-1
- Automated rolling-snapshot sync to upstream MPF commit 1217ed66
  (rolling tag, published 20261119141659 UTC); Release reset to 1.

* Thu Nov 19 2026 gmipf <gmipf64@gmail.com> - 3.11.1~20261119040732.6daa0e50-2
- Below glibc 2.34 the wrappers also refuse mpf-check -z=<x> and --zip=<x>:
  MPF takes a flag written as flag=anything as the flag, so even --zip=false
  turned log compression on. A later --no-zip now counts, as it does in MPF.
- Rewrite mpf-cli(1), mpf-check(1) and mpf-gui(1) for this MPF: they still
  described MPF 3.8.3, with wrong synopses, options, dumper lists, config
  location and install commands. mpf-check(1) lists the options the program
  parses, which differ from its own help text.

* Thu Nov 19 2026 gmipf <gmipf64@gmail.com> - 3.11.1~20261119040732.6daa0e50-1
- Automated rolling-snapshot sync to upstream MPF commit 6daa0e50
  (rolling tag, published 20261119040732 UTC); Release reset to 1.

* Thu Nov 19 2026 gmipf <gmipf64@gmail.com> - 3.11.1~20261119021344.52ba0a19-1
- Automated rolling-snapshot sync to upstream MPF commit 52ba0a19
  (rolling tag, published 20261119021344 UTC); Release reset to 1.

* Wed Nov 18 2026 gmipf <gmipf64@gmail.com> - 3.11.1~20261118181857.6eaa9511-2
- Ship bash completions for mpf-cli and mpf-check, generated from the MPF
  source at 6eaa9511 by scripts/completions/gen.py: the system and media-type
  codes, the dumping programs and the options, also those the help text does
  not list.

* Wed Nov 18 2026 gmipf <gmipf64@gmail.com> - 3.11.1~20261118181857.6eaa9511-1
- Automated rolling-snapshot sync to upstream MPF commit 6eaa9511
  (rolling tag, published 20261118181857 UTC); Release reset to 1.

* Wed Nov 18 2026 gmipf <gmipf64@gmail.com> - 3.11.1~20261118014430.05fdb761-1
- Automated rolling-snapshot sync to upstream MPF commit 05fdb761
  (rolling tag, published 20261118014430 UTC); Release reset to 1.

* Tue Nov 17 2026 gmipf <gmipf64@gmail.com> - 3.11.1~20261117144819.737d4bce-1
- Automated rolling-snapshot sync to upstream MPF commit 737d4bce
  (rolling tag, published 20261117144819 UTC); Release reset to 1.

* Tue Nov 17 2026 gmipf <gmipf64@gmail.com> - 3.11.1~20261117133608.938030d8-1
- Automated rolling-snapshot sync to upstream MPF commit 938030d8
  (rolling tag, published 20261117133608 UTC); Release reset to 1.

* Tue Nov 17 2026 gmipf <gmipf64@gmail.com> - 3.11.1~20261116200713.fa305478-4
- Check each of the six upstream zips against its sha256, taken from
  MPF's own build of this commit, before unpacking: MPF moves its
  rolling tag before it uploads, and a rebuild after MPF moved on would
  package newer zips under this version.

* Tue Nov 17 2026 gmipf <gmipf64@gmail.com> - 3.11.1~20261116200713.fa305478-3
- Wrappers: below glibc 2.34 (Enterprise Linux 8) keep log compression off
  and refuse to run MPF on a log archive (*_logs.zip), named or lying next
  to the input. The libGrindCore MPF bundles for these archives needs glibc
  2.34; without it MPF leaves an empty archive, or extracts every file as
  0 bytes over the logs in the folder and reports success. The config is now always $HOME/.config/mpf,
  the one MPF reads (it ignores XDG_CONFIG_HOME). The wrapper heredoc is
  generated from the Debian template (scripts/mpf-wrapper-sync.py).

* Tue Nov 17 2026 gmipf <gmipf64@gmail.com> - 3.11.1~20261116200713.fa305478-2
- Repackage the net11.0 debug zips (new %%global mpfnet/mpfcfg): since
  2026-11-13 MPF rolling carries no other Linux build, and the net10.0
  release zips this recipe named are gone. Tagged releases are no way
  out: none of them has a Linux GUI.

* Mon Nov 16 2026 gmipf <gmipf64@gmail.com> - 3.11.1~20261116200713.fa305478-1
- Automated rolling-snapshot sync to upstream MPF commit fa305478
  (rolling tag, published 20261116200713 UTC); Release reset to 1.

* Mon Nov 16 2026 gmipf <gmipf64@gmail.com> - 3.11.1~20261115231319.4b700147-1
- Automated rolling-snapshot sync to upstream MPF commit 4b700147
  (rolling tag, published 20261115231319 UTC); Release reset to 1.

* Sun Nov 15 2026 gmipf <gmipf64@gmail.com> - 3.11.1~20261115182224.0865f00d-1
- Automated rolling-snapshot sync to upstream MPF commit 0865f00d
  (rolling tag, published 20261115182224 UTC); Release reset to 1.

* Sun Nov 15 2026 gmipf <gmipf64@gmail.com> - 3.11.1~20261115135914.82114429-1
- Automated rolling-snapshot sync to upstream MPF commit 82114429
  (rolling tag, published 20261115135914 UTC); Release reset to 1.

* Fri Nov 13 2026 gmipf <gmipf64@gmail.com> - 3.11.1~20261113193758.040e4054-1
- Automated rolling-snapshot sync to upstream MPF commit 040e4054
  (rolling tag, published 20261113193758 UTC); Release reset to 1.

* Fri Nov 13 2026 gmipf <gmipf64@gmail.com> - 3.11.1~20261113154220.e7a01086-1
- Automated rolling-snapshot sync to upstream MPF commit e7a01086
  (rolling tag, published 20261113154220 UTC); Release reset to 1.

* Fri Nov 13 2026 gmipf <gmipf64@gmail.com> - 3.11.1~20261113100222.6415e2bd-1
- Automated rolling-snapshot sync to upstream MPF commit 6415e2bd
  (rolling tag, published 20261113100222 UTC); Release reset to 1.

* Fri Nov 13 2026 gmipf <gmipf64@gmail.com> - 3.11.1~20261112224320.680d8f7e-1
- Automated rolling-snapshot sync to upstream MPF commit 680d8f7e
  (rolling tag, published 20261112224320 UTC); Release reset to 1.

* Thu Nov 12 2026 gmipf <gmipf64@gmail.com> - 3.11.1~20261112102953.0914d659-1
- Automated rolling-snapshot sync to upstream MPF commit 0914d659
  (rolling tag, published 20261112102953 UTC); Release reset to 1.

* Wed Nov 04 2026 gmipf <gmipf64@gmail.com> - 3.11.1~20261104140404.12e916b5-1
- Automated rolling-snapshot sync to upstream MPF commit 12e916b5
  (rolling tag, published 20261104140404 UTC); Release reset to 1.

* Wed Nov 04 2026 gmipf <gmipf64@gmail.com> - 3.11.1~20261104024913.07954587-1
- Automated rolling-snapshot sync to upstream MPF commit 07954587
  (rolling tag, published 20261104024913 UTC); Release reset to 1.

* Wed Nov 04 2026 gmipf <gmipf64@gmail.com> - 3.11.1~20261104013822.48245d48-1
- Automated rolling-snapshot sync to upstream MPF commit 48245d48
  (rolling tag, published 20261104013822 UTC); Release reset to 1.

* Tue Nov 03 2026 gmipf <gmipf64@gmail.com> - 3.11.1~20261103132508.3f27ee51-1
- Automated rolling-snapshot sync to upstream MPF commit 3f27ee51
  (rolling tag, published 20261103132508 UTC); Release reset to 1.

* Tue Nov 03 2026 gmipf <gmipf64@gmail.com> - 3.11.1~20261102232545.bafdca4b-1
- Automated rolling-snapshot sync to upstream MPF commit bafdca4b
  (rolling tag, published 20261102232545 UTC); Release reset to 1.

* Mon Nov 02 2026 gmipf <gmipf64@gmail.com> - 3.11.1~20261102124445.c4f4ba7f-1
- Automated rolling-snapshot sync to upstream MPF commit c4f4ba7f
  (rolling tag, published 20261102124445 UTC); Release reset to 1.

* Mon Nov 02 2026 gmipf <gmipf64@gmail.com> - 3.11.1~20261102021800.766fd9fc-1
- Automated rolling-snapshot sync to upstream MPF commit 766fd9fc
  (rolling tag, published 20261102021800 UTC); Release reset to 1.

* Sun Nov 01 2026 gmipf <gmipf64@gmail.com> - 3.11.1~20261101212803.2192a228-1
- Automated rolling-snapshot sync to upstream MPF commit 2192a228
  (rolling tag, published 20261101212803 UTC); Release reset to 1.

* Sun Nov 01 2026 gmipf <gmipf64@gmail.com> - 3.11.1~20261101193903.9b953d82-1
- Automated rolling-snapshot sync to upstream MPF commit 9b953d82
  (rolling tag, published 20261101193903 UTC); Release reset to 1.

* Wed Oct 28 2026 gmipf <gmipf64@gmail.com> - 3.11.1~20261028181010.a0a844a5-1
- Automated rolling-snapshot sync to upstream MPF commit a0a844a5
  (rolling tag, published 20261028181010 UTC); Release reset to 1.

* Wed Oct 28 2026 gmipf <gmipf64@gmail.com> - 3.11.1~20261028120348.f0efac26-1
- Automated rolling-snapshot sync to upstream MPF commit f0efac26
  (rolling tag, published 20261028120348 UTC); Release reset to 1.

* Tue Oct 27 2026 gmipf <gmipf64@gmail.com> - 3.11.1~20261027172934.ab33ad28-1
- Automated rolling-snapshot sync to upstream MPF commit ab33ad28
  (rolling tag, published 20261027172934 UTC); Release reset to 1.

* Tue Oct 27 2026 gmipf <gmipf64@gmail.com> - 3.11.1~20261027161240.6d7c6ea9-1
- Automated rolling-snapshot sync to upstream MPF commit 6d7c6ea9
  (rolling tag, published 20261027161240 UTC); Release reset to 1.

* Mon Oct 26 2026 gmipf <gmipf64@gmail.com> - 3.11.1~20261026183847.93c91bd1-1
- Automated rolling-snapshot sync to upstream MPF commit 93c91bd1
  (rolling tag, published 20261026183847 UTC); Release reset to 1.

* Mon Oct 26 2026 gmipf <gmipf64@gmail.com> - 3.11.1~20261026130731.e337c0ee-1
- Automated rolling-snapshot sync to upstream MPF commit e337c0ee
  (rolling tag, published 20261026130731 UTC); Release reset to 1.

* Mon Oct 26 2026 gmipf <gmipf64@gmail.com> - 3.11.1~20261026024806.f727c519-1
- Automated rolling-snapshot sync to upstream MPF commit f727c519
  (rolling tag, published 20261026024806 UTC); Release reset to 1.

* Tue Oct 20 2026 gmipf <gmipf64@gmail.com> - 3.11.1~20261020034403.18cc680a-1
- Automated rolling-snapshot sync to upstream MPF commit 18cc680a
  (rolling tag, published 20261020034403 UTC); Release reset to 1.

* Mon Oct 19 2026 gmipf <gmipf64@gmail.com> - 3.11.1~20261019002242.a6d3d4b8-1
- Automated rolling-snapshot sync to upstream MPF commit a6d3d4b8
  (rolling tag, published 20261019002242 UTC); Release reset to 1.

* Sun Oct 18 2026 gmipf <gmipf64@gmail.com> - 3.11.1~20261018154116.73a2ff72-1
- Automated rolling-snapshot sync to upstream MPF commit 73a2ff72
  (rolling tag, published 20261018154116 UTC); Release reset to 1.

* Sun Oct 18 2026 gmipf <gmipf64@gmail.com> - 3.11.1~20261018132556.c8fe80df-1
- Automated rolling-snapshot sync to upstream MPF commit c8fe80df
  (rolling tag, published 20261018132556 UTC); Release reset to 1.

* Sun Oct 18 2026 gmipf <gmipf64@gmail.com> - 3.11.1~20261018025300.a6370de1-1
- Automated rolling-snapshot sync to upstream MPF commit a6370de1
  (rolling tag, published 20261018025300 UTC); Release reset to 1.

* Sun Oct 18 2026 gmipf <gmipf64@gmail.com> - 3.11.1~20261018013223.d13d24da-1
- Automated rolling-snapshot sync to upstream MPF commit d13d24da
  (rolling tag, published 20261018013223 UTC); Release reset to 1.

* Sat Oct 17 2026 gmipf <gmipf64@gmail.com> - 3.11.1~20261017223935.fabf5d3f-1
- Automated rolling-snapshot sync to upstream MPF commit fabf5d3f
  (rolling tag, published 20261017223935 UTC); Release reset to 1.

* Sat Oct 17 2026 gmipf <gmipf64@gmail.com> - 3.11.1~20261017130648.cb5f3976-1
- Automated rolling-snapshot sync to upstream MPF commit cb5f3976
  (rolling tag, published 20261017130648 UTC); Release reset to 1.

* Sat Oct 17 2026 gmipf <gmipf64@gmail.com> - 3.11.0~20261016235810.0f1b36c4-1
- Automated rolling-snapshot sync to upstream MPF commit 0f1b36c4
  (rolling tag, published 20261016235810 UTC); Release reset to 1.

* Fri Oct 16 2026 gmipf <gmipf64@gmail.com> - 3.11.0~20261016164245.65f4e5de-1
- Automated rolling-snapshot sync to upstream MPF commit 65f4e5de
  (rolling tag, published 20261016164245 UTC); Release reset to 1.

* Fri Oct 16 2026 gmipf <gmipf64@gmail.com> - 3.11.0~20261016013820.67c4e105-1
- Automated rolling-snapshot sync to upstream MPF commit 67c4e105
  (rolling tag, published 20261016013820 UTC); Release reset to 1.

* Thu Oct 15 2026 gmipf <gmipf64@gmail.com> - 3.11.0~20261015020435.f0fe4b0e-1
- Automated rolling-snapshot sync to upstream MPF commit f0fe4b0e
  (rolling tag, published 20261015020435 UTC); Release reset to 1.

* Wed Oct 14 2026 gmipf <gmipf64@gmail.com> - 3.11.0~20261014174006.5ff7a7d6-1
- Automated rolling-snapshot sync to upstream MPF commit 5ff7a7d6
  (rolling tag, published 20261014174006 UTC); Release reset to 1.

* Wed Oct 14 2026 gmipf <gmipf64@gmail.com> - 3.11.0~20261014132400.9692264f-1
- Automated rolling-snapshot sync to upstream MPF commit 9692264f
  (rolling tag, published 20261014132400 UTC); Release reset to 1.

* Tue Oct 13 2026 gmipf <gmipf64@gmail.com> - 3.11.0~20261013160548.c97cda44-2
- DreamdumpPath is seeded as the bare name `dreamdump` again: MPF fixed its
  CLI (SabreTools/MPF#1043, in c97cda44), which stored the resolved Dreamdump
  path in AaruPath. The /usr/bin/dreamdump seed and the migration of the old
  bare seed are gone; configs that already hold /usr/bin/dreamdump keep it,
  which stays valid.

* Tue Oct 13 2026 gmipf <gmipf64@gmail.com> - 3.11.0~20261013160548.c97cda44-1
- Automated rolling-snapshot sync to upstream MPF commit c97cda44
  (rolling tag, published 20261013160548 UTC); Release reset to 1.

* Tue Oct 13 2026 gmipf <gmipf64@gmail.com> - 3.11.0~20261012235911.1064071b-2
- DreamdumpPath is seeded as /usr/bin/dreamdump, and the bare name we seeded
  since 2026-10-12 is migrated: MPF's CLI stores the resolved Dreamdump path in
  AaruPath, so a bare name fails with "does not exist" (measured). Temporary;
  watch-mpf-rolling turns red once MPF ships the fix.

* Tue Oct 13 2026 gmipf <gmipf64@gmail.com> - 3.11.0~20261012235911.1064071b-1
- Automated rolling-snapshot sync to upstream MPF commit 1064071b
  (rolling tag, published 20261012235911 UTC); Release reset to 1.

* Mon Oct 12 2026 gmipf <gmipf64@gmail.com> - 3.11.0~20261012203226.fa17a1c9-1
- Automated rolling-snapshot sync to upstream MPF commit fa17a1c9
  (rolling tag, published 20261012203226 UTC); Release reset to 1.

* Mon Oct 12 2026 gmipf <gmipf64@gmail.com> - 3.11.0~20261012145534.8df12827-2
- Recommend dreamdump and seed/heal DreamdumpPath in the wrappers, like the
  other three dumper paths. MPF starts dreamdump itself since July 2026; its
  default path (Programs/Dreamdump/dreamdump, relative to the bundle) never
  exists in a /usr-tree install, so choosing Dreamdump in MPF found nothing.

* Mon Oct 12 2026 gmipf <gmipf64@gmail.com> - 3.11.0~20261012145534.8df12827-1
- Automated rolling-snapshot sync to upstream MPF commit 8df12827
  (rolling tag, published 20261012145534 UTC); Release reset to 1.

* Mon Oct 12 2026 gmipf <gmipf64@gmail.com> - 3.10.0~20261012025530.9374a7d6-1
- Automated rolling-snapshot sync to upstream MPF commit 9374a7d6
  (rolling tag, published 20261012025530 UTC); Release reset to 1.

* Fri Oct 09 2026 gmipf <gmipf64@gmail.com> - 3.10.0~20261009010246.2f09ccd2-1
- Automated rolling-snapshot sync to upstream MPF commit 2f09ccd2
  (rolling tag, published 20261009010246 UTC); Release reset to 1.

* Mon Oct 05 2026 gmipf <gmipf64@gmail.com> - 3.10.0~20261005173957.bade5871-1
- Automated rolling-snapshot sync to upstream MPF commit bade5871
  (rolling tag, published 20261005173957 UTC); Release reset to 1.

* Mon Oct 05 2026 gmipf <gmipf64@gmail.com> - 3.10.0~20261005153644.f78a628b-1
- Automated rolling-snapshot sync to upstream MPF commit f78a628b
  (rolling tag, published 20261005153644 UTC); Release reset to 1.

* Mon Oct 05 2026 gmipf <gmipf64@gmail.com> - 3.10.0~20261005002313.cff0645d-1
- Automated rolling-snapshot sync to upstream MPF commit cff0645d
  (rolling tag, published 20261005002313 UTC); Release reset to 1.

* Sat Oct 03 2026 gmipf <gmipf64@gmail.com> - 3.10.0~20261003183705.e3116f0d-1
- Automated rolling-snapshot sync to upstream MPF commit e3116f0d
  (rolling tag, published 20261003183705 UTC); Release reset to 1.

* Wed Sep 30 2026 gmipf <gmipf64@gmail.com> - 3.10.0~20260929220436.3ac3a939-1
- Automated rolling-snapshot sync to upstream MPF commit 3ac3a939
  (rolling tag, published 20260929220436 UTC); Release reset to 1.

* Wed Sep 23 2026 gmipf <gmipf64@gmail.com> - 3.10.0~20260923004626.bbf71ea2-1
- Automated rolling-snapshot sync to upstream MPF commit bbf71ea2
  (rolling tag, published 20260923004626 UTC); Release reset to 1.

* Mon Sep 21 2026 gmipf <gmipf64@gmail.com> - 3.10.0~20260921135147.cefe7751-1
- Automated rolling-snapshot sync to upstream MPF commit cefe7751
  (rolling tag, published 20260921135147 UTC); Release reset to 1.

* Sat Sep 12 2026 gmipf <gmipf64@gmail.com> - 3.10.0~20260912160720.32762bf7-1
- Automated rolling-snapshot sync to upstream MPF commit 32762bf7
  (rolling tag, published 20260912160720 UTC); Release reset to 1.

* Thu Sep 10 2026 gmipf <gmipf64@gmail.com> - 3.10.0~20260910141703.066946d7-1
- Automated rolling-snapshot sync to upstream MPF commit 066946d7
  (rolling tag, published 20260910141703 UTC); Release reset to 1.

* Thu Sep 10 2026 gmipf <gmipf64@gmail.com> - 3.10.0~20260910022552.be34fedd-1
- Automated rolling-snapshot sync to upstream MPF commit be34fedd
  (rolling tag, published 20260910022552 UTC); Release reset to 1.

* Tue Sep 08 2026 gmipf <gmipf64@gmail.com> - 3.10.0~20260908115600.1449d5f3-1
- Automated rolling-snapshot sync to upstream MPF commit 1449d5f3
  (rolling tag, published 20260908115600 UTC); Release reset to 1.

* Mon Sep 07 2026 gmipf <gmipf64@gmail.com> - 3.9.0~20260907234417.d2a741ac-1
- Automated rolling-snapshot sync to upstream MPF commit d2a741ac
  (rolling tag, published 20260907234417 UTC); Release reset to 1.

* Mon Sep 07 2026 gmipf <gmipf64@gmail.com> - 3.9.0~20260907212715.00de9ad7-1
- Automated rolling-snapshot sync to upstream MPF commit 00de9ad7
  (rolling tag, published 20260907212715 UTC); Release reset to 1.

* Fri Sep 04 2026 gmipf <gmipf64@gmail.com> - 3.9.0~20260904133405.11f6c4dd-1
- Automated rolling-snapshot sync to upstream MPF commit 11f6c4dd
  (rolling tag, published 20260904133405 UTC); Release reset to 1.

* Tue Sep 01 2026 gmipf <gmipf64@gmail.com> - 3.9.0~20260901132946.16ada189-1
- Automated rolling-snapshot sync to upstream MPF commit 16ada189
  (rolling tag, published 20260901132946 UTC); Release reset to 1.

* Mon Aug 31 2026 gmipf <gmipf64@gmail.com> - 3.9.0~20260831175211.a96af999-1
- Automated rolling-snapshot sync to upstream MPF commit a96af999
  (rolling tag, published 20260831175211 UTC); Release reset to 1.

* Sat Aug 29 2026 gmipf <gmipf64@gmail.com> - 3.9.0~20260829132227.c4ec7d61-1
- Automated rolling-snapshot sync to upstream MPF commit c4ec7d61
  (rolling tag, published 20260829132227 UTC); Release reset to 1.

* Fri Aug 28 2026 gmipf <gmipf64@gmail.com> - 3.9.0~20260828175833.39ff0f55-1
- Automated rolling-snapshot sync to upstream MPF commit 39ff0f55
  (rolling tag, published 20260828175833 UTC); Release reset to 1.

* Sun Aug 02 2026 gmipf <gmipf64@gmail.com> - 3.9.0~20260802031108.52b416af-1
- Automated rolling-snapshot sync to upstream MPF commit 52b416af
  (rolling tag, published 20260802031108 UTC); Release reset to 1.

* Sat Aug 01 2026 gmipf <gmipf64@gmail.com> - 3.9.0~20260801184626.7d262ae5-1
- Automated rolling-snapshot sync to upstream MPF commit 7d262ae5
  (rolling tag, published 20260801184626 UTC); Release reset to 1.

* Sat Aug 01 2026 gmipf <gmipf64@gmail.com> - 3.9.0~20260801041056.036100d8-1
- Automated rolling-snapshot sync to upstream MPF commit 036100d8
  (rolling tag, published 20260801041056 UTC); Release reset to 1.

* Fri Jul 31 2026 gmipf <gmipf64@gmail.com> - 3.9.0~20260731160924.512561ed-1
- Automated rolling-snapshot sync to upstream MPF commit 512561ed
  (rolling tag, published 20260731160924 UTC); Release reset to 1.

* Fri Jul 31 2026 gmipf <gmipf64@gmail.com> - 3.8.3~20260731015546.6db6a2c0-1
- Automated rolling-snapshot sync to upstream MPF commit 6db6a2c0
  (rolling tag, published 20260731015546 UTC); Release reset to 1.

* Tue Jul 28 2026 gmipf <gmipf64@gmail.com> - 3.8.3~20260728164439.574ed2c6-1
- Automated rolling-snapshot sync to upstream MPF commit 574ed2c6
  (rolling tag, published 20260728164439 UTC); Release reset to 1.

* Tue Jul 28 2026 gmipf <gmipf64@gmail.com> - 3.8.3~20260728133430.9e7f7e9b-1
- Automated rolling-snapshot sync to upstream MPF commit 9e7f7e9b
  (rolling tag, published 20260728133430 UTC); Release reset to 1.

* Mon Jul 27 2026 gmipf <gmipf64@gmail.com> - 3.8.3~20260727154509.d922e1da-1
- Automated rolling-snapshot sync to upstream MPF commit d922e1da
  (rolling tag, published 20260727154509 UTC); Release reset to 1.

* Mon Jul 27 2026 gmipf <gmipf64@gmail.com> - 3.8.3~20260727005703.d996667a-1
- Automated rolling-snapshot sync to upstream MPF commit d996667a
  (rolling tag, published 20260727005703 UTC); Release reset to 1.

* Sun Jul 26 2026 gmipf <gmipf64@gmail.com> - 3.8.3~20260726165639.479e5772-1
- Automated rolling-snapshot sync to upstream MPF commit 479e5772
  (rolling tag, published 20260726165639 UTC); Release reset to 1.

* Sun Jul 26 2026 gmipf <gmipf64@gmail.com> - 3.8.3~20260726162059.26438d8e-1
- Automated rolling-snapshot sync to upstream MPF commit 26438d8e
  (rolling tag, published 20260726162059 UTC); Release reset to 1.

* Sun Jul 26 2026 gmipf <gmipf64@gmail.com> - 3.8.3~20260726154500.045878b0-1
- Automated rolling-snapshot sync to upstream MPF commit 045878b0
  (rolling tag, published 20260726154500 UTC); Release reset to 1.

* Sun Jul 26 2026 gmipf <gmipf64@gmail.com> - 3.8.3~20260726043053.1e96147e-1
- Automated rolling-snapshot sync to upstream MPF commit 1e96147e
  (rolling tag, published 20260726043053 UTC); Release reset to 1.

* Sat Jul 25 2026 gmipf <gmipf64@gmail.com> - 3.8.3~20260725210714.7c0a426a-1
- Automated rolling-snapshot sync to upstream MPF commit 7c0a426a
  (rolling tag, published 20260725210714 UTC); Release reset to 1.

* Sat Jul 25 2026 gmipf <gmipf64@gmail.com> - 3.8.3~20260725174402.b057aa37-1
- Automated rolling-snapshot sync to upstream MPF commit b057aa37
  (rolling tag, published 20260725174402 UTC); Release reset to 1.

* Sat Jul 25 2026 gmipf <gmipf64@gmail.com> - 3.8.3~20260725135718.0435c89b-1
- Automated rolling-snapshot sync to upstream MPF commit 0435c89b
  (rolling tag, published 20260725135718 UTC); Release reset to 1.

* Sat Jul 25 2026 gmipf <gmipf64@gmail.com> - 3.8.3~20260725000844.f671c661-1
- Automated rolling-snapshot sync to upstream MPF commit f671c661
  (rolling tag, published 20260725000844 UTC); Release reset to 1.

* Fri Jul 24 2026 gmipf <gmipf64@gmail.com> - 3.8.3~20260724234123.5c736f88-1
- Automated rolling-snapshot sync to upstream MPF commit 5c736f88
  (rolling tag, published 20260724234123 UTC); Release reset to 1.

* Fri Jul 24 2026 gmipf <gmipf64@gmail.com> - 3.8.3~20260724222934.2cc88b1c-1
- Automated rolling-snapshot sync to upstream MPF commit 2cc88b1c
  (rolling tag, published 20260724222934 UTC); Release reset to 1.

* Fri Jul 24 2026 gmipf <gmipf64@gmail.com> - 3.8.3~20260724150633.a9425fab-1
- Automated rolling-snapshot sync to upstream MPF commit a9425fab
  (rolling tag, published 20260724150633 UTC); Release reset to 1.

* Fri Jul 24 2026 gmipf <gmipf64@gmail.com> - 3.8.3~20260724132502.e01984f7-1
- Automated rolling-snapshot sync to upstream MPF commit e01984f7
  (rolling tag, published 20260724132502 UTC); Release reset to 1.

* Wed Jul 22 2026 gmipf <gmipf64@gmail.com> - 3.8.3~20260722174504.175c1089-1
- Automated rolling-snapshot sync to upstream MPF commit 175c1089
  (rolling tag, published 20260722174504 UTC); Release reset to 1.

* Tue Jul 21 2026 gmipf <gmipf64@gmail.com> - 3.8.3~20260721132649.7f6aa4a3-1
- Automated rolling-snapshot sync to upstream MPF commit 7f6aa4a3
  (rolling tag, published 20260721132649 UTC); Release reset to 1.

* Sat Jul 18 2026 gmipf <gmipf64@gmail.com> - 3.8.3~20260717142924.2cb07a1a-2
- Add aarch64 (arm64) support. Bundle the upstream linux-arm64 release ZIPs of
  all three tools (Check, CLI, Avalonia) alongside the linux-x64 set and unzip
  the arch-matching trio in %%prep via %%ifarch; ExclusiveArch is now x86_64
  aarch64. packit builds ONE SRPM that COPR/OBS build across every arch chroot,
  so an arch-conditional Source: would bake one arch's binaries into the SRPM;
  bundling both sets is the only correct way. Both sets come from the same
  %%{rolltag}, so the rolling watcher picks them up together. arm64 ships
  UNTESTED -- no hardware drive-access proof exists for it; the repackaging path
  is architecture-neutral but this is deliberately not claimed as proven.

* Fri Jul 17 2026 gmipf <gmipf64@gmail.com> - 3.8.3~20260717142924.2cb07a1a-1
- Automated rolling-snapshot sync to upstream MPF commit 2cb07a1a
  (rolling tag, published 20260717142924 UTC); Release reset to 1.

* Fri Jul 17 2026 gmipf <gmipf64@gmail.com> - 3.8.3~20260717140939.19d13893-1
- Automated rolling-snapshot sync to upstream MPF commit 19d13893
  (rolling tag, published 20260717140939 UTC); Release reset to 1.

* Wed Jul 15 2026 gmipf <gmipf64@gmail.com> - 3.8.3~20260715133029.4c0f474a-1
- Automated rolling-snapshot sync to upstream MPF commit 4c0f474a
  (rolling tag, published 20260715133029 UTC); Release reset to 1.

* Tue Jul 14 2026 gmipf <gmipf64@gmail.com> - 3.8.3~20260714185251.c7a09574-1
- Automated rolling-snapshot sync to upstream MPF commit c7a09574
  (rolling tag, published 20260714185251 UTC); Release reset to 1.

* Tue Jul 14 2026 gmipf <gmipf64@gmail.com> - 3.8.3~20260714014450.252b3617-1
- Automated rolling-snapshot sync to upstream MPF commit 252b3617
  (rolling tag, published 20260714014450 UTC); Release reset to 1.

* Tue Jul 14 2026 gmipf <gmipf64@gmail.com> - 3.8.3~20260713172204.8602d4dd-2
- Point MPF at the PINNED redumper732 instead of the rolling `redumper`, in both
  the metadata (Recommends) and the config the wrapper seeds. b732 is the build
  MPF's publish-nix.sh bundles, so an MPF dump now runs the dumper build its
  upstream actually tested with.
- The pin exists even though the rolling package carries the very same build
  today. That equality is an accident of timing, not something to lean on: the
  rolling package moves, and the day redumper b733 lands, an MPF pointed at it
  would silently dump with a build it was never tested against -- MPF has no
  version check of any kind and would never say so. When MPF bundles a new build,
  a new redumper<N> is generated and MPF is repointed; scripts/status.sh goes red
  until that is done.

* Mon Jul 13 2026 gmipf <gmipf64@gmail.com> - 3.8.3~20260713172204.8602d4dd-1
- Automated rolling-snapshot sync to upstream MPF commit 8602d4dd
  (rolling tag, published 20260713172204 UTC); Release reset to 1.

* Mon Jul 13 2026 gmipf <gmipf64@gmail.com> - 3.8.3~20260713042509.813e8305-2
- Ship the launcher icon in all standard hicolor sizes. We had 32/64/128/256/512
  as five pre-rendered PNGs; the sizes a panel or dock actually asks for -- 16,
  22, 24, 48 -- were missing, so the desktop downscaled the 32 (or the 512) on
  the fly for every taskbar slot.
- Now ONE master (mpf-512.png) is kept in the repo and the rest is rendered at
  build time with a Lanczos filter. Five files that must stay in lockstep are
  five chances to update four of them. The dropped PNGs were plain downscales
  anyway -- measured (RMSE < 0.02 against a fresh resample) before removing them,
  so no hand-tuned artwork was lost.
- ImageMagick 7 renamed the CLI to `magick` and deprecated `convert`; EL8 still
  carries ImageMagick 6 with only `convert`. The spec picks whichever exists in
  the buildroot rather than assuming; both paths were mock-built (fedora-43 and
  epel-8) before this landed.
- %%install now fails the build if any icon size is missing or empty: a launcher
  that silently comes up blank is not something to find out after shipping.

* Mon Jul 13 2026 gmipf <gmipf64@gmail.com> - 3.8.3~20260713042509.813e8305-1
- Automated rolling-snapshot sync to upstream MPF commit 813e8305
  (rolling tag, published 20260713042509 UTC); Release reset to 1.

* Mon Jul 13 2026 gmipf <gmipf64@gmail.com> - 3.8.3~20260713002008.75a62a53-1
- Automated rolling-snapshot sync to upstream MPF commit 75a62a53
  (rolling tag, published 20260713002008 UTC); Release reset to 1.

* Sun Jul 12 2026 gmipf <gmipf64@gmail.com> - 3.8.3~20260712230315.2f3b511f-1
- Automated rolling-snapshot sync to upstream MPF commit 2f3b511f
  (rolling tag, published 20260712230315 UTC); Release reset to 1.

* Sun Jul 12 2026 gmipf <gmipf64@gmail.com> - 3.8.3~20260707133302.e1081655-2
- Drop cap_sys_rawio from all three MPF binaries. It made every file dialog
  in the GUI abort the process: a binary with file capabilities runs
  non-dumpable, so /proc/<pid>/root becomes root-owned, xdg-desktop-portal
  cannot identify the caller and answers "Portal operation not allowed:
  Unable to open /proc/<pid>/root". The Tmds.DBus exception escapes an
  async void click handler and kills MPF with SIGABRT. Measured on the same
  binary: capability set -> portal denies, capability removed -> portal
  accepts. The capability was never needed either -- MPF issues no raw SCSI
  (its protection scanner takes a filesystem path), and redumper / aaru /
  discimagecreator carry cap_sys_rawio on their own binaries, which the
  kernel grants at exec no matter who starts them. The package descriptions
  and manpages claimed otherwise; corrected.
- Wrappers now also seed and heal DefaultOutputPath. Upstream defaults it to
  the relative "ISO", which suits the portable Windows bundle but in a
  /usr-tree install resolves against the working directory, so dumps landed
  wherever the app was started from. It is now an absolute path under the
  user's home ($HOME/ISO); an absolute path the user picked is left alone.

* Tue Jul 07 2026 gmipf <gmipf64@gmail.com> - 3.8.3~20260707133302.e1081655-1
- Automated rolling-snapshot sync to upstream MPF commit e1081655
  (rolling tag, published 20260707133302 UTC); Release reset to 1.

* Mon Jul 06 2026 gmipf <gmipf64@gmail.com> - 3.8.3~20260706160143.afd616d9-1
- Automated rolling-snapshot sync to upstream MPF commit afd616d9
  (rolling tag, published 20260706160143 UTC); Release reset to 1.

* Mon Jul 06 2026 gmipf <gmipf64@gmail.com> - 3.8.2~20260706021400.78237d7d-1
- Automated rolling-snapshot sync to upstream MPF commit 78237d7d
  (rolling tag, published 20260706021400 UTC); Release reset to 1.

* Fri Jul 03 2026 gmipf <gmipf64@gmail.com> - 3.8.2~20260703023433.eb239b60-1
- Automated rolling-snapshot sync to upstream MPF commit eb239b60
  (rolling tag, published 20260703023433 UTC); Release reset to 1.
- Portability for openSUSE (Leap 15.6 + Tumbleweed) on check/cli/gui: the
  .NET runtime Requires are renamed under a %%if 0%%{?suse_version} guard
  (krb5-libs->krb5, openssl-libs->libopenssl3, zlib->libz1, libunwind by its
  stable soname since Leap ships `libunwind` and Tumbleweed `libunwind8`);
  `libicu` and `jq` stay portable. Fedora/EL names unchanged. All four
  subpackages install cleanly on both openSUSE chroots (verified via mock).

* Fri Jul 03 2026 gmipf <gmipf64@gmail.com> - 3.8.2~20260702213611.ce6113d1-1
- Automated rolling-snapshot sync to upstream MPF commit ce6113d1
  (rolling tag, published 20260702213611 UTC); Release reset to 1.

* Thu Jul 02 2026 gmipf <gmipf64@gmail.com> - 3.8.2~20260702131742.1b3bfc0f-1
- Automated rolling-snapshot sync to upstream MPF commit 1b3bfc0f
  (rolling tag, published 20260702131742 UTC); Release reset to 1.

* Thu Jul 02 2026 gmipf <gmipf64@gmail.com> - 3.8.2~20260702015612.47505972-1
- Automated rolling-snapshot sync to upstream MPF commit 47505972
  (rolling tag, published 20260702015612 UTC); Release reset to 1.

* Wed Jul 01 2026 gmipf <gmipf64@gmail.com> - 3.8.2~20260701144922.9fd7e26a-1
- Automated rolling-snapshot sync to upstream MPF commit 9fd7e26a
  (rolling tag, published 20260701144922 UTC); Release reset to 1.

* Wed Jul 01 2026 gmipf <gmipf64@gmail.com> - 3.8.1~20260701130057.d43cf539-1
- Automated rolling-snapshot sync to upstream MPF commit d43cf539
  (rolling tag, published 20260701130057 UTC); Release reset to 1.

* Wed Jul 01 2026 gmipf <gmipf64@gmail.com> - 3.8.1~20260701023402.e97d8081-1
- Automated rolling-snapshot sync to upstream MPF commit e97d8081
  (rolling tag, published 20260701023402 UTC); Release reset to 1.

* Tue Jun 30 2026 gmipf <gmipf64@gmail.com> - 3.8.1~20260630140234.3bb146a3-1
- Automated rolling-snapshot sync to upstream MPF commit 3bb146a3
  (rolling tag, published 20260630140234 UTC); Release reset to 1.

* Mon Jun 29 2026 gmipf <gmipf64@gmail.com> - 3.8.1~20260629155431.37cfe19b-1
- Automated rolling-snapshot sync to upstream MPF commit 37cfe19b
  (rolling tag, published 20260629155431 UTC); Release reset to 1.

* Mon Jun 29 2026 gmipf <gmipf64@gmail.com> - 3.8.1~20260629131442.fb2a801c-1
- Automated rolling-snapshot sync to upstream MPF commit fb2a801c
  (rolling tag, published 20260629131442 UTC); Release reset to 1.

* Mon Jun 29 2026 gmipf <gmipf64@gmail.com> - 3.8.1~20260628223204.0746a794-1
- Automated rolling-snapshot sync to upstream MPF commit 0746a794
  (rolling tag, published 20260628223204 UTC); Release reset to 1.

* Sun Jun 28 2026 gmipf <gmipf64@gmail.com> - 3.8.1~20260628033545.8e5dc324-1
- Automated rolling-snapshot sync to upstream MPF commit 8e5dc324
  (rolling tag, published 20260628033545 UTC); Release reset to 1.

* Sat Jun 27 2026 gmipf <gmipf64@gmail.com> - 3.8.1~20260627014238.df6ae589-1
- Automated rolling-snapshot sync to upstream MPF commit df6ae589
  (rolling tag, published 20260627014238 UTC); Release reset to 1.

* Fri Jun 26 2026 gmipf <gmipf64@gmail.com> - 3.8.1~20260626192341.d906045f-1
- Automated rolling-snapshot sync to upstream MPF commit d906045f
  (rolling tag, published 20260626192341 UTC); Release reset to 1.

* Fri Jun 26 2026 gmipf <gmipf64@gmail.com> - 3.8.1~20260626125727.a0fbfb5c-1
- Automated rolling-snapshot sync to upstream MPF commit a0fbfb5c
  (rolling tag, published 20260626125727 UTC); Release reset to 1.

* Thu Jun 25 2026 gmipf <gmipf64@gmail.com> - 3.8.0~20260625023516.db43edbe-1
- Automated rolling-snapshot sync to upstream MPF commit db43edbe
  (rolling tag, published 20260625023516 UTC); Release reset to 1.

* Wed Jun 24 2026 gmipf <gmipf64@gmail.com> - 3.8.0~20260624155942.eee55902-1
- Automated rolling-snapshot sync to upstream MPF commit eee55902
  (rolling tag, published 20260624155942 UTC); Release reset to 1.

* Wed Jun 24 2026 gmipf <gmipf64@gmail.com> - 3.8.0~20260623212849.ad3bc776-1
- Automated rolling-snapshot sync to upstream MPF commit ad3bc776
  (rolling tag, published 20260623212849 UTC); Release reset to 1.

* Tue Jun 23 2026 gmipf <gmipf64@gmail.com> - 3.8.0~20260623174911.81c5eeb2-1
- Automated rolling-snapshot sync to upstream MPF commit 81c5eeb2
  (rolling tag, published 20260623174911 UTC); Release reset to 1.

* Tue Jun 23 2026 gmipf <gmipf64@gmail.com> - 3.8.0~20260623125342.1ab35222-1
- Automated rolling-snapshot sync to upstream MPF commit 1ab35222
  (rolling tag, published 20260623125342 UTC); Release reset to 1.

* Tue Jun 23 2026 gmipf <gmipf64@gmail.com> - 3.7.1~20260623024737.440a2717-1
- Automated rolling-snapshot sync to upstream MPF commit 440a2717
  (rolling tag, published 20260623024737 UTC); Release reset to 1.

* Mon Jun 22 2026 gmipf <gmipf64@gmail.com> - 3.7.1~20260622182104.2799fb22-1
- Automated rolling-snapshot sync to upstream MPF commit 2799fb22
  (rolling tag, published 20260622182104 UTC); Release reset to 1.

* Mon Jun 22 2026 gmipf <gmipf64@gmail.com> - 3.7.1~20260622125926.c02d31a0-1
- Automated rolling-snapshot sync to upstream MPF commit c02d31a0
  (rolling tag, published 20260622125926 UTC); Release reset to 1.

* Sun Jun 21 2026 gmipf <gmipf64@gmail.com> - 3.7.1~20260621125605.0a87e1f1-1
- Automated rolling-snapshot sync to upstream MPF commit 0a87e1f1
  (rolling tag, published 20260621125605 UTC); Release reset to 1.

* Sun Jun 21 2026 gmipf <gmipf64@gmail.com> - 3.7.1~20260621041529.f4d50a4f-1
- Automated rolling-snapshot sync to upstream MPF commit f4d50a4f
  (rolling tag, published 20260621041529 UTC); Release reset to 1.

* Sun Jun 21 2026 gmipf <gmipf64@gmail.com> - 3.7.1~20260621032843.deb17867-1
- Automated rolling-snapshot sync to upstream MPF commit deb17867
  (rolling tag, published 20260621032843 UTC); Release reset to 1.

* Tue Jun 16 2026 gmipf <gmipf64@gmail.com> - 3.7.1~20260612220844.b16abc89-5
- Wrappers now also heal an existing config.json: any Aaru/DIC/Redumper
  Path entry that is missing or points to a non-existent file is reset
  to the canonical /usr/bin location at each launch. Other config keys
  are left untouched. The previous Release-4 seed-only-on-empty path
  missed configs already populated by an earlier MPF.Avalonia run with
  upstream's relative "Programs/Creator/..." defaults baked in.
- Add Requires: jq on check/cli/gui for the heal logic (atomic mktemp +
  mv write, jq parse failure is a no-op so a corrupt config never
  blocks launch).

* Mon Jun 15 2026 gmipf <gmipf64@gmail.com> - 3.7.1~20260612220844.b16abc89-2
- Phase 5: refactor single-binary mpf-check.spec into a multi-subpackage
  mpf.spec that builds mpf-check, mpf-cli and mpf-gui from one SRPM. The
  main `mpf` package is a meta-package pulling in all three.
- Add mpf-gui.desktop and hicolor icons (32 / 64 / 128 / 256 / 512,
  extracted from upstream MPF.UI/Images/Icon.ico).
- Add handwritten manpages for mpf-check, mpf-cli and mpf-gui.
- Drop bundled Programs/Creator/ from cli/gui zips; the Fedora package
  uses the system-installed redumper / aaru / discimagecreator via PATH.
- Recommends X11/XWayland runtime libs on mpf-gui (Avalonia 11.x has no
  native Wayland backend yet).
- Release bumped to 2 because the previously published mpf-check
  3.7.1~20260612220844.b16abc89-1 occupied -1; this refactor reuses the
  same snapshot identity. Watcher resets to -1 on the next SHA change.

* Mon Jun 15 2026 gmipf <gmipf64@gmail.com> - 3.7.1~20260612220844.b16abc89-1
- Migrate to tilde-style versioning (Version: 3.7.1~<UTC-TS>.<short-SHA>,
  Release: 1) to match the convention used on aaru: rolling snapshot
  identifier sits in Version after `~`, packaging iteration is the
  trailing -N of NEVRA.

* Sun Jun 14 2026 gmipf - 3.7.1-1
- Initial mpf-check standalone package, repackaging upstream rolling
  release.

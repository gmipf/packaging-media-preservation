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
# MPF moves the tag before it uploads, and the _service fetches again on every
# run, so a rebuild after MPF moved on would get newer zips under this version.
# %%prep fails on any other zip. Written by watch-mpf-rolling.yml through
# scripts/mpf-pins.py, together with the Fedora spec and debian/rules; lint.sh
# fails when the three differ.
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
Release:        0
Summary:        Media Preservation Frontend suite (mpf-check, mpf-cli, mpf-gui)

License:        MIT
URL:            https://github.com/SabreTools/MPF

# The three self-contained .NET ZIPs. OBS build roots are hermetic
# (no network), so these are fetched by the _service (download_files) from
# the constant `rolling` tag and committed as package sources.
Source0:        %{url}/releases/download/%{rolltag}/MPF.Check_%{mpfnet}_linux-x64_%{mpfcfg}.zip
Source1:        %{url}/releases/download/%{rolltag}/MPF.CLI_%{mpfnet}_linux-x64_%{mpfcfg}.zip
Source2:        %{url}/releases/download/%{rolltag}/MPF.Avalonia_%{mpfnet}_linux-x64_%{mpfcfg}.zip

# arm64 counterparts of Source0-2. OBS builds ONE package source across every
# enabled arch, so an arch-conditional Source: would commit only one arch's
# binaries; carrying both trios keeps the aarch64 build honest. The matching trio
# is unzipped in %%prep via %%ifarch. Same %%{rolltag} as the x64 set, so the
# _service fetches and the rolling watcher bumps both together. On the Debian
# lane they travel as Debtransform-Files extras swapped by debian/rules.
Source15:       %{url}/releases/download/%{rolltag}/MPF.Check_%{mpfnet}_linux-arm64_%{mpfcfg}.zip
Source16:       %{url}/releases/download/%{rolltag}/MPF.CLI_%{mpfnet}_linux-arm64_%{mpfcfg}.zip
Source17:       %{url}/releases/download/%{rolltag}/MPF.Avalonia_%{mpfnet}_linux-arm64_%{mpfcfg}.zip

# The recipe files below carry a URL for the same reason the upstream sources do:
# download_files fetches whatever a Source: names, and that is what keeps them OUT
# of _service. _service lives in OBS and only an `osc commit` can change it, so
# every file listed there would make it a function of our file list. See
# opensuse/redumper-mpf/redumper-mpf.spec for the measurement behind this.
Source3:        https://raw.githubusercontent.com/gmipf/packaging-media-preservation/main/opensuse/mpf/mpf-gui.desktop
# mpf-check(1) and mpf-cli(1) are templates: %%build runs Source9 on each
# binary, which puts the option list the binary prints (`man`) into the page.
# mpf-gui(1) is written by hand.
Source4:        https://raw.githubusercontent.com/gmipf/packaging-media-preservation/main/opensuse/mpf/mpf-check.1.in
Source5:        https://raw.githubusercontent.com/gmipf/packaging-media-preservation/main/opensuse/mpf/mpf-cli.1.in
Source6:        https://raw.githubusercontent.com/gmipf/packaging-media-preservation/main/opensuse/mpf/mpf-gui.1
Source9:        https://raw.githubusercontent.com/gmipf/packaging-media-preservation/main/opensuse/mpf/mpf-manpage.sh
# Bash completions, generated from the MPF source at %%{mpfsnap}'s commit
# (scripts/completions/gen.py). Recipe files like the ones above.
Source7:        https://raw.githubusercontent.com/gmipf/packaging-media-preservation/main/opensuse/mpf/mpf-check.bash-completion
Source8:        https://raw.githubusercontent.com/gmipf/packaging-media-preservation/main/opensuse/mpf/mpf-cli.bash-completion
# Older rpm configs (EL8) do not define %%{bash_completions_dir}; this is the
# path it stands for everywhere it does.
%{!?bash_completions_dir:%global bash_completions_dir %{_datadir}/bash-completion/completions}

# %%check runs the packaged binaries with it (mpf-build.sh selftest).
Source10:       https://raw.githubusercontent.com/gmipf/packaging-media-preservation/main/fedora/mpf/mpf-build.sh
# ONE icon master. The smaller hicolor sizes are rendered from it at build time
# (see %%install) instead of being committed here as pre-rendered copies: five
# files that have to be kept in lockstep are five chances to update four of them.
# Checked before dropping the others: mpf-32/64/128/256.png were plain downscales
# of this 512 (RMSE < 0.02 against a fresh Lanczos resample), not hand-tuned
# artwork -- so nothing is lost, and 16/22/24/48 are gained.
Source14:       https://raw.githubusercontent.com/gmipf/packaging-media-preservation/main/opensuse/mpf/mpf-512.png

Source99:       https://raw.githubusercontent.com/gmipf/packaging-media-preservation/main/opensuse/mpf/mpf-rpmlintrc

ExclusiveArch:  x86_64 aarch64
BuildRequires:  unzip
# Renders the hicolor icon sizes from Source14 (see %%install). On openSUSE the
# package is ImageMagick, same name as on Fedora/EL.
BuildRequires:  ImageMagick
# NOTE: deliberately NO permissions-framework profile here. MPF gets no
# cap_sys_rawio -- see the %%files section for why granting it breaks the GUI.
# hicolor-icon-theme owns /usr/share/icons/hicolor/**; it is a runtime Requires
# below, but it must ALSO be in the build root: openSUSE's 50-check-filelist
# post-build check fails the build on directories that no *installed* package
# owns, and it only sees BuildRequires. (Fedora does not run this check.)
BuildRequires:  hicolor-icon-theme
# %%build runs MPF.CLI and MPF.Check (see Source9). With invariant
# globalization they load nothing beyond glibc, libgcc_s and libstdc++
# (measured with LD_DEBUG, 2026-12-03), so %%build needs no ICU (%%check does).
BuildRequires:  libstdc++6
BuildRequires:  gawk
# %%check runs the three binaries: ICU for all of them, and libX11 and
# fontconfig for the GUI to get as far as opening the display.
BuildRequires:  libicu
BuildRequires:  libX11-6
BuildRequires:  libfontconfig1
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
Recommends:     redumper-mpf
Recommends:     aaru5
Recommends:     discimagecreator
Recommends:     dreamdump
# Avalonia 11.x ships only the X11 backend; on Wayland sessions the GUI runs
# through Xwayland.
#
# Expressed as SONAMEs rather than package names. These are weak deps and never
# enter the build root, so a wrong name breaks nothing loudly — it just silently
# resolves to nothing, which is what the fedora spellings (libX11, mesa-libGL,
# ...) did here: they do not exist on openSUSE, so a GUI install pulled none of
# them. Sonames are distro-agnostic and survive renames. Verified against the
# Leap 16.0 and Tumbleweed repodata: each is a real 64-bit Provides, coming from
# libX11-6, libICE6, libSM6, libXext6, libXi6, libXrandr2, libXcursor1,
# libglvnd, libfontconfig1 and libfreetype6. Note libGL.so.1 is provided by
# libglvnd, NOT by Mesa-libGL1.
Recommends:     libX11.so.6()(64bit)
Recommends:     libICE.so.6()(64bit)
Recommends:     libSM.so.6()(64bit)
Recommends:     libXext.so.6()(64bit)
Recommends:     libXi.so.6()(64bit)
Recommends:     libXrandr.so.2()(64bit)
Recommends:     libXcursor.so.1()(64bit)
Recommends:     libGL.so.1()(64bit)
Recommends:     libfontconfig.so.1()(64bit)
Recommends:     libfreetype.so.6()(64bit)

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
# unpacked. Both trios are checked: the package source carries both.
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
# CLI and GUI zips. The package relies on the system-installed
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
# deletes config.json.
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
# `magick` is ImageMagick 7's CLI; older ImageMagick 6 has only `convert`.
# Leap and Tumbleweed differ here, so pick whichever exists in the buildroot.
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

# DO NOT hand MPF a cap_sys_rawio profile (permissions.d + %%set_permissions).
# It is both unnecessary and harmful:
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
%files
# meta-package: no files, only Requires above

%files check
%{_bindir}/mpf-check
%attr(0755,root,root) %{_libdir}/mpf-check/MPF.Check
%dir %{_libdir}/mpf-check
%{_mandir}/man1/mpf-check.1*
%dir %{_datadir}/bash-completion
%dir %{bash_completions_dir}
%{bash_completions_dir}/mpf-check

%files cli
%{_bindir}/mpf-cli
%attr(0755,root,root) %{_libdir}/mpf-cli/MPF.CLI
%dir %{_libdir}/mpf-cli
%{_mandir}/man1/mpf-cli.1*
%dir %{_datadir}/bash-completion
%dir %{bash_completions_dir}
%{bash_completions_dir}/mpf-cli

%files gui
%{_bindir}/mpf-gui
%attr(0755,root,root) %{_libdir}/mpf-gui/MPF.Avalonia
%dir %{_libdir}/mpf-gui
%{_mandir}/man1/mpf-gui.1*
%{_datadir}/applications/mpf-gui.desktop
%{_datadir}/icons/hicolor/*/apps/mpf.png

%changelog
* Tue Dec 29 2026 gmipf <gmipf64@gmail.com> - 4.0.0~20261229204213.f08ef773-0
- Automated rolling-snapshot sync to upstream MPF commit f08ef773 (published 20261229204213 UTC).

* Tue Dec 29 2026 gmipf <gmipf64@gmail.com> - 4.0.0~20261228231023.46e058b6-0
- Automated rolling-snapshot sync to upstream MPF commit 46e058b6 (published 20261228231023 UTC).

* Mon Dec 28 2026 gmipf <gmipf64@gmail.com> - 4.0.0~20261228003108.53150fc7-0
- Automated rolling-snapshot sync to upstream MPF commit 53150fc7 (published 20261228003108 UTC).

* Fri Dec 25 2026 gmipf <gmipf64@gmail.com> - 4.0.0~20261225131828.764ca885-0
- Automated rolling-snapshot sync to upstream MPF commit 764ca885 (published 20261225131828 UTC).

* Thu Dec 24 2026 gmipf <gmipf64@gmail.com> - 3.12.0~20261224232208.dd92bbb6-0
- Automated rolling-snapshot sync to upstream MPF commit dd92bbb6 (published 20261224232208 UTC).

* Thu Dec 24 2026 gmipf <gmipf64@gmail.com> - 3.12.0~20261224014321.e91833d5-0
- Automated rolling-snapshot sync to upstream MPF commit e91833d5 (published 20261224014321 UTC).

* Wed Dec 23 2026 gmipf <gmipf64@gmail.com> - 3.12.0~20261223151122.b4d8e0c4-0
- mpf-gui.desktop: StartupWMClass=MPF, so GNOME shows MPF's icon for the running window instead of a gear.

* Wed Dec 23 2026 gmipf <gmipf64@gmail.com> - 3.12.0~20261223151122.b4d8e0c4-0
- Automated rolling-snapshot sync to upstream MPF commit b4d8e0c4 (published 20261223151122 UTC).

* Mon Dec 21 2026 gmipf <gmipf64@gmail.com> - 3.12.0~20261221024305.f650d773-0
- Automated rolling-snapshot sync to upstream MPF commit f650d773 (published 20261221024305 UTC).

* Sun Dec 20 2026 gmipf <gmipf64@gmail.com> - 3.12.0~20261220032553.80d6efc5-0
- Automated rolling-snapshot sync to upstream MPF commit 80d6efc5 (published 20261220032553 UTC).

* Tue Dec 15 2026 gmipf <gmipf64@gmail.com> - 3.12.0~20261215164934.19ce39d9-0
- Automated rolling-snapshot sync to upstream MPF commit 19ce39d9 (published 20261215164934 UTC).

* Thu Dec 10 2026 gmipf <gmipf64@gmail.com> - 3.12.0~20261210135644.401ed194-0
- Automated rolling-snapshot sync to upstream MPF commit 401ed194 (published 20261210135644 UTC).

* Mon Dec 07 2026 gmipf <gmipf64@gmail.com> - 3.12.0~20261207140007.5e8128c2-0
- Automated rolling-snapshot sync to upstream MPF commit 5e8128c2 (published 20261207140007 UTC).

* Fri Dec 04 2026 gmipf <gmipf64@gmail.com> - 3.12.0~20261204151229.c18e8700-0
- Automated rolling-snapshot sync to upstream MPF commit c18e8700 (published 20261204151229 UTC).

* Thu Dec 03 2026 gmipf <gmipf64@gmail.com> - 3.12.0~20261203180013.39b132d5-0
- Automated rolling-snapshot sync to upstream MPF commit 39b132d5 (published 20261203180013 UTC).

* Thu Dec 03 2026 gmipf <gmipf64@gmail.com> - 3.12.0~20261203011306.06590c11-0
- mpf-cli(1) and mpf-check(1) take their OPTIONS list from the packaged binaries at build time (MPF.CLI man, MPF.Check man), so it cannot fall behind them: the hand-written mpf-check(1) still listed --create-ird. The rest of each page stays written for the package. MPF.CLI's own list does not name -r/--retries, which the program takes (mpf-cli help lists it).

* Thu Dec 03 2026 gmipf <gmipf64@gmail.com> - 3.12.0~20261203011306.06590c11-0
- Automated rolling-snapshot sync to upstream MPF commit 06590c11 (published 20261203011306 UTC).

* Wed Dec 02 2026 gmipf <gmipf64@gmail.com> - 3.12.0~20261202182905.c63b0040-0
- Automated rolling-snapshot sync to upstream MPF commit c63b0040 (published 20261202182905 UTC).

* Wed Dec 02 2026 gmipf <gmipf64@gmail.com> - 3.12.0~20261202005651.74d2aedf-0
- Automated rolling-snapshot sync to upstream MPF commit 74d2aedf (published 20261202005651 UTC).

* Wed Dec 02 2026 gmipf <gmipf64@gmail.com> - 3.12.0~20261201235754.f1d66770-0
- Automated rolling-snapshot sync to upstream MPF commit f1d66770 (published 20261201235754 UTC).

* Tue Dec 01 2026 gmipf <gmipf64@gmail.com> - 3.12.0~20261201190327.51bd9a3f-0
- Automated rolling-snapshot sync to upstream MPF commit 51bd9a3f (published 20261201190327 UTC).

* Tue Dec 01 2026 gmipf <gmipf64@gmail.com> - 3.12.0~20261201172238.f9a59f79-0
- Automated rolling-snapshot sync to upstream MPF commit f9a59f79 (published 20261201172238 UTC).

* Tue Dec 01 2026 gmipf <gmipf64@gmail.com> - 3.12.0~20261201030606.3cbbc25c-0
- Automated rolling-snapshot sync to upstream MPF commit 3cbbc25c (published 20261201030606 UTC).

* Mon Nov 30 2026 gmipf <gmipf64@gmail.com> - 3.12.0~20261130003635.b7910da3-0
- Automated rolling-snapshot sync to upstream MPF commit b7910da3 (published 20261130003635 UTC).

* Sun Nov 29 2026 gmipf <gmipf64@gmail.com> - 3.12.0~20261129231413.7950088e-0
- Automated rolling-snapshot sync to upstream MPF commit 7950088e (published 20261129231413 UTC).

* Sun Nov 29 2026 gmipf <gmipf64@gmail.com> - 3.12.0~20261129052558.c9a90a7a-0
- Automated rolling-snapshot sync to upstream MPF commit c9a90a7a (published 20261129052558 UTC).

* Sun Nov 29 2026 gmipf <gmipf64@gmail.com> - 3.12.0~20261128224806.3737ebb7-0
- Automated rolling-snapshot sync to upstream MPF commit 3737ebb7 (published 20261128224806 UTC).

* Sat Nov 28 2026 gmipf <gmipf64@gmail.com> - 3.12.0~20261128154713.3ff986fc-0
- Automated rolling-snapshot sync to upstream MPF commit 3ff986fc (published 20261128154713 UTC).

* Fri Nov 27 2026 gmipf <gmipf64@gmail.com> - 3.12.0~20261127042343.b5574eab-0
- Automated rolling-snapshot sync to upstream MPF commit b5574eab (published 20261127042343 UTC).

* Thu Nov 26 2026 gmipf <gmipf64@gmail.com> - 3.12.0~20261125192105.c12e7601-0
- Automated rolling-snapshot sync to upstream MPF commit c12e7601 (published 20261125192105 UTC).

* Tue Nov 24 2026 gmipf <gmipf64@gmail.com> - 3.12.0~20261123234900.e88fc060-0
- Automated rolling-snapshot sync to upstream MPF commit e88fc060 (published 20261123234900 UTC).

* Mon Nov 23 2026 gmipf <gmipf64@gmail.com> - 3.12.0~20261123024734.9c82c961-0
- Automated rolling-snapshot sync to upstream MPF commit 9c82c961 (published 20261123024734 UTC).

* Fri Nov 20 2026 gmipf <gmipf64@gmail.com> - 3.11.1~20261120020520.4046b40f-0
- Automated rolling-snapshot sync to upstream MPF commit 4046b40f (published 20261120020520 UTC).

* Thu Nov 19 2026 gmipf <gmipf64@gmail.com> - 3.11.1~20261119141659.1217ed66-0
- Automated rolling-snapshot sync to upstream MPF commit 1217ed66 (published 20261119141659 UTC).

* Thu Nov 19 2026 gmipf <gmipf64@gmail.com> - 3.11.1~20261119040732.6daa0e50-0
- Below glibc 2.34 the wrappers also refuse mpf-check -z=<x> and --zip=<x>: MPF takes a flag written as flag=anything as the flag, so even --zip=false turned log compression on. A later --no-zip now counts, as it does in MPF.
- Rewrite mpf-cli(1), mpf-check(1) and mpf-gui(1) for this MPF: they still described MPF 3.8.3, with wrong synopses, options, dumper lists, config location and install commands. mpf-check(1) lists the options the program parses, which differ from its own help text.

* Thu Nov 19 2026 gmipf <gmipf64@gmail.com> - 3.11.1~20261119040732.6daa0e50-0
- Automated rolling-snapshot sync to upstream MPF commit 6daa0e50 (published 20261119040732 UTC).

* Thu Nov 19 2026 gmipf <gmipf64@gmail.com> - 3.11.1~20261119021344.52ba0a19-0
- Automated rolling-snapshot sync to upstream MPF commit 52ba0a19 (published 20261119021344 UTC).

* Wed Nov 18 2026 gmipf <gmipf64@gmail.com> - 3.11.1~20261118181857.6eaa9511-0
- Ship bash completions for mpf-cli and mpf-check, generated from the MPF source at 6eaa9511 by scripts/completions/gen.py: the system and media-type codes, the dumping programs and the options, also those the help text does not list.

* Wed Nov 18 2026 gmipf <gmipf64@gmail.com> - 3.11.1~20261118181857.6eaa9511-0
- Automated rolling-snapshot sync to upstream MPF commit 6eaa9511 (published 20261118181857 UTC).

* Wed Nov 18 2026 gmipf <gmipf64@gmail.com> - 3.11.1~20261118014430.05fdb761-0
- Automated rolling-snapshot sync to upstream MPF commit 05fdb761 (published 20261118014430 UTC).

* Tue Nov 17 2026 gmipf <gmipf64@gmail.com> - 3.11.1~20261117144819.737d4bce-0
- Automated rolling-snapshot sync to upstream MPF commit 737d4bce (published 20261117144819 UTC).

* Tue Nov 17 2026 gmipf <gmipf64@gmail.com> - 3.11.1~20261117133608.938030d8-0
- Automated rolling-snapshot sync to upstream MPF commit 938030d8 (published 20261117133608 UTC).

* Tue Nov 17 2026 gmipf <gmipf64@gmail.com> - 3.11.1~20261116200713.fa305478-0
- Check each of the six upstream zips against its sha256, taken from MPF's own build of this commit, before unpacking: MPF moves its rolling tag before it uploads, and a rebuild after MPF moved on would package newer zips under this version.

* Tue Nov 17 2026 gmipf <gmipf64@gmail.com> - 3.11.1~20261116200713.fa305478-0
- Wrappers: below glibc 2.34 keep log compression off and refuse to run MPF on a log archive (*_logs.zip), named or lying next to the input; the libGrindCore MPF bundles for them needs glibc 2.34. The config is now always $HOME/.config/mpf, the one MPF reads.

* Tue Nov 17 2026 gmipf <gmipf64@gmail.com> - 3.11.1~20261116200713.fa305478-0
- Repackage the net11.0 debug zips: since 2026-11-13 MPF rolling carries no other Linux build, and the net10.0 release zips are gone.

* Mon Nov 16 2026 gmipf <gmipf64@gmail.com> - 3.11.1~20261116200713.fa305478-0
- Automated rolling-snapshot sync to upstream MPF commit fa305478 (published 20261116200713 UTC).

* Mon Nov 16 2026 gmipf <gmipf64@gmail.com> - 3.11.1~20261115231319.4b700147-0
- Automated rolling-snapshot sync to upstream MPF commit 4b700147 (published 20261115231319 UTC).

* Sun Nov 15 2026 gmipf <gmipf64@gmail.com> - 3.11.1~20261115182224.0865f00d-0
- Automated rolling-snapshot sync to upstream MPF commit 0865f00d (published 20261115182224 UTC).

* Sun Nov 15 2026 gmipf <gmipf64@gmail.com> - 3.11.1~20261115135914.82114429-0
- Automated rolling-snapshot sync to upstream MPF commit 82114429 (published 20261115135914 UTC).

* Fri Nov 13 2026 gmipf <gmipf64@gmail.com> - 3.11.1~20261113193758.040e4054-0
- Automated rolling-snapshot sync to upstream MPF commit 040e4054 (published 20261113193758 UTC).

* Fri Nov 13 2026 gmipf <gmipf64@gmail.com> - 3.11.1~20261113154220.e7a01086-0
- Automated rolling-snapshot sync to upstream MPF commit e7a01086 (published 20261113154220 UTC).

* Fri Nov 13 2026 gmipf <gmipf64@gmail.com> - 3.11.1~20261113100222.6415e2bd-0
- Automated rolling-snapshot sync to upstream MPF commit 6415e2bd (published 20261113100222 UTC).

* Fri Nov 13 2026 gmipf <gmipf64@gmail.com> - 3.11.1~20261112224320.680d8f7e-0
- Automated rolling-snapshot sync to upstream MPF commit 680d8f7e (published 20261112224320 UTC).

* Thu Nov 12 2026 gmipf <gmipf64@gmail.com> - 3.11.1~20261112102953.0914d659-0
- Automated rolling-snapshot sync to upstream MPF commit 0914d659 (published 20261112102953 UTC).

* Wed Nov 04 2026 gmipf <gmipf64@gmail.com> - 3.11.1~20261104140404.12e916b5-0
- Automated rolling-snapshot sync to upstream MPF commit 12e916b5 (published 20261104140404 UTC).

* Wed Nov 04 2026 gmipf <gmipf64@gmail.com> - 3.11.1~20261104024913.07954587-0
- Automated rolling-snapshot sync to upstream MPF commit 07954587 (published 20261104024913 UTC).

* Wed Nov 04 2026 gmipf <gmipf64@gmail.com> - 3.11.1~20261104013822.48245d48-0
- Automated rolling-snapshot sync to upstream MPF commit 48245d48 (published 20261104013822 UTC).

* Tue Nov 03 2026 gmipf <gmipf64@gmail.com> - 3.11.1~20261103132508.3f27ee51-0
- Automated rolling-snapshot sync to upstream MPF commit 3f27ee51 (published 20261103132508 UTC).

* Tue Nov 03 2026 gmipf <gmipf64@gmail.com> - 3.11.1~20261102232545.bafdca4b-0
- Automated rolling-snapshot sync to upstream MPF commit bafdca4b (published 20261102232545 UTC).

* Mon Nov 02 2026 gmipf <gmipf64@gmail.com> - 3.11.1~20261102124445.c4f4ba7f-0
- Automated rolling-snapshot sync to upstream MPF commit c4f4ba7f (published 20261102124445 UTC).

* Mon Nov 02 2026 gmipf <gmipf64@gmail.com> - 3.11.1~20261102021800.766fd9fc-0
- Automated rolling-snapshot sync to upstream MPF commit 766fd9fc (published 20261102021800 UTC).

* Sun Nov 01 2026 gmipf <gmipf64@gmail.com> - 3.11.1~20261101212803.2192a228-0
- Automated rolling-snapshot sync to upstream MPF commit 2192a228 (published 20261101212803 UTC).

* Sun Nov 01 2026 gmipf <gmipf64@gmail.com> - 3.11.1~20261101193903.9b953d82-0
- Automated rolling-snapshot sync to upstream MPF commit 9b953d82 (published 20261101193903 UTC).

* Wed Oct 28 2026 gmipf <gmipf64@gmail.com> - 3.11.1~20261028181010.a0a844a5-0
- Automated rolling-snapshot sync to upstream MPF commit a0a844a5 (published 20261028181010 UTC).

* Wed Oct 28 2026 gmipf <gmipf64@gmail.com> - 3.11.1~20261028120348.f0efac26-0
- Automated rolling-snapshot sync to upstream MPF commit f0efac26 (published 20261028120348 UTC).

* Tue Oct 27 2026 gmipf <gmipf64@gmail.com> - 3.11.1~20261027172934.ab33ad28-0
- Automated rolling-snapshot sync to upstream MPF commit ab33ad28 (published 20261027172934 UTC).

* Tue Oct 27 2026 gmipf <gmipf64@gmail.com> - 3.11.1~20261027161240.6d7c6ea9-0
- Automated rolling-snapshot sync to upstream MPF commit 6d7c6ea9 (published 20261027161240 UTC).

* Mon Oct 26 2026 gmipf <gmipf64@gmail.com> - 3.11.1~20261026183847.93c91bd1-0
- Automated rolling-snapshot sync to upstream MPF commit 93c91bd1 (published 20261026183847 UTC).

* Mon Oct 26 2026 gmipf <gmipf64@gmail.com> - 3.11.1~20261026130731.e337c0ee-0
- Automated rolling-snapshot sync to upstream MPF commit e337c0ee (published 20261026130731 UTC).

* Mon Oct 26 2026 gmipf <gmipf64@gmail.com> - 3.11.1~20261026024806.f727c519-0
- Automated rolling-snapshot sync to upstream MPF commit f727c519 (published 20261026024806 UTC).

* Tue Oct 20 2026 gmipf <gmipf64@gmail.com> - 3.11.1~20261020034403.18cc680a-0
- Automated rolling-snapshot sync to upstream MPF commit 18cc680a (published 20261020034403 UTC).

* Mon Oct 19 2026 gmipf <gmipf64@gmail.com> - 3.11.1~20261019002242.a6d3d4b8-0
- Automated rolling-snapshot sync to upstream MPF commit a6d3d4b8 (published 20261019002242 UTC).

* Sun Oct 18 2026 gmipf <gmipf64@gmail.com> - 3.11.1~20261018154116.73a2ff72-0
- Automated rolling-snapshot sync to upstream MPF commit 73a2ff72 (published 20261018154116 UTC).

* Sun Oct 18 2026 gmipf <gmipf64@gmail.com> - 3.11.1~20261018132556.c8fe80df-0
- Automated rolling-snapshot sync to upstream MPF commit c8fe80df (published 20261018132556 UTC).

* Sun Oct 18 2026 gmipf <gmipf64@gmail.com> - 3.11.1~20261018025300.a6370de1-0
- Automated rolling-snapshot sync to upstream MPF commit a6370de1 (published 20261018025300 UTC).

* Sun Oct 18 2026 gmipf <gmipf64@gmail.com> - 3.11.1~20261018013223.d13d24da-0
- Automated rolling-snapshot sync to upstream MPF commit d13d24da (published 20261018013223 UTC).

* Sat Oct 17 2026 gmipf <gmipf64@gmail.com> - 3.11.1~20261017223935.fabf5d3f-0
- Automated rolling-snapshot sync to upstream MPF commit fabf5d3f (published 20261017223935 UTC).

* Sat Oct 17 2026 gmipf <gmipf64@gmail.com> - 3.11.1~20261017130648.cb5f3976-0
- Automated rolling-snapshot sync to upstream MPF commit cb5f3976 (published 20261017130648 UTC).

* Sat Oct 17 2026 gmipf <gmipf64@gmail.com> - 3.11.0~20261016235810.0f1b36c4-0
- Automated rolling-snapshot sync to upstream MPF commit 0f1b36c4 (published 20261016235810 UTC).

* Fri Oct 16 2026 gmipf <gmipf64@gmail.com> - 3.11.0~20261016164245.65f4e5de-0
- Automated rolling-snapshot sync to upstream MPF commit 65f4e5de (published 20261016164245 UTC).

* Fri Oct 16 2026 gmipf <gmipf64@gmail.com> - 3.11.0~20261016013820.67c4e105-0
- Automated rolling-snapshot sync to upstream MPF commit 67c4e105 (published 20261016013820 UTC).

* Thu Oct 15 2026 gmipf <gmipf64@gmail.com> - 3.11.0~20261015020435.f0fe4b0e-0
- Automated rolling-snapshot sync to upstream MPF commit f0fe4b0e (published 20261015020435 UTC).

* Wed Oct 14 2026 gmipf <gmipf64@gmail.com> - 3.11.0~20261014174006.5ff7a7d6-0
- Automated rolling-snapshot sync to upstream MPF commit 5ff7a7d6 (published 20261014174006 UTC).

* Wed Oct 14 2026 gmipf <gmipf64@gmail.com> - 3.11.0~20261014132400.9692264f-0
- Automated rolling-snapshot sync to upstream MPF commit 9692264f (published 20261014132400 UTC).

* Tue Oct 13 2026 gmipf <gmipf64@gmail.com> - 3.11.0~20261013160548.c97cda44-0
- DreamdumpPath is seeded as the bare name `dreamdump` again: MPF fixed its
  CLI (SabreTools/MPF#1043, in c97cda44), which stored the resolved Dreamdump
  path in AaruPath. The /usr/bin/dreamdump seed and the migration of the old
  bare seed are gone; configs that already hold /usr/bin/dreamdump keep it,
  which stays valid.
- Automated rolling-snapshot sync to upstream MPF commit c97cda44 (published 20261013160548 UTC).

* Tue Oct 13 2026 gmipf <gmipf64@gmail.com> - 3.11.0~20261012235911.1064071b-0
- DreamdumpPath is seeded as /usr/bin/dreamdump, and the bare name we seeded
  since 2026-10-12 is migrated: MPF's CLI stores the resolved Dreamdump path in
  AaruPath, so a bare name fails with "does not exist" (measured). Temporary;
  watch-mpf-rolling turns red once MPF ships the fix.

* Tue Oct 13 2026 gmipf <gmipf64@gmail.com> - 3.11.0~20261012235911.1064071b-0
- Automated rolling-snapshot sync to upstream MPF commit 1064071b (published 20261012235911 UTC).

* Mon Oct 12 2026 gmipf <gmipf64@gmail.com> - 3.11.0~20261012203226.fa17a1c9-0
- Automated rolling-snapshot sync to upstream MPF commit fa17a1c9 (published 20261012203226 UTC).

* Mon Oct 12 2026 gmipf <gmipf64@gmail.com> - 3.11.0~20261012145534.8df12827-0
- Recommend dreamdump and seed/heal DreamdumpPath in the wrappers, like the
  other three dumper paths. MPF starts dreamdump itself since July 2026; its
  default path (Programs/Dreamdump/dreamdump, relative to the bundle) never
  exists in a /usr-tree install, so choosing Dreamdump in MPF found nothing.

* Mon Oct 12 2026 gmipf <gmipf64@gmail.com> - 3.11.0~20261012145534.8df12827-0
- Automated rolling-snapshot sync to upstream MPF commit 8df12827 (published 20261012145534 UTC).

* Mon Oct 12 2026 gmipf <gmipf64@gmail.com> - 3.10.0~20261012025530.9374a7d6-0
- Automated rolling-snapshot sync to upstream MPF commit 9374a7d6 (published 20261012025530 UTC).

* Fri Oct 09 2026 gmipf <gmipf64@gmail.com> - 3.10.0~20261009010246.2f09ccd2-0
- Automated rolling-snapshot sync to upstream MPF commit 2f09ccd2 (published 20261009010246 UTC).

* Mon Oct 05 2026 gmipf <gmipf64@gmail.com> - 3.10.0~20261005173957.bade5871-0
- Automated rolling-snapshot sync to upstream MPF commit bade5871 (published 20261005173957 UTC).

* Mon Oct 05 2026 gmipf <gmipf64@gmail.com> - 3.10.0~20261005153644.f78a628b-0
- Automated rolling-snapshot sync to upstream MPF commit f78a628b (published 20261005153644 UTC).

* Mon Oct 05 2026 gmipf <gmipf64@gmail.com> - 3.10.0~20261005002313.cff0645d-0
- Automated rolling-snapshot sync to upstream MPF commit cff0645d (published 20261005002313 UTC).

* Sat Oct 03 2026 gmipf <gmipf64@gmail.com> - 3.10.0~20261003183705.e3116f0d-0
- Automated rolling-snapshot sync to upstream MPF commit e3116f0d (published 20261003183705 UTC).

* Wed Sep 30 2026 gmipf <gmipf64@gmail.com> - 3.10.0~20260929220436.3ac3a939-0
- Automated rolling-snapshot sync to upstream MPF commit 3ac3a939 (published 20260929220436 UTC).

* Wed Sep 23 2026 gmipf <gmipf64@gmail.com> - 3.10.0~20260923004626.bbf71ea2-0
- Automated rolling-snapshot sync to upstream MPF commit bbf71ea2 (published 20260923004626 UTC).

* Mon Sep 21 2026 gmipf <gmipf64@gmail.com> - 3.10.0~20260921135147.cefe7751-0
- Automated rolling-snapshot sync to upstream MPF commit cefe7751 (published 20260921135147 UTC).

* Sat Sep 12 2026 gmipf <gmipf64@gmail.com> - 3.10.0~20260912160720.32762bf7-0
- Automated rolling-snapshot sync to upstream MPF commit 32762bf7 (published 20260912160720 UTC).

* Thu Sep 10 2026 gmipf <gmipf64@gmail.com> - 3.10.0~20260910141703.066946d7-0
- Automated rolling-snapshot sync to upstream MPF commit 066946d7 (published 20260910141703 UTC).

* Thu Sep 10 2026 gmipf <gmipf64@gmail.com> - 3.10.0~20260910022552.be34fedd-0
- Automated rolling-snapshot sync to upstream MPF commit be34fedd (published 20260910022552 UTC).

* Tue Sep 08 2026 gmipf <gmipf64@gmail.com> - 3.10.0~20260908115600.1449d5f3-0
- Automated rolling-snapshot sync to upstream MPF commit 1449d5f3 (published 20260908115600 UTC).

* Mon Sep 07 2026 gmipf <gmipf64@gmail.com> - 3.9.0~20260907234417.d2a741ac-0
- Automated rolling-snapshot sync to upstream MPF commit d2a741ac (published 20260907234417 UTC).

* Mon Sep 07 2026 gmipf <gmipf64@gmail.com> - 3.9.0~20260907212715.00de9ad7-0
- Automated rolling-snapshot sync to upstream MPF commit 00de9ad7 (published 20260907212715 UTC).

* Fri Sep 04 2026 gmipf <gmipf64@gmail.com> - 3.9.0~20260904133405.11f6c4dd-0
- Automated rolling-snapshot sync to upstream MPF commit 11f6c4dd (published 20260904133405 UTC).

* Tue Sep 01 2026 gmipf <gmipf64@gmail.com> - 3.9.0~20260901132946.16ada189-0
- Automated rolling-snapshot sync to upstream MPF commit 16ada189 (published 20260901132946 UTC).

* Mon Aug 31 2026 gmipf <gmipf64@gmail.com> - 3.9.0~20260831175211.a96af999-0
- Automated rolling-snapshot sync to upstream MPF commit a96af999 (published 20260831175211 UTC).

* Sat Aug 29 2026 gmipf <gmipf64@gmail.com> - 3.9.0~20260829132227.c4ec7d61-0
- Automated rolling-snapshot sync to upstream MPF commit c4ec7d61 (published 20260829132227 UTC).

* Fri Aug 28 2026 gmipf <gmipf64@gmail.com> - 3.9.0~20260828175833.39ff0f55-0
- Automated rolling-snapshot sync to upstream MPF commit 39ff0f55 (published 20260828175833 UTC).

* Sun Aug 02 2026 gmipf <gmipf64@gmail.com> - 3.9.0~20260802031108.52b416af-0
- Automated rolling-snapshot sync to upstream MPF commit 52b416af (published 20260802031108 UTC).

* Sat Aug 01 2026 gmipf <gmipf64@gmail.com> - 3.9.0~20260801184626.7d262ae5-0
- Automated rolling-snapshot sync to upstream MPF commit 7d262ae5 (published 20260801184626 UTC).

* Sat Aug 01 2026 gmipf <gmipf64@gmail.com> - 3.9.0~20260801041056.036100d8-0
- Automated rolling-snapshot sync to upstream MPF commit 036100d8 (published 20260801041056 UTC).

* Fri Jul 31 2026 gmipf <gmipf64@gmail.com> - 3.9.0~20260731160924.512561ed-0
- Automated rolling-snapshot sync to upstream MPF commit 512561ed (published 20260731160924 UTC).

* Fri Jul 31 2026 gmipf <gmipf64@gmail.com> - 3.8.3~20260731015546.6db6a2c0-0
- Automated rolling-snapshot sync to upstream MPF commit 6db6a2c0 (published 20260731015546 UTC).

* Tue Jul 28 2026 gmipf <gmipf64@gmail.com> - 3.8.3~20260728164439.574ed2c6-0
- Automated rolling-snapshot sync to upstream MPF commit 574ed2c6 (published 20260728164439 UTC).

* Tue Jul 28 2026 gmipf <gmipf64@gmail.com> - 3.8.3~20260728133430.9e7f7e9b-0
- Automated rolling-snapshot sync to upstream MPF commit 9e7f7e9b (published 20260728133430 UTC).

* Mon Jul 27 2026 gmipf <gmipf64@gmail.com> - 3.8.3~20260727154509.d922e1da-0
- Automated rolling-snapshot sync to upstream MPF commit d922e1da (published 20260727154509 UTC).

* Mon Jul 27 2026 gmipf <gmipf64@gmail.com> - 3.8.3~20260727005703.d996667a-0
- Automated rolling-snapshot sync to upstream MPF commit d996667a (published 20260727005703 UTC).

* Sun Jul 26 2026 gmipf <gmipf64@gmail.com> - 3.8.3~20260726165639.479e5772-0
- Automated rolling-snapshot sync to upstream MPF commit 479e5772 (published 20260726165639 UTC).

* Sun Jul 26 2026 gmipf <gmipf64@gmail.com> - 3.8.3~20260726162059.26438d8e-0
- Automated rolling-snapshot sync to upstream MPF commit 26438d8e (published 20260726162059 UTC).

* Sun Jul 26 2026 gmipf <gmipf64@gmail.com> - 3.8.3~20260726154500.045878b0-0
- Automated rolling-snapshot sync to upstream MPF commit 045878b0 (published 20260726154500 UTC).

* Sun Jul 26 2026 gmipf <gmipf64@gmail.com> - 3.8.3~20260726043053.1e96147e-0
- Automated rolling-snapshot sync to upstream MPF commit 1e96147e (published 20260726043053 UTC).

* Sat Jul 25 2026 gmipf <gmipf64@gmail.com> - 3.8.3~20260725210714.7c0a426a-0
- Automated rolling-snapshot sync to upstream MPF commit 7c0a426a (published 20260725210714 UTC).

* Sat Jul 25 2026 gmipf <gmipf64@gmail.com> - 3.8.3~20260725174402.b057aa37-0
- Automated rolling-snapshot sync to upstream MPF commit b057aa37 (published 20260725174402 UTC).

* Sat Jul 25 2026 gmipf <gmipf64@gmail.com> - 3.8.3~20260725135718.0435c89b-0
- Automated rolling-snapshot sync to upstream MPF commit 0435c89b (published 20260725135718 UTC).

* Sat Jul 25 2026 gmipf <gmipf64@gmail.com> - 3.8.3~20260725000844.f671c661-0
- Automated rolling-snapshot sync to upstream MPF commit f671c661 (published 20260725000844 UTC).

* Fri Jul 24 2026 gmipf <gmipf64@gmail.com> - 3.8.3~20260724234123.5c736f88-0
- Automated rolling-snapshot sync to upstream MPF commit 5c736f88 (published 20260724234123 UTC).

* Fri Jul 24 2026 gmipf <gmipf64@gmail.com> - 3.8.3~20260724222934.2cc88b1c-0
- Automated rolling-snapshot sync to upstream MPF commit 2cc88b1c (published 20260724222934 UTC).

* Fri Jul 24 2026 gmipf <gmipf64@gmail.com> - 3.8.3~20260724150633.a9425fab-0
- Automated rolling-snapshot sync to upstream MPF commit a9425fab (published 20260724150633 UTC).

* Fri Jul 24 2026 gmipf <gmipf64@gmail.com> - 3.8.3~20260724132502.e01984f7-0
- Automated rolling-snapshot sync to upstream MPF commit e01984f7 (published 20260724132502 UTC).

* Wed Jul 22 2026 gmipf <gmipf64@gmail.com> - 3.8.3~20260722174504.175c1089-0
- Automated rolling-snapshot sync to upstream MPF commit 175c1089 (published 20260722174504 UTC).

* Tue Jul 21 2026 gmipf <gmipf64@gmail.com> - 3.8.3~20260721132649.7f6aa4a3-0
- Automated rolling-snapshot sync to upstream MPF commit 7f6aa4a3 (published 20260721132649 UTC).

* Sat Jul 18 2026 gmipf <gmipf64@gmail.com> - 3.8.3~20260717142924.2cb07a1a-0
- Add aarch64 (arm64) support: bundle the upstream linux-arm64 ZIPs of all three
  tools (Check, CLI, Avalonia) alongside linux-x64 and unzip the arch-matching
  trio via %%ifarch; ExclusiveArch now x86_64 aarch64. Ships UNTESTED on arm64
  (no hardware drive-access proof); the repackage path is architecture-neutral.

* Fri Jul 17 2026 gmipf <gmipf64@gmail.com> - 3.8.3~20260717142924.2cb07a1a-0
- Automated rolling-snapshot sync to upstream MPF commit 2cb07a1a (published 20260717142924 UTC).

* Fri Jul 17 2026 gmipf <gmipf64@gmail.com> - 3.8.3~20260717140939.19d13893-0
- Automated rolling-snapshot sync to upstream MPF commit 19d13893 (published 20260717140939 UTC).

* Wed Jul 15 2026 gmipf <gmipf64@gmail.com> - 3.8.3~20260715133029.4c0f474a-0
- Automated rolling-snapshot sync to upstream MPF commit 4c0f474a (published 20260715133029 UTC).

* Tue Jul 14 2026 gmipf <gmipf64@gmail.com> - 3.8.3~20260714185251.c7a09574-0
- Automated rolling-snapshot sync to upstream MPF commit c7a09574 (published 20260714185251 UTC).

* Tue Jul 14 2026 gmipf <gmipf64@gmail.com> - 3.8.3~20260714014450.252b3617-0
- Automated rolling-snapshot sync to upstream MPF commit 252b3617 (published 20260714014450 UTC).

* Tue Jul 14 2026 gmipf <gmipf64@gmail.com> - 3.8.3~20260713172204.8602d4dd-0
- Point MPF at the PINNED redumper732 instead of the rolling `redumper`, in both
  the metadata and the config the wrapper seeds. b732 is the build MPF's
  publish-nix.sh bundles. The pin exists even though the rolling package carries
  the same build today: it moves, MPF has no version check, and the day b733 lands
  an MPF pointed at the rolling package would silently dump with an untested build.

* Mon Jul 13 2026 gmipf <gmipf64@gmail.com> - 3.8.3~20260713172204.8602d4dd-0
- Automated rolling-snapshot sync to upstream MPF commit 8602d4dd (published 20260713172204 UTC).

* Mon Jul 13 2026 gmipf <gmipf64@gmail.com> - 3.8.3~20260713042509.813e8305-0
- Ship the launcher icon in all standard hicolor sizes. We had 32/64/128/256/512
  as five pre-rendered PNGs; the sizes a panel or dock actually asks for -- 16,
  22, 24, 48 -- were missing, so the desktop downscaled the 32 (or the 512) on
  the fly for every taskbar slot. Now ONE master (mpf-512.png) is kept and the
  rest is rendered at build time with a Lanczos filter. The dropped PNGs were
  plain downscales anyway (RMSE < 0.02 against a fresh resample -- measured
  before removing them), so no hand-tuned artwork was lost.
- _service no longer fetches the four removed PNGs: those URLs would 404 and
  fail the source service outright.
- %%install fails the build if any icon size is missing or empty. `magick` (IM7)
  and `convert` (IM6) are both handled -- openSUSE ships ImageMagick 7, which
  provides both names, but the spec is shared in spirit with the EL8 build where
  only `convert` exists.
- Automated rolling-snapshot sync to upstream MPF commit 813e8305 (published 20260713042509 UTC).

* Mon Jul 13 2026 gmipf <gmipf64@gmail.com> - 3.8.3~20260713002008.75a62a53-0
- Automated rolling-snapshot sync to upstream MPF commit 75a62a53 (published 20260713002008 UTC).

* Sun Jul 12 2026 gmipf <gmipf64@gmail.com> - 3.8.3~20260712230315.2f3b511f-0
- Automated rolling-snapshot sync to upstream MPF commit 2f3b511f (published 20260712230315 UTC).

* Sun Jul 12 2026 gmipf <gmipf64@gmail.com> - 3.8.3~20260707133302.e1081655-0
- Drop the cap_sys_rawio permissions-framework profiles from all three MPF
  binaries. They made every file dialog in the GUI abort the process: a
  binary with file capabilities runs non-dumpable, so /proc/<pid>/root
  becomes root-owned, xdg-desktop-portal cannot identify the caller and
  answers "Portal operation not allowed: Unable to open /proc/<pid>/root".
  The Tmds.DBus exception escapes an async void click handler and kills MPF
  with SIGABRT. The capability was never needed either -- MPF issues no raw
  SCSI, and redumper / aaru / discimagecreator carry cap_sys_rawio on their
  own binaries, which the kernel grants at exec no matter who starts them.
- Wrappers now also seed and heal DefaultOutputPath to an absolute path under
  the user's home ($HOME/ISO). Upstream defaults it to the relative "ISO",
  which in a /usr-tree install resolves against the working directory, so
  dumps landed wherever the app was started from.

* Sat Jul 11 2026 gmipf <gmipf64@gmail.com> - 3.8.3~20260707133302.e1081655-0
- Initial openSUSE (OBS) packaging of the MPF suite (mpf-check, mpf-cli,
  mpf-gui), synced to the same rolling snapshot as the Fedora lane
  (upstream commit e1081655, published 20260707133302 UTC).

* Sun Jul 05 2026 gmipf <gmipf64@gmail.com> - 3.8.2~20260703023433.eb239b60-0
- Initial openSUSE (OBS) packaging of the MPF suite (mpf meta + mpf-check,
  mpf-cli, mpf-gui) from the upstream rolling snapshot eb239b60.
- Repackage of the three self-contained .NET 10 release ZIPs (identical
  artifacts to the Fedora/COPR lane); fetched via the _service
  (download_files) from the constant `rolling` tag and committed, since
  OBS build roots have no network.
- .NET runtime Requires mapped to openSUSE names under %%if 0%%{?suse_version}
  (krb5, libopenssl3, libz1, libunwind.so.8; libicu + jq portable) on all
  three subpackages.
- cap_sys_rawio granted per subpackage through the openSUSE permissions
  framework (permissions.d profile + %%set_permissions / %%verify_permissions),
  the distro-native equivalent of the Fedora spec's %%caps entries.

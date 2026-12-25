%global aaruver       6.0.0
%global aarutag       v%{aaruver}
%global aarudir       %{_libdir}/aaru

# Don't strip the self-contained .NET single-file launcher / generate
# debug subpackage / produce build-id links — none of those macros
# understand the embedded-runtime ELF layout used by single-file
# .NET publishes.
%global __strip /bin/true
%global _build_id_links none
%global debug_package %{nil}

# The single-file binary embeds shared objects whose names rpm's
# automatic dep scanner can't resolve (Avalonia/SkiaSharp/etc).
# Mirrors the upstream pkg/rpm/aaru.spec convention.
%global __requires_exclude ^lib.*\.so.*$
%global __provides_exclude ^lib.*\.so.*$

Name:           aaru
# watch-aaru-releases.yml rewrites %%{aaruver} alone. The 6.0.0 pre-releases
# shipped as 6.0.0~alpha.N and 6.0.0~beta.N, which sort below 6.0.0.
Version:        %{aaruver}
Release:        2%{?dist}
Summary:        Data preservation suite for optical, magnetic and solid-state media

License:        GPL-3.0-or-later AND LGPL-2.1-or-later AND MIT
URL:            https://github.com/aaru-dps/Aaru

# Two-source layout: the prebuilt linux_amd64 binary tarball gives us
# the self-contained `aaru` executable; the maintainer-signed source
# tarball provides icons, the aaruformat MIME definition, and the
# license/doc tree. Building from source ourselves needs NuGet access
# at build time, which COPR's enable_net=on does not actually grant
# for external hosts like api.nuget.org — so we repackage instead.
Source0:        %{url}/releases/download/%{aarutag}/aaru-%{aaruver}_linux_amd64.tar.xz
# arm64 counterpart of Source0 (the self-contained .NET single-file binary +
# docs). Bundled alongside amd64 so the one SRPM builds correctly on every arch
# chroot; the matching tarball is extracted in %%prep via %%ifarch. Same version
# macros => the watcher bumps both in lockstep. On the Debian lane it travels as
# a Debtransform-Files binary extra and debian/rules swaps it in on arm64.
Source5:        %{url}/releases/download/%{aarutag}/aaru-%{aaruver}_linux_arm64.tar.xz
Source1:        %{url}/releases/download/%{aarutag}/aaru-src-%{aaruver}.tar.xz
# Curated manpage template (.TH/NAME/.../FILES/SEE ALSO) with a marker
# where the build-time generator splices in the live --help reference.
Source2:        aaru.1.in
Source3:        aaru-manpage.sh
# udev rule tagging USB and legacy floppy block devices with "uaccess", so
# systemd-logind puts an ACL on the node for whoever is logged in at the local
# desktop seat and `aaru media dump` can read floppies with no group and no
# root. Package-unique filename so it never collides with the same rule shipped
# by `aaru5` (stable) or `discimagecreator`, keeping all three co-installable.
Source4:        70-aaru-floppy.rules

# Bash completion, generated from the upstream source at the revision this
# spec builds (scripts/completions/gen.py; the watchers regenerate it on
# every bump). It also offers what `aaru --help` does not list.
Source6:       aaru.bash-completion
# Older rpm configs (EL8) do not define %%{bash_completions_dir}; this is the
# path it stands for everywhere it does.
%{!?bash_completions_dir:%global bash_completions_dir %{_datadir}/bash-completion/completions}

# %%check runs the packaged binary with it (aaru-build.sh selftest).
Source7:        aaru-build.sh

ExclusiveArch:  x86_64 aarch64
BuildRequires:  tar
BuildRequires:  xz
# Provides %%{_udevrulesdir}.
BuildRequires:  systemd-rpm-macros
# Renders the small hicolor sizes upstream does not ship (see %%install).
# Resolvable on every chroot we build -- on EL it comes from EPEL, which the
# buildroot has.
BuildRequires:  ImageMagick
# The aaru(1) manpage is generated at %%build time by running the shipped
# binary's `--help` (see %%build), so the binary's native runtime deps
# must be present in the build root as well, not just at install time.
BuildRequires:  gawk
BuildRequires:  libicu
# Native runtime libs the prebuilt .NET binary links to (same set as the
# runtime Requires below). openSUSE names them differently: krb5-libs ->
# krb5, openssl-libs -> libopenssl3, zlib -> libz1, and libunwind is
# 'libunwind' on Leap but 'libunwind8' on Tumbleweed, so require it by its
# stable soname. If any are missing the manpage generator self-heals to a
# curated page, but with them the build captures the full --help reference.
%if 0%{?suse_version}
BuildRequires:  krb5
BuildRequires:  libopenssl3
BuildRequires:  libz1
BuildRequires:  libunwind.so.8()(64bit)
%else
BuildRequires:  krb5-libs
BuildRequires:  libunwind
BuildRequires:  openssl-libs
BuildRequires:  zlib
%endif

# Native runtime deps that the bundled .NET runtime dynamically links
# to. Mirrors the upstream pkg/rpm/aaru.spec dep set. `libicu` is portable
# (Fedora ships a package named libicu; every openSUSE ICU runtime package
# provides the virtual `libicu`) -- .NET fatally aborts without it. The
# rest are renamed on openSUSE (see BuildRequires above).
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

# Fedora 45 made OpenSSL 4 the system library. This .NET build looks for
# libssl.so.3 and older only, and aborts without it at its first checksum.
%if 0%{?fedora} >= 45
BuildRequires:  openssl3-libs
Requires:       openssl3-libs
%endif

# Desktop integration — the three packages also provide Fedora file
# triggers that auto-refresh the MIME, desktop and icon-cache databases
# whenever something installs into their respective tree, so no
# explicit %%post / %%posttrans scriptlets are needed.
# /usr/bin/aaru starts the GUI through it (util-linux).
Requires:       /usr/bin/setpriv
Requires:       shared-mime-info
Requires:       desktop-file-utils
Requires:       hicolor-icon-theme

# The same `aaru` binary serves CLI and Avalonia GUI (`aaru gui`).
# Avalonia.Desktop 11.x targets X11; this set covers both pure X11
# sessions and Wayland-via-XWayland sessions. Headless installs skip
# them with `--setopt=install_weak_deps=False` and the CLI still works.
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

%description
Aaru is a data preservation suite for optical, magnetic and solid-state
media. It dumps discs (CD/DVD/HD-DVD/BD/UMD/Floppy/MO) to byte-perfect
images, decodes filesystems, validates checksums and produces metadata
in the CICM format used by preservation projects.

The `aaru` command handles both modes:
  * `aaru` ............ command-line entry point (default)
  * `aaru gui` ........ launches the Avalonia desktop UI

cap_sys_rawio is set on the binary so vendor SCSI passthrough commands work
without sudo. `aaru gui` is started with no_new_privs and so runs without it,
because a process with a file capability cannot use the desktop's file
dialogs; use the command line where a drive needs vendor commands. A udev
rule tags floppy drives with `uaccess`, so the user logged in at the local
desktop seat can dump them without root and without joining any group.
Headless, SSH and cron sessions have no seat and therefore no ACL; dump as
root there.

%prep
# Two tarballs, manually extracted side-by-side. The binary tarball
# is rootless (drops aaru + docs in cwd); the source tarball is also
# rootless and gets extracted into a `src/` subdir so the two file
# sets don't collide.
%setup -q -c -T
%ifarch aarch64
tar -xJf %{SOURCE5}
%else
tar -xJf %{SOURCE0}
%endif
mkdir -p src
tar -xJf %{SOURCE1} -C src

%build
# Source0 is the upstream prebuilt self-contained .NET single-file
# binary, repackaged unmodified — nothing to compile. We do generate the
# manpage here: the generator runs the extracted ./aaru binary's `--help`
# across its whole command tree and splices it into the curated aaru.1.in
# template, so the command/option reference always matches the binary
# that ships. Upstream provides no manpage and no native man generator;
# this keeps the reference from drifting without asking upstream for
# anything. Runs offline against bundled data (no network needed).
#
# The generator is self-healing: on a build root where the prebuilt
# binary can't start (e.g. a newer Fedora whose libicu/openssl SONAMEs
# the self-contained .NET bundle was not linked against — currently
# rawhide), it ships the curated page with a short note in place of the
# generated reference instead of failing here (%%check fails such a build).
# %%{version} is passed as the .TH version fallback for that degraded case.
sh %{SOURCE3} ./aaru %{SOURCE2} %{version} > aaru.1

%install
install -D -m 0755 aaru %{buildroot}%{aarudir}/aaru

install -D -m 0644 LICENSE        %{buildroot}%{aarudir}/LICENSE
install -D -m 0644 LICENSE.MIT    %{buildroot}%{aarudir}/LICENSE.MIT
install -D -m 0644 LICENSE.LGPL   %{buildroot}%{aarudir}/LICENSE.LGPL
install -D -m 0644 README.md      %{buildroot}%{aarudir}/README.md
install -D -m 0644 Changelog.md   %{buildroot}%{aarudir}/Changelog.md
install -D -m 0644 CONTRIBUTING.md %{buildroot}%{aarudir}/CONTRIBUTING.md

# MIME type (.aif / .aaruformat / .dicf / .dicformat / .aaruf)
install -D -m 0644 src/Aaru/aaruformat.xml \
    %{buildroot}%{_datadir}/mime/packages/aaruformat.xml

# Desktop entry (we use the one from the source tarball — same content
# as the one in the binary tarball, but kept consistent with icons)
install -D -m 0644 src/Aaru/aaru.desktop \
    %{buildroot}%{_datadir}/applications/aaru.desktop

# --- Icons ---
#
# Upstream ships five sizes: 32, 64, 128, 256, 512. Those are installed
# BYTE-FOR-BYTE below -- they are upstream's own files and may be hand-tuned; we
# do not second-guess them by re-rendering what already exists.
#
# What upstream does NOT ship is 16, 22, 24 and 48 -- precisely the sizes a
# desktop reaches for most: panel, dock, menu and the file-manager list view.
# Missing them, the theme has to downscale the 32 (or, worse, the 512) on the fly
# into a 16px slot, every time it draws one. Render them once here instead, with
# a proper Lanczos filter, from src/icons/aaru.png: upstream's 862x862 master,
# the largest and least resampled source in the tarball (measured, not assumed --
# it is bigger than the 512 he ships).
#
# ImageMagick 7 renamed the CLI to `magick` and deprecated `convert`; EL8 still
# carries ImageMagick 6, which has only `convert`. Pick whichever exists in the
# buildroot rather than assuming a version.
if command -v magick >/dev/null 2>&1; then IM=magick; else IM=convert; fi
for sz in 16 22 24 48; do
    install -d %{buildroot}%{_datadir}/icons/hicolor/${sz}x${sz}/apps
    $IM src/icons/aaru.png -filter Lanczos -resize ${sz}x${sz} \
        %{buildroot}%{_datadir}/icons/hicolor/${sz}x${sz}/apps/aaru.png
done

# Upstream's own sizes, untouched.
install -D -m 0644 src/icons/32x32/aaru.png    %{buildroot}%{_datadir}/icons/hicolor/32x32/apps/aaru.png
install -D -m 0644 src/icons/64x64/aaru.png    %{buildroot}%{_datadir}/icons/hicolor/64x64/apps/aaru.png
install -D -m 0644 src/icons/128x128/aaru.png  %{buildroot}%{_datadir}/icons/hicolor/128x128/apps/aaru.png
install -D -m 0644 src/icons/256x256/aaru.png  %{buildroot}%{_datadir}/icons/hicolor/256x256/apps/aaru.png
install -D -m 0644 src/icons/512x512/aaru.png  %{buildroot}%{_datadir}/icons/hicolor/512x512/apps/aaru.png

# A hicolor directory that exists but holds no icon is worse than none: the
# launcher silently comes up blank. Fail the build instead of shipping that.
for sz in 16 22 24 32 48 64 128 256 512; do
    test -s %{buildroot}%{_datadir}/icons/hicolor/${sz}x${sz}/apps/aaru.png \
        || { echo "icon ${sz}x${sz} missing or empty"; exit 1; }
done

# Manpage (generated from the binary at %%build time — see above)
install -D -m 0644 aaru.1 %{buildroot}%{_mandir}/man1/aaru.1

# udev rule for USB-floppy access (see Source4). See the %%post scriptlet: the
# file trigger shipped by systemd-udev only RELOADS the rule set, which does
# nothing for a drive that is already plugged in.
install -D -m 0644 %{SOURCE4} \
    %{buildroot}%{_udevrulesdir}/70-aaru-floppy.rules

# PATH entry: a wrapper, not a symlink. The GUI must not get the file
# capability: such a process is non-dumpable, the desktop portal then refuses
# its file chooser and aaru exits on File -> Open. With no_new_privs the kernel
# does not grant the capability, and the dialog opens (measured 2026-12-23 on Fedora 44 and Ubuntu 26.04).
# aaru starts its GUI only when "gui" is the sole argument (Aaru/Main.cs),
# which is what the pattern matches.
install -d %{buildroot}%{_bindir}
cat > %{buildroot}%{_bindir}/aaru <<'EOF'
#!/bin/sh
# The GUI is started with no_new_privs, so that it runs without cap_sys_rawio.
case "$#:$1" in
    1:[Gg][Uu][Ii]) exec /usr/bin/setpriv --no-new-privs %{aarudir}/aaru "$@" ;;
esac
exec %{aarudir}/aaru "$@"
EOF
chmod 0755 %{buildroot}%{_bindir}/aaru

install -D -p -m 0644 %{SOURCE6} %{buildroot}%{bash_completions_dir}/aaru

%check
# Run the binary just installed, on this builder's CPU: on aarch64 the only run
# of the arm64 binary before a user's (selftest in aaru-build.sh).
sh %{SOURCE7} selftest %{buildroot}%{aarudir}/aaru %{version}

%post
# Make the udev rule take effect on drives that are ALREADY connected. The file
# trigger in systemd-udev only reloads the rule set, and it runs at the very end
# of the transaction, so a floppy plugged in right now would keep its old
# permissions until it is physically unplugged and replugged. Reload the rules
# and re-emit a change event for floppy block devices instead. Measured: after
# the reload alone the node still has no uaccess ACL and reads fail with EACCES;
# the trigger grants it. Best effort - a container or chroot has no udevd.
udevadm control --reload-rules >/dev/null 2>&1 || :
udevadm trigger --subsystem-match=block --property-match=ID_TYPE=floppy --action=change >/dev/null 2>&1 || :
udevadm trigger --subsystem-match=block --property-match=ID_USB_TYPE=floppy --action=change >/dev/null 2>&1 || :
udevadm trigger --subsystem-match=block --sysname-match='fd[0-9]*' --action=change >/dev/null 2>&1 || :

%files
%dir %{aarudir}
%caps(cap_sys_rawio=ep) %attr(0755,root,root) %{aarudir}/aaru
# %%doc/%%license MARK these as documentation instead of merely shipping them, so
# `rpm -qd` lists them and --excludedocs can drop them. On an ABSOLUTE path the
# marker only tags: the files stay in %%{aarudir} beside the binary — upstream's
# own spec keeps them next to it too (in /opt/Aaru) — they are NOT relocated to
# %%{_docdir}. Same intent as the Debian lane, where debhelper picks Changelog.md
# up as the package's upstream changelog.
%doc %{aarudir}/README.md
%doc %{aarudir}/Changelog.md
%doc %{aarudir}/CONTRIBUTING.md
%license %{aarudir}/LICENSE
%license %{aarudir}/LICENSE.MIT
%license %{aarudir}/LICENSE.LGPL
%{_bindir}/aaru
%{_datadir}/mime/packages/aaruformat.xml
%{_datadir}/applications/aaru.desktop
%{_datadir}/icons/hicolor/*/apps/aaru.png
%{_mandir}/man1/aaru.1*
%{_udevrulesdir}/70-aaru-floppy.rules
%{bash_completions_dir}/aaru

%changelog
* Thu Dec 24 2026 gmipf <gmipf64@gmail.com> - 6.0.0-1
- Aaru 6.0.0, the first stable v6 release.

* Wed Dec 23 2026 gmipf <gmipf64@gmail.com> - 6.0.0~beta.4-2
- `aaru gui` is started with no_new_privs, so it runs without cap_sys_rawio.
  With the capability the process was non-dumpable, the desktop portal refused
  the file chooser and aaru exited on File -> Open. The command line keeps the
  capability; /usr/bin/aaru is now a wrapper.

* Thu Dec 03 2026 gmipf <gmipf64@gmail.com> - 6.0.0~beta.4-1
- Automated sync to upstream Aaru v6.0.0-beta.4; Release reset to 1.

* Tue Dec 01 2026 gmipf <gmipf64@gmail.com> - 6.0.0~beta.3-1
- Automated sync to upstream Aaru v6.0.0-beta.3; Release reset to 1.

* Thu Nov 19 2026 gmipf <gmipf64@gmail.com> - 6.0.0~beta.2-3
- Bash completion: keep a word with a colon whole (_init_completion -n :).
  aaru also takes --opt:value, and readline split such a word at the colon,
  so a following subcommand was not found.

* Thu Nov 19 2026 gmipf <gmipf64@gmail.com> - 6.0.0~beta.2-2
- Ship a bash completion for aaru, generated from the Aaru source by
  scripts/completions/gen.py. It also offers what --help does not list:
  the gui command, the cli branch, and false after the flags that are on
  by default.

* Fri Oct 09 2026 gmipf <gmipf64@gmail.com> - 6.0.0~beta.2-1
- Automated sync to upstream Aaru v6.0.0-beta.2; Release reset to 1.

* Sat Jul 18 2026 gmipf <gmipf64@gmail.com> - 6.0.0~beta.1-3
- Add aarch64 (arm64) support. Bundle the upstream linux_arm64 binary tarball
  alongside linux_amd64 (same version macros, so the watcher bumps both in
  lockstep) and extract the matching one per build arch via %%ifarch;
  ExclusiveArch is now x86_64 aarch64. packit builds ONE SRPM that COPR/OBS build
  across every arch chroot, so bundling both and selecting at %%prep is the only
  correct way. The build-time manpage generator runs the arm64 binary natively on
  the aarch64 builders. arm64 ships UNTESTED -- no hardware drive-access proof
  exists for it; the repackaging path is architecture-neutral but this is
  deliberately not claimed as proven.

* Thu Jul 16 2026 gmipf <gmipf64@gmail.com> - 6.0.0~beta.1-2
- Mark README.md, Changelog.md and CONTRIBUTING.md as %%doc. They were already
  installed, but unmarked, so rpm did not know they were documentation: `rpm -qd
  aaru` came back empty and --excludedocs kept them. The files do not move --
  %%doc on an absolute path only tags. Inherited from upstream's own spec, which
  ships all three unmarked in /opt/Aaru; the Debian lane already had it right,
  where debhelper installs Changelog.md as the package's upstream changelog.

* Thu Jul 16 2026 gmipf <gmipf64@gmail.com> - 6.0.0~beta.1-1
- Automated sync to upstream Aaru v6.0.0-beta.1; Release reset to 1.

* Tue Jul 14 2026 gmipf <gmipf64@gmail.com> - 6.0.0~alpha.19-8
- Ship the launcher icon in the four small hicolor sizes upstream does not
  provide (16, 22, 24, 48), rendered at build time from upstream's 862x862
  master with a Lanczos filter. Those four are the sizes a desktop actually
  draws most -- panel, dock, menu, file-manager list -- and without them the
  theme had to downscale the 32 (or the 512) on the fly for every one of them.
  Upstream's own five sizes (32-512) are still installed byte-for-byte: they are
  his files and may be hand-tuned, so nothing re-renders what already exists.
- %%install now fails the build if any of the nine sizes is missing or empty. A
  launcher with no icon is not something to find out about after shipping.

* Sat Jul 11 2026 gmipf <gmipf64@gmail.com> - 6.0.0~alpha.19-7
- Apply the udev rule in %%post to drives that are ALREADY connected. The file
  trigger in systemd-udev only reloads the rule set, and only at the end of the
  transaction, which does nothing for a floppy that is plugged in at install
  time: measured, the node kept root:disk with no uaccess ACL and reads failed
  with EACCES until it was physically unplugged and replugged. %%post now
  reloads the rules and re-emits a change event for floppy block devices, so
  the drive is usable right after installing.

* Sat Jul 11 2026 gmipf <gmipf64@gmail.com> - 6.0.0~alpha.19-6
- Own the private %%{aarudir} directory in %%files. It was previously left
  unowned, so uninstalling the package orphaned /usr/lib64/aaru. Surfaced by
  openSUSE's stricter 50-check-filelist post-build check (which fails the build
  on unowned directories, where Fedora only warns).

* Fri Jul 10 2026 gmipf <gmipf64@gmail.com> - 6.0.0~alpha.19-5
- Fix 70-aaru-floppy.rules, which never fired. It matched
  ENV{ID_DRIVE_FLOPPY}, a property 80-udisks2.rules only sets at priority
  80 - after this rule runs at priority 70, and after 73-seat-late.rules
  has already applied the device ACL. Neither the GROUP="cdrom"/MODE=0660
  grant nor a uaccess tag could take effect at that point. The rule now
  matches ID_TYPE and ID_USB_TYPE (set by usb_id at priority 60) and tags
  the node "uaccess", so systemd-logind grants an ACL to the user at the
  local desktop seat.
- Floppy dumping now needs no group membership at all. Headless and SSH
  sessions have no seat and must dump as root: the node stays root:disk.
- Drop the false "add yourself to the cdrom group for floppy access"
  advice from the package description and aaru(1). The cdrom-group note
  for optical drives is a separate, still-correct mechanism and stays.

* Thu Jul 02 2026 gmipf <gmipf64@gmail.com> - 6.0.0~alpha.19-4
- Ship a udev rule (70-aaru-floppy.rules) that grants the cdrom group
  read/write on USB floppy block devices (ENV{ID_DRIVE_FLOPPY}) and the
  legacy /dev/fd* controller nodes, so `aaru media dump` can read
  floppies without root. Package-unique filename so it does not collide
  with the equivalent rule in `aaru5` (stable) or `discimagecreator` and
  all three stay co-installable. Group cdrom is Fedora-native (no
  sysusers.d needed); users still add themselves with
  `usermod -aG cdrom <user>`.
- Portability for openSUSE (Leap 15.6 + Tumbleweed): the .NET runtime libs
  are renamed under a %%if 0%%{?suse_version} guard (krb5-libs->krb5,
  openssl-libs->libopenssl3, zlib->libz1, libunwind required by its stable
  soname since Leap ships `libunwind` and Tumbleweed `libunwind8`); `libicu`
  stays portable (openSUSE's ICU packages all provide the virtual `libicu`,
  and .NET fatally aborts without ICU). Fedora/EL names are unchanged. The
  prebuilt binary runs at %%build on both openSUSE chroots, so the full
  generated manpage reference is captured there too; verified via mock.

* Tue Jun 30 2026 gmipf <gmipf64@gmail.com> - 6.0.0~alpha.19-3
- Make the manpage generator self-healing: when the prebuilt aaru binary
  cannot start in the build root (newer-Fedora runtime-library SONAME
  drift — observed on rawhide/f45, where libicu moved past what the
  self-contained .NET bundle links), ship the curated page with a short
  note in place of the auto-generated command reference instead of
  failing the whole build. Stable Fedora (43/44) still gets the full
  generated reference. %%{version} is passed to the generator as the .TH
  version fallback for that degraded case.

* Mon Jun 29 2026 gmipf <gmipf64@gmail.com> - 6.0.0~alpha.19-2
- Generate the aaru(1) manpage from the shipped binary at build time
  instead of carrying a handwritten, hand-maintained command list. A new
  generator (aaru-manpage.sh) walks `aaru --help` across the full command
  tree and splices the verbatim reference into the curated aaru.1.in
  template, so the command/option reference can no longer drift from the
  installed version. Upstream ships no manpage and has no native man
  generator, so this is done entirely on the packaging side.
- Pin LC_ALL=C while harvesting help so the captured text is the English
  invariant resources and width-stable (80 columns) regardless of the
  build host locale; runs offline against bundled data.
- Add BuildRequires for the .NET native runtime libraries (libicu,
  krb5-libs, libunwind, openssl-libs, zlib) and gawk so the binary can
  run during %%build.

* Mon Jun 15 2026 gmipf <gmipf64@gmail.com> - 6.0.0~alpha.19-1
- Wipe COPR package history (copr-cli delete-package aaru) and
  rebuild fresh under the tilde-style convention without an Epoch
  field. The earlier Epoch=1 bump documented below was an artifact
  of the format migration from 0.alpha.NN.M-style Release; clearing
  the COPR side first lets us go back to implicit Epoch=0.
- Same upstream payload and install layout as the previous .2 build,
  only the NEVRA presentation changes.

* Mon Jun 15 2026 gmipf <gmipf64@gmail.com> - 1:6.0.0~alpha.19-1
- Migrate to upstream-style tilde versioning (Version: 6.0.0~alpha.19,
  Release: 1). Matches the upstream pkg/rpm/aaru.spec convention and
  removes the leading-0.Release hack now that ~ does the pre-release
  sort cleanly. Future bumps will just edit %%{aaruprerel}.
- Bump Epoch to 1 (was implicit 0): the new Version sorts LOWER than
  the previous Release form (6.0.0~alpha.19 < 6.0.0), so without Epoch
  the format switch would look like a downgrade to dnf. Epoch=1 is
  permanent from here on out.

* Mon Jun 15 2026 gmipf <gmipf64@gmail.com> - 6.0.0-0.alpha.19.2
- Move install layout from /opt/Aaru to %%{_libdir}/aaru — Fedora
  packaging guidelines disallow /opt for hosted-COPR packages
- Drop %%post / %%postun / %%posttrans GTK / MIME / desktop-database
  refresh scriptlets; Fedora 26+ ships file triggers in
  hicolor-icon-theme / desktop-file-utils / shared-mime-info that
  refresh those caches automatically when files land in their tree

* Mon Jun 15 2026 gmipf <gmipf64@gmail.com> - 6.0.0-0.alpha.19.1
- Initial COPR build of Aaru v6.0.0-alpha.19
- Repackage of the upstream prebuilt linux_amd64 self-contained .NET
  single-file binary (api.nuget.org is unreachable from COPR's build
  chroot even with enable_net=on, so source-build isn't viable)
- Source tarball is consumed for icons, aaruformat MIME definition,
  and the desktop entry; binary tarball provides the executable and
  the LICENSE/README/Changelog
- Handwritten aaru(1) manpage (upstream provides none)
- X11 library stack in Recommends so headless installs stay lean

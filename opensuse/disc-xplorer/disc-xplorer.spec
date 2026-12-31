# Cargo's release profile sets strip = true, so on EL an auto-generated
# debuginfo/debugsource pair would be empty and the build would fail on it.
# With no debuginfo, the /usr/lib/.build-id links point at nothing.
%global debug_package %{nil}
%global _build_id_links none

%global appdir  %{_libdir}/%{name}

Name:           disc-xplorer
Version:        2.2.12
Release:        0
Summary:        Browse, extract and analyze disc images, and dump discs with redumper

# The vendored crates are linked statically; Cargo.lock in the source tarball
# names them, each under its own license. The app itself is GPL-3.0-only
# (LICENSE, and `license` in src-tauri/Cargo.toml).
License:        GPL-3.0-only
URL:            https://github.com/whatever-industries/disc-xplorer

# A REPACKAGED tarball, as for redumper-gui: upstream's git tag plus every crate
# its Cargo.lock names, vendored, because no build root has network: not COPR's
# chroot, not OBS's. The frontend is built into dist/ in the same step
# (npm ci --ignore-scripts, then vite), because it needs Node 20.19 or newer,
# which most build roots do not have; node_modules is not packed. The app
# embeds dist/ at build time. scripts/rust-vendor-tarball.sh builds the tarball
# for x86_64 and aarch64 and uploads it as a release asset of the packaging
# repo, so every lane builds from the same bytes. Upstream's own Linux build is
# an AppImage, which a distribution cannot ship.
#
# The source tarball comes FIRST: the Debian lane takes the first remote Source
# as its .orig tarball (scripts/obs/gen-deb.sh).
#
# OBS build roots have no network: the _service (download_files) fetches every
# Source: URL below as a package source before the build starts. The recipe
# files carry a URL for that reason too, which keeps them out of _service
# (only an `osc commit` can change that).
Source0:        https://github.com/gmipf/packaging-media-preservation/releases/download/%{name}-vendored-%{version}/%{name}-%{version}-vendored.tar.xz
Source1:        https://raw.githubusercontent.com/gmipf/packaging-media-preservation/main/opensuse/disc-xplorer/disc-xplorer.desktop
Source2:        https://raw.githubusercontent.com/gmipf/packaging-media-preservation/main/opensuse/disc-xplorer/disc-xplorer.1
# The app must not update itself (see the patch). The Fedora file itself, by
# URL; the Debian lane carries a byte-identical copy in debian/patches/.
Patch0:         https://raw.githubusercontent.com/gmipf/packaging-media-preservation/main/fedora/disc-xplorer/disc-xplorer-no-self-update.patch

ExclusiveArch:  x86_64 aarch64

# Upstream states no rust-version; the highest one in its Cargo.lock is 1.89.
# The literal below is the DERIVED floor: the lowest rustc among the targets
# this package ships to, on every lane (today Ubuntu 22.04/24.04's versioned
# rustc-1.91 sets it). scripts/rust-targets.tsv in the packaging repo is
# authoritative; scripts/msrv-sync.sh writes this line from it, and lint.sh and
# status.sh fail if the two drift apart.
BuildRequires:  rust >= 1.91
BuildRequires:  cargo
BuildRequires:  gcc
# libflac-sys builds the bundled libFLAC with CMake, and FLAC's project() names
# no LANGUAGES, so CMake also looks for a C++ compiler.
BuildRequires:  gcc-c++
BuildRequires:  cmake
# The webview and the toolkit around it.
BuildRequires:  pkgconfig(webkit2gtk-4.1)
BuildRequires:  pkgconfig(javascriptcoregtk-4.1)
BuildRequires:  pkgconfig(libsoup-3.0)
BuildRequires:  pkgconfig(gtk+-3.0)
BuildRequires:  desktop-file-utils
# Renders the four hicolor sizes upstream does not ship (see %%install).
BuildRequires:  ImageMagick
# NOT redundant with the Requires below: openSUSE's 50-check-filelist FAILS the
# build on a directory no installed package owns, so the hicolor tree has to
# exist in the build root. Same as redumper-gui.
BuildRequires:  hicolor-icon-theme
# Makes the redumper symlink in %%install RESOLVE at build time: openSUSE's
# brp-25-symlink fails the build on a link whose target exists neither in the
# build root nor on the system (measured on redumper-gui). It is a hard Requires
# anyway, so this changes nothing about the shipped package.
BuildRequires:  redumper-dx

# The bundled redumper: upstream ships one build next to the app and runs it
# from there. A package cannot add a second /usr/bin/redumper, so that build
# is packaged as redumper-dx (version = the build number) and linked in below.
Requires:       redumper-dx
Requires:       hicolor-icon-theme
# The dump logs go into a 7z archive when 7zz, 7z or 7za is on PATH; without
# one the app writes a ZIP instead.
Recommends:     7zip

%description
Disc Xplorer browses disc images and physical discs without mounting them:
ISO 9660, UDF, HFS, FAT and FATX, the console filesystems of GameCube, Wii,
Wii U, Xbox, 3DO, PC Engine and CD-i, and archives inside them. It extracts
files, plays and exports audio tracks, shows sectors in hex, converts
between image formats (CSO, ZSO, GCZ, WBFS, WUX, CHD to CUE/BIN, ECM) and
merges or splits CUE/BIN tracks.

It also dumps physical discs with redumper and shows the dump's progress,
error counters and logs. Upstream bundles one redumper build; this package
depends on redumper-dx, which carries exactly that build, and runs it. The
rolling redumper package can be installed next to it.

The app does not update itself; updates come through the package manager.

%prep
%autosetup -p1 -n %{name}-%{version}

%build
# Crates come from the vendored tree in the tarball (.cargo/config.toml
# redirects crates-io at it), so the build must never reach for the network.
# --locked: the build uses exactly the Cargo.lock the tarball was vendored
# from, or fails.
export CARGO_NET_OFFLINE=true
cd src-tauri
# tauri-build checks at build time that the bundled redumper exists, under
# its target-triple name. This build bundles none (the package links in
# redumper-dx), so an empty stand-in satisfies the check; it is not installed.
triple=$(rustc -vV | sed -n 's/^host: //p')
test -n "$triple"
install -m 0755 /dev/null binaries/redumper-$triple
# tauri/custom-protocol is what `tauri build` adds: the app serves the dist/
# embedded at build time. Without it, it loads upstream's development server
# from http://localhost:1420 and shows an empty window.
cargo build --release --offline --locked --features tauri/custom-protocol

%install
# The real binary lives in a private directory, and /usr/bin gets a symlink.
# The app runs its bundled redumper from the directory of current_exe(), which
# on Linux resolves the symlink, so it looks in %%{appdir} -- where the link to
# redumper-dx is. The binary cargo writes is named after the crate, tauri-app;
# upstream's bundler renames it to disc-xplorer, and so does this.
install -D -m 0755 src-tauri/target/release/tauri-app %{buildroot}%{appdir}/%{name}
ln -s %{_bindir}/redumper-dx %{buildroot}%{appdir}/redumper
install -d %{buildroot}%{_bindir}
ln -s ../%{_lib}/%{name}/%{name} %{buildroot}%{_bindir}/%{name}

# The manpage is installed verbatim, with the version its author wrote into
# it; the text is hand-written and does not move with every release.
install -D -m 0644 %{SOURCE2} %{buildroot}%{_mandir}/man1/%{name}.1

desktop-file-install --dir=%{buildroot}%{_datadir}/applications %{SOURCE1}

# Upstream ships 32, 64, 128, 256 (128x128@2x) and 512 (icon.png); those are
# installed byte for byte. 16, 22, 24 and 48 are rendered from the 512 with a
# Lanczos filter. Both openSUSE targets carry ImageMagick 7 (`magick`); the
# probe keeps this spec interchangeable with the Fedora one.
if command -v magick >/dev/null 2>&1; then IM=magick; else IM=convert; fi
icons=src-tauri/icons
for px in 16 22 24 48; do
    install -d %{buildroot}%{_datadir}/icons/hicolor/${px}x${px}/apps
    $IM $icons/icon.png -filter Lanczos -resize ${px}x${px} \
        %{buildroot}%{_datadir}/icons/hicolor/${px}x${px}/apps/%{name}.png
done
install -D -p -m 0644 $icons/32x32.png      %{buildroot}%{_datadir}/icons/hicolor/32x32/apps/%{name}.png
install -D -p -m 0644 $icons/64x64.png      %{buildroot}%{_datadir}/icons/hicolor/64x64/apps/%{name}.png
install -D -p -m 0644 $icons/128x128.png    %{buildroot}%{_datadir}/icons/hicolor/128x128/apps/%{name}.png
install -D -p -m 0644 $icons/128x128@2x.png %{buildroot}%{_datadir}/icons/hicolor/256x256/apps/%{name}.png
install -D -p -m 0644 $icons/icon.png       %{buildroot}%{_datadir}/icons/hicolor/512x512/apps/%{name}.png

%check
desktop-file-validate %{buildroot}%{_datadir}/applications/%{name}.desktop
# Every size must be there, and at the size its directory names: an icon
# that is missing, or a 256 that is really a 128, is found here and not by
# a user looking at a blurry launcher.
if command -v magick >/dev/null 2>&1; then ID="magick identify"; else ID=identify; fi
for px in 16 22 24 32 48 64 128 256 512; do
    f=%{buildroot}%{_datadir}/icons/hicolor/${px}x${px}/apps/%{name}.png
    test "$($ID -format '%%wx%%h' "$f")" = "${px}x${px}" \
        || { echo "icon $f is not ${px}x${px}"; exit 1; }
done
# The dumper link must resolve: it is what the app runs. By the time this
# section runs, brp-25-symlink (brp-check-suse) has rewritten the absolute link as
# ../../bin/redumper-dx, so resolve it from the link's own directory, as the
# installed system will, and see that the target is there (BuildRequires).
l=$(readlink %{buildroot}%{appdir}/redumper)
case "$l" in /*) t=$l ;; *) t=%{appdir}/$l ;; esac
test "$(realpath -m "$t")" = %{_bindir}/redumper-dx
test -x %{_bindir}/redumper-dx
# The patch took: the updater plugin is not registered any more. (Not
# `! grep`: the shell's -e does not stop on a negated command.)
if grep -q 'tauri_plugin_updater::Builder' src-tauri/src/lib.rs; then
    echo "the updater plugin is still registered"; exit 1
fi

# DO NOT add %%caps(cap_sys_rawio=ep) here. The app never talks to the drive
# itself; it runs redumper-dx, which carries the capability on its own binary
# (the kernel grants file capabilities from the EXECUTED FILE). And a process
# started from a file with capabilities is non-dumpable, which makes
# xdg-desktop-portal refuse it: every file dialog would fail. That is what
# cap_sys_rawio on MPF.Avalonia did to mpf-gui.
%files
%license LICENSE
%doc README.md
%dir %{appdir}
%{appdir}/%{name}
%{appdir}/redumper
%{_bindir}/%{name}
%{_mandir}/man1/%{name}.1*
%{_datadir}/applications/%{name}.desktop
%{_datadir}/icons/hicolor/*/apps/%{name}.png

%changelog
* Thu Dec 31 2026 gmipf <gmipf64@gmail.com> - 2.2.12-0
- Automated sync to upstream disc-xplorer release v2.2.12.

* Mon Dec 28 2026 gmipf <gmipf64@gmail.com> - 2.2.11-0
- Automated sync to upstream disc-xplorer release v2.2.11.

* Fri Dec 25 2026 gmipf <gmipf64@gmail.com> - 2.2.10-0
- Automated sync to upstream disc-xplorer release v2.2.10.

* Fri Dec 25 2026 gmipf <gmipf64@gmail.com> - 2.2.9-0
- Automated sync to upstream disc-xplorer release v2.2.9.

* Thu Dec 24 2026 gmipf <gmipf64@gmail.com> - 2.2.8-0
- Automated sync to upstream disc-xplorer release v2.2.8.

* Wed Dec 23 2026 gmipf <gmipf64@gmail.com> - 2.2.7-0
- Automated sync to upstream disc-xplorer release v2.2.7.

* Tue Dec 22 2026 gmipf <gmipf64@gmail.com> - 2.2.6-0
- Automated sync to upstream disc-xplorer release v2.2.6.

* Tue Dec 22 2026 gmipf <gmipf64@gmail.com> - 2.2.5-0
- Automated sync to upstream disc-xplorer release v2.2.5.

* Sun Dec 20 2026 gmipf <gmipf64@gmail.com> - 2.2.4-0
- Automated sync to upstream disc-xplorer release v2.2.4.

* Sun Dec 20 2026 gmipf <gmipf64@gmail.com> - 2.2.3-0
- Automated sync to upstream disc-xplorer release v2.2.3.

* Wed Dec 16 2026 gmipf <gmipf64@gmail.com> - 2.1.17-0
- Initial package. Builds Disc Xplorer 2.1.17 (Tauri: Rust with a React
  frontend) from source for x86_64 and aarch64, with every crate and the
  built frontend in the source tarball.
- The bundled redumper comes from redumper-dx, which carries the build
  upstream bundles.
- The self-updater is switched off; updates come through the package manager.

%global debug_package      %{nil}
# Ship upstream's binary byte for byte. It is a .NET single-file bundle: the
# runtime and the native libraries are appended to the ELF, and stripping it
# cuts them off. No debuginfo and no /usr/lib/.build-id links either.
%global __strip            /bin/true
%global _build_id_links    none

# watch-aaru-releases.yml rewrites %%{aaruver} alone, from the same release
# tags as the aaru package.
%global aaruver            6.0.0
%global aarutag            v%{aaruver}
%global tuidir             %{_libdir}/aaru-tui
# openSUSE builds ncurses 6 reentrant: it has no stdscr or COLOR_PAIRS variable,
# which aaru-tui's screen driver reads, so it dies before it draws (exit 255,
# measured 2026-12-26 on Leap 16.0, 16.1 and Tumbleweed). The ncurses 5 build
# has both. The start script puts this directory in front of LD_LIBRARY_PATH; it
# holds libncursesw.so.6, the name the program loads first, as a link to
# libncursesw.so.5.
%global ncursesdir         %{tuidir}/ncurses5

Name:           aaru-tui
Version:        %{aaruver}
Release:        0
Summary:        Browse and inspect disk and disc images in a terminal

License:        GPL-3.0-or-later AND LGPL-2.1-or-later AND MIT
URL:            https://github.com/aaru-dps/Aaru

# Upstream's self-contained release builds, which carry the licence texts and
# README.md beside the program. Both arches are carried and the matching one is
# unpacked per build arch: packit and OBS build ONE source package across every
# arch chroot, so an arch-conditional Source: would ship the x86 binary on
# aarch64.
Source0:        %{url}/releases/download/%{aarutag}/aaru-tui-%{aaruver}_linux_amd64.tar.xz
Source1:        %{url}/releases/download/%{aarutag}/aaru-tui-%{aaruver}_linux_arm64.tar.xz
# The manpage template (the program takes no options, so there is no --help to
# generate it from) and the helper with the /usr/bin start script and the
# selftest: the Fedora lane's files, fetched through their URLs. download_files
# reads every Source: URL, so nothing has to be listed in _service, which only an
# `osc commit` can change. OBS build roots have no network; all of these are
# package sources before the build starts.
Source2:        https://raw.githubusercontent.com/gmipf/packaging-media-preservation/main/fedora/aaru-tui/aaru-tui.1.in
Source3:        https://raw.githubusercontent.com/gmipf/packaging-media-preservation/main/fedora/aaru-tui/aaru-tui-build.sh

ExclusiveArch:  x86_64 aarch64
BuildRequires:  tar
BuildRequires:  xz
# The selftest runs the program on a pseudo terminal.
BuildRequires:  python3
# cmp, in %%check
BuildRequires:  diffutils
# %%check runs the program, so what it loads at run time is needed in the build
# root as well. .NET loads ICU and OpenSSL with dlopen, the text UI loads
# ncurses the same way (measured 2026-12-26 from /proc/<pid>/maps), so no
# automatic dependency names them.
BuildRequires:  libicu
BuildRequires:  libopenssl3
BuildRequires:  libz1
BuildRequires:  libstdc++6
BuildRequires:  libncursesw.so.5()(64bit)

Requires:       libicu
Requires:       libopenssl3
Requires:       libz1
Requires:       libncursesw.so.5()(64bit)

%description
aaru-tui is the text user interface of the Aaru data preservation suite. It
browses a directory in the terminal and shows what kind of image each file is,
its partitions and filesystems, and its sectors as hexadecimal. It reads image
files only: it dumps nothing from drives and writes nothing to an image. The
aaru package is the command line and graphical program that does that.

Upstream's program sends a report to the Aaru developers' server at every
start, with its command line, without asking. /usr/bin/aaru-tui starts it with
its proxy variables pointing at a closed local port, so nothing is sent.

Self-contained .NET program, repackaged unmodified from the upstream release.

%prep
%setup -q -c -T
%ifarch aarch64
tar -xJf %{SOURCE1}
%else
tar -xJf %{SOURCE0}
%endif

%build
# Nothing to compile.
sed -e 's|@VERSION@|%{version}|g' -e 's|@LIBDIR@|%{_libdir}|g' %{SOURCE2} > aaru-tui.1

%install
install -D -p -m 0755 aaru-tui %{buildroot}%{tuidir}/aaru-tui
install -d %{buildroot}%{_bindir} %{buildroot}%{ncursesdir}
# Relative, as openSUSE wants it: an absolute link is rewritten to this by
# brp-25-symlink, which the build service runs after %%install.
ln -s ../../libncursesw.so.5 %{buildroot}%{ncursesdir}/libncursesw.so.6
sh %{SOURCE3} wrapper %{tuidir}/aaru-tui %{ncursesdir} > %{buildroot}%{_bindir}/aaru-tui
chmod 0755 %{buildroot}%{_bindir}/aaru-tui
install -D -p -m 0644 aaru-tui.1 %{buildroot}%{_mandir}/man1/aaru-tui.1

%check
# Run the program just installed, on this builder's CPU: the screen has to name
# this version. On aarch64 the only run of the arm64 build before a user's.
# The shipped ncurses link dangles inside the buildroot, which holds no system
# libraries (openSUSE's ncurses 6 would be loaded instead: exit 255). So a copy
# of the link goes into a tree that has the ncurses 5 library where an installed
# system has it.
mkdir -p check%{ncursesdir}
ln -sf %{_libdir}/libncursesw.so.5 check%{_libdir}/libncursesw.so.5
cp -P %{buildroot}%{ncursesdir}/libncursesw.so.6 check%{ncursesdir}/
sh %{SOURCE3} selftest %{buildroot}%{tuidir}/aaru-tui %{version} "$PWD/check%{ncursesdir}"
sh -n %{buildroot}%{_bindir}/aaru-tui
# After every post-install step of this distro's rpm: still the upstream file.
cmp aaru-tui %{buildroot}%{tuidir}/aaru-tui

%files
%license LICENSE
%license LICENSE.MIT
%license LICENSE.LGPL
%doc README.md
%doc Changelog.md
%doc CONTRIBUTING.md
%{_bindir}/aaru-tui
%dir %{tuidir}
%{tuidir}/aaru-tui
%dir %{ncursesdir}
%{ncursesdir}/libncursesw.so.6
%{_mandir}/man1/aaru-tui.1*

%changelog
* Sat Dec 26 2026 gmipf <gmipf64@gmail.com> - 6.0.0-0
- Initial package. Repackages upstream's self-contained aaru-tui 6.0.0 for
  x86_64 and aarch64.
- /usr/bin/aaru-tui starts it with its proxy variables pointing at a closed
  local port: upstream's program reports to the Aaru developers' server at
  every start without asking.
- The start script also makes it load ncurses 5: openSUSE's ncurses 6 lacks
  the variables its screen driver reads, and it would not start.
- aaru-tui(1) is written for this package; upstream ships no manpage.

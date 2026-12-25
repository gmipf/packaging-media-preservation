# The C extensions are built by pip inside the build tree; their debug data
# is stripped at install and no debuginfo package is made, as for ps3dec. With
# no debuginfo, the /usr/lib/.build-id links point at nothing.
%global debug_package %{nil}
# The same upstream release with other vendored dependencies is another tarball:
# -2, -3, ... (scripts/vendor-pins.py); empty for a release's first one.
%global vendorrev -2
%global _build_id_links none

# EL8's default python3 is 3.6, which greaseweazle (3.8 or newer) does not run
# on. Its python3.12 stack does: python3.12-rpm-macros points %%{python3} and
# %%{python3_version} at it (measured 2026-12-15), so everything below names
# the interpreter through those macros; only the python(abi) it requires is
# written out (see there).
%if 0%{?rhel} == 8
%global pyp python3.12
%else
%global pyp python3
%endif

Name:           greaseweazle
Version:        1.23
Release:        3%{?dist}
Summary:        Read and write floppy disks at the flux level with a Greaseweazle

# greaseweazle itself is Unlicense. The package's private directory also holds
# the vendored bitarray (PSF-2.0), crcmod (MIT) and pyserial (BSD-3-Clause);
# their license files ship next to greaseweazle's.
License:        Unlicense AND PSF-2.0 AND MIT AND BSD-3-Clause
URL:            https://github.com/keirf/greaseweazle

# A REPACKAGED tarball: upstream's git tag WITHOUT td0_lzss.c, which is not
# freely licensed (Dave Dunfield's TD02IMD, "All rights reserved"; Debian
# leaves it out too), PLUS the pinned PyPI sdists of bitarray, crcmod and
# pyserial in vendor/, because most targets lack bitarray 3 and no build root
# has network. scripts/python-vendor-tarball.sh builds it and uploads it as a
# release asset of the packaging repo, so every lane builds from the same
# bytes.
#
# The source tarball comes FIRST: the Debian lane takes the first remote Source
# as its .orig tarball (scripts/obs/gen-deb.sh).
Source0:        https://github.com/gmipf/packaging-media-preservation/releases/download/%{name}-vendored-%{version}%{vendorrev}/%{name}-%{version}-vendored.tar.xz
# Installs the private directory, writes gw and gw(1), and runs the selftest.
# One file for every lane: the openSUSE spec reads it through its URL, the
# Debian lane carries a byte-identical copy in debian/.
Source1:        greaseweazle-build.sh
# Bash completion, generated from the upstream source at the release this spec
# builds (scripts/completions/gen.py; the watcher regenerates it on every bump).
Source2:        gw.bash-completion
# Older rpm configs (EL8) do not define %%{bash_completions_dir}; this is the
# path it stands for everywhere it does.
%{!?bash_completions_dir:%global bash_completions_dir %{_datadir}/bash-completion/completions}
# Drops td0_lzss.c from the build (see Source0); the Debian lane carries a
# byte-identical copy in debian/patches/.
Patch0:         greaseweazle-no-td02imd.patch

BuildRequires:  gcc
BuildRequires:  %{pyp}-devel
BuildRequires:  %{pyp}-pip
BuildRequires:  %{pyp}-setuptools
BuildRequires:  %{pyp}-wheel
# gw(1) is written by running `gw <action> --help` for every action (see
# %%install), and the info action imports requests as it loads.
BuildRequires:  %{pyp}-requests
%if 0%{?rhel} == 8
BuildRequires:  python3.12-rpm-macros
%endif
# Provides %%{_udevrulesdir}.
BuildRequires:  systemd-rpm-macros
# The C extensions are built for exactly this Python (their file names carry
# its ABI tag), in a directory the dependency generators do not scan.
%if 0%{?rhel} == 8
# Written out on EL8: the SRPM is made before any BuildRequires is installed,
# and there %%{python3_version} asks for a /usr/bin/python3.6 the build root
# does not have and comes back empty (COPR build 11495982).
Requires:       python(abi) = 3.12
%else
Requires:       python(abi) = %{python3_version}
%endif
# `gw info` and `gw update` ask GitHub for the latest firmware. requests comes
# from the distribution, so it takes the distribution's security updates.
Requires:       %{pyp}-requests

%description
Greaseweazle is a USB adapter that connects a PC floppy drive, or a Shugart
drive of an older machine, to a computer and reads and writes the disk's
magnetic flux directly. gw, its host tool, reads disks into flux images
(SCP, HFE, KryoFlux) or decoded sector images (IMG, ADF, D64, IMD and many
more), writes images back, converts between image formats without an
adapter attached, and updates the adapter's firmware.

A udev rule grants the user logged in at the seat access to a connected
Greaseweazle, so gw needs neither sudo nor a group such as dialout.

This build leaves out the decompressor for Teledisk images with advanced
compression, which is not freely licensed, as Debian's package does; every
other Teledisk image can be read. bitarray, crcmod and pyserial are built
into the package's own directory.

%prep
%autosetup -p1 -n %{name}-%{version}

%build
# pip builds the vendored sdists and greaseweazle for %%{python3} and installs
# them into a staging directory in the build tree, offline.
sh %{SOURCE1} install %{python3} %{version} _stage

%install
mkdir -p %{buildroot}%{_libdir}/greaseweazle
cp -a _stage/. %{buildroot}%{_libdir}/greaseweazle/
# pip leaves the extensions' debug data in; strip it here, since no
# debuginfo package takes it (see the top).
%{__strip} --strip-unneeded %{buildroot}%{_libdir}/greaseweazle/*/*.so \
    %{buildroot}%{_libdir}/greaseweazle/*/*/*.so
sh %{SOURCE1} compile %{python3} %{buildroot}%{_libdir}/greaseweazle %{_libdir}/greaseweazle
mkdir -p %{buildroot}%{_bindir}
sh %{SOURCE1} wrapper /usr/bin/python%{python3_version} %{_libdir}/greaseweazle > %{buildroot}%{_bindir}/gw
chmod 0755 %{buildroot}%{_bindir}/gw
# gw(1) from the help of every action; the generator fails the build rather
# than write a page without them.
mkdir -p %{buildroot}%{_mandir}/man1
sh %{SOURCE1} manpage %{python3} _stage %{version} > %{buildroot}%{_mandir}/man1/gw.1
# Upstream's own rule: uaccess for the adapter's USB device and its ttyACM
# node, ModemManager kept off it, and the /dev/greaseweazle link.
install -D -p -m 0644 scripts/49-greaseweazle.rules \
    %{buildroot}%{_udevrulesdir}/49-greaseweazle.rules
install -D -p -m 0644 %{SOURCE2} %{buildroot}%{bash_completions_dir}/gw

%check
# Runs the private directory as built, on this builder's CPU: the compiled
# routines must load, and test images in three disk formats must survive a
# round trip through a flux image byte for byte.
sh %{SOURCE1} selftest %{python3} _stage

%post
# Make the udev rule take effect on an adapter that is ALREADY connected. The
# file trigger in systemd-udev only reloads the rule set, and it runs at the
# very end of the transaction, so a Greaseweazle plugged in now would stay
# root-only until it is unplugged. Reload, then re-emit a change event for
# the adapter's USB device and the ttyACM nodes. Best effort: a container or
# chroot has no udevd.
udevadm control --reload-rules >/dev/null 2>&1 || :
udevadm trigger --subsystem-match=usb --attr-match=product=Greaseweazle --action=change >/dev/null 2>&1 || :
udevadm trigger --subsystem-match=tty --sysname-match='ttyACM*' --action=change >/dev/null 2>&1 || :

%files
%license COPYING vendor-licenses/*
%doc README.md RELEASE_NOTES
%{_bindir}/gw
%{_libdir}/greaseweazle/
%{_mandir}/man1/gw.1*
%{bash_completions_dir}/gw
%{_udevrulesdir}/49-greaseweazle.rules

%changelog
* Fri Dec 25 2026 gmipf <gmipf64@gmail.com> - 1.23-3
- Vendored dependencies moved: bitarray 3.12.5 -> 3.13.0.

* Tue Dec 15 2026 gmipf <gmipf64@gmail.com> - 1.23-2
- EL8: python(abi) = 3.12 written out. COPR makes the SRPM before
  python3.12-rpm-macros is installed, and there %%{python3_version} came
  back empty.

* Tue Dec 15 2026 gmipf <gmipf64@gmail.com> - 1.23-1
- Initial package. Greaseweazle 1.23 with bitarray 3.12.5, crcmod 1.7 and
  pyserial 3.5 built into its own directory, so it installs on every target,
  including those whose bitarray is older than the 3.0 it needs.
- Leaves out td0_lzss.c, which is not freely licensed: Teledisk images with
  advanced compression cannot be read, as with Debian's package.
- Ships upstream's udev rule, so gw needs neither sudo nor a group.
- gw(1) is generated from the help of every action. Upstream ships no manpage.
- The build converts IBM PC, Amiga and Commodore 64 test images to flux and
  back and compares them byte for byte.

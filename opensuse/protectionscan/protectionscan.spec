%global debug_package      %{nil}
# Ship upstream's binary byte for byte. It is a .NET single-file bundle: the
# runtime and a native library are appended to the ELF, and stripping it cuts
# them off. No debuginfo, and none of the /usr/lib/.build-id links EL's rpm
# still makes without it. The rest of the post-install steps stay (they
# compress the manpage); %%check proves none of them touched the binary.
%global __strip            /bin/true
%global _build_id_links    none

# The BinaryObjectScanner release, and the .NET version in its asset names.
# watch-protectionscan.yml moves both, and the sha256 pins of the two zips in
# protectionscan-build.sh with them.
%global psver  3.10.1
%global psnet  net11.0

Name:           protectionscan
Version:        %{psver}
Release:        0
Summary:        Find copy protection, DRM and packers in files and folders

License:        MIT
URL:            https://github.com/SabreTools/BinaryObjectScanner

# The source tarball comes FIRST: the Debian lane takes the first remote Source
# as its .orig tarball (scripts/obs/gen-deb.sh). Nothing in it is compiled
# (that needs the .NET 11 SDK, which no target carries); it brings LICENSE and
# README.md, which the zips do not.
Source0:        %{url}/archive/%{psver}.tar.gz#/protectionscan-%{psver}.tar.gz
# Upstream's self-contained release builds. Both arches are carried and the
# matching one is unpacked per build arch: packit and OBS build ONE source
# package across every arch chroot, so an arch-conditional Source: would ship
# the x86 binary on aarch64. Each zip must match its sha256 pin in Source3.
Source1:        %{url}/releases/download/%{psver}/ProtectionScan_%{psver}_%{psnet}_linux-x64_release.zip
Source2:        %{url}/releases/download/%{psver}/ProtectionScan_%{psver}_%{psnet}_linux-arm64_release.zip
# The pins, the /usr/bin wrapper with its glibc guard, the manpage generator
# and the selftest: the Fedora lane's file, fetched through its URL
# (download_files reads every Source: URL, so nothing has to be listed in
# _service, which only an `osc commit` can change). One copy fewer to drift;
# the Debian lane carries the other one in debian/.
#
# OBS build roots have no network: download_files fetches all of the above as
# package sources first, and rpmbuild resolves each Source: to its basename.
# The .deb is built from the same downloaded files.
Source3:        https://raw.githubusercontent.com/gmipf/packaging-media-preservation/main/fedora/protectionscan/protectionscan-build.sh

# Bash completion, generated from the upstream source at the release this spec
# builds (scripts/completions/gen.py). A recipe file like the one above.
Source4:        https://raw.githubusercontent.com/gmipf/packaging-media-preservation/main/opensuse/protectionscan/protectionscan.bash-completion
# Older rpm configs (EL8) do not define %%{bash_completions_dir}; this is the
# path it stands for everywhere it does.
%{!?bash_completions_dir:%global bash_completions_dir %{_datadir}/bash-completion/completions}

ExclusiveArch:  x86_64 aarch64
BuildRequires:  unzip
BuildRequires:  gawk
# cmp, in %%check
BuildRequires:  diffutils
# %%build and %%check run the binary. Invariant globalization keeps ICU out of
# the build root (protectionscan-build.sh); libstdc++ is in the binary's NEEDED.
%if 0%{?suse_version}
BuildRequires:  libstdc++6
%else
BuildRequires:  libstdc++
%endif
# .NET loads ICU with dlopen, so no automatic dependency names it. Measured
# with LD_DEBUG during a real scan: ICU and the bundled native library are all
# it loads beyond its NEEDED, which rpm's ELF scan declares by itself.
Requires:       libicu

%description
ProtectionScan is the command-line program of BinaryObjectScanner, the
library MPF uses to detect copy protection on a disc. It scans files and
folders, and the archives it can open in them, and reports the copy
protections, DRM and executable packers it recognizes, by the content of a
file and by its path.

The command is protectionscan. The result of each scan is printed and also
written to protection-<date>_<time>.txt in the current directory.

On a system with a glibc older than 2.34, such as Enterprise Linux 8, the
library ProtectionScan opens compressed archives with does not load, and a
protection inside such an archive would go unreported without an error.
There protectionscan scans only with -na (--no-archives).

Self-contained .NET program, repackaged unmodified from the upstream release.

%prep
%setup -q -n BinaryObjectScanner-%{psver}
# Both zips against their pins, before anything is unpacked: a re-uploaded
# asset of either arch fails every build, not just the build of its own arch.
sh %{SOURCE3} verify %{SOURCE1} %{SOURCE2}
%ifarch aarch64
unzip -q %{SOURCE2} -d bin
%else
unzip -q %{SOURCE1} -d bin
%endif
chmod 0755 bin/ProtectionScan

%build
# Nothing to compile. The OPTIONS of protectionscan(1) come from the binary's
# own --help; the generator fails the build rather than write a page without them.
sh %{SOURCE3} manpage bin/ProtectionScan %{version} %{_libdir} > protectionscan.1

%install
install -D -p -m 0755 bin/ProtectionScan %{buildroot}%{_libdir}/protectionscan/ProtectionScan
install -d %{buildroot}%{_bindir}
sh %{SOURCE3} wrapper %{_libdir}/protectionscan/ProtectionScan > %{buildroot}%{_bindir}/protectionscan
chmod 0755 %{buildroot}%{_bindir}/protectionscan
install -D -p -m 0644 protectionscan.1 %{buildroot}%{_mandir}/man1/protectionscan.1
install -D -p -m 0644 %{SOURCE4} %{buildroot}%{bash_completions_dir}/protectionscan

%check
# Run the binary just installed, on this builder's CPU: --help and a scan that
# must report SafeDisc. On aarch64 the only run of the arm64 build before a
# user's.
sh %{SOURCE3} selftest %{buildroot}%{_libdir}/protectionscan/ProtectionScan
sh -n %{buildroot}%{_bindir}/protectionscan
# After every post-install step of this distro's rpm: still the file in the zip.
cmp bin/ProtectionScan %{buildroot}%{_libdir}/protectionscan/ProtectionScan

%files
%license LICENSE
%doc README.md
%{_bindir}/protectionscan
%dir %{_libdir}/protectionscan
%{_libdir}/protectionscan/ProtectionScan
%{_mandir}/man1/protectionscan.1*
%dir %{_datadir}/bash-completion
%dir %{bash_completions_dir}
%{bash_completions_dir}/protectionscan

%changelog
* Thu Dec 17 2026 gmipf <gmipf64@gmail.com> - 3.10.1-0
- Automated sync to upstream ProtectionScan 3.10.1.

* Mon Dec 14 2026 gmipf <gmipf64@gmail.com> - 3.10.0-0
- Initial package. Repackages upstream's self-contained ProtectionScan
  3.10.0 for x86_64 and aarch64; the build checks both zips against their
  sha256 and runs a scan that must find SafeDisc.
- protectionscan(1) is generated from the binary's --help. Upstream ships no
  manpage.
- Below glibc 2.34 the protectionscan wrapper refuses a scan that opens
  archives: the library ProtectionScan opens them with does not load there,
  and a .tar.gz went unscanned with exit code 0 on AlmaLinux 8.

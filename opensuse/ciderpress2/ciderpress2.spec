%global debug_package      %{nil}
# Ship upstream's files byte for byte: they are already stripped, and a .NET
# application has nothing for debuginfo. No /usr/lib/.build-id links either:
# the runtime libraries are Microsoft's builds, and another package carrying
# the same build would claim the same links. The rest of the post-install
# steps stay (they compress the manpage); %%check proves none of them touched
# a program file.
%global __strip            /bin/true
%global _build_id_links    none

# Everything in the program directory is private to cp2: nothing there is a
# library for other packages to link, and the two libraries it links to that
# no package should be pulled in for stay out of Requires. libmscordaccore.so
# is one of its own (libmscordbi.so links it, for a debugger), liblttng-ust
# is for event tracing, which the runtime loads libcoreclrtraceptprovider.so
# for only when that library is installed. mono(...): with mono-devel in the
# build root, its generator turns every assembly reference of the .NET files
# into a Requires no package provides (built on Fedora 44 with mono-devel
# 6.14: 200 of them, mono(System.Data.Odbc) among them); the runtime they
# resolve to is in the program directory.
%global __provides_exclude_from ^%{_libdir}/ciderpress2/.*$
%global __requires_exclude      ^(libmscordaccore\\.so|liblttng-ust\\.so|mono\\()

# The CiderPress II release. watch-ciderpress2.yml moves it, and the sha256
# pin of the zip in ciderpress2-build.sh with it.
%global cp2ver 1.2.0

Name:           ciderpress2
Version:        %{cp2ver}
Release:        0
Summary:        Work with disk images and file archives of vintage Apple computers

# NList.Data, a file of the Nifty List desk accessory embedded in the code,
# is "Copyright David A. Lyons" with no license named (LegalStuff.txt).
License:        Apache-2.0
URL:            https://github.com/fadden/CiderPress2

# The source archive comes FIRST: the Debian lane takes the first remote Source
# as its .orig tarball (scripts/obs/gen-deb.sh). Nothing in it is compiled
# (that needs the .NET 8 SDK, which COPR cannot fetch packages for); it brings
# LICENSE and NOTICE, and the TestData the tests in %%check run on.
Source0:        %{url}/archive/v%{cp2ver}.tar.gz#/ciderpress2-%{cp2ver}.tar.gz
# Upstream's self-contained release build. Upstream builds no linux-arm64.
# It must match its sha256 pin in Source2.
Source1:        %{url}/releases/download/v%{cp2ver}/cp2_%{cp2ver}_linux-x64_sc.zip
# The pin, the program file list, the /usr/bin wrapper, the manpage generator
# and the selftest: the Fedora lane's file, fetched through its URL
# (download_files reads every Source: URL, so nothing has to be listed in
# _service, which only an `osc commit` can change). One copy fewer to drift;
# the Debian lane carries the other one in debian/.
#
# OBS build roots have no network: download_files fetches all of the above as
# package sources first, and rpmbuild resolves each Source: to its basename.
# The .deb is built from the same downloaded files.
Source2:        https://raw.githubusercontent.com/gmipf/packaging-media-preservation/main/fedora/ciderpress2/ciderpress2-build.sh

# Bash completion, generated from the upstream source at the release this spec
# builds (scripts/completions/gen.py). A recipe file like the one above.
Source3:        https://raw.githubusercontent.com/gmipf/packaging-media-preservation/main/opensuse/ciderpress2/cp2.bash-completion
# Older rpm configs (EL8) do not define %%{bash_completions_dir}; this is the
# path it stands for everywhere it does.
%{!?bash_completions_dir:%global bash_completions_dir %{_datadir}/bash-completion/completions}

ExclusiveArch:  x86_64
BuildRequires:  unzip
BuildRequires:  gawk
# cmp, in %%check
BuildRequires:  diffutils
# %%build and %%check run cp2: the libraries in its NEEDED, and ICU, which
# .NET loads with dlopen.
BuildRequires:  libicu
%if 0%{?suse_version}
BuildRequires:  libstdc++6
BuildRequires:  libz1
%else
BuildRequires:  libstdc++
BuildRequires:  zlib
%endif
# .NET loads ICU with dlopen, so no automatic dependency names it. Measured
# with LD_DEBUG while cp2 created, filled and listed a ProDOS image and a zip:
# ICU is all it loads beyond the NEEDED of its files, which rpm's ELF scan
# declares by itself (zlib among them).
Requires:       libicu

%description
CiderPress II works with the disk images and file archives of vintage Apple
computers, the Apple II line and early Macintoshes. It lists, adds,
extracts, imports, exports, copies, renames, moves, deletes and tests files
in them, creates new disk images, reads and writes metadata, blocks and
sectors, and copies whole partitions.

This package holds the command-line program, cp2. The desktop GUI of
CiderPress II is written for Windows and is not part of it.

Self-contained .NET program, repackaged unmodified from the upstream release.

%prep
%setup -q -n CiderPress2-%{cp2ver}
sh %{SOURCE2} verify %{SOURCE1}
unzip -q %{SOURCE1} -d release

%build
# Nothing to compile. The COMMANDS and OPTIONS of cp2(1) come from cp2's own
# help; the generator fails the build rather than write a page without them.
sh %{SOURCE2} manpage release/cp2 %{version} %{_libdir} > cp2.1

%install
sh %{SOURCE2} install release %{buildroot}%{_libdir}/ciderpress2
install -d %{buildroot}%{_bindir}
sh %{SOURCE2} wrapper %{_libdir}/ciderpress2/cp2 > %{buildroot}%{_bindir}/cp2
chmod 0755 %{buildroot}%{_bindir}/cp2
install -D -p -m 0644 cp2.1 %{buildroot}%{_mandir}/man1/cp2.1
install -D -p -m 0644 %{SOURCE3} %{buildroot}%{bash_completions_dir}/cp2
install -d docs-zip
install -p -m 0644 release/Manual-cp2.md release/sample.cp2rc release/LegalStuff.txt docs-zip/

%check
# Run the program just installed, on this builder's CPU: upstream's own
# program and library tests, on the TestData of the source archive.
sh %{SOURCE2} selftest %{buildroot}%{_libdir}/ciderpress2/cp2 TestData
sh -n %{buildroot}%{_bindir}/cp2
# After every post-install step of this distro's rpm: still the files in the zip.
sh %{SOURCE2} same release %{buildroot}%{_libdir}/ciderpress2

%files
%license LICENSE NOTICE docs-zip/LegalStuff.txt
%doc README.md docs-zip/Manual-cp2.md docs-zip/sample.cp2rc
%{_bindir}/cp2
%{_libdir}/ciderpress2/
%{_mandir}/man1/cp2.1*
%dir %{_datadir}/bash-completion
%dir %{bash_completions_dir}
%{bash_completions_dir}/cp2

%changelog
* Mon Dec 14 2026 gmipf <gmipf64@gmail.com> - 1.2.0-0
- Initial package. Repackages upstream's self-contained cp2 1.2.0 for
  x86_64; the build checks the zip against its sha256 and runs upstream's
  program and library tests.
- cp2(1) is generated from cp2's help. Upstream ships no manpage.

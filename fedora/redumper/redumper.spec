%global debug_package %{nil}
# ...and with debuginfo off, the /usr/lib/.build-id/ links rpm still makes on EL
# point at debuginfo that does not exist. Worse, they COLLIDE: `redumper` and
# `redumper<N>` ship the same upstream binary whenever the rolling build equals a
# pinned one, so both claim the same build-id path and stop being co-installable.
# Measured 2026-07-16 on EL10 with rolling == 732: `dnf install redumper mpf-cli`
# (mpf recommends redumper732) died on "/usr/lib/.build-id/db/ea49...ce
# kollidiert". EL ONLY -- Fedora's rpm drops the links together with
# debug_package, EL's does not, which is exactly why building and testing on
# Fedora never showed it. aaru/aaru5/mpf already set this; these did not.
%global _build_id_links none

Name:           redumper
Version:        794
Release:        1%{?dist}
Summary:        A low-level byte-perfect CD disc dumper

License:        GPL-3.0-only
URL:            https://github.com/superg/redumper

# Repackage of the upstream prebuilt linux-x64 release ZIP. The binary
# inside is a single statically linked ELF (clang + libc++ + -static),
# built by upstream's own CI matching the same toolchain we previously
# used for our source build.
Source0:        %{url}/releases/download/b%{version}/redumper-b%{version}-linux-x64.zip

# arm64 counterpart of Source0. We bundle BOTH arch ZIPs into the one SRPM
# because packit builds a single SRPM that COPR/OBS then build across every
# arch chroot; an arch-conditional Source: would bake one arch's binary into
# the SRPM, so the aarch64 build would ship the x86 binary. We carry both and
# select in %%install via %%ifarch. Same %%{version} macro => the watcher bumps
# both URLs in lockstep on every upstream release.
Source4:        %{url}/releases/download/b%{version}/redumper-b%{version}-linux-arm64.zip

# LICENSE + README aren't shipped in the release zip; fetched separately
# from the same tag so %%license / %%doc work without a full source clone.
Source1:        https://raw.githubusercontent.com/superg/redumper/b%{version}/LICENSE
Source2:        https://raw.githubusercontent.com/superg/redumper/b%{version}/README.md

# Handwritten manpage (upstream provides none), installed VERBATIM. It carries a
# FIXED version marker naming the build its prose was written against (b724) --
# it is deliberately NOT stamped with %%{version}. Stamping the shipped release
# into a hand-written page is a forgery: the header would keep claiming currency
# release after release while the prose quietly aged, and the page even admitted
# as much two paragraphs further down. A fixed marker lets the reader see that
# their binary is newer than the text. (Generated pages are the opposite case --
# there content and version move together, so stamping is honest; that is why
# aaru's generated page stamps and this one does not.)
#
# We also deliberately do NOT use help2man: redumper's --help is a bare option
# dump, while this page carries curated Linux drive-access / device-node /
# examples guidance that help2man would strip out.
Source3:        redumper.1

# Bash completion, generated from the upstream source at the revision this
# spec builds (scripts/completions/gen.py; the watchers regenerate it on
# every bump). It also offers what `redumper --help` does not list.
Source5:        redumper.bash-completion
# Older rpm configs (EL8) do not define %%{bash_completions_dir}; this is the
# path it stands for everywhere it does.
%{!?bash_completions_dir:%global bash_completions_dir %{_datadir}/bash-completion/completions}

ExclusiveArch:  x86_64 aarch64
BuildRequires:  unzip

%description
redumper is a low-level byte-perfect disc dumper for CD, DVD, HD-DVD and
Blu-ray. It supports advanced Plextor features (negative lead-in, read
method D8) and Xbox/Xbox 360 (XGD) dumping via Kreon firmware drives.
Primarily used by the Redump and No-Intro preservation projects.

This RPM ships the binary with the cap_sys_rawio file capability so
vendor SCSI passthrough commands work without sudo.

%prep
%setup -q -c -T
%ifarch aarch64
unzip -q %{SOURCE4}
%else
unzip -q %{SOURCE0}
%endif

%build
# Self-contained statically linked binary; nothing to compile, and the manpage
# is installed verbatim (see Source3) rather than stamped.

%install
install -d %{buildroot}%{_bindir}
%ifarch aarch64
install -m 0755 redumper-b%{version}-linux-arm64/bin/redumper %{buildroot}%{_bindir}/redumper
%else
install -m 0755 redumper-b%{version}-linux-x64/bin/redumper %{buildroot}%{_bindir}/redumper
%endif

install -p -m 0644 %{SOURCE1} LICENSE
install -p -m 0644 %{SOURCE2} README.md

install -D -m 0644 %{SOURCE3} %{buildroot}%{_mandir}/man1/redumper.1

install -D -p -m 0644 %{SOURCE5} %{buildroot}%{bash_completions_dir}/redumper

%check
# The packaged binary has to run on the build architecture and name this build.
# redumper exits 0 on some errors, so its output decides, not only the status.
# --version touches no drive.
rc=0
out=$(%{buildroot}%{_bindir}/redumper --version) || rc=$?
case "$rc:$out" in
    "0:"*"(build: b%{version})"*) ;;
    *) false ;;
esac || {
    echo "selftest: redumper --version exited $rc and printed '$out'" >&2
    exit 1
}

%files
%license LICENSE
%doc README.md
%caps(cap_sys_rawio=ep) %{_bindir}/redumper
%{_mandir}/man1/redumper.1*
%{bash_completions_dir}/redumper

%changelog
* Wed Dec 30 2026 gmipf <gmipf64@gmail.com> - 794-1
- Automated sync to upstream redumper release b794; Release reset to 1.

* Mon Dec 28 2026 gmipf <gmipf64@gmail.com> - 793-1
- Automated sync to upstream redumper release b793; Release reset to 1.

* Sun Dec 27 2026 gmipf <gmipf64@gmail.com> - 792-1
- Automated sync to upstream redumper release b792; Release reset to 1.

* Fri Dec 25 2026 gmipf <gmipf64@gmail.com> - 790-1
- Automated sync to upstream redumper release b790; Release reset to 1.

* Thu Dec 24 2026 gmipf <gmipf64@gmail.com> - 789-1
- Automated sync to upstream redumper release b789; Release reset to 1.

* Thu Dec 24 2026 gmipf <gmipf64@gmail.com> - 788-1
- Automated sync to upstream redumper release b788; Release reset to 1.

* Thu Dec 24 2026 gmipf <gmipf64@gmail.com> - 787-1
- Automated sync to upstream redumper release b787; Release reset to 1.

* Wed Dec 23 2026 gmipf <gmipf64@gmail.com> - 786-1
- Automated sync to upstream redumper release b786; Release reset to 1.

* Tue Dec 22 2026 gmipf <gmipf64@gmail.com> - 785-1
- Automated sync to upstream redumper release b785; Release reset to 1.

* Tue Dec 22 2026 gmipf <gmipf64@gmail.com> - 784-1
- Automated sync to upstream redumper release b784; Release reset to 1.

* Sun Dec 20 2026 gmipf <gmipf64@gmail.com> - 783-1
- Automated sync to upstream redumper release b783; Release reset to 1.

* Sat Dec 19 2026 gmipf <gmipf64@gmail.com> - 782-1
- Automated sync to upstream redumper release b782; Release reset to 1.

* Fri Dec 18 2026 gmipf <gmipf64@gmail.com> - 781-1
- Automated sync to upstream redumper release b781; Release reset to 1.

* Wed Dec 16 2026 gmipf <gmipf64@gmail.com> - 780-1
- Automated sync to upstream redumper release b780; Release reset to 1.

* Fri Dec 04 2026 gmipf <gmipf64@gmail.com> - 779-1
- Automated sync to upstream redumper release b779; Release reset to 1.

* Thu Dec 03 2026 gmipf <gmipf64@gmail.com> - 778-1
- Automated sync to upstream redumper release b778; Release reset to 1.

* Wed Dec 02 2026 gmipf <gmipf64@gmail.com> - 777-1
- Automated sync to upstream redumper release b777; Release reset to 1.

* Sun Nov 29 2026 gmipf <gmipf64@gmail.com> - 776-1
- Automated sync to upstream redumper release b776; Release reset to 1.

* Wed Nov 25 2026 gmipf <gmipf64@gmail.com> - 775-1
- Automated sync to upstream redumper release b775; Release reset to 1.

* Wed Nov 25 2026 gmipf <gmipf64@gmail.com> - 774-1
- Automated sync to upstream redumper release b774; Release reset to 1.

* Wed Nov 18 2026 gmipf <gmipf64@gmail.com> - 773-2
- Ship a bash completion for redumper, generated from the b773 source by
  scripts/completions/gen.py. It also offers the commands and options
  that --help does not list.

* Sat Nov 14 2026 gmipf <gmipf64@gmail.com> - 773-1
- Automated sync to upstream redumper release b773; Release reset to 1.

* Sat Nov 07 2026 gmipf <gmipf64@gmail.com> - 772-1
- Automated sync to upstream redumper release b772; Release reset to 1.

* Thu Nov 05 2026 gmipf <gmipf64@gmail.com> - 771-1
- Automated sync to upstream redumper release b771; Release reset to 1.

* Thu Oct 29 2026 gmipf <gmipf64@gmail.com> - 770-1
- Automated sync to upstream redumper release b770; Release reset to 1.

* Wed Oct 28 2026 gmipf <gmipf64@gmail.com> - 769-1
- Automated sync to upstream redumper release b769; Release reset to 1.

* Fri Oct 23 2026 gmipf <gmipf64@gmail.com> - 768-1
- Automated sync to upstream redumper release b768; Release reset to 1.

* Sat Oct 17 2026 gmipf <gmipf64@gmail.com> - 767-1
- Automated sync to upstream redumper release b767; Release reset to 1.

* Sat Oct 17 2026 gmipf <gmipf64@gmail.com> - 766-1
- Automated sync to upstream redumper release b766; Release reset to 1.

* Fri Oct 16 2026 gmipf <gmipf64@gmail.com> - 765-1
- Automated sync to upstream redumper release b765; Release reset to 1.

* Thu Oct 15 2026 gmipf <gmipf64@gmail.com> - 764-1
- Automated sync to upstream redumper release b764; Release reset to 1.

* Sun Oct 11 2026 gmipf <gmipf64@gmail.com> - 761-1
- Automated sync to upstream redumper release b761; Release reset to 1.

* Thu Oct 08 2026 gmipf <gmipf64@gmail.com> - 760-1
- Automated sync to upstream redumper release b760; Release reset to 1.

* Tue Oct 06 2026 gmipf <gmipf64@gmail.com> - 759-1
- Automated sync to upstream redumper release b759; Release reset to 1.

* Thu Oct 01 2026 gmipf <gmipf64@gmail.com> - 756-1
- Automated sync to upstream redumper release b756; Release reset to 1.

* Thu Oct 01 2026 gmipf <gmipf64@gmail.com> - 754-1
- Automated sync to upstream redumper release b754; Release reset to 1.

* Mon Sep 28 2026 gmipf <gmipf64@gmail.com> - 753-1
- Automated sync to upstream redumper release b753; Release reset to 1.

* Fri Sep 18 2026 gmipf <gmipf64@gmail.com> - 752-1
- Automated sync to upstream redumper release b752; Release reset to 1.

* Sat Sep 12 2026 gmipf <gmipf64@gmail.com> - 751-1
- Automated sync to upstream redumper release b751; Release reset to 1.

* Thu Sep 10 2026 gmipf <gmipf64@gmail.com> - 750-1
- Automated sync to upstream redumper release b750; Release reset to 1.

* Mon Sep 07 2026 gmipf <gmipf64@gmail.com> - 749-1
- Automated sync to upstream redumper release b749; Release reset to 1.

* Mon Sep 07 2026 gmipf <gmipf64@gmail.com> - 747-1
- Automated sync to upstream redumper release b747; Release reset to 1.

* Tue Aug 25 2026 gmipf <gmipf64@gmail.com> - 746-1
- Automated sync to upstream redumper release b746; Release reset to 1.

* Fri Aug 14 2026 gmipf <gmipf64@gmail.com> - 744-1
- Automated sync to upstream redumper release b744; Release reset to 1.

* Fri Aug 14 2026 gmipf <gmipf64@gmail.com> - 743-1
- Automated sync to upstream redumper release b743; Release reset to 1.

* Tue Aug 11 2026 gmipf <gmipf64@gmail.com> - 742-1
- Automated sync to upstream redumper release b742; Release reset to 1.

* Fri Aug 07 2026 gmipf <gmipf64@gmail.com> - 741-1
- Automated sync to upstream redumper release b741; Release reset to 1.

* Tue Aug 04 2026 gmipf <gmipf64@gmail.com> - 740-1
- Automated sync to upstream redumper release b740; Release reset to 1.

* Fri Jul 31 2026 gmipf <gmipf64@gmail.com> - 739-1
- Automated sync to upstream redumper release b739; Release reset to 1.

* Thu Jul 30 2026 gmipf <gmipf64@gmail.com> - 737-1
- Automated sync to upstream redumper release b737; Release reset to 1.

* Mon Jul 27 2026 gmipf <gmipf64@gmail.com> - 736-1
- Automated sync to upstream redumper release b736; Release reset to 1.

* Fri Jul 24 2026 gmipf <gmipf64@gmail.com> - 735-1
- Automated sync to upstream redumper release b735; Release reset to 1.

* Sat Jul 18 2026 gmipf <gmipf64@gmail.com> - 734-1
- Automated sync to upstream redumper release b734; Release reset to 1.

* Sat Jul 18 2026 gmipf <gmipf64@gmail.com> - 733-2
- Add aarch64 (arm64) support. Bundle the upstream linux-arm64 release ZIP
  alongside linux-x64 (both carry the same %%{version} macro, so watchers bump
  them in lockstep) and pick the matching binary per build arch via %%ifarch.
  ExclusiveArch is now x86_64 aarch64. Rationale: packit builds ONE SRPM that
  COPR/OBS build across every arch chroot, so an arch-conditional Source: would
  bake one arch's binary into the SRPM; bundling both and selecting at %%install
  is the only correct way. arm64 ships UNTESTED -- no hardware drive-access
  proof exists for it; the repackaging path is architecture-neutral but this is
  deliberately not claimed as proven.

* Fri Jul 17 2026 gmipf <gmipf64@gmail.com> - 733-1
- Automated sync to upstream redumper release b733; Release reset to 1.

* Thu Jul 16 2026 gmipf <gmipf64@gmail.com> - 732-2
- Set %%global _build_id_links none. With debug_package off these links point at
  debuginfo that does not exist -- and on EL they made this package collide with
  the redumper732 pin: both ship the same upstream binary, so both claimed
  /usr/lib/.build-id/db/ea49...ce and `dnf install redumper mpf-cli` (mpf
  recommends redumper732) failed the transaction test. Fedora's rpm drops the
  links together with debug_package, EL's does not -- which is why building and
  testing on Fedora never showed it. Measured on CentOS Stream 10, 2026-07-16.

* Sun Jul 12 2026 gmipf <gmipf64@gmail.com> - 732-1
- Automated sync to upstream redumper release b732; Release reset to 1.
- Stop stamping the shipped release into the handwritten redumper(1) manpage.
  The .TH header now carries a FIXED marker naming the build the prose was
  actually written against (b724); the page is installed verbatim.
- This reverts the mechanism added in 726-2, which was backwards. The prose is
  maintained by hand and does not move when the package does, so stamping
  %%{version} into the header made every build claim the page documented the
  binary it shipped with -- while the page's own NOTES section admitted, two
  paragraphs down, that it might be stale. A header that always names the
  current build cannot show staleness; a fixed marker can, and now does.
- The rule this settles: a HANDWRITTEN page gets a fixed marker (which version
  the text describes), a GENERATED page gets the shipped version stamped in
  (content and version move together there, so it is honest). aaru's page is
  generated at build time from --help and keeps stamping.

* Sat Jul 11 2026 gmipf <gmipf64@gmail.com> - 731-1
- Automated sync to upstream redumper release b731; Release reset to 1.

* Fri Jul 10 2026 gmipf <gmipf64@gmail.com> - 730-1
- Automated sync to upstream redumper release b730; Release reset to 1.

* Sun Jul 05 2026 gmipf <gmipf64@gmail.com> - 729-1
- Automated sync to upstream redumper release b729; Release reset to 1.

* Sun Jul 05 2026 gmipf <gmipf64@gmail.com> - 727-1
- Automated sync to upstream redumper release b727; Release reset to 1.

* Wed Jun 24 2026 gmipf <gmipf64@gmail.com> - 726-2
- Stamp the upstream tag and build date into the handwritten redumper(1)
  manpage at build time (%%build sed on %%{version}), so its header always
  matches the shipped binary instead of carrying a hand-maintained tag that
  drifts. Deliberately not help2man: the curated Linux drive-access and
  examples content is richer than the binary's bare --help output.

* Sun Jun 21 2026 gmipf <gmipf64@gmail.com> - 726-1
- Automated sync to upstream redumper release b726; Release reset to 1.

* Tue Jun 16 2026 gmipf <gmipf64@gmail.com> - 724-3
- Switch from source build to repackage of upstream prebuilt linux-x64
  release ZIP. The upstream binary is statically linked with the same
  clang + libc++ toolchain we used; the resulting RPM contents are
  effectively bit-identical to what users get from the GitHub release.
- Drops BuildRequires on cmake / ninja / clang / lld / libcxx-* /
  llvm-libunwind-static / glibc-static — none of these are needed in
  the chroot anymore. Build time per chroot drops from minutes to
  seconds and the spec is no longer exposed to upstream toolchain
  drift (no more googletest %%prep patch, no more C++20-module
  surprises on clang bumps).
- LICENSE and README are pulled from raw.githubusercontent at the
  tagged revision so %%license / %%doc still work without the source
  tarball.

* Mon Jun 15 2026 gmipf <gmipf64@gmail.com> - 724-2
- Add handwritten redumper(1) manpage (upstream provides none); pinned
  to b724 — flagged stale-friendly in NOTES section if upstream syntax
  drifts before this manpage is updated

* Sun Jun 14 2026 gmipf <gmipf64@gmail.com> - 724-1
- Initial COPR build of redumper b724 for Fedora
- Source build from upstream tag b724 (GPL-3.0-only)
- Build matches upstream binary release: clang + libc++ + -static
- Single self-contained binary, no runtime libc++ dependency
- No debug subpackages (Release build, no symbols)
- Includes cap_sys_rawio file capability for vendor SCSI passthrough
- No sudo required for Plextor read method D8 and other vendor commands

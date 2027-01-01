# Rolling master snapshot. DIC has no semantic source version: its printed
# AppVersion is a build-TIME timestamp (appveyor.yml stamps buildDateTime.h
# from BUILD_DATE/BUILD_TIME) and the GitHub "release" tags (20260101) are
# just YYYYMMDD date labels -- so anchoring to a release tag conveys nothing.
# The package version is therefore simply the pinned commit's UTC timestamp
# plus short SHA: dicsnap = <YYYYMMDDHHMMSS>.<short-SHA>. watch-dic-releases
# rewrites dicsnap / diccommit on every new master commit; diccommit is the
# full SHA used for the source archive.
%global dicsnap      20270101145718.9aa0b256
%global diccommit    9aa0b25672f1ed0cd5f34c2dae91208470a26f55
# The three helpers track master as well (their release tags lagged behind:
# EccEdc 20240901 lacked two fixes master has). The watcher re-pins them; the
# same pins stand in the other spec and in debian/rules, and
# scripts/dic-helpers.sh keeps all three places equal (lint.sh checks).
%global eccedccommit    427dd5713718f5a4d2f500da0ce457ce1bebd8a2
%global dvdauthcommit   dd27b3d90ea54716fc3721e5fc4f88c64cdcbc29
%global unscramblcommit ffbf48a271e734c8fd34128d76d4c0b6c51f541f

%global dicdir       %{_libexecdir}/%{name}

# Release builds are stripped; auto-generated debuginfo/debugsource
# subpackages would be empty / fail.
%global debug_package %{nil}
# No sibling ships this ELF, so this package cannot hit the build-id collision
# that made redumper and redumper732 un-co-installable on EL (see redumper.spec).
# But with debug_package off the links point at debuginfo that does not exist, so
# they are dead weight regardless -- and uniform with every other spec here.
%global _build_id_links none

Name:           discimagecreator
Version:        %{dicsnap}
Release:        0
Summary:        Low-level disc dumper plus EccEdc / DVDAuth / unscrambler helpers
License:        Apache-2.0 AND GPL-3.0-or-later AND GPL-2.0-or-later
URL:            https://github.com/saramibreak/DiscImageCreator
# Source build (unlike the repackage tools). OBS build roots are hermetic
# (no network), so all four upstream archives are fetched by the _service
# (download_url, one per source with an explicit filename because these URLs
# use the `#/rename` convention rpm understands but download_files may not)
# and committed as package sources. The offline build is DIC's hermetic gate.
Source0:        %{url}/archive/%{diccommit}.tar.gz#/DiscImageCreator-%{diccommit}.tar.gz
Source1:        https://github.com/saramibreak/EccEdc/archive/%{eccedccommit}.tar.gz#/EccEdc-%{eccedccommit}.tar.gz
Source2:        https://github.com/saramibreak/DVDAuth/archive/%{dvdauthcommit}.tar.gz#/DVDAuth-%{dvdauthcommit}.tar.gz
Source3:        https://github.com/saramibreak/unscrambler/archive/%{unscramblcommit}.tar.gz#/unscrambler-%{unscramblcommit}.tar.gz
# The recipe files below carry a URL for the same reason the upstream sources do:
# download_files fetches whatever a Source: names, and that is what keeps them OUT
# of _service. _service lives in OBS and only an `osc commit` can change it, so
# every file listed there would make it a function of our file list. See
# opensuse/redumper-mpf/redumper-mpf.spec for the measurement behind this.
Source4:        https://raw.githubusercontent.com/gmipf/packaging-media-preservation/main/opensuse/discimagecreator/discimagecreator.1
# udev rule tagging USB and legacy floppy block devices with "uaccess", so
# systemd-logind puts an ACL on the node for whoever is logged in at the local
# desktop seat and DIC's `fd` (floppy dump) command can read floppies with no
# group and no root. Package-unique filename so it never collides with the same
# rule shipped by `aaru` (v6) or `aaru5` (stable), keeping all three
# co-installable.
Source5:        https://raw.githubusercontent.com/gmipf/packaging-media-preservation/main/opensuse/discimagecreator/70-discimagecreator-floppy.rules

# Bash completions, generated from the upstream sources at the revisions this
# spec builds (scripts/completions/gen.py). Recipe files like the ones above.
Source6:        https://raw.githubusercontent.com/gmipf/packaging-media-preservation/main/opensuse/discimagecreator/discimagecreator.bash-completion
Source7:        https://raw.githubusercontent.com/gmipf/packaging-media-preservation/main/opensuse/discimagecreator/eccedc.bash-completion
Source8:        https://raw.githubusercontent.com/gmipf/packaging-media-preservation/main/opensuse/discimagecreator/unscrambler.bash-completion
Source9:        https://raw.githubusercontent.com/gmipf/packaging-media-preservation/main/opensuse/discimagecreator/dvdauth.bash-completion
# Older rpm configs (EL8) do not define %%{bash_completions_dir}; this is the
# path it stands for everywhere it does.
%{!?bash_completions_dir:%global bash_completions_dir %{_datadir}/bash-completion/completions}

# %%check runs the packaged programs with it (discimagecreator-build.sh selftest).
Source10:       https://raw.githubusercontent.com/gmipf/packaging-media-preservation/main/fedora/discimagecreator/discimagecreator-build.sh

Source99:       https://raw.githubusercontent.com/gmipf/packaging-media-preservation/main/opensuse/discimagecreator/discimagecreator-rpmlintrc

ExclusiveArch:  x86_64 aarch64

BuildRequires:  gcc-c++
BuildRequires:  make
# Provides %%{_udevrulesdir}.
BuildRequires:  systemd-rpm-macros
BuildRequires:  meson
# Fedora/EL call the Ninja build tool 'ninja-build'; openSUSE calls it 'ninja'.
%if 0%{?suse_version}
BuildRequires:  ninja
%else
BuildRequires:  ninja-build
%endif
# DIC bundles libarchive's CAB reader since 2026-11-16 (c154591b), so the system
# libarchive is gone. Its config_linux.h no longer asks for the ext2fs headers
# (upstream #336, 31641cf7): the file flags come from <linux/fs.h>.
BuildRequires:  pkgconfig(openssl)
BuildRequires:  pkgconfig(zlib)
# openSUSE grants file capabilities through the permissions framework
# (chkstat), not a bare %%caps entry (see %%install / %%post).
BuildRequires:  permissions
Requires:       permissions
Requires(post): permissions
Requires(verify): permissions

%description
DiscImageCreator (DIC) is a command-line tool for byte-perfect dumping
of optical discs (CD, GD, DVD, HD-DVD, BD, GameCube, Wii, XBOX,
XBOX 360) and various disks (Floppy, MO, USB). It is one of the dumpers
supported by the Redump preservation project.

This RPM bundles four binaries from the same upstream author:

  * discimagecreator: main dumper (real binary in libexec; PATH aliases
                      'dic', 'DiscImageCreator.out' also provided for
                      compatibility with MPF and tooling that calls the
                      original upstream filename)
  * eccedc:           sector ECC/EDC validator/fixer
  * dvdauth:          CSS/CPPM/CPRM DVD authentication tool
  * unscrambler:      brute-force unscramble for non-standard DVD IVs

cap_sys_rawio is set on the main DIC binary (via the openSUSE permissions
framework) so vendor SCSI passthrough commands work without sudo. A udev
rule tags floppy drives with `uaccess`, so the user logged in at the local
desktop seat can use the `fd` (floppy dump) command without root and
without joining any group. Headless, SSH and cron sessions have no seat
and therefore no ACL; dump as root there. See discimagecreator(1) for
details on drive access and runtime data file locations.

%prep
%setup -q -n DiscImageCreator-%{diccommit}
%setup -q -T -D -a 1 -n DiscImageCreator-%{diccommit}
%setup -q -T -D -a 2 -n DiscImageCreator-%{diccommit}
%setup -q -T -D -a 3 -n DiscImageCreator-%{diccommit}

# Patch hardcoded data-directory probe paths from upstream's CamelCase
# convention (/usr/share/DiscImageCreator/) to lowercase, so the binary
# finds its data files at /usr/share/discimagecreator/.
sed -i \
    -e 's|/usr/local/share/DiscImageCreator/|/usr/local/share/discimagecreator/|g' \
    -e 's|/usr/share/DiscImageCreator/|/usr/share/discimagecreator/|g' \
    DiscImageCreator/get.cpp \
    DiscImageCreator/xml.cpp

# Upstream's meson.build looks up zlib and OpenSSL with method: 'system' since
# 2026-11-16 (29886483), so its macOS build needs no pkg-config. Old meson cannot
# do that on Linux: EL8's meson 0.58 found no zlib that way and jammy's 0.61 no
# OpenSSL (COPR and OBS logs, 2026-11-16), though both were installed. Dropping
# the method gives meson's default lookup, which tries pkg-config first (the
# pkgconfig() BuildRequires above) -- the lookup every lane used before. The
# check after the sed asserts the system lookup is gone, so a reformatted line
# cannot slip past it; it stays quiet if upstream drops the method itself.
sed -i -E "s/,[[:space:]]*method[[:space:]]*:[[:space:]]*'system'//" meson.build
if grep -q "method[[:space:]]*:[[:space:]]*'system'" meson.build; then
    echo "ERROR: meson.build still asks for method: 'system', which EL8 and" >&2
    echo "       jammy meson cannot do on Linux -- extend the sed above." >&2
    exit 1
fi

# Rename the bundled doc that upstream ships with an ampersand in its
# filename to a shell-safe name so older rpm doc-copy helpers don't choke.
mv 'Release_ANSI/Doc/Firmware&Tool.md' 'Release_ANSI/Doc/Firmware_and_Tool.md'

# FIXED UPSTREAM in #331 (merged 2026-07-20, 0a61a018): the pointer-sized
# typedefs are gated on `__SIZEOF_POINTER__ == 8` now, not on __x86_64__, so the
# sed that used to widen the gate to aarch64 is gone. It existed because asking
# which ISA this is, when the question is how wide a pointer is, gave aarch64
# 32-bit types for 64-bit pointers ("cast from 'PDISK_PARTITION_INFO' to
# 'UINT_PTR' {aka 'unsigned int'} loses precision").
#
# The guard asserts the BROKEN form is absent, not that the fixed one is present:
# a positive assertion is a second copy of upstream's source and would go red on
# a mere reformat. This can only fire on a real regression.
if grep -q '^#if defined(__x86_64__)$' DiscImageCreator/_linux/defineForLinux.h; then
    echo "ERROR: upstream reverted the LP64 typedef fix (#331); aarch64 would get" >&2
    echo "       32-bit types for 64-bit pointers. Do not ship this." >&2
    exit 1
fi

# All three helper makefiles omit -fPIE; the default ld invokes -pie (PIE
# hardening), which then rejects non-PIC relocations. Append -fPIE to the
# first CFLAGS/CXXFLAGS assignment in each makefile. LDFLAGS=-pie is added
# at make-invocation time in %%build.
sed -i -e '0,/^CFLAGS\s*:=/{/^CFLAGS\s*:=/s/$/ -fPIE/}' \
       -e '0,/^CXXFLAGS\s*:=/{/^CXXFLAGS\s*:=/s/$/ -fPIE/}' \
    EccEdc-%{eccedccommit}/EccEdc/makefile \
    DVDAuth-%{dvdauthcommit}/DVDAuth/makefile \
    unscrambler-%{unscramblcommit}/makefile

%build
# Main DiscImageCreator via meson against system openssl/zlib (the libarchive
# CAB reader comes bundled with DIC since 2026-11-16)
%meson
%meson_build

# Three helper tools via their bundled makefiles. CXX=g++ forces the
# compiler; LDFLAGS=-pie pairs with the -fPIE injection in %%prep so the
# default PIE-hardened linker accepts the final binary.
make -C EccEdc-%{eccedccommit}/EccEdc       CXX=g++ LDFLAGS=-pie %{?_smp_mflags}
make -C DVDAuth-%{dvdauthcommit}/DVDAuth    CXX=g++ LDFLAGS=-pie %{?_smp_mflags}
make -C unscrambler-%{unscramblcommit}      CXX=g++ LDFLAGS=-pie %{?_smp_mflags}

%install
# meson installs binary to %%{_bindir}/DiscImageCreator and data files
# to %%{_datadir}/DiscImageCreator/ (CamelCase project_name as subdir).
%meson_install

# Move binary into libexec under its upstream-original filename
# (DiscImageCreator.out — same .out convention as the helpers). All
# /usr/bin/ entries are symlinks added below.
install -d %{buildroot}%{dicdir}
mv %{buildroot}%{_bindir}/DiscImageCreator %{buildroot}%{dicdir}/DiscImageCreator.out

# Helper binaries land in libexec next to main DIC, with their original
# upstream filenames intact. DIC's GetCmd() uses readlink(/proc/self/exe)
# to find its own directory and then looks for ./EccEdc.out, ./DVDAuth.out,
# ./unscrambler.out — those exact filenames are mandatory here.
install -m 0755 EccEdc-%{eccedccommit}/EccEdc/EccEdc.out         %{buildroot}%{dicdir}/EccEdc.out
install -m 0755 DVDAuth-%{dvdauthcommit}/DVDAuth/DVDAuth.out     %{buildroot}%{dicdir}/DVDAuth.out
install -m 0755 unscrambler-%{unscramblcommit}/unscrambler.out   %{buildroot}%{dicdir}/unscrambler.out

# Move meson-installed data dir from CamelCase to lowercase (matches the
# patched probe paths in get.cpp / xml.cpp).
mv %{buildroot}%{_datadir}/DiscImageCreator %{buildroot}%{_datadir}/%{name}

# Extra Release_ANSI data files referenced by the binary at runtime
# (default.dat + driveOffset.txt are already installed by meson).
install -m 0644 Release_ANSI/C2ErrorProtect.txt   %{buildroot}%{_datadir}/%{name}/
install -m 0644 Release_ANSI/ReadErrorProtect.txt %{buildroot}%{_datadir}/%{name}/
install -m 0644 "Release_ANSI/DVDRawBruteforce - Drive Sheet - Sheet1.tsv" \
                                                  %{buildroot}%{_datadir}/%{name}/

# /usr/bin/ symlinks. Three for the main binary (canonical lowercase,
# the 'dic' short alias, plus the upstream-name DiscImageCreator.out for
# MPF compatibility). Three lowercase helper aliases follow the same
# {alias -> upstream-name.out} pattern.
install -d %{buildroot}%{_bindir}
ln -s ../libexec/%{name}/DiscImageCreator.out %{buildroot}%{_bindir}/%{name}
ln -s ../libexec/%{name}/DiscImageCreator.out %{buildroot}%{_bindir}/dic
ln -s ../libexec/%{name}/DiscImageCreator.out %{buildroot}%{_bindir}/DiscImageCreator.out
ln -s ../libexec/%{name}/EccEdc.out           %{buildroot}%{_bindir}/eccedc
ln -s ../libexec/%{name}/DVDAuth.out          %{buildroot}%{_bindir}/dvdauth
ln -s ../libexec/%{name}/unscrambler.out      %{buildroot}%{_bindir}/unscrambler

# Static handwritten manpage (Source4) with symlink aliases for each
# binary name a user might type.
install -d %{buildroot}%{_mandir}/man1
install -m 0644 %{SOURCE4} %{buildroot}%{_mandir}/man1/%{name}.1
ln -s %{name}.1 %{buildroot}%{_mandir}/man1/dic.1
ln -s %{name}.1 %{buildroot}%{_mandir}/man1/eccedc.1
ln -s %{name}.1 %{buildroot}%{_mandir}/man1/dvdauth.1
ln -s %{name}.1 %{buildroot}%{_mandir}/man1/unscrambler.1

# udev rule for USB-floppy access (see Source5). No scriptlet needed: the
# udev package ships a file trigger on %%{_udevrulesdir} that reloads rules
# automatically when this file lands.
install -D -m 0644 %{SOURCE5} \
    %{buildroot}%{_udevrulesdir}/70-discimagecreator-floppy.rules

# Permissions framework profile: grant cap_sys_rawio on the main dumper for
# sudo-less SCSI passthrough. The capability lives on the continuation line
# beginning with " +capabilities".
install -d %{buildroot}%{_datadir}/permissions/permissions.d
cat > %{buildroot}%{_datadir}/permissions/permissions.d/discimagecreator <<EOF
# The DIC main dumper needs raw SCSI passthrough for vendor commands.
%{dicdir}/DiscImageCreator.out root:root 0755
 +capabilities cap_sys_rawio=ep
EOF

install -D -p -m 0644 %{SOURCE6} %{buildroot}%{bash_completions_dir}/discimagecreator
ln -s discimagecreator %{buildroot}%{bash_completions_dir}/dic
ln -s discimagecreator %{buildroot}%{bash_completions_dir}/DiscImageCreator.out
install -D -p -m 0644 %{SOURCE7} %{buildroot}%{bash_completions_dir}/eccedc
install -D -p -m 0644 %{SOURCE8} %{buildroot}%{bash_completions_dir}/unscrambler
install -D -p -m 0644 %{SOURCE9} %{buildroot}%{bash_completions_dir}/dvdauth

%check
# Run the four programs just installed, on this builder's CPU (selftest in
# discimagecreator-build.sh).
sh %{SOURCE10} selftest %{buildroot}%{dicdir}

%post
%set_permissions %{dicdir}/DiscImageCreator.out
# Make the udev rule take effect on drives that are ALREADY connected. The file
# trigger shipped by udev only reloads the rule set, and it runs at the very end
# of the transaction, so a floppy plugged in right now would keep its old
# permissions until it is physically unplugged and replugged. Reload the rules
# and re-emit a change event for floppy block devices instead. Measured: after
# the reload alone the node still has no uaccess ACL and reads fail with EACCES;
# the trigger grants it. Best effort - a container or chroot has no udevd.
udevadm control --reload-rules >/dev/null 2>&1 || :
udevadm trigger --subsystem-match=block --property-match=ID_TYPE=floppy --action=change >/dev/null 2>&1 || :
udevadm trigger --subsystem-match=block --property-match=ID_USB_TYPE=floppy --action=change >/dev/null 2>&1 || :
udevadm trigger --subsystem-match=block --sysname-match='fd[0-9]*' --action=change >/dev/null 2>&1 || :

%verifyscript
%verify_permissions -e %{dicdir}/DiscImageCreator.out

%files
%license LICENSE
%doc README.md
%doc Release_ANSI/Doc/Reference.md
%doc Release_ANSI/Doc/TestedDrive.txt
%doc Release_ANSI/Doc/KnownIssue.txt
%doc Release_ANSI/Doc/ChangeLog.txt
%doc Release_ANSI/Doc/Todo.txt
%doc Release_ANSI/Doc/Firmware_and_Tool.md
%dir %{dicdir}
%attr(0755,root,root) %{dicdir}/DiscImageCreator.out
%attr(0755,root,root) %{dicdir}/DVDAuth.out
%{dicdir}/EccEdc.out
%{dicdir}/unscrambler.out
%{_bindir}/%{name}
%{_bindir}/dic
%{_bindir}/DiscImageCreator.out
%{_bindir}/eccedc
%{_bindir}/dvdauth
%{_bindir}/unscrambler
%{_datadir}/%{name}/
%{_mandir}/man1/%{name}.1*
%{_mandir}/man1/dic.1*
%{_mandir}/man1/eccedc.1*
%{_mandir}/man1/dvdauth.1*
%{_mandir}/man1/unscrambler.1*
%{_udevrulesdir}/70-discimagecreator-floppy.rules
%{_datadir}/permissions/permissions.d/discimagecreator
%dir %{_datadir}/bash-completion
%dir %{bash_completions_dir}
%{bash_completions_dir}/discimagecreator
%{bash_completions_dir}/dic
%{bash_completions_dir}/DiscImageCreator.out
%{bash_completions_dir}/eccedc
%{bash_completions_dir}/unscrambler
%{bash_completions_dir}/dvdauth

%changelog
* Fri Jan 01 2027 gmipf <gmipf64@gmail.com> - 20270101145718.9aa0b256-0
- Automated master-snapshot sync to upstream DiscImageCreator commit 9aa0b256 (committed 20270101145718 UTC).

* Thu Dec 31 2026 gmipf <gmipf64@gmail.com> - 20261231145633.5cb71fd3-0
- Automated master-snapshot sync to upstream DiscImageCreator commit 5cb71fd3 (committed 20261231145633 UTC).

* Thu Dec 31 2026 gmipf <gmipf64@gmail.com> - 20261231070936.2791d2b7-0
- Automated master-snapshot sync to upstream DiscImageCreator commit 2791d2b7 (committed 20261231070936 UTC).

* Tue Dec 29 2026 gmipf <gmipf64@gmail.com> - 20261229125338.ffbaeffb-0
- Automated master-snapshot sync to upstream DiscImageCreator commit ffbaeffb (committed 20261229125338 UTC).

* Mon Dec 28 2026 gmipf <gmipf64@gmail.com> - 20261228153212.18e1c7c9-0
- Automated master-snapshot sync to upstream DiscImageCreator commit 18e1c7c9 (committed 20261228153212 UTC).

* Mon Dec 28 2026 gmipf <gmipf64@gmail.com> - 20261228012623.3247cc83-0
- Automated master-snapshot sync to upstream DiscImageCreator commit 3247cc83 (committed 20261228012623 UTC). Helpers synced to their master commits: DVDAuth dd27b3d9.

* Sun Dec 27 2026 gmipf <gmipf64@gmail.com> - 20261227144414.96e8c580-0
- Automated master-snapshot sync to upstream DiscImageCreator commit 96e8c580 (committed 20261227144414 UTC).

* Wed Dec 16 2026 gmipf <gmipf64@gmail.com> - 20261216134706.e5fc4222-0
- Automated master-snapshot sync to upstream DiscImageCreator commit e5fc4222 (committed 20261216134706 UTC).

* Wed Dec 16 2026 gmipf <gmipf64@gmail.com> - 20261215085147.3a644bc1-0
- Automated master-snapshot sync to upstream DiscImageCreator commit 3a644bc1 (committed 20261215085147 UTC).

* Wed Dec 09 2026 gmipf <gmipf64@gmail.com> - 20261209141941.050f852f-0
- Automated master-snapshot sync to upstream DiscImageCreator commit 050f852f (committed 20261209141941 UTC).

* Mon Dec 07 2026 gmipf <gmipf64@gmail.com> - 20261204092954.ebb8e328-0
- Automated sync of DiscImageCreator's helper tools to their master commits: DVDAuth 65803935.

* Fri Dec 04 2026 gmipf <gmipf64@gmail.com> - 20261204092954.ebb8e328-0
- Automated master-snapshot sync to upstream DiscImageCreator commit ebb8e328 (committed 20261204092954 UTC).

* Thu Nov 19 2026 gmipf <gmipf64@gmail.com> - 20261119133512.6b755f83-0
- Automated master-snapshot sync to upstream DiscImageCreator commit 6b755f83 (committed 20261119133512 UTC).

* Wed Nov 18 2026 gmipf <gmipf64@gmail.com> - 20261117150901.e2ba9095-0
- Ship bash completions for discimagecreator (also under dic and DiscImageCreator.out), eccedc, unscrambler and dvdauth, generated from their sources by scripts/completions/gen.py. They also offer the modes and options the usage texts do not list.

* Wed Nov 18 2026 gmipf <gmipf64@gmail.com> - 20261117150901.e2ba9095-0
- Drop the ext2fs BuildRequires: upstream #336 (31641cf7) stopped the bundled libarchive's config_linux.h from including ext2fs/ext2_fs.h.

* Tue Nov 17 2026 gmipf <gmipf64@gmail.com> - 20261117150901.e2ba9095-0
- Automated master-snapshot sync to upstream DiscImageCreator commit e2ba9095 (committed 20261117150901 UTC).

* Tue Nov 17 2026 gmipf <gmipf64@gmail.com> - 20261116162423.29886483-0
- Build against the libarchive CAB reader DIC bundles since 2026-11-16: BuildRequires the ext2fs headers its config_linux.h includes, instead of the system libarchive, and drop meson's method: 'system' for zlib and OpenSSL, which EL8 and jammy meson cannot do on Linux. Drop cap_sys_rawio from DVDAuth.out: it opens the drive read-only and sends only READ(12), READ DVD STRUCTURE, REPORT KEY, SEND KEY and the DVD_AUTH ioctl, which the kernel allows to anyone who can open the drive (read from the kernel and DVDAuth sources, not yet measured on a drive).

* Mon Nov 16 2026 gmipf <gmipf64@gmail.com> - 20261116162423.29886483-0
- Automated master-snapshot sync to upstream DiscImageCreator commit 29886483 (committed 20261116162423 UTC).

* Sat Nov 14 2026 gmipf <gmipf64@gmail.com> - 20261114161746.5b0ea25e-0
- Automated master-snapshot sync to upstream DiscImageCreator commit 5b0ea25e (committed 20261114161746 UTC).

* Sun Nov 08 2026 gmipf <gmipf64@gmail.com> - 20261108153824.7afacae4-0
- Automated master-snapshot sync to upstream DiscImageCreator commit 7afacae4 (committed 20261108153824 UTC).

* Sun Nov 08 2026 gmipf <gmipf64@gmail.com> - 20261108082222.6262494f-0
- Automated master-snapshot sync to upstream DiscImageCreator commit 6262494f (committed 20261108082222 UTC).

* Wed Oct 14 2026 gmipf <gmipf64@gmail.com> - 20260913144738.9269234a-0
- Build EccEdc, DVDAuth and unscrambler from their master commits, like DIC
  itself, instead of their release tags; watch-dic-releases follows all four.
  EccEdc master carries two fixes its last release (20240901) lacks: a NULL
  check in handleCheckOrFix (bcdf432) and the missing <cstdint> include in
  _external/ecm.cpp (427dd57, upstream #6), so the prepend of that include is
  gone. DVDAuth and unscrambler master are identical to v1.4 and 0.5.5.

* Wed Oct 14 2026 gmipf <gmipf64@gmail.com> - 20260913144738.9269234a-0
- Stop prepending <limits.h> to _external/ps3auth/crypto_backend_openssl.c.
  OpenSSL's own headers include it (openssl/types.h and openssl/err.h), and
  the file as upstream ships it compiled on every lane on 2026-10-14,
  Tumbleweed (GCC 16, x86_64 and aarch64) and Leap 16.0 (GCC 15) included.
  The reason it carried (GCC 15 dropped a transitive include) does not hold:
  no failing build was ever recorded.

* Tue Sep 22 2026 gmipf <gmipf64@gmail.com> - 20260913144738.9269234a-0
- Automated master-snapshot sync to upstream DiscImageCreator commit 9269234a (committed 20260913144738 UTC).

* Fri Aug 21 2026 gmipf <gmipf64@gmail.com> - 20260821142435.63b936f5-0
- Automated master-snapshot sync to upstream DiscImageCreator commit 63b936f5 (committed 20260821142435 UTC).

* Mon Jul 20 2026 gmipf <gmipf64@gmail.com> - 20260720163205.0a61a018-0
- Automated master-snapshot sync to upstream DiscImageCreator commit 0a61a018 (committed 20260720163205 UTC).

* Sat Jul 18 2026 gmipf <gmipf64@gmail.com> - 20260703121302.efa7d482-0
- Add aarch64 (arm64) support: ExclusiveArch is now x86_64 aarch64. Unlike the
  repackaged tools this one is BUILT FROM SOURCE, so there is no arch-specific
  archive to bundle -- the four upstream sources are simply compiled natively on
  the aarch64 builders. arm64 ships UNTESTED -- no hardware drive-access proof
  exists for it; nothing in the packaging is architecture-specific, but this is
  deliberately not claimed as proven.

* Thu Jul 16 2026 gmipf <gmipf64@gmail.com> - 20260703121302.efa7d482-0
- Set %%global _build_id_links none, for uniformity with every other spec here.
  No sibling ships this ELF, so this package cannot hit the build-id collision
  that made redumper and redumper732 un-co-installable on EL -- but with
  debug_package off the links are dead weight regardless (they point at
  debuginfo that does not exist). Measured on CentOS Stream 10, 2026-07-16.

* Sat Jul 11 2026 gmipf <gmipf64@gmail.com> - 20260703121302.efa7d482-0
- Apply the udev rule in %%post to drives that are ALREADY connected. The file
  trigger shipped by udev only reloads the rule set, and only at the end of the
  transaction, which does nothing for a floppy that is plugged in at install
  time: measured, the node kept root:disk with no uaccess ACL and reads failed
  with EACCES until it was physically unplugged and replugged. %%post now
  reloads the rules and re-emits a change event for floppy block devices, so
  the drive is usable right after installing.

* Fri Jul 10 2026 gmipf <gmipf64@gmail.com> - 20260703121302.efa7d482-0
- Fix 70-discimagecreator-floppy.rules before it is ever published. It
  matched ENV{ID_DRIVE_FLOPPY}, a property 80-udisks2.rules only sets at
  priority 80 - after this rule runs at priority 70, and after
  73-seat-late.rules has already applied the device ACL, so it never
  fired. It now matches ID_TYPE and ID_USB_TYPE (set by usb_id at
  priority 60) and tags the node "uaccess", letting systemd-logind grant
  an ACL to the local-seat user.
- The fd (floppy dump) command needs no group membership. This also
  sidesteps openSUSE Leap 16 having no floppy group at all. Headless
  sessions have no seat and must run it as root: the node stays root:disk.
- Drop the false "add yourself to the cdrom group for floppy access"
  advice from the package description.

* Sun Jul 05 2026 gmipf <gmipf64@gmail.com> - 20260703121302.efa7d482-0
- Initial openSUSE (OBS) packaging of the DiscImageCreator suite
  (discimagecreator + EccEdc / DVDAuth / unscrambler helpers) from the
  pinned master commit efa7d482.
- Source build (DIC's hermetic gate): main dumper via meson against the
  system libarchive/openssl/zlib, three helpers via their makefiles. All
  four archives fetched by the _service (download_url, explicit filenames)
  and committed, since OBS build roots have no network. The %%prep source
  fix-ups (limits.h/cstdint prepends, meson fs.copyfile drop, -fPIE
  injection, data-dir lowercasing) are the same portability set proven
  under mock on Leap 15.6 + Tumbleweed; ninja is BuildRequired under its
  openSUSE name.
- cap_sys_rawio granted on the main dumper and DVDAuth through the openSUSE
  permissions framework (permissions.d profile + %%set_permissions /
  %%verify_permissions), the distro-native equivalent of the Fedora spec's
  %%caps entries.

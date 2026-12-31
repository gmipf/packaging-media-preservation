%global debug_package %{nil}
# No debuginfo -> the /usr/lib/.build-id/ links rpm still makes on EL are dead
# weight, and they collide: this package ships the SAME upstream binary as the
# rolling `redumper` whenever that reaches this build, so both claim the same
# build-id path and cannot be installed together. See redumper-rgui.spec.
%global _build_id_links none

# Compatibility package: the redumper build Disc Xplorer bundles.
#
# Disc Xplorer ships one specific redumper build next to its binary and runs it
# from there; upstream pins it in .redumper/upstream.json (tag and per-platform
# sha256). A distribution cannot ship a second /usr/bin/redumper, so this
# package carries that build as /usr/bin/redumper-dx, and disc-xplorer
# hard-depends on it by this FIXED name. The rolling `redumper` package is left
# untouched for CLI users.
#
# The name is fixed; the VERSION tracks the bundled build. %%global rdbuild below
# is that build number (and the Version, and the Source tag), and
# .github/workflows/watch-disc-xplorer.yml bumps it in the same commit as the
# app, from the upstream.json of the release it packages. An in-place version
# bump is what `dnf upgrade` carries across installed machines; a build number
# in the NAME would strand them on the old pin. Same shape as redumper-rgui.
%global rdbuild 794

Name:           redumper-dx
Version:        %{rdbuild}
Release:        1%{?dist}
Summary:        redumper b%{rdbuild}, the build pinned by disc-xplorer

License:        GPL-3.0-only
URL:            https://github.com/superg/redumper

# Repackage of the upstream prebuilt linux-x64 release ZIP -- the exact same
# artifact the rolling `redumper` package repackages, only at a pinned tag.
Source0:        %{url}/releases/download/b%{rdbuild}/redumper-b%{rdbuild}-linux-x64.zip

# arm64 counterpart of Source0. Both arch ZIPs are bundled and the matching one
# is picked per build arch via %%ifarch: packit/OBS build ONE package source
# across every enabled arch, so an arch-conditional Source: would ship the
# x86 binary on aarch64. Same %%{rdbuild} macro => both URLs move together.
Source4:        %{url}/releases/download/b%{rdbuild}/redumper-b%{rdbuild}-linux-arm64.zip
Source1:        https://raw.githubusercontent.com/superg/redumper/b%{rdbuild}/LICENSE
Source2:        https://raw.githubusercontent.com/superg/redumper/b%{rdbuild}/README.md

# Bash completion, generated from the upstream source at the revision this
# spec builds (scripts/completions/gen.py; the watcher regenerates it on
# every bump). It also offers what `redumper-dx --help` does not list.
Source5:        redumper-dx.bash-completion
# Older rpm configs (EL8) do not define %%{bash_completions_dir}; this is the
# path it stands for everywhere it does.
%{!?bash_completions_dir:%global bash_completions_dir %{_datadir}/bash-completion/completions}

ExclusiveArch:  x86_64 aarch64
BuildRequires:  unzip

# Co-installable with the rolling `redumper` and with redumper-rgui by
# construction: each binary has its own name in /usr/bin. No Conflicts needed.

%description
redumper is a low-level byte-perfect disc dumper for CD, DVD, HD-DVD and
Blu-ray, used by the Redump and No-Intro preservation projects.

This package ships upstream build b%{rdbuild} as /usr/bin/redumper-dx, the
build Disc Xplorer bundles. disc-xplorer depends on it and runs it.

It installs alongside the rolling `redumper` package without conflicting.
For interactive use prefer that one -- it tracks upstream and carries the
redumper(1) manpage; this package is a compatibility build, not a
replacement.

cap_sys_rawio is set on the binary so vendor SCSI passthrough commands work
without sudo, exactly as in the rolling package.

%prep
%setup -q -c -T
%ifarch aarch64
unzip -q %{SOURCE4}
%else
unzip -q %{SOURCE0}
%endif

%build
# Self-contained statically linked binary; nothing to compile.

%install
install -d %{buildroot}%{_bindir}
%ifarch aarch64
install -m 0755 redumper-b%{rdbuild}-linux-arm64/bin/redumper \
    %{buildroot}%{_bindir}/redumper-dx
%else
install -m 0755 redumper-b%{rdbuild}-linux-x64/bin/redumper \
    %{buildroot}%{_bindir}/redumper-dx
%endif

install -p -m 0644 %{SOURCE1} LICENSE
install -p -m 0644 %{SOURCE2} README.md

install -D -p -m 0644 %{SOURCE5} %{buildroot}%{bash_completions_dir}/redumper-dx

%check
# The packaged binary has to run on the build architecture and name this build.
# redumper exits 0 on some errors, so its output decides, not only the status.
# --version touches no drive.
rc=0
out=$(%{buildroot}%{_bindir}/redumper-dx --version) || rc=$?
case "$rc:$out" in
    "0:"*"(build: b%{version})"*) ;;
    *) false ;;
esac || {
    echo "selftest: redumper-dx --version exited $rc and printed '$out'" >&2
    exit 1
}

%files
%license LICENSE
%doc README.md
%caps(cap_sys_rawio=ep) %{_bindir}/redumper-dx
%{bash_completions_dir}/redumper-dx

%changelog
* Thu Dec 31 2026 gmipf <gmipf64@gmail.com> - 794-1
- Automated: consumer moved its bundled redumper build b794; the pin follows. Release reset to 1.

* Mon Dec 28 2026 gmipf <gmipf64@gmail.com> - 793-1
- Automated: consumer moved its bundled redumper build b793; the pin follows. Release reset to 1.

* Fri Dec 25 2026 gmipf <gmipf64@gmail.com> - 790-1
- Automated: consumer moved its bundled redumper build b790; the pin follows. Release reset to 1.

* Fri Dec 25 2026 gmipf <gmipf64@gmail.com> - 789-1
- Automated: consumer moved its bundled redumper build b789; the pin follows. Release reset to 1.

* Thu Dec 24 2026 gmipf <gmipf64@gmail.com> - 787-1
- Automated: consumer moved its bundled redumper build b787; the pin follows. Release reset to 1.

* Wed Dec 23 2026 gmipf <gmipf64@gmail.com> - 785-1
- Automated: consumer moved its bundled redumper build b785; the pin follows. Release reset to 1.

* Tue Dec 22 2026 gmipf <gmipf64@gmail.com> - 784-1
- Automated: consumer moved its bundled redumper build b784; the pin follows. Release reset to 1.

* Sun Dec 20 2026 gmipf <gmipf64@gmail.com> - 783-1
- Automated: consumer moved its bundled redumper build b783; the pin follows. Release reset to 1.

* Sun Dec 20 2026 gmipf <gmipf64@gmail.com> - 782-1
- Automated: consumer moved its bundled redumper build b782; the pin follows. Release reset to 1.

* Wed Dec 16 2026 gmipf <gmipf64@gmail.com> - 779-1
- Initial package: redumper b779 as /usr/bin/redumper-dx, the build
  Disc Xplorer 2.1.17 bundles, for x86_64 and aarch64.

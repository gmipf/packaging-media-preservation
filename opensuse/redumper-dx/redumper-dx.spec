%global debug_package %{nil}
# No debuginfo -> the /usr/lib/.build-id/ links rpm still makes on EL are dead
# weight, and they collide with the rolling `redumper` at the same build.
# See fedora/redumper-rgui/redumper-rgui.spec.
%global _build_id_links none

# Compatibility package: the redumper build Disc Xplorer bundles.
#
# Disc Xplorer ships one specific redumper build next to its binary and runs it
# from there; upstream pins it in .redumper/upstream.json. A distribution cannot
# ship a second /usr/bin/redumper, so this package carries that build as
# /usr/bin/redumper-dx, and disc-xplorer hard-depends on it by this FIXED name.
#
# The name is fixed; the VERSION tracks the bundled build. %%global rdbuild below
# is that build number (and the Version, and the Source tag), and
# .github/workflows/watch-disc-xplorer.yml bumps it in the same commit as the
# app. Same shape as redumper-rgui.
%global rdbuild 794

Name:           redumper-dx
Version:        %{rdbuild}
Release:        0
Summary:        redumper b%{rdbuild}, the build pinned by disc-xplorer

License:        GPL-3.0-only
URL:            https://github.com/superg/redumper

# Repackage of the upstream prebuilt linux-x64 release ZIP -- the exact same
# artifact the rolling `redumper` package repackages, only at a pinned tag.
# Identical artifact to the Fedora/COPR and Debian/Ubuntu lanes.
#
# OBS build roots are hermetic (no network), so these URLs are NOT fetched at
# build time -- the _service (download_files) downloads them by basename and
# they are committed as package sources.
Source0:        %{url}/releases/download/b%{rdbuild}/redumper-b%{rdbuild}-linux-x64.zip

# arm64 counterpart of Source0; the matching one is picked per build arch via
# %%ifarch. It also travels the Debian lane as a Debtransform-Files extra.
Source4:        %{url}/releases/download/b%{rdbuild}/redumper-b%{rdbuild}-linux-arm64.zip
Source1:        https://raw.githubusercontent.com/superg/redumper/b%{rdbuild}/LICENSE
Source2:        https://raw.githubusercontent.com/superg/redumper/b%{rdbuild}/README.md

# The recipe files carry a URL for the same reason the upstream sources do:
# download_files fetches whatever a Source: names, which keeps them OUT of
# _service (only an `osc commit` can change that). See
# opensuse/redumper-mpf/redumper-mpf.spec.
Source99:       https://raw.githubusercontent.com/gmipf/packaging-media-preservation/main/opensuse/redumper-dx/redumper-dx-rpmlintrc

# Bash completion, generated from the upstream source at the revision this
# spec builds (scripts/completions/gen.py). A recipe file like the one above.
Source5:        https://raw.githubusercontent.com/gmipf/packaging-media-preservation/main/opensuse/redumper-dx/redumper-dx.bash-completion
%{!?bash_completions_dir:%global bash_completions_dir %{_datadir}/bash-completion/completions}

ExclusiveArch:  x86_64 aarch64
BuildRequires:  unzip

# openSUSE grants file capabilities through the permissions framework
# (permctl/chkstat), not a bare %%caps entry -- the post-build permissions
# check rejects capabilities set outside it.
BuildRequires:  permissions
Requires(post): permissions
Requires(verify): permissions

# Deliberately NO manpage: the rolling `redumper` package carries redumper(1).

%description
redumper is a low-level byte-perfect disc dumper for CD, DVD, HD-DVD and
Blu-ray, used by the Redump and No-Intro preservation projects.

This package ships upstream build b%{rdbuild} as /usr/bin/redumper-dx, the
build Disc Xplorer bundles. disc-xplorer depends on it and runs it.

It installs alongside the rolling `redumper` package without conflicting.
For interactive use prefer that one -- it tracks upstream and carries the
redumper(1) manpage; this package is a compatibility build, not a
replacement.

This package grants the binary the cap_sys_rawio file capability (via the
openSUSE permissions framework) so vendor SCSI passthrough commands work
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

# Permissions framework profile: grant cap_sys_rawio for sudo-less SCSI
# passthrough (Plextor read method D8, Kreon commands, ...). The capability
# lives on the continuation line beginning with " +capabilities".
install -d %{buildroot}%{_datadir}/permissions/permissions.d
cat > %{buildroot}%{_datadir}/permissions/permissions.d/redumper-dx <<'EOF'
# redumper needs raw SCSI passthrough for vendor drive commands.
/usr/bin/redumper-dx root:root 0755
 +capabilities cap_sys_rawio=ep
EOF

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

%post
%set_permissions %{_bindir}/redumper-dx

%verifyscript
%verify_permissions -e %{_bindir}/redumper-dx

%files
%license LICENSE
%doc README.md
%{_bindir}/redumper-dx
%{_datadir}/permissions/permissions.d/redumper-dx
%dir %{_datadir}/bash-completion
%dir %{bash_completions_dir}
%{bash_completions_dir}/redumper-dx

%changelog
* Thu Dec 31 2026 gmipf <gmipf64@gmail.com> - 794-0
- Automated: consumer moved its bundled redumper build b794; the pin follows.

* Mon Dec 28 2026 gmipf <gmipf64@gmail.com> - 793-0
- Automated: consumer moved its bundled redumper build b793; the pin follows.

* Fri Dec 25 2026 gmipf <gmipf64@gmail.com> - 790-0
- Automated: consumer moved its bundled redumper build b790; the pin follows.

* Fri Dec 25 2026 gmipf <gmipf64@gmail.com> - 789-0
- Automated: consumer moved its bundled redumper build b789; the pin follows.

* Thu Dec 24 2026 gmipf <gmipf64@gmail.com> - 787-0
- Automated: consumer moved its bundled redumper build b787; the pin follows.

* Wed Dec 23 2026 gmipf <gmipf64@gmail.com> - 785-0
- Automated: consumer moved its bundled redumper build b785; the pin follows.

* Tue Dec 22 2026 gmipf <gmipf64@gmail.com> - 784-0
- Automated: consumer moved its bundled redumper build b784; the pin follows.

* Sun Dec 20 2026 gmipf <gmipf64@gmail.com> - 783-0
- Automated: consumer moved its bundled redumper build b783; the pin follows.

* Sun Dec 20 2026 gmipf <gmipf64@gmail.com> - 782-0
- Automated: consumer moved its bundled redumper build b782; the pin follows.

* Wed Dec 16 2026 gmipf <gmipf64@gmail.com> - 779-0
- Initial package: redumper b779 as /usr/bin/redumper-dx, the build
  Disc Xplorer 2.1.17 bundles, for x86_64 and aarch64.

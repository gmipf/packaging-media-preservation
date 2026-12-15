# Cargo's release profile sets strip = true, so an auto-generated
# debuginfo/debugsource pair would be empty and the build would fail on it.
# With no debuginfo, the /usr/lib/.build-id links point at nothing.
%global debug_package %{nil}
%global _build_id_links none

Name:           ps3dec
Version:        3.0.0
Release:        0
Summary:        Decrypt PlayStation 3 disc images

# The vendored crates are linked statically; Cargo.lock in the source tarball
# names them, each under its own license (MIT and Apache-2.0 for the most part).
License:        MIT
URL:            https://github.com/Redrrx/ps3dec

# A REPACKAGED tarball, as for redumper-gui: upstream's git tag plus every crate
# its Cargo.lock names, vendored, because no build root has network: not COPR's
# chroot, not OBS's. scripts/rust-vendor-tarball.sh builds it for x86_64 and
# aarch64 and uploads it as a release asset of the packaging repo, so both
# lanes build from the same bytes. Upstream's own Linux binaries are not
# repackaged: the x86_64 one needs glibc 2.39, which rules out EL8, EL9,
# Debian 12 and Ubuntu 22.04 and 24.04.
#
# The source tarball comes FIRST: the Debian lane takes the first remote Source
# as its .orig tarball (scripts/obs/gen-deb.sh).
Source0:        https://github.com/gmipf/packaging-media-preservation/releases/download/%{name}-vendored-%{version}/%{name}-%{version}-vendored.tar.xz
# The manpage generator and the selftest: the Fedora lane's file, fetched
# through its URL (download_files reads every Source: URL, so nothing has to be
# listed in _service, which only an `osc commit` can change). One copy fewer to
# drift; the Debian lane carries the other one in debian/.
#
# OBS build roots have no network: download_files fetches all of the above as
# package sources first, and rpmbuild resolves each Source: to its basename.
# The .deb is built from the same downloaded files.
Source1:        https://raw.githubusercontent.com/gmipf/packaging-media-preservation/main/fedora/ps3dec/ps3dec-build.sh
# Bash completion, generated from the upstream source at the release this spec
# builds (scripts/completions/gen.py). A recipe file like the one above.
Source2:        https://raw.githubusercontent.com/gmipf/packaging-media-preservation/main/opensuse/ps3dec/ps3dec.bash-completion
# Older rpm configs (EL8) do not define %%{bash_completions_dir}; this is the
# path it stands for everywhere it does.
%{!?bash_completions_dir:%global bash_completions_dir %{_datadir}/bash-completion/completions}

ExclusiveArch:  x86_64 aarch64

# Upstream states rust-version = "1.88" and pins 1.99.0 in rust-toolchain.toml,
# which only rustup reads; the distribution's cargo ignores it, and 1.88 is
# what the build needs (measured: the tarball builds --locked with 1.88 and
# with Ubuntu 22.04's rustc-1.91).
#
# The literal below is the DERIVED floor, not upstream's: the lowest rustc
# among the targets this package ships to, on every lane (today Ubuntu
# 22.04/24.04's versioned rustc-1.91 sets it). scripts/rust-targets.tsv in the
# packaging repo is authoritative; scripts/msrv-sync.sh writes this line from
# it, and lint.sh and status.sh fail if the two drift apart.
BuildRequires:  rust >= 1.91
BuildRequires:  cargo
# rustc links through cc.
BuildRequires:  gcc
# %%check: the selftest encrypts its test image with openssl, compares with cmp.
BuildRequires:  openssl
BuildRequires:  diffutils
BuildRequires:  gawk
BuildRequires:  findutils

%description
ps3dec decrypts the disc images of PlayStation 3 games, as dumped for
Redump, with the disc's data key. It reads the region map in the image's
first sector, decrypts the encrypted regions (AES-128-CBC) and writes a
decrypted copy next to the image; the input is never modified.

The key is given on the command line, or looked up by the image's name in a
keys directory, such as the .dkey files Redump publishes for each disc.
Several images can be decrypted in a full-screen queue, and an interrupted
run continues where it stopped.

This is Redrrx's ps3dec, a Rust rewrite of the original PS3Dec. Built from
source against the distribution's Rust toolchain.

%prep
%autosetup -n %{name}-%{version}

%build
# Crates come from the vendored tree in the tarball (.cargo/config.toml
# redirects crates-io at it), so the build must never reach for the network.
# --locked: the build uses exactly the Cargo.lock the tarball was vendored
# from, or fails.
export CARGO_NET_OFFLINE=true
cargo build --release --offline --locked
# The OPTIONS of ps3dec(1) come from the binary's own help; the generator fails
# the build rather than write a page without them.
sh %{SOURCE1} manpage target/release/ps3dec %{version} > ps3dec.1

%install
install -D -p -m 0755 target/release/ps3dec %{buildroot}%{_bindir}/ps3dec
install -D -p -m 0644 ps3dec.1 %{buildroot}%{_mandir}/man1/ps3dec.1
install -D -p -m 0644 %{SOURCE2} %{buildroot}%{bash_completions_dir}/ps3dec

%check
# Run the binary just installed, on this builder's CPU: it decrypts a test
# image encrypted with openssl, once with the key given and once with the key
# from keys/, and both must come back byte for byte.
sh %{SOURCE1} selftest %{buildroot}%{_bindir}/ps3dec

%files
%license LICENSE
%doc README.md
%{_bindir}/ps3dec
%{_mandir}/man1/ps3dec.1*
%dir %{_datadir}/bash-completion
%dir %{bash_completions_dir}
%{bash_completions_dir}/ps3dec

%changelog
* Tue Dec 15 2026 gmipf <gmipf64@gmail.com> - 3.0.0-0
- Initial package. Builds Redrrx's ps3dec 3.0.0 from source for x86_64 and
  aarch64, with every crate vendored into the source tarball.
- ps3dec(1) is generated from the binary's help. Upstream ships no manpage.
- The build decrypts a test image encrypted with openssl and compares the
  result byte for byte.

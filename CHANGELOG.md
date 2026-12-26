# Changelog

Which packages, distributions and architectures this repository ships, and
since when. Newest first. Version updates are not listed; each package keeps
them in its own changelog (`%changelog` in the spec, `debian/changelog`).

A date is the day the first package was built in the public repository (COPR's
build list, OBS's source history), not the day its recipe was committed. Where
that history is gone (the deleted Launchpad PPA, COPR packages that were
removed or renamed), the date comes from the git history.

<!--
scripts/changelog-check.py reads the "Added", "Removed" and "Renamed" lines and
compares them with the recipes in fedora/, opensuse/, ubuntu/, Formula/ and
Casks/; it runs in scripts/lint.sh, so in CI and in the pre-commit hook. Their
form:

  - Added `pkg`, `pkg` and `pkg` on Fedora, EPEL, openSUSE, Debian and Ubuntu. Free text.
  - Removed `pkg` on Fedora. Free text.
  - Renamed `old` to `new` on Fedora and EPEL. Free text.

Distributions: Fedora and EPEL (fedora/), openSUSE (opensuse/), Debian and
Ubuntu (ubuntu/), macOS (Formula/ and Casks/). A line may wrap; continuation
lines are indented. Every other line is free text and is not checked.
-->

## 2026-12-26

- Added `aaru-tui` on Fedora, EPEL, openSUSE, Debian, Ubuntu and macOS. Aaru's
  text user interface, which browses and inspects image files. Not on EPEL 8.
  Upstream's program sends a report to the Aaru developers' server at every
  start without asking; the packages start it so that nothing is sent. On
  openSUSE they also make it load ncurses 5: with openSUSE's ncurses 6 it does
  not start.

## 2026-12-25

- `aaru` (Aaru 6) is no longer built for EPEL 8. It never started there: its
  bundled SQLite needs glibc 2.34, and EL 8 has 2.28. `aaru5` stays.
- `aaru` and `aaru5` on Fedora 45 and rawhide now require `openssl3-libs`.
  Until this day they stopped with "No usable version of libssl was found" at
  their first checksum: OpenSSL 4 is the system library there, and these .NET
  builds do not load it.

## 2026-12-16

- Ubuntu 26.10 for every package on OBS, x86_64 and aarch64 (`ciderpress2`
  x86_64 only, as everywhere). Its default rustc is 1.97, so `redumper-gui`,
  `ps3dec` and `disc-xplorer` build there too.
- Added `disc-xplorer` on macOS. A cask with upstream's own app, which runs
  the redumper build inside it (the one `redumper-dx` packages on Linux) and
  offers its own updates.
- Added `disc-xplorer` and `redumper-dx` on Fedora, EPEL, openSUSE, Debian and
  Ubuntu. Disc Xplorer browses, extracts and converts disc images and dumps
  discs with redumper; built from source, x86_64 and aarch64, without its
  self-updater. `redumper-dx` is the redumper build upstream bundles with it,
  and the package runs that one. `disc-xplorer` is on EPEL 10 only, as EPEL 8
  and 9 lack the WebKitGTK and libsoup versions it needs, and not on Debian 12,
  whose Rust is too old to build it; `redumper-dx` is everywhere.

## 2026-12-15

- Added `greaseweazle` on macOS. `gw` is built from the same tarball as the
  Linux packages, into its own environment of Homebrew's Python; requests and
  what it needs come from PyPI, and the hourly watcher keeps them at their
  newest releases.
- Added `ps3dec` on Fedora, EPEL, openSUSE, Debian, Ubuntu and macOS. It
  decrypts PlayStation 3 disc images with the disc's key; on Linux built from
  source, x86_64 and aarch64, on macOS upstream's own build. Not on Debian 12,
  whose Rust is too old to build it.
- Added `greaseweazle` on Fedora, EPEL, openSUSE, Debian and Ubuntu. Its
  command `gw` reads and writes floppy disks at the flux level with a
  Greaseweazle USB adapter; built from source, x86_64 and aarch64, with the
  Python modules it needs in its own directory. Teledisk images with advanced
  compression cannot be read: that decompressor is not freely licensed.

## 2026-12-14

- Added `ciderpress2` on Fedora, EPEL, openSUSE, Debian, Ubuntu and macOS.
  CiderPress II's command-line program `cp2`, for the disk images and file
  archives of vintage Apple computers, from upstream's own release builds;
  x86_64 only, and on macOS the Intel build, which runs under Rosetta 2 on
  Apple silicon.
- Added `protectionscan` on Fedora, EPEL, openSUSE, Debian, Ubuntu and
  macOS. ProtectionScan, the
  copy-protection scanner of BinaryObjectScanner, from upstream's own release
  builds; x86_64 and aarch64, Apple silicon and Intel.

## 2026-12-03

- The macOS formulae name the oldest macOS their programs were built for:
  `redumper`, `redumper-mpf` and `aaru` macOS 12, `mpf` macOS 14. Before,
  Homebrew installed them on any macOS, also on one they were not built for.

## 2026-12-02

- Added `mpf-gui` on macOS. A cask with MPF's GUI from MPF's own macOS build,
  made into an app that uses `redumper-mpf` and DiscImageCreator from the tap;
  for Apple silicon and Intel.
- Added `redumper-gui` on macOS. A cask with Redumper-GUI's own app, which
  carries the redumper build it runs (the one `redumper-rgui` pins on Linux);
  for Apple silicon and Intel.
- Added `aaru` on macOS. Aaru's own macOS build of the v6 pre-release, for
  image files only: Aaru does not reach drives on macOS. For Apple silicon and
  Intel.

## 2026-12-01

- Added `mpf` and `redumper-mpf` on macOS. `mpf` is MPF's own macOS build of
  `mpf-cli` and `mpf-check` (no GUI), `redumper-mpf` the redumper build MPF
  bundles; for Apple silicon and Intel.

## 2026-11-17

- openSUSE Leap 16.1 for every package on OBS, x86_64 and aarch64. Leap 16.0
  stays until openSUSE ends its support.

## 2026-10-13

- Added `redumper` and `discimagecreator` on macOS. A Homebrew tap in this
  repository, for Apple silicon and Intel: `redumper` is upstream's macOS
  build, `discimagecreator` is built from source (optical drives only).

## 2026-10-12

- Added `dreamdump` on Fedora, EPEL, openSUSE, Debian and Ubuntu. The
  Dreamcast GD-ROM dumper that MPF starts; x86_64 and aarch64.

## 2026-07-18

- aarch64 for every package on every Linux distribution: COPR (Fedora, EPEL)
  and OBS (openSUSE Leap 16.0 and Tumbleweed, Debian, Ubuntu).
- First Fedora 45 builds. COPR's `fedora-all` and `epel-all` targets add and
  drop releases on their own; this log notes the first build.

## 2026-07-17

- Renamed `redumper732` to `redumper-mpf` and `redumper729` to `redumper-rgui`
  on Fedora, EPEL, openSUSE, Debian and Ubuntu. The names stay; the version
  follows the redumper build that MPF and Redumper-GUI pin.

## 2026-07-15

- Added `redumper-gui` on Debian. Debian 13 only, with Rust from
  trixie-backports; Debian 12 has no Rust new enough.

## 2026-07-14

- Ubuntu moved from the Launchpad PPA to OBS: 22.04, 24.04 and 26.04, built
  from the same recipe as Debian. The PPA is deleted.
- Added `redumper`, `aaru`, `aaru5`, `mpf`, `discimagecreator` and
  `redumper729` on Debian. Debian 12 and 13, on OBS.
- Added `redumper-gui` and `redumper729` on openSUSE.
- Added `redumper732` on Fedora, EPEL, openSUSE, Debian and Ubuntu. The
  redumper build that MPF bundles.

## 2026-07-13

- Added `redumper-gui` and `redumper729` on Fedora, EPEL and Ubuntu. Ubuntu
  through the Launchpad PPA, 26.04 only. `redumper729` is the redumper build
  that Redumper-GUI pins.

## 2026-07-12

- Ubuntu 26.04 added to the Launchpad PPA.

## 2026-07-11

- Added `redumper`, `aaru`, `aaru5`, `mpf` and `discimagecreator` on openSUSE.
  OBS project `home:gmipf:media-preservation`: Leap 16.0 and Tumbleweed.

## 2026-07-05

- Added `redumper`, `aaru`, `aaru5`, `mpf` and `discimagecreator` on Ubuntu.
  A Launchpad PPA, Ubuntu 22.04 and 24.04.

## 2026-07-04

- openSUSE Leap 15.6 and Tumbleweed tried on COPR and dropped the same day;
  openSUSE has been built on OBS since 2026-07-11.

## 2026-07-03

- Added `redumper`, `aaru`, `aaru5`, `mpf` and `discimagecreator` on EPEL.
  EPEL 8, 9 and 10.

## 2026-07-02

- Added `aaru5` on Fedora. Aaru 5.4, the stable series that MPF drives,
  installable next to `aaru`.

## 2026-06-15

- Added `discimagecreator`, `aaru` and `mpf` on Fedora.
- Removed `mpf-check` on Fedora. It became a subpackage of `mpf` and installs
  under the same name.

## 2026-06-14

- The COPR repository `gmipf/media-preservation` starts: Fedora 43, 44 and
  rawhide, x86_64.
- Added `redumper` and `mpf-check` on Fedora.

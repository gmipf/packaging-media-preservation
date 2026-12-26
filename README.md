# packaging-media-preservation

Packages for optical-disc preservation tools, built straight from upstream:

- **Fedora and EPEL** (RHEL, CentOS Stream, AlmaLinux, Rocky, Oracle Linux 8–10)
  in the [`gmipf/media-preservation`][copr] COPR repository
- **openSUSE, Debian and Ubuntu** in the [`home:gmipf:media-preservation`][obs]
  OBS project
- **macOS** in a Homebrew tap in this repository

The Linux packages are built for x86_64 and aarch64. This repository holds only
the recipes; the tools come from their upstream projects. One exception: MPF
replaces its macOS download with every build, so the Homebrew formula fetches
byte-identical copies from releases of this repository.

## Tools

| Tool | What it is | Fedora / EPEL | openSUSE | Ubuntu | Debian | macOS |
|---|---|:-:|:-:|:-:|:-:|:-:|
| [redumper](https://github.com/superg/redumper) | disc dumper | ✅ | ✅ | ✅ | ✅ | ✅ |
| [DiscImageCreator](https://github.com/saramibreak/DiscImageCreator) | disc and floppy dumper | ✅ | ✅ | ✅ | ✅ | ✅ ¹ |
| [Aaru](https://github.com/aaru-dps/Aaru) | dumper and image toolkit (v6) | ✅ ⁹ | ✅ | ✅ | ✅ | ✅ ³ |
| [Aaru TUI](https://github.com/aaru-dps/Aaru) (`aaru-tui`) | Aaru's text user interface: browses and inspects image files ¹⁰ | ✅ ⁹ | ✅ | ✅ | ✅ | ✅ |
| [Aaru 5.4](https://github.com/aaru-dps/Aaru) (`aaru5`) | the stable Aaru CLI that MPF drives | ✅ | ✅ | ✅ | ✅ | — |
| [MPF](https://github.com/SabreTools/MPF) | dumping frontend (GUI and CLI) | ✅ | ✅ | ✅ | ✅ | ✅ ² |
| [Redumper-GUI](https://github.com/Deterous/Redumper-GUI) | graphical frontend for redumper | ✅ | ✅ | 26.04, 26.10 | 13 | ✅ ⁴ |
| [dreamdump](https://codeberg.org/MoriGM/dreamdump) | Dreamcast GD-ROM dumper | ✅ | ✅ | ✅ | ✅ | — |
| [ProtectionScan](https://github.com/SabreTools/BinaryObjectScanner) (`protectionscan`) | copy-protection scanner | ✅ | ✅ | ✅ | ✅ | ✅ |
| [CiderPress II](https://github.com/fadden/CiderPress2) (`ciderpress2`) | disk images and file archives of vintage Apple computers (`cp2`) | ✅ ⁵ | ✅ ⁵ | ✅ ⁵ | ✅ ⁵ | ✅ ⁶ |
| [ps3dec](https://github.com/Redrrx/ps3dec) | decrypts PlayStation 3 disc images | ✅ | ✅ | ✅ | 13 | ✅ |
| [Greaseweazle](https://github.com/keirf/greaseweazle) (`greaseweazle`) | reads and writes floppy disks at the flux level with a Greaseweazle USB adapter (`gw`) | ✅ | ✅ | ✅ | ✅ | ✅ |
| [Disc Xplorer](https://github.com/whatever-industries/disc-xplorer) (`disc-xplorer`) | browses, extracts and converts disc images, and dumps discs with redumper | ✅ ⁷ | ✅ | ✅ | 13 | ✅ ⁸ |
| `redumper-mpf`, `redumper-rgui`, `redumper-dx` | redumper builds pinned for MPF, Redumper-GUI and Disc Xplorer | ✅ | ✅ | ✅ | ✅ | `redumper-mpf` |

¹ optical drives only; on macOS DiscImageCreator does not reach floppy drives.

² `mpf-cli` and `mpf-check` in the formula `mpf`, MPF's GUI in the cask
`mpf-gui`.

³ image files only; Aaru does not reach drives on macOS.

⁴ a cask with Redumper-GUI's own app; the redumper it runs is inside the app,
the build `redumper-rgui` pins on Linux.

⁵ x86_64 only: CiderPress II publishes no arm64 build for Linux. The package
holds the command-line program `cp2`; the GUI is Windows-only.

⁶ upstream's Intel build; on Apple silicon it runs under Rosetta 2.

⁷ Fedora and Enterprise Linux 10: Enterprise Linux 8 and 9 lack the WebKitGTK
and libsoup versions it needs.

⁸ a cask with Disc Xplorer's own app; the redumper it runs is inside the app,
the build `redumper-dx` pins on Linux. Apple silicon only: upstream stopped
building for Intel Macs with 2.2.1.

⁹ Fedora and Enterprise Linux 9 and 10. Aaru 6, `aaru-tui` with it, does not
start on Enterprise Linux 8 (its bundled libraries need glibc 2.34); `aaru5` is
the Aaru there.

¹⁰ upstream's program sends a report to the Aaru developers' server at every
start, with its command line, without asking. The packages start it so that
nothing is sent.

On Linux, redumper, `redumper-mpf`, `redumper-rgui`, `redumper-dx`, dreamdump,
DiscImageCreator (with `eccedc`, `unscrambler` and `dvdauth`), Aaru (`aaru` and
`aaru5`), `mpf-cli`, `mpf-check`, `protectionscan`, `cp2`, `ps3dec` and `gw`
come with bash completion. It is generated from each tool's source at the
packaged version, so it also offers what the help text leaves out, such as
redumper's `drive::test`, the system and media-type codes MPF knows, and the
disk formats Greaseweazle carries.

Watchers check every upstream several times a day, and new upstream versions
are packaged for all lanes automatically (`aaru5` is bumped by hand on
purpose). What each package tracks and how it is built:
[docs/how-it-works.md](docs/how-it-works.md).
Which package reached which distribution when: [CHANGELOG.md](CHANGELOG.md).

[copr]: https://copr.fedorainfracloud.org/coprs/gmipf/media-preservation/
[obs]: https://build.opensuse.org/project/show/home:gmipf:media-preservation

## Install

### Fedora, and RHEL / CentOS Stream / AlmaLinux / Rocky / Oracle Linux 8–10

```sh
sudo dnf install epel-release    # enterprise Linux only, not on Fedora
sudo dnf copr enable gmipf/media-preservation
# on Enterprise Linux 8 leave out aaru and aaru-tui (aaru5 is there)
sudo dnf install redumper discimagecreator aaru aaru-tui aaru5 mpf redumper-gui dreamdump protectionscan ps3dec greaseweazle
sudo dnf install ciderpress2      # x86_64 only
sudo dnf install disc-xplorer     # Fedora and EL 10 only
```

### openSUSE Leap 16.0, Leap 16.1 and Tumbleweed

```sh
REPO=https://download.opensuse.org/repositories/home:gmipf:media-preservation
sudo zypper addrepo "$REPO/16.0/home:gmipf:media-preservation.repo"
sudo zypper refresh
sudo zypper install redumper discimagecreator aaru aaru-tui aaru5 mpf redumper-gui dreamdump protectionscan ps3dec greaseweazle disc-xplorer
sudo zypper install ciderpress2   # x86_64 only
```

For Leap 16.1, replace `16.0` with `16.1`. For Tumbleweed, replace it with
`openSUSE_Tumbleweed` (`openSUSE_Tumbleweed_ARM` on aarch64).

### Ubuntu 22.04, 24.04, 26.04, 26.10 and Debian 12, 13

```sh
. /etc/os-release
case "$ID" in
  ubuntu) DIST="xUbuntu_$VERSION_ID" ;;
  debian) DIST="Debian_$VERSION_ID" ;;
esac
REPO="https://download.opensuse.org/repositories/home:/gmipf:/media-preservation/$DIST"

curl -fsSL "$REPO/Release.key" \
  | sudo gpg --dearmor -o /usr/share/keyrings/media-preservation.gpg
echo "deb [signed-by=/usr/share/keyrings/media-preservation.gpg] $REPO/ /" \
  | sudo tee /etc/apt/sources.list.d/media-preservation.list

sudo apt update
sudo apt install redumper discimagecreator aaru aaru-tui aaru5 mpf dreamdump protectionscan greaseweazle
sudo apt install ciderpress2      # amd64 only
```

On Ubuntu 24.04, 26.04 and 26.10 and on Debian 13, `redumper-gui` is available too. `ps3dec` and
`disc-xplorer` are available on every Ubuntu release above and on Debian 13;
Debian 12's Rust is too old to build them.

### macOS (Homebrew, Apple Silicon and Intel)

```sh
brew tap gmipf/media-preservation https://github.com/gmipf/packaging-media-preservation
brew trust gmipf/media-preservation
brew install gmipf/media-preservation/redumper gmipf/media-preservation/discimagecreator
brew install gmipf/media-preservation/mpf
brew install gmipf/media-preservation/aaru
brew install gmipf/media-preservation/aaru-tui
brew install gmipf/media-preservation/protectionscan
brew install gmipf/media-preservation/ciderpress2
brew install gmipf/media-preservation/ps3dec
brew install gmipf/media-preservation/greaseweazle
brew install --cask gmipf/media-preservation/mpf-gui
brew install --cask gmipf/media-preservation/redumper-gui
brew install --cask gmipf/media-preservation/disc-xplorer
```

`mpf` and `mpf-gui` bring `gmipf/media-preservation/redumper-mpf` (the redumper
build MPF is pinned to) and DiscImageCreator along, and point MPF at both on its
first run; the two share MPF's settings.
`aaru` works on image files only, such as checksumming an image, extracting its
files or converting it to AaruFormat. It does not reach drives on macOS, so
dump with redumper or DiscImageCreator.

MPF, Redumper-GUI and Disc Xplorer are not notarized by Apple, so macOS refuses
to open them at first. Allow each once under System Settings > Privacy &
Security > Open Anyway; macOS then asks for an administrator's name and
password. Disc Xplorer offers its own updates, so `brew upgrade` leaves it to
them (`brew upgrade --greedy` updates it anyway).

Homebrew loads nothing from a third-party tap it has not been told to trust
([Tap Trust](https://docs.brew.sh/Tap-Trust)). A full name on the command line
trusts that one formula or cask, not the ones it depends on, so without
`brew trust` the install of `mpf` stops at `redumper-mpf`.

## Drive access

At a local desktop session on Linux you need **no sudo and no drive group** to
dump, measured on real hardware on every distribution: the packages ship the
udev rules and set `cap_sys_rawio` on the dumping tools for vendor commands such
as Plextor `D8`. A headless or SSH session has no seat and needs the `cdrom`
group for optical drives. On macOS dumping needs neither sudo nor an
administrator account; name the drive by its BSD name from `diskutil list`.

Two things look like permission errors and are not: a desktop that auto-mounted
the disc (`udisksctl unmount -b /dev/sr0` releases it), and Aaru's one-time
consent question on the first run (`aaru configure`).

Mechanisms per distribution, the macOS measurement and how the proofs are kept
honest: [docs/drive-access.md](docs/drive-access.md).

## Status

Unsupported third-party recipes. Personal hobby project, not affiliated with
any of the distributions it targets, with Redump or No-Intro, or with any
upstream tool author.

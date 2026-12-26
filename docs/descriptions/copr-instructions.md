## Install

```sh
sudo dnf copr enable gmipf/media-preservation
# on Enterprise Linux 8 leave out aaru and aaru-tui (aaru5 is there)
sudo dnf install redumper discimagecreator aaru aaru-tui aaru5 mpf redumper-gui dreamdump protectionscan ps3dec greaseweazle
sudo dnf install ciderpress2    # x86_64 only
sudo dnf install disc-xplorer   # Fedora and EL 10 only
```

**On Enterprise Linux (RHEL, CentOS Stream, AlmaLinux, Rocky, Oracle Linux 8/9/10), enable EPEL first:**

```sh
sudo dnf install epel-release
```

`aaru` and `mpf-gui` need `libunwind`, which Enterprise Linux ships in EPEL rather than in BaseOS/AppStream. Without EPEL those two packages cannot be resolved (verified on AlmaLinux 9). Fedora needs no extra repository.

`mpf` is a meta-package; it pulls in `mpf-check` (log validator + Redump !submissionInfo.txt writer), `mpf-cli` (headless dump orchestrator) and `mpf-gui` (Avalonia desktop frontend). Install the individual subpackages if you only need part of it, e.g. `sudo dnf install mpf-check`. Launch the GUI via `mpf-gui` or the **MPF** desktop entry.

On Enterprise Linux 8, MPF cannot compress or read its log archives (`*_logs.zip`): the library it uses for them needs glibc 2.34, and EL8 has 2.28. Reading one there writes its files as 0 bytes over the logs next to it, and MPF reads an archive whenever it lies next to the dump. The `mpf-*` commands keep log compression off on EL8, and `mpf-check`/`mpf-cli` refuse to run on such an archive or next to one. In `mpf-gui`, do not check a dump that has a `_logs.zip` next to it.

`aaru` (Aaru 6) is built for Fedora and Enterprise Linux 9 and 10, not for 8: it does not start there.

`aaru-tui` is Aaru's text user interface: it browses a folder of disk and disc images and shows their format, partitions, filesystems and sectors; it reads image files only. Upstream's program sends a report to the Aaru developers' server at every start, with its command line, without asking; the package starts it with its proxy variables pointing at a closed local port, so nothing is sent. Built for Fedora and Enterprise Linux 9 and 10.

`aaru5` is the version-pinned stable Aaru 5.4 CLI that MPF drives; it installs as `/usr/bin/aaru5` and co-exists with the rolling `aaru` v6.

`dreamdump` dumps the high-density area of Sega Dreamcast GD-ROMs and follows the release MPF bundles; the packaged MPF finds it on its own. It needs a drive that can read that area: upstream's record of tested drives is in `man dreamdump`.

`protectionscan` runs ProtectionScan, the copy-protection scanner of BinaryObjectScanner (the library MPF uses for it), on files and folders; it also writes its findings to `protection-<date>_<time>.txt` in the current directory. On Enterprise Linux 8 it scans only with `-na` (`--no-archives`): the library it opens compressed archives with needs glibc 2.34, and a protection inside such an archive would go unreported without an error.

`ciderpress2` installs `cp2`, the command-line program of CiderPress II, for the disk images and file archives of vintage Apple computers (Apple II, early Macintosh): it lists, adds, extracts and converts files in them and creates new images. x86_64 only: CiderPress II publishes no arm64 build for Linux. Its desktop GUI is written for Windows and is not packaged.

`ps3dec` decrypts the disc images of PlayStation 3 games, as dumped for Redump, with the disc's data key: given with `--dk`, or looked up by the image's name in a `keys/` directory. It writes a decrypted copy next to the image and leaves the input as it is. Built from source.

`greaseweazle` installs `gw`, the host tool of the Greaseweazle USB adapter: it reads floppy disks into flux images (SCP, HFE, KryoFlux) or sector images (IMG, ADF, D64, IMD and many more), writes them back, and converts between image formats without an adapter attached. Its udev rule, upstream's, gives the user at the local seat access to a connected adapter, so `gw` needs no group such as `dialout`. Teledisk images with advanced compression cannot be read: that decompressor is not freely licensed and is left out, as in Debian's own package.

`disc-xplorer` is Disc Xplorer, a desktop app (the **Disc Xplorer** entry in the menu): it browses disc images and physical discs without mounting them, extracts files, converts between image formats, and dumps discs with redumper. It runs `redumper-dx`, the redumper build upstream bundles with it, which comes along as a dependency. It does not update itself; updates come through dnf. Fedora and EL 10 only: Enterprise Linux 8 and 9 lack the WebKitGTK and libsoup versions it needs. Built from source.

`aaru` ships both CLI and Avalonia GUI in one binary — launch the GUI via `aaru gui` or via the **Aaru** desktop entry. The GUI is started with `no_new_privs`, so it runs without `cap_sys_rawio` (a file capability breaks its file dialogs); vendor SCSI commands need the command line. `redumper`, `discimagecreator`, `dreamdump`, `protectionscan`, `ciderpress2`, `ps3dec` and `greaseweazle` are CLI-only.

## Drive access

`cap_sys_rawio` is preset on the dumping tools (`redumper`, `redumper-rgui`, `redumper-mpf`, `redumper-dx`, `aaru`, `aaru5`, DiscImageCreator; `dreamdump` needs none) so vendor SCSI passthrough commands (Plextor `0xD8`, etc.) work without `sudo` — and deliberately **not** on the GUIs or the MPF frontends, which drive those tools rather than a drive: a process holding file capabilities is non-dumpable, so the desktop portal refuses to authorise it and every file dialog it opens breaks.

Logged in at a local desktop seat you need **no group membership and no root** to read the drives either: systemd-logind grants a `uaccess` ACL to the device node automatically — for optical drives (`/dev/sr*`) via systemd's own rule, and for USB or legacy floppy drives via a udev rule these packages ship.

Only headless / SSH / cron sessions, which have no seat, need more. For optical drives, add yourself to the `cdrom` group:

```sh
sudo usermod -aG cdrom $USER
# log out and back in
```

A headless floppy dump needs root: the floppy node stays `root:disk`, and the `disk` group would expose every block device on the system, so it is not a safe substitute.

## Upstream

- redumper — https://github.com/superg/redumper
- DiscImageCreator — https://github.com/saramibreak/DiscImageCreator
- Aaru — https://github.com/aaru-dps/Aaru
- MPF — https://github.com/SabreTools/MPF
- Redumper-GUI — https://github.com/Deterous/Redumper-GUI
- dreamdump — https://codeberg.org/MoriGM/dreamdump
- ProtectionScan — https://github.com/SabreTools/BinaryObjectScanner
- CiderPress II — https://github.com/fadden/CiderPress2
- ps3dec — https://github.com/Redrrx/ps3dec
- Greaseweazle — https://github.com/keirf/greaseweazle
- Disc Xplorer — https://github.com/whatever-industries/disc-xplorer

## Packaging recipes

Spec files and build configuration live at https://github.com/gmipf/packaging-media-preservation. Hobby project, unsupported third-party recipes, not affiliated with any upstream tool author.

# Drive access

Back to the [README](../README.md).

## Linux

**Verified on every Linux lane** (2026-07-14, real hardware passed through to a
clean VM per distribution: a Plextor PX-760A USB optical drive and a NEC USB
floppy). A plain desktop user in **no** drive group — not `cdrom`, not `floppy`,
not `disk`, not `plugdev` — dumped both, with `sudo` never invoked. Two
independent mechanisms carry that, and each is delivered differently per
distribution:

| | what it grants | Fedora / EPEL | openSUSE | Ubuntu / Debian |
|---|---|---|---|---|
| `uaccess` ACL on the device node | opening and reading the drive | udev rule | udev rule | udev rule |
| `cap_sys_rawio` on the binary | vendor SCSI commands (Plextor `0xD8` …) | `%caps` in the spec | permissions framework (`permctl`) | `setcap` in the `postinst` |

The ACL is granted by systemd-logind to whoever holds the **active local seat** —
for optical drives (`/dev/sr*`) via systemd's own rule, and for USB or legacy
floppy drives via a udev rule these packages ship. It appears the moment the
package is installed; the drive does not need to be re-plugged.

The capability sits on the **dumping tools** — `redumper`, `redumper-rgui`,
`redumper-mpf`, `redumper-dx`, `aaru`, `aaru5` and DiscImageCreator — and
deliberately **not** on any GUI (`mpf-gui`, `redumper-gui`, `disc-xplorer`,
`aaru gui`) or on the MPF frontends, which orchestrate
those tools rather than talk to a drive. A process holding file capabilities is
non-dumpable, and the desktop portal service then refuses to authorise it: giving
a GUI `cap_sys_rawio` breaks every file dialog it opens. Aaru's one binary is
both CLI and GUI: the capability stays on it, and `aaru gui` is started with
`no_new_privs`, so the GUI process does not get it. Vendor SCSI commands need
the command line.

`dreamdump` gets none because it needs none: everything it sends (INQUIRY,
SET CD SPEED, READ CD) is on the kernel's unprivileged SG_IO list, measured as a
plain user on 2026-10-12 ([proof](../proofs/dreamdump-optical-access-MEASURED-x86_64.md)).
Its build fails the day a new SCSI command appears in its source.

DiscImageCreator's `dvdauth` helper gets none either (since 2026-11-17). It opens
the drive read-only and sends READ DVD STRUCTURE, REPORT KEY, SEND KEY and
READ(12) plus the kernel's `DVD_AUTH` ioctl, all of which the kernel allows to
anyone who can open the drive. That comes from reading the kernel and DVDAuth
sources; a CSS authentication as a plain user has not been measured yet.

Only headless / SSH / cron sessions, which have no seat, need more. For optical
drives, add yourself to the `cdrom` group. A headless floppy dump needs root: the
floppy node stays `root:disk`, and the `disk` group would expose every block
device on the system, so it is not a safe substitute.

> **aarch64 is built and published, but not hardware-tested.** The drive-access
> results above were measured on x86_64 only. Nothing in the packaging is
> architecture-specific — the capability, udev and permissions mechanisms are the
> same files on both — but no one has run a dump from an ARM machine, so this is
> deliberately not claimed as verified. Reports welcome.

## macOS

Name a drive by its BSD name as `diskutil list` shows it, for example
`redumper disc --drive=disk4`. No sudo, no capability and no administrator
account is needed.

Measured in October 2026 on macOS 26.5 (Intel), from an administrator account,
with a Plextor PX-760A and an audio CD: redumper from the tap read it including
the vendor `D8` read; DiscImageCreator from the tap dumped all seven tracks
(exit 0) through the same `D8` read, found the drive's +30 sample offset and
unmounted the disc itself. Its pregap before track 1 (negative LBAs) was not
readable there, so the combined `(Track all).img` stayed empty; the per-track
files and the full image are complete.

Measured again in December 2026 on macOS 26.5.2 (Intel), from a standard
account (not an administrator, no root), with the same drive and a mixed-mode
CD: redumper, redumper-mpf and DiscImageCreator from the tap each reached the
drive and read through the `D8` command. The test Mac is a virtual machine with
System Integrity Protection disabled. The logs are in [proofs/](../proofs/).

The Redumper-GUI cask was measured the same way on the same day. The redumper
inside the app (`Redumper GUI.app/Contents/MacOS/redumper`, the build
`redumper-rgui` pins on Linux), started from the standard account, read through
`D8` as well. A dump started from the app's window, from an administrator
account, ran through to its end. The app's first start had to be allowed once
under Privacy & Security > Open Anyway, where macOS asked for an administrator's
name and password.

The MPF cask was measured on the same Mac and disc, also that day. A dump
started from MPF's window, from an administrator account, with the settings
MPF.app writes on its first start, ran redumper-mpf from the tap through to its
end: it read through `D8`, its four track files are identical to those of the
Redumper GUI dump, and MPF reported a full match in the redump database. Its
first start needed Open Anyway as well.

If redumper stops about ten seconds after its start with exit code 255 and
`error: failed to obtain exclusive access (MACH: (iokit/common) Device Busy)`,
before it has written a log, start it again. Before it reads, redumper asks
macOS to unmount the disc and waits 10 seconds for that; macOS first asks every
program that has registered to approve an unmount. On the test Mac the process
behind the Photos widget did not answer in time, and redumper stopped; MPF
reported "Redumper has closed with exit code 255! This may indicate an error."
The next start read the disc; macOS did not ask that process again.

[redumper's README](https://github.com/superg/redumper#macos) advises keeping
redumper itself out of Desktop, Documents and
Downloads, where macOS can refuse it the drive with `failed to create service
plugin interface, MACH ((iokit/common) resource shortage)`. The tap installs it
outside those folders. Whether dumping *into* one of them is affected is not
measured: on the test Mac, macOS asked for no folder permission at all, so a
refusal could not have shown up there.

## Two things that look like permission errors and are not

- **The desktop may have auto-mounted the medium** (GNOME does, KDE does not) —
  the dumper then cannot take its exclusive lock. Release it without root:
  `udisksctl unmount -b /dev/sr1` (or the floppy's node). Aaru reports this as
  `Could not open device, error EncodingUnknown`, which names everything except
  the cause.
- **Aaru asks a GDPR consent question on its very first run.** Until it is
  answered once, `aaru media dump` stops there. Run `aaru configure` in a
  terminal, then dump.

## The proof ledger — and how to keep it honest

None of the above is a claim you have to take on trust, and none of it is allowed
to rot quietly. `scripts/proof-ledger.tsv` carries one line per (tool, lane,
mechanism), each with a fingerprint of exactly the recipe fragments that deliver
it — the udev rule, the `%post`/`postinst` body, the `%caps()` directive, the
openSUSE permissions profile. `scripts/proof-status.sh` recomputes that
fingerprint from the live tree and shouts when it moved: touch the scriptlet and
the proof is declared stale. It is keyed on the **mechanism**, never the version,
so a `redumper` b731→b732 bump does not cry wolf.

On macOS nothing in a formula grants access, so there the fingerprint covers what
the formula does decide: its `def install`, which builds or unpacks the program
that reaches the drive and writes its launcher. A version bump keeps such a proof;
a changed build or launcher voids it. Its red half is the same command, from the
same account, while a second instance holds the drive: it has to fail visibly.
Every formula of a tool that has Linux lines needs a macOS line. The exception
is `aaru`, which has no macOS device layer; its formula test fails on the day
that changes.

A cask compiles nothing: it puts upstream's build in place. Its fingerprint is the
whole cask minus version, sha256 and url and the stanzas that only describe it
(name, desc, homepage, caveats). A version bump keeps the proof, while a
different app, architecture, `depends_on` or install step voids it. Every cask
needs a macOS line, named after the dumper inside the app: `redumper-gui`'s is
`redumper-rgui`, `disc-xplorer`'s `redumper-dx`. The exception is `mpf-gui`, a front end like `mpf` on Linux:
its app runs `redumper-mpf` and DiscImageCreator from the tap, which have lines
of their own.

**Install the hook once per clone** — otherwise the ledger is a script somebody
has to remember to run, which is the failure mode it exists to remove:

```sh
git config core.hooksPath .githooks
```

It blocks a commit on drift, on a missing mechanism line (coverage), and on a
proof whose artifact is missing or does not show its own failure. It deliberately
does **not** block on the open backlog: you must be able to commit a new mechanism
together with the ledger line that admits it is unproven.

Three evidence states, and nothing else: `not-yet` (open), `log:<path>` (measured
red **and** green, artifact saved), and `blocked:<version>:<path>` — red proven,
green blocked by an upstream bug at exactly that version. A blockade passes
through without holding the gate shut, and fails loudly the moment the tool's
version moves, which is the point: marking such a line `proven` instead would sit
green forever and nobody would ever measure it again.

**The artifact is read, not just resolved.** A proof log must contain a RED half,
a GREEN half and a `VERDICT:` line; a blockade must contain a RED half and is not
asked for a GREEN. A run that could not have failed is not evidence — so the
ledger asks each artifact for its failure, rather than trusting that whoever wrote
it remembered to produce one.

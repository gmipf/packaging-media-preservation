# How it works

Back to the [README](../README.md). Drive permissions have their own page:
[drive-access.md](drive-access.md).

## What each package tracks

- **redumper** repackages upstream's own builds and is auto-tracked hourly on new
  `b<N>` tags.
- **MPF** is repackaged and rolling, auto-tracked hourly. The meta-package `mpf`
  pulls in `mpf-check` (log validator), `mpf-cli` (headless dump orchestrator)
  and `mpf-gui` (Avalonia desktop frontend); install the subpackages singly if
  you only need part of it (`sudo dnf install mpf-check`, etc.). Launch the GUI
  via `mpf-gui` or the `MPF` desktop entry.
- **DiscImageCreator** is built from source (upstream's Linux binary links
  against EOL OpenSSL 1.1) at a pinned master commit, auto-tracked hourly. One
  package bundles DIC + EccEdc + DVDAuth + unscrambler; the three helpers are
  pinned to their master commits too and tracked by the same watcher.
- **Aaru** (`aaru`) is repackaged and auto-tracked hourly on new
  `v6.<minor>.<patch>` releases. CLI and Avalonia GUI ship as one binary;
  launch the GUI via `aaru gui` or the `Aaru` desktop entry. On Linux
  `/usr/bin/aaru` starts the GUI with `setpriv --no-new-privs`, so it runs
  without `cap_sys_rawio` (a file capability breaks its file dialogs), and
  vendor SCSI commands need the command line.
- **Aaru's text user interface** (`aaru-tui`) is repackaged from the same
  releases. It browses a directory and shows each image's format, partitions,
  filesystems and sectors; it reads image files only. Upstream's program sends a
  report to the Aaru developers' server at every start, with its command line,
  without asking (the `aaru` command line does that only after consent), so
  `/usr/bin/aaru-tui` starts it with its proxy variables pointing at a closed
  local port. The build starts it on a pseudo terminal and fails unless the
  screen names the packaged version.
- **Aaru 5.4.x** (`aaru5`) is the stable 5.4 CLI that MPF drives, repackaged; it
  installs as `/usr/bin/aaru5` alongside the rolling `aaru` v6. It is
  version-pinned: **watched hourly, bumped by hand on purpose** — the version MPF
  bundles is read without a major-version constraint, and the day it lists a 6.x
  the package named `aaru5` must not silently become Aaru 6 (that is a
  retirement, decided by hand), so the watcher fails loudly instead.
- **Redumper-GUI** is built from source (vendored crates) at release tags.
- **dreamdump** is repackaged and follows the release MPF bundles, auto-tracked
  hourly from MPF's `publish-nix.sh`. It dumps the high-density area of Sega
  Dreamcast GD-ROMs and is one of the four programs MPF starts itself.
- **ProtectionScan** (`protectionscan`) is repackaged from BinaryObjectScanner's
  release builds, each zip pinned by sha256. It scans files and folders for copy
  protection with the library MPF uses for that. Below glibc 2.34 (Enterprise
  Linux 8) its wrapper refuses a scan that opens archives (`-na` scans without):
  the library ProtectionScan opens them with needs 2.34, and a protection inside
  a `.tar.gz` went unreported there with exit code 0 (measured on AlmaLinux 8).
- **CiderPress II** (`ciderpress2`) is repackaged from upstream's self-contained
  linux-x64 release zip, pinned by sha256; the macOS formula takes the osx-x64
  zip. It installs the command-line program `cp2`, for the disk images and file
  archives of vintage Apple computers. The GUI is written for Windows and is not
  packaged. Each build runs upstream's own program and library tests
  (`cp2 debug-test`, `debug-test-da`, `debug-test-fc`) on the test images of the
  source archive.
- **ps3dec** is built from source (vendored crates) at release tags, like
  Redumper-GUI. It decrypts PlayStation 3 disc images with the disc's key. Each
  build decrypts a test image that `openssl` encrypted, once with the key given
  and once with the key looked up in `keys/`, and compares the result byte for
  byte.
- **Greaseweazle** (`greaseweazle`, command `gw`) is built from source at
  release tags: its C routines, and the pinned bitarray, crcmod and pyserial it
  needs (kept at PyPI's newest releases of the same major version), compiled for
  the distribution's Python into the package's own directory, since most targets
  lack bitarray 3. The source tarball leaves out
  upstream's Teledisk decompressor for advanced compression, which is not
  freely licensed. Each build converts IBM PC, Amiga and Commodore 64 test
  images to flux and back and compares them byte for byte; on macOS too.
- **Disc Xplorer** (`disc-xplorer`) is built from source (vendored crates) at
  release tags, like Redumper-GUI. It is a Tauri app: its window shows a web
  frontend, which the source tarball carries already built, because building
  it takes npm and a newer Node than most build roots have, and no network. A
  patch takes out the self-updater, so updates come through the package
  manager only. Upstream bundles a redumper build; the package runs
  `redumper-dx` in its place.
- **`redumper-mpf` / `redumper-rgui` / `redumper-dx`** are fixed-name pins with
  a moving version: the redumper build that MPF (`redumper-mpf`), Redumper-GUI
  (`redumper-rgui`) and Disc Xplorer (`redumper-dx`) bundle. `redumper-mpf` is
  auto-tracked hourly from MPF's `publish-nix.sh` and upgrades in place;
  `redumper-rgui` moves with the Redumper-GUI release, `redumper-dx` with the
  Disc Xplorer release. Install one only if you use that frontend — the rolling
  `redumper` is what you want otherwise. They coexist, each installing as
  `/usr/bin/<name>`.

`redumper`, `discimagecreator`, `dreamdump`, `protectionscan`, `ciderpress2`,
`ps3dec` and `greaseweazle` are CLI-only.

## Automation

Builds are driven by [Packit](https://packit.dev/). A push to `main` builds
nothing: every package has its own trigger branch `build-<tool>`, and the
watcher that bumps a spec on `main` then pushes that branch, so Packit fetches
the sources, builds the SRPM and ships exactly that one package to COPR project
`gmipf/media-preservation`. A rebuild by hand goes through
`scripts/build-tool.sh <tool>`, which also makes sure the same version-release
is never published twice. No manual `copr-cli build` needed.

If a trigger gets lost on the way (a failed push, an outage on either side),
`copr-reconcile` notices: every six hours it compares each spec on `main` with
COPR and re-pushes the trigger of any version COPR never received. If that
re-push brings no build either, the run is red, and once a day it pushes
again until COPR has the version (in November 2026 Packit answered no
workflow push for two days). It is also red when `main`'s recipe differs from
what built the version COPR has (a change without a Release bump is never
built), and when a chroot the package's job names lacks that version (a new
EPEL, a chroot a build skipped). The lint requires every package to have such a
job, for both architectures of its spec and for Fedora and EPEL, and a case in
`scripts/build-tool.sh`. And it is red
whenever COPR lacks a version `main` had two days ago, however new the current
one is. mpf is the exception: see its entry below. For OBS,
`obs-trigger` asks for every recipe to be re-read once a day, and asks again
where OBS could not fetch a file (a download can fail for a moment), and
`obs-health` turns red when an OBS build fails, when OBS still publishes, or any
target still has, a version `main` moved past more than a day ago, or when a package is switched off
in a repository whose recipe should build it (every Debian/Ubuntu repository
needs a per-package enable; only a `rust-targets.tsv` `out` cell excuses one).
It also compares each package's `_service` on OBS with `main`'s, since only an
`osc commit` by a person carries it there. And it compares every `.rpm` and
`.deb` OBS has built with the index of the published repository, because OBS
publishes a repository only once nothing in it is building or blocked: a new
file, a rebuild of the same version included, can sit there while users keep
getting the old one. Red when such a file was built more than a day ago, and
sooner when the repository still serves a version `main` moved past more than a
day ago.

"Hourly" is the schedule, not a promise: GitHub starts scheduled workflows
late when it is busy, or drops them. Here they ran about 6 hours apart in
October 2026; since late November GitHub throttles schedules everywhere, and in
December the watchers ran 12 to 14 hours apart, at most 26.5. A new upstream
release now arrives within about a day. `scripts/schedule-health.py`, run every
six hours by both `obs-health` and `copr-reconcile` (so switching one off does
not silence it) and by `scripts/status.sh`, names a workflow whose schedule
stopped firing altogether: red at once when GitHub reports it disabled (with or
without a schedule), once its last scheduled run is older than its planned
interval plus three days, and when the weekly `homebrew` run has sat cancelled
for a day.

A commit a watcher pushes starts no workflow (the push uses the workflow's own
token), so each watcher calls `check-repo.yml` on `main` after its push and
turns red with it. `scripts/push-callers.py` (in the lint) fails when a workflow
that pushes to `main` lacks that call.

The same per-tool watchers drive the OBS lane: on an upstream bump they advance
`ubuntu/<tool>/debian/changelog` and regenerate `opensuse/<tool>/{<tool>.dsc,
debian.tar.gz,_service}` in the same commit, then ask OBS to re-run its source
services. Nothing is uploaded — OBS fetches the recipe and the upstream archives
itself.

Each package is built for `fedora-all` and `epel-all` on **x86_64 and aarch64**,
except `ciderpress2`: CiderPress II publishes no arm64 build for Linux, so its
spec says `ExclusiveArch: x86_64`, its Debian package `Architecture: amd64`, and
OBS lists its aarch64 builds as excluded. Every other spec is
`ExclusiveArch: x86_64 aarch64`. The repackaged tools bundle *both*
upstream arch archives as separate `Source:` lines and pick the matching one in
`%prep` / `%install` via `%ifarch` — packit builds ONE SRPM that COPR then builds
on every arch chroot, so an arch-conditional `Source:` would bake a single arch's
binary into the SRPM and the aarch64 build would ship the x86 one. Both URLs share
the same version macro, so a watcher bump carries them in lockstep. The
source-built tools (DiscImageCreator, Redumper-GUI, ps3dec, Greaseweazle,
Disc Xplorer) simply compile per arch.
`epel-all` auto-tracks every active EPEL major
(8/9/10 today, 11+ automatically), and the EPEL builds run on the CentOS
Stream N + EPEL buildroot, so one `.elN` package covers RHEL, CentOS Stream,
AlmaLinux, Rocky and Oracle Linux N.
`disc-xplorer` names its EPEL chroots instead (`epel-10-<arch>`), because EPEL
8 and 9 cannot build it, so a new EPEL major does not reach it by itself:
`watch-distro-lifecycle.yml` turns red when COPR builds an EPEL major that
`scripts/rust-targets.tsv` has no row for. For the Rust packages that table is
also the target list: `scripts/msrv-sync.sh --check` fails when a package's
`.packit.yaml` job builds a chroot its column says `out`, or leaves out one it
says `ship`.

openSUSE is built on the [openSUSE Build Service](https://build.opensuse.org/)
(OBS), not on COPR, from specs that keep the Fedora spec's
`%if 0%{?suse_version}` branches; the same OBS project builds Debian and Ubuntu.
(When this lane started in July 2026, COPR had no Leap 16.0 chroot.)

`discimagecreator`, built from source, carries small spec patches so it
compiles everywhere. For the older toolchains it drops upstream meson's
`method: 'system'` lookups of zlib and OpenSSL (EL8's meson 0.58 and jammy's
0.61 cannot do them on Linux) and renames a doc file with an `&` in its name
(rpm 4.16 does not quote it); both apply on every distribution and
leave the installed files alike (on EL8 it links the vendor-maintained system
openssl 1.1.1k). It also
keeps `%if 0%{?suse_version}` portability, which the openSUSE (OBS) lane builds on —
BuildRequiring Ninja under its openSUSE name (`ninja` vs `ninja-build`) — and
the self-contained .NET tools (`aaru`, `aaru5`, `mpf`) map their runtime dependency names
under the same guard (`krb5-libs`→`krb5`, `openssl-libs`→`libopenssl3`,
`zlib`→`libz1`, `libunwind` by soname; `libicu` and `jq` are portable as-is).
These openSUSE branches are a verified no-op on Fedora/EL.

The four upstreams with a release scheme of their own each have a watcher that
rewrites the spec on a new release and lets Packit handle the rebuild:

- **redumper** publishes new `b<N>` release tags frequently (multiple
  per day during active bursts; quieter weeks otherwise).
  `watch-redumper-releases.yml` polls hourly, picks the highest `b<N>`
  tag from the 20 most recent releases and rewrites the spec's
  `Version:` line. Older `build_<N>` tags from the pre-convention era
  are ignored by the filter.
- **mpf** rolls — upstream force-pushes its `rolling` tag on every
  build. `watch-mpf-rolling.yml` polls hourly, rewrites the
  spec's `%global mpfver` + `%global mpfsnap` lines and stores the new
  upstream SHA when something has changed. All three subpackages
  (mpf-check, mpf-cli, mpf-gui) ship synchronously since they share one
  upstream `<VersionPrefix>`. Rolling is the only source: MPF's tagged
  releases carry no Linux GUI. Since 2026-11-13 rolling publishes only
  .NET 11 debug builds, so that is what the packages contain. The asset
  names are two spec macros (`mpfnet`, `mpfcfg`); on every run the
  watcher checks that all six zips (three tools, x64 and arm64) exist,
  and on a new SHA it picks the complete set with the highest .NET,
  preferring a release build over a debug one. No complete set: while
  MPF's run for that commit is still going, the watcher ends green and
  looks again later; once the run is over, it fails and the version stays
  where it is.
  MPF moves the tag before it uploads the zips, so for some minutes the
  tag names a commit whose zips are not there yet, and every later
  rebuild downloads whatever is there then. The watcher therefore takes
  the zips only once MPF's own "Build and Test" run for exactly that
  commit has succeeded, and only if every zip was uploaded during that
  run and matches the sha256 GitHub lists for it (`scripts/mpf-pins.py`).
  The six macOS zips of mpf-cli, mpf-check and the GUI are taken under
  the same checks; a build without them is not taken at all (see macOS below).
  It writes each Linux sha256 into both specs and `debian/rules`, and every
  build checks the zips against it before unpacking: a zip MPF uploaded
  later fails the build instead of shipping under the old version. So
  that a refresh or rebuild in the hours before the watcher runs cannot
  fail mpf's builds this way, `obs-trigger` (OBS) and `copr-reconcile`
  (COPR) touch mpf only while the release still carries the pinned zips,
  and otherwise start the watcher. On
  the same download the watcher measures the glibc the bundled
  libGrindCore needs, against the EL8 guard below.
- **discimagecreator** is packaged from a pinned master commit rather
  than the release tag: master carries the accumulated Linux fixes --
  notably the fd (floppy) SIGSEGV fix (#328) -- that the last release tag
  (20260101) lacks. `watch-dic-releases.yml` polls master HEAD hourly and,
  on a new commit, re-pins `%global diccommit` / `%global dicsnap` to that
  SHA. DIC has no semantic source version -- its AppVersion is a build-time
  timestamp and the release tags are bare `YYYYMMDD` date labels -- so the
  package version is simply the commit's UTC timestamp plus short SHA
  (`<YYYYMMDDHHMMSS>.<short-SHA>`): monotonic, pinned, no release-tag anchor.
  It stays monotonic because the watcher takes a commit only if GitHub says it
  is ahead of the pinned one and it is dated later: a reset or rewritten master,
  DIC's or a helper's, turns the run red.
  EccEdc, DVDAuth and unscrambler follow their own master commits the same
  way (since 2026-10-14; EccEdc's last release, 20240901, lacked two fixes
  master has). Their pins stand in both specs and `debian/rules`;
  `scripts/dic-helpers.sh` reads and writes all of them and `lint.sh` checks
  that they agree. A helper commit leaves the version alone and becomes a new
  build of it: Fedora `Release`, the Debian revision and the formula's
  `revision` count up.
  Built from source: the upstream Linux release binary links against
  EOL OpenSSL 1.1 (no longer in default Fedora / Ubuntu repos), so we
  recompile against OpenSSL 3 ourselves until upstream
  ([saramibreak/DiscImageCreator#321](https://github.com/saramibreak/DiscImageCreator/issues/321))
  migrates or static-links.
- **aaru** follows Aaru's stable 6.x releases. `watch-aaru-releases.yml` polls
  hourly, takes the highest `v6.<minor>.<patch>` release and rewrites
  `%global aaruver` on a bump. Pre-releases are not taken. The workflow
  loud-fails on a v7+ major or a tag in another form.
- **aaru-tui** follows the same releases, in a second step of
  `watch-aaru-releases.yml` with its own marker, so a release without TUI
  builds does not hold `aaru` back. It moves only when the release has all four
  builds (Linux amd64 and arm64, both macOS zips); a release still without
  them a day after it was published turns the run red.
- **protectionscan** follows BinaryObjectScanner's numbered releases.
  `watch-protectionscan.yml` polls hourly, takes the latest release
  (`<major>.<minor>.<patch>`; upstream's `rolling` pre-release carries debug
  builds only and is not followed) and reads the .NET version from the zip
  names. It pins both Linux zips by the sha256 GitHub lists and measures the
  glibc the bundled archive library needs against the wrapper's 2.34 floor: a
  higher need is not taken, a lower one is packaged and turns the watcher red.
  The measured need is kept in `fedora/protectionscan/.grind-need` and compared
  with the floor on every run, so it stays red until the guard is moved and
  does not outlive its reason. Other zips under a release we
  already ship turn it red instead of being pinned under the same version.
- **ciderpress2** follows CiderPress II's releases (`v<major>.<minor>.<patch>`).
  `watch-ciderpress2.yml` polls hourly and takes a release once both zips we
  ship are uploaded (linux-x64 and osx-x64, self-contained). It pins the Linux
  zip by the sha256 GitHub lists, after checking that it holds `cp2` and that
  the build helper's own `verify` accepts it; the formula gets the macOS zip.
  Other zips under a release we already ship turn it red instead of being
  pinned under the same version.
- **ps3dec** follows ps3dec's releases (`v<major>.<minor>.<patch>`).
  `watch-ps3dec.yml` polls hourly, vendors the new release's crates and
  publishes the tarball like redumper-gui's, then builds it offline from that
  tarball and runs the manpage generator and the selftest on the result before
  it commits; the formula gets upstream's two macOS builds of the same tag.
- **greaseweazle** follows Greaseweazle's releases (`v<major>.<minor>`, now
  and then with a third number). `watch-greaseweazle.yml` polls hourly, in two
  jobs. `watch` may only read: it packs the source tarball (upstream's tag
  without the Teledisk decompressor, plus the pinned bitarray, crcmod and
  pyserial), builds it offline with the recipes' patch and runs the manpage
  generator and the selftest, which runs the code of greaseweazle and of those
  sdists. `publish` may write and runs none of it: it packs the tarball again
  from the pinned sha256 sums, publishes it only if its content is what `watch`
  had summed before the build, and commits. A release whose `install_requires`
  differ from those the pins were chosen for stops it.
  The three vendored packages move without a release too: every hour
  `scripts/vendor-pins.py` moves the pins in `fedora/greaseweazle/vendor-pins`
  to the newest releases of the same major version that have a source archive,
  run on every Python the package is built with, need nothing further and are at
  least seven days old (these sdists are compiled into our packages; most
  malicious releases are gone within a week). When the pins differ from what the
  recipes' tarball was built from (`.vendored`), the watcher publishes a tarball
  of the same release under a name of its own (the specs'
  `%global vendorrev -2`, `-3`, ...), counts the Fedora Release, the Debian
  revision and the formula's revision up, and builds and tests it like a release.
  Such a tarball takes the source tree from the one already shipped, not from
  upstream again, so a moved tag cannot change a version that is out. A published
  asset is never overwritten: the same name with other content turns the run red.
  Red, too, and holding nothing else back: a newer release `vendor-pins.py`
  leaves behind (a new major version, no source archive, a higher Python floor,
  a new requirement); a new dependency that does not build or pass the selftest
  (a new greaseweazle release then ships with the old ones); and a release check
  that fails (the dependencies and PyPI resources still move). A pin is held by a
  line `name reason` in `fedora/greaseweazle/vendor-holds`: the run stays green
  and says each time what it holds back. To go back to an older release, put it
  in `vendor-pins` and hold it; do not revert the watcher's commit.
  The formula's PyPI resources move every hour, release or not (see macOS
  below).
- **disc-xplorer** follows Disc Xplorer's releases (`v<major>.<minor>.<patch>`).
  `watch-disc-xplorer.yml` polls hourly, vendors the new release's crates,
  builds its frontend with Node 22 and publishes the tarball like
  redumper-gui's, and runs `%prep` on it before it commits. It reads the
  redumper build the release bundles from upstream's `.redumper/upstream.json`
  at the tag and moves `redumper-dx` with it, after hashing the two Linux zips
  the `redumper-dx` spec fetches against the sha256 that file pins. The cask
  moves in the same commit (`brew-sync.py`, both zips downloaded for their
  checksums first).

The pinned packages follow their consumers: `watch-consumer-pins.yml` tracks the
builds MPF bundles (`redumper-mpf`, `aaru5`, `dreamdump`). It reads MPF's
`publish-nix.sh` at the commit our mpf packages ship (not at MPF's master, which
is ahead while mpf is held or behind), and takes a version only when all of its
Linux downloads of a dumper name the same one (`scripts/upstream-version.py`);
`scripts/status.sh` asks the same way. `watch-mpf-rolling.yml` starts it right
after an MPF bump, so the pins follow without waiting for its schedule (which
stays as the fallback). Each pin is taken on its own: one that
cannot be moved (the `aaru5` stop, a failed guard, a download that is not there,
a version lower than ours) is put back and turns the run red at the end, and the
others are still committed, pushed, triggered and tested.
`watch-redumper-gui.yml` tracks Redumper-GUI releases together with its redumper
pin (`redumper-rgui`), and `watch-disc-xplorer.yml` Disc Xplorer releases with
theirs (`redumper-dx`). A pin only moves up: `scripts/bump-pin.sh` refuses a
lower version than the one pinned, so a consumer that goes back to an older
build turns its watcher red.

No watcher goes back to an older version, and none takes a new way of naming
versions for "nothing new". Package managers do not downgrade: after a
withdrawn release, installed systems would keep it while new ones got the one
before. So `scripts/upstream-version.py` turns the run red when

- the highest release in the watcher's tag form is older than the marker (the
  newest was deleted, turned into a draft or marked a pre-release);
- a release published after that one carries a version in another form
  (`3.1.0` where `v<x.y.z>` is read, `b785.1`, `v6.1.0-alpha.1`). Tags that
  name no version (`nightly`), older releases in old forms, pre-releases
  (except on Aaru's track, which consists of them) and Aaru's 5.x line do not
  count;
- MPF's `publish-nix.sh` names a download tag in a form the pin watcher does not
  read (`b783a`), instead of reading the number in front of it, or its Linux
  downloads of one dumper name different versions;
- a DiscImageCreator or helper commit is not ahead of the pinned one;
- MPF's rolling build would not give a higher package version: a lower
  `<VersionPrefix>`, or the same one with a publish time not after the shipped
  one. A commit MPF publishes anew under a later time is taken, older or not:
  it is what upstream ships now, and installed systems get it.

`scripts/test-upstream-version.py` and `scripts/test-watcher-steps.py` run these
cases through the watchers' own steps.

One run of a watcher at a time, on `main` as it is now: a concurrency group on
its `watch` job and `ref: main` on its checkout. A second run waits and then
sees what the first one pushed, instead of pushing against it; a manual run
started on a branch cannot take that branch's commits to `main`. The group is on
the job, so a `homebrew.yml` run that is waiting for a macOS runner (or that the
runner gate cancels) does not hold it. `scripts/push-callers.py` checks this for
every workflow that pushes to `main`.

Before anything else, every watcher asks each repository it follows whether it
is archived (`scripts/upstream-archived.sh`, GitHub and Codeberg). An archived
project never releases or commits again, so a watcher that asked only for the
newest release would stay green for ever. An archived upstream turns the watcher
red until someone decides: keep the package (commit
`fedora/<package>/.upstream-archived.<repository>` saying since when and why;
only its presence counts), package a successor, or retire it. A marker for an
upstream that is active again, and an answer that is neither yes nor no, are red
too. So is a repository that answers under another name than the one asked: it
was renamed or transferred, the redirect keeps every other request working, and
whoever takes the old name afterwards would be followed instead. `scripts/test-upstream-archived.py` (in `check-repo.yml`) tests those
decisions and that each watcher asks for exactly its repositories, before any
other upstream request.

See `.packit.yaml` for the per-tool trigger configuration.

### macOS

The redumper, DiscImageCreator, MPF, Aaru, ProtectionScan, CiderPress II, ps3dec,
Greaseweazle and consumer-pin watchers rewrite the Homebrew formulae, and the MPF, Redumper-GUI and Disc Xplorer watchers the casks, in the same
commit as the other lanes (`scripts/brew-sync.py`, which takes every version
from the Fedora spec and downloads each new source for its checksum: a download
is tried again after a timeout or a 5xx, it must be as long as the server
announced, and a release asset must have the sha256 GitHub lists), then run
`homebrew.yml` on the result on macOS 15, Apple Silicon and Intel:
every formula is installed from source, tested with `brew test` and audited;
every cask is installed, audited, started and checked, and removed again
(Redumper-GUI and Disc Xplorer: the redumper in their apps; MPF: the app itself for 15 seconds, and
the config its launcher writes). A formula that installs upstream's prebuilt
programs names the macOS they were built for, and `homebrew.yml` checks that
against the programs themselves (redumper and Aaru: macOS 12, MPF: 14);
DiscImageCreator and Greaseweazle are compiled on the Mac they are installed
on. An audit that fails
is run again a minute later and, if need be, once more five minutes after that,
because `--online` also asks upstream's servers, and those or the runner's own
network fail now and then; one that fails three times stays red. The cask
audits leave out one question, whether upstream has a newer version than the
cask: every watcher runs `homebrew.yml`, so a release of one app's upstream
would turn whichever watcher ran next red, hours before that app's own watcher
had its turn. `scripts/cask-lag.py` asks it instead (once, on the Intel run,
which gets a runner when Apple Silicon does not), with the release's age:
it reads upstream's releases (neither draft nor pre-release, so a tag without a
release counts for nothing) and takes the age of the oldest one the cask missed,
not of the newest, which an upstream that releases daily never lets grow old. A
cask that has missed a release for less than 72 hours is a notice (its
watcher's job), for longer it is red, and so is a cask whose own release is no
longer there or whose releases cannot be read. `mpf-gui` is the declared
exception: its version moves with the MPF build `watch-mpf-rolling` mirrors.
`homebrew.yml` also runs weekly, and `scripts/lint.sh` fails whenever a formula
or cask names other sources than its spec.

The formula `greaseweazle` also installs requests and what it needs from PyPI,
which no spec names: the Linux lanes take them from the distribution, which
updates them. Homebrew installs exactly the files a formula names, so
`scripts/brew-pypi.py` keeps them at PyPI's newest releases, run by
`watch-greaseweazle.yml` every hour: the newest final release (a `.postN` one
included) with a `.tar.gz` source archive that is not yanked, satisfies every
requirement on it and was uploaded at least a day ago (as long as Homebrew's own
pip waits). A newer release that only the lack of such an archive (wheels only),
or a version form the script cannot compare, keeps back turns the run red, after
the other resources have been written. certifi comes from its
Homebrew formula, which carries Homebrew's CA store, so the formula moves to the
Python Homebrew builds certifi for. A change counts the formula's `revision` up,
so existing installs take it, and goes through `homebrew.yml` like a release. A
requirement it cannot judge stops it, red, with nothing written.

Since late November 2026 GitHub has often had no Apple Silicon runner free. A
job it finds none for is cancelled after 15 minutes without running a step.
The run would turn red and send a failure mail, one per attempt, although
nothing was tested. So `homebrew.yml` ends with a `runner-gate` job: once every
other job of the run has ended, a job that ran and failed turns the run red as
before, while jobs that only got no runner make it cancel its own run, which
sends no failure mail. `rerun-unacquired.yml` re-runs exactly those jobs, at
most twice; a job that ran and failed is never re-run. If the third attempt
gets no runner either, only the weekly run of `homebrew.yml` fails, so a
shortage that lasts for days sends at most one mail a week. A watcher's run
cancels itself once more instead: what it bumped stays untested on Apple
Silicon until the next weekly run, which tests every formula. A cancelled run
that is still the latest one of its workflow shows in `scripts/status.sh`.

MPF's macOS zips are the one download not taken from upstream directly. MPF
publishes every build under its one `rolling` tag, so a checksum on that URL
would break with MPF's next build. `watch-mpf-rolling` therefore copies the osx
zips of each build it takes to a release of this repository, tag
`mpf-osx-<snapshot>`, before it commits (`scripts/mpf-pins.py mirror`): byte for
byte, checked against the digests MPF's release lists, never overwritten, the
oldest pruned. The formula `mpf` (CLI and Check) and the cask `mpf-gui` name
that copy.

### The texts

A recipe moves and the texts about it stay behind unless something asks. Two
checks do:

- **Every commit** that changes a recipe, `.packit.yaml` or a workflow also
  changes a text a reader sees (this page, the README, `CHANGELOG.md`, the lane
  READMEs, [`descriptions/`](descriptions/README.md)), or says why none needs it
  in a `Docs-unchanged:` trailer. `scripts/docs-gate.py` checks that in the
  `commit-msg` hook and again for every pushed commit in `check-repo.yml`, and
  names the texts that mention each package the commit touches.
- **The texts against the tree and the services** (`scripts/texts-check.py`):
  every package is named in each text of its lanes and every workflow in the
  table below (but a throwaway `*-probe.yml`, which lives on a `wip/` branch
  and goes with it), and no package description (`debian/control`, `%description`)
  names a redumper build or the package's own version, which no bump rewrites
  (in `scripts/lint.sh`); the GitHub, COPR and OBS descriptions equal
  their copies in [`descriptions/`](descriptions/README.md), and every release
  and architecture COPR and OBS build for is named in `CHANGELOG.md` (on every
  push, and in `scripts/status.sh`).

### Bash completion

The completions are generated, not written by hand. `scripts/completions/gen.py`
reads each tool's argument parser in its source, at the revision the Fedora spec
pins (one module per parser in `scripts/completions/`), and writes the same file
to all three lanes: `fedora/<tool>/`, `opensuse/<tool>/` (fetched by raw URL like
the other recipe files) and `ubuntu/<tool>/debian/completions/`, which travels in
`debian.tar.gz`. The watchers and `scripts/bump-pin.sh` regenerate it in the
commit that bumps the version, before `gen-deb.sh` runs. A source the generator
does not recognise stops it with an error instead of a smaller completion; what
the source cannot tell (which text option takes a file name, which values exist
only at run time) is a table in the module. Each file's header says what it
leaves out and why.

`scripts/lint.sh` checks that the three copies are identical, name the revision
their spec pins and are installed by every recipe, and loads each one into a
real bash to answer its smoke lines. `check-repo.yml` regenerates them from the
source and fails when a committed file differs, and so does the pre-commit hook
for a commit that touches the generator or a completion.

### Manpages

A manpage that lists a program's options by hand falls behind the program.
Where the program can print its own list, the package generates that part at
build time from the binary it installs: `mpf-cli(1)` and `mpf-check(1)` take
the OPTIONS section of the page `MPF.CLI man` and `MPF.Check man` print
(`fedora/mpf/mpf-manpage.sh`), `aaru(1)` and `aaru5(1)` the programs' `--help`
(`aaru-manpage.sh`, `aaru5-manpage.sh`). The generator puts the list into a
template (`*.1.in`) that says what the program cannot know: the wrapper, the
configuration file, drive access and the paths of the package.

The mpf generator has no fallback. A binary that does not start in the build
root, a list with fewer than five entries, a page that names no version or is
the other program's: each fails the build. It runs the binary with a throwaway
HOME and invariant globalization, so the build root needs libstdc++ but no ICU.
All three lanes run the same generator on the same templates: `scripts/lint.sh`
compares the copies of the generator, and `scripts/test-mpf-manpage.py` those of
the templates, and runs the generator against a stub binary.

## Build notes per lane

**Tumbleweed on ARM** comes from a second repository,
**`openSUSE_Tumbleweed_ARM`** — Factory's x86_64 and ARM ports are separate OBS
projects, and one repository cannot serve both.

**Redumper-GUI** needs rustc ≥ 1.92 (eframe/egui). Debian 13 clears the floor
through `trixie-backports` (rustc 1.99.1, which OBS builds against — the package's
`Build-Depends: rustc (>= 1.93)` pulls it), Ubuntu 26.04 ships 1.93 and Ubuntu 26.10 1.97.
Ubuntu 24.04 (default 1.75) builds it with the versioned `rustc-1.97`/`cargo-1.97`,
which `debian/control` names as alternatives. Left out: Ubuntu 22.04 (versioned up to
`rustc-1.91`) and Debian 12 (1.63, and its backports carry no rustc). The declared floor is derived per package from
`scripts/rust-targets.tsv`, so it can sit above upstream's minimum.

**ps3dec** needs rustc ≥ 1.88 (upstream's `rust-version`); its declared floor
is 1.91, set by Ubuntu 22.04 and 24.04. Their default rustc is 1.75, so they
build with the versioned `rustc-1.91`/`cargo-1.91`: `debian/control` names them
as alternatives (`cargo (>= 1.91) | cargo-1.91`), and `debian/rules` puts
`/usr/lib/rust-1.91/bin` first on `PATH` when it is installed, which
`scripts/msrv-sync.sh` checks. Left out: Debian 12 (1.63).

**Disc Xplorer** declares no minimum rustc. Its floor is 1.91, set by Ubuntu
22.04 and 24.04, which build it with the versioned `rustc-1.91`/`cargo-1.91`
like ps3dec. Left out: Debian 12 (1.63), and Enterprise Linux 8 and 9, which
have neither WebKitGTK 4.1 nor libsoup 3, not even with EPEL and CRB
(PowerTools on 8), measured on AlmaLinux 8 and 9. Its source tarball keeps
every crate in a `<name>-<version>` directory. Without that,
cargo-vendor-filterer, which leaves out what no Linux build needs, replaced
crates the build needs with empty stubs wherever two versions of a crate were
vendored and the build uses only the older one. `scripts/rust-vendor-tarball.sh`
fails when a crate on the build's dependency graph is a stub, for every tool.

**A new release of a Rust tool can raise its floor** without upstream's own
`rust-version` changing: every crate in the lockfile declares its own (Disc
Xplorer 2.1.17 declares none, and its graph needs 1.89). So the watchers ask
the release's dependency graph for the highest `rust-version` on it
(`scripts/rust-vendor-tarball.sh <tool> <version> --msrv`, via
`scripts/cargo-msrv.py`) and switch off the targets below that
(`scripts/msrv-disable.sh`) before they vendor. The vendoring script then
refuses to pack a tree whose graph needs more than the floor. A crate that
declares no `rust-version` (about a third on Disc Xplorer's graph) is invisible
to this, and still shows up as a failed build.

**Enterprise Linux needs EPEL** at install time: `aaru` and `mpf-gui` need
`libunwind`, and enterprise Linux ships it in EPEL, not in BaseOS/AppStream.
Without EPEL those two are unresolvable and the `mpf` meta-package fails with
them (measured on AlmaLinux 9; the `epel-N` buildroot carries EPEL, which is why
the packages build regardless). The COPR `dnf` plugin itself lives in
`dnf-plugins-core` and is in the base repos. Fedora needs no extra repository.

**MPF on Enterprise Linux 8** cannot compress or read its log archives
(`*_logs.zip`): the library it uses for them (libGrindCore, bundled in MPF)
needs glibc 2.34, and EL8 has 2.28. MPF does not say so. Compressing the logs
leaves an empty archive, and reading one writes every file from it as 0 bytes,
over the logs already in the folder, while MPF reports success (measured on
AlmaLinux 8). MPF reads an archive whenever it lies next to the dump it checks.
The `mpf-check`, `mpf-cli` and `mpf-gui` commands therefore check the glibc at
every start. Below 2.34 they keep log compression off in MPF's config, and the
command-line tools refuse to run MPF on an archive or on a file that has one
next to it. The GUI's own file dialogs are out of their reach: on EL8, do not
check a dump in `mpf-gui` that has a `_logs.zip` next to it. Every other
distribution here has glibc 2.34 or newer.

**One `debian/` recipe serves every Ubuntu and Debian release.** An Ubuntu `.deb`
does not fit Debian, because the ICU runtime carries its soname in the package
name (`libicu70` on jammy vs `libicu72` on bookworm), so the dependency is
resolved from the build root at build time rather than from a table of series.

**macOS:** redumper is upstream's own macOS build, repackaged; DiscImageCreator is
built from source at the same commit as the Linux packages (upstream publishes no
macOS build, and the one MPF bundles is linked against MacPorts). On Intel Macs
Homebrew no longer builds bottles (Tier 3 since September 2026), so every
dependency would compile from source. DiscImageCreator needs none: it builds
with its own makefile, from the part of libarchive it carries, against macOS's
own zlib and frameworks -- not with meson, whose Python pulls in openssl@4 (that
build failed on an Intel Mac in October 2026). MPF (`mpf-cli`, `mpf-check`) is
MPF's own macOS build, repackaged, with `redumper-mpf` (upstream's macOS build at
MPF's pin) and the tap's DiscImageCreator; its wrappers seed MPF's user config
with both, because without one MPF writes its config into the keg, where the
next upgrade drops it. MPF's GUI (`mpf-gui`, a cask) is MPF's own macOS build
too, which is a program, not an app: the cask builds `MPF.app` around it, with
MPF's disc icon and a launcher that seeds the same config as the formula's
wrappers (the two share it). MPF signs its program ad hoc and does not notarize
it; the cask signs the finished app ad hoc and gives every file in it the
quarantine Homebrew put on the program, since an app built after the download
carries none and opened without asking (measured). Its first start is allowed
like Redumper-GUI's, below. Redumper-GUI (`redumper-gui`, a cask) is upstream's own
app, unchanged. It runs only the redumper inside its bundle, which is the build
`redumper-rgui` pins on Linux; `homebrew.yml` checks that build against the pin,
and `depends_on` against the macOS that redumper needs (12; the app itself says
11). Apple has not notarized the app, and the cask leaves macOS's quarantine on
it, so its first start has to be allowed once in System Settings with an
administrator's password (measured on macOS 26.5.2). Disc Xplorer
(`disc-xplorer`, a cask) is upstream's own app as well, with the build
`redumper-dx` pins on Linux inside. The app starts that redumper with
`DYLD_LIBRARY_PATH` on the app's own lib folder, because the binary looks for
its libc++ in a folder the app does not have (started without it, dyld stops;
measured). `homebrew.yml` starts it the same way and checks it against the pin,
and `depends_on` against the newest macOS the app's programs need (12, the
redumper's; the app's own program says 11). It is for Apple silicon only:
upstream dropped its Intel build in 2.2.1, so the cask says `depends_on arch:
:arm64`, and on the Intel runner `homebrew.yml` checks that Homebrew refuses
it. Its first start is
allowed the same way (measured on macOS 26.5.2). Unlike the Linux packages it
updates itself when asked to, so the cask says `auto_updates` and `brew
upgrade` leaves it to the app. Aaru (`aaru`) is
upstream's own macOS build of v6, repackaged, for image
files only: its device layer does not support macOS
(`aaru device list` fails there, measured on both architectures). On
image files it works: on macOS 26.5 (Intel), installed from the tap, it read an
ISO 9660 and a FAT12 floppy image, listed and extracted their files byte for
byte, and converted both to AaruFormat with the same checksum. Its
`brew test` answers Aaru's first-run privacy questions in a throwaway settings
file, because without a terminal that first run ends every command with exit
code 12. Not available on macOS: `aaru5` (Aaru 5.4 has no macOS device layer
either, and its macOS builds are unsigned), dreamdump (Linux and Windows only),
and floppy dumping with a USB floppy drive (no tool reaches one there).
Greaseweazle (`greaseweazle`) is built from the same source tarball as the
Linux packages, with the same patch, into a virtualenv of Homebrew's Python
that sees no site-packages but its own and certifi's; its `brew test` converts the same test
images to flux and back. Whether a plain user reaches the adapter on macOS
has not been measured yet.

## Layout

```
.
├── .packit.yaml            # Packit config: one COPR build job per package (Fedora / EPEL)
├── .github/workflows/      # watchers, OBS and COPR safety nets, Homebrew CI, repo checks
├── .githooks/              # pre-commit: proof ledger + lint; commit-msg: the docs gate
├── Formula/                # Homebrew tap, one formula per command-line tool
├── Casks/                  # Homebrew tap, apps (mpf-gui, redumper-gui, disc-xplorer)
├── fedora/<tool>/          # RPM spec + what it ships besides upstream's files
├── ubuntu/<tool>/debian/   # Debian-format recipe, for Debian AND Ubuntu
├── opensuse/<tool>/        # OBS lane: openSUSE spec + generated .dsc, debian.tar.gz, _service
├── scripts/                # build trigger, generators, linters, health checks and their tests
├── proofs/                 # drive-access measurements the proof ledger points to
├── docs/                   # this page, drive-access.md, descriptions/ (the GitHub, COPR and OBS texts)
├── CHANGELOG.md            # packages, distributions and architectures added or dropped, by date
└── LICENSE                 # MIT (recipes only; tools keep their own licenses)
```

`fedora/<tool>/` holds the spec and what it ships besides upstream's files:
handwritten or generated manpages, desktop entries and icons for the GUIs, udev
rules for floppy access, and the watcher's record of the last upstream release
it saw (`.upstream-tag`, `.rolling-sha`).

The workflows in `.github/workflows/`:

| workflow | what it does |
|---|---|
| `watch-redumper-releases.yml` | hourly watcher for redumper's `b<N>` tags |
| `watch-mpf-rolling.yml` | hourly watcher for MPF's rolling tag; mirrors its macOS zips for the formula and the cask |
| `watch-dic-releases.yml` | hourly watcher for DiscImageCreator master commits and its three helpers |
| `watch-aaru-releases.yml` | hourly watcher for Aaru's stable v6 releases |
| `watch-protectionscan.yml` | hourly watcher for BinaryObjectScanner releases; pins the ProtectionScan zips |
| `watch-ciderpress2.yml` | hourly watcher for CiderPress II releases; pins the cp2 zips |
| `watch-ps3dec.yml` | hourly watcher for ps3dec releases; vendors its crates |
| `watch-greaseweazle.yml` | hourly watcher for Greaseweazle releases; vendors its dependencies and keeps them current, and the formula's PyPI resources |
| `watch-redumper-gui.yml` | hourly watcher for Redumper-GUI releases and its redumper pin |
| `watch-disc-xplorer.yml` | hourly watcher for Disc Xplorer releases and its redumper pin; vendors its crates |
| `watch-consumer-pins.yml` | follows the builds MPF bundles (`redumper-mpf`, `aaru5`, `dreamdump`) |
| `watch-distro-lifecycle.yml` | reports distro releases that OBS does not build for yet, and EPEL majors COPR builds that `rust-targets.tsv` has no row for |
| `obs-trigger.yml` | asks OBS to re-read the recipes (after every bump, and daily) |
| `copr-reconcile.yml` | re-pushes a COPR trigger that got lost, and is red when a schedule stopped firing (every six hours) |
| `obs-health.yml` | red when an OBS build fails, OBS falls behind `main` or a published repository behind OBS, and when a schedule stopped firing (every six hours) |
| `homebrew.yml` | builds and tests every formula, installs and starts every cask, on Apple Silicon and Intel (a cask for Apple silicon only must be refused on Intel); red when a cask has missed an upstream release for 72 hours or more |
| `rerun-unacquired.yml` | re-runs a macOS job GitHub found no runner for |
| `check-repo.yml` | repository checks (lint, proof ledger, Rust floor, the docs gate, the live texts, ...) on every push, after every commit a watcher pushes (the watcher calls it), and every six hours for the live texts |

The Debian-format recipes live in `ubuntu/` — see [`ubuntu/README.md`](../ubuntu/README.md).
One recipe serves Debian AND Ubuntu; the directory name predates the Debian targets:

```
ubuntu/<tool>/debian/         # debian/control, debian/rules, debian/changelog
```

`opensuse/<tool>/` is the OBS lane, and it delivers openSUSE, Debian **and**
Ubuntu:

```
opensuse/<tool>/
├── <tool>.spec               # reuses the Fedora spec's %if 0%{?suse_version} branches
├── <tool>.dsc                # debtransform template   ┐
├── debian.tar.gz             # debian/ minus changelog ├─ generated: scripts/obs/gen-deb.sh
└── _service                  # tells OBS what to fetch ┘
```

The `.deb` side reuses `ubuntu/<tool>/debian/` unchanged — there is no second
recipe. OBS assembles the Debian source package at build time from the `.dsc`,
and fetches every input itself, so git stays the single source of truth for both
halves. The three generated files are checked against the recipe by
`scripts/status.sh`: drift between them does not fail a build, it corrupts one
silently.

**No `.orig` tarball is assembled anywhere, and nothing is re-hosted.** A Debian
source package takes one orig tarball and the build root has no network, which
looks like it forces someone to pre-assemble and host a merged archive. It does
not: `DEBTRANSFORM-TAR` names the first upstream archive and `DEBTRANSFORM-FILES`
the rest — the `.dsc`'s answer to an RPM spec's `Source1:`/`Source2:` — and
`debian/rules` unpacks them in the build root exactly as `%prep` does (aaru's
source tarball, mpf's CLI and GUI zips, dic's three sibling projects). OBS has
already downloaded those files for the RPM, so the `.rpm` and the `.deb` are built
from the same upstream bytes, fetched once.

`scripts/obs/test-deb.sh <image> <tool>` replays that chain locally before a push
— including `dpkg-buildpackage` **without** `-b`, which is what OBS runs. A gate
milder than the build farm is not a gate.

Each distro folder uses that distro's native tooling conventions — no custom
abstraction layer on top.

## Versioning convention

All RPMs in this repo follow one convention:

- **Stable upstream tags**: bare Version + simple Release-N
  (e.g. `<name>-<upstream-tag>-N`)
- **Pre-releases / rolling snapshots**: `<base>~<extra>` Version + bare-N Release
  (e.g. `<name>-<upstream-base>~<pre-release-or-snapshot>-N`)
- **Iteration counter** (`-1`, `-2`, …) is always the last NEVRA segment
- **Epoch** stays at 0 (implicit) across the board — no `1:` prefix on any package

The tilde sorts before any other character in RPM version comparison, so
pre-releases automatically rank below stable bumps without needing any
clever `0.<N>.alpha.<M>` Release tricks.

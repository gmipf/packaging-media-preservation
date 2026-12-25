# Disc Xplorer for macOS: upstream's own zipped app, unchanged. The app carries
# the redumper build it was released with (Contents/MacOS/redumper, its libc++ in
# Contents/Resources/lib) and dumps with that one, so the pin the Linux lanes keep
# as the package redumper-dx is already inside the app.
#
# The version follows fedora/disc-xplorer/disc-xplorer.spec (scripts/brew-sync.py):
# watch-disc-xplorer bumps every lane in one commit.
#
# Apple silicon only: upstream dropped its Intel build in 2.2.1 (commit 3738fc3b,
# "Drop Intel Mac builds"), so a release has one macOS zip, the ARM one.
#
# Upstream signs the app ad hoc, not with an Apple developer certificate, and does
# not notarize it. This cask leaves macOS's quarantine on it, so the first start
# has to be allowed once in System Settings, with an administrator's password
# (measured on macOS 26.5.2; see the caveats). Homebrew stopped offering a way
# around that check (--no-quarantine) in 5.0.
#
# The app updates itself: at start it asks upstream for a newer release and
# offers to install it over itself. The Linux lanes patch that out; here the app
# is upstream's, so the cask says auto_updates and `brew upgrade` leaves it to the
# app (`brew upgrade --greedy` takes this cask's version anyway).
cask "disc-xplorer" do
  version "2.2.10"
  sha256 "e131eb2c6c057220f8c7e2c3ddda7e1a1b4177a6ea21995c256aacdcd45aad51"

  url "https://github.com/whatever-industries/disc-xplorer/releases/download/v#{version}/Disc.Xplorer_macOS_ARM_v#{version}.zip"
  name "Disc Xplorer"
  desc "Browse, extract and convert disc images, and dump discs with redumper"
  homepage "https://github.com/whatever-industries/disc-xplorer"

  auto_updates true
  # The bundled redumper needs macOS 12 (its LC_BUILD_VERSION minos); the app
  # itself and its Info.plist ask for less (11.0), so homebrew.yml compares this
  # line with the programs in the app.
  depends_on arch: :arm64
  depends_on macos: :monterey

  app "Disc Xplorer.app"

  # The app's only traces in the home folder: its web view's cache and storage,
  # which holds its settings too (measured after Quit, macOS 26.5.2).
  zap trash: [
    "~/Library/Caches/com.jaguar.optical-disc-explorer",
    "~/Library/WebKit/com.jaguar.optical-disc-explorer",
  ]

  caveats <<~EOS
    Disc Xplorer is not notarized by Apple, so macOS refuses to open it at
    first. Allow it once under System Settings > Privacy & Security >
    "Open Anyway"; macOS then asks for an administrator's name and password.
  EOS
end

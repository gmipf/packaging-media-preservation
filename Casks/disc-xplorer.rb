# Disc Xplorer for macOS: upstream's own zipped app, unchanged. The app carries
# the redumper build it was released with (Contents/MacOS/redumper, its libc++ in
# Contents/Resources/lib) and dumps with that one, so the pin the Linux lanes keep
# as the package redumper-dx is already inside the app.
#
# The version follows fedora/disc-xplorer/disc-xplorer.spec (scripts/brew-sync.py):
# watch-disc-xplorer bumps every lane in one commit.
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
  arch arm: "ARM", intel: "x64"

  version "2.1.17"
  sha256 arm:   "6c3474be2c24bc1798f76083b4adaa366032f998fe0e2344f8512e2acff978af",
         intel: "92a2f0f17b3d441d6cd9031da57d89454556e57708564c4f48f12333449e0bce"

  url "https://github.com/whatever-industries/disc-xplorer/releases/download/v#{version}/Disc.Xplorer_macOS_#{arch}_v#{version}.zip"
  name "Disc Xplorer"
  desc "Browse, extract and convert disc images, and dump discs with redumper"
  homepage "https://github.com/whatever-industries/disc-xplorer"

  auto_updates true
  # The bundled redumper needs macOS 12 (its LC_BUILD_VERSION minos); the app
  # itself and its Info.plist ask for less (11.0 on Apple silicon, 10.13 on
  # Intel), so homebrew.yml compares this line with the programs in the app.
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

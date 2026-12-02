# Redumper GUI for macOS: upstream's own disk image, unchanged. The app carries
# the redumper build it was released with (Contents/MacOS/redumper, next to the
# GUI, with its libc++ in Contents/lib) and runs only that one: it looks for
# redumper in its own folder. So the pin the Linux lanes keep as the package
# redumper-rgui is already inside the app.
#
# The version follows fedora/redumper-gui/redumper-gui.spec (scripts/brew-sync.py):
# watch-redumper-gui bumps every lane in one commit.
#
# Upstream signs the app ad hoc, not with an Apple developer certificate, and does
# not notarize it. This cask leaves macOS's quarantine on it, so the first start
# has to be allowed once in System Settings, with an administrator's password
# (measured on macOS 26.5.2; see the caveats). Homebrew stopped offering a way
# around that check (--no-quarantine) in 5.0.
cask "redumper-gui" do
  arch arm: "arm64", intel: "x64"

  version "1.2.0"
  sha256 arm:   "91347eb886ae8515ee1dcf3a56641ecd1081d927612e5bca9aa9ee0b897dcdef",
         intel: "7f285344acf6590a9e07554779ab4ad24531b1146335ca30c92b94f7b042918e"

  url "https://github.com/Deterous/Redumper-GUI/releases/download/v#{version}/Redumper-GUI-macOS-#{arch}.dmg"
  name "Redumper GUI"
  desc "Graphical front end for the redumper disc dumper"
  homepage "https://github.com/Deterous/Redumper-GUI"

  # The bundled redumper needs macOS 12 (its LC_BUILD_VERSION minos). The 11.0 in
  # the app's Info.plist is the GUI's own minimum, not the dumper's, so
  # homebrew.yml compares this line with the redumper binary instead.
  depends_on macos: :monterey

  app "Redumper GUI.app"

  # The app's only trace in the home folder: its settings (app.ron). No saved
  # window state, preferences or caches (measured after Quit, macOS 26.5.2).
  zap trash: "~/Library/Application Support/Redumper-GUI"

  caveats <<~EOS
    Redumper GUI is not notarized by Apple, so macOS refuses to open it at
    first. Allow it once under System Settings > Privacy & Security >
    "Open Anyway"; macOS then asks for an administrator's name and password.
  EOS
end

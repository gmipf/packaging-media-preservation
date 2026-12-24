# MPF for macOS: its GUI (MPF.Avalonia), MPF's own osx build, made into an app.
#
# MPF publishes every build under one moving `rolling` tag, so a checksum on
# MPF's own download would break with its next build. watch-mpf-rolling copies
# the osx zips of each build it takes, byte for byte, to a release of the tap's
# repository (tag mpf-osx-<snapshot>), and the url names that copy, as
# Formula/mpf.rb does. The version is "<MPF version>,<snapshot>"; the url takes
# the release from its second part. Both follow fedora/mpf/mpf.spec
# (scripts/brew-sync.py), so every lane moves in one commit.
#
# The zip holds MPF's program, not an app. The steps below build MPF.app around
# it: an Info.plist, MPF's disc icon from this tap (fedora/mpf/mpf-512.png), and
# a launcher that, like mpf-cli, first seeds MPF's config once with the dumpers
# of this tap: redumper-mpf, the build MPF is pinned to, and discimagecreator.
# The paths are absolute: an app started from the Finder does not have
# Homebrew's bin on its PATH. The zip's own copies of Aaru, DiscImageCreator and
# redumper (Programs/) stay in the Caskroom, unused.
#
# MPF signs its program ad hoc, not with an Apple developer certificate, and
# does not notarize it. The steps sign the finished app ad hoc and give every
# file in it the quarantine Homebrew put on the program: an app built after the
# download carries none by itself, and opened without asking (measured). So the
# first start has to be allowed once in System Settings, with an
# administrator's password (measured on macOS 26.5.2; see the caveats).
cask "mpf-gui" do
  arch arm: "arm64", intel: "x64"

  version "3.12.0,20261224232208.dd92bbb6"
  sha256 arm:   "e7a820af1fd4d0332539d71e19c7e324880950f3ceb8ad46622f6be2ca51b3f3",
         intel: "057ce75c44d7123f4c12b7ba7696b0a03bd43c52502a753574b2ad897da635bd"

  url "https://github.com/gmipf/packaging-media-preservation/releases/download/mpf-osx-#{version.csv.second}/MPF.Avalonia_net11.0_osx-#{arch}_debug.zip"
  name "MPF"
  desc "Media Preservation Frontend: dump discs for redump.info"
  homepage "https://github.com/SabreTools/MPF"

  # livecheck would read the version from the mirror's tags, which carry the
  # snapshot only, and report a difference. The check against upstream in
  # homebrew.yml (scripts/cask-lag.py) names this cask as its exception.
  livecheck do
    skip "watch-mpf-rolling moves the version with every MPF build it takes"
  end

  # The dumpers the launcher points MPF at.
  depends_on formula: [
    "gmipf/media-preservation/discimagecreator",
    "gmipf/media-preservation/redumper-mpf",
  ]
  # MPF's program needs macOS 14 (its LC_BUILD_VERSION minos). homebrew.yml
  # compares this line and the Info.plist's LSMinimumSystemVersion with it.
  depends_on macos: :sonoma

  app "MPF.app"

  preflight_steps do
    mkdir_p "MPF.app/Contents/MacOS"
    mkdir_p "MPF.app/Contents/Resources"
    move "MPF", "MPF.app/Contents/MacOS/MPF"
    write_file "MPF.app/Contents/MacOS/mpf-gui", <<~SH
      #!/bin/bash
      config_dir="$HOME/Library/Application Support/mpf"
      if [ -n "$HOME" ] && [ ! -s "$config_dir/config.json" ]; then
        mkdir -p "$config_dir" && cat > "$config_dir/config.json" <<JSON
      {
        "RedumperPath": "{{HOMEBREW_PREFIX}}/opt/redumper-mpf/bin/redumper-mpf",
        "DiscImageCreatorPath": "{{HOMEBREW_PREFIX}}/opt/discimagecreator/bin/discimagecreator",
        "DefaultOutputPath": "$HOME/ISO"
      }
      JSON
      fi
      exec "$(dirname "$0")/MPF" "$@"
    SH
    set_permissions "MPF.app/Contents/MacOS/mpf-gui", "0755"
    write_file "MPF.app/Contents/Info.plist", <<~XML
      <?xml version="1.0" encoding="UTF-8"?>
      <!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
      <plist version="1.0">
      <dict>
        <key>CFBundleDevelopmentRegion</key>
        <string>en</string>
        <key>CFBundleExecutable</key>
        <string>mpf-gui</string>
        <key>CFBundleIconFile</key>
        <string>MPF</string>
        <key>CFBundleIdentifier</key>
        <string>io.github.gmipf.packaging-media-preservation.mpf-gui</string>
        <key>CFBundleInfoDictionaryVersion</key>
        <string>6.0</string>
        <key>CFBundleName</key>
        <string>MPF</string>
        <key>CFBundlePackageType</key>
        <string>APPL</string>
        <key>LSMinimumSystemVersion</key>
        <string>14.0</string>
        <key>NSHighResolutionCapable</key>
        <true/>
      </dict>
      </plist>
    XML
    # The app carries MPF's version, without the snapshot (the step templates
    # know no version.csv).
    run "/bin/sh",
        args: ["-c",
               'set -eu; v="${1%%,*}"; ' \
               '/usr/bin/plutil -insert CFBundleShortVersionString -string "$v" "$2"; ' \
               '/usr/bin/plutil -insert CFBundleVersion -string "$v" "$2"',
               "sh", "{{version}}", "{{staged_path}}/MPF.app/Contents/Info.plist"]
    # The icon comes from this tap: no step template names the tap, the step
    # environment does.
    run "/bin/sh",
        args: ["-c",
               "set -eu; /usr/bin/sips -s format icns " \
               '"$HOMEBREW_LIBRARY/Taps/gmipf/homebrew-media-preservation/fedora/mpf/mpf-512.png" --out "$1"',
               "sh", "{{staged_path}}/MPF.app/Contents/Resources/MPF.icns"]
    run "/usr/bin/codesign", args: ["--force", "--sign", "-", "{{staged_path}}/MPF.app"]
    run "/bin/sh",
        args: ["-c",
               'q=$(/usr/bin/xattr -p com.apple.quarantine "$1/Contents/MacOS/MPF") || exit 0; ' \
               '/usr/bin/xattr -w -r com.apple.quarantine "$q" "$1"',
               "sh", "{{staged_path}}/MPF.app"]
  end

  # .NET unpacks MPF's native libraries there, one folder per MPF build
  # (measured). MPF's config stays: mpf-cli of the formula mpf reads it too.
  zap trash: "~/.net/MPF"

  caveats <<~EOS
    MPF is not notarized by Apple, so macOS refuses to open it at first.
    Allow it once under System Settings > Privacy & Security >
    "Open Anyway"; macOS then asks for an administrator's name and password.

    MPF keeps its settings in
      ~/Library/Application Support/mpf/config.json
    which mpf-cli of the formula mpf reads too. Whichever starts first
    writes it, pointing MPF at redumper-mpf and discimagecreator from this
    tap.
    Aaru does not reach drives on macOS.
  EOS
end

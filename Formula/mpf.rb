# MPF for macOS: mpf-cli and mpf-check, MPF's own osx builds, repackaged.
#
# MPF publishes every build under one moving `rolling` tag, so a checksum on
# MPF's own download would break with its next build. watch-mpf-rolling copies
# the osx zips of each build it takes, byte for byte, to a release of the tap's
# repository (tag mpf-osx-<snapshot>) before it bumps this formula, and the
# resources below name that copy. The url is MPF's source archive at the same
# commit -- it carries the LICENSE and README the zips lack.
#
# Version, commit and file names follow fedora/mpf/mpf.spec and
# fedora/mpf/.rolling-sha (scripts/brew-sync.py), so every lane moves in one
# commit.
#
# MPF reads ~/Library/Application Support/mpf/config.json when it exists and
# otherwise writes a config next to its binary, inside this keg, where the next
# upgrade drops it. So bin/mpf-cli and bin/mpf-check first seed the user config,
# once, with the dumpers of this tap: redumper-mpf, the build MPF is pinned to
# (never the rolling redumper), and discimagecreator. The paths are absolute:
# a program started from the Finder does not have Homebrew's bin on its PATH.
# The zips also carry MPF's own copies of Aaru, DiscImageCreator and redumper
# (Programs/); they are not installed.
class Mpf < Formula
  desc "Media Preservation Frontend: dump discs for redump.info (CLI and Check)"
  homepage "https://github.com/SabreTools/MPF"
  url "https://github.com/SabreTools/MPF/archive/764ca885920a657aa959421cf1329c549f205150.tar.gz"
  version "4.0.0-20261225131828.764ca885"
  sha256 "7a498dfe668ed5dbfa24e6d4e04b8352306d6e1265edd454c52790f8f05a4fa6"
  license "MIT"

  depends_on "gmipf/media-preservation/discimagecreator"
  depends_on "gmipf/media-preservation/redumper-mpf"
  depends_on macos: :sonoma

  resource "cli" do
    on_arm do
      url "https://github.com/gmipf/packaging-media-preservation/releases/download/mpf-osx-20261225131828.764ca885/MPF.CLI_net11.0_osx-arm64_debug.zip"
      sha256 "54e08af7f4846d0db824ba9d4427df8fc90121f4334416d2166fb9ef4c079874"
    end
    on_intel do
      url "https://github.com/gmipf/packaging-media-preservation/releases/download/mpf-osx-20261225131828.764ca885/MPF.CLI_net11.0_osx-x64_debug.zip"
      sha256 "96a12b6839101c6105f3a04a14c6f80e2e5e8145a827b7072d1a02bcf469f7f1"
    end
  end

  resource "check" do
    on_arm do
      url "https://github.com/gmipf/packaging-media-preservation/releases/download/mpf-osx-20261225131828.764ca885/MPF.Check_net11.0_osx-arm64_debug.zip"
      sha256 "768b2bc2ccc9dc9d0085680a4bcc73096e26d6fc746a046f789661415311d392"
    end
    on_intel do
      url "https://github.com/gmipf/packaging-media-preservation/releases/download/mpf-osx-20261225131828.764ca885/MPF.Check_net11.0_osx-x64_debug.zip"
      sha256 "4aeaa4f00d33e9570021c46c5d9869cb3093542441898ee2711c5178b5b0c166"
    end
  end

  def install
    resource("cli").stage { libexec.install "MPF.CLI" }
    resource("check").stage { libexec.install "MPF.Check" }

    redumper = formula_opt_bin("gmipf/media-preservation/redumper-mpf")/"redumper-mpf"
    dic = formula_opt_bin("gmipf/media-preservation/discimagecreator")/"discimagecreator"
    {
      "mpf-cli"   => "MPF.CLI",
      "mpf-check" => "MPF.Check",
    }.each do |name, target|
      (bin/name).write <<~SH
        #!/bin/bash
        config_dir="$HOME/Library/Application Support/mpf"
        if [ -n "$HOME" ] && [ ! -s "$config_dir/config.json" ]; then
          mkdir -p "$config_dir" && cat > "$config_dir/config.json" <<JSON
        {
          "RedumperPath": "#{redumper}",
          "DiscImageCreatorPath": "#{dic}",
          "DefaultOutputPath": "$HOME/ISO"
        }
        JSON
        fi
        exec "#{opt_libexec}/#{target}" "$@"
      SH
      (bin/name).chmod 0755
    end
  end

  def caveats
    <<~EOS
      MPF keeps its settings in
        ~/Library/Application Support/mpf/config.json
      The first run of mpf-cli or mpf-check writes it, pointing MPF at
      redumper-mpf and discimagecreator from this tap; MPF then asks you to
      check it and run again. Name the drive by its BSD name, as
      `diskutil list` shows it:
        mpf-cli PC -t CD -u redumper -d disk4 -f ~/ISO/game/game.bin
      Aaru does not reach drives on macOS.
    EOS
  end

  test do
    ENV["HOME"] = testpath
    mpfver, snapshot = version.to_s.split("-", 2)
    commit = snapshot.split(".").last
    assert_match "#{mpfver}-#{commit}", shell_output("#{bin}/mpf-cli version")
    assert_match "#{mpfver}-#{commit}", shell_output("#{bin}/mpf-check version")
    config = (testpath/"Library/Application Support/mpf/config.json").read
    assert_match formula_opt_bin("gmipf/media-preservation/redumper-mpf").to_s, config
  end
end

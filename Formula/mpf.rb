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
  url "https://github.com/SabreTools/MPF/archive/51bd9a3fedd94b04e6911d71e7cea9040d80941c.tar.gz"
  version "3.12.0-20261201190327.51bd9a3f"
  sha256 "f6132bcc7d0b51698605f62a03abc428e7863412b7bc3682e0431619f0dffdb8"
  license "MIT"

  depends_on "gmipf/media-preservation/discimagecreator"
  depends_on "gmipf/media-preservation/redumper-mpf"
  depends_on :macos

  resource "cli" do
    on_arm do
      url "https://github.com/gmipf/packaging-media-preservation/releases/download/mpf-osx-20261201190327.51bd9a3f/MPF.CLI_net11.0_osx-arm64_debug.zip"
      sha256 "7a62a9d47cacbd790ee8fa3dd3fa44b1cf24b1a21b9b9d7afd0e84d740d3d900"
    end
    on_intel do
      url "https://github.com/gmipf/packaging-media-preservation/releases/download/mpf-osx-20261201190327.51bd9a3f/MPF.CLI_net11.0_osx-x64_debug.zip"
      sha256 "6397e958a86119b141f6d6fd20ab30ccb66b5c31fce3c4050000606e03312254"
    end
  end

  resource "check" do
    on_arm do
      url "https://github.com/gmipf/packaging-media-preservation/releases/download/mpf-osx-20261201190327.51bd9a3f/MPF.Check_net11.0_osx-arm64_debug.zip"
      sha256 "3908230cf1b150db59888add2ea30a49d474132f81e0c161767d67a6bdbb3a60"
    end
    on_intel do
      url "https://github.com/gmipf/packaging-media-preservation/releases/download/mpf-osx-20261201190327.51bd9a3f/MPF.Check_net11.0_osx-x64_debug.zip"
      sha256 "65db4fcd19145eba91acbbfbc767774c3158d918a0764392b21e6d624b917ca2"
    end
  end

  def install
    resource("cli").stage { libexec.install "MPF.CLI" }
    resource("check").stage { libexec.install "MPF.Check" }

    redumper = Formula["gmipf/media-preservation/redumper-mpf"].opt_bin/"redumper-mpf"
    dic = Formula["gmipf/media-preservation/discimagecreator"].opt_bin/"discimagecreator"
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
    assert_match "#{mpfver}-#{snapshot.split(".").last}", shell_output("#{bin}/mpf-cli version")
    config = (testpath/"Library/Application Support/mpf/config.json").read
    assert_match Formula["gmipf/media-preservation/redumper-mpf"].opt_bin.to_s, config
  end
end

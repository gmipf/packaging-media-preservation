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
  url "https://github.com/SabreTools/MPF/archive/f1d6677000729d4f699fbf0c10f0ecd211eaa209.tar.gz"
  version "3.12.0-20261201235754.f1d66770"
  sha256 "5c451fcaeeda002df1947fd4c494d9e9444ff9d2b0a1e6a0e16f4f2ffe2504f2"
  license "MIT"

  depends_on "gmipf/media-preservation/discimagecreator"
  depends_on "gmipf/media-preservation/redumper-mpf"
  depends_on :macos

  resource "cli" do
    on_arm do
      url "https://github.com/gmipf/packaging-media-preservation/releases/download/mpf-osx-20261201235754.f1d66770/MPF.CLI_net11.0_osx-arm64_debug.zip"
      sha256 "9bf351dd34e3bce94dd37d43e35ec11d8fb0797884ba817275b6c2aa82bf20c5"
    end
    on_intel do
      url "https://github.com/gmipf/packaging-media-preservation/releases/download/mpf-osx-20261201235754.f1d66770/MPF.CLI_net11.0_osx-x64_debug.zip"
      sha256 "dcfe6b86ae301d51e85f946f3ea19182f4a8270e1b2ddb85840cedae2286c285"
    end
  end

  resource "check" do
    on_arm do
      url "https://github.com/gmipf/packaging-media-preservation/releases/download/mpf-osx-20261201235754.f1d66770/MPF.Check_net11.0_osx-arm64_debug.zip"
      sha256 "af2e83b826519e46a8b7ade850ebe0e393f4100ba2b07dd585024809f1faad2d"
    end
    on_intel do
      url "https://github.com/gmipf/packaging-media-preservation/releases/download/mpf-osx-20261201235754.f1d66770/MPF.Check_net11.0_osx-x64_debug.zip"
      sha256 "4f375883d20af6d126bec1c6775e7974bca434714f01162d1eb23b240260e379"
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
    assert_match "#{mpfver}-#{snapshot.split(".").last}", shell_output("#{bin}/mpf-cli version")
    config = (testpath/"Library/Application Support/mpf/config.json").read
    assert_match formula_opt_bin("gmipf/media-preservation/redumper-mpf").to_s, config
  end
end

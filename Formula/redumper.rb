# redumper for macOS: upstream's own release build, repackaged. It ships its own
# libc++ in lib/ and finds it through RPATH @executable_path/../lib, so bin/ and
# lib/ stay together under libexec, and bin/redumper is a script that execs the
# real file (a symlink would hand the loader the wrong @executable_path).
#
# Homebrew allows no per-architecture url in a formula, only a per-architecture
# resource. So the url is the source tarball of the same tag -- it carries the
# LICENSE and README the binary zips lack, and Homebrew installs both -- and
# the binary comes from the resource for this machine.
#
# The build number follows fedora/redumper/redumper.spec: the same watcher bumps
# every lane in one commit.
class Redumper < Formula
  desc "Low-level byte-perfect CD disc dumper"
  homepage "https://github.com/superg/redumper"
  url "https://github.com/superg/redumper/archive/refs/tags/b789.tar.gz"
  sha256 "19cf89d1f3985c71cdf0d56ea5792c1f1261449bbea00a46ce411164b1199f57"
  license "GPL-3.0-only"

  depends_on macos: :monterey

  resource "binary" do
    on_arm do
      url "https://github.com/superg/redumper/releases/download/b789/redumper-b789-macos-arm64.zip"
      sha256 "bee518b0a0953ebaa44dda1ab563162592ca1bdd0e9a9405442cc62a76229c77"
    end
    on_intel do
      url "https://github.com/superg/redumper/releases/download/b789/redumper-b789-macos-x64.zip"
      sha256 "e6012d3383e24517858697582b0dbe2b1d1593c6b0e8c6085d4c7f50ef8953aa"
    end
  end

  def install
    resource("binary").stage do
      libexec.install "bin", "lib"
    end
    bin.write_exec_script libexec/"bin/redumper"
  end

  def caveats
    <<~EOS
      Name the drive by its BSD name, as `diskutil list` shows it:
        redumper disc --drive=disk4
      (not /dev/disk4). Neither root nor an administrator account is needed.
      For "failed to create service plugin interface ... resource shortage",
      see the macOS section of redumper's README.
    EOS
  end

  test do
    assert_match "build: b#{version}", shell_output("#{bin}/redumper --version")
  end
end

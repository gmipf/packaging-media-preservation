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
  url "https://github.com/superg/redumper/archive/refs/tags/b787.tar.gz"
  sha256 "fcc3f51a68e84b731baaac870b36329f2a00e8d5bbc6260094f58289c966d0dc"
  license "GPL-3.0-only"

  depends_on macos: :monterey

  resource "binary" do
    on_arm do
      url "https://github.com/superg/redumper/releases/download/b787/redumper-b787-macos-arm64.zip"
      sha256 "95f246ef21512c07f7358cbdfdb20bf6ff1a8d75563544c49c5355bf8fa2712e"
    end
    on_intel do
      url "https://github.com/superg/redumper/releases/download/b787/redumper-b787-macos-x64.zip"
      sha256 "836d4843d4b3d75bedf7382e2d2983ab04b76d1400e99d26213f1711fa45e158"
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

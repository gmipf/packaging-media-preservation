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
  url "https://github.com/superg/redumper/archive/refs/tags/b778.tar.gz"
  sha256 "cf9aa9ff32eaac8c428b8398bfc3d44dfbe3f8e09cf7c13ab55a9608f143fbcc"
  license "GPL-3.0-only"

  depends_on macos: :monterey

  resource "binary" do
    on_arm do
      url "https://github.com/superg/redumper/releases/download/b778/redumper-b778-macos-arm64.zip"
      sha256 "5a0d6f23c2d58c23018718c2d6a087e8be6471ae38f5d1f60941169415aebba1"
    end
    on_intel do
      url "https://github.com/superg/redumper/releases/download/b778/redumper-b778-macos-x64.zip"
      sha256 "6f75dbf073d7551f60659818baf4c7f90b423c16bc8e8a3eb559ebe28531ca93"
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

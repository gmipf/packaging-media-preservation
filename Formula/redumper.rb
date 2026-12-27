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
  url "https://github.com/superg/redumper/archive/refs/tags/b792.tar.gz"
  sha256 "108d73e0765a32c8a8748f5593d660656d1e0d94c74c3f076c0979975dc9261d"
  license "GPL-3.0-only"

  depends_on macos: :monterey

  resource "binary" do
    on_arm do
      url "https://github.com/superg/redumper/releases/download/b792/redumper-b792-macos-arm64.zip"
      sha256 "098c0de21b3c22410b949a9bb66be20cb83ed307653ad86cf9de99a3d45b83f0"
    end
    on_intel do
      url "https://github.com/superg/redumper/releases/download/b792/redumper-b792-macos-x64.zip"
      sha256 "4493770ad33d0637c0ed36f2d6bb6b6501cb068a5744780b5264c3e7acdfacc2"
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

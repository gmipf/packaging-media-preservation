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
  url "https://github.com/superg/redumper/archive/refs/tags/b785.tar.gz"
  sha256 "7fd43f01bb2b1d91c4a431ecc38a42276d6d8d19b8d872528d12f9167a12fba2"
  license "GPL-3.0-only"

  depends_on macos: :monterey

  resource "binary" do
    on_arm do
      url "https://github.com/superg/redumper/releases/download/b785/redumper-b785-macos-arm64.zip"
      sha256 "7b251a00b3c7a7656f77da90aa1d9b008827f3fff6db5521c1a4fcf617fe75ad"
    end
    on_intel do
      url "https://github.com/superg/redumper/releases/download/b785/redumper-b785-macos-x64.zip"
      sha256 "9a653afbe474ea78e02c6185216520c1ff00127333e09b02821d46496cdd5227"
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

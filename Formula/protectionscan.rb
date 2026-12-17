# ProtectionScan for macOS: upstream's own osx release build, repackaged.
#
# Homebrew allows no per-architecture url in a formula, only a per-architecture
# resource. So the url is BinaryObjectScanner's source archive of the same tag
# -- it carries the LICENSE and README the zips lack -- and the program comes
# from the resource for this machine: one self-contained .NET executable.
#
# The release follows fedora/protectionscan/protectionscan.spec
# (scripts/brew-sync.py): one watcher bumps every lane in one commit.
class Protectionscan < Formula
  desc "Find copy protection, DRM and packers in files and folders"
  homepage "https://github.com/SabreTools/BinaryObjectScanner"
  url "https://github.com/SabreTools/BinaryObjectScanner/archive/refs/tags/3.10.1.tar.gz"
  sha256 "3334a9ac7d666b436d9db91cd86146408cdf4016dde20d39411816197e7b59aa"
  license "MIT"

  # Both osx builds name macOS 14.0 as their minimum (LC_BUILD_VERSION).
  depends_on macos: :sonoma

  resource "binary" do
    on_arm do
      url "https://github.com/SabreTools/BinaryObjectScanner/releases/download/3.10.1/ProtectionScan_3.10.1_net11.0_osx-arm64_release.zip"
      sha256 "c347c5d737f2d04fabdc357c330cb8da90f70665de53c6dc409982dd1bca3732"
    end
    on_intel do
      url "https://github.com/SabreTools/BinaryObjectScanner/releases/download/3.10.1/ProtectionScan_3.10.1_net11.0_osx-x64_release.zip"
      sha256 "1ec8b1602030881f9a818c888102d72bfec3abe3bce75a24929a588330d23b6a"
    end
  end

  def install
    resource("binary").stage { libexec.install "ProtectionScan" }
    (bin/"protectionscan").write <<~SH
      #!/bin/bash
      exec "#{opt_libexec}/ProtectionScan" "$@"
    SH
    (bin/"protectionscan").chmod 0755
  end

  def caveats
    <<~EOS
      protectionscan prints what it finds and also writes it to
      protection-<date>_<time>.txt in the current directory.
    EOS
  end

  test do
    # The single-file bundle unpacks its native library under ~/.net.
    ENV["HOME"] = testpath
    assert_match "Protection Scanner", shell_output("#{bin}/protectionscan --help")

    # An empty CLOKSPL.EXE is SafeDisc by its path alone.
    (testpath/"disc").mkpath
    touch testpath/"disc/CLOKSPL.EXE"
    system bin/"protectionscan", testpath/"disc"
    results = testpath.glob("protection-*.txt")
    assert_equal 1, results.length
    assert_match "CLOKSPL.EXE: SafeDisc", results.first.read
  end
end

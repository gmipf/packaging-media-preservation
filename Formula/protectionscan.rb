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
  url "https://github.com/SabreTools/BinaryObjectScanner/archive/refs/tags/3.10.0.tar.gz"
  sha256 "cc0a5bd663b3bae3ad783373eeaf637fffbf9b1a78cf3c26d0643cf8e9bd7e72"
  license "MIT"

  # Both osx builds name macOS 14.0 as their minimum (LC_BUILD_VERSION).
  depends_on macos: :sonoma

  resource "binary" do
    on_arm do
      url "https://github.com/SabreTools/BinaryObjectScanner/releases/download/3.10.0/ProtectionScan_3.10.0_net11.0_osx-arm64_release.zip"
      sha256 "76850a72ac460a0b8723358b1a916085847f85cf4fc529e0e885dc4143c59e0b"
    end
    on_intel do
      url "https://github.com/SabreTools/BinaryObjectScanner/releases/download/3.10.0/ProtectionScan_3.10.0_net11.0_osx-x64_release.zip"
      sha256 "c91209be07bf74cdf5a16dfe4336a814749331a706baeb4bf693c9e82702b0e4"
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

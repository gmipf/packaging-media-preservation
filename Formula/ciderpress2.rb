# CiderPress II's command-line program cp2 for macOS: upstream's own osx-x64
# release build, as delivered.
#
# Upstream builds cp2 for Intel Macs only; there is no osx-arm64 build. On
# Apple Silicon it runs under Rosetta 2, and the tap allows its x86_64 files
# there (audit_exceptions/mismatched_binary_allowlist.json).
#
# The release zip is the only download: a self-contained .NET application, a
# folder of some 200 files, kept together in libexec. Its LegalStuff.txt
# carries the copyright notices and the full Apache 2.0 text. CiderPress II's
# source archive would add nothing else and cannot be unpacked on macOS: it
# holds an AppleDouble file (TestData/diskcopy/._Installer Disk 1.image),
# which bsdtar takes for the metadata of its neighbour and fails to restore.
#
# The release follows fedora/ciderpress2/ciderpress2.spec
# (scripts/brew-sync.py): one watcher bumps every lane in one commit.
class Ciderpress2 < Formula
  desc "Work with disk images and file archives of vintage Apple computers"
  homepage "https://ciderpress2.com/"
  url "https://github.com/fadden/CiderPress2/releases/download/v1.2.0/cp2_1.2.0_osx-x64_sc.zip"
  sha256 "a1b9d98adb7ca020d103a271eea67025e2eb03f7aa132907d5b8d4471ddc93c6"
  license "Apache-2.0"

  # Its programs name macOS 10.15 as their minimum (LC_BUILD_VERSION), older
  # than any macOS Homebrew still supports.
  depends_on :macos

  def install
    doc.install "LegalStuff.txt", "Manual-cp2.md", "README.md", "sample.cp2rc"
    libexec.install Dir["*"]
    (bin/"cp2").write <<~SH
      #!/bin/bash
      exec "#{opt_libexec}/cp2" "$@"
    SH
    (bin/"cp2").chmod 0755
  end

  def caveats
    on_arm do
      <<~EOS
        CiderPress II publishes cp2 for Intel Macs only; on Apple Silicon it
        runs under Rosetta 2. If cp2 fails with "Bad CPU type in executable":
          softwareupdate --install-rosetta --agree-to-license
      EOS
    end
  end

  test do
    # cp2 reads its settings from ~/.cp2rc.
    ENV["HOME"] = testpath
    assert_match "CiderPress II Command-Line Utility v#{version}", shell_output("#{bin}/cp2 version")

    # A file goes into a new ProDOS disk image and comes back out unchanged.
    (testpath/"HELLO.TXT").write "Hello from Homebrew\n"
    system bin/"cp2", "create-disk-image", "test.po", "140k", "prodos"
    system bin/"cp2", "add", "test.po", "HELLO.TXT"
    assert_match "HELLO.TXT", shell_output("#{bin}/cp2 catalog test.po")
    mkdir "out" do
      system bin/"cp2", "extract", "../test.po", "HELLO.TXT"
      assert_equal "Hello from Homebrew\n", File.read("HELLO.TXT")
    end
  end
end

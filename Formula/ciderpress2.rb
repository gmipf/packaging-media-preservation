# CiderPress II's command-line program cp2 for macOS: upstream's own osx-x64
# release build, repackaged.
#
# Upstream builds cp2 for Intel Macs only; there is no osx-arm64 build. On
# Apple Silicon it runs under Rosetta 2, and the tap allows its x86_64 files
# there (audit_exceptions/mismatched_binary_allowlist.json).
#
# The url is CiderPress II's source archive of the same tag: it carries the
# LICENSE and NOTICE the zip lacks. The program comes from the resource: a
# self-contained .NET application, a folder of some 200 files, kept together
# in libexec.
#
# The release follows fedora/ciderpress2/ciderpress2.spec
# (scripts/brew-sync.py): one watcher bumps every lane in one commit.
class Ciderpress2 < Formula
  desc "Work with disk images and file archives of vintage Apple computers"
  homepage "https://ciderpress2.com/"
  url "https://github.com/fadden/CiderPress2/archive/refs/tags/v1.2.0.tar.gz"
  sha256 "b5748e7cf9d7e97d15ad61a5f6019755ff718085556df4dad6599962fba7ba2c"
  license "Apache-2.0"

  # Its programs name macOS 10.15 as their minimum (LC_BUILD_VERSION), older
  # than any macOS Homebrew still supports.
  depends_on :macos

  resource "binary" do
    url "https://github.com/fadden/CiderPress2/releases/download/v1.2.0/cp2_1.2.0_osx-x64_sc.zip"
    sha256 "a1b9d98adb7ca020d103a271eea67025e2eb03f7aa132907d5b8d4471ddc93c6"
  end

  def install
    resource("binary").stage do
      doc.install "LegalStuff.txt", "Manual-cp2.md", "README.md", "sample.cp2rc"
      libexec.install Dir["*"]
    end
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

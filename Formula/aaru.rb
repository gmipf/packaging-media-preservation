# Aaru for macOS: upstream's own release build, repackaged -- for image files
# only. Aaru has no drive backend on macOS (`aaru device list` fails there), so
# this formula installs the half of Aaru that works on a Mac: reading, checking
# and extracting disc and disk images that were dumped elsewhere or with the
# dumpers of this tap.
#
# Homebrew allows no per-architecture url in a formula, only a per-architecture
# resource. So the url is Aaru's own source tarball of the same tag -- it
# carries the LICENSE files and README, and Homebrew installs them -- and the
# binary comes from the resource for this machine: one self-contained
# executable that links nothing but the system's own libraries.
#
# The tag follows fedora/aaru/aaru.spec (scripts/brew-sync.py): the same
# watcher bumps every lane in one commit.
class Aaru < Formula
  desc "Data preservation suite for disc and disk image files"
  homepage "https://github.com/aaru-dps/Aaru"
  url "https://github.com/aaru-dps/Aaru/releases/download/v6.0.0-beta.4/aaru-src-6.0.0-beta.4.tar.xz"
  sha256 "d5772858bba035d71bbb230c964b982f1101397c42e50795daa8ea61c4bebf71"
  license all_of: ["GPL-3.0-or-later", "LGPL-2.1-or-later", "MIT"]

  depends_on macos: :monterey

  resource "binary" do
    on_arm do
      url "https://github.com/aaru-dps/Aaru/releases/download/v6.0.0-beta.4/aaru-6.0.0-beta.4_macos_aarch64.zip"
      sha256 "677e32e4241a505dc766cdc1cad6c6c7744d922b4501ede85709efbd2638290e"
    end
    on_intel do
      url "https://github.com/aaru-dps/Aaru/releases/download/v6.0.0-beta.4/aaru-6.0.0-beta.4_macos.zip"
      sha256 "faf2b85b43260c80c464149411063655c02f9de2da28f2ce63be5d62d0f2382c"
    end
  end

  def install
    resource("binary").stage { bin.install "aaru" }
  end

  def caveats
    <<~EOS
      Aaru does not reach drives on macOS: it works on image files only.
      Dump discs with redumper or discimagecreator from this tap.

      Aaru asks its privacy questions on the first run. Without a terminal
      to ask in (a script, a pipe) that first run ends with exit code 12,
      so run this once in a terminal first:
        aaru configure
    EOS
  end

  test do
    # The first run asks those questions and, with no terminal, stops every
    # command with exit code 12. Answer them as declined, in the binary plist
    # Aaru reads its settings from on macOS.
    ENV["HOME"] = testpath
    plist = testpath/"Library/Preferences/com.claunia.aaru.plist"
    plist.dirname.mkpath
    plist.write <<~XML
      <?xml version="1.0" encoding="UTF-8"?>
      <plist version="1.0"><dict>
        <key>GdprCompliance</key><integer>2147483647</integer>
        <key>HasConsentBeenAsked</key><true/>
        <key>ShareCrashReports</key><false/>
        <key>ShareReports</key><false/>
        <key>SaveReportsGlobally</key><false/>
        <key>EnableDecryption</key><false/>
      </dict></plist>
    XML
    system "plutil", "-convert", "binary1", plist

    v = Regexp.escape(version.to_s)
    assert_match(/^#{v}\+\h+$/, shell_output("#{bin}/aaru --version"))

    # Eight 2048-byte sectors as a raw disc image: Aaru opens it and prints
    # the checksum of every byte. Under GitHub Actions (GITHUB_ACTIONS=true)
    # it colours each word on its own, also without a terminal; plain text
    # otherwise. Drop the colour codes before comparing.
    image = testpath/"test.iso"
    image.write "aaru" * 4096
    out = shell_output("#{bin}/aaru image checksum #{image}").gsub(/\e\[[\d;]*m/, "")
    assert_match "Disc's Sha1: 961018abada9a1f752ec55fcaa2aeacd9b7af189", out

    # Aaru has no device layer on macOS: `device list` stops with "Platform
    # MacOSX not yet supported", exit code 12 (6.0.0-beta.3, both
    # architectures, 2026-12-01). The day this fails, Aaru reaches drives
    # here, and the caveats, the README and the aaru exemption in
    # scripts/proof-status.sh have to follow. The message may be wrapped.
    out = shell_output("#{bin}/aaru device list 2>&1", 12).gsub(/\e\[[\d;]*m/, "")
    assert_match "Platform MacOSX not yet supported", out.gsub(/\s+/, " ")
  end
end

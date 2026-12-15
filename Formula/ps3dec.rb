# ps3dec for macOS: upstream's own release build, repackaged.
#
# Homebrew allows no per-architecture url in a formula, only a per-architecture
# resource. So the url is ps3dec's source archive of the same tag and the
# program comes from the resource for this machine: one Rust executable.
#
# The release follows fedora/ps3dec/ps3dec.spec (scripts/brew-sync.py): one
# watcher bumps every lane in one commit.
class Ps3dec < Formula
  desc "Decrypt PlayStation 3 disc images"
  homepage "https://github.com/Redrrx/ps3dec"
  url "https://github.com/Redrrx/ps3dec/archive/refs/tags/v3.0.0.tar.gz"
  sha256 "c08f8d1c66e54332c9f0a03adf0bd5b532dff8099700767f2cf75799bcf3ed4d"
  license "MIT"

  resource "binary" do
    on_arm do
      url "https://github.com/Redrrx/ps3dec/releases/download/v3.0.0/ps3dec-aarch64-apple-darwin.tar.gz"
      sha256 "eba2f04e54f03f1e23b406882d9cfdb4ca70e4d371dd81adc9090d2d0acd8598"
    end
    on_intel do
      url "https://github.com/Redrrx/ps3dec/releases/download/v3.0.0/ps3dec-x86_64-apple-darwin.tar.gz"
      sha256 "d7e6c06bfbe8a6a79eb3dd3d655460f056db46ad9599ef2b5df9b7cecb82b302"
    end
  end

  def install
    resource("binary").stage { bin.install "ps3dec" }
  end

  def caveats
    <<~EOS
      ps3dec writes a log/ directory into the current directory, and looks up
      keys in keys/ there when it is given no key.
    EOS
  end

  test do
    require "openssl"

    # A 16-sector image the way ps3dec reads one: sector 0 holds the region
    # map (big-endian: two plain regions, sectors 0-3 and 8-15), and sectors
    # 4-7 between them are AES-128-CBC encrypted with the disc key, the IV
    # being the sector number. The same image as the Linux packages' selftest.
    key = (0..15).to_a.pack("C*")
    plain = (0...16).map { |s| format("sector %08d ", s) * 128 }
    plain[0] = [2, 0, 0, 3, 8, 15].pack("N*") + ("\0" * 2024)
    image = plain.each_with_index.map do |data, s|
      next data unless (4..7).cover?(s)

      cipher = OpenSSL::Cipher.new("aes-128-cbc").encrypt
      cipher.key = key
      cipher.iv = [0, 0, 0, s].pack("N*")
      cipher.padding = 0
      cipher.update(data) + cipher.final
    end
    (testpath/"test.iso").binwrite(image.join)
    refute_equal plain.join, image.join

    system bin/"ps3dec", "test.iso", "--dk", key.unpack1("H*"), "--tc", "2", "--skip", "-o", "out", "-n", "dec"
    assert_equal plain.join, (testpath/"out/dec.iso").binread
  end
end

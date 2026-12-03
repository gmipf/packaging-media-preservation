# redumper-mpf for macOS: the redumper build MPF bundles, under a fixed name.
#
# MPF is tested against one specific redumper build and has no version check, so
# it gets that build and never the rolling `redumper`, not even on a day both
# carry the same build. The name stays `redumper-mpf`; the version follows MPF's
# pin (fedora/redumper-mpf/redumper-mpf.spec, bumped by watch-consumer-pins),
# so `brew upgrade` carries every Mac along when MPF moves to a new build. A
# build number in the name would strand them: an upgrade does not follow a
# rename.
#
# The files are upstream's own release build, the same as in the `redumper`
# formula, only at MPF's tag: the url is the source tarball of that tag (LICENSE
# and README), the binary comes from the resource for this machine, bin/ and lib/
# stay together under libexec (RPATH @executable_path/../lib), and
# bin/redumper-mpf is a script that execs the real file.
class RedumperMpf < Formula
  desc "Low-level byte-perfect CD disc dumper (the build MPF is pinned to)"
  homepage "https://github.com/superg/redumper"
  url "https://github.com/superg/redumper/archive/refs/tags/b772.tar.gz"
  sha256 "f600c6bdc302e60cf0405d87d5dadb4aa63fb25f5809f99b4d837c57dd208916"
  license "GPL-3.0-only"

  depends_on macos: :monterey

  resource "binary" do
    on_arm do
      url "https://github.com/superg/redumper/releases/download/b772/redumper-b772-macos-arm64.zip"
      sha256 "944f2a0b40900104338431e40df71d36666904e98511c11a6164cc69737f8660"
    end
    on_intel do
      url "https://github.com/superg/redumper/releases/download/b772/redumper-b772-macos-x64.zip"
      sha256 "c7a90d98ec62321a8d8ef0f270f055c8bf8859c8052879a75c57d20cd03b8c1c"
    end
  end

  def install
    resource("binary").stage do
      libexec.install "bin", "lib"
    end
    (bin/"redumper-mpf").write <<~SH
      #!/bin/bash
      exec "#{opt_libexec}/bin/redumper" "$@"
    SH
    (bin/"redumper-mpf").chmod 0755
  end

  def caveats
    <<~EOS
      This is the redumper build MPF is pinned to, for MPF. To dump by hand,
      install the rolling `redumper` formula instead.
    EOS
  end

  test do
    assert_match "build: b#{version}", shell_output("#{bin}/redumper-mpf --version")
  end
end

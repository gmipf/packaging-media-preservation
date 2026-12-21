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
  url "https://github.com/superg/redumper/archive/refs/tags/b783.tar.gz"
  sha256 "41eebd46d7dbcfc5300748cd5fecba4616cb15339b43c01a4cedf931e7ae676b"
  license "GPL-3.0-only"

  depends_on macos: :monterey

  resource "binary" do
    on_arm do
      url "https://github.com/superg/redumper/releases/download/b783/redumper-b783-macos-arm64.zip"
      sha256 "54238e375676f49a0086aa8779f50d1a685a905da5caa31c927516bfa335ac77"
    end
    on_intel do
      url "https://github.com/superg/redumper/releases/download/b783/redumper-b783-macos-x64.zip"
      sha256 "0376e8718e0bc0dcc23df311f8ff28f3dad6099e8cd4eeff7d21c1ac2fa74c7a"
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

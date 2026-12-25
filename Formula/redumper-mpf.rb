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
  url "https://github.com/superg/redumper/archive/refs/tags/b789.tar.gz"
  sha256 "19cf89d1f3985c71cdf0d56ea5792c1f1261449bbea00a46ce411164b1199f57"
  license "GPL-3.0-only"

  depends_on macos: :monterey

  resource "binary" do
    on_arm do
      url "https://github.com/superg/redumper/releases/download/b789/redumper-b789-macos-arm64.zip"
      sha256 "bee518b0a0953ebaa44dda1ab563162592ca1bdd0e9a9405442cc62a76229c77"
    end
    on_intel do
      url "https://github.com/superg/redumper/releases/download/b789/redumper-b789-macos-x64.zip"
      sha256 "e6012d3383e24517858697582b0dbe2b1d1593c6b0e8c6085d4c7f50ef8953aa"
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

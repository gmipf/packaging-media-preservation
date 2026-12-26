# Aaru's text user interface for macOS: upstream's own release build,
# repackaged. It browses and inspects image files; it reaches no drive.
#
# Like Formula/aaru.rb: the url is Aaru's source tarball of the same tag, which
# carries the LICENSE files and README, and the binary comes from the resource
# for this machine.
#
# The tag follows fedora/aaru-tui/aaru-tui.spec (scripts/brew-sync.py).
class AaruTui < Formula
  desc "Text user interface to browse and inspect disc and disk image files"
  homepage "https://github.com/aaru-dps/Aaru"
  url "https://github.com/aaru-dps/Aaru/releases/download/v6.0.0/aaru-src-6.0.0.tar.xz"
  sha256 "82500ff92284933fbff02b5cdc89cd6e5c6a74f72358b34a2a736bdf9c4f6200"
  license all_of: ["GPL-3.0-or-later", "LGPL-2.1-or-later", "MIT"]

  depends_on macos: :monterey

  resource "binary" do
    on_arm do
      url "https://github.com/aaru-dps/Aaru/releases/download/v6.0.0/aaru-tui-6.0.0_macos_aarch64.zip"
      sha256 "5b92ee1afd9f3a3c57722bc9e6f1acd9ec6d3f135a8604290f78b5dbbe1da359"
    end
    on_intel do
      url "https://github.com/aaru-dps/Aaru/releases/download/v6.0.0/aaru-tui-6.0.0_macos.zip"
      sha256 "61cf4b97cb9a7a7ff325cde80b0acb91a1dd19618831783ca5614f4d7bebe5f7"
    end
  end

  def install
    resource("binary").stage { libexec.install "aaru-tui" }

    # The program reports to the Aaru developers' server at every start, with
    # its command line, without asking. It only reads image files, so the proxy
    # variables .NET reads point at a closed local port.
    (bin/"aaru-tui").write <<~SH
      #!/bin/sh
      # aaru-tui sends a report to the Aaru developers' server at every start,
      # without asking. It needs no network, so its proxy variables point at a
      # closed local port and no report leaves this machine.
      http_proxy=http://127.0.0.1:9 https_proxy=http://127.0.0.1:9
      HTTP_PROXY=http://127.0.0.1:9 HTTPS_PROXY=http://127.0.0.1:9
      export http_proxy https_proxy HTTP_PROXY HTTPS_PROXY
      unset no_proxy NO_PROXY
      exec "#{libexec}/aaru-tui" "$@"
    SH
  end

  def caveats
    <<~EOS
      aaru-tui browses and inspects image files. It reaches no drive and dumps
      nothing; run it in the folder that holds the images.

      Upstream's program sends a report to the Aaru developers' server at every
      start without asking. The aaru-tui command keeps it off the network.
    EOS
  end

  test do
    require "io/console"
    require "pty"

    # The start script hands the closed proxy on.
    script = (bin/"aaru-tui").read
    assert_match "https_proxy=http://127.0.0.1:9", script
    assert_match "unset no_proxy NO_PROXY", script

    # The program takes no options and has no --version: start it on a
    # pseudo terminal and wait until the screen names this version.
    ENV["TERM"] = "xterm-256color"
    escapes = %r{\e\[[0-?]*[ -/]*[@-~]|\e\][^\a\e]*(?:\a|\e\\)|\e[()][A-Z0-9]|\e[=>]}
    shown = nil
    screen = "".b
    PTY.spawn(bin/"aaru-tui") do |output, _input, pid|
      output.winsize = [40, 120]
      begin
        # Homebrew stops a test after 300 s: give up well before that, so the
        # screen can still be reported.
        deadline = Time.now + 120
        while shown.nil? && Time.now < deadline
          next unless output.wait_readable(1)

          screen << output.readpartial(65536)
          shown = screen.gsub(escapes, "")[/(\d+\.\d+\.\d+(?:-[0-9A-Za-z.]+)?)\+\h{7}/, 1]
        end
      rescue EOFError, Errno::EIO
        # the program ended on its own
      end
      Process.kill("KILL", pid)
      # macOS keeps a killed process until its pending terminal output is read,
      # and Process.wait would not return.
      begin
        output.readpartial(65536) while output.wait_readable(1)
      rescue EOFError, Errno::EIO
        # nothing left
      end
      Process.wait(pid)
    end
    puts screen.gsub(escapes, " ")[/.{0,2000}\z/m] if shown.nil?
    assert_equal version.to_s, shown.to_s
  end
end

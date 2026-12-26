#!/bin/sh
# Build-time helper for the aaru-tui package.
#
#   aaru-tui-build.sh wrapper <aaru-tui-path> [<library-dir>]
#   aaru-tui-build.sh selftest <aaru-tui-binary> <version> [<library-dir>]
#
# <library-dir> is openSUSE only: a directory the script puts in front of
# LD_LIBRARY_PATH, with libncursesw.so.6 as a link to the ncurses 5 build.
#
# wrapper prints /usr/bin/aaru-tui. aaru-tui 6.0.0 reports to the Aaru
# developers' Sentry server at every start, with the command line, and does not
# ask (Aaru.Tui/Program.cs; measured 2026-12-26: four CONNECT requests to
# sentry.claunia.com within 30 s). The aaru command line sends such reports only
# after you agreed. aaru-tui only reads image files and needs no network, so the
# proxy variables .NET reads (the lower case ones first) point at a closed local
# port, and no_proxy is cleared so no entry in it can route around that.
#
# selftest starts the binary through such a wrapper on a pseudo terminal, on the
# builder's own CPU, and fails the build unless the screen names this version:
# aaru-tui takes no options and has no --version. It also runs the wrapper with
# env(1) in place of the binary and checks what it hands on.
set -eu

fail() { echo "aaru-tui-build.sh: $*" >&2; exit 1; }

wrapper() {
    cat <<EOF
#!/bin/sh
# aaru-tui sends a report to the Aaru developers' server at every start, command
# line included, without asking; the aaru command line only does that after you
# agreed. aaru-tui reads image files and needs no network, so its proxy
# variables point at a closed local port and no report leaves this machine.
http_proxy=http://127.0.0.1:9 https_proxy=http://127.0.0.1:9
HTTP_PROXY=http://127.0.0.1:9 HTTPS_PROXY=http://127.0.0.1:9
export http_proxy https_proxy HTTP_PROXY HTTPS_PROXY
unset no_proxy NO_PROXY
EOF
    if [ -n "${2:-}" ]; then
        cat <<EOF
# openSUSE builds ncurses 6 without the variables aaru-tui's screen driver reads
# (stdscr, COLOR_PAIRS), so it stops before it draws anything. Its ncurses 5
# build has them: the directory below holds libncursesw.so.6 as a link to that.
LD_LIBRARY_PATH=$2\${LD_LIBRARY_PATH:+:\$LD_LIBRARY_PATH}
export LD_LIBRARY_PATH
EOF
    fi
    printf 'exec %s "$@"\n' "$1"
}

case "${1:-}" in
    wrapper)
        [ $# -eq 2 ] || [ $# -eq 3 ] || fail "usage: aaru-tui-build.sh wrapper <aaru-tui-path> [<library-dir>]"
        wrapper "$2" "${3:-}"
        ;;
    selftest)
        [ $# -eq 3 ] || [ $# -eq 4 ] || fail "usage: aaru-tui-build.sh selftest <aaru-tui-binary> <version> [<library-dir>]"
        BIN=$2
        WANT=$(printf '%s' "$3" | tr '~' '-')
        LIBDIR=${4:-}
        # The test starts the program from another directory, and debian/rules
        # passes paths relative to the source tree.
        case $BIN in /*) ;; *) BIN=$PWD/$BIN ;; esac
        case $LIBDIR in "" | /*) ;; *) LIBDIR=$PWD/$LIBDIR ;; esac
        [ -x "$BIN" ] || fail "selftest: $BIN not found or not executable"
        dir=$(mktemp -d)
        trap 'rm -rf "$dir"' EXIT

        # What the wrapper hands to the program, with a proxy and an exception
        # already set in the caller's environment.
        wrapper /usr/bin/env > "$dir/env.sh"
        got=$(env -i https_proxy=http://proxy.invalid:3128 no_proxy='*' NO_PROXY='*' \
                  PATH="$PATH" sh "$dir/env.sh" | LC_ALL=C sort | grep -i proxy)
        expect='HTTPS_PROXY=http://127.0.0.1:9
HTTP_PROXY=http://127.0.0.1:9
http_proxy=http://127.0.0.1:9
https_proxy=http://127.0.0.1:9'
        [ "$got" = "$expect" ] || { printf '%s\n' "$got" >&2; fail "selftest: the wrapper does not hand over the closed proxy"; }

        wrapper "$BIN" "$LIBDIR" > "$dir/aaru-tui"
        chmod 0755 "$dir/aaru-tui"
        python3 - "$dir" "$WANT" <<'PY'
import fcntl, os, pty, re, select, signal, struct, sys, termios, time

home, want = sys.argv[1], sys.argv[2]
env = {"HOME": home, "XDG_CONFIG_HOME": home + "/config", "XDG_DATA_HOME": home + "/data",
       "DOTNET_BUNDLE_EXTRACT_BASE_DIR": home + "/extract", "PATH": "/usr/bin:/bin",
       "TERM": "xterm-256color", "LANG": "C.UTF-8"}
pid, fd = pty.fork()
if pid == 0:
    os.chdir(home)
    os.execve(home + "/aaru-tui", ["aaru-tui"], env)
fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack("HHHH", 40, 120, 0, 0))
# escape sequences out, then look for the version the title bar shows
strip = re.compile(rb"\x1b\[[0-?]*[ -/]*[@-~]|\x1b\][^\x07\x1b]*(\x07|\x1b\\)|\x1b[()][A-Z0-9]|\x1b[=>]")
version = re.compile(rb"(\d+\.\d+\.\d+(?:-[0-9A-Za-z.]+)?)\+[0-9a-f]{7}")
out, shown, gone, end = b"", None, False, time.time() + 600
while time.time() < end and not shown:
    ready, _, _ = select.select([fd], [], [], 0.5)
    if not ready:
        continue
    try:
        chunk = os.read(fd, 65536)
    except OSError:
        chunk = b""
    if not chunk:
        gone = True
        break
    out += chunk
    found = version.search(strip.sub(b"", out))
    shown = found and found.group(1).decode()
# A program that closed the terminal by itself gets time to exit, so that its
# own status is reported and not our kill.
status, limit = None, time.time() + (20 if gone else 0)
while status is None:
    done, code = os.waitpid(pid, os.WNOHANG)
    if done:
        status = code
    elif time.time() >= limit:
        break
    else:
        time.sleep(0.2)
if status is None:
    try:
        os.killpg(pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    status = os.waitpid(pid, 0)[1]
    ended = "still running, killed by the test"
elif os.WIFSIGNALED(status):
    ended = f"died of signal {os.WTERMSIG(status)}"
else:
    ended = f"exited with status {os.WEXITSTATUS(status)}"
if shown != want:
    sys.stderr.write(strip.sub(b" ", out).decode("utf-8", "replace")[-2000:] + "\n")
    sys.stderr.write(f"last bytes of {len(out)}: {out[-600:]!r}\n")
    sys.exit(f"aaru-tui-build.sh: selftest: expected {want} on the screen, saw "
             f"{shown or 'no version'}; the program {ended}")
PY
        echo "selftest ok: aaru-tui is $WANT on $(uname -m) and the wrapper keeps it off the network" >&2
        ;;
    *)
        fail "usage: aaru-tui-build.sh wrapper <path> | selftest <binary> <version>"
        ;;
esac

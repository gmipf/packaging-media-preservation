#!/bin/sh
# /usr/bin/aaru. The GUI must not get the file capability: such a process is
# non-dumpable, the desktop portal then refuses its file chooser and aaru exits
# on File -> Open. With no_new_privs the kernel does not grant the capability,
# and the dialog opens (measured 2026-12-23 on Fedora 44 and Ubuntu 26.04). aaru starts
# its GUI only when "gui" is the sole argument (Aaru/Main.cs), which is what the
# pattern matches. setpriv is in util-linux, which is Essential.
case "$#:$1" in
    1:[Gg][Uu][Ii]) exec /usr/bin/setpriv --no-new-privs /usr/lib/aaru/aaru "$@" ;;
esac
exec /usr/lib/aaru/aaru "$@"

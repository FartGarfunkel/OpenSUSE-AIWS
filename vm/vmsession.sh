#!/bin/bash
# Run a command inside the VM's live desktop session, with the session's real
# environment (WAYLAND_DISPLAY, DBUS, XDG_*) copied from plasmashell.
#   vm/vmsession.sh 'aiws desk restart'      (VM_USER defaults to admin)
H=$(cd "$(dirname "$0")" && pwd); U=${VM_USER:-admin}
exec "$H/vmssh.sh" -u "$U" "
pid=\$(pgrep -u $U -x plasmashell || pgrep -u $U -x kwin_wayland | head -1)
while IFS= read -r -d '' kv; do case \$kv in WAYLAND_DISPLAY=*|DISPLAY=*|DBUS_SESSION_BUS_ADDRESS=*|XDG_*|QT_*|KDE_*) export \"\$kv\";; esac; done < /proc/\$pid/environ
$*"

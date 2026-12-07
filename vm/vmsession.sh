#!/bin/bash
# Run a command inside the VM's live desktop session (user linux), with the
# session's real environment (WAYLAND_DISPLAY, DBUS, XDG_*) copied from plasmashell.
#   vm/vmsession.sh 'aiws desk restart'
H=$(cd "$(dirname "$0")" && pwd)
exec "$H/vmssh.sh" -u linux "
pid=\$(pgrep -u linux -x plasmashell || pgrep -u linux -x kwin_wayland | head -1)
while IFS= read -r -d '' kv; do case \$kv in WAYLAND_DISPLAY=*|DISPLAY=*|DBUS_SESSION_BUS_ADDRESS=*|XDG_*|QT_*|KDE_*) export \"\$kv\";; esac; done < /proc/\$pid/environ
$*"

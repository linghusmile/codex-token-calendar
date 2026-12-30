#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
name=codex-token-calendar
app="$HOME/.local/lib/$name"
share="${XDG_DATA_HOME:-$HOME/.local/share}"
config="${XDG_CONFIG_HOME:-$HOME/.config}"
units="$config/systemd/user"
desktop="$(xdg-user-dir DESKTOP)"
/usr/bin/python3 -c 'from compression import zstd; from PySide6 import QtWidgets, QtSvg'
install -d "$app" "$share/applications" "$config/autostart" "$units"
install -m 644 collector.py interface.py main.py calendar.svg "$app/"
cat > "$units/$name.service" <<EOF
[Unit]
Description=Codex daily token usage collector

[Service]
Type=simple
ExecStart=/usr/bin/python3 "$app/collector.py"
ExecReload=/bin/kill -USR1 \$MAINPID
Restart=on-failure
RestartSec=5
UMask=0077
NoNewPrivileges=true
Nice=10

[Install]
WantedBy=default.target
EOF
entry="$share/applications/$name.desktop"
cat > "$entry" <<EOF
[Desktop Entry]
Type=Application
Name=Codex 用量日历
GenericName=Codex Token Calendar
Comment=查看本机 Codex 每日 token 用量
Exec=/usr/bin/python3 "$app/main.py"
Icon=$app/calendar.svg
Categories=Utility;Monitor;
Keywords=Codex;Token;Calendar;日历;用量;
Terminal=false
StartupNotify=false
EOF
desktop-file-validate "$entry"
sed '/^Exec=/s/$/ --tray/' "$entry" > "$config/autostart/$name.desktop"
if [[ -d "$desktop" && "$desktop" != "$HOME" ]]; then
    install -m 755 "$entry" "$desktop/$name.desktop"
    gio set "$desktop/$name.desktop" metadata::trusted true || echo "Use the application menu if the desktop requires trust."
fi
systemctl --user daemon-reload
systemctl --user enable "$name.service"
systemctl --user restart "$name.service"
systemctl --user is-active "$name.service"

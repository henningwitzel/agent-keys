#!/bin/sh
# Links `keys` into ~/.local/bin. Optionally installs its local-page LaunchAgent.
set -eu
ROOT=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
mkdir -p "$HOME/.local/bin"
ln -sfn "$ROOT/bin/keys" "$HOME/.local/bin/keys"
printf '%s\n' "installed $HOME/.local/bin/keys"

if [ "${1:-}" != "--launch-agent" ]; then
  printf '%s\n' "LaunchAgent not installed (use --launch-agent to enable it)"
  exit 0
fi

CONFIG_HOME=${KEYS_HOME:-$HOME/.config/keys}
mkdir -p "$HOME/Library/LaunchAgents" "$CONFIG_HOME"
SETTINGS=$(PYTHONPATH="$ROOT" /usr/bin/python3 -c 'from keys.config import load; c=load(); print(c["launch_agent_label"]); print(c["port"])')
LABEL=$(printf '%s\n' "$SETTINGS" | sed -n '1p')
PORT=$(printf '%s\n' "$SETTINGS" | sed -n '2p')
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"

cat > "$PLIST" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>$LABEL</string>
  <key>ProgramArguments</key><array>
    <string>/usr/bin/python3</string><string>$ROOT/bin/keys</string><string>serve</string><string>--port</string><string>$PORT</string>
  </array>
  <key>WorkingDirectory</key><string>$HOME</string>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>StandardOutPath</key><string>$CONFIG_HOME/serve.log</string>
  <key>StandardErrorPath</key><string>$CONFIG_HOME/serve.log</string>
</dict></plist>
PLIST
launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null || true
launchctl bootstrap "gui/$(id -u)" "$PLIST"
printf '%s\n' "page runs at login: http://127.0.0.1:$PORT/"

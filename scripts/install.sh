#!/usr/bin/env bash
set -euo pipefail

# Idempotent installer linking ~/.local/bin, ~/.local/lib, systemd units, icons,
# and conflict-free GNOME shortcuts directly to this repository.
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
LOCAL_BIN="$HOME/.local/bin"
LOCAL_LIB="$HOME/.local/lib"
SYSTEMD_USER="$HOME/.config/systemd/user"
BACKUP_SUFFIX=".bak.pre-repo"

mkdir -p "$LOCAL_BIN" "$LOCAL_LIB" "$SYSTEMD_USER" "$HOME/.local/state/agent-notifications"

link_exec() {
    local src=$1 dst=$2
    if [[ -e "$dst" && ! -L "$dst" ]]; then
        if [[ ! -e "${dst}${BACKUP_SUFFIX}" ]]; then
            cp -a -- "$dst" "${dst}${BACKUP_SUFFIX}"
        fi
    fi
    ln -sfn -- "$src" "$dst"
}

echo "Linking executables into $LOCAL_BIN ..."
for name in agent-notify-daemon agent-notify-local agent-notify-back agent-notify-bar; do
    chmod 755 "$REPO_ROOT/bin/$name"
    link_exec "$REPO_ROOT/bin/$name" "$LOCAL_BIN/$name"
done
for name in agent-notify-event agent-notification-bridge; do
    chmod 755 "$REPO_ROOT/scripts/$name"
    link_exec "$REPO_ROOT/scripts/$name" "$LOCAL_BIN/$name"
done

CTL_BIN=""
if command -v gcc >/dev/null 2>&1; then
    echo "Compiling fast C client src/an_ctl.c -> bin/an-ctl ..."
    gcc -O2 -Wall -Wextra -std=c11 "$REPO_ROOT/src/an_ctl.c" -o "$REPO_ROOT/bin/an-ctl"
    chmod 755 "$REPO_ROOT/bin/an-ctl"
    link_exec "$REPO_ROOT/bin/an-ctl" "$LOCAL_BIN/an-ctl"
    CTL_BIN="$LOCAL_BIN/an-ctl"
elif command -v cc >/dev/null 2>&1; then
    echo "Compiling fast C client src/an_ctl.c -> bin/an-ctl ..."
    cc -O2 -Wall -Wextra -std=c11 "$REPO_ROOT/src/an_ctl.c" -o "$REPO_ROOT/bin/an-ctl"
    chmod 755 "$REPO_ROOT/bin/an-ctl"
    link_exec "$REPO_ROOT/bin/an-ctl" "$LOCAL_BIN/an-ctl"
    CTL_BIN="$LOCAL_BIN/an-ctl"
fi

echo "Linking package into $LOCAL_LIB/agent-notifications ..."
if [[ -d "$LOCAL_LIB/agent-notifications" && ! -L "$LOCAL_LIB/agent-notifications" ]]; then
    if [[ ! -e "$LOCAL_LIB/agent-notifications${BACKUP_SUFFIX}" ]]; then
        mv "$LOCAL_LIB/agent-notifications" "$LOCAL_LIB/agent-notifications${BACKUP_SUFFIX}"
    else
        rm -rf "$LOCAL_LIB/agent-notifications"
    fi
fi
ln -sfn -- "$REPO_ROOT/src/agent_notifications" "$LOCAL_LIB/agent-notifications"

echo "Rendering icons ..."
PYTHONPATH="$REPO_ROOT/src" /usr/bin/python3 -m agent_notifications.icons

echo "Installing systemd user units ..."
for unit in agent-notify-daemon.service agent-notification-bridge.service; do
    cp -f -- "$REPO_ROOT/systemd/$unit" "$SYSTEMD_USER/$unit"
done
systemctl --user daemon-reload
systemctl --user enable agent-notify-daemon.service agent-notification-bridge.service
systemctl --user restart agent-notify-daemon.service
if [[ -r "$HOME/.config/agent-notifications/hosts" ]]; then
    systemctl --user restart agent-notification-bridge.service
fi

echo "Configuring GNOME keyboard shortcuts ..."
if command -v gsettings >/dev/null 2>&1; then
    AN_CTL_BIN="$CTL_BIN" /usr/bin/python3 - <<'PY'
import ast, os, subprocess

SCHEMA = "org.gnome.settings-daemon.plugins.media-keys"
K_BASE = f"{SCHEMA}.custom-keybinding"
ctl = os.environ.get("AN_CTL_BIN") or ""
home = os.path.expanduser("~")
if ctl and os.path.isfile(ctl):
    cmd_bar = f"{ctl} toggle_bar"
    cmd_back = f"{ctl} go_back"
    cmd_pick = f"{ctl} toggle_picker"
else:
    cmd_bar = f"{home}/.local/bin/agent-notify-bar"
    cmd_back = f"{home}/.local/bin/agent-notify-back"
    cmd_pick = f"{home}/.local/bin/agent-notify-back --pick"

BINDINGS = [
    (
        "/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/agent-notify-bar/",
        "Toggle Agent Notification Bar",
        cmd_bar,
        "<Super><Shift>n",
    ),
    (
        "/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/agent-notify-back/",
        "Jump Back to Previous Window",
        cmd_back,
        "<Super>BackSpace",
    ),
    (
        "/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/agent-notify-history/",
        "Pick Recent Window (Last 5)",
        cmd_pick,
        "<Super><Shift>BackSpace",
    ),
]
raw = subprocess.check_output(["gsettings", "get", SCHEMA, "custom-keybindings"], text=True).strip()
current = [] if raw.startswith("@as") else list(ast.literal_eval(raw))
for path, name, cmd, binding in BINDINGS:
    if path not in current:
        current.append(path)
    subprocess.run(["gsettings", "set", f"{K_BASE}:{path}", "name", name], check=True)
    subprocess.run(["gsettings", "set", f"{K_BASE}:{path}", "command", cmd], check=True)
    subprocess.run(["gsettings", "set", f"{K_BASE}:{path}", "binding", binding], check=True)
gval = "[" + ", ".join(f"'{p}'" for p in current) + "]"
subprocess.run(["gsettings", "set", SCHEMA, "custom-keybindings", gval], check=True)
PY
fi

echo "Install complete."

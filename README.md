# Agent Notifications

A fast, logo-first **dedicated GTK3 notification bar**, floating corner toast dispatcher, click-to-focus router, and Back/Last-5 window navigator for parallel local and remote SSH AI coding agents on Linux (Ubuntu GNOME, X11).

It keeps agent alerts separate from the OS notification shade, identifies each agent by its logo and host app, jumps straight to the owning workspace/window/tmux pane, clears only the card you checked, and lets you step back through your last 5 windows and workspaces.

![Agent Notifications bar, corner toast, Last-5 window picker, and Back-Step HUD](docs/agent-notifications-preview.png)

*Demo data.*

## Why I built this

I keep a separate Linux workspace for each project while running multiple AI coding agents in parallel across VS Code, Terminator and tmux terminals, standalone desktop apps (Claude Desktop, Codex Desktop), and remote SSH clusters.

Standard desktop notifications broke down under that workflow:

- Agent updates got mixed together with calendar reminders, screenshots, and OS alerts.
- Generic messages did not say which workspace, app, project, or tmux pane needed input.
- Clicking a notification did not switch to the right workspace and window.
- Checking one agent in a shared window could wipe out unread alerts from sibling agents running in the same app.
- After jumping away to check an agent, it was easy to lose track of the workspace and window I had been working in.

Agent Notifications solves those five problems together:

- **Separate inbox**: a dedicated dark GTK3 notification bar toggled with `Super+Shift+N` or a single click on the top-bar icon.
- **Logo-first context**: real agent and host-app icons plus `[workspace]`, project name, tmux session/window, and SSH node.
- **1-click jump with per-agent isolation**: clicking a card switches workspaces, focuses the window/pane, and clears only that agent's card (sibling agents in the same window stay unread).
- **Instant return**: `Super+BackSpace` steps back through your previous windows and workspaces; `Super+Shift+BackSpace` opens a Last-5 picker.

## Features

- **Dedicated Agent Notification Bar** (`Super+Shift+N`): right-edge dark panel with RGBA transparency and soft elevation shadow, smooth slide+fade animation, `All` / `Attention` / `Done` / `Recent (5)` tabs, live search filter (`/`), Pin toggle (`P`), inline 5s Undo banner after `Clear`, and full keyboard navigation (`↑↓`/`jk`, `Enter`, `X`/`Delete`, `1`-`9`, `Tab`/`←→`, `B`, `C`, `Esc`).
- **Smart coalescing**: repeated updates from the same agent/pane update the existing card in place with a `×N` badge (and upgrade `Done` to `Attention` without letting a later `Done` downgrade an unresolved `Attention` card).
- **Non-focus-stealing corner toasts**: floating cards with a 2px live countdown progress bar that pauses on hover, restacks smoothly, and supports left-click (jump and clear), right-click (hide toast, keep in bar), and middle-click (dismiss from inbox).
- **Top-bar 1-click icon**: return-arrow icon in GNOME's top bar with status dots (emerald for unread done, amber for attention). **Left-click** toggles the Agent Notification Bar directly, **middle-click** jumps Back immediately, and **right-click** opens the Back / Last-5 / Mute / Clear menu. Falls back to `AyatanaAppIndicator3` if XEmbed is unavailable.
- **Sub-2ms hotkey response**: optional zero-dependency C client (`src/an_ctl.c` -> `bin/an-ctl`) talks straight to the daemon Unix socket with zero Python startup overhead.
- **Fast local hook delivery**: `agent-notify-local` uses pure-Python `.git` root detection and delegates X11/D-Bus resolution to the warm daemon's event-invalidated `X11WindowCache`.
- **Multi-agent-safe auto-clear**: dwelling on a single-agent window clears its card automatically; in shared Terminator split panes or tmux sessions, only the focused pane is cleared.
- **Back-Step HUD & Last-5 picker**:
  - `Super+BackSpace`: jump back to your previous window/workspace with a brief pill (`1/5 · [workspace] · App`); tap again within `2.5s` to step further back.
  - `Super+Shift+BackSpace`: floating Last-5 picker with `1`-`5`, arrows + `Enter`, and click selection.
- **Remote SSH cluster bridge**: tails `~/.cache/agent-notifications` over SSH (accepts both legacy 5-column and enriched 7-column TSV records with project and tmux context), handles reconnect backoff cleanly, and matches local SSH terminal or VS Code windows for click-to-jump.

## Install

Tested on Ubuntu GNOME (X11) with Python 3.10+. System packages typically needed:

- Python 3 + PyGObject (`GTK 3.0`, `PangoCairo`, `Rsvg 2.0`), `python3-pil`, `python3-cairo`
- `wmctrl` and `xdotool` (for X11 window/workspace switching)
- Optional: `gcc` or `cc` (to compile the fast `an-ctl` hotkey client)

```sh
git clone https://github.com/MHkhosravi/agent-notifications.git
cd agent-notifications
bash scripts/install.sh
```

`scripts/install.sh` idempotently:

1. Symlinks executables into `~/.local/bin/` and the package into `~/.local/lib/agent-notifications`.
2. Compiles `src/an_ctl.c` -> `bin/an-ctl` if a C compiler is available.
3. Renders agent and host-app PNG icons into `~/.local/share/agent-notifications/icons/`.
4. Installs and restarts the `systemd --user` services (`agent-notify-daemon.service` and `agent-notification-bridge.service`).
5. Registers the three GNOME custom shortcuts.

## Connect your agents

### Claude Code

Add hooks to `~/.claude/settings.json`:

```json
{
  "hooks": {
    "Stop": [
      {
        "hooks": [
          { "type": "command", "command": "~/.local/bin/agent-notify-local claude-complete" }
        ]
      }
    ],
    "Notification": [
      {
        "hooks": [
          { "type": "command", "command": "~/.local/bin/agent-notify-local claude-attention" }
        ]
      }
    ]
  }
}
```

### Codex

Wire `~/.local/bin/agent-notify-local` in your Codex hook configuration using `codex-complete`, `codex-stop`, or `codex-attention`.

For example, in `~/.codex/config.toml`:

```toml
notify = ["agent-notify-local", "codex-complete"]
```

Or in `~/.codex/hooks.json`:

```json
{
  "hooks": {
    "Stop": [
      {
        "hooks": [
          { "type": "command", "command": "~/.local/bin/agent-notify-local codex-stop" }
        ]
      }
    ],
    "Notification": [
      {
        "hooks": [
          { "type": "command", "command": "~/.local/bin/agent-notify-local codex-attention" }
        ]
      }
    ]
  }
}
```

### Other agents

`agent-notify-local` also recognizes `agy-complete`, `agy-attention`, `gemini-complete`, and `gemini-attention`.

### Remote SSH clusters

1. Copy `scripts/agent-notify-event` to `~/.local/bin/agent-notify-event` on the remote host and mark it executable (`chmod +x`).
2. Point remote agent hooks at `~/.local/bin/agent-notify-event` with `claude-complete`, `claude-attention`, `codex-complete`, `codex-stop`, or `codex-attention`.
3. Add a tab-separated entry to `~/.config/agent-notifications/hosts` locally:

```text
Cluster A	cluster-a
```

An optional third column accepts an SSH `ControlPath` under `~/.local/state/agent-notifications/ssh-<alias>.sock` if you reuse an authenticated master connection (for example with MFA).

4. Restart the bridge service:

```sh
systemctl --user restart agent-notification-bridge.service
```

## Shortcuts & CLI

| Shortcut | Fast Action | CLI Equivalent |
| :--- | :--- | :--- |
| `Super+Shift+N` | `an-ctl toggle_bar` | `agent-notify-bar` |
| `Super+BackSpace` | `an-ctl go_back` | `agent-notify-back` |
| `Super+Shift+BackSpace` | `an-ctl toggle_picker` | `agent-notify-back --pick` |

Useful commands:

```sh
agent-notify-bar --status       # JSON status of inbox, mute, pin, bar visibility
agent-notify-bar --list         # List unread agent notifications
agent-notify-bar --clear        # Clear all agent notifications
agent-notify-bar --undo         # Restore last cleared batch (within 15s)
agent-notify-bar --mute         # Mute floating corner toasts (still stores in bar)
agent-notify-bar --unmute       # Unmute floating corner toasts
agent-notify-back --list        # Show last 5 tracked windows/workspaces
```

## Privacy & Security

- Notification state lives strictly under `~/.local/state/agent-notifications/` (never inside the repository).
- Local hook RPC forwards only an explicit allowlist of non-secret context environment variables (`core.SAFE_CONTEXT_ENV_KEYS`).
- Deduplication hashes (`recent.json`) store opaque SHA-256 digests without prompts or paths.
- Remote SSH event logs (`scripts/agent-notify-event`) record only structural metadata: event ID, agent, event type, hostname, short status, repo basename, and tmux session/window.

## Checks

```sh
python3 -m unittest discover -s tests -v
```

## License & Attribution

Agent Notifications is available under the [MIT License](LICENSE).

Bundled provider SVGs in `assets/icons/` come from [Lobe Icons](https://github.com/lobehub/lobe-icons) (MIT License); see [assets/icons/README.md](assets/icons/README.md).

"""Shared library for rich local and remote agent desktop notifications.

Handles X11 workspace/monitor inspection, process-tree app/window resolution,
remote SSH window matching, text formatting/escaping, click-to-focus window
switching, privacy-safe deduplication, and daemon/notify-send delivery.
"""

from __future__ import annotations

import fcntl
import hashlib
import html
import json
import os
import re
import socket
import subprocess
import time
from typing import Any, Dict, List, Optional, Tuple

STATE_DIR = os.path.expanduser("~/.local/state/agent-notifications")
RECENT_FILE = os.path.join(STATE_DIR, "recent.json")
RECENT_LOCK = os.path.join(STATE_DIR, "recent.lock")
ICONS_DIR = os.path.expanduser("~/.local/share/agent-notifications/icons")
DAEMON_SOCK_NAME = "agent-notify-daemon.sock"
ALL_DESKTOPS = 0xFFFFFFFF

APP_ICON_SLUGS = {
    "VS Code": "vscode",
    "Terminator": "terminator",
    "Claude Desktop": "claude-desktop",
    "Codex Desktop": "codex-desktop",
    "Cursor": "cursor",
    "OpenCode": "opencode",
    "Agent Deck": "agent-deck",
    "GNOME Terminal": "terminal",
    "Kitty": "terminal",
    "Alacritty": "terminal",
    "WezTerm": "terminal",
    "Konsole": "terminal",
    "Tilix": "terminal",
    "XTerm": "terminal",
    "URxvt": "terminal",
    "Foot": "terminal",
    "Xfce Terminal": "terminal",
    "MATE Terminal": "terminal",
    "Terminal": "terminal",
    "tmux": "terminal",
    "SSH": "ssh",
}

KNOWN_AGENT_SLUGS = {"claude", "codex", "agy", "copilot", "kiro", "vibe"}

IGNORED_WM_CLASSES = {
    "gjs",
    "gnome-shell",
    "agent-notify-back",
    "agentnotifyback",
    "agent-notify-bar",
    "agentnotifybar",
    "agent-notify-toast",
    "agentnotifytoast",
}
IGNORED_TITLES = {"desktop icons 1", "desktop icons 2"}

GENERIC_TERMINAL_COMMS = {
    "gnome-terminal-server",
    "gnome-terminal-",
    "gnome-terminal",
    "kitty",
    "alacritty",
    "wezterm-gui",
    "wezterm",
    "konsole",
    "tilix",
    "xterm",
    "urxvt",
    "foot",
    "xfce4-terminal",
    "mate-terminal",
}

GENERIC_TERMINAL_DISPLAY = {
    "gnome-terminal-server": "GNOME Terminal",
    "gnome-terminal-": "GNOME Terminal",
    "gnome-terminal": "GNOME Terminal",
    "kitty": "Kitty",
    "alacritty": "Alacritty",
    "wezterm-gui": "WezTerm",
    "wezterm": "WezTerm",
    "konsole": "Konsole",
    "tilix": "Tilix",
    "xterm": "XTerm",
    "urxvt": "URxvt",
    "foot": "Foot",
    "xfce4-terminal": "Xfce Terminal",
    "mate-terminal": "MATE Terminal",
}

_STOP_WORDS = {
    "the",
    "and",
    "for",
    "with",
    "home",
    "mnt",
    "codes",
    "src",
    "github",
    "packages",
} | {
    tok
    for tok in (
        os.environ.get("USER", "").lower(),
        os.path.basename(os.path.expanduser("~")).lower(),
    )
    if tok
}

SAFE_CONTEXT_ENV_KEYS = (
    "TERMINATOR_DBUS_NAME",
    "TERMINATOR_DBUS_PATH",
    "TERMINATOR_UUID",
    "TMUX",
    "TMUX_PANE",
    "TERM_PROGRAM",
    "CLAUDE_CODE_ENTRYPOINT",
    "CLAUDE_CODE_SESSION_NAME",
    "ORCA_PANE_KEY",
    "ORCA_AGENT_PANE",
    "ORCA_WORKSPACE_NAME",
    "ORCA_TAB_NAME",
    "WINDOWID",
    "PWD",
)


def extract_context_env(env: Dict[str, str]) -> Dict[str, str]:
    """Return only non-secret env vars needed for host-app/window resolution."""
    out: Dict[str, str] = {}
    for k in SAFE_CONTEXT_ENV_KEYS:
        v = env.get(k)
        if v:
            out[k] = str(v)
    return out


class X11WindowCache:
    """Event-invalidated cache for X11 desktop names, monitors, and client windows."""

    def __init__(self, disp, windows_ttl: float = 1.5, monitors_ttl: float = 30.0) -> None:
        self.disp = disp
        self.windows_ttl = windows_ttl
        self.monitors_ttl = monitors_ttl
        self._desktop_names: List[str] = []
        self._desktop_names_dirty = True
        self._monitors: List[Dict[str, Any]] = []
        self._monitors_ts = 0.0
        self._windows: List[Dict[str, Any]] = []
        self._by_xid: Dict[int, Dict[str, Any]] = {}
        self._windows_ts = 0.0
        self._windows_dirty = True

    def mark_dirty(self, desktop_names: bool = False, monitors: bool = False) -> None:
        self._windows_dirty = True
        if desktop_names:
            self._desktop_names_dirty = True
        if monitors:
            self._monitors_ts = 0.0

    def get_desktop_names(self) -> List[str]:
        if self._desktop_names_dirty:
            try:
                self._desktop_names = get_desktop_names(self.disp)
            except Exception:
                self._desktop_names = []
            self._desktop_names_dirty = False
        return self._desktop_names

    def get_monitors(self) -> List[Dict[str, Any]]:
        now = time.monotonic()
        if not self._monitors or (now - self._monitors_ts) > self.monitors_ttl:
            try:
                self._monitors = get_monitors(self.disp)
            except Exception:
                pass
            self._monitors_ts = now
        return self._monitors

    def get_windows(self, force: bool = False) -> List[Dict[str, Any]]:
        now = time.monotonic()
        if (
            not force
            and not self._windows_dirty
            and self._windows
            and (now - self._windows_ts) < self.windows_ttl
        ):
            return self._windows
        from Xlib import X

        try:
            root = self.disp.screen().root
            desktop_names = self.get_desktop_names()
            monitors = self.get_monitors()
            clients_prop = root.get_full_property(
                self.disp.intern_atom("_NET_CLIENT_LIST"), X.AnyPropertyType
            )
            if not clients_prop:
                self._windows = []
                self._by_xid = {}
                self._windows_dirty = False
                self._windows_ts = now
                return self._windows

            a_pid = self.disp.intern_atom("_NET_WM_PID")
            a_desk = self.disp.intern_atom("_NET_WM_DESKTOP")
            a_name = self.disp.intern_atom("_NET_WM_NAME")

            windows: List[Dict[str, Any]] = []
            by_xid: Dict[int, Dict[str, Any]] = {}
            for wid in clients_prop.value:
                xid = int(wid)
                win = self.disp.create_resource_object("window", xid)
                try:
                    pid_p = win.get_full_property(a_pid, X.AnyPropertyType)
                    desk_p = win.get_full_property(a_desk, X.AnyPropertyType)
                    name_p = win.get_full_property(a_name, X.AnyPropertyType)
                    wm_class = tuple(str(c) for c in (win.get_wm_class() or ("", "")))
                    pid = int(pid_p.value[0]) if pid_p and pid_p.value else None
                    desktop = int(desk_p.value[0]) if desk_p and desk_p.value else None
                    title = _decode_prop_str(name_p) if name_p else (win.get_wm_name() or "")
                    try:
                        x, y, w, h = _window_geometry_root(self.disp, win)
                    except Exception:
                        x, y, w, h = 0, 0, 0, 0

                    workspace_label: Optional[str] = None
                    if desktop is not None and desktop != ALL_DESKTOPS and 0 <= desktop < len(desktop_names):
                        workspace_label = desktop_names[desktop]
                    elif desktop == ALL_DESKTOPS:
                        workspace_label = _label_for_sticky_window(x, y, w, h, monitors)

                    entry = {
                        "xid": xid,
                        "pid": pid,
                        "desktop": desktop,
                        "wm_class": wm_class,
                        "title": title,
                        "x": x,
                        "y": y,
                        "w": w,
                        "h": h,
                        "workspace_label": workspace_label,
                    }
                    windows.append(entry)
                    by_xid[xid] = entry
                except Exception:
                    continue
            self._windows = windows
            self._by_xid = by_xid
            self._windows_dirty = False
            self._windows_ts = now
        except Exception:
            pass
        return self._windows

    def get_snapshot(self, xid: int, force: bool = False) -> Optional[Dict[str, Any]]:
        if not xid or xid <= 0:
            return None
        self.get_windows(force=force)
        entry = self._by_xid.get(int(xid))
        if not entry and not force:
            self.get_windows(force=True)
            entry = self._by_xid.get(int(xid))
        if not entry:
            return None
        wm_class = entry["wm_class"]
        cls_low = {c.lower() for c in wm_class if c}
        if cls_low & IGNORED_WM_CLASSES:
            return None
        title = entry["title"] or ""
        if title.strip().lower() in IGNORED_TITLES:
            return None
        app, icon_hint = classify_window_app(wm_class, title)
        return {
            "xid": int(entry["xid"]),
            "desktop": entry["desktop"],
            "workspace": entry["workspace_label"] or "Local",
            "app": app,
            "icon_hint": icon_hint,
            "title": title,
            "wm_class": wm_class,
        }


def get_runtime_dir() -> str:
    return os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}"


def get_daemon_socket_path() -> str:
    return os.path.join(get_runtime_dir(), DAEMON_SOCK_NAME)


def ensure_dbus_env() -> None:
    if not os.environ.get("DBUS_SESSION_BUS_ADDRESS"):
        bus_path = os.path.join(get_runtime_dir(), "bus")
        if os.path.exists(bus_path):
            os.environ["DBUS_SESSION_BUS_ADDRESS"] = f"unix:path={bus_path}"


def get_display():
    """Open an Xlib Display connection, trying DISPLAY, :1, then :0."""
    from Xlib import display as xdisplay

    candidates = []
    if os.environ.get("DISPLAY"):
        candidates.append(os.environ["DISPLAY"])
    for fallback in (":1", ":0"):
        if fallback not in candidates:
            candidates.append(fallback)
    last_err = None
    for disp_name in candidates:
        try:
            return xdisplay.Display(disp_name)
        except Exception as exc:
            last_err = exc
    if last_err:
        raise last_err
    raise RuntimeError("No X11 display available")


def _decode_prop_str(prop) -> str:
    if not prop:
        return ""
    val = prop.value
    if isinstance(val, bytes):
        return val.decode("utf-8", "replace")
    if isinstance(val, str):
        return val
    return str(val)


def get_desktop_names(disp) -> List[str]:
    root = disp.screen().root
    atom = disp.intern_atom("_NET_DESKTOP_NAMES")
    prop = root.get_full_property(atom, 0)
    if not prop or not prop.value:
        return []
    raw = prop.value
    if isinstance(raw, bytes):
        return [s for s in raw.decode("utf-8", "replace").split("\x00") if s]
    return [s for s in str(raw).split("\x00") if s]


def get_monitors(disp) -> List[Dict[str, Any]]:
    """Return monitor geometries ordered with primary first."""
    monitors: List[Dict[str, Any]] = []
    try:
        from Xlib.ext import randr

        root = disp.screen().root
        res = randr.get_monitors(root, is_active=True)
        raw_mons = getattr(res, "monitors", []) or []
        for m in raw_mons:
            name = ""
            try:
                name = disp.get_atom_name(m.name)
            except Exception:
                pass
            monitors.append(
                {
                    "name": name or "monitor",
                    "x": int(m.x),
                    "y": int(m.y),
                    "w": int(m.width_in_pixels),
                    "h": int(m.height_in_pixels),
                    "primary": bool(m.primary),
                }
            )
    except Exception:
        monitors = []

    if not monitors:
        try:
            proc = subprocess.run(
                ["xrandr", "--listmonitors"],
                capture_output=True,
                text=True,
                timeout=1.0,
                check=False,
            )
            if proc.returncode == 0:
                for line in proc.stdout.splitlines()[1:]:
                    m = re.match(
                        r"^\s*\d+:\s+(\+?)(\*?)\S+\s+(\d+)/\d+x(\d+)/\d+\+(-?\d+)\+(-?\d+)\s+(\S+)",
                        line,
                    )
                    if m:
                        monitors.append(
                            {
                                "name": m.group(7),
                                "x": int(m.group(5)),
                                "y": int(m.group(6)),
                                "w": int(m.group(3)),
                                "h": int(m.group(4)),
                                "primary": bool(m.group(2)),
                            }
                        )
        except Exception:
            pass

    if not monitors:
        scr = disp.screen()
        monitors.append(
            {
                "name": "primary",
                "x": 0,
                "y": 0,
                "w": int(scr.width_in_pixels),
                "h": int(scr.height_in_pixels),
                "primary": True,
            }
        )

    # Sort primary first, then left-to-right
    monitors.sort(key=lambda m: (0 if m["primary"] else 1, m["x"], m["y"]))
    return monitors


def _window_geometry_root(disp, win) -> Tuple[int, int, int, int]:
    root = disp.screen().root
    geom = win.get_geometry()
    trans = win.translate_coords(root, 0, 0)
    # translate_coords(root, 0, 0) gives root relative to win, so negate for win relative to root.
    x = -int(trans.x)
    y = -int(trans.y)
    return x, y, int(geom.width), int(geom.height)


def _label_for_sticky_window(
    x: int, y: int, w: int, h: int, monitors: List[Dict[str, Any]]
) -> str:
    if len(monitors) <= 1:
        return "All WS"
    cx = x + w // 2
    cy = y + h // 2
    matched_idx = None
    for idx, m in enumerate(monitors):
        if m["x"] <= cx < m["x"] + m["w"] and m["y"] <= cy < m["y"] + m["h"]:
            matched_idx = idx
            break
    if matched_idx is None:
        return "All WS"
    if monitors[matched_idx]["primary"]:
        return "All WS"
    if len(monitors) == 2:
        return "Monitor 2"
    return f"Monitor {matched_idx + 1}"


def list_x11_windows(disp=None) -> List[Dict[str, Any]]:
    """List top-level X11 client windows with workspace/monitor labels."""
    from Xlib import X

    owns_disp = disp is None
    if owns_disp:
        disp = get_display()
    try:
        root = disp.screen().root
        desktop_names = get_desktop_names(disp)
        monitors = get_monitors(disp)
        clients_prop = root.get_full_property(
            disp.intern_atom("_NET_CLIENT_LIST"), X.AnyPropertyType
        )
        if not clients_prop:
            return []

        a_pid = disp.intern_atom("_NET_WM_PID")
        a_desk = disp.intern_atom("_NET_WM_DESKTOP")
        a_name = disp.intern_atom("_NET_WM_NAME")

        windows: List[Dict[str, Any]] = []
        for wid in clients_prop.value:
            xid = int(wid)
            win = disp.create_resource_object("window", xid)
            try:
                pid_p = win.get_full_property(a_pid, X.AnyPropertyType)
                desk_p = win.get_full_property(a_desk, X.AnyPropertyType)
                name_p = win.get_full_property(a_name, X.AnyPropertyType)
                wm_class = win.get_wm_class() or ("", "")
                pid = int(pid_p.value[0]) if pid_p and pid_p.value else None
                desktop = int(desk_p.value[0]) if desk_p and desk_p.value else None
                title = _decode_prop_str(name_p) if name_p else (win.get_wm_name() or "")
                try:
                    x, y, w, h = _window_geometry_root(disp, win)
                except Exception:
                    x, y, w, h = 0, 0, 0, 0

                workspace_label: Optional[str] = None
                if desktop is not None and desktop != ALL_DESKTOPS and 0 <= desktop < len(desktop_names):
                    workspace_label = desktop_names[desktop]
                elif desktop == ALL_DESKTOPS:
                    workspace_label = _label_for_sticky_window(x, y, w, h, monitors)

                windows.append(
                    {
                        "xid": xid,
                        "pid": pid,
                        "desktop": desktop,
                        "wm_class": tuple(str(c) for c in wm_class),
                        "title": title,
                        "x": x,
                        "y": y,
                        "w": w,
                        "h": h,
                        "workspace_label": workspace_label,
                    }
                )
            except Exception:
                continue
        return windows
    finally:
        if owns_disp:
            try:
                disp.close()
            except Exception:
                pass


def _read_proc_info(pid: int) -> Optional[Tuple[int, str, str]]:
    """Return (ppid, comm, cmdline) for a PID."""
    try:
        with open(f"/proc/{pid}/comm", "r", encoding="utf-8", errors="replace") as f:
            comm = f.read().strip()
        with open(f"/proc/{pid}/stat", "r", encoding="utf-8", errors="replace") as f:
            stat = f.read()
        ppid = int(stat[stat.rfind(")") + 2 :].split()[1])
        with open(f"/proc/{pid}/cmdline", "rb") as f:
            cmd = f.read().replace(b"\x00", b" ").decode("utf-8", "replace").strip()
        return ppid, comm, cmd
    except Exception:
        return None


def _read_proc_env(pid: int) -> Dict[str, str]:
    env: Dict[str, str] = {}
    try:
        with open(f"/proc/{pid}/environ", "rb") as f:
            raw = f.read().split(b"\x00")
        for item in raw:
            if b"=" in item:
                k, v = item.split(b"=", 1)
                env[k.decode("utf-8", "replace")] = v.decode("utf-8", "replace")
    except Exception:
        pass
    return env


def get_ancestor_chain(start_pid: int) -> List[Dict[str, Any]]:
    """Walk /proc/<pid> ancestors from start_pid up to PID 1."""
    chain: List[Dict[str, Any]] = []
    seen = set()
    cur = start_pid
    while cur > 1 and cur not in seen and len(chain) < 64:
        seen.add(cur)
        info = _read_proc_info(cur)
        if not info:
            break
        ppid, comm, cmd = info
        chain.append({"pid": cur, "ppid": ppid, "comm": comm, "cmd": cmd})
        if ppid <= 1 or ppid == cur:
            break
        cur = ppid
    return chain


def _tokens(text: str) -> set:
    parts = re.split(r"[^a-z0-9]+", (text or "").lower())
    return {p for p in parts if len(p) >= 2 and p not in _STOP_WORDS}


def _cwd_ws_overlap(cwd: str, workspace_label: Optional[str]) -> int:
    if not cwd or not workspace_label:
        return 0
    ws_toks = _tokens(workspace_label)
    if not ws_toks:
        return 0
    # Weight deeper/more specific path components slightly more via direct substring match too.
    norm_cwd = re.sub(r"[^a-z0-9]+", " ", cwd.lower())
    norm_ws = re.sub(r"[^a-z0-9]+", " ", workspace_label.lower()).strip()
    score = 0
    if norm_ws and len(norm_ws) >= 3 and norm_ws in norm_cwd:
        score += 10
    score += len(_tokens(cwd) & ws_toks) * 3
    # Also handle concatenated workspace names like "WebApp" vs "Web App"
    compact_ws = re.sub(r"[^a-z0-9]+", "", workspace_label.lower())
    compact_cwd = re.sub(r"[^a-z0-9]+", "", cwd.lower())
    if compact_ws and len(compact_ws) >= 4 and compact_ws in compact_cwd:
        score += 8
    return score


def _class_matches(win: Dict[str, Any], *needles: str) -> bool:
    cls_str = " ".join(win.get("wm_class") or ()).lower()
    return any(n.lower() in cls_str for n in needles)


def get_project_name(cwd: str) -> str:
    """Fast pure-Python project name detection (handles git repos and worktrees)."""
    if not cwd:
        return ""
    home = os.path.normpath(os.path.expanduser("~"))
    norm_cwd = os.path.normpath(os.path.expanduser(cwd))
    if norm_cwd == home:
        return "~"
    cur = norm_cwd
    for _ in range(16):
        git_marker = os.path.join(cur, ".git")
        if os.path.isfile(git_marker) or (
            os.path.isdir(git_marker) and os.path.isfile(os.path.join(git_marker, "HEAD"))
        ):
            return os.path.basename(cur.rstrip("/")) or cur
        parent = os.path.dirname(cur)
        if parent == cur or parent == home:
            break
        cur = parent
    return os.path.basename(norm_cwd.rstrip("/")) or norm_cwd


def _query_tmux(env: Dict[str, str]) -> Optional[Dict[str, Any]]:
    tmux_val = env.get("TMUX") or ""
    if not tmux_val:
        return None
    socket_path = tmux_val.split(",", 1)[0]
    pane_id = env.get("TMUX_PANE") or ""
    if not socket_path or not os.path.exists(socket_path):
        return None

    info: Dict[str, Any] = {
        "socket": socket_path,
        "pane": pane_id,
        "session": "",
        "window_index": "",
        "window_name": "",
        "pane_index": "",
        "client_pid": None,
        "label": "",
    }
    try:
        cmd = ["tmux", "-S", socket_path, "display-message", "-p"]
        if pane_id:
            cmd.extend(["-t", pane_id])
        cmd.append("#{session_name}\t#{window_index}\t#{window_name}\t#{pane_index}")
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=1.5, check=False)
        if proc.returncode == 0 and proc.stdout.strip():
            parts = proc.stdout.rstrip("\n").split("\t")
            if len(parts) >= 3:
                info["session"] = parts[0]
                info["window_index"] = parts[1]
                info["window_name"] = parts[2]
                if len(parts) >= 4:
                    info["pane_index"] = parts[3]
                if info["window_name"]:
                    info["label"] = f"{info['session']}:{info['window_index']}({info['window_name']})"
                else:
                    info["label"] = f"{info['session']}:{info['window_index']}"
    except Exception:
        pass

    if info["session"]:
        try:
            proc = subprocess.run(
                [
                    "tmux",
                    "-S",
                    socket_path,
                    "list-clients",
                    "-t",
                    info["session"],
                    "-F",
                    "#{client_pid}\t#{client_activity}",
                ],
                capture_output=True,
                text=True,
                timeout=1.5,
                check=False,
            )
            if proc.returncode == 0 and proc.stdout.strip():
                best_pid = None
                best_act = -1
                for line in proc.stdout.splitlines():
                    p = line.split("\t")
                    if len(p) >= 2:
                        try:
                            cpid = int(p[0])
                            cact = int(p[1])
                        except ValueError:
                            continue
                        if cact >= best_act:
                            best_act = cact
                            best_pid = cpid
                info["client_pid"] = best_pid
        except Exception:
            pass
    return info


def _terminator_dbus_titles(env: Dict[str, str], dbus_bus=None) -> Tuple[str, str]:
    """Query Terminator D-Bus for (window_title, tab_title). Safe against VPaned bug."""
    dbus_name = env.get("TERMINATOR_DBUS_NAME") or ""
    dbus_path = env.get("TERMINATOR_DBUS_PATH") or "/net/tenshu/Terminator2"
    term_uuid = env.get("TERMINATOR_UUID") or ""
    if not dbus_name or not term_uuid:
        return "", ""
    win_title = ""
    tab_title = ""
    try:
        import dbus

        if dbus_bus is None:
            ensure_dbus_env()
            bus = dbus.SessionBus()
        else:
            bus = dbus_bus
        obj = bus.get_object(dbus_name, dbus_path)
        iface = dbus.Interface(obj, dbus_name)
        try:
            res = iface.get_dbus_method("get_window_title")(term_uuid, timeout=0.25)
            if res:
                win_title = str(res)
        except Exception:
            pass
        try:
            res = iface.get_dbus_method("get_tab_title")(term_uuid, timeout=0.25)
            if res:
                tab_title = str(res)
        except Exception:
            pass
    except Exception:
        pass
    return win_title, tab_title


def get_terminator_focused_uuid(
    dbus_name: str,
    dbus_path: str = "/net/tenshu/Terminator2",
    dbus_bus=None,
) -> str:
    """Return the currently focused Terminator terminal UUID, or empty string."""
    if not dbus_name:
        return ""
    try:
        import dbus

        bus = dbus_bus if dbus_bus is not None else dbus.SessionBus()
        obj = bus.get_object(dbus_name, dbus_path or "/net/tenshu/Terminator2")
        iface = dbus.Interface(obj, dbus_name)
        res = iface.get_dbus_method("get_focused_terminal")(timeout=0.25)
        return str(res) if res else ""
    except Exception:
        return ""


def build_source_key(
    agent_key: str,
    session_id: str = "",
    target: Optional[Dict[str, Any]] = None,
    cluster: str = "",
    source_node: str = "",
    project: str = "",
    tmux_ctx: str = "",
    cwd: str = "",
) -> str:
    """Build a unique per-agent identity key so siblings in one window stay isolated."""
    ak = (agent_key or "generic").lower().strip()
    if cluster:
        return f"ssh:{cluster}:{ak}:{source_node}:{project}:{tmux_ctx}"
    sid = (session_id or "").strip()
    if sid:
        return f"sess:{ak}:{sid}"
    tgt = target if isinstance(target, dict) else {}
    term_uuid = str(tgt.get("terminator_uuid") or "").strip()
    if term_uuid:
        return f"term:{ak}:{term_uuid}"
    tmux_pane = str(tgt.get("tmux_pane") or "").strip()
    if tmux_pane:
        tmux_sock = str(tgt.get("tmux_socket") or "").strip()
        return f"tmux:{ak}:{tmux_sock}:{tmux_pane}"
    xid = tgt.get("xid")
    if xid and cwd:
        return f"win:{ak}:{xid}:{cwd}"
    return ""


def _match_claude_desktop(
    windows: List[Dict[str, Any]], pid: Optional[int], session_name: str, cwd: str
) -> Optional[Dict[str, Any]]:
    candidates = [
        w for w in windows if (pid and w["pid"] == pid) or _class_matches(w, "com.anthropic.claude")
    ]
    if not candidates:
        return None
    if session_name:
        sn_low = session_name.strip().lower()
        exact = [w for w in candidates if (w["title"] or "").strip() == session_name.strip()]
        if not exact:
            exact = [w for w in candidates if (w["title"] or "").strip().lower() == sn_low]
        if exact:
            if len(exact) == 1:
                return exact[0]
            return max(exact, key=lambda w: (_cwd_ws_overlap(cwd, w["workspace_label"]), w["xid"]))
        # Substring fallback
        sub = [w for w in candidates if sn_low in (w["title"] or "").lower()]
        if sub:
            return max(sub, key=lambda w: (_cwd_ws_overlap(cwd, w["workspace_label"]), w["xid"]))
    # Fallback by workspace overlap
    return max(candidates, key=lambda w: (_cwd_ws_overlap(cwd, w["workspace_label"]), w["xid"]))


def _match_vscode(
    windows: List[Dict[str, Any]],
    pid: Optional[int],
    cwd: str,
    project: str,
    app_class_needles: Tuple[str, ...],
) -> Optional[Dict[str, Any]]:
    candidates = [
        w
        for w in windows
        if ((pid and w["pid"] == pid) or _class_matches(w, *app_class_needles))
        and "[ssh:" not in (w["title"] or "").lower()
    ]
    if not candidates:
        return None
    if len(candidates) == 1:
        return candidates[0]

    folder_candidates: List[str] = []
    if project and project != "~":
        folder_candidates.append(project.lower())
    if cwd:
        cur = os.path.normpath(cwd)
        for _ in range(4):
            base = os.path.basename(cur)
            if base and base.lower() not in folder_candidates:
                folder_candidates.append(base.lower())
            parent = os.path.dirname(cur)
            if parent == cur:
                break
            cur = parent

    def score(w: Dict[str, Any]) -> Tuple[int, int, int]:
        title = (w["title"] or "").lower()
        # VS Code titles are typically: "file - Folder - Visual Studio Code" or "Folder - Visual Studio Code"
        segments = [s.strip() for s in title.split(" - ")]
        title_score = 0
        for idx, folder in enumerate(folder_candidates):
            weight = max(10, 40 - idx * 10)
            if any(seg == folder for seg in segments):
                title_score = max(title_score, weight + 20)
            elif folder in title:
                title_score = max(title_score, weight)
        ws_score = _cwd_ws_overlap(cwd, w["workspace_label"])
        # Prefer windows assigned to a named workspace over sticky/All WS
        named_bonus = 1 if (w["desktop"] is not None and w["desktop"] != ALL_DESKTOPS) else 0
        return (title_score, ws_score, named_bonus)

    return max(candidates, key=score)


def _match_terminator(
    windows: List[Dict[str, Any]],
    pid: Optional[int],
    win_title: str,
    cwd: str,
    project: str,
) -> Optional[Dict[str, Any]]:
    candidates = [
        w for w in windows if (pid and w["pid"] == pid) or _class_matches(w, "terminator")
    ]
    if not candidates:
        return None
    if win_title:
        exact = [w for w in candidates if w["title"] == win_title]
        if exact:
            if len(exact) == 1:
                return exact[0]
            return max(exact, key=lambda w: _cwd_ws_overlap(cwd, w["workspace_label"]))

    cwd_norm = os.path.normpath(cwd).lower() if cwd else ""
    base_low = os.path.basename(cwd_norm) if cwd_norm else ""
    proj_low = (project or "").lower()

    def score(w: Dict[str, Any]) -> Tuple[int, int, int]:
        title = (w["title"] or "").lower()
        t_score = 0
        if cwd_norm and len(cwd_norm) > 2 and cwd_norm in title:
            t_score = 50
        elif proj_low and proj_low != "~" and len(proj_low) >= 2 and proj_low in title:
            t_score = 35
        elif base_low and len(base_low) >= 2 and base_low in title:
            t_score = 25
        ws_score = _cwd_ws_overlap(cwd, w["workspace_label"])
        named_bonus = 1 if (w["desktop"] is not None and w["desktop"] != ALL_DESKTOPS) else 0
        return (t_score, ws_score, named_bonus)

    best = max(candidates, key=score)
    if score(best) == (0, 0, 0):
        return None
    return best


def _match_by_window_id_or_pids(
    windows: List[Dict[str, Any]],
    env: Dict[str, str],
    ancestor_pids: List[int],
    cwd: str,
) -> Optional[Dict[str, Any]]:
    wid_str = env.get("WINDOWID") or ""
    if wid_str:
        try:
            wid = int(wid_str, 0)
            for w in windows:
                if w["xid"] == wid:
                    return w
        except ValueError:
            pass
    pid_set = set(ancestor_pids)
    matches = [w for w in windows if w["pid"] in pid_set]
    if not matches:
        return None
    if len(matches) == 1:
        return matches[0]
    return max(matches, key=lambda w: _cwd_ws_overlap(cwd, w["workspace_label"]))


def _classify_app_from_chain(chain: List[Dict[str, Any]], env: Dict[str, str]) -> Tuple[Optional[str], Optional[int]]:
    """Return (app_key, app_pid) for the NEAREST GUI host app in the ancestor chain."""
    for node in chain:
        comm = node["comm"].lower()
        cmd = node["cmd"].lower()
        pid = node["pid"]
        if comm == "claude-desktop" or "/claude-desktop" in cmd:
            return "claude-desktop", pid
        if comm in ("code", "code-insiders") or "/usr/share/code/code" in cmd:
            return "vscode", pid
        if comm == "cursor" or "/cursor/cursor" in cmd:
            return "cursor", pid
        if comm == "windsurf" or "/windsurf/windsurf" in cmd:
            return "windsurf", pid
        if comm == "chatgpt" or "codex-desktop" in cmd:
            return "codex-desktop", pid
        if comm == "orca" or "/orca" in cmd and "orca-agent" not in cmd:
            return "orca", pid
        if comm == "opencode" or "opencode-desktop" in cmd:
            return "opencode", pid
        if comm == "terminator":
            return "terminator", pid
        if comm in GENERIC_TERMINAL_COMMS:
            return comm, pid

    # Env-only fallbacks when the ancestor PID wasn't visible
    ep = env.get("CLAUDE_CODE_ENTRYPOINT", "")
    if ep == "claude-desktop":
        return "claude-desktop", None
    if ep == "claude-vscode" or env.get("TERM_PROGRAM") == "vscode":
        return "vscode", None
    if env.get("ORCA_PANE_KEY") or env.get("ORCA_AGENT_PANE"):
        return "orca", None
    if env.get("TERMINATOR_UUID"):
        return "terminator", None
    return None, None


def detect_agent_from_chain(chain: List[Dict[str, Any]]) -> Optional[str]:
    for node in chain:
        comm = node["comm"].lower()
        if comm == "codex":
            return "codex"
        if comm == "claude":
            return "claude"
    return None


def resolve_local_context(
    cwd: str = "",
    env: Optional[Dict[str, str]] = None,
    pid: Optional[int] = None,
    chain: Optional[List[Dict[str, Any]]] = None,
    windows: Optional[List[Dict[str, Any]]] = None,
    tmux_info: Optional[Dict[str, Any]] = None,
    dbus_bus=None,
) -> Dict[str, Any]:
    """Resolve workspace, host app, X11 window target, tmux info, and project name."""
    eff_env = dict(os.environ if env is None else env)
    start_pid = pid if pid is not None else os.getpid()
    eff_cwd = cwd or eff_env.get("PWD") or ""
    project = get_project_name(eff_cwd)

    eff_chain = chain if chain is not None else get_ancestor_chain(start_pid)
    agent_detected = detect_agent_from_chain(eff_chain)

    eff_tmux = tmux_info if tmux_info is not None else _query_tmux(eff_env)
    effective_chain = eff_chain
    effective_env = eff_env
    if eff_tmux and eff_tmux.get("client_pid"):
        client_env = _read_proc_env(int(eff_tmux["client_pid"]))
        if client_env:
            effective_env = client_env
        effective_chain = get_ancestor_chain(int(eff_tmux["client_pid"]))

    app_key, app_pid = _classify_app_from_chain(effective_chain, effective_env)
    app_label = ""
    session_name = eff_env.get("CLAUDE_CODE_SESSION_NAME", "").strip()
    tab_title = ""

    if windows is None:
        try:
            windows = list_x11_windows()
        except Exception:
            windows = []

    matched_win: Optional[Dict[str, Any]] = None

    if app_key == "claude-desktop":
        app_label = "Claude Desktop"
        matched_win = _match_claude_desktop(windows, app_pid, session_name, eff_cwd)
    elif app_key == "vscode":
        app_label = "VS Code"
        matched_win = _match_vscode(
            windows, app_pid, eff_cwd, project, ("vscode", "com.microsoft.vscode")
        )
    elif app_key == "cursor":
        app_label = "Cursor"
        matched_win = _match_vscode(windows, app_pid, eff_cwd, project, ("cursor",))
    elif app_key == "windsurf":
        app_label = "Windsurf"
        matched_win = _match_vscode(windows, app_pid, eff_cwd, project, ("windsurf",))
    elif app_key == "codex-desktop":
        app_label = "Codex Desktop"
        cands = [
            w for w in windows if (app_pid and w["pid"] == app_pid) or _class_matches(w, "codex-desktop")
        ]
        if cands:
            matched_win = cands[0]
    elif app_key == "orca":
        app_label = "Orca"
        orca_ws = effective_env.get("ORCA_WORKSPACE_NAME") or ""
        orca_tab = effective_env.get("ORCA_TAB_NAME") or ""
        if orca_tab:
            tab_title = orca_tab
        elif orca_ws and not session_name:
            session_name = orca_ws
        cands = [w for w in windows if (app_pid and w["pid"] == app_pid) or _class_matches(w, "orca")]
        if cands:
            matched_win = max(cands, key=lambda w: _cwd_ws_overlap(eff_cwd, w["workspace_label"]))
    elif app_key == "opencode":
        app_label = "OpenCode"
        cands = [
            w for w in windows if (app_pid and w["pid"] == app_pid) or _class_matches(w, "opencode")
        ]
        if cands:
            matched_win = cands[0]
    elif app_key == "terminator":
        app_label = "Terminator"
        win_title, tab_title = _terminator_dbus_titles(effective_env, dbus_bus=dbus_bus)
        matched_win = _match_terminator(windows, app_pid, win_title, eff_cwd, project)
    elif app_key in GENERIC_TERMINAL_COMMS:
        app_label = GENERIC_TERMINAL_DISPLAY.get(app_key, app_key)
        anc_pids = [n["pid"] for n in effective_chain]
        matched_win = _match_by_window_id_or_pids(windows, effective_env, anc_pids, eff_cwd)
    else:
        anc_pids = [n["pid"] for n in effective_chain]
        matched_win = _match_by_window_id_or_pids(windows, effective_env, anc_pids, eff_cwd)

    workspace_label = ""
    target: Dict[str, Any] = {}

    if matched_win:
        workspace_label = matched_win.get("workspace_label") or ""
        target = {
            "xid": matched_win["xid"],
            "desktop": matched_win["desktop"],
            "fallback_title": matched_win.get("title") or "",
            "fallback_class": (matched_win.get("wm_class") or ("",))[0],
        }
        if app_key == "terminator":
            t_uuid = effective_env.get("TERMINATOR_UUID") or ""
            t_dbus = effective_env.get("TERMINATOR_DBUS_NAME") or ""
            t_path = effective_env.get("TERMINATOR_DBUS_PATH") or "/net/tenshu/Terminator2"
            if t_uuid:
                target["terminator_uuid"] = t_uuid
            if t_dbus:
                target["terminator_dbus"] = t_dbus
                target["terminator_dbus_path"] = t_path
    elif eff_tmux:
        sock_base = os.path.basename(eff_tmux["socket"])
        if not app_label:
            app_label = "Agent Deck" if sock_base == "agent-deck" else "tmux"
        workspace_label = "tmux"

    if eff_tmux:
        target["tmux_socket"] = eff_tmux["socket"]
        target["tmux_pane"] = eff_tmux["pane"]

    return {
        "agent_detected": agent_detected,
        "workspace": workspace_label,
        "app": app_label,
        "project": project,
        "session_name": session_name,
        "tab_title": tab_title,
        "tmux_label": eff_tmux["label"] if eff_tmux else "",
        "target": target if (target.get("xid") or target.get("tmux_socket")) else None,
        "window_title": matched_win.get("title") if matched_win else "",
    }


def find_ssh_window(
    label: str, alias: str, source_node: str = ""
) -> Optional[Dict[str, Any]]:
    """Find a local X11 window connected to a remote SSH host."""
    try:
        windows = list_x11_windows()
    except Exception:
        return None

    alias_low = (alias or "").lower()
    label_low = (label or "").lower()
    node_low = (source_node or "").lower()

    # Priority 1: VS Code remote SSH window
    for needle in (alias_low, label_low):
        if not needle:
            continue
        tag = f"[ssh: {needle}]"
        for w in windows:
            title_low = (w["title"] or "").lower()
            if _class_matches(w, "vscode", "cursor", "windsurf") and tag in title_low:
                app = "VS Code"
                if _class_matches(w, "cursor"):
                    app = "Cursor"
                elif _class_matches(w, "windsurf"):
                    app = "Windsurf"
                return {
                    "xid": w["xid"],
                    "desktop": w["desktop"],
                    "workspace_label": w["workspace_label"] or "",
                    "app": app,
                    "title": w["title"],
                }

    # Priority 2: Terminal window mentioning alias, label, or source_node
    for needle in (alias_low, label_low, node_low):
        if not needle or len(needle) < 3:
            continue
        for w in windows:
            if not _class_matches(
                w, "terminator", "gnome-terminal", "kitty", "alacritty", "wezterm", "konsole", "tilix", "xterm"
            ):
                continue
            title_low = (w["title"] or "").lower()
            if re.search(rf"(?<![a-z0-9]){re.escape(needle)}(?![a-z0-9])", title_low):
                app = "Terminator" if _class_matches(w, "terminator") else "Terminal"
                return {
                    "xid": w["xid"],
                    "desktop": w["desktop"],
                    "workspace_label": w["workspace_label"] or "",
                    "app": app,
                    "title": w["title"],
                }
    return None


def clean_line(text: str, max_len: int = 110) -> str:
    """Collapse whitespace, strip control chars and markdown prefixes, truncate cleanly."""
    if not text:
        return ""
    s = re.sub(r"[\x00-\x1f\x7f]+", " ", str(text))
    s = re.sub(r"\s+", " ", s).strip()
    # Strip leading markdown heading / bullet / bold / code fences
    s = re.sub(r"^(?:#{1,6}\s+|[-*•]\s+|>\s+)+", "", s)
    s = s.replace("`", "").replace("**", "").strip()
    if len(s) > max_len:
        s = s[: max_len - 3].rstrip() + "..."
    return s


def escape_markup(text: str) -> str:
    return html.escape(text or "", quote=False)


def _norm_cmp(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", (text or "").lower())


def get_notification_visuals(
    agent_key: str,
    event_kind: str = "complete",
    app: str = "",
    cluster: str = "",
) -> Dict[str, str]:
    """Return logo-first visual metadata: app_name, app_icon, image_path."""
    ak = (agent_key or "").lower().strip()
    if ak in ("gemini", "antigravity"):
        ak = "agy"
    agent_slug = ak if ak in KNOWN_AGENT_SLUGS else "generic"
    state = "attention" if event_kind == "attention" else "complete"

    image_candidate = os.path.join(ICONS_DIR, f"agent-{agent_slug}-{state}.png")
    image_path = image_candidate if os.path.isfile(image_candidate) else ""

    app_slug = APP_ICON_SLUGS.get(app) or ("ssh" if (cluster and not app) else "")
    app_icon = ""
    if app_slug:
        cand = os.path.join(ICONS_DIR, "apps", f"app-{app_slug}.png")
        if os.path.isfile(cand):
            app_icon = cand
    if not app_icon:
        hdr_cand = os.path.join(ICONS_DIR, f"agent-{agent_slug}-header.png")
        if os.path.isfile(hdr_cand):
            app_icon = hdr_cand
    if not app_icon:
        app_icon = "dialog-warning" if state == "attention" else "dialog-information"

    if cluster and app:
        app_name = f"{cluster} · {app}"
    elif cluster:
        app_name = f"{cluster} · SSH"
    elif app:
        app_name = app
    else:
        app_name = "Agent"

    return {
        "app_name": app_name,
        "app_icon": app_icon,
        "image_path": image_path,
    }


def format_card_fields(
    detail: str = "",
    workspace: str = "",
    app: str = "",
    project: str = "",
    session_name: str = "",
    tab_title: str = "",
    tmux_label: str = "",
    cluster: str = "",
    source_node: str = "",
    status_kind: str = "done",
) -> Dict[str, str]:
    """Return plain structured fields shared by both GTK3 cards and Pango notifications."""
    loc = workspace or cluster or "Local"
    loc_norm = _norm_cmp(loc)
    tag = f"[{loc}]"

    secondary = ""
    proj_clean = "" if (not project or project == "-") else project
    tmux_clean = "" if (not tmux_label or tmux_label == "-") else tmux_label

    if session_name and _norm_cmp(session_name) != loc_norm:
        secondary = session_name
    elif proj_clean and _norm_cmp(proj_clean) != loc_norm:
        secondary = proj_clean
    elif tmux_clean:
        secondary = tmux_clean

    title = f"{tag} · {secondary}" if secondary else tag

    meta_chips: List[str] = []
    sec_norm = _norm_cmp(secondary)
    if proj_clean and _norm_cmp(proj_clean) not in (loc_norm, sec_norm):
        meta_chips.append(proj_clean)
    if tab_title and _norm_cmp(tab_title) not in (loc_norm, sec_norm, _norm_cmp(proj_clean)):
        meta_chips.append(f"tab {tab_title}")
    if tmux_clean and _norm_cmp(tmux_clean) != sec_norm:
        meta_chips.append(f"tmux {tmux_clean}")
    if source_node:
        meta_chips.append(f"node {source_node}")

    meta = " · ".join(meta_chips)
    raw_detail = clean_line(detail, 130)
    sk = (status_kind or "done").lower()
    if sk == "done" and raw_detail.lower() in ("task completed.", "task completed"):
        raw_detail = ""

    subject = secondary or proj_clean or loc
    return {
        "loc": loc,
        "title": title,
        "subject": subject,
        "meta": meta,
        "detail": raw_detail,
        "status_kind": sk,
    }


def format_notification(
    agent_display: str = "",
    detail: str = "",
    workspace: str = "",
    app: str = "",
    project: str = "",
    session_name: str = "",
    tab_title: str = "",
    tmux_label: str = "",
    cluster: str = "",
    source_node: str = "",
    status_kind: str = "done",
) -> Tuple[str, str]:
    """Return (plain_title_without_agent_name, pango_escaped_body)."""
    f = format_card_fields(
        detail=detail,
        workspace=workspace,
        app=app,
        project=project,
        session_name=session_name,
        tab_title=tab_title,
        tmux_label=tmux_label,
        cluster=cluster,
        source_node=source_node,
        status_kind=status_kind,
    )
    title = f["title"]
    body_lines: List[str] = []
    if f["meta"]:
        body_lines.append(f"<i>{escape_markup(f['meta'])}</i>")

    esc = escape_markup(f["detail"])
    sk = f["status_kind"]
    if sk == "permission":
        body_lines.append(f"⚠ <b>Permission</b>  {esc}" if esc else "⚠ <b>Permission needed</b>")
    elif sk == "input":
        body_lines.append(f"💬 <b>Input needed</b>  {esc}" if esc else "💬 <b>Input needed</b>")
    elif sk == "idle":
        body_lines.append(f"⏳ <b>Waiting for input</b>  {esc}" if esc else "⏳ <b>Waiting for input</b>")
    elif sk == "attention":
        body_lines.append(f"⚠ <b>Attention</b>  {esc}" if esc else "⚠ <b>Needs your input</b>")
    else:
        body_lines.append(f"✓ <b>Done</b>  {esc}" if esc else "✓ Task completed")

    return title, "\n".join(body_lines)


def _get_x_timestamp(disp) -> int:
    """Acquire a fresh X11 server timestamp using a 1x1 unmapped helper window."""
    from Xlib import X, Xatom

    try:
        root = disp.screen().root
        helper = root.create_window(
            0,
            0,
            1,
            1,
            0,
            X.CopyFromParent,
            X.InputOnly,
            X.CopyFromParent,
            event_mask=X.PropertyChangeMask,
        )
        atom = disp.intern_atom("_AGENT_NOTIFY_TS")
        helper.change_property(atom, Xatom.STRING, 8, b"1")
        disp.flush()
        deadline = time.monotonic() + 0.5
        ts = X.CurrentTime
        while time.monotonic() < deadline:
            if disp.pending_events():
                ev = disp.next_event()
                if ev.type == X.PropertyNotify and ev.window.id == helper.id:
                    ts = int(ev.time)
                    break
            else:
                time.sleep(0.01)
        try:
            helper.destroy()
            disp.flush()
        except Exception:
            pass
        return ts
    except Exception:
        return X.CurrentTime


def focus_target(target: Optional[Dict[str, Any]]) -> bool:
    """Switch GNOME workspace, focus owning X11 window, and select tmux pane."""
    if not target:
        return False

    focused = False
    xid = target.get("xid")
    fallback_title = target.get("fallback_title") or ""
    fallback_class = target.get("fallback_class") or ""

    if xid or fallback_title:
        from Xlib import X
        from Xlib.protocol import event as xevent

        disp = None
        try:
            disp = get_display()
            root = disp.screen().root
            a_clients = disp.intern_atom("_NET_CLIENT_LIST")
            a_desk = disp.intern_atom("_NET_WM_DESKTOP")
            a_curr_desk = disp.intern_atom("_NET_CURRENT_DESKTOP")
            a_active = disp.intern_atom("_NET_ACTIVE_WINDOW")
            a_name = disp.intern_atom("_NET_WM_NAME")

            clients_prop = root.get_full_property(a_clients, X.AnyPropertyType)
            client_ids = [int(c) for c in (clients_prop.value if clients_prop else [])]

            chosen_xid = int(xid) if (xid and int(xid) in client_ids) else None
            if chosen_xid is None and fallback_title:
                ft_low = fallback_title.lower()
                fc_low = fallback_class.lower()
                for cid in client_ids:
                    w = disp.create_resource_object("window", cid)
                    try:
                        title = _decode_prop_str(w.get_full_property(a_name, X.AnyPropertyType)).lower()
                        cls = " ".join(w.get_wm_class() or ()).lower()
                        if ft_low in title and (not fc_low or fc_low in cls):
                            chosen_xid = cid
                            break
                    except Exception:
                        continue

            if chosen_xid is not None:
                win = disp.create_resource_object("window", chosen_xid)
                ts = _get_x_timestamp(disp)
                desk_p = win.get_full_property(a_desk, X.AnyPropertyType)
                desktop = int(desk_p.value[0]) if desk_p and desk_p.value else None
                mask = X.SubstructureRedirectMask | X.SubstructureNotifyMask

                if desktop is not None and desktop != ALL_DESKTOPS:
                    desk_ev = xevent.ClientMessage(
                        window=root,
                        client_type=a_curr_desk,
                        data=(32, [desktop, ts, 0, 0, 0]),
                    )
                    root.send_event(desk_ev, event_mask=mask)

                active_ev = xevent.ClientMessage(
                    window=win,
                    client_type=a_active,
                    data=(32, [2, ts, 0, 0, 0]),
                )
                root.send_event(active_ev, event_mask=mask)
                try:
                    win.configure(stack_mode=X.Above)
                except Exception:
                    pass
                disp.flush()
                disp.sync()
                focused = True
        finally:
            if disp is not None:
                try:
                    disp.close()
                except Exception:
                    pass

    tmux_socket = target.get("tmux_socket") or ""
    tmux_pane = target.get("tmux_pane") or ""
    if tmux_socket and tmux_pane and os.path.exists(tmux_socket):
        try:
            subprocess.run(
                ["tmux", "-S", tmux_socket, "select-window", "-t", tmux_pane],
                capture_output=True,
                timeout=1.5,
                check=False,
            )
            subprocess.run(
                ["tmux", "-S", tmux_socket, "select-pane", "-t", tmux_pane],
                capture_output=True,
                timeout=1.5,
                check=False,
            )
            focused = True
        except Exception:
            pass

    return focused


def is_duplicate(key_parts: Tuple[str, ...], window_secs: float = 5.0) -> bool:
    """Privacy-safe dedup using opaque SHA-256 hashes (never stores prompts or paths)."""
    os.makedirs(STATE_DIR, mode=0o700, exist_ok=True)
    digest = hashlib.sha256("\x1f".join(key_parts).encode("utf-8", "replace")).hexdigest()
    now = time.time()

    with open(RECENT_LOCK, "a+", encoding="utf-8") as lockf:
        fcntl.flock(lockf.fileno(), fcntl.LOCK_EX)
        data: Dict[str, float] = {}
        try:
            with open(RECENT_FILE, "r", encoding="utf-8") as rf:
                loaded = json.load(rf)
                if isinstance(loaded, dict):
                    data = {
                        str(k): float(v)
                        for k, v in loaded.items()
                        if isinstance(v, (int, float)) and now - float(v) < 60.0
                    }
        except Exception:
            data = {}

        last_ts = data.get(digest)
        duplicate = last_ts is not None and (now - last_ts) < window_secs
        data[digest] = now

        tmp_path = f"{RECENT_FILE}.tmp.{os.getpid()}"
        fd = os.open(tmp_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as wf:
            json.dump(data, wf)
        os.replace(tmp_path, RECENT_FILE)
        return duplicate


def classify_window_app(wm_class: Tuple[str, ...], title: str = "") -> Tuple[str, str]:
    """Return (display_app_name, icon_hint) for an X11 window."""
    cls_str = " ".join(wm_class or ()).lower()
    if "vscode" in cls_str:
        return "VS Code", "vscode"
    if "terminator" in cls_str:
        return "Terminator", "terminator"
    if "com.anthropic.claude" in cls_str:
        return "Claude Desktop", "claude-desktop"
    if "codex-desktop" in cls_str:
        return "Codex Desktop", "codex-desktop"
    if "cursor" in cls_str:
        return "Cursor", "cursor"
    if "opencode" in cls_str:
        return "OpenCode", "opencode"
    if "google-chrome" in cls_str or "chromium" in cls_str:
        return "Chrome", "google-chrome"
    if "firefox" in cls_str:
        return "Firefox", "firefox"
    if "dolphin" in cls_str:
        return "Dolphin", "system-file-manager"
    if "evince" in cls_str:
        return "Evince", "org.gnome.Evince"
    if "telegram" in cls_str:
        return "Telegram", "telegram"
    if "obsidian" in cls_str:
        return "Obsidian", "obsidian"
    if any(t in cls_str for t in ("gnome-terminal", "kitty", "alacritty", "wezterm", "konsole", "tilix", "xterm")):
        return "Terminal", "terminal"
    fallback = ""
    if wm_class:
        fallback = wm_class[1] if len(wm_class) > 1 and wm_class[1] else wm_class[0]
    display = fallback.strip() or "Window"
    if len(display) > 22:
        display = display[:22].rstrip()
    return display, "application-x-executable"


def get_active_window_xid(disp=None) -> Optional[int]:
    """Return the XID of the currently focused X11 window, or None."""
    from Xlib import X

    owns_disp = disp is None
    if owns_disp:
        disp = get_display()
    try:
        root = disp.screen().root
        prop = root.get_full_property(disp.intern_atom("_NET_ACTIVE_WINDOW"), X.AnyPropertyType)
        if not prop or not prop.value:
            return None
        xid = int(prop.value[0])
        return xid if xid > 0 else None
    except Exception:
        return None
    finally:
        if owns_disp:
            try:
                disp.close()
            except Exception:
                pass


def get_window_snapshot(xid: int, disp=None) -> Optional[Dict[str, Any]]:
    """Return live metadata for a single real X11 window, or None if ignored/gone."""
    from Xlib import X

    if not xid or xid <= 0:
        return None
    owns_disp = disp is None
    if owns_disp:
        disp = get_display()
    try:
        root = disp.screen().root
        clients_prop = root.get_full_property(disp.intern_atom("_NET_CLIENT_LIST"), X.AnyPropertyType)
        if not clients_prop or int(xid) not in [int(c) for c in clients_prop.value]:
            return None

        desktop_names = get_desktop_names(disp)
        monitors = get_monitors(disp)
        win = disp.create_resource_object("window", int(xid))
        wm_class = tuple(str(c) for c in (win.get_wm_class() or ("", "")))
        cls_low = {c.lower() for c in wm_class if c}
        if cls_low & IGNORED_WM_CLASSES:
            return None

        a_desk = disp.intern_atom("_NET_WM_DESKTOP")
        a_name = disp.intern_atom("_NET_WM_NAME")
        name_p = win.get_full_property(a_name, X.AnyPropertyType)
        title = _decode_prop_str(name_p) if name_p else (win.get_wm_name() or "")
        if title.strip().lower() in IGNORED_TITLES:
            return None

        desk_p = win.get_full_property(a_desk, X.AnyPropertyType)
        desktop = int(desk_p.value[0]) if desk_p and desk_p.value else None
        try:
            x, y, w, h = _window_geometry_root(disp, win)
        except Exception:
            x, y, w, h = 0, 0, 0, 0

        workspace_label = ""
        if desktop is not None and desktop != ALL_DESKTOPS and 0 <= desktop < len(desktop_names):
            workspace_label = desktop_names[desktop]
        elif desktop == ALL_DESKTOPS:
            workspace_label = _label_for_sticky_window(x, y, w, h, monitors)

        app, icon_hint = classify_window_app(wm_class, title)
        return {
            "xid": int(xid),
            "desktop": desktop,
            "workspace": workspace_label or "Local",
            "app": app,
            "icon_hint": icon_hint,
            "title": title,
            "wm_class": wm_class,
        }
    except Exception:
        return None
    finally:
        if owns_disp:
            try:
                disp.close()
            except Exception:
                pass


def is_tmux_pane_currently_active(tmux_socket: str, tmux_pane: str) -> bool:
    """Return True iff tmux_pane is both the active pane and in the active window."""
    if not tmux_socket or not tmux_pane or not os.path.exists(tmux_socket):
        return False
    try:
        proc = subprocess.run(
            ["tmux", "-S", tmux_socket, "display-message", "-p", "-t", tmux_pane, "#{pane_active} #{window_active}"],
            capture_output=True,
            text=True,
            timeout=1.0,
            check=False,
        )
        return proc.returncode == 0 and proc.stdout.strip() == "1 1"
    except Exception:
        return False


def daemon_rpc(payload: Dict[str, Any], timeout: float = 1.5) -> Optional[Dict[str, Any]]:
    """Send a JSON request to agent-notify-daemon's Unix socket and return its response."""
    sock_path = get_daemon_socket_path()
    if not os.path.exists(sock_path):
        return None
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
            s.settimeout(timeout)
            s.connect(sock_path)
            s.sendall((json.dumps(payload, ensure_ascii=False) + "\n").encode("utf-8"))
            chunks: List[bytes] = []
            while True:
                chunk = s.recv(4096)
                if not chunk:
                    break
                chunks.append(chunk)
                if b"\n" in chunk:
                    break
        raw = b"".join(chunks).decode("utf-8", "replace").strip()
        resp = json.loads(raw)
        return resp if isinstance(resp, dict) else None
    except Exception:
        return None


def send_via_daemon_or_fallback(
    payload: Dict[str, Any], print_id: bool = False
) -> Tuple[bool, Optional[int]]:
    """Send notification via click-to-focus daemon socket, else notify-send fallback."""
    resp = daemon_rpc(payload, timeout=1.5)
    if isinstance(resp, dict) and resp.get("ok"):
        nid = resp.get("id")
        nid_int = int(nid) if nid is not None else None
        if print_id and nid_int is not None:
            print(nid_int)
        return True, nid_int

    # Fallback: /usr/bin/notify-send
    ensure_dbus_env()
    app_name = str(payload.get("app_name") or "Agent Notifications")
    urgency = str(payload.get("urgency") or "normal")
    icon = str(payload.get("icon") or "dialog-information")
    image_path = str(payload.get("image_path") or "")
    expire_ms = int(payload.get("expire_ms") or 10000)
    title = str(payload.get("title") or "Agent Notifications")
    body = str(payload.get("body") or "")

    cmd = [
        "/usr/bin/notify-send",
        f"--app-name={app_name}",
        f"--urgency={urgency}",
        f"--icon={icon}",
        f"--expire-time={expire_ms}",
    ]
    if image_path and os.path.isfile(image_path):
        cmd.append(f"--hint=string:image-path:{image_path}")
    if print_id:
        cmd.append("--print-id")
    cmd.extend([title, body])

    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=5.0, check=False)
        if proc.returncode != 0:
            return False, None
        nid_int = None
        if print_id and proc.stdout.strip().isdigit():
            nid_int = int(proc.stdout.strip())
            print(nid_int)
        return True, nid_int
    except Exception:
        return False, None

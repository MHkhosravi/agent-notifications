"""Fast CLI controls for Agent Notification Bar and Back navigation (never imports GTK)."""

from __future__ import annotations

import json
import sys

from . import core


def main_bar() -> int:
    arg = sys.argv[1] if len(sys.argv) > 1 else ""
    if arg == "--show":
        core.daemon_rpc({"cmd": "show_bar"})
        return 0
    if arg == "--hide":
        core.daemon_rpc({"cmd": "hide_bar"})
        return 0
    if arg == "--status":
        resp = core.daemon_rpc({"cmd": "status"})
        if not resp or not resp.get("ok"):
            print("daemon unreachable", file=sys.stderr)
            return 1
        print(json.dumps(resp))
        return 0
    if arg == "--list":
        flt = sys.argv[2] if len(sys.argv) > 2 else "all"
        resp = core.daemon_rpc({"cmd": "get_inbox", "filter": flt})
        if not resp or not resp.get("ok"):
            print("daemon unreachable", file=sys.stderr)
            return 1
        items = resp.get("items") or []
        if not items:
            print("(inbox empty)")
            return 0
        for it in items:
            kind = "!" if it.get("event_kind") == "attention" else "✓"
            print(
                f"{kind} #{it['id']} [{it.get('workspace')}] {it.get('app_name')} | "
                f"{it.get('title')} | {it.get('detail') or it.get('status_kind')}"
            )
        return 0
    if arg == "--clear":
        resp = core.daemon_rpc({"cmd": "clear_all"})
        if resp and resp.get("ok"):
            print(f"Cleared {resp.get('closed', 0)} notification(s).")
            return 0
        return 1
    if arg == "--undo":
        resp = core.daemon_rpc({"cmd": "undo_clear"})
        if resp and resp.get("ok"):
            print(f"Restored {resp.get('restored', 0)} notification(s).")
            return 0
        return 1
    if arg == "--mute":
        core.daemon_rpc({"cmd": "set_mute", "muted": True})
        return 0
    if arg == "--unmute":
        core.daemon_rpc({"cmd": "set_mute", "muted": False})
        return 0
    if arg in ("-h", "--help"):
        print("Usage: agent-notify-bar [--show | --hide | --status | --list [all|attention|done] | --clear | --undo | --mute | --unmute]")
        return 0
    core.daemon_rpc({"cmd": "toggle_bar"})
    return 0


def main_back() -> int:
    arg = sys.argv[1] if len(sys.argv) > 1 else ""
    if arg == "--pick":
        core.daemon_rpc({"cmd": "toggle_picker"})
        return 0
    if arg == "--list":
        resp = core.daemon_rpc({"cmd": "get_history", "limit": 5})
        if not resp or not resp.get("ok"):
            print("No history available (daemon unreachable).", file=sys.stderr)
            return 1
        items = resp.get("items") or []
        if not items:
            print("(no previous windows yet)")
            return 0
        for i, it in enumerate(items, start=1):
            print(f"{i}. [{it.get('workspace')}] · {it.get('app')} · {it.get('title')} (0x{int(it['xid']):08x})")
        return 0
    if arg == "--clear":
        resp = core.daemon_rpc({"cmd": "clear_all"})
        if resp and resp.get("ok"):
            print(f"Cleared {resp.get('closed', 0)} notification(s).")
            return 0
        return 1
    if arg in ("-h", "--help"):
        print("Usage: agent-notify-back [--pick | --list | --clear]")
        return 0
    core.daemon_rpc({"cmd": "go_back"})
    return 0

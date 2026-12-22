"""Fast local hook client (never imports GTK)."""

from __future__ import annotations

import json
import os
import select
import subprocess
import sys
from typing import Any, Dict

from . import core

DISABLED_FILE = os.path.expanduser("~/.local/state/agent-notifications/disabled")
CLAUDE_MEM_DIR = os.path.normpath(os.path.expanduser("~/.claude-mem"))


def _log_warn(msg: str) -> None:
    try:
        subprocess.run(
            ["/usr/bin/logger", "-t", "agent-notifications", msg],
            check=False,
            timeout=2.0,
        )
    except Exception:
        pass


def _read_stdin_json(timeout_s: float = 0.2, max_bytes: int = 65536) -> Dict[str, Any]:
    try:
        if sys.stdin is None or sys.stdin.isatty():
            return {}
        fd = sys.stdin.fileno()
        chunks = []
        total = 0
        while total < max_bytes:
            r, _, _ = select.select([fd], [], [], timeout_s)
            if not r:
                break
            data = os.read(fd, min(4096, max_bytes - total))
            if not data:
                break
            chunks.append(data)
            total += len(data)
            timeout_s = 0.05
        if not chunks:
            return {}
        parsed = json.loads(b"".join(chunks).decode("utf-8", "replace"))
        return parsed if isinstance(parsed, dict) else {}
    except Exception:
        return {}


def _is_inside_claude_mem(cwd: str) -> bool:
    if not cwd:
        return False
    norm = os.path.normpath(os.path.expanduser(cwd))
    return norm == CLAUDE_MEM_DIR or norm.startswith(CLAUDE_MEM_DIR + os.sep)


def main() -> int:
    mode = sys.argv[1] if len(sys.argv) > 1 else ""

    if os.path.exists(DISABLED_FILE) or os.environ.get("AGENT_NOTIFY_SUPPRESS") == "1":
        return 0
    if os.environ.get("CLAUDE_MEM_INTERNAL") == "1":
        return 0

    stdin_payload: Dict[str, Any] = {}
    if mode in (
        "claude-complete",
        "claude-attention",
        "codex-stop",
        "codex-attention",
        "agy-complete",
        "agy-attention",
        "gemini-complete",
        "gemini-attention",
    ):
        stdin_payload = _read_stdin_json()

    cwd = ""
    agent_key = "generic"
    event_kind = "complete"
    status_kind = "done"
    urgency = "normal"
    expire_ms = 10000
    detail = ""
    dedup_key = None
    session_id = ""

    if mode == "claude-complete":
        agent_key = "claude"
        event_kind = "complete"
        status_kind = "done"
        cwd = str(stdin_payload.get("cwd") or os.environ.get("PWD") or "")
        session_id = str(stdin_payload.get("session_id") or "")
        msg = stdin_payload.get("last_assistant_message") or ""
        detail = core.clean_line(msg, 120) if isinstance(msg, str) and msg.strip() else ""
        model_str = str(stdin_payload.get("model") or "").lower()
        if stdin_payload.get("turn_id") and (model_str.startswith("gpt-") or "codex" in model_str):
            agent_key = "codex"
    elif mode == "claude-attention":
        agent_key = "claude"
        event_kind = "attention"
        urgency = "critical"
        expire_ms = 12000
        cwd = str(stdin_payload.get("cwd") or os.environ.get("PWD") or "")
        session_id = str(stdin_payload.get("session_id") or "")
        ntype = str(stdin_payload.get("notification_type") or "")
        raw_msg = str(stdin_payload.get("message") or "").strip()
        raw_title = str(stdin_payload.get("title") or "").strip()
        detail = core.clean_line(raw_msg or raw_title, 120)
        if ntype == "permission_prompt":
            status_kind = "permission"
        elif ntype == "elicitation_dialog":
            status_kind = "input"
        elif ntype == "idle_prompt":
            status_kind = "idle"
        else:
            status_kind = "attention"
    elif mode == "codex-complete":
        raw_arg = sys.argv[2] if len(sys.argv) > 2 else ""
        try:
            data = json.loads(raw_arg)
            if not isinstance(data, dict) or data.get("type") != "agent-turn-complete":
                raise ValueError("unexpected type")
        except Exception:
            _log_warn("Ignored an invalid Codex notification payload.")
            return 0
        agent_key = "codex"
        event_kind = "complete"
        status_kind = "done"
        cwd = str(data.get("cwd") or os.environ.get("PWD") or "")
        session_id = str(data.get("thread-id") or data.get("thread_id") or data.get("session_id") or "")
        msg = data.get("last-assistant-message") or data.get("last_assistant_message") or ""
        detail = core.clean_line(msg, 120) if isinstance(msg, str) and msg.strip() else ""
        tid = str(data.get("turn-id") or data.get("turn_id") or data.get("thread-id") or cwd)
        dedup_key = ("codex", tid)
    elif mode == "codex-stop":
        agent_key = "codex"
        event_kind = "complete"
        status_kind = "done"
        cwd = str(stdin_payload.get("cwd") or os.environ.get("PWD") or "")
        session_id = str(stdin_payload.get("session_id") or stdin_payload.get("thread_id") or "")
        msg = stdin_payload.get("last_assistant_message") or ""
        detail = core.clean_line(msg, 120) if isinstance(msg, str) and msg.strip() else ""
        tid = str(stdin_payload.get("turn_id") or stdin_payload.get("session_id") or cwd)
        dedup_key = ("codex", tid)
    elif mode == "codex-attention":
        agent_key = "codex"
        event_kind = "attention"
        status_kind = "permission"
        urgency = "critical"
        expire_ms = 12000
        cwd = str(stdin_payload.get("cwd") or os.environ.get("PWD") or "")
        session_id = str(stdin_payload.get("session_id") or stdin_payload.get("thread_id") or "")
        raw_msg = str(stdin_payload.get("message") or "").strip()
        detail = core.clean_line(raw_msg, 120)
    elif mode in ("agy-complete", "gemini-complete"):
        agent_key = "agy"
        event_kind = "complete"
        status_kind = "done"
        cwd = str(stdin_payload.get("cwd") or os.environ.get("PWD") or "")
        session_id = str(stdin_payload.get("session_id") or stdin_payload.get("conversation_id") or "")
        msg = stdin_payload.get("last_assistant_message") or stdin_payload.get("message") or ""
        detail = core.clean_line(msg, 120) if isinstance(msg, str) and msg.strip() else ""
    elif mode in ("agy-attention", "gemini-attention"):
        agent_key = "agy"
        event_kind = "attention"
        status_kind = "attention"
        urgency = "critical"
        expire_ms = 12000
        cwd = str(stdin_payload.get("cwd") or os.environ.get("PWD") or "")
        session_id = str(stdin_payload.get("session_id") or stdin_payload.get("conversation_id") or "")
        raw_msg = str(stdin_payload.get("message") or "").strip()
        detail = core.clean_line(raw_msg, 120)
    else:
        _log_warn("Ignored an unknown local notification event.")
        return 0

    if _is_inside_claude_mem(cwd):
        return 0

    if dedup_key is not None and core.is_duplicate(dedup_key, window_secs=5.0):
        return 0

    print_id = os.environ.get("AGENT_NOTIFY_PRINT_ID") == "1"
    chain = core.get_ancestor_chain(os.getpid())
    safe_env = core.extract_context_env(os.environ)
    tmux_info = core._query_tmux(safe_env) if safe_env.get("TMUX") else None

    # Fast path: resolve X11/D-Bus context inside the warm daemon (zero Xlib/dbus import here).
    rpc_payload = {
        "cmd": "notify_local",
        "mode": mode,
        "cwd": cwd,
        "session_id": session_id,
        "env": safe_env,
        "chain": chain,
        "tmux_info": tmux_info,
        "agent_key": agent_key,
        "event_kind": event_kind,
        "status_kind": status_kind,
        "detail": detail,
        "urgency": urgency,
        "expire_ms": expire_ms,
    }
    resp = core.daemon_rpc(rpc_payload, timeout=1.5)
    if isinstance(resp, dict) and resp.get("ok"):
        nid = resp.get("id")
        if print_id and nid is not None:
            print(int(nid))
        return 0

    # Fallback when daemon is unreachable: resolve locally and use notify-send.
    ctx = core.resolve_local_context(cwd=cwd, env=safe_env, chain=chain, tmux_info=tmux_info)
    if mode in ("claude-complete", "claude-attention") and ctx.get("agent_detected") == "codex":
        agent_key = "codex"

    visuals = core.get_notification_visuals(
        agent_key=agent_key,
        event_kind=event_kind,
        app=ctx.get("app") or "",
    )
    fields = core.format_card_fields(
        detail=detail,
        workspace=ctx.get("workspace") or "",
        app=ctx.get("app") or "",
        project=ctx.get("project") or "",
        session_name=ctx.get("session_name") or "",
        tab_title=ctx.get("tab_title") or "",
        tmux_label=ctx.get("tmux_label") or "",
        status_kind=status_kind,
    )
    title, body = core.format_notification(
        detail=detail,
        workspace=ctx.get("workspace") or "",
        app=ctx.get("app") or "",
        project=ctx.get("project") or "",
        session_name=ctx.get("session_name") or "",
        tab_title=ctx.get("tab_title") or "",
        tmux_label=ctx.get("tmux_label") or "",
        status_kind=status_kind,
    )
    payload = {
        "cmd": "notify",
        "source_key": core.build_source_key(
            agent_key=agent_key,
            session_id=session_id,
            target=ctx.get("target"),
            cwd=cwd,
        ),
        "agent_key": agent_key,
        "event_kind": event_kind,
        "status_kind": fields["status_kind"],
        "app_name": visuals["app_name"],
        "app_icon": visuals["app_icon"],
        "icon": visuals["app_icon"],
        "image_path": visuals["image_path"],
        "workspace": fields["loc"],
        "title": title,
        "subject": fields["subject"],
        "meta": fields["meta"],
        "detail": fields["detail"],
        "body": body,
        "urgency": urgency,
        "expire_ms": expire_ms,
        "target": ctx.get("target"),
    }
    ok, _ = core.send_via_daemon_or_fallback(payload, print_id=print_id)
    if not ok:
        _log_warn(f"Failed to deliver {mode} through the local notification service.")
        return 1
    return 0

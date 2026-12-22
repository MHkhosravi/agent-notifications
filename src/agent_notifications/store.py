"""Persistent privacy-safe inbox store with smart coalescing and Undo Clear."""

from __future__ import annotations

import json
import os
import time
from typing import Any, Callable, Dict, List, Optional, Tuple

STATE_DIR = os.path.expanduser("~/.local/state/agent-notifications")
INBOX_FILE = os.path.join(STATE_DIR, "inbox.json")
MAX_ITEMS = 50


class AgentInbox:
    """Stores active unread agent notifications sorted with attention items first."""

    def __init__(self, path: str = INBOX_FILE, max_items: int = MAX_ITEMS) -> None:
        self.path = path
        self.max_items = max_items
        self._items: List[Dict[str, Any]] = []
        self._next_id = 1
        self._last_cleared: List[Dict[str, Any]] = []
        self._last_cleared_ts: float = 0.0
        self._load()

    def _load(self) -> None:
        if not os.path.isfile(self.path):
            return
        try:
            with open(self.path, "r", encoding="utf-8") as rf:
                data = json.load(rf)
            if isinstance(data, dict):
                raw_items = data.get("items") or []
                if isinstance(raw_items, list):
                    self._items = [it for it in raw_items if isinstance(it, dict) and it.get("id")]
                nid = int(data.get("next_id") or 1)
                max_existing = max((int(it["id"]) for it in self._items), default=0)
                self._next_id = max(nid, max_existing + 1)
        except Exception:
            self._items = []
            self._next_id = 1

    def _save(self) -> None:
        os.makedirs(os.path.dirname(self.path), mode=0o700, exist_ok=True)
        tmp_path = f"{self.path}.tmp.{os.getpid()}"
        payload = {"next_id": self._next_id, "items": self._items}
        fd = os.open(tmp_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as wf:
            json.dump(payload, wf, ensure_ascii=False)
        os.replace(tmp_path, self.path)

    def _find_coalesce_index(self, item: Dict[str, Any]) -> Optional[int]:
        if item.get("no_coalesce"):
            return None
        source_key = str(item.get("source_key") or "").strip()
        if not source_key:
            return None
        in_event = str(item.get("event_kind") or "complete")
        in_status = str(item.get("status_kind") or "done")

        for idx, ex in enumerate(self._items):
            if str(ex.get("source_key") or "").strip() != source_key:
                continue
            ex_event = str(ex.get("event_kind") or "complete")
            ex_status = str(ex.get("status_kind") or "done")
            # Coalesce complete->complete, complete->attention (upgrade), or same-status attention.
            if in_event == "complete" and ex_event == "complete":
                return idx
            if in_event == "attention" and ex_event == "complete":
                return idx
            if in_event == "attention" and ex_event == "attention" and in_status == ex_status:
                return idx
        return None

    def add(self, item: Dict[str, Any]) -> Dict[str, Any]:
        now = time.time()
        ts = float(item.get("ts") or now)
        workspace = str(item.get("workspace") or "Local")
        title = str(item.get("title") or "")
        subject = str(item.get("subject") or "")
        if not subject:
            if " · " in title:
                subject = title.split(" · ", 1)[1].strip()
            else:
                subject = workspace

        match_idx = self._find_coalesce_index(item)
        if match_idx is not None:
            existing = self._items.pop(match_idx)
            count = int(existing.get("count") or 1) + 1
            existing.update(
                {
                    "ts": ts,
                    "count": count,
                    "event_kind": str(item.get("event_kind") or existing.get("event_kind") or "complete"),
                    "status_kind": str(item.get("status_kind") or existing.get("status_kind") or "done"),
                    "urgency": str(item.get("urgency") or existing.get("urgency") or "normal"),
                    "app_name": str(item.get("app_name") or existing.get("app_name") or "Agent"),
                    "app_icon": str(item.get("app_icon") or existing.get("app_icon") or ""),
                    "image_path": str(item.get("image_path") or existing.get("image_path") or ""),
                    "workspace": workspace,
                    "title": title,
                    "subject": subject,
                    "meta": str(item.get("meta") or ""),
                    "detail": str(item.get("detail") or ""),
                    "body": str(item.get("body") or ""),
                    "target": item.get("target") if isinstance(item.get("target"), dict) else existing.get("target"),
                }
            )
            self._items.insert(0, existing)
            self._save()
            res = dict(existing)
            res["coalesced"] = True
            return res

        nid = self._next_id
        self._next_id += 1
        record: Dict[str, Any] = {
            "id": nid,
            "ts": ts,
            "count": 1,
            "source_key": str(item.get("source_key") or "").strip(),
            "agent_key": str(item.get("agent_key") or "generic"),
            "event_kind": str(item.get("event_kind") or "complete"),
            "status_kind": str(item.get("status_kind") or "done"),
            "urgency": str(item.get("urgency") or "normal"),
            "app_name": str(item.get("app_name") or "Agent"),
            "app_icon": str(item.get("app_icon") or ""),
            "image_path": str(item.get("image_path") or ""),
            "workspace": workspace,
            "title": title,
            "subject": subject,
            "meta": str(item.get("meta") or ""),
            "detail": str(item.get("detail") or ""),
            "body": str(item.get("body") or ""),
            "target": item.get("target") if isinstance(item.get("target"), dict) else None,
        }
        self._items.insert(0, record)
        if len(self._items) > self.max_items:
            done_idxs = [i for i, x in enumerate(self._items) if x.get("event_kind") != "attention"]
            if done_idxs:
                self._items.pop(done_idxs[-1])
            else:
                self._items.pop()
        self._save()
        return record

    def get(self, nid: int) -> Optional[Dict[str, Any]]:
        for it in self._items:
            if int(it["id"]) == int(nid):
                return it
        return None

    def remove(self, nid: int) -> bool:
        before = len(self._items)
        self._items = [it for it in self._items if int(it["id"]) != int(nid)]
        if len(self._items) != before:
            self._save()
            return True
        return False

    def remove_by_source_key(self, source_key: str) -> List[int]:
        sk = (source_key or "").strip()
        if not sk:
            return []
        removed_ids: List[int] = []
        keep: List[Dict[str, Any]] = []
        for it in self._items:
            if str(it.get("source_key") or "").strip() == sk:
                removed_ids.append(int(it["id"]))
            else:
                keep.append(it)
        if removed_ids:
            self._items = keep
            self._save()
        return removed_ids

    def remove_for_window_dwell(
        self,
        xid: Optional[int],
        exclude_recent_secs: float = 1.0,
        tmux_active_check: Optional[Callable[[str, str], bool]] = None,
        terminator_focused_check: Optional[Callable[[str, str], str]] = None,
    ) -> List[int]:
        """Auto-clear notifications on manual window dwell without wiping sibling agents."""
        if not xid:
            return []
        now = time.time()
        in_window = [it for it in self._items if (it.get("target") or {}).get("xid") == xid]
        if not in_window:
            return []

        # Count distinct unread agents sharing this X11 window.
        distinct_agents = set()
        for idx, it in enumerate(in_window):
            sk = str(it.get("source_key") or "").strip()
            distinct_agents.add(sk if sk else f"__id:{it['id']}:{idx}")
        single_agent_window = len(distinct_agents) == 1

        term_focus_cache: Dict[Tuple[str, str], str] = {}
        removed_ids: List[int] = []
        keep: List[Dict[str, Any]] = []

        for it in self._items:
            tgt = it.get("target") or {}
            if tgt.get("xid") != xid:
                keep.append(it)
                continue
            if exclude_recent_secs > 0.0 and (now - float(it.get("ts") or 0.0)) < exclude_recent_secs:
                keep.append(it)
                continue

            tmux_pane = str(tgt.get("tmux_pane") or "")
            term_uuid = str(tgt.get("terminator_uuid") or "")

            if tmux_pane and tmux_active_check is not None:
                tmux_sock = str(tgt.get("tmux_socket") or "")
                if tmux_active_check(tmux_sock, tmux_pane):
                    removed_ids.append(int(it["id"]))
                else:
                    keep.append(it)
                continue

            if term_uuid and terminator_focused_check is not None:
                dname = str(tgt.get("terminator_dbus") or "")
                dpath = str(tgt.get("terminator_dbus_path") or "/net/tenshu/Terminator2")
                if dname:
                    ckey = (dname, dpath)
                    if ckey not in term_focus_cache:
                        term_focus_cache[ckey] = terminator_focused_check(dname, dpath)
                    focused_uuid = term_focus_cache[ckey]
                    if focused_uuid:
                        if focused_uuid == term_uuid:
                            removed_ids.append(int(it["id"]))
                        else:
                            keep.append(it)
                        continue

            # Non-pane-addressable window: clear only if it's the sole unread agent here.
            if single_agent_window:
                removed_ids.append(int(it["id"]))
            else:
                keep.append(it)

        if removed_ids:
            self._items = keep
            self._save()
        return removed_ids

    def remove_for_target(
        self,
        xid: Optional[int],
        tmux_pane: Optional[str] = None,
        exclude_recent_secs: float = 0.0,
        tmux_active_check: Optional[Callable[[str, str], bool]] = None,
    ) -> List[int]:
        if not xid:
            return []
        now = time.time()
        removed_ids: List[int] = []
        keep: List[Dict[str, Any]] = []
        for it in self._items:
            tgt = it.get("target") or {}
            if tgt.get("xid") != xid:
                keep.append(it)
                continue
            if exclude_recent_secs > 0.0 and (now - float(it.get("ts") or 0.0)) < exclude_recent_secs:
                keep.append(it)
                continue
            ent_pane = str(tgt.get("tmux_pane") or "")
            if tmux_pane:
                if ent_pane and ent_pane != tmux_pane:
                    keep.append(it)
                    continue
            elif tmux_active_check is not None and ent_pane:
                ent_sock = str(tgt.get("tmux_socket") or "")
                if not tmux_active_check(ent_sock, ent_pane):
                    keep.append(it)
                    continue
            removed_ids.append(int(it["id"]))

        if removed_ids:
            self._items = keep
            self._save()
        return removed_ids

    def clear(self) -> int:
        count = len(self._items)
        if count:
            self._last_cleared = [dict(it) for it in self._items]
            self._last_cleared_ts = time.monotonic()
            self._items = []
            self._save()
        return count

    def restore_cleared(self, max_age_secs: float = 15.0) -> int:
        if not self._last_cleared:
            return 0
        if (time.monotonic() - self._last_cleared_ts) > max_age_secs:
            self._last_cleared = []
            return 0
        existing_ids = {int(it["id"]) for it in self._items}
        restored = 0
        for it in self._last_cleared:
            if int(it["id"]) not in existing_ids:
                self._items.append(it)
                existing_ids.add(int(it["id"]))
                restored += 1
        self._last_cleared = []
        self._last_cleared_ts = 0.0
        if restored:
            self._items.sort(key=lambda x: -float(x.get("ts") or 0.0))
            if len(self._items) > self.max_items:
                del self._items[self.max_items :]
            self._save()
        return restored

    def list_items(self, filter_kind: str = "all") -> List[Dict[str, Any]]:
        fk = (filter_kind or "all").lower()
        if fk == "attention":
            filtered = [it for it in self._items if it.get("event_kind") == "attention"]
        elif fk == "done":
            filtered = [it for it in self._items if it.get("event_kind") != "attention"]
        else:
            filtered = list(self._items)
        filtered.sort(
            key=lambda it: (
                0 if it.get("event_kind") == "attention" else 1,
                -float(it.get("ts") or 0.0),
            )
        )
        return filtered

    def counts(self) -> Tuple[int, int, int]:
        total = len(self._items)
        attention = sum(1 for it in self._items if it.get("event_kind") == "attention")
        return total, attention, total - attention

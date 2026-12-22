"""Single persistent daemon for dedicated Agent Notification Bar, smooth toasts, auto-clear, and back navigation."""

from __future__ import annotations

import json
import os
import signal
import socket
import sys
import time
from typing import Any, Dict, List, Optional, Tuple

import dbus
import dbus.mainloop.glib
from gi.repository import GLib
from Xlib import X

from . import core
from .store import AgentInbox

MAX_HISTORY = 12
STEP_BACK_WINDOW_SECS = 2.5
HISTORY_SETTLE_MS = 380
DWELL_CLEAR_MS = 800
URGENCY_MAP = {"low": 0, "normal": 1, "critical": 2}

TRAY_ICON_NORMAL = os.path.join(core.ICONS_DIR, "tray-back.png")
TRAY_ICON_DONE = os.path.join(core.ICONS_DIR, "tray-back-done.png")
TRAY_ICON_UNREAD = os.path.join(core.ICONS_DIR, "tray-back-unread.png")
DISABLED_FILE = os.path.expanduser("~/.local/state/agent-notifications/disabled")


class AgentNotifyDaemon:
    def __init__(self) -> None:
        core.ensure_dbus_env()
        dbus.mainloop.glib.DBusGMainLoop(set_as_default=True)
        self.bus = dbus.SessionBus()
        self.use_gnome = os.environ.get("AGENT_NOTIFY_USE_GNOME") == "1"
        self.notif_iface = None
        if self.use_gnome:
            proxy = self.bus.get_object(
                "org.freedesktop.Notifications", "/org/freedesktop/Notifications"
            )
            self.notif_iface = dbus.Interface(proxy, "org.freedesktop.Notifications")

        self.inbox = AgentInbox()
        self.toasts_muted = False

        # Most-recent-first list of previous real X11 window XIDs.
        self.history: List[int] = []
        self.current_xid: Optional[int] = None

        # Step-back state for repeated Super+BackSpace taps.
        self._nav_ts: float = 0.0
        self._nav_list: List[int] = []
        self._nav_idx: int = 0
        self._nav_origin: Optional[int] = None
        self._nav_expected_xid: Optional[int] = None

        # Dedicated X11 watcher & event-invalidated window cache
        self.watch_disp = None
        self.x11_cache: Optional[core.X11WindowCache] = None
        self.watch_source_id: Optional[int] = None
        self.atom_active_window = None
        self.atom_client_list = None
        self.atom_desktop_names = None
        self._settle_timer_id: Optional[int] = None
        self._dwell_timer_id: Optional[int] = None
        self._menu_timer_id: Optional[int] = None

        # GTK3 UI components
        self.gtk = None
        self.gdk_pixbuf = None
        self.status_icon = None
        self._tray_pixbufs: Dict[str, Any] = {}
        self.indicator = None
        self._menu_widgets = None
        self._last_menu_sig: Optional[Tuple[Any, ...]] = None
        self.bar = None
        self.toasts = None
        self.picker = None
        self.back_hud = None

        self.sock_path = core.get_daemon_socket_path()
        self.server_sock: Optional[socket.socket] = None
        self.loop = GLib.MainLoop()

    def _log(self, msg: str) -> None:
        print(msg, file=sys.stderr, flush=True)

    # ------------------------------------------------------------------
    # History & X11 active-window watcher
    # ------------------------------------------------------------------
    def _push_history(self, xid: Optional[int]) -> None:
        if not xid or xid <= 0:
            return
        if xid in self.history:
            self.history.remove(xid)
        self.history.insert(0, int(xid))
        if len(self.history) > MAX_HISTORY:
            del self.history[MAX_HISTORY:]

    def _get_snapshot(self, xid: Optional[int], force: bool = False) -> Optional[Dict[str, Any]]:
        if not xid:
            return None
        if self.x11_cache is not None:
            return self.x11_cache.get_snapshot(int(xid), force=force)
        return core.get_window_snapshot(int(xid), self.watch_disp)

    def _record_active_window_immediate(self) -> Optional[int]:
        try:
            xid = core.get_active_window_xid(self.watch_disp)
            if not xid:
                return self.current_xid
            snap = self._get_snapshot(xid)
            if not snap:
                return self.current_xid
            if self.current_xid and self.current_xid != xid:
                self._push_history(self.current_xid)
            self.current_xid = xid
            self._schedule_menu_refresh()
            return xid
        except Exception:
            return self.current_xid

    def _setup_x11_watcher(self) -> bool:
        try:
            self.watch_disp = core.get_display()
            self.x11_cache = core.X11WindowCache(self.watch_disp)
            root = self.watch_disp.screen().root
            root.change_attributes(event_mask=X.PropertyChangeMask)
            self.atom_active_window = self.watch_disp.intern_atom("_NET_ACTIVE_WINDOW")
            self.atom_client_list = self.watch_disp.intern_atom("_NET_CLIENT_LIST")
            self.atom_desktop_names = self.watch_disp.intern_atom("_NET_DESKTOP_NAMES")
            self.watch_disp.flush()

            init_xid = core.get_active_window_xid(self.watch_disp)
            if init_xid and self._get_snapshot(init_xid):
                self.current_xid = init_xid

            self.watch_source_id = GLib.io_add_watch(
                self.watch_disp.fileno(),
                GLib.IO_IN | GLib.IO_ERR | GLib.IO_HUP,
                self._on_x11_event,
            )
            self._log("X11 active-window watcher attached (cached)")
            self._schedule_menu_refresh()
        except Exception as exc:
            self._log(f"X11 watcher init failed: {exc}")
            self._close_watch_disp()
            GLib.timeout_add_seconds(5, self._setup_x11_watcher)
        return False

    def _close_watch_disp(self) -> None:
        if self.watch_source_id is not None:
            try:
                GLib.source_remove(self.watch_source_id)
            except Exception:
                pass
            self.watch_source_id = None
        self.x11_cache = None
        if self.watch_disp is not None:
            try:
                self.watch_disp.close()
            except Exception:
                pass
            self.watch_disp = None

    def _on_x11_event(self, _fd, condition) -> bool:
        if condition & (GLib.IO_ERR | GLib.IO_HUP | GLib.IO_NVAL):
            self._log("X11 watcher disconnected; retrying in 5s")
            self._close_watch_disp()
            GLib.timeout_add_seconds(5, self._setup_x11_watcher)
            return False
        if self.watch_disp is None:
            return False
        active_changed = False
        try:
            while self.watch_disp.pending_events():
                ev = self.watch_disp.next_event()
                if ev.type == X.PropertyNotify:
                    if ev.atom == self.atom_active_window:
                        active_changed = True
                    elif ev.atom == self.atom_client_list and self.x11_cache is not None:
                        self.x11_cache.mark_dirty()
                    elif ev.atom == self.atom_desktop_names and self.x11_cache is not None:
                        self.x11_cache.mark_dirty(desktop_names=True)
        except Exception as exc:
            self._log(f"X11 watcher read error: {exc}; retrying in 5s")
            self._close_watch_disp()
            GLib.timeout_add_seconds(5, self._setup_x11_watcher)
            return False

        if active_changed:
            self._handle_active_window_change()
        return True

    def _cancel_timer(self, attr: str) -> None:
        tid = getattr(self, attr, None)
        if tid is not None:
            try:
                GLib.source_remove(tid)
            except Exception:
                pass
            setattr(self, attr, None)

    def _handle_active_window_change(self) -> None:
        if self.watch_disp is None:
            return
        xid = core.get_active_window_xid(self.watch_disp)
        if not xid or xid == self.current_xid:
            return
        snap = self._get_snapshot(xid)
        if not snap:
            return

        self._cancel_timer("_settle_timer_id")
        self._cancel_timer("_dwell_timer_id")
        self._settle_timer_id = GLib.timeout_add(
            HISTORY_SETTLE_MS, self._on_history_settle, xid
        )
        self._dwell_timer_id = GLib.timeout_add(
            DWELL_CLEAR_MS, self._on_dwell_clear, xid
        )

    def _on_history_settle(self, xid: int) -> bool:
        self._settle_timer_id = None
        if self.watch_disp is None:
            return False
        if core.get_active_window_xid(self.watch_disp) != xid:
            return False

        now = time.monotonic()
        in_step_back = (
            self._nav_expected_xid == xid
            and (now - self._nav_ts) <= STEP_BACK_WINDOW_SECS + 0.5
        )
        if in_step_back:
            self.current_xid = xid
            if self._nav_origin and self._nav_origin != xid:
                self._push_history(self._nav_origin)
        else:
            if self.current_xid and self.current_xid != xid:
                self._push_history(self.current_xid)
            self.current_xid = xid
            self._nav_expected_xid = None

        self._schedule_menu_refresh()
        return False

    def _on_dwell_clear(self, xid: int) -> bool:
        self._dwell_timer_id = None
        if self.watch_disp is None:
            return False
        if core.get_active_window_xid(self.watch_disp) != xid:
            return False
        removed = self.inbox.remove_for_window_dwell(
            xid=xid,
            exclude_recent_secs=1.0,
            tmux_active_check=core.is_tmux_pane_currently_active,
            terminator_focused_check=lambda dname, dpath: core.get_terminator_focused_uuid(
                dname, dpath, dbus_bus=self.bus
            ),
        )
        if removed:
            if self.toasts is not None:
                for nid in removed:
                    self.toasts.dismiss(nid)
            self._refresh_ui()
        return False

    def get_live_history(self, limit: int = 5) -> List[Dict[str, Any]]:
        if self.x11_cache is not None:
            items: List[Dict[str, Any]] = []
            valid_xids: List[int] = []
            seen = set()
            for xid in self.history:
                if xid in seen:
                    continue
                seen.add(xid)
                snap = self.x11_cache.get_snapshot(xid)
                if not snap:
                    continue
                valid_xids.append(xid)
                if xid == self.current_xid:
                    continue
                if len(items) < limit:
                    items.append(snap)
            self.history = valid_xids[:MAX_HISTORY]
            return items

        disp = None
        try:
            disp = core.get_display()
            items = []
            for xid in self.history:
                if xid == self.current_xid:
                    continue
                snap = core.get_window_snapshot(xid, disp)
                if snap:
                    items.append(snap)
                    if len(items) >= limit:
                        break
            return items
        except Exception:
            return []
        finally:
            if disp is not None:
                try:
                    disp.close()
                except Exception:
                    pass

    # ------------------------------------------------------------------
    # GTK3 UI & Top-bar indicator
    # ------------------------------------------------------------------
    def _init_ui_and_tray(self) -> None:
        try:
            import gi

            gi.require_version("Gtk", "3.0")
            gi.require_version("Gdk", "3.0")
            gi.require_version("GdkPixbuf", "2.0")
            gi.require_version("Pango", "1.0")
            from gi.repository import Gdk, GdkPixbuf, Gtk, Pango

            ok, _ = Gtk.init_check([])
            if not ok:
                self._log("Gtk.init_check failed; dedicated UI disabled")
                return
            self.gtk = Gtk
            self.gdk_pixbuf = GdkPixbuf

            from . import ui

            ui.prewarm_pixbufs(GdkPixbuf, Gtk)

            self.bar = ui.AgentNotificationBar(
                Gtk=Gtk,
                Gdk=Gdk,
                GdkPixbuf=GdkPixbuf,
                GLib=GLib,
                Pango=Pango,
                get_items=self.inbox.list_items,
                get_counts=self.inbox.counts,
                get_history=self.get_live_history,
                on_jump_card=self._jump_card,
                on_dismiss_card=self._dismiss_card,
                on_clear_all=self._clear_all,
                on_undo_clear=self._undo_clear,
                on_go_back=self._cmd_go_back,
                on_focus_xid=self._cmd_focus_xid,
                get_muted=lambda: self.toasts_muted,
                on_toggle_mute=self._toggle_mute,
            )
            self.toasts = ui.ToastManager(
                Gtk=Gtk,
                Gdk=Gdk,
                GdkPixbuf=GdkPixbuf,
                GLib=GLib,
                Pango=Pango,
                on_jump_card=self._jump_card,
                on_dismiss_inbox=self._dismiss_card,
            )
            self.picker = ui.RecentWindowPicker(
                Gtk=Gtk,
                Gdk=Gdk,
                GdkPixbuf=GdkPixbuf,
                GLib=GLib,
                Pango=Pango,
                get_history=self.get_live_history,
                on_focus_xid=self._cmd_focus_xid,
            )
            self.back_hud = ui.BackStepHud(
                Gtk=Gtk,
                Gdk=Gdk,
                GdkPixbuf=GdkPixbuf,
                GLib=GLib,
                Pango=Pango,
            )
            self._log("Dedicated GTK3 Agent Notification Bar initialized")

            # Prefer 1-click Gtk.StatusIcon (ubuntu-appindicators intercepts SNI left-clicks).
            if not self._init_status_icon():
                self._init_appindicator()
        except Exception as exc:
            self._log(f"GTK3 UI init failed (non-fatal): {exc}")

    def _init_status_icon(self) -> bool:
        import warnings

        Gtk = self.gtk
        GdkPixbuf = self.gdk_pixbuf
        if Gtk is None or GdkPixbuf is None:
            return False
        try:
            for key, path in (
                ("idle", TRAY_ICON_NORMAL),
                ("done", TRAY_ICON_DONE),
                ("attention", TRAY_ICON_UNREAD),
            ):
                if os.path.isfile(path):
                    self._tray_pixbufs[key] = GdkPixbuf.Pixbuf.new_from_file_at_scale(path, 22, 22, True)

            with warnings.catch_warnings():
                warnings.simplefilter("ignore", DeprecationWarning)
                if "idle" in self._tray_pixbufs:
                    si = Gtk.StatusIcon.new_from_pixbuf(self._tray_pixbufs["idle"])
                else:
                    si = Gtk.StatusIcon.new_from_icon_name("edit-undo")
                si.set_title("Agent Notifications")
                si.set_visible(True)

            si.connect("activate", lambda _si: self.bar.toggle_from_tray() if self.bar else None)
            si.connect("popup-menu", self._on_status_icon_popup)
            si.connect("button-press-event", self._on_status_icon_button_press)
            self.status_icon = si
            self._update_status_icon()
            self._log("Top-bar 1-click status icon enabled")

            def _check_embedded() -> bool:
                if self.status_icon is None:
                    return False
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore", DeprecationWarning)
                    embedded = bool(self.status_icon.is_embedded())
                if not embedded:
                    self._log("StatusIcon not embedded; falling back to AppIndicator")
                    with warnings.catch_warnings():
                        warnings.simplefilter("ignore", DeprecationWarning)
                        self.status_icon.set_visible(False)
                    self.status_icon = None
                    self._init_appindicator()
                return False

            GLib.timeout_add(600, _check_embedded)
            return True
        except Exception as exc:
            self._log(f"StatusIcon init failed ({exc}); falling back to AppIndicator")
            self.status_icon = None
            return False

    def _init_appindicator(self) -> None:
        try:
            import gi

            gi.require_version("AyatanaAppIndicator3", "0.1")
            from gi.repository import AyatanaAppIndicator3

            icon_path = TRAY_ICON_NORMAL if os.path.isfile(TRAY_ICON_NORMAL) else "go-previous"
            self.indicator = AyatanaAppIndicator3.Indicator.new(
                "agent-notify-bar",
                icon_path,
                AyatanaAppIndicator3.IndicatorCategory.APPLICATION_STATUS,
            )
            self.indicator.set_status(AyatanaAppIndicator3.IndicatorStatus.ACTIVE)
            self.indicator.set_title("Agent Notifications")
            self._rebuild_tray_menu(force=True)
            self._log("Top-bar AppIndicator fallback enabled")
        except Exception as exc:
            self._log(f"Top-bar indicator unavailable (non-fatal): {exc}")
            self.indicator = None

    def _update_status_icon(self) -> None:
        if self.status_icon is None:
            return
        import warnings

        total, attn, _done = self.inbox.counts()
        state = "attention" if attn > 0 else ("done" if total > 0 else "idle")
        pb = self._tray_pixbufs.get(state) or self._tray_pixbufs.get("idle")
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", DeprecationWarning)
            if pb is not None:
                self.status_icon.set_from_pixbuf(pb)
            if total > 0:
                extra = f" ({attn} attention)" if attn > 0 else ""
                tip = (
                    f"Agent Notifications · {total} unread{extra}\n"
                    "Left-click: open bar · Right-click: Back & Last 5 · Middle-click: Go Back"
                )
            else:
                tip = (
                    "Agent Notifications · All caught up\n"
                    "Left-click: open bar · Right-click: Back & Last 5 · Middle-click: Go Back"
                )
            self.status_icon.set_tooltip_text(tip)

    def _on_status_icon_button_press(self, _si, event) -> bool:
        if event.button == 2:
            self._cmd_go_back()
            return True
        return False

    def _on_status_icon_popup(self, status_icon, button, activate_time) -> None:
        import warnings

        Gtk = self.gtk
        if Gtk is None:
            return
        menu = self._build_tray_gtk_menu()
        self._menu_widgets = menu
        try:
            menu.popup_at_pointer(None)
        except Exception:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", DeprecationWarning)
                menu.popup(None, None, Gtk.StatusIcon.position_menu, status_icon, button, activate_time)

    def _schedule_menu_refresh(self) -> None:
        if self.status_icon is not None:
            self._update_status_icon()
            return
        if self.indicator is None:
            return
        if self._menu_timer_id is not None:
            return
        self._menu_timer_id = GLib.timeout_add(140, self._rebuild_tray_menu)

    def _refresh_ui(self) -> None:
        if self.bar is not None and self.bar.is_visible():
            self.bar.refresh()
        self._schedule_menu_refresh()

    def _short_title(self, text: str, max_len: int = 34) -> str:
        s = (text or "").replace("\n", " ").strip()
        return s[: max_len - 1].rstrip() + "..." if len(s) > max_len else s

    def _build_tray_gtk_menu(self):
        Gtk = self.gtk
        total, attn, _done = self.inbox.counts()
        hist = self.get_live_history(limit=5)
        menu = Gtk.Menu()
        open_lbl = f"Open Agent Notifications ({total})" if total > 0 else "Open Agent Notifications"
        open_item = Gtk.MenuItem(label=open_lbl)
        open_item.connect("activate", lambda _w: self.bar.toggle() if self.bar else None)
        menu.append(open_item)

        menu.append(Gtk.SeparatorMenuItem())
        if hist:
            top = hist[0]
            back_item = Gtk.MenuItem(label=f"↩ Back to [{top['workspace']}] · {top['app']}")
            back_item.connect("activate", lambda _w: self._cmd_go_back())
            menu.append(back_item)
            for idx, item in enumerate(hist, start=1):
                t = self._short_title(item["title"], 32)
                lbl = f"{idx}. [{item['workspace']}] · {item['app']} · {t}" if t else f"{idx}. [{item['workspace']}] · {item['app']}"
                mi = Gtk.MenuItem(label=lbl)
                xid = int(item["xid"])
                mi.connect("activate", lambda _w, x=xid: self._cmd_focus_xid(x))
                menu.append(mi)
        else:
            empty = Gtk.MenuItem(label="No previous windows yet")
            empty.set_sensitive(False)
            menu.append(empty)

        menu.append(Gtk.SeparatorMenuItem())
        mute_lbl = "Unmute popup toasts" if self.toasts_muted else "Mute popup toasts"
        mute_item = Gtk.MenuItem(label=mute_lbl)
        mute_item.connect("activate", lambda _w: self._toggle_mute())
        menu.append(mute_item)

        if total > 0:
            suffix = f", {attn} attention" if attn > 0 else ""
            clr = Gtk.MenuItem(label=f"Clear all ({total}{suffix})")
            clr.connect("activate", lambda _w: self._clear_all())
            menu.append(clr)
        else:
            none_item = Gtk.MenuItem(label="All caught up")
            none_item.set_sensitive(False)
            menu.append(none_item)

        menu.show_all()
        return menu

    def _rebuild_tray_menu(self, force: bool = False) -> bool:
        self._menu_timer_id = None
        if self.indicator is None or self.gtk is None:
            return False

        total, attn, _done = self.inbox.counts()
        hist = self.get_live_history(limit=5)
        sig = (
            total,
            attn,
            self.toasts_muted,
            tuple((int(h["xid"]), h["workspace"], h["app"], h["title"]) for h in hist),
        )
        if not force and sig == self._last_menu_sig:
            return False
        self._last_menu_sig = sig

        icon = (
            TRAY_ICON_UNREAD
            if (attn > 0 and os.path.isfile(TRAY_ICON_UNREAD))
            else (
                TRAY_ICON_DONE
                if (total > 0 and os.path.isfile(TRAY_ICON_DONE))
                else TRAY_ICON_NORMAL
            )
        )
        if os.path.isfile(icon):
            self.indicator.set_icon_full(icon, "Agent Notifications")
        try:
            self.indicator.set_label(str(total) if total > 0 else "", "99")
        except Exception:
            pass

        menu = self._build_tray_gtk_menu()
        open_item = menu.get_children()[0]
        try:
            self.indicator.set_secondary_activate_target(None)
        except Exception:
            pass
        self.indicator.set_menu(menu)
        try:
            self.indicator.set_secondary_activate_target(open_item)
        except Exception:
            pass
        self._menu_widgets = menu
        return False

    # ------------------------------------------------------------------
    # Actions & RPC handlers
    # ------------------------------------------------------------------
    def _toggle_mute(self) -> bool:
        self.toasts_muted = not self.toasts_muted
        if self.toasts_muted and self.toasts is not None:
            self.toasts.dismiss_all()
        self._schedule_menu_refresh()
        return self.toasts_muted

    def _dismiss_card(self, nid: int) -> None:
        self.inbox.remove(nid)
        if self.toasts is not None:
            self.toasts.dismiss(nid)
        self._refresh_ui()

    def _clear_all(self) -> int:
        count = self.inbox.clear()
        if self.toasts is not None:
            self.toasts.dismiss_all()
        self._refresh_ui()
        return count

    def _undo_clear(self) -> int:
        restored = self.inbox.restore_cleared()
        if restored:
            self._refresh_ui()
        return restored

    def _jump_card(self, nid: int) -> None:
        item = self.inbox.get(nid)
        if not item:
            return
        target = item.get("target") or {}
        self._record_active_window_immediate()
        if target:
            try:
                core.focus_target(target)
            except Exception as exc:
                self._log(f"focus_target error for card {nid}: {exc}")

        source_key = str(item.get("source_key") or "").strip()
        self.inbox.remove(nid)
        if self.toasts is not None:
            self.toasts.dismiss(nid)
        if source_key:
            removed = self.inbox.remove_by_source_key(source_key)
            if self.toasts is not None:
                for rid in removed:
                    self.toasts.dismiss(rid)
        self._refresh_ui()

    def _cmd_go_back(self) -> Dict[str, Any]:
        now = time.monotonic()
        if now - self._nav_ts <= STEP_BACK_WINDOW_SECS and self._nav_list:
            nxt = self._nav_idx + 1
            if nxt < len(self._nav_list):
                self._nav_idx = nxt
                target_xid = self._nav_list[self._nav_idx]
                snap = self._get_snapshot(target_xid)
                if snap:
                    self._nav_ts = now
                    self._nav_expected_xid = target_xid
                    core.focus_target({"xid": target_xid})
                    if self.back_hud is not None:
                        self.back_hud.show_step(self._nav_idx + 1, len(self._nav_list), snap)
                    return {"ok": True, "item": snap, "index": self._nav_idx}
        origin = self._record_active_window_immediate()
        live = self.get_live_history(limit=5)
        if not live:
            return {"ok": False, "error": "no history"}
        self._nav_origin = origin
        self._nav_list = [int(it["xid"]) for it in live]
        self._nav_idx = 0
        target_xid = self._nav_list[0]
        self._nav_ts = now
        self._nav_expected_xid = target_xid
        core.focus_target({"xid": target_xid})
        if origin and origin != target_xid:
            self._push_history(origin)
        if self.back_hud is not None:
            self.back_hud.show_step(1, len(self._nav_list), live[0])
        return {"ok": True, "item": live[0], "index": 0}

    def _cmd_focus_xid(self, xid: int) -> Dict[str, Any]:
        if not xid or xid <= 0:
            return {"ok": False, "error": "invalid xid"}
        self._record_active_window_immediate()
        ok = core.focus_target({"xid": int(xid)})
        # Do not blindly wipe notifications here; the 0.8s dwell handler clears safely
        # only when the window has a single unread agent or the exact pane is focused.
        return {"ok": bool(ok)}

    def _handle_notify_local(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Resolve local hook context inside the warm daemon using cached X11 + shared D-Bus."""
        cwd = str(payload.get("cwd") or "")
        session_id = str(payload.get("session_id") or "")
        safe_env = payload.get("env") if isinstance(payload.get("env"), dict) else {}
        chain = payload.get("chain") if isinstance(payload.get("chain"), list) else []
        tmux_info = payload.get("tmux_info") if isinstance(payload.get("tmux_info"), dict) else None
        agent_key = str(payload.get("agent_key") or "generic")
        event_kind = str(payload.get("event_kind") or "complete")
        status_kind = str(payload.get("status_kind") or "done")
        detail = str(payload.get("detail") or "")
        mode = str(payload.get("mode") or "")

        windows = self.x11_cache.get_windows() if self.x11_cache is not None else None
        ctx = core.resolve_local_context(
            cwd=cwd,
            env=safe_env,
            chain=chain,
            windows=windows,
            tmux_info=tmux_info,
            dbus_bus=self.bus,
        )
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
        source_key = core.build_source_key(
            agent_key=agent_key,
            session_id=session_id,
            target=ctx.get("target"),
            cwd=cwd,
        )
        return self._handle_notify(
            {
                "source_key": source_key,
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
                "urgency": payload.get("urgency") or "normal",
                "expire_ms": int(payload.get("expire_ms") or 10000),
                "target": ctx.get("target"),
            }
        )

    def _handle_notify(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        record = self.inbox.add(payload)
        self._refresh_ui()

        show_popup = (
            self.toasts is not None
            and not self.toasts_muted
            and not os.path.exists(DISABLED_FILE)
            and (self.bar is None or not self.bar.is_visible())
        )
        if show_popup and self.toasts is not None:
            try:
                self.toasts.show_or_update_toast(record)
            except Exception as exc:
                self._log(f"toast error: {exc}")

        if self.use_gnome and self.notif_iface is not None:
            try:
                urgency_byte = URGENCY_MAP.get(str(record.get("urgency") or "normal").lower(), 1)
                hints: Dict[str, Any] = {"urgency": dbus.Byte(urgency_byte)}
                ip = str(record.get("image_path") or "")
                if ip and os.path.isfile(ip):
                    hints["image-path"] = dbus.String(ip)
                self.notif_iface.Notify(
                    str(record.get("app_name") or "Agent Notifications"),
                    dbus.UInt32(0),
                    str(record.get("app_icon") or "dialog-information"),
                    str(record.get("title") or ""),
                    str(record.get("body") or ""),
                    dbus.Array([], signature="s"),
                    dbus.Dictionary(hints, signature="sv"),
                    dbus.Int32(int(payload.get("expire_ms") or 10000)),
                )
            except Exception:
                pass

        return {"ok": True, "id": int(record["id"]), "coalesced": bool(record.get("coalesced"))}

    def _handle_request(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        cmd = str(payload.get("cmd") or "").strip().lower()
        if not cmd or cmd == "notify":
            return self._handle_notify(payload)
        if cmd == "notify_local":
            return self._handle_notify_local(payload)
        if cmd == "toggle_bar":
            vis = self.bar.toggle() if self.bar else False
            return {"ok": True, "visible": bool(vis)}
        if cmd == "show_bar":
            if self.bar:
                self.bar.show_bar()
            return {"ok": True, "visible": bool(self.bar)}
        if cmd == "hide_bar":
            if self.bar:
                self.bar.hide_bar()
            return {"ok": True, "visible": False}
        if cmd == "toggle_picker":
            vis = self.picker.toggle() if self.picker else False
            return {"ok": True, "visible": bool(vis)}
        if cmd == "get_history":
            limit = int(payload.get("limit") or 5)
            return {"ok": True, "items": self.get_live_history(limit=max(1, min(limit, 12)))}
        if cmd == "go_back":
            return self._cmd_go_back()
        if cmd == "focus_xid":
            return self._cmd_focus_xid(int(payload.get("xid") or 0))
        if cmd == "clear_all":
            return {"ok": True, "closed": self._clear_all()}
        if cmd == "undo_clear":
            return {"ok": True, "restored": self._undo_clear()}
        if cmd == "get_inbox":
            flt = str(payload.get("filter") or "all")
            total, attn, done = self.inbox.counts()
            return {
                "ok": True,
                "items": self.inbox.list_items(flt),
                "total": total,
                "attention": attn,
                "done": done,
                "muted": self.toasts_muted,
            }
        if cmd == "set_mute":
            self.toasts_muted = bool(payload.get("muted"))
            if self.toasts_muted and self.toasts is not None:
                self.toasts.dismiss_all()
            self._refresh_ui()
            return {"ok": True, "muted": self.toasts_muted}
        if cmd == "status":
            total, attn, done = self.inbox.counts()
            return {
                "ok": True,
                "total": total,
                "attention": attn,
                "done": done,
                "muted": self.toasts_muted,
                "pinned": bool(self.bar and self.bar.pinned),
                "bar_visible": bool(self.bar and self.bar.is_visible()),
                "history_count": len(self.history),
            }
        return {"ok": False, "error": f"unknown cmd: {cmd}"}

    def _on_accept(self, _fd, condition) -> bool:
        if self.server_sock is None:
            return False
        if condition & (GLib.IO_ERR | GLib.IO_HUP | GLib.IO_NVAL):
            return False
        try:
            conn, _ = self.server_sock.accept()
        except Exception as exc:
            self._log(f"accept failed: {exc}")
            return True
        try:
            conn.settimeout(1.5)
            chunks = []
            while True:
                data = conn.recv(4096)
                if not data:
                    break
                chunks.append(data)
                if b"\n" in data or sum(len(c) for c in chunks) > 65536:
                    break
            raw = b"".join(chunks).decode("utf-8", "replace").strip()
            if not raw:
                resp = {"ok": False, "error": "empty"}
            else:
                payload = json.loads(raw)
                if not isinstance(payload, dict):
                    resp = {"ok": False, "error": "invalid payload"}
                else:
                    resp = self._handle_request(payload)
            conn.sendall((json.dumps(resp) + "\n").encode("utf-8"))
        except Exception as exc:
            self._log(f"request error: {exc}")
            try:
                conn.sendall((json.dumps({"ok": False, "error": str(exc)}) + "\n").encode("utf-8"))
            except Exception:
                pass
        finally:
            try:
                conn.close()
            except Exception:
                pass
        return True

    def start(self) -> None:
        os.makedirs(os.path.dirname(self.sock_path), exist_ok=True)
        if os.path.exists(self.sock_path):
            try:
                os.unlink(self.sock_path)
            except OSError:
                pass

        old_umask = os.umask(0o177)
        try:
            self.server_sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            self.server_sock.bind(self.sock_path)
            os.chmod(self.sock_path, 0o600)
            self.server_sock.listen(32)
            self.server_sock.setblocking(False)
        finally:
            os.umask(old_umask)

        GLib.io_add_watch(
            self.server_sock.fileno(),
            GLib.IO_IN | GLib.IO_ERR | GLib.IO_HUP,
            self._on_accept,
        )

        self._setup_x11_watcher()
        self._init_ui_and_tray()

        def _stop(_sig, _frame) -> None:
            self.loop.quit()

        signal.signal(signal.SIGTERM, _stop)
        signal.signal(signal.SIGINT, _stop)

        self._log(f"agent-notify-daemon listening on {self.sock_path}")
        try:
            self.loop.run()
        finally:
            self.cleanup()

    def cleanup(self) -> None:
        self._cancel_timer("_settle_timer_id")
        self._cancel_timer("_dwell_timer_id")
        self._cancel_timer("_menu_timer_id")
        self._close_watch_disp()
        if self.toasts is not None:
            try:
                self.toasts.dismiss_all()
            except Exception:
                pass
        if self.server_sock is not None:
            try:
                self.server_sock.close()
            except Exception:
                pass
            self.server_sock = None
        if os.path.exists(self.sock_path):
            try:
                os.unlink(self.sock_path)
            except OSError:
                pass


def main() -> int:
    daemon = AgentNotifyDaemon()
    daemon.start()
    return 0

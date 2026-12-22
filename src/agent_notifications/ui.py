"""High-craft, smooth GTK3 Agent Notification Bar, corner toasts, Last-5 picker, and Back-Step HUD."""

from __future__ import annotations

import os
import time
from typing import Any, Callable, Dict, List, Optional, Tuple

from . import core

UI_CSS = b"""
window.an-root {
    background-color: transparent;
}
box.an-surface {
    background-color: #0f121a;
    border: 1px solid #2b3246;
    border-radius: 14px;
    box-shadow: 0 12px 30px rgba(0, 0, 0, 0.54), 0 2px 8px rgba(0, 0, 0, 0.34);
}
box.an-toast-surface {
    background-color: #141824;
    border: 1px solid #2e364a;
    border-radius: 12px;
    box-shadow: 0 10px 26px rgba(0, 0, 0, 0.52), 0 2px 6px rgba(0, 0, 0, 0.30);
}
box.an-toast-surface.attention {
    border: 1px solid rgba(245, 158, 11, 0.72);
}
box.an-hud-surface {
    background-color: rgba(15, 18, 26, 0.96);
    border: 1px solid rgba(169, 155, 234, 0.45);
    border-radius: 999px;
    box-shadow: 0 8px 24px rgba(0, 0, 0, 0.50);
    padding: 7px 16px;
}
label.an-heading {
    color: #eef1f8;
    font-weight: 700;
    font-size: 14px;
}
label.an-count-pill {
    color: #dccfff;
    background-color: #211d36;
    border: 1px solid #3a3260;
    border-radius: 9px;
    font-weight: 700;
    font-size: 11px;
    padding: 1px 7px;
}
label.an-count-pill.attention {
    color: #fde68a;
    background-color: rgba(245, 158, 11, 0.18);
    border: 1px solid rgba(245, 158, 11, 0.50);
}
label.an-dup-pill {
    color: #d8b4fe;
    background-color: rgba(168, 85, 247, 0.20);
    border: 1px solid rgba(168, 85, 247, 0.40);
    border-radius: 6px;
    font-weight: 700;
    font-size: 10px;
    padding: 0 5px;
}
button.an-btn {
    background-color: #1f2432;
    color: #e2e6f2;
    border: 1px solid #30374a;
    border-radius: 7px;
    padding: 3px 8px;
    font-size: 11px;
    font-weight: 600;
    min-height: 24px;
    transition: background-color 110ms ease, border-color 110ms ease;
}
button.an-btn:hover {
    background-color: #2b3245;
    border-color: #3d4760;
}
button.an-btn.active {
    background-color: rgba(169, 155, 234, 0.22);
    border-color: rgba(169, 155, 234, 0.58);
    color: #eef1f8;
}
button.an-btn.icon-btn {
    padding: 2px 7px;
    min-width: 24px;
}
button.an-tab {
    background-color: transparent;
    color: #929bb0;
    border: 1px solid transparent;
    border-radius: 7px;
    padding: 4px 10px;
    font-size: 11px;
    font-weight: 600;
    min-height: 24px;
    transition: background-color 110ms ease, color 110ms ease, border-color 110ms ease;
}
button.an-tab:hover {
    background-color: #181c27;
    color: #d5dae7;
}
button.an-tab.active {
    background-color: #1f2432;
    color: #eef1f8;
    border: 1px solid #3a3260;
}
entry.an-search {
    background-color: #161a24;
    color: #eef1f8;
    border: 1px solid #2c3448;
    border-radius: 8px;
    padding: 4px 10px;
    font-size: 12px;
    min-height: 26px;
}
entry.an-search:focus {
    border-color: rgba(169, 155, 234, 0.65);
}
box.an-undo-bar {
    background-color: #1e2333;
    border: 1px solid #3a3260;
    border-radius: 9px;
    padding: 6px 10px;
}
label.an-undo-lbl {
    color: #d5dae7;
    font-size: 11px;
    font-weight: 500;
}
scrolledwindow.an-scroll, viewport.an-viewport, box.an-list {
    background-color: transparent;
    border: none;
}
scrollbar.vertical slider {
    background-color: rgba(146, 155, 176, 0.30);
    border-radius: 4px;
    min-width: 5px;
    min-height: 24px;
}
scrollbar.vertical slider:hover {
    background-color: rgba(169, 155, 234, 0.55);
}
eventbox.an-card {
    background-color: #181c27;
    border: 1px solid #272d3c;
    border-radius: 11px;
    transition: background-color 110ms ease, border-color 110ms ease;
}
eventbox.an-card.hovered {
    background-color: #1f2535;
    border-color: #3a445d;
}
eventbox.an-card.selected {
    background-color: #212638;
    border-color: rgba(169, 155, 234, 0.72);
}
eventbox.an-card.attention {
    border-left: 3px solid #f59e0b;
}
label.an-app {
    color: #d5dae7;
    font-weight: 600;
    font-size: 11px;
}
label.an-ws {
    color: #c7d2fe;
    background-color: rgba(99, 102, 241, 0.22);
    border-radius: 5px;
    font-weight: 600;
    font-size: 10px;
    padding: 1px 6px;
}
label.an-time {
    color: #929bb0;
    font-size: 10px;
}
label.an-subject {
    color: #eef1f8;
    font-weight: 700;
    font-size: 12px;
}
label.an-meta {
    color: #929bb0;
    font-size: 10px;
    font-style: italic;
}
label.an-detail {
    color: #d5dae7;
    font-size: 11px;
}
label.an-status-done {
    color: #4ade80;
    font-weight: 700;
    font-size: 11px;
}
label.an-status-attn {
    color: #fbbf24;
    font-weight: 700;
    font-size: 11px;
}
button.an-dismiss {
    background: transparent;
    color: #6b7386;
    border: none;
    padding: 0 4px;
    min-width: 18px;
    min-height: 18px;
    font-size: 13px;
    border-radius: 5px;
}
button.an-dismiss:hover {
    color: #eef1f8;
    background-color: rgba(255, 255, 255, 0.10);
}
label.an-empty-icon {
    color: #4ade80;
    font-size: 26px;
    font-weight: 700;
}
label.an-empty-title {
    color: #eef1f8;
    font-size: 13px;
    font-weight: 700;
}
label.an-empty-sub {
    color: #929bb0;
    font-size: 11px;
}
label.an-keycap {
    color: #e5e7eb;
    background-color: rgba(255, 255, 255, 0.08);
    border: 1px solid rgba(255, 255, 255, 0.16);
    border-radius: 5px;
    font-weight: 700;
    font-size: 10px;
    padding: 0 5px;
}
label.an-hint {
    color: #848da3;
    font-size: 10px;
}
label.an-hud-step {
    color: #c7d2fe;
    font-weight: 700;
    font-size: 12px;
}
label.an-hud-text {
    color: #eef1f8;
    font-weight: 600;
    font-size: 12px;
}
listbox.an-lb {
    background-color: transparent;
}
row.an-pick-row {
    background-color: transparent;
    border: 1px solid transparent;
    border-radius: 10px;
    padding: 6px 10px;
    margin: 2px 0;
    transition: background-color 100ms ease, border-color 100ms ease;
}
row.an-pick-row:hover {
    background-color: #1c212e;
}
row.an-pick-row:selected {
    background-color: rgba(169, 155, 234, 0.20);
    border: 1px solid rgba(169, 155, 234, 0.50);
}
"""

_CSS_INSTALLED = False
_PIXBUF_CACHE: Dict[Tuple[str, int], Any] = {}
_SHADOW_PAD = 18


def install_css(Gtk, Gdk) -> None:
    global _CSS_INSTALLED
    if _CSS_INSTALLED:
        return
    provider = Gtk.CssProvider()
    provider.load_from_data(UI_CSS)
    Gtk.StyleContext.add_provider_for_screen(
        Gdk.Screen.get_default(),
        provider,
        Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
    )
    _CSS_INSTALLED = True


def _relative_time(ts: float) -> str:
    delta = max(0, int(time.time() - ts))
    if delta < 60:
        return "now"
    if delta < 3600:
        return f"{delta // 60}m"
    if delta < 86400:
        return f"{delta // 3600}h"
    return f"{delta // 86400}d"


def _status_badge_text(status_kind: str) -> Tuple[str, str]:
    sk = (status_kind or "done").lower()
    if sk == "permission":
        return "⚠ Permission", "an-status-attn"
    if sk == "input":
        return "💬 Input", "an-status-attn"
    if sk == "idle":
        return "⏳ Waiting", "an-status-attn"
    if sk == "attention":
        return "⚠ Attention", "an-status-attn"
    return "✓ Done", "an-status-done"


def _load_pixbuf(GdkPixbuf, Gtk, path_or_name: str, size: int):
    if not path_or_name:
        return None
    key = (path_or_name, size)
    if key in _PIXBUF_CACHE:
        return _PIXBUF_CACHE[key]
    pb = None
    if os.path.isfile(path_or_name):
        try:
            pb = GdkPixbuf.Pixbuf.new_from_file_at_scale(path_or_name, size, size, True)
        except Exception:
            pb = None
    if pb is None:
        local_app = os.path.join(core.ICONS_DIR, "apps", f"app-{path_or_name}.png")
        if os.path.isfile(local_app):
            try:
                pb = GdkPixbuf.Pixbuf.new_from_file_at_scale(local_app, size, size, True)
            except Exception:
                pb = None
    if pb is None:
        try:
            theme = Gtk.IconTheme.get_default()
            for name in (path_or_name, "application-x-executable"):
                info = theme.lookup_icon(name, size, 0)
                if info:
                    pb = info.load_icon()
                    break
        except Exception:
            pb = None
    if pb is not None:
        _PIXBUF_CACHE[key] = pb
    return pb


def prewarm_pixbufs(GdkPixbuf, Gtk) -> None:
    """Pre-decode rendered notification icons once at daemon startup for zero I/O later."""
    if not os.path.isdir(core.ICONS_DIR):
        return
    for name in os.listdir(core.ICONS_DIR):
        if name.startswith("agent-") and name.endswith(".png"):
            p = os.path.join(core.ICONS_DIR, name)
            _load_pixbuf(GdkPixbuf, Gtk, p, 44)
            _load_pixbuf(GdkPixbuf, Gtk, p, 40)
    apps_dir = os.path.join(core.ICONS_DIR, "apps")
    if os.path.isdir(apps_dir):
        for name in os.listdir(apps_dir):
            if name.endswith(".png"):
                p = os.path.join(apps_dir, name)
                _load_pixbuf(GdkPixbuf, Gtk, p, 14)
                _load_pixbuf(GdkPixbuf, Gtk, p, 13)
                _load_pixbuf(GdkPixbuf, Gtk, p, 24)


def _primary_workarea(Gdk) -> Tuple[int, int, int, int]:
    display = Gdk.Display.get_default()
    if display is None:
        return 0, 0, 1920, 1080
    mon = display.get_primary_monitor() or display.get_monitor(0)
    if mon is None:
        return 0, 0, 1920, 1080
    geom = mon.get_workarea()
    return int(geom.x), int(geom.y), int(geom.width), int(geom.height)


def _setup_transparent_window(win) -> None:
    win.set_app_paintable(True)
    win.get_style_context().add_class("an-root")
    screen = win.get_screen()
    visual = screen.get_rgba_visual()
    if visual and screen.is_composited():
        win.set_visual(visual)


def _set_pointer_cursor(Gdk, widget) -> None:
    def _apply(w, _e=None):
        gw = w.get_window()
        if gw is not None:
            try:
                cur = Gdk.Cursor.new_from_name(w.get_display(), "pointer")
                gw.set_cursor(cur)
            except Exception:
                pass
        return False

    widget.connect("realize", _apply)


class _WindowAnim:
    """Smooth ~60fps ease-out cubic window position/opacity animator."""

    def __init__(self, GLib, win) -> None:
        self.GLib = GLib
        self.win = win
        self._tid: Optional[int] = None

    def cancel(self) -> None:
        if self._tid is not None:
            try:
                self.GLib.source_remove(self._tid)
            except Exception:
                pass
            self._tid = None

    def run(
        self,
        start_xy: Tuple[int, int],
        end_xy: Tuple[int, int],
        start_op: float,
        end_op: float,
        duration_ms: int = 150,
        on_done: Optional[Callable[[], None]] = None,
    ) -> None:
        self.cancel()
        t0 = time.monotonic()
        dur = max(0.016, duration_ms / 1000.0)
        sx, sy = start_xy
        ex, ey = end_xy

        def _tick() -> bool:
            p = min(1.0, (time.monotonic() - t0) / dur)
            e = 1.0 - (1.0 - p) ** 3  # ease-out cubic
            nx = round(sx + (ex - sx) * e)
            ny = round(sy + (ey - sy) * e)
            nop = max(0.0, min(1.0, start_op + (end_op - start_op) * e))
            try:
                self.win.move(nx, ny)
                self.win.set_opacity(nop)
            except Exception:
                self._tid = None
                if on_done:
                    on_done()
                return False
            if p >= 1.0:
                self._tid = None
                if on_done:
                    on_done()
                return False
            return True

        self._tid = self.GLib.timeout_add(16, _tick)


class AgentNotificationBar:
    """Dedicated fast-toggle right-edge GTK3 Agent Notification Bar."""

    TAB_ORDER = ("all", "attention", "done", "recent")

    def __init__(
        self,
        Gtk,
        Gdk,
        GdkPixbuf,
        GLib,
        Pango,
        get_items: Callable[[str], List[Dict[str, Any]]],
        get_counts: Callable[[], Tuple[int, int, int]],
        get_history: Callable[[int], List[Dict[str, Any]]],
        on_jump_card: Callable[[int], None],
        on_dismiss_card: Callable[[int], None],
        on_clear_all: Callable[[], int],
        on_undo_clear: Callable[[], int],
        on_go_back: Callable[[], None],
        on_focus_xid: Callable[[int], None],
        get_muted: Callable[[], bool],
        on_toggle_mute: Callable[[], bool],
    ) -> None:
        self.Gtk = Gtk
        self.Gdk = Gdk
        self.GdkPixbuf = GdkPixbuf
        self.GLib = GLib
        self.Pango = Pango

        self.get_items = get_items
        self.get_counts = get_counts
        self.get_history = get_history
        self.on_jump_card = on_jump_card
        self.on_dismiss_card = on_dismiss_card
        self.on_clear_all = on_clear_all
        self.on_undo_clear = on_undo_clear
        self.on_go_back = on_go_back
        self.on_focus_xid = on_focus_xid
        self.get_muted = get_muted
        self.on_toggle_mute = on_toggle_mute

        self.active_tab = "all"
        self.pinned = False
        self.search_visible = False
        self.search_query = ""
        self._selected_idx = 0
        self._card_widgets: List[Any] = []
        self._visible_items: List[Dict[str, Any]] = []
        self._visible_history: List[Dict[str, Any]] = []
        self._refresh_timer_id: Optional[int] = None
        self._hide_guard_id: Optional[int] = None
        self._undo_timer_id: Optional[int] = None
        self._ignore_focus_out_until = 0.0
        self._last_hidden_at = 0.0
        self._hiding = False

        install_css(Gtk, Gdk)

        self.win = Gtk.Window(type=Gtk.WindowType.TOPLEVEL)
        self.win.set_title("Agent Notifications")
        self.win.set_wmclass("agent-notify-bar", "AgentNotifyBar")
        self.win.set_decorated(False)
        self.win.set_keep_above(True)
        self.win.set_skip_taskbar_hint(True)
        self.win.set_skip_pager_hint(True)
        _setup_transparent_window(self.win)
        self.anim = _WindowAnim(GLib, self.win)

        # Transparent outer padding holds the soft drop shadow without clipping.
        shadow_wrap = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        shadow_wrap.set_margin_top(10)
        shadow_wrap.set_margin_bottom(_SHADOW_PAD)
        shadow_wrap.set_margin_start(_SHADOW_PAD)
        shadow_wrap.set_margin_end(12)
        self.win.add(shadow_wrap)

        surface = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        surface.get_style_context().add_class("an-surface")
        shadow_wrap.pack_start(surface, True, True, 0)

        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=9)
        outer.set_margin_top(14)
        outer.set_margin_bottom(12)
        outer.set_margin_start(14)
        outer.set_margin_end(14)
        surface.pack_start(outer, True, True, 0)

        # Header row
        hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=5)
        title_lbl = Gtk.Label(label="Agent Notifications")
        title_lbl.get_style_context().add_class("an-heading")
        hdr.pack_start(title_lbl, False, False, 0)

        self.count_pill = Gtk.Label(label="0")
        self.count_pill.get_style_context().add_class("an-count-pill")
        hdr.pack_start(self.count_pill, False, False, 0)

        hdr.pack_start(Gtk.Box(), True, True, 0)

        back_btn = Gtk.Button(label="↩")
        back_btn.set_tooltip_text("Back to previous window (B)")
        back_btn.get_style_context().add_class("an-btn")
        back_btn.get_style_context().add_class("icon-btn")
        back_btn.connect("clicked", self._handle_back)
        hdr.pack_start(back_btn, False, False, 0)

        self.search_btn = Gtk.Button(label="⌕")
        self.search_btn.set_tooltip_text("Filter notifications (/)")
        self.search_btn.get_style_context().add_class("an-btn")
        self.search_btn.get_style_context().add_class("icon-btn")
        self.search_btn.connect("clicked", lambda _w: self._toggle_search())
        hdr.pack_start(self.search_btn, False, False, 0)

        self.pin_btn = Gtk.Button(label="📌")
        self.pin_btn.set_tooltip_text("Pin bar open while triaging (P)")
        self.pin_btn.get_style_context().add_class("an-btn")
        self.pin_btn.get_style_context().add_class("icon-btn")
        self.pin_btn.connect("clicked", lambda _w: self._toggle_pin())
        hdr.pack_start(self.pin_btn, False, False, 0)

        self.mute_btn = Gtk.Button(label="🔔")
        self.mute_btn.set_tooltip_text("Mute/unmute floating toasts")
        self.mute_btn.get_style_context().add_class("an-btn")
        self.mute_btn.get_style_context().add_class("icon-btn")
        self.mute_btn.connect("clicked", self._handle_toggle_mute)
        hdr.pack_start(self.mute_btn, False, False, 0)

        clr_btn = Gtk.Button(label="Clear")
        clr_btn.set_tooltip_text("Clear all notifications (C)")
        clr_btn.get_style_context().add_class("an-btn")
        clr_btn.connect("clicked", self._handle_clear)
        hdr.pack_start(clr_btn, False, False, 0)

        close_btn = Gtk.Button(label="×")
        close_btn.set_tooltip_text("Close (Esc)")
        close_btn.get_style_context().add_class("an-btn")
        close_btn.get_style_context().add_class("icon-btn")
        close_btn.connect("clicked", lambda _w: self.hide_bar())
        hdr.pack_start(close_btn, False, False, 0)
        outer.pack_start(hdr, False, False, 0)

        # Tabs row
        tabs = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        self.tab_buttons: Dict[str, Any] = {}
        for key, label in (
            ("all", "All"),
            ("attention", "Attention"),
            ("done", "Done"),
            ("recent", "Recent (5)"),
        ):
            btn = Gtk.Button(label=label)
            btn.get_style_context().add_class("an-tab")
            btn.connect("clicked", lambda _w, k=key: self._set_tab(k))
            tabs.pack_start(btn, False, False, 0)
            self.tab_buttons[key] = btn
        outer.pack_start(tabs, False, False, 0)

        # Collapsible live search bar
        self.search_entry = Gtk.Entry()
        self.search_entry.set_placeholder_text("Filter by workspace, project, or text...")
        self.search_entry.get_style_context().add_class("an-search")
        self.search_entry.set_no_show_all(True)
        self.search_entry.connect("changed", self._on_search_changed)
        outer.pack_start(self.search_entry, False, False, 0)

        # Inline Undo Clear banner
        self.undo_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.undo_bar.get_style_context().add_class("an-undo-bar")
        self.undo_bar.set_no_show_all(True)
        self.undo_lbl = Gtk.Label(label="")
        self.undo_lbl.set_xalign(0.0)
        self.undo_lbl.get_style_context().add_class("an-undo-lbl")
        self.undo_bar.pack_start(self.undo_lbl, True, True, 0)
        undo_btn = Gtk.Button(label="Undo")
        undo_btn.get_style_context().add_class("an-btn")
        undo_btn.connect("clicked", self._handle_undo)
        self.undo_bar.pack_end(undo_btn, False, False, 0)
        outer.pack_start(self.undo_bar, False, False, 0)

        # Scrollable cards list
        self.scroll = Gtk.ScrolledWindow()
        self.scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.scroll.get_style_context().add_class("an-scroll")

        self.list_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.list_box.get_style_context().add_class("an-list")
        self.scroll.add(self.list_box)
        outer.pack_start(self.scroll, True, True, 0)

        # Subtle footer hint
        foot = Gtk.Label(label="↑↓ Enter · 1-9 jump · X dismiss · / filter · P pin · B back")
        foot.set_xalign(0.0)
        foot.get_style_context().add_class("an-hint")
        outer.pack_start(foot, False, False, 0)

        self.win.connect("delete-event", lambda _w, _e: (self.hide_bar(), True)[1])
        self.win.connect("key-press-event", self._on_key_press)
        self.win.connect("focus-out-event", self._on_focus_out)

    def is_visible(self) -> bool:
        return bool(self.win.get_visible()) and not self._hiding

    def _target_geometry(self) -> Tuple[int, int, int, int]:
        mx, my, mw, mh = _primary_workarea(self.Gdk)
        win_w = 434 + _SHADOW_PAD + 12
        win_h = min(760, max(380, mh - 28)) + 10 + _SHADOW_PAD
        x = mx + mw - win_w
        y = my + 4
        return x, y, win_w, win_h

    def show_bar(self) -> None:
        self._hiding = False
        self._ignore_focus_out_until = time.monotonic() + 0.28
        tx, ty, tw, th = self._target_geometry()
        self.win.set_size_request(tw, th)
        self.win.resize(tw, th)
        self.refresh()
        self.win.set_opacity(0.0)
        self.win.move(tx + 26, ty)
        self.win.show_all()
        self.win.present()
        self.anim.run((tx + 26, ty), (tx, ty), 0.0, 1.0, duration_ms=150)
        if self._refresh_timer_id is None:
            self._refresh_timer_id = self.GLib.timeout_add_seconds(30, self._on_periodic_refresh)

    def hide_bar(self) -> None:
        if not self.win.get_visible() or self._hiding:
            return
        self._hiding = True
        self._last_hidden_at = time.monotonic()
        if self._refresh_timer_id is not None:
            try:
                self.GLib.source_remove(self._refresh_timer_id)
            except Exception:
                pass
            self._refresh_timer_id = None
        if self._hide_guard_id is not None:
            try:
                self.GLib.source_remove(self._hide_guard_id)
            except Exception:
                pass
            self._hide_guard_id = None
        tx, ty, _tw, _th = self._target_geometry()

        def _finish() -> None:
            self._hiding = False
            self.win.hide()
            self.win.set_opacity(1.0)

        self.anim.run((tx, ty), (tx + 22, ty), self.win.get_opacity(), 0.0, duration_ms=100, on_done=_finish)

    def toggle(self) -> bool:
        if self.is_visible():
            self.hide_bar()
            return False
        self.show_bar()
        return True

    def toggle_from_tray(self) -> bool:
        """Toggle on tray icon click, ignoring focus-out close-then-reopen race."""
        if self.is_visible():
            self.hide_bar()
            return False
        if (time.monotonic() - self._last_hidden_at) < 0.35:
            return False
        self.show_bar()
        return True

    def _on_periodic_refresh(self) -> bool:
        if not self.is_visible():
            self._refresh_timer_id = None
            return False
        self.refresh()
        return True

    def _on_focus_out(self, _widget, _event) -> bool:
        if self.pinned or time.monotonic() < self._ignore_focus_out_until:
            return False
        if self._hide_guard_id is not None:
            return False

        def _maybe_hide() -> bool:
            self._hide_guard_id = None
            if not self.pinned and self.win.get_visible() and not self.win.has_toplevel_focus():
                self.hide_bar()
            return False

        self._hide_guard_id = self.GLib.timeout_add(120, _maybe_hide)
        return False

    def _toggle_pin(self) -> None:
        self.pinned = not self.pinned
        self._update_header()

    def _toggle_search(self) -> None:
        self.search_visible = not self.search_visible
        if self.search_visible:
            self.search_entry.show()
            self.search_entry.grab_focus()
        else:
            self.search_entry.set_text("")
            self.search_query = ""
            self.search_entry.hide()
            self.refresh()
        self._update_header()

    def _on_search_changed(self, entry) -> None:
        self.search_query = (entry.get_text() or "").strip().lower()
        self._selected_idx = 0
        self.refresh()

    def _set_tab(self, key: str) -> None:
        self.active_tab = key
        self._selected_idx = 0
        self.refresh()

    def _cycle_tab(self, delta: int) -> None:
        idx = self.TAB_ORDER.index(self.active_tab)
        self._set_tab(self.TAB_ORDER[(idx + delta) % len(self.TAB_ORDER)])

    def _handle_back(self, _w) -> None:
        self.hide_bar()
        self.on_go_back()

    def _handle_clear(self, _w) -> None:
        count = self.on_clear_all()
        if count > 0:
            noun = "notification" if count == 1 else "notifications"
            self.undo_lbl.set_label(f"Cleared {count} {noun}")
            self.undo_bar.show()
            if self._undo_timer_id is not None:
                try:
                    self.GLib.source_remove(self._undo_timer_id)
                except Exception:
                    pass
            self._undo_timer_id = self.GLib.timeout_add(5000, self._hide_undo_bar)
        self.refresh()

    def _hide_undo_bar(self) -> bool:
        self._undo_timer_id = None
        self.undo_bar.hide()
        return False

    def _handle_undo(self, _w) -> None:
        if self._undo_timer_id is not None:
            try:
                self.GLib.source_remove(self._undo_timer_id)
            except Exception:
                pass
            self._undo_timer_id = None
        self.undo_bar.hide()
        self.on_undo_clear()
        self.refresh()

    def _handle_toggle_mute(self, _w) -> None:
        self.on_toggle_mute()
        self._update_header()

    def _update_selection(self, ensure_visible: bool = False) -> None:
        for idx, card in enumerate(self._card_widgets):
            ctx = card.get_style_context()
            if idx == self._selected_idx:
                ctx.add_class("selected")
            else:
                ctx.remove_class("selected")
        if ensure_visible and 0 <= self._selected_idx < len(self._card_widgets):
            card = self._card_widgets[self._selected_idx]
            alloc = card.get_allocation()
            vadj = self.scroll.get_vadjustment()
            if vadj and alloc.height > 0:
                top = alloc.y
                bot = alloc.y + alloc.height
                cur_top = vadj.get_value()
                page = vadj.get_page_size()
                if top < cur_top:
                    vadj.set_value(max(0, top - 6))
                elif bot > cur_top + page:
                    vadj.set_value(bot - page + 6)

    def _on_key_press(self, _widget, event) -> bool:
        kv = event.keyval
        in_search = self.search_visible and self.search_entry.has_focus()

        if kv == self.Gdk.KEY_Escape:
            if in_search or self.search_visible:
                self._toggle_search()
            else:
                self.hide_bar()
            return True

        if in_search:
            if kv in (self.Gdk.KEY_Down, self.Gdk.KEY_Return, self.Gdk.KEY_KP_Enter):
                if self._card_widgets:
                    self.win.set_focus(None)
                    if kv in (self.Gdk.KEY_Return, self.Gdk.KEY_KP_Enter):
                        self._activate_index(self._selected_idx)
                    return True
            return False

        if kv == self.Gdk.KEY_slash:
            if not self.search_visible:
                self._toggle_search()
            else:
                self.search_entry.grab_focus()
            return True
        if kv in (self.Gdk.KEY_Tab, self.Gdk.KEY_Right):
            self._cycle_tab(1)
            return True
        if kv in (self.Gdk.KEY_ISO_Left_Tab, self.Gdk.KEY_Left):
            self._cycle_tab(-1)
            return True
        if kv in (self.Gdk.KEY_Down, self.Gdk.KEY_j):
            if self._card_widgets:
                self._selected_idx = min(len(self._card_widgets) - 1, self._selected_idx + 1)
                self._update_selection(ensure_visible=True)
            return True
        if kv in (self.Gdk.KEY_Up, self.Gdk.KEY_k):
            if self._card_widgets:
                self._selected_idx = max(0, self._selected_idx - 1)
                self._update_selection(ensure_visible=True)
            return True
        if kv in (self.Gdk.KEY_Return, self.Gdk.KEY_KP_Enter):
            self._activate_index(self._selected_idx)
            return True
        if kv in (self.Gdk.KEY_Delete, self.Gdk.KEY_BackSpace, self.Gdk.KEY_x, self.Gdk.KEY_X):
            if self.active_tab != "recent" and 0 <= self._selected_idx < len(self._visible_items):
                nid = int(self._visible_items[self._selected_idx]["id"])
                self.on_dismiss_card(nid)
                self.refresh()
                return True
        if kv in (self.Gdk.KEY_b, self.Gdk.KEY_B):
            self.hide_bar()
            self.on_go_back()
            return True
        if kv in (self.Gdk.KEY_p, self.Gdk.KEY_P):
            self._toggle_pin()
            return True
        if kv in (self.Gdk.KEY_c, self.Gdk.KEY_C):
            self._handle_clear(None)
            return True
        if self.Gdk.KEY_1 <= kv <= self.Gdk.KEY_9:
            self._activate_index(kv - self.Gdk.KEY_1)
            return True
        return False

    def _activate_index(self, idx: int) -> None:
        if self.active_tab == "recent":
            if 0 <= idx < len(self._visible_history):
                xid = int(self._visible_history[idx]["xid"])
                self.hide_bar()
                self.on_focus_xid(xid)
        else:
            if 0 <= idx < len(self._visible_items):
                nid = int(self._visible_items[idx]["id"])
                self.hide_bar()
                self.on_jump_card(nid)

    def _update_header(self) -> None:
        total, attn, done = self.get_counts()
        self.count_pill.set_label(str(total))
        ctx = self.count_pill.get_style_context()
        if attn > 0:
            ctx.add_class("attention")
        else:
            ctx.remove_class("attention")

        self.mute_btn.set_label("🔕" if self.get_muted() else "🔔")
        pctx = self.pin_btn.get_style_context()
        if self.pinned:
            pctx.add_class("active")
        else:
            pctx.remove_class("active")
        sctx = self.search_btn.get_style_context()
        if self.search_visible:
            sctx.add_class("active")
        else:
            sctx.remove_class("active")

        self.tab_buttons["all"].set_label(f"All ({total})")
        self.tab_buttons["attention"].set_label(f"Attention ({attn})")
        self.tab_buttons["done"].set_label(f"Done ({done})")
        for key, btn in self.tab_buttons.items():
            bctx = btn.get_style_context()
            if key == self.active_tab:
                bctx.add_class("active")
            else:
                bctx.remove_class("active")

    def _matches_search(self, item: Dict[str, Any], is_recent: bool = False) -> bool:
        q = self.search_query
        if not q:
            return True
        if is_recent:
            hay = f"{item.get('workspace','')} {item.get('app','')} {item.get('title','')}".lower()
        else:
            hay = (
                f"{item.get('workspace','')} {item.get('app_name','')} "
                f"{item.get('subject','')} {item.get('title','')} "
                f"{item.get('meta','')} {item.get('detail','')}"
            ).lower()
        return q in hay

    def _build_empty_state(self, title: str, subtitle: str):
        Gtk = self.Gtk
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        box.set_valign(Gtk.Align.CENTER)
        box.set_margin_top(60)
        box.set_margin_bottom(40)

        ic = Gtk.Label(label="✓")
        ic.get_style_context().add_class("an-empty-icon")
        box.pack_start(ic, False, False, 0)

        t = Gtk.Label(label=title)
        t.get_style_context().add_class("an-empty-title")
        box.pack_start(t, False, False, 0)

        sub = Gtk.Label(label=subtitle)
        sub.get_style_context().add_class("an-empty-sub")
        sub.set_justify(Gtk.Justification.CENTER)
        box.pack_start(sub, False, False, 0)
        return box

    def refresh(self) -> None:
        self._update_header()
        for child in list(self.list_box.get_children()):
            self.list_box.remove(child)
        self._card_widgets = []

        if self.active_tab == "recent":
            raw_hist = self.get_history(5)
            self._visible_history = [h for h in raw_hist if self._matches_search(h, is_recent=True)]
            self._visible_items = []
            if not self._visible_history:
                msg = "No matching windows" if self.search_query else "No previous windows yet"
                self.list_box.pack_start(
                    self._build_empty_state(msg, "Switch windows to build your Last-5 list."),
                    False,
                    False,
                    0,
                )
            else:
                for idx, item in enumerate(self._visible_history, start=1):
                    card = self._build_recent_card(idx, item)
                    self._card_widgets.append(card)
                    self.list_box.pack_start(card, False, False, 0)
        else:
            raw_items = self.get_items(self.active_tab)
            self._visible_items = [it for it in raw_items if self._matches_search(it)]
            self._visible_history = []
            if not self._visible_items:
                if self.search_query:
                    self.list_box.pack_start(
                        self._build_empty_state("No matches", f"Nothing matched '{self.search_query}'."),
                        False,
                        False,
                        0,
                    )
                else:
                    sub = (
                        "Super+BackSpace returns to your previous window.\nSuper+Shift+BackSpace opens Last 5."
                        if self.active_tab == "all"
                        else f"No {self.active_tab} notifications right now."
                    )
                    self.list_box.pack_start(
                        self._build_empty_state("All caught up", sub),
                        False,
                        False,
                        0,
                    )
            else:
                for idx, item in enumerate(self._visible_items, start=1):
                    card = self._build_notif_card(idx, item)
                    self._card_widgets.append(card)
                    self.list_box.pack_start(card, False, False, 0)

        if self._card_widgets:
            self._selected_idx = min(self._selected_idx, len(self._card_widgets) - 1)
            self._update_selection(ensure_visible=False)
        else:
            self._selected_idx = 0

        self.list_box.show_all()

    def _wire_card_hover(self, evbox, idx: int) -> None:
        _set_pointer_cursor(self.Gdk, evbox)

        def _enter(_w, _e):
            evbox.get_style_context().add_class("hovered")
            self._selected_idx = idx
            self._update_selection(ensure_visible=False)
            return False

        def _leave(_w, _e):
            evbox.get_style_context().remove_class("hovered")
            return False

        evbox.connect("enter-notify-event", _enter)
        evbox.connect("leave-notify-event", _leave)

    def _build_notif_card(self, idx: int, item: Dict[str, Any]):
        Gtk = self.Gtk
        evbox = Gtk.EventBox()
        evbox.set_visible_window(True)
        evbox.get_style_context().add_class("an-card")
        if item.get("event_kind") == "attention":
            evbox.get_style_context().add_class("attention")

        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        row.set_margin_top(9)
        row.set_margin_bottom(9)
        row.set_margin_start(10)
        row.set_margin_end(10)
        evbox.add(row)

        # Left 44x44 agent logo tile (cached)
        pb = _load_pixbuf(self.GdkPixbuf, Gtk, str(item.get("image_path") or ""), 44)
        if pb is not None:
            img = Gtk.Image.new_from_pixbuf(pb)
            img.set_valign(Gtk.Align.START)
            row.pack_start(img, False, False, 0)

        col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        row.pack_start(col, True, True, 0)

        # Top row: app icon + app name + workspace pill + ×N count + keycap + time + dismiss
        top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=5)
        app_pb = _load_pixbuf(self.GdkPixbuf, Gtk, str(item.get("app_icon") or ""), 14)
        if app_pb is not None:
            top.pack_start(Gtk.Image.new_from_pixbuf(app_pb), False, False, 0)

        app_lbl = Gtk.Label(label=str(item.get("app_name") or "Agent"))
        app_lbl.set_ellipsize(self.Pango.EllipsizeMode.END)
        app_lbl.get_style_context().add_class("an-app")
        top.pack_start(app_lbl, False, False, 0)

        ws = str(item.get("workspace") or "")
        if ws:
            ws_lbl = Gtk.Label(label=ws)
            ws_lbl.get_style_context().add_class("an-ws")
            top.pack_start(ws_lbl, False, False, 0)

        count = int(item.get("count") or 1)
        if count > 1:
            dup_lbl = Gtk.Label(label=f"×{count}")
            dup_lbl.get_style_context().add_class("an-dup-pill")
            top.pack_start(dup_lbl, False, False, 0)

        top.pack_start(Gtk.Box(), True, True, 0)

        if idx <= 9:
            kc = Gtk.Label(label=str(idx))
            kc.get_style_context().add_class("an-keycap")
            top.pack_start(kc, False, False, 0)

        ts_lbl = Gtk.Label(label=_relative_time(float(item.get("ts") or time.time())))
        ts_lbl.get_style_context().add_class("an-time")
        top.pack_start(ts_lbl, False, False, 0)

        nid = int(item["id"])
        dismiss = Gtk.Button(label="×")
        dismiss.get_style_context().add_class("an-dismiss")
        dismiss.connect("clicked", lambda _w, i=nid: (self.on_dismiss_card(i), self.refresh()))
        top.pack_start(dismiss, False, False, 0)
        col.pack_start(top, False, False, 0)

        # Clean subject line (no redundant [Workspace] prefix)
        subj = str(item.get("subject") or "")
        if not subj:
            t_raw = str(item.get("title") or "")
            subj = t_raw.split(" · ", 1)[1].strip() if " · " in t_raw else t_raw.strip("[]")
        if subj and core._norm_cmp(subj) != core._norm_cmp(ws):
            tl = Gtk.Label(label=subj)
            tl.set_xalign(0.0)
            tl.set_ellipsize(self.Pango.EllipsizeMode.END)
            tl.get_style_context().add_class("an-subject")
            col.pack_start(tl, False, False, 0)

        # Optional meta row
        meta_str = str(item.get("meta") or "")
        if meta_str:
            ml = Gtk.Label(label=meta_str)
            ml.set_xalign(0.0)
            ml.set_ellipsize(self.Pango.EllipsizeMode.END)
            ml.get_style_context().add_class("an-meta")
            col.pack_start(ml, False, False, 0)

        # Status + detail
        status_txt, status_cls = _status_badge_text(str(item.get("status_kind") or "done"))
        detail_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        st_lbl = Gtk.Label(label=status_txt)
        st_lbl.set_valign(Gtk.Align.START)
        st_lbl.get_style_context().add_class(status_cls)
        detail_box.pack_start(st_lbl, False, False, 0)

        detail_str = str(item.get("detail") or "")
        if detail_str:
            dl = Gtk.Label(label=detail_str)
            dl.set_xalign(0.0)
            dl.set_line_wrap(True)
            dl.set_line_wrap_mode(self.Pango.WrapMode.WORD_CHAR)
            dl.set_lines(2)
            dl.set_ellipsize(self.Pango.EllipsizeMode.END)
            dl.get_style_context().add_class("an-detail")
            detail_box.pack_start(dl, True, True, 0)
        col.pack_start(detail_box, False, False, 0)

        self._wire_card_hover(evbox, idx - 1)

        def _on_press(_w, event, i=nid) -> bool:
            if event.button == 1:
                self.hide_bar()
                self.on_jump_card(i)
                return True
            if event.button == 2:
                self.on_dismiss_card(i)
                self.refresh()
                return True
            return False

        evbox.connect("button-press-event", _on_press)
        return evbox

    def _build_recent_card(self, idx: int, item: Dict[str, Any]):
        Gtk = self.Gtk
        evbox = Gtk.EventBox()
        evbox.set_visible_window(True)
        evbox.get_style_context().add_class("an-card")

        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        row.set_margin_top(8)
        row.set_margin_bottom(8)
        row.set_margin_start(10)
        row.set_margin_end(10)
        evbox.add(row)

        kc = Gtk.Label(label=str(idx))
        kc.get_style_context().add_class("an-keycap")
        row.pack_start(kc, False, False, 0)

        pb = _load_pixbuf(self.GdkPixbuf, Gtk, str(item.get("icon_hint") or ""), 24)
        if pb is not None:
            row.pack_start(Gtk.Image.new_from_pixbuf(pb), False, False, 0)

        col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        ws = Gtk.Label(label=str(item.get("workspace") or "Local"))
        ws.get_style_context().add_class("an-ws")
        top.pack_start(ws, False, False, 0)
        app = Gtk.Label(label=str(item.get("app") or "Window"))
        app.set_xalign(0.0)
        app.get_style_context().add_class("an-subject")
        top.pack_start(app, True, True, 0)
        col.pack_start(top, False, False, 0)

        tl = Gtk.Label(label=str(item.get("title") or ""))
        tl.set_xalign(0.0)
        tl.set_ellipsize(self.Pango.EllipsizeMode.END)
        tl.get_style_context().add_class("an-detail")
        col.pack_start(tl, False, False, 0)
        row.pack_start(col, True, True, 0)

        self._wire_card_hover(evbox, idx - 1)
        xid = int(item["xid"])

        def _on_press(_w, event, x=xid) -> bool:
            if event.button == 1:
                self.hide_bar()
                self.on_focus_xid(x)
                return True
            return False

        evbox.connect("button-press-event", _on_press)
        return evbox


class ToastManager:
    """Non-focus-stealing smooth corner toasts with progress bar and coalescing."""

    MAX_TOASTS = 3

    def __init__(
        self,
        Gtk,
        Gdk,
        GdkPixbuf,
        GLib,
        Pango,
        on_jump_card: Callable[[int], None],
        on_dismiss_inbox: Callable[[int], None],
    ) -> None:
        self.Gtk = Gtk
        self.Gdk = Gdk
        self.GdkPixbuf = GdkPixbuf
        self.GLib = GLib
        self.Pango = Pango
        self.on_jump_card = on_jump_card
        self.on_dismiss_inbox = on_dismiss_inbox
        self._active: List[Dict[str, Any]] = []
        install_css(Gtk, Gdk)

    def _find(self, nid: int) -> Optional[Dict[str, Any]]:
        for entry in self._active:
            if int(entry["nid"]) == int(nid):
                return entry
        return None

    def show_or_update_toast(self, item: Dict[str, Any]) -> None:
        nid = int(item["id"])
        existing = self._find(nid)
        if existing is not None:
            self._update_entry(existing, item)
            return
        self._create_toast(item)

    def show_toast(self, item: Dict[str, Any]) -> None:
        self.show_or_update_toast(item)

    def _update_entry(self, entry: Dict[str, Any], item: Dict[str, Any]) -> None:
        is_attn = item.get("event_kind") == "attention"
        entry["duration_ms"] = 9000 if is_attn else 5000
        entry["remaining_ms"] = entry["duration_ms"]
        entry["is_attn"] = is_attn
        sctx = entry["surface"].get_style_context()
        if is_attn:
            sctx.add_class("attention")
        else:
            sctx.remove_class("attention")
        pb = _load_pixbuf(self.GdkPixbuf, self.Gtk, str(item.get("image_path") or ""), 40)
        if pb is not None:
            entry["agent_img"].set_from_pixbuf(pb)
        subj = str(item.get("subject") or item.get("title") or "")
        entry["title_lbl"].set_label(subj)
        status_txt, status_cls = _status_badge_text(str(item.get("status_kind") or "done"))
        entry["status_lbl"].set_label(status_txt)
        st_ctx = entry["status_lbl"].get_style_context()
        st_ctx.remove_class("an-status-done")
        st_ctx.remove_class("an-status-attn")
        st_ctx.add_class(status_cls)
        entry["detail_lbl"].set_label(str(item.get("detail") or ""))
        count = int(item.get("count") or 1)
        if count > 1:
            entry["dup_lbl"].set_label(f"×{count}")
            entry["dup_lbl"].show()
        else:
            entry["dup_lbl"].hide()
        entry["prog"].queue_draw()

    def _create_toast(self, item: Dict[str, Any]) -> None:
        Gtk = self.Gtk
        nid = int(item["id"])
        is_attn = item.get("event_kind") == "attention"
        duration_ms = 9000 if is_attn else 5000

        while len(self._active) >= self.MAX_TOASTS:
            self.dismiss(int(self._active[0]["nid"]), animate=False)

        win = Gtk.Window(type=Gtk.WindowType.TOPLEVEL)
        win.set_title("Agent Notification")
        win.set_wmclass("agent-notify-toast", "AgentNotifyToast")
        win.set_decorated(False)
        win.set_accept_focus(False)
        win.set_focus_on_map(False)
        win.set_keep_above(True)
        win.set_skip_taskbar_hint(True)
        win.set_skip_pager_hint(True)
        win.set_type_hint(self.Gdk.WindowTypeHint.NOTIFICATION)
        _setup_transparent_window(win)

        shadow_wrap = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        shadow_wrap.set_margin_top(6)
        shadow_wrap.set_margin_bottom(12)
        shadow_wrap.set_margin_start(14)
        shadow_wrap.set_margin_end(10)
        win.add(shadow_wrap)

        surface = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        surface.get_style_context().add_class("an-toast-surface")
        if is_attn:
            surface.get_style_context().add_class("attention")
        surface.set_size_request(368, -1)
        shadow_wrap.pack_start(surface, True, True, 0)

        evbox = Gtk.EventBox()
        evbox.set_visible_window(False)
        _set_pointer_cursor(self.Gdk, evbox)
        surface.pack_start(evbox, True, True, 0)

        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        row.set_margin_top(9)
        row.set_margin_bottom(8)
        row.set_margin_start(10)
        row.set_margin_end(10)
        evbox.add(row)

        agent_img = Gtk.Image()
        pb = _load_pixbuf(self.GdkPixbuf, Gtk, str(item.get("image_path") or ""), 40)
        if pb is not None:
            agent_img.set_from_pixbuf(pb)
        row.pack_start(agent_img, False, False, 0)

        col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        row.pack_start(col, True, True, 0)

        top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=5)
        app_pb = _load_pixbuf(self.GdkPixbuf, Gtk, str(item.get("app_icon") or ""), 13)
        if app_pb is not None:
            top.pack_start(Gtk.Image.new_from_pixbuf(app_pb), False, False, 0)
        app_lbl = Gtk.Label(label=str(item.get("app_name") or "Agent"))
        app_lbl.get_style_context().add_class("an-app")
        top.pack_start(app_lbl, False, False, 0)

        ws = str(item.get("workspace") or "")
        if ws:
            ws_lbl = Gtk.Label(label=ws)
            ws_lbl.get_style_context().add_class("an-ws")
            top.pack_start(ws_lbl, False, False, 0)

        dup_lbl = Gtk.Label(label=f"×{int(item.get('count') or 1)}")
        dup_lbl.get_style_context().add_class("an-dup-pill")
        dup_lbl.set_no_show_all(True)
        if int(item.get("count") or 1) > 1:
            dup_lbl.show()
        top.pack_start(dup_lbl, False, False, 0)

        top.pack_start(Gtk.Box(), True, True, 0)

        close_btn = Gtk.Button(label="×")
        close_btn.set_tooltip_text("Hide toast (stays in Agent Bar)")
        close_btn.get_style_context().add_class("an-dismiss")
        close_btn.connect("clicked", lambda _w, i=nid: self.dismiss(i))
        top.pack_start(close_btn, False, False, 0)
        col.pack_start(top, False, False, 0)

        subj = str(item.get("subject") or "")
        if not subj:
            t_raw = str(item.get("title") or "")
            subj = t_raw.split(" · ", 1)[1].strip() if " · " in t_raw else t_raw.strip("[]")
        title_lbl = Gtk.Label(label=subj or ws or "Notification")
        title_lbl.set_xalign(0.0)
        title_lbl.set_ellipsize(self.Pango.EllipsizeMode.END)
        title_lbl.set_max_width_chars(36)
        title_lbl.get_style_context().add_class("an-subject")
        col.pack_start(title_lbl, False, False, 0)

        status_txt, status_cls = _status_badge_text(str(item.get("status_kind") or "done"))
        detail_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=5)
        status_lbl = Gtk.Label(label=status_txt)
        status_lbl.get_style_context().add_class(status_cls)
        detail_box.pack_start(status_lbl, False, False, 0)

        detail_lbl = Gtk.Label(label=str(item.get("detail") or ""))
        detail_lbl.set_xalign(0.0)
        detail_lbl.set_ellipsize(self.Pango.EllipsizeMode.END)
        detail_lbl.set_max_width_chars(28)
        detail_lbl.get_style_context().add_class("an-detail")
        detail_box.pack_start(detail_lbl, True, True, 0)
        col.pack_start(detail_box, False, False, 0)

        # Thin 2px countdown bar along bottom of toast
        prog = Gtk.DrawingArea()
        prog.set_size_request(-1, 3)
        prog.set_margin_start(12)
        prog.set_margin_end(12)
        prog.set_margin_bottom(3)
        surface.pack_start(prog, False, False, 0)

        entry: Dict[str, Any] = {
            "nid": nid,
            "win": win,
            "surface": surface,
            "agent_img": agent_img,
            "title_lbl": title_lbl,
            "status_lbl": status_lbl,
            "detail_lbl": detail_lbl,
            "dup_lbl": dup_lbl,
            "prog": prog,
            "anim": _WindowAnim(self.GLib, win),
            "duration_ms": duration_ms,
            "remaining_ms": duration_ms,
            "is_attn": is_attn,
            "hovered": False,
            "closing": False,
            "tick_id": None,
            "pos": (0, 0),
        }

        def _draw_prog(_w, ctx) -> bool:
            alloc = prog.get_allocation()
            w = max(1, alloc.width)
            h = max(1, alloc.height)
            frac = max(0.0, min(1.0, entry["remaining_ms"] / max(1, entry["duration_ms"])))
            # Track
            ctx.set_source_rgba(1.0, 1.0, 1.0, 0.06)
            ctx.rectangle(0, 0, w, h)
            ctx.fill()
            # Fill
            if entry["is_attn"]:
                ctx.set_source_rgba(0.961, 0.620, 0.043, 0.90)  # amber
            else:
                ctx.set_source_rgba(0.133, 0.773, 0.369, 0.85)  # emerald
            ctx.rectangle(0, 0, w * frac, h)
            ctx.fill()
            return False

        prog.connect("draw", _draw_prog)

        def _tick() -> bool:
            if entry["closing"]:
                entry["tick_id"] = None
                return False
            if entry["hovered"]:
                return True
            entry["remaining_ms"] -= 60
            if entry["remaining_ms"] <= 0:
                entry["tick_id"] = None
                self.dismiss(nid)
                return False
            prog.queue_draw()
            return True

        def _on_click(_w, event, i=nid) -> bool:
            if event.button == 1:
                self.dismiss(i)
                self.on_jump_card(i)
                return True
            if event.button == 2:
                self.dismiss(i)
                self.on_dismiss_inbox(i)
                return True
            if event.button == 3:
                # Right-click hides toast only, keeping card in Agent Bar.
                self.dismiss(i)
                return True
            return False

        def _on_enter(_w, _e) -> bool:
            entry["hovered"] = True
            return False

        def _on_leave(_w, _e) -> bool:
            entry["hovered"] = False
            return False

        evbox.connect("button-press-event", _on_click)
        win.connect("enter-notify-event", _on_enter)
        win.connect("leave-notify-event", _on_leave)

        self._active.append(entry)
        win.set_opacity(0.0)
        win.show_all()

        # Position cleanly and slide in from right
        mx, my, mw, _mh = _primary_workarea(self.Gdk)
        alloc = win.get_preferred_size()[1]
        ww = max(368, int(alloc.width))
        tx = mx + mw - ww
        ty = my + 6
        entry["pos"] = (tx + 24, ty)
        win.move(tx + 24, ty)
        self._restack(animate_new_nid=nid)
        entry["tick_id"] = self.GLib.timeout_add(60, _tick)

    def _restack(self, animate_new_nid: Optional[int] = None) -> None:
        mx, my, mw, _mh = _primary_workarea(self.Gdk)
        y = my + 6
        for entry in reversed(self._active):
            if entry["closing"]:
                continue
            w = entry["win"]
            alloc = w.get_preferred_size()[1]
            ww = max(368, int(alloc.width))
            wh = max(72, int(alloc.height))
            tx = mx + mw - ww
            ty = y
            if entry["nid"] == animate_new_nid:
                entry["anim"].run((tx + 24, ty), (tx, ty), 0.0, 1.0, duration_ms=160)
            else:
                cx, cy = entry["pos"]
                if (cx, cy) != (tx, ty):
                    entry["anim"].run((cx, cy), (tx, ty), w.get_opacity(), 1.0, duration_ms=140)
            entry["pos"] = (tx, ty)
            y += wh - 6

    def dismiss(self, nid: int, animate: bool = True) -> None:
        entry = self._find(nid)
        if not entry or entry["closing"]:
            return
        entry["closing"] = True
        if entry["tick_id"] is not None:
            try:
                self.GLib.source_remove(entry["tick_id"])
            except Exception:
                pass
            entry["tick_id"] = None

        def _destroy() -> None:
            self._active = [e for e in self._active if int(e["nid"]) != int(nid)]
            try:
                entry["win"].destroy()
            except Exception:
                pass
            self._restack()

        if animate:
            cx, cy = entry["pos"]
            entry["anim"].run((cx, cy), (cx + 24, cy), entry["win"].get_opacity(), 0.0, duration_ms=115, on_done=_destroy)
        else:
            entry["anim"].cancel()
            _destroy()

    def dismiss_all(self) -> None:
        for nid in [int(e["nid"]) for e in list(self._active)]:
            self.dismiss(nid, animate=False)


class RecentWindowPicker:
    """Smooth in-daemon floating GTK3 Last-5 window/workspace picker."""

    def __init__(
        self,
        Gtk,
        Gdk,
        GdkPixbuf,
        GLib,
        Pango,
        get_history: Callable[[int], List[Dict[str, Any]]],
        on_focus_xid: Callable[[int], None],
    ) -> None:
        self.Gtk = Gtk
        self.Gdk = Gdk
        self.GdkPixbuf = GdkPixbuf
        self.GLib = GLib
        self.Pango = Pango
        self.get_history = get_history
        self.on_focus_xid = on_focus_xid

        self.win = Gtk.Window(type=Gtk.WindowType.TOPLEVEL)
        self.win.set_title("Recent Windows & Workspaces")
        self.win.set_wmclass("agent-notify-back", "AgentNotifyBack")
        self.win.set_decorated(False)
        self.win.set_keep_above(True)
        self.win.set_skip_taskbar_hint(True)
        self.win.set_skip_pager_hint(True)
        self.win.set_default_size(560, -1)
        _setup_transparent_window(self.win)
        install_css(Gtk, Gdk)
        self.anim = _WindowAnim(GLib, self.win)

        shadow_wrap = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        shadow_wrap.set_margin_top(14)
        shadow_wrap.set_margin_bottom(_SHADOW_PAD)
        shadow_wrap.set_margin_start(_SHADOW_PAD)
        shadow_wrap.set_margin_end(_SHADOW_PAD)
        self.win.add(shadow_wrap)

        surface = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        surface.get_style_context().add_class("an-surface")
        shadow_wrap.pack_start(surface, True, True, 0)

        self.outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.outer.set_margin_top(14)
        self.outer.set_margin_bottom(14)
        self.outer.set_margin_start(16)
        self.outer.set_margin_end(16)
        surface.pack_start(self.outer, True, True, 0)

        hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        tl = Gtk.Label(label="Recent Windows & Workspaces")
        tl.set_xalign(0.0)
        tl.get_style_context().add_class("an-heading")
        hdr.pack_start(tl, True, True, 0)
        hl = Gtk.Label(label="1-5 · ↑↓ Enter · Esc")
        hl.get_style_context().add_class("an-hint")
        hdr.pack_end(hl, False, False, 0)
        self.outer.pack_start(hdr, False, False, 0)

        self.content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        self.outer.pack_start(self.content, True, True, 0)

        self.lb = None
        self._items: List[Dict[str, Any]] = []
        self._ignore_focus_out_until = 0.0

        self.win.connect("delete-event", lambda _w, _e: (self.hide(), True)[1])
        self.win.connect("focus-out-event", self._on_focus_out)
        self.win.connect("key-press-event", self._on_key_press)

    def _on_focus_out(self, _w, _e) -> bool:
        if time.monotonic() < self._ignore_focus_out_until:
            return False
        self.hide()
        return False

    def hide(self) -> None:
        self.anim.cancel()
        self.win.hide()
        self.win.set_opacity(1.0)

    def toggle(self) -> bool:
        if self.win.get_visible():
            self.hide()
            return False
        self.show()
        return True

    def show(self) -> None:
        Gtk = self.Gtk
        for c in list(self.content.get_children()):
            self.content.remove(c)
        self._items = self.get_history(5)
        self.lb = None

        if not self._items:
            empty = Gtk.Label(label="No previous windows recorded yet.")
            empty.get_style_context().add_class("an-empty-sub")
            empty.set_margin_top(16)
            empty.set_margin_bottom(16)
            self.content.pack_start(empty, False, False, 0)
        else:
            lb = Gtk.ListBox()
            lb.set_selection_mode(Gtk.SelectionMode.SINGLE)
            lb.set_activate_on_single_click(True)
            lb.get_style_context().add_class("an-lb")
            _set_pointer_cursor(self.Gdk, lb)
            for idx, item in enumerate(self._items, start=1):
                row = Gtk.ListBoxRow()
                row.get_style_context().add_class("an-pick-row")
                row._item = item  # type: ignore[attr-defined]

                hbox = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
                kc = Gtk.Label(label=str(idx))
                kc.get_style_context().add_class("an-keycap")
                hbox.pack_start(kc, False, False, 0)

                pb = _load_pixbuf(self.GdkPixbuf, Gtk, str(item.get("icon_hint") or ""), 24)
                if pb is not None:
                    hbox.pack_start(Gtk.Image.new_from_pixbuf(pb), False, False, 0)

                vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
                top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
                ws = Gtk.Label(label=str(item.get("workspace") or "Local"))
                ws.get_style_context().add_class("an-ws")
                top.pack_start(ws, False, False, 0)
                app = Gtk.Label(label=str(item.get("app") or "Window"))
                app.set_xalign(0.0)
                app.get_style_context().add_class("an-subject")
                top.pack_start(app, False, False, 0)
                vbox.pack_start(top, False, False, 0)

                wt = Gtk.Label(label=str(item.get("title") or ""))
                wt.set_xalign(0.0)
                wt.set_ellipsize(self.Pango.EllipsizeMode.END)
                wt.set_max_width_chars(56)
                wt.get_style_context().add_class("an-detail")
                vbox.pack_start(wt, False, False, 0)
                hbox.pack_start(vbox, True, True, 0)
                row.add(hbox)
                lb.add(row)

            def _on_act(_lb, row) -> None:
                if row is not None and hasattr(row, "_item"):
                    xid = int(row._item["xid"])
                    self.hide()
                    self.on_focus_xid(xid)

            lb.connect("row-activated", _on_act)
            first = lb.get_row_at_index(0)
            if first:
                lb.select_row(first)
            self.lb = lb
            self.content.pack_start(lb, True, True, 0)

        self._ignore_focus_out_until = time.monotonic() + 0.25
        self.win.show_all()
        mx, my, mw, mh = _primary_workarea(self.Gdk)
        alloc = self.win.get_preferred_size()[1]
        pw = max(560, int(alloc.width))
        ph = max(120, int(alloc.height))
        tx = mx + (mw - pw) // 2
        ty = my + max(40, (mh - ph) // 3)
        self.win.set_opacity(0.0)
        self.win.move(tx, ty - 8)
        self.win.present()
        self.anim.run((tx, ty - 8), (tx, ty), 0.0, 1.0, duration_ms=115)

    def _on_key_press(self, _w, event) -> bool:
        kv = event.keyval
        if kv == self.Gdk.KEY_Escape:
            self.hide()
            return True
        if not self.lb:
            return False
        if kv in (self.Gdk.KEY_Return, self.Gdk.KEY_KP_Enter):
            sel = self.lb.get_selected_row()
            if sel is not None and hasattr(sel, "_item"):
                xid = int(sel._item["xid"])
                self.hide()
                self.on_focus_xid(xid)
            return True
        if kv in (self.Gdk.KEY_Down, self.Gdk.KEY_j):
            sel = self.lb.get_selected_row()
            idx = sel.get_index() + 1 if sel else 0
            nxt = self.lb.get_row_at_index(idx)
            if nxt:
                self.lb.select_row(nxt)
            return True
        if kv in (self.Gdk.KEY_Up, self.Gdk.KEY_k):
            sel = self.lb.get_selected_row()
            idx = sel.get_index() - 1 if sel else 0
            prv = self.lb.get_row_at_index(max(0, idx))
            if prv:
                self.lb.select_row(prv)
            return True
        if self.Gdk.KEY_1 <= kv <= self.Gdk.KEY_5:
            idx = kv - self.Gdk.KEY_1
            target_row = self.lb.get_row_at_index(idx)
            if target_row is not None and hasattr(target_row, "_item"):
                xid = int(target_row._item["xid"])
                self.hide()
                self.on_focus_xid(xid)
                return True
        return False


class BackStepHud:
    """Brief non-focus-stealing pill showing current step when tapping Super+BackSpace."""

    def __init__(self, Gtk, Gdk, GdkPixbuf, GLib, Pango) -> None:
        self.Gtk = Gtk
        self.Gdk = Gdk
        self.GdkPixbuf = GdkPixbuf
        self.GLib = GLib
        self.Pango = Pango
        self._hide_tid: Optional[int] = None

        self.win = Gtk.Window(type=Gtk.WindowType.TOPLEVEL)
        self.win.set_title("Back Step")
        self.win.set_wmclass("agent-notify-toast", "AgentNotifyToast")
        self.win.set_decorated(False)
        self.win.set_accept_focus(False)
        self.win.set_focus_on_map(False)
        self.win.set_keep_above(True)
        self.win.set_skip_taskbar_hint(True)
        self.win.set_skip_pager_hint(True)
        self.win.set_type_hint(Gdk.WindowTypeHint.NOTIFICATION)
        _setup_transparent_window(self.win)
        self.anim = _WindowAnim(GLib, self.win)

        wrap = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        wrap.set_margin_top(10)
        wrap.set_margin_bottom(14)
        wrap.set_margin_start(14)
        wrap.set_margin_end(14)
        self.win.add(wrap)

        surf = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        surf.get_style_context().add_class("an-hud-surface")
        wrap.pack_start(surf, False, False, 0)

        self.step_lbl = Gtk.Label(label="↩ 1/5")
        self.step_lbl.get_style_context().add_class("an-hud-step")
        surf.pack_start(self.step_lbl, False, False, 0)

        self.ws_lbl = Gtk.Label(label="")
        self.ws_lbl.get_style_context().add_class("an-ws")
        surf.pack_start(self.ws_lbl, False, False, 0)

        self.text_lbl = Gtk.Label(label="")
        self.text_lbl.set_ellipsize(Pango.EllipsizeMode.END)
        self.text_lbl.set_max_width_chars(38)
        self.text_lbl.get_style_context().add_class("an-hud-text")
        surf.pack_start(self.text_lbl, False, False, 0)

    def show_step(self, step: int, total: int, snap: Dict[str, Any]) -> None:
        if self._hide_tid is not None:
            try:
                self.GLib.source_remove(self._hide_tid)
            except Exception:
                pass
            self._hide_tid = None
        self.anim.cancel()

        self.step_lbl.set_label(f"↩ {step}/{total}")
        self.ws_lbl.set_label(str(snap.get("workspace") or "Local"))
        app = str(snap.get("app") or "Window")
        title = str(snap.get("title") or "").strip()
        self.text_lbl.set_label(f"{app} · {title}" if title else app)

        self.win.show_all()
        mx, my, mw, mh = _primary_workarea(self.Gdk)
        alloc = self.win.get_preferred_size()[1]
        tx = mx + (mw - int(alloc.width)) // 2
        ty = my + mh - int(alloc.height) - 24
        self.win.move(tx, ty)
        self.win.set_opacity(1.0)

        def _fade_out() -> bool:
            self._hide_tid = None
            self.anim.run(
                (tx, ty),
                (tx, ty + 6),
                1.0,
                0.0,
                duration_ms=140,
                on_done=lambda: (self.win.hide(), self.win.set_opacity(1.0)),
            )
            return False

        self._hide_tid = self.GLib.timeout_add(900, _fade_out)

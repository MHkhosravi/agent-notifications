#!/usr/bin/python3
"""Render crisp PNG agent badge tiles and host-app header icons for notifications."""

from __future__ import annotations

import glob
import math
import os
import sys

import cairo
import gi

gi.require_version("Rsvg", "2.0")
from gi.repository import Rsvg
from PIL import Image, ImageDraw, ImageOps

_REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
_LOCAL_SVG_DIR = os.path.join(_REPO_ROOT, "assets", "icons")
AGENT_ICONS_DIR = os.environ.get("AGENT_NOTIFY_SVG_DIR") or _LOCAL_SVG_DIR
OUT_DIR = os.path.expanduser("~/.local/share/agent-notifications/icons")
APPS_OUT_DIR = os.path.join(OUT_DIR, "apps")

AGENT_STYLES = {
    "claude": {
        "svg": os.path.join(AGENT_ICONS_DIR, "claude.svg"),
        "fill": (36, 28, 25, 255),          # #241C19
        "border_complete": (217, 119, 87, 140),  # #D97757 55%
        "border_attention": (245, 158, 11, 230), # #F59E0B 90%
        "logo_scale": 0.62,
    },
    "codex": {
        "svg": os.path.join(AGENT_ICONS_DIR, "codex.svg"),
        "fill": (24, 27, 44, 255),          # #181B2C
        "border_complete": (122, 157, 255, 140), # #7A9DFF 55%
        "border_attention": (245, 158, 11, 230),
        "logo_scale": 0.64,
    },
    "agy": {
        "svg": os.path.join(AGENT_ICONS_DIR, "agy.svg"),
        "fill": (25, 29, 36, 255),          # #191D24
        "border_complete": (96, 165, 250, 140),  # #60A5FA 55%
        "border_attention": (245, 158, 11, 230),
        "logo_scale": 0.62,
    },
    "copilot": {
        "svg": os.path.join(AGENT_ICONS_DIR, "copilot.svg"),
        "fill": (30, 32, 40, 255),
        "border_complete": (148, 163, 184, 130),
        "border_attention": (245, 158, 11, 230),
        "logo_scale": 0.62,
    },
    "kiro": {
        "svg": os.path.join(AGENT_ICONS_DIR, "kiro.svg"),
        "fill": (30, 32, 40, 255),
        "border_complete": (148, 163, 184, 130),
        "border_attention": (245, 158, 11, 230),
        "logo_scale": 0.62,
    },
    "vibe": {
        "svg": os.path.join(AGENT_ICONS_DIR, "vibe.svg"),
        "fill": (30, 32, 40, 255),
        "border_complete": (148, 163, 184, 130),
        "border_attention": (245, 158, 11, 230),
        "logo_scale": 0.62,
    },
}


def _first_existing(candidates) -> str:
    for path in candidates:
        if path and os.path.isfile(path):
            return path
    return ""


def _read_desktop_icon(desktop_path: str) -> str:
    if not os.path.isfile(desktop_path):
        return ""
    try:
        with open(desktop_path, "r", encoding="utf-8", errors="ignore") as f:
            for line in f:
                if line.startswith("Icon="):
                    val = line.split("=", 1)[1].strip()
                    if val and os.path.isfile(val):
                        return val
    except OSError:
        return ""
    return ""


def _discover_opencode_icon() -> str:
    matches = glob.glob(os.path.expanduser("~/.local/opt/opencode*/usr/share/icons/hicolor/*/apps/opencode.png"))
    preferred_sizes = ("256x256", "512x512", "128x128")
    for sz in preferred_sizes:
        for path in sorted(matches):
            if f"/{sz}/" in path and os.path.isfile(path):
                return path
    if matches:
        return sorted(matches)[0]
    return _first_existing((
        "/usr/share/icons/hicolor/256x256/apps/opencode.png",
        "/usr/share/icons/hicolor/128x128/apps/opencode.png",
        "/usr/share/pixmaps/opencode.png",
    ))


def _discover_agent_deck_icon() -> str:
    env_icon = os.environ.get("AGENT_DECK_ICON", "").strip()
    if env_icon and os.path.isfile(env_icon):
        return env_icon
    desktop_icon = _read_desktop_icon(os.path.expanduser("~/.local/share/applications/agent-deck.desktop"))
    if desktop_icon:
        return desktop_icon
    return _first_existing((
        "/usr/share/pixmaps/agent-deck.svg",
        "/usr/share/pixmaps/agent-deck.png",
    ))


def _discover_host_app_icons() -> dict[str, str]:
    icons = {
        "vscode": _first_existing((
            "/usr/share/pixmaps/vscode.png",
            "/usr/share/icons/hicolor/256x256/apps/code.png",
        )),
        "terminator": _first_existing((
            "/usr/share/icons/hicolor/scalable/apps/terminator.svg",
            "/usr/share/pixmaps/terminator.png",
        )),
        "claude-desktop": _first_existing((
            "/usr/share/icons/hicolor/256x256/apps/claude-desktop.png",
            "/usr/share/pixmaps/claude-desktop.png",
        )),
        "codex-desktop": _first_existing((
            "/usr/share/icons/hicolor/256x256/apps/codex-desktop.png",
            "/usr/share/pixmaps/codex-desktop.png",
        )),
        "cursor": _first_existing((
            "/usr/share/pixmaps/co.anysphere.cursor.png",
            "/usr/share/icons/hicolor/256x256/apps/cursor.png",
        )),
        "opencode": _discover_opencode_icon(),
        "agent-deck": _discover_agent_deck_icon(),
        "terminal": _first_existing((
            "/usr/share/icons/Yaru/256x256/apps/utilities-terminal.png",
            "/usr/share/icons/Adwaita/scalable/apps/utilities-terminal-symbolic.svg",
            "/usr/share/icons/hicolor/scalable/apps/utilities-terminal.svg",
        )),
        "ssh": _first_existing((
            "/usr/share/icons/Yaru/256x256/places/network-server.png",
            "/usr/share/icons/Adwaita/scalable/places/network-server.svg",
            "/usr/share/icons/hicolor/scalable/places/network-server.svg",
        )),
    }
    return {slug: path for slug, path in icons.items() if path}


HOST_APP_ICONS = _discover_host_app_icons()


def render_svg_to_pil(svg_path: str, size: int) -> Image.Image:
    """Render an SVG via librsvg + cairo and un-premultiply BGRA -> RGBA accurately."""
    handle = Rsvg.Handle.new_from_file(svg_path)
    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, size, size)
    ctx = cairo.Context(surface)
    viewport = Rsvg.Rectangle()
    viewport.x = 0.0
    viewport.y = 0.0
    viewport.width = float(size)
    viewport.height = float(size)
    handle.render_document(ctx, viewport)
    surface.flush()

    raw = bytes(surface.get_data())
    # Cairo ARGB32 on little-endian is BGRA premultiplied.
    out = bytearray(size * size * 4)
    for i in range(0, len(raw), 4):
        b = raw[i]
        g = raw[i + 1]
        r = raw[i + 2]
        a = raw[i + 3]
        if a == 0:
            continue
        if a == 255:
            out[i] = r
            out[i + 1] = g
            out[i + 2] = b
            out[i + 3] = 255
        else:
            out[i] = min(255, (r * 255 + a // 2) // a)
            out[i + 1] = min(255, (g * 255 + a // 2) // a)
            out[i + 2] = min(255, (b * 255 + a // 2) // a)
            out[i + 3] = a
    return Image.frombytes("RGBA", (size, size), bytes(out))


def load_icon_to_pil(path: str, size: int) -> Image.Image:
    if path.lower().endswith(".svg"):
        return render_svg_to_pil(path, size)
    img = Image.open(path).convert("RGBA")
    return ImageOps.contain(img, (size, size), Image.Resampling.LANCZOS)


def draw_generic_logo(size: int) -> Image.Image:
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    cx = cy = size / 2
    r = size * 0.36
    # Clean 4-point spark
    pts = []
    for i in range(8):
        ang = i * (math.pi / 4) - math.pi / 2
        rad = r if i % 2 == 0 else r * 0.34
        pts.append((cx + rad * math.cos(ang), cy + rad * math.sin(ang)))
    d.polygon(pts, fill=(148, 163, 184, 255))
    return img


def render_agent_badge(logo: Image.Image, fill, border, state: str, logo_scale: float = 0.62) -> Image.Image:
    """Render a 256x256 oversampled squircle tile with status badge, downsample to 128x128."""
    S = 256  # 2x oversample
    card = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    draw = ImageDraw.Draw(card)

    inset = 12
    radius = 52
    draw.rounded_rectangle(
        [inset, inset, S - inset, S - inset],
        radius=radius,
        fill=fill,
        outline=border,
        width=4,
    )

    # Center logo inside squircle
    target_dim = round(S * logo_scale)
    resized = ImageOps.contain(logo, (target_dim, target_dim), Image.Resampling.LANCZOS)
    lx = (S - resized.width) // 2
    ly = (S - resized.height) // 2
    card.alpha_composite(resized, (lx, ly))

    # Status badge bottom-right with cutout ring matching card fill
    bcx, bcy = 206, 206
    outer_r = 44  # cutout ring
    inner_r = 36  # colored circle

    draw.ellipse(
        [bcx - outer_r, bcy - outer_r, bcx + outer_r, bcy + outer_r],
        fill=fill,
    )

    if state == "attention":
        badge_fill = (245, 158, 11, 255)  # amber #F59E0B
        draw.ellipse(
            [bcx - inner_r, bcy - inner_r, bcx + inner_r, bcy + inner_r],
            fill=badge_fill,
        )
        fg = (17, 24, 39, 255)  # dark navy #111827
        # Exclamation bar
        draw.rounded_rectangle([bcx - 5, bcy - 20, bcx + 5, bcy + 6], radius=4, fill=fg)
        # Dot
        draw.ellipse([bcx - 5, bcy + 12, bcx + 5, bcy + 22], fill=fg)
    else:
        badge_fill = (34, 197, 94, 255)  # emerald #22C55E
        draw.ellipse(
            [bcx - inner_r, bcy - inner_r, bcx + inner_r, bcy + inner_r],
            fill=badge_fill,
        )
        fg = (255, 255, 255, 255)
        # Crisp white checkmark
        pts = [(bcx - 16, bcy + 1), (bcx - 4, bcy + 13), (bcx + 17, bcy - 12)]
        draw.line(pts, fill=fg, width=9, joint="curve")
        # Round endcaps
        for px, py in (pts[0], pts[-1]):
            draw.ellipse([px - 4.5, py - 4.5, px + 4.5, py + 4.5], fill=fg)

    return card.resize((128, 128), Image.Resampling.LANCZOS)


def render_tray_back_icon(state: str = "idle") -> Image.Image:
    """Render a razor-sharp 64x64 return-arrow icon using Cairo vector strokes.

    state: "idle" (no dot), "done" (emerald dot), or "attention" (amber dot).
    """
    S = 256
    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, S, S)
    ctx = cairo.Context(surface)
    ctx.set_line_cap(cairo.LINE_CAP_ROUND)
    ctx.set_line_join(cairo.LINE_JOIN_ROUND)

    # Smooth U-return path going left with arrowhead
    ctx.set_source_rgba(0.95, 0.96, 0.97, 0.96)
    ctx.set_line_width(22)
    ctx.move_to(96, 186)
    ctx.line_to(156, 186)
    ctx.arc_negative(156, 140, 46, math.pi / 2, -math.pi / 2)
    ctx.line_to(64, 94)
    ctx.stroke()

    # Crisp chevron arrowhead
    ctx.move_to(102, 54)
    ctx.line_to(56, 94)
    ctx.line_to(102, 134)
    ctx.stroke()

    if state in ("done", "attention"):
        dcx, dcy = 204, 52
        ctx.set_operator(cairo.OPERATOR_CLEAR)
        ctx.arc(dcx, dcy, 38, 0, 2 * math.pi)
        ctx.fill()
        ctx.set_operator(cairo.OPERATOR_OVER)
        if state == "attention":
            ctx.set_source_rgba(0.961, 0.620, 0.043, 1.0)  # #F59E0B amber
        else:
            ctx.set_source_rgba(0.133, 0.773, 0.369, 1.0)  # #22C55E emerald
        ctx.arc(dcx, dcy, 29, 0, 2 * math.pi)
        ctx.fill()

    surface.flush()
    raw = bytes(surface.get_data())
    out = bytearray(S * S * 4)
    for i in range(0, len(raw), 4):
        b, g, r, a = raw[i], raw[i + 1], raw[i + 2], raw[i + 3]
        if a == 0:
            continue
        if a == 255:
            out[i], out[i + 1], out[i + 2], out[i + 3] = r, g, b, 255
        else:
            out[i] = min(255, (r * 255 + a // 2) // a)
            out[i + 1] = min(255, (g * 255 + a // 2) // a)
            out[i + 2] = min(255, (b * 255 + a // 2) // a)
            out[i + 3] = a
    return Image.frombytes("RGBA", (S, S), bytes(out)).resize((64, 64), Image.Resampling.LANCZOS)


def main() -> int:
    os.makedirs(OUT_DIR, mode=0o700, exist_ok=True)
    os.makedirs(APPS_OUT_DIR, mode=0o700, exist_ok=True)

    rendered = 0
    for key, cfg in AGENT_STYLES.items():
        svg_path = cfg["svg"]
        if not os.path.isfile(svg_path):
            print(f"SKIP agent {key}: missing {svg_path}", file=sys.stderr)
            continue
        logo_big = render_svg_to_pil(svg_path, 256)
        for state in ("complete", "attention"):
            border = cfg["border_attention"] if state == "attention" else cfg["border_complete"]
            badge = render_agent_badge(
                logo_big, cfg["fill"], border, state, logo_scale=cfg["logo_scale"]
            )
            out_path = os.path.join(OUT_DIR, f"agent-{key}-{state}.png")
            badge.save(out_path, "PNG")
            os.chmod(out_path, 0o600)
            rendered += 1

        # Transparent 64x64 header icon fallback
        hdr = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
        logo_hdr = render_svg_to_pil(svg_path, 56)
        hdr.alpha_composite(logo_hdr, (4, 4))
        hdr_path = os.path.join(OUT_DIR, f"agent-{key}-header.png")
        hdr.save(hdr_path, "PNG")
        os.chmod(hdr_path, 0o600)
        rendered += 1

    # Generic fallback
    gen_logo = draw_generic_logo(256)
    for state in ("complete", "attention"):
        border = (245, 158, 11, 230) if state == "attention" else (148, 163, 184, 130)
        badge = render_agent_badge(gen_logo, (30, 32, 40, 255), border, state)
        out_path = os.path.join(OUT_DIR, f"agent-generic-{state}.png")
        badge.save(out_path, "PNG")
        os.chmod(out_path, 0o600)
        rendered += 1
    gen_hdr = draw_generic_logo(64)
    gen_hdr_path = os.path.join(OUT_DIR, "agent-generic-header.png")
    gen_hdr.save(gen_hdr_path, "PNG")
    os.chmod(gen_hdr_path, 0o600)
    rendered += 1

    # Host app header icons (64x64)
    for slug, src_path in HOST_APP_ICONS.items():
        if not os.path.isfile(src_path):
            print(f"SKIP app {slug}: missing {src_path}", file=sys.stderr)
            continue
        try:
            loaded = load_icon_to_pil(src_path, 58)
            canvas = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
            cx = (64 - loaded.width) // 2
            cy = (64 - loaded.height) // 2
            canvas.alpha_composite(loaded, (cx, cy))
            out_path = os.path.join(APPS_OUT_DIR, f"app-{slug}.png")
            canvas.save(out_path, "PNG")
            os.chmod(out_path, 0o600)
            rendered += 1
        except Exception as exc:
            print(f"WARN app {slug}: {exc}", file=sys.stderr)

    # Top-bar return-arrow icons (64x64)
    for state, fname in (
        ("idle", "tray-back.png"),
        ("done", "tray-back-done.png"),
        ("attention", "tray-back-unread.png"),
    ):
        ti = render_tray_back_icon(state=state)
        tpath = os.path.join(OUT_DIR, fname)
        ti.save(tpath, "PNG")
        os.chmod(tpath, 0o600)
        rendered += 1

    print(f"Rendered {rendered} icons into {OUT_DIR}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

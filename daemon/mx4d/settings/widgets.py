"""Custom widgets for the settings window: the ring preview and the accent."""

from __future__ import annotations

import math
import os
from typing import Optional

import cairo
import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("PangoCairo", "1.0")
from gi.repository import Gdk, GdkPixbuf, GLib, GObject, Gtk, Pango, PangoCairo  # noqa: E402

from .icontint import parse_color, tint  # noqa: E402
from .model import Ring  # noqa: E402

# The window follows the GTK theme. [settings] accent = #rrggbb overrides the
# theme's accent for this window only (switches, sliders, selections, the
# preview), for a theme whose accent you like elsewhere but not here.
_ACCENT_CSS = """
@define-color mx4_accent %(accent)s;
switch:checked { background-color: @mx4_accent; border-color: @mx4_accent; }
check:checked {
  background-color: @mx4_accent; background-image: none; border-color: @mx4_accent;
  color: #11111b; -gtk-icon-source: -gtk-icontheme("object-select-symbolic");
}
scale highlight {
  background-color: @mx4_accent; background-image: image(@mx4_accent);
  border-color: @mx4_accent;
}
scale slider { color: @mx4_accent; box-shadow: inset 0 0 0 2px @mx4_accent; }
scale slider:hover, scale slider:active {
  box-shadow: inset 0 0 0 3px @mx4_accent, 0 0 0 8px alpha(@mx4_accent, 0.15);
}
.mx4-sidebar row:selected, .mx4-sidebar row:selected:hover {
  background-color: alpha(@mx4_accent, 0.22); color: @theme_fg_color;
}
.mx4-list row:selected, .mx4-list row:selected:hover {
  background-color: alpha(@mx4_accent, 0.18); color: @theme_fg_color;
  box-shadow: inset 3px 0 @mx4_accent;
}
button.mx4-kind:checked, button.suggested-action {
  background-color: @mx4_accent; background-image: none; border-color: @mx4_accent;
  color: #11111b; text-shadow: none;
}
"""

_BASE_CSS = b"""
.mx4-page-title { font-size: 150%; font-weight: 500; }
.mx4-dim { opacity: 0.75; }
.mx4-card { border-radius: 8px; padding: 12px; }
.mx4-keycap { font-family: monospace; padding: 1px 6px; border-radius: 4px;
  border: 1px solid alpha(@theme_fg_color, 0.25); }
.mx4-status { border-radius: 8px; padding: 10px; }
"""

_providers: list[Gtk.CssProvider] = []


def apply_css(accent: Optional[str]) -> None:
    """Install the window's CSS; ``accent`` (#rrggbb) overrides the theme's."""
    screen = Gdk.Screen.get_default()
    for provider in _providers:
        Gtk.StyleContext.remove_provider_for_screen(screen, provider)
    _providers.clear()
    base = Gtk.CssProvider()
    base.load_from_data(_BASE_CSS)
    _providers.append(base)
    rgba = Gdk.RGBA()
    if accent and rgba.parse(accent):
        provider = Gtk.CssProvider()
        provider.load_from_data((_ACCENT_CSS % {"accent": accent}).encode())
        _providers.append(provider)
    for provider in _providers:
        Gtk.StyleContext.add_provider_for_screen(
            screen, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
        )


def accent_rgba(widget: Gtk.Widget, accent: Optional[str]) -> Gdk.RGBA:
    rgba = Gdk.RGBA()
    if accent and rgba.parse(accent):
        return rgba
    ok, color = widget.get_style_context().lookup_color("theme_selected_bg_color")
    return color if ok else Gdk.RGBA(0.54, 0.71, 0.98, 1.0)


def load_icon(
    name: str, size: int, scale: int = 1, icon_color: Optional[str] = None
) -> Optional[GdkPixbuf.Pixbuf]:
    """A theme icon (or an image file) at ``size`` logical px, or None.

    With ``icon_color`` (#rrggbb), a flat icon is painted in it, as the ring
    does ([radial] icon_color); colourful icons are returned as they are.
    """
    px = size * scale
    try:
        if name and os.path.isabs(name) and os.path.exists(name):
            pix = GdkPixbuf.Pixbuf.new_from_file_at_scale(name, px, px, True)
        else:
            theme = Gtk.IconTheme.get_default()
            pix = theme.load_icon_for_scale(
                name if name and theme.has_icon(name) else "application-x-executable",
                size,
                scale,
                Gtk.IconLookupFlags.FORCE_SIZE,
            )
    except Exception:  # noqa: BLE001 - a broken icon must never break the window
        return None
    color = parse_color(icon_color or "")
    if pix is None or color is None:
        return pix
    if not pix.get_has_alpha():
        pix = pix.add_alpha(False, 0, 0, 0)
    w, h, stride = pix.get_width(), pix.get_height(), pix.get_rowstride()
    tinted = tint(pix.get_pixels(), w, h, stride, color)
    if tinted is None:
        return pix
    return GdkPixbuf.Pixbuf.new_from_bytes(
        GLib.Bytes.new(tinted), GdkPixbuf.Colorspace.RGB, True, 8, w, h, stride
    )


def icon_image(
    name: str, size: int = 24, icon_color: Optional[str] = None
) -> Gtk.Image:
    """A Gtk.Image for a theme icon name or an image file path."""
    if (name and os.path.isabs(name)) or parse_color(icon_color or ""):
        pix = load_icon(name, size, 1, icon_color)
        return Gtk.Image.new_from_pixbuf(pix) if pix else Gtk.Image()
    image = Gtk.Image.new_from_icon_name(
        name or "application-x-executable", Gtk.IconSize.BUTTON
    )
    image.set_pixel_size(size)
    return image


class RingPreview(Gtk.DrawingArea):
    """The ring as the overlay draws it, clickable to pick a slot.

    Index 0 is the center, 1..n the slots clockwise from 12 o'clock.
    """

    __gsignals__ = {"picked": (GObject.SignalFlags.RUN_FIRST, None, (int,))}

    OUTER = 0.478  # radii as a fraction of the widget size
    INNER = 0.206
    HUB = 0.172

    def __init__(self, size: int = 340) -> None:
        super().__init__()
        self.set_size_request(size, size)
        self.ring: Optional[Ring] = None
        self.selected = 0
        self.opacity = 0.82
        self.dim = False
        self.accent: Optional[str] = None
        self.icon_color: Optional[str] = None
        self.add_events(Gdk.EventMask.BUTTON_PRESS_MASK)
        self.connect("draw", self._draw)
        self.connect("button-press-event", self._press)
        self.set_tooltip_text("Click a slot to edit it")

    def update(
        self,
        ring: Ring,
        selected: int,
        opacity: float,
        dim: bool,
        accent: Optional[str],
        icon_color: Optional[str] = None,
    ) -> None:
        self.ring, self.selected = ring, selected
        self.opacity, self.dim, self.accent = opacity, dim, accent
        self.icon_color = icon_color
        self.queue_draw()

    # geometry -----------------------------------------------------------
    def _geometry(self):
        w, h = self.get_allocated_width(), self.get_allocated_height()
        size = min(w, h)
        return w / 2.0, h / 2.0, size

    def _press(self, _widget, event) -> bool:
        if self.ring is None:
            return False
        cx, cy, size = self._geometry()
        dx, dy = event.x - cx, event.y - cy
        r = math.hypot(dx, dy) / size
        n = len(self.ring.slots)
        if r <= self.HUB:
            self.emit("picked", 0)
        elif self.INNER <= r <= self.OUTER and n:
            angle = (math.degrees(math.atan2(dy, dx)) + 90.0) % 360.0
            span = 360.0 / n
            self.emit("picked", int(((angle + span / 2.0) % 360.0) // span) + 1)
        return True

    # drawing ------------------------------------------------------------
    def _draw(self, _widget, cr) -> bool:
        if self.ring is None:
            return False
        cx, cy, size = self._geometry()
        style = self.get_style_context()
        fg = style.get_color(Gtk.StateFlags.NORMAL)
        accent = accent_rgba(self, self.accent)
        scale = self.get_scale_factor()
        n = len(self.ring.slots)
        outer, inner, hub = self.OUTER * size, self.INNER * size, self.HUB * size

        if self.dim:
            cr.set_source_rgba(0, 0, 0, 0.45)
            _rounded_rect(
                cr, cx - size / 2 + 2, cy - size / 2 + 2, size - 4, size - 4, 24
            )
            cr.fill()

        span = 360.0 / n if n else 360.0
        gap = 1.2 if n > 1 else 0.0  # a ring's only slot is the whole ring
        for k, slot in enumerate(self.ring.slots):
            on = k + 1 == self.selected
            a0 = math.radians(k * span - span / 2 + gap - 90)
            a1 = math.radians(k * span + span / 2 - gap - 90)
            cr.new_path()
            if n == 1:
                cr.arc(cx, cy, outer, 0, 2 * math.pi)
                cr.new_sub_path()
                cr.arc_negative(cx, cy, inner, 2 * math.pi, 0)
            else:
                cr.arc(cx, cy, outer, a0, a1)
                cr.arc_negative(cx, cy, inner, a1, a0)
                cr.close_path()
            if on:
                cr.set_source_rgba(accent.red, accent.green, accent.blue, 0.38)
            else:
                cr.set_source_rgba(
                    fg.red, fg.green, fg.blue, 0.10 * self.opacity + 0.02
                )
            cr.fill_preserve()
            if on:
                cr.set_source_rgba(accent.red, accent.green, accent.blue, 1.0)
            else:
                cr.set_source_rgba(fg.red, fg.green, fg.blue, 0.18)
            cr.set_line_width(1.5)
            cr.stroke()
            mid = math.radians(k * span - 90)
            if slot.submenu.strip():
                self._draw_marker(cr, cx, cy, outer, mid, a1 - a0, slot.expand, on)
            rr = (outer + inner) / 2
            self._draw_item(
                cr,
                slot.icon,
                slot.label,
                cx + rr * math.cos(mid),
                cy + rr * math.sin(mid),
                size,
                scale,
                fg,
                0.27 * size,
            )

        on = self.selected == 0
        cr.new_path()
        cr.arc(cx, cy, hub, 0, 2 * math.pi)
        if on:
            cr.set_source_rgba(accent.red, accent.green, accent.blue, 0.35)
        else:
            cr.set_source_rgba(fg.red, fg.green, fg.blue, 0.06)
        cr.fill_preserve()
        if on:
            cr.set_source_rgba(accent.red, accent.green, accent.blue, 1.0)
        else:
            cr.set_source_rgba(fg.red, fg.green, fg.blue, 0.22)
        cr.set_line_width(2)
        cr.stroke()
        self._draw_item(
            cr,
            self.ring.center.icon,
            self.ring.center.label,
            cx,
            cy,
            size,
            scale,
            fg,
            0.3 * size,
        )
        return False

    def _draw_marker(self, cr, cx, cy, outer, mid, sweep, group, on) -> None:
        """The overlay's marks by a slot's outer edge: an arc for a group
        (fans out around the ring), a chevron for a slot opening a ring."""
        accent = accent_rgba(self, self.accent)
        cr.new_path()
        if group:
            half = sweep * 0.18
            cr.arc(cx, cy, outer - 5, mid - half, mid + half)
            cr.set_line_width(2.5)
        else:
            tip, base = outer - 5, outer - 11
            spread = 5.0 / base
            cr.move_to(
                cx + base * math.cos(mid - spread), cy + base * math.sin(mid - spread)
            )
            cr.line_to(cx + tip * math.cos(mid), cy + tip * math.sin(mid))
            cr.line_to(
                cx + base * math.cos(mid + spread), cy + base * math.sin(mid + spread)
            )
            cr.set_line_width(2)
        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        cr.set_line_join(cairo.LINE_JOIN_ROUND)
        cr.set_source_rgba(accent.red, accent.green, accent.blue, 1.0 if on else 0.6)
        cr.stroke()

    def _draw_item(self, cr, icon, label, x, y, size, scale, fg, max_w) -> None:
        icon_px = max(16, int(size * 0.07))
        pix = load_icon(icon, icon_px, scale, self.icon_color)
        if pix is not None:
            cr.save()
            cr.translate(x - icon_px / 2, y - icon_px / 2 - icon_px * 0.45)
            cr.scale(1.0 / scale, 1.0 / scale)
            Gdk.cairo_set_source_pixbuf(cr, pix, 0, 0)
            cr.paint()
            cr.restore()
        layout = PangoCairo.create_layout(cr)
        font = self.get_style_context().get_font(Gtk.StateFlags.NORMAL).copy()
        font.set_size(int(font.get_size() * 0.8))
        layout.set_font_description(font)
        layout.set_width(int(max_w * Pango.SCALE))
        layout.set_alignment(Pango.Alignment.CENTER)
        layout.set_ellipsize(Pango.EllipsizeMode.END)
        layout.set_text(label or "", -1)
        cr.set_source_rgba(fg.red, fg.green, fg.blue, fg.alpha)
        cr.move_to(x - max_w / 2, y + icon_px * 0.6)
        PangoCairo.show_layout(cr, layout)


def _rounded_rect(cr, x, y, w, h, r) -> None:
    cr.new_path()
    cr.arc(x + w - r, y + r, r, -math.pi / 2, 0)
    cr.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
    cr.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
    cr.arc(x + r, y + r, r, math.pi, 3 * math.pi / 2)
    cr.close_path()


# -- small layout helpers ------------------------------------------------------
def page_header(title: str, subtitle: str) -> Gtk.Box:
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
    heading = Gtk.Label(label=title, xalign=0)
    heading.get_style_context().add_class("mx4-page-title")
    sub = Gtk.Label(label=subtitle, xalign=0, wrap=True)
    sub.get_style_context().add_class("mx4-dim")
    box.pack_start(heading, False, False, 0)
    box.pack_start(sub, False, False, 0)
    return box


def card(title: Optional[str] = None) -> tuple[Gtk.Frame, Gtk.Box]:
    """A framed group; returns (frame, inner box to fill)."""
    frame = Gtk.Frame()
    frame.set_shadow_type(Gtk.ShadowType.IN)
    inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, margin=12)
    if title:
        label = Gtk.Label(xalign=0)
        label.set_markup("<b>%s</b>" % GLib.markup_escape_text(title))
        inner.pack_start(label, False, False, 2)
    frame.add(inner)
    return frame, inner


def setting_row(
    title: str,
    subtitle: Optional[str],
    *widgets: Gtk.Widget,
    target: Optional[Gtk.Widget] = None,
) -> Gtk.Box:
    """A labelled row: title (and dim subtitle) on the left, widgets on the right."""
    row = Gtk.Box(spacing=10, margin_top=4, margin_bottom=4)
    text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
    label = Gtk.Label(label=title, xalign=0)
    if target is not None:
        label.set_mnemonic_widget(target)
    text.pack_start(label, False, False, 0)
    if subtitle:
        sub = Gtk.Label(label=subtitle, xalign=0, wrap=True)
        sub.get_style_context().add_class("mx4-dim")
        sub.set_max_width_chars(48)
        text.pack_start(sub, False, False, 0)
    row.pack_start(text, True, True, 0)
    for widget in widgets:
        widget.set_valign(Gtk.Align.CENTER)
        row.pack_start(widget, False, False, 0)
    return row

"""The Haptics and gestures page: strength, event buzzes, the thumb panel."""

from __future__ import annotations

from typing import Optional

from gi.repository import GLib, Gtk

from ..config import DIVERT_AUTO, DIVERT_FALSE, HOLD_MENU_DEFAULT, default_config
from ..haptics import WAVEFORMS
from .context import Context
from .widgets import card, page_header, setting_row

EVENTS = (
    ("notification", "Notifications", "A new desktop notification"),
    ("focus", "Window focus", "Switching to another window"),
    ("sound", "Sounds", "Any new audio stream"),
)


def waveform_label(name: str) -> str:
    return name.replace("_", " ").capitalize()


class HapticsPage(Gtk.Box):
    def __init__(self, ctx: Context) -> None:
        super().__init__(
            orientation=Gtk.Orientation.VERTICAL,
            spacing=16,
            margin_start=24,
            margin_end=24,
            margin_top=20,
            margin_bottom=20,
        )
        self.ctx = ctx
        self.defaults = default_config()
        self._updating = False
        self._level_source = 0
        self.waveform_combos: list[tuple[Gtk.ComboBoxText, str, str, str]] = []
        self._build()
        self.load()
        ctx.daemon.capabilities(self._on_capabilities)
        ctx.daemon.get_level(self._on_level)

    # layout ----------------------------------------------------------------
    def _build(self) -> None:
        self.pack_start(
            page_header(
                "Haptics and gestures",
                "How the mouse buzzes, and what tapping, holding and sliding on the "
                "thumb panel do.",
            ),
            False,
            False,
            0,
        )
        grid = Gtk.Grid(column_spacing=20, row_spacing=16, column_homogeneous=True)
        self.pack_start(grid, True, True, 0)

        left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        grid.attach(left, 0, 0, 1, 1)
        frame, box = card("Strength")
        self.level = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 1)
        self.level.set_size_request(220, -1)
        self.level.set_value_pos(Gtk.PositionType.RIGHT)
        self.level.connect("value-changed", self._on_level_changed)
        box.pack_start(
            setting_row("Motor", None, self.level, target=self.level), False, False, 0
        )
        self.level_note = Gtk.Label(
            label="The mouse has one strength setting, shared with the panel's own "
            "clicks and with Familiar, which sets its own value when it starts.",
            xalign=0,
            wrap=True,
            max_width_chars=50,
        )
        self.level_note.get_style_context().add_class("mx4-dim")
        box.pack_start(self.level_note, False, False, 0)
        left.pack_start(frame, False, False, 0)

        frame, box = card("Buzz on events")
        self.event_switches: dict[str, Gtk.Switch] = {}
        for kind, title, subtitle in EVENTS:
            switch = Gtk.Switch()
            switch.connect("notify::active", self._on_change)
            combo = Gtk.ComboBoxText()
            combo.connect("changed", self._on_change)
            test = Gtk.Button(label="Test")
            test.connect("clicked", self._on_test, combo)
            box.pack_start(
                setting_row(title, subtitle, combo, test, switch, target=switch),
                False,
                False,
                0,
            )
            self.event_switches[kind] = switch
            self.waveform_combos.append(
                (
                    combo,
                    "source:" + kind,
                    "waveform",
                    self.defaults.sources[kind].waveform,
                )
            )
        self.quiet = Gtk.Switch()
        self.quiet.connect("notify::active", self._on_change)
        box.pack_start(
            setting_row(
                "Quiet hours",
                "Silence event buzzes; the ring still clicks",
                self.quiet,
                target=self.quiet,
            ),
            False,
            False,
            0,
        )
        left.pack_start(frame, False, False, 0)

        frame, box = card("Thumb panel")
        grid.attach(frame, 1, 0, 1, 1)
        frame.set_valign(Gtk.Align.START)
        self.capture = Gtk.Switch()
        self.capture.connect("notify::active", self._on_change)
        box.pack_start(
            setting_row(
                "Use the panel for the ring",
                "Turn off to give the panel back to another tool",
                self.capture,
                target=self.capture,
            ),
            False,
            False,
            0,
        )
        box.pack_start(
            setting_row("Tap", "Opens the app's own ring, or your main ring"),
            False,
            False,
            0,
        )
        self.hold_ring = Gtk.ComboBoxText()
        self.hold_ring.connect("changed", self._on_change)
        box.pack_start(
            setting_row(
                "Hold",
                "Opens this ring; slide to pick in it",
                self.hold_ring,
                target=self.hold_ring,
            ),
            False,
            False,
            0,
        )
        self.ctx.on_rings_changed(self._fill_hold_rings)
        self._fill_hold_rings()
        self.hold = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0.2, 1.0, 0.05)
        self.hold.set_digits(2)
        self.hold.set_size_request(200, -1)
        self.hold.set_value_pos(Gtk.PositionType.RIGHT)
        self.hold.connect("value-changed", self._on_change)
        self.hold.connect("format-value", lambda _s, v: "%.2f s" % v)
        box.pack_start(
            setting_row("Hold after", None, self.hold, target=self.hold),
            False,
            False,
            0,
        )
        self.flick = Gtk.Switch()
        self.flick.connect("notify::active", self._on_change)
        box.pack_start(
            setting_row(
                "Slide to pick",
                "Press and slide toward a slot, release to run it",
                self.flick,
                target=self.flick,
            ),
            False,
            False,
            0,
        )
        self.flick_start = Gtk.Scale.new_with_range(
            Gtk.Orientation.HORIZONTAL, 100, 600, 10
        )
        self.flick_start.set_draw_value(False)
        self.flick_start.set_size_request(200, -1)
        self.flick_start.connect("value-changed", self._on_change)
        short = Gtk.Label(label="Short")
        short.get_style_context().add_class("mx4-dim")
        long_ = Gtk.Label(label="Long")
        long_.get_style_context().add_class("mx4-dim")
        box.pack_start(
            setting_row(
                "Slide distance",
                None,
                short,
                self.flick_start,
                long_,
                target=self.flick_start,
            ),
            False,
            False,
            0,
        )
        tap_combo = Gtk.ComboBoxText()
        tap_combo.connect("changed", self._on_change)
        test = Gtk.Button(label="Test")
        test.connect("clicked", self._on_test, tap_combo)
        box.pack_start(
            setting_row(
                "Tap feedback",
                "The buzz you feel when the ring opens",
                tap_combo,
                test,
                target=tap_combo,
            ),
            False,
            False,
            0,
        )
        self.waveform_combos.append(
            (tap_combo, "trigger", "waveform", self.defaults.trigger_waveform)
        )
        self._fill_waveforms(0)

    def _fill_waveforms(self, capabilities: int) -> None:
        """List the waveforms; only the ones the mouse plays, once that is known."""
        self._updating = True
        for combo, section, key, fallback in self.waveform_combos:
            current = self.ctx.doc.get(section, key, fallback) or fallback
            combo.remove_all()
            for name, index in WAVEFORMS.items():
                if capabilities and not capabilities & (1 << index) and name != current:
                    continue
                combo.append(name, waveform_label(name))
            combo.set_active_id(current)
        self._updating = False

    def _fill_hold_rings(self) -> None:
        """List the rings a hold can open (the main ring, Media controls, ...)."""
        updating, self._updating = self._updating, True
        self.hold_ring.remove_all()
        for ring_id in self.ctx.doc.ring_ids():
            self.hold_ring.append(ring_id, self.ctx.ring_label(ring_id))
        self.hold_ring.set_active_id(self._hold_menu())
        self._updating = updating

    def _hold_menu(self) -> str:
        return self.ctx.doc.get("trigger", "hold_menu", "").strip() or HOLD_MENU_DEFAULT

    # data ----------------------------------------------------------------
    def load(self) -> None:
        doc, d = self.ctx.doc, self.defaults
        self._updating = True
        for kind, switch in self.event_switches.items():
            switch.set_active(
                doc.get_bool("source:" + kind, "enabled", d.sources[kind].enabled)
            )
        self.quiet.set_active(
            doc.get_bool("ambient", "quiet_hours", d.quiet_hours_enabled)
        )
        self.capture.set_active(
            doc.get("trigger", "divert_panel", DIVERT_AUTO).strip().lower()
            != DIVERT_FALSE
        )
        self.hold.set_value(
            doc.get_float("trigger", "hold_threshold", d.trigger_hold_threshold)
        )
        self.hold_ring.set_active_id(self._hold_menu())
        self.flick.set_active(doc.get_bool("trigger", "flick", d.trigger_flick))
        self.flick_start.set_value(
            doc.get_float("trigger", "flick_start", d.trigger_flick_start)
        )
        self.level.set_value(doc.get_float("ambient", "haptic_level", 60))
        self._updating = False

    def _on_change(self, *_args) -> None:
        if self._updating:
            return
        doc = self.ctx.doc
        for kind, switch in self.event_switches.items():
            doc.set("source:" + kind, "enabled", switch.get_active())
        doc.set("ambient", "quiet_hours", self.quiet.get_active())
        doc.set(
            "trigger",
            "divert_panel",
            DIVERT_AUTO if self.capture.get_active() else DIVERT_FALSE,
        )
        doc.set("trigger", "hold_threshold", "%.2f" % self.hold.get_value())
        if self.hold_ring.get_active_id():
            doc.set("trigger", "hold_menu", self.hold_ring.get_active_id())
        doc.set("trigger", "flick", self.flick.get_active())
        doc.set("trigger", "flick_start", int(self.flick_start.get_value()))
        for combo, section, key, _fallback in self.waveform_combos:
            if combo.get_active_id():
                doc.set(section, key, combo.get_active_id())
        self.ctx.changed()

    def _on_test(self, _button, combo: Gtk.ComboBoxText) -> None:
        if combo.get_active_id():
            self.ctx.daemon.play(combo.get_active_id())

    # the mouse -------------------------------------------------------------
    def _on_capabilities(self, caps: Optional[int]) -> None:
        if caps:
            self._fill_waveforms(int(caps))

    def _on_level(self, level: Optional[int]) -> None:
        if level is None or level < 0:
            self.level_note.set_text(
                "The mouse is not reachable right now; the strength is saved and "
                "applied when the daemon runs."
            )
            return
        self._updating = True
        self.level.set_value(level)
        self._updating = False

    def _on_level_changed(self, scale) -> None:
        if self._updating:
            return
        self.ctx.doc.set("ambient", "haptic_level", int(scale.get_value()))
        self.ctx.changed()
        if self._level_source:
            GLib.source_remove(self._level_source)

        def send() -> bool:
            self._level_source = 0
            self.ctx.daemon.set_level(int(self.level.get_value()))
            return False

        self._level_source = GLib.timeout_add(150, send)

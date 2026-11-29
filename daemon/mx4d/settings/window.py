"""The settings window: a Cinnamon-style sidebar and the three pages."""

from __future__ import annotations

from gi.repository import Gio, GLib, Gtk

from .apppage import AppRingsPage
from .context import Context
from .hapticspage import HapticsPage
from .ringpage import RingPage

PAGES = (
    ("ring", "Actions Ring", "emblem-system-symbolic"),
    ("apps", "App rings", "view-app-grid-symbolic"),
    ("haptics", "Haptics and gestures", "input-mouse-symbolic"),
)


class SettingsWindow(Gtk.ApplicationWindow):
    def __init__(self, app: Gtk.Application, ctx: Context) -> None:
        super().__init__(application=app, title="MX Master 4 Settings")
        self.ctx = ctx
        ctx.window = self
        self.set_default_size(1100, 720)
        self.set_icon_name("input-mouse")

        outer = Gtk.Box()
        self.add(outer)

        side = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        side.set_size_request(220, -1)
        side.get_style_context().add_class("sidebar")
        self.nav = Gtk.ListBox(margin=8)
        self.nav.get_style_context().add_class("mx4-sidebar")
        self.nav.get_style_context().add_class("sidebar")
        side.pack_start(self.nav, False, False, 0)
        side.pack_start(Gtk.Box(), True, True, 0)
        side.pack_start(self._status_box(), False, False, 0)
        outer.pack_start(side, False, False, 0)
        outer.pack_start(
            Gtk.Separator(orientation=Gtk.Orientation.VERTICAL), False, False, 0
        )

        self.stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE)
        outer.pack_start(self.stack, True, True, 0)
        pages = {
            "ring": RingPage(ctx),
            "apps": AppRingsPage(ctx),
            "haptics": HapticsPage(ctx),
        }
        self.rows = {}
        for name, title, icon in PAGES:
            scroller = Gtk.ScrolledWindow()
            scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
            scroller.add(pages[name])
            self.stack.add_named(scroller, name)
            row = Gtk.ListBoxRow()
            line = Gtk.Box(spacing=10, margin=8)
            image = Gtk.Image.new_from_icon_name(icon, Gtk.IconSize.MENU)
            line.pack_start(image, False, False, 0)
            line.pack_start(Gtk.Label(label=title, xalign=0), True, True, 0)
            row.add(line)
            row.page_name = name
            self.nav.add(row)
            self.rows[name] = row
        self.nav.connect("row-selected", self._on_nav)
        self.nav.select_row(self.rows["ring"])
        # "Edit ring" on the App rings page jumps to the ring editor.
        ring_page = pages["ring"]
        show_ring = ring_page.show_ring

        def edit_ring(ring_id: str) -> None:
            show_ring(ring_id)
            self.nav.select_row(self.rows["ring"])

        ctx.set_ring_editor(edit_ring)
        self.connect("delete-event", self._on_close)

    def _on_nav(self, _listbox, row) -> None:
        if row is not None:
            self.stack.set_visible_child_name(row.page_name)

    def _on_close(self, *_args) -> bool:
        self.ctx.save_now()
        return False

    # status ----------------------------------------------------------------
    def _status_box(self) -> Gtk.Box:
        frame = Gtk.Frame(margin=8)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, margin=10)
        frame.add(box)
        self.daemon_label = Gtk.Label(xalign=0, wrap=True)
        self.familiar_label = Gtk.Label(xalign=0, wrap=True)
        self.saved_label = Gtk.Label(xalign=0, wrap=True)
        for label in (self.familiar_label, self.saved_label):
            label.get_style_context().add_class("mx4-dim")
        box.pack_start(self.daemon_label, False, False, 0)
        box.pack_start(self.familiar_label, False, False, 0)
        box.pack_start(self.saved_label, False, False, 0)
        self._on_presence(self.ctx.daemon.running)
        self.ctx.daemon._on_presence = self._on_presence
        self.ctx.on_saved = self._on_saved
        self.saved_label.set_text("Changes apply as you make them")
        self._check_familiar()
        return frame

    def _on_presence(self, running: bool) -> None:
        dot = "●"
        if running:
            self.daemon_label.set_markup(
                '<span foreground="#a6e3a1">%s</span> MX Master 4 daemon running' % dot
            )
        else:
            self.daemon_label.set_markup(
                '<span foreground="#f38ba8">%s</span> Daemon not running: changes are '
                "saved and apply when it starts" % dot
            )

    def _on_saved(self, ok: bool) -> None:
        self.saved_label.set_text(
            "Saved" if ok else "Could not save " + self.ctx.doc.path
        )
        GLib.timeout_add_seconds(
            2,
            lambda: (
                self.saved_label.set_text("Changes apply as you make them") and False
            ),
        )

    def _check_familiar(self) -> None:
        try:
            proc = Gio.Subprocess.new(
                ["systemctl", "--user", "is-active", "--quiet", "familiard.service"],
                Gio.SubprocessFlags.STDOUT_SILENCE | Gio.SubprocessFlags.STDERR_SILENCE,
            )
        except GLib.Error:
            return

        def done(p, result) -> None:
            try:
                p.wait_finish(result)
            except GLib.Error:
                return
            if p.get_successful():
                self.familiar_label.set_text("Familiar handles buttons and scrolling")

        proc.wait_async(None, done)

"""The App rings page: which apps open a ring of their own, and which one."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

from gi.repository import GLib, Gtk, Pango

from . import dialogs
from .apps import App
from .context import Context
from .model import DEFAULT_RING, Ring, Slot, describe, shortcut_label, shortcut_of
from .widgets import card, icon_image, page_header

# The ring combo's "New ring…" row (no NUL: GTK cuts combo ids there).
NEW_RING = "<new-ring>"


@dataclass
class Entry:
    """One app in the list: the window names mapped to its ring."""

    title: str
    icon: str
    ring: str
    names: list[str] = field(default_factory=list)


class AppRingsPage(Gtk.Box):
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
        self.entries: list[Entry] = []
        self.sel = 0
        self._updating = False
        self._build()
        ctx.on_rings_changed(self.refresh)
        self.refresh()

    def _build(self) -> None:
        top = Gtk.Box(spacing=12)
        top.pack_start(
            page_header(
                "App rings",
                "Give an app its own ring. Tapping the panel over that app opens it "
                "instead of your main ring.",
            ),
            True,
            True,
            0,
        )
        add = Gtk.MenuButton(label="Add app")
        add.get_style_context().add_class("suggested-action")
        add.set_valign(Gtk.Align.START)
        menu = Gtk.Menu()
        pick = Gtk.MenuItem(label="Click its window")
        pick.connect("activate", self._on_pick_window)
        choose = Gtk.MenuItem(label="Choose from installed apps…")
        choose.connect("activate", self._on_choose_app)
        menu.append(pick)
        menu.append(choose)
        menu.show_all()
        add.set_popup(menu)
        top.pack_start(add, False, False, 0)
        self.pack_start(top, False, False, 0)

        self.banner = Gtk.InfoBar(message_type=Gtk.MessageType.INFO)
        self.banner.get_content_area().add(
            Gtk.Label(label="Click the window of the app you want.", xalign=0)
        )
        self.banner.set_no_show_all(True)
        self.pack_start(self.banner, False, False, 0)

        body = Gtk.Box(spacing=24)
        self.pack_start(body, True, True, 0)
        left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        left.set_size_request(320, -1)
        title = Gtk.Label(xalign=0)
        title.set_markup("<b>Apps with their own ring</b>")
        left.pack_start(title, False, False, 0)
        scroller = Gtk.ScrolledWindow(vexpand=True)
        scroller.set_shadow_type(Gtk.ShadowType.IN)
        scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.app_list = Gtk.ListBox()
        self.app_list.get_style_context().add_class("mx4-list")
        self.app_list.connect("row-selected", self._on_row_selected)
        placeholder = Gtk.Label(label="No app has its own ring yet.", margin=16)
        placeholder.get_style_context().add_class("mx4-dim")
        placeholder.show()
        self.app_list.set_placeholder(placeholder)
        scroller.add(self.app_list)
        left.pack_start(scroller, True, True, 0)
        note = Gtk.Label(label="Every other app opens your main ring.", xalign=0)
        note.get_style_context().add_class("mx4-dim")
        left.pack_start(note, False, False, 0)
        body.pack_start(left, False, False, 0)

        frame, self.detail = card()
        body.pack_start(frame, True, True, 0)
        head = Gtk.Box(spacing=12)
        self.app_icon = Gtk.Image()
        self.app_title = Gtk.Label(xalign=0)
        self.app_title.get_style_context().add_class("mx4-page-title")
        self.app_names = Gtk.Label(xalign=0, wrap=True)
        self.app_names.get_style_context().add_class("mx4-dim")
        names_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        names_box.pack_start(self.app_title, False, False, 0)
        names_box.pack_start(self.app_names, False, False, 0)
        head.pack_start(self.app_icon, False, False, 0)
        head.pack_start(names_box, True, True, 0)
        self.detail.pack_start(head, False, False, 0)

        line = Gtk.Box(spacing=10, margin_top=8)
        ring_label = Gtk.Label(
            label="_Ring", use_underline=True, xalign=0, width_chars=6
        )
        self.ring_combo = Gtk.ComboBoxText()
        ring_label.set_mnemonic_widget(self.ring_combo)
        self.ring_combo.connect("changed", self._on_ring_changed)
        edit = Gtk.Button(label="Edit ring")
        edit.connect("clicked", self._on_edit)
        self.share_note = Gtk.Label(xalign=0)
        self.share_note.get_style_context().add_class("mx4-dim")
        for widget in (ring_label, self.ring_combo, edit, self.share_note):
            line.pack_start(widget, False, False, 0)
        self.detail.pack_start(line, False, False, 0)

        what = Gtk.Label(xalign=0, margin_top=8)
        what.set_markup("<b>What the ring does here</b>")
        self.detail.pack_start(what, False, False, 0)
        self.slot_grid = Gtk.FlowBox(
            selection_mode=Gtk.SelectionMode.NONE,
            min_children_per_line=3,
            max_children_per_line=3,
            column_spacing=8,
            row_spacing=8,
            homogeneous=True,
        )
        self.detail.pack_start(self.slot_grid, False, False, 0)
        self.detail.pack_start(Gtk.Box(), True, True, 0)
        bottom = Gtk.Box(spacing=12)
        hint = Gtk.Label(
            label="Shortcuts are sent once the ring has closed, so they reach the app.",
            xalign=0,
            wrap=True,
        )
        hint.get_style_context().add_class("mx4-dim")
        remove = Gtk.Button(label="Remove from list")
        remove.get_style_context().add_class("destructive-action")
        remove.connect("clicked", self._on_remove)
        bottom.pack_start(hint, True, True, 0)
        bottom.pack_start(remove, False, False, 0)
        self.detail.pack_start(bottom, False, False, 0)

    # data ----------------------------------------------------------------
    def _group(self) -> list[Entry]:
        """[app_rings] window names, grouped by the installed app they belong to."""
        groups: dict[tuple[str, str], Entry] = {}
        for name, ring in self.ctx.doc.app_rings().items():
            app: Optional[App] = self.ctx.apps.for_window(name)
            key = (app.id if app else name, ring)
            if key not in groups:
                groups[key] = Entry(
                    app.name if app else name,
                    app.icon if app else "application-x-executable",
                    ring,
                )
            groups[key].names.append(name)
        return list(groups.values())

    def refresh(self) -> None:
        selected_names = self.entries[self.sel].names if self.entries else []
        self.entries = self._group()
        self._updating = True
        for row in self.app_list.get_children():
            self.app_list.remove(row)
        for entry in self.entries:
            row = Gtk.ListBoxRow()
            line = Gtk.Box(spacing=12, margin=8)
            line.pack_start(icon_image(entry.icon, 32), False, False, 0)
            text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            text.pack_start(
                Gtk.Label(
                    label=entry.title, xalign=0, ellipsize=Pango.EllipsizeMode.END
                ),
                False,
                False,
                0,
            )
            sub = Gtk.Label(
                label="Opens the " + self.ctx.ring_label(entry.ring),
                xalign=0,
                ellipsize=Pango.EllipsizeMode.END,
            )
            sub.get_style_context().add_class("mx4-dim")
            text.pack_start(sub, False, False, 0)
            line.pack_start(text, True, True, 0)
            row.add(line)
            self.app_list.add(row)
        self.app_list.show_all()
        self._updating = False
        index = next(
            (
                i
                for i, e in enumerate(self.entries)
                if set(e.names) & set(selected_names)
            ),
            0,
        )
        self._select(index)

    def _select(self, index: int) -> None:
        self.detail.get_parent().set_visible(bool(self.entries))
        if not self.entries:
            return
        self.sel = max(0, min(index, len(self.entries) - 1))
        row = self.app_list.get_row_at_index(self.sel)
        if row is not None and self.app_list.get_selected_row() is not row:
            self._updating = True
            self.app_list.select_row(row)
            self._updating = False
        entry = self.entries[self.sel]
        self.app_icon.set_from_pixbuf(None)
        self.app_icon.set_from_icon_name(entry.icon, Gtk.IconSize.DIALOG)
        self.app_icon.set_pixel_size(48)
        self.app_title.set_text(entry.title)
        self.app_names.set_text(
            "Recognized by its window name: " + ", ".join(entry.names)
        )
        self._updating = True
        self.ring_combo.remove_all()
        for ring_id in self.ctx.doc.ring_ids():
            if ring_id != DEFAULT_RING:
                self.ring_combo.append(ring_id, self.ctx.ring_label(ring_id))
        self.ring_combo.append(NEW_RING, "New ring…")
        self.ring_combo.set_active_id(entry.ring)
        self._updating = False
        users = len(self.ctx.doc.apps_using(entry.ring))
        self.share_note.set_text(
            "Shared with other apps" if users > len(entry.names) else "Used only here"
        )
        self._fill_grid(self.ctx.doc.ring(entry.ring))

    def _fill_grid(self, ring: Ring) -> None:
        for child in self.slot_grid.get_children():
            self.slot_grid.remove(child)
        cells = [("Center", ring.center)] + [
            ("Slot %d" % i, s) for i, s in enumerate(ring.slots, start=1)
        ]
        for where, slot in cells:
            frame = Gtk.Frame()
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, margin=8)
            small = Gtk.Label(label=where, xalign=0)
            small.get_style_context().add_class("mx4-dim")
            box.pack_start(small, False, False, 0)
            box.pack_start(
                Gtk.Label(
                    label=slot.label or "Nothing",
                    xalign=0,
                    ellipsize=Pango.EllipsizeMode.END,
                ),
                False,
                False,
                0,
            )
            keys = shortcut_of(slot.command)
            if keys and slot.action == "shortcut":
                cap = Gtk.Label(label=shortcut_label(keys), xalign=0)
                cap.get_style_context().add_class("mx4-keycap")
                cap.set_halign(Gtk.Align.START)
                box.pack_start(cap, False, False, 0)
            else:
                what = Gtk.Label(
                    label=describe(slot), xalign=0, ellipsize=Pango.EllipsizeMode.END
                )
                what.get_style_context().add_class("mx4-dim")
                box.pack_start(what, False, False, 0)
            frame.add(box)
            self.slot_grid.add(frame)
        self.slot_grid.show_all()

    # actions ---------------------------------------------------------------
    def _on_row_selected(self, _listbox, row) -> None:
        if not self._updating and row is not None:
            self._select(row.get_index())

    def _on_ring_changed(self, combo) -> None:
        if self._updating or not self.entries:
            return
        entry = self.entries[self.sel]
        ring_id = combo.get_active_id()
        if ring_id == NEW_RING:
            ring_id = self._make_ring(entry.title)
        if not ring_id:
            return
        for name in entry.names:
            self.ctx.doc.set_app_ring(name, ring_id)
        self.ctx.changed()
        self.ctx.rings_changed()

    def _make_ring(self, title: str) -> str:
        doc = self.ctx.doc
        ring_id = doc.new_ring_id(title)
        doc.set_ring(
            Ring(ring_id, center=Slot("center", title, "application-x-executable"))
        )
        return ring_id

    def _on_edit(self, *_args) -> None:
        if self.entries:
            self.ctx.edit_ring(self.entries[self.sel].ring)

    def _on_remove(self, *_args) -> None:
        if not self.entries:
            return
        for name in self.entries[self.sel].names:
            self.ctx.doc.remove_app(name)
        self.ctx.changed()
        self.ctx.rings_changed()

    def _add(self, name: str, title: str) -> None:
        name = name.lower()
        rings = self.ctx.doc.app_rings()
        if name not in rings:
            self.ctx.doc.set_app_ring(name, self._make_ring(title))
            self.ctx.changed()
        self.ctx.rings_changed()
        for i, entry in enumerate(self.entries):
            if name in entry.names:
                self._select(i)
                break

    def _on_pick_window(self, *_args) -> None:
        def done(names: list[str]) -> None:
            self.banner.hide()
            if not names:
                return
            app = None
            for name in names:
                app = self.ctx.apps.for_window(name)
                if app:
                    break
            self._add(names[0], app.name if app else names[0])

        if dialogs.pick_window(done):
            self.banner.show_all()
        else:
            dialog = Gtk.MessageDialog(
                transient_for=self.get_toplevel(),
                modal=True,
                message_type=Gtk.MessageType.INFO,
                buttons=Gtk.ButtonsType.OK,
                text="Picking a window needs xdotool and xprop.",
            )
            dialog.format_secondary_text("Install them, or choose from installed apps.")
            dialog.run()
            dialog.destroy()

    def _on_choose_app(self, *_args) -> None:
        app = dialogs.choose_app(self.get_toplevel(), self.ctx.apps)
        if app is None:
            return
        # The window name is the app's StartupWMClass when it declares one, else
        # its desktop id, which most apps also use as their window class.
        name = app.wm_class or (app.id[:-8] if app.id.endswith(".desktop") else app.id)
        GLib.idle_add(lambda: self._add(name, app.name) and False)

"""The Actions Ring page: preview, slots, the slot editor and the ring's look."""

from __future__ import annotations

from typing import Optional

from gi.repository import Gdk, Gtk, Pango

from . import dialogs
from .context import Context
from .defaults import builtin_ring, builtin_sub_ring
from .icontint import parse_color
from .model import (
    ACTION_APP,
    ACTION_BUILTIN,
    ACTION_COMMAND,
    ACTION_SHORTCUT,
    ACTION_SUBMENU,
    BUILTIN_RINGS,
    DEFAULT_RING,
    DYNAMIC_RINGS,
    GROUPS,
    MEDIA_GROUP,
    RING_SIZES,
    ActionGroup,
    Ring,
    Slot,
    app_command,
    builtin_command,
    builtin_of,
    describe,
    group_by_id,
    ring_size_of,
    shortcut_command,
    shortcut_label,
    shortcut_of,
)
from .widgets import RingPreview, card, icon_image, page_header, setting_row

KIND_LABELS = (
    (ACTION_APP, "Open app"),
    (ACTION_SHORTCUT, "Shortcut"),
    (ACTION_BUILTIN, "Built-in"),
    (ACTION_COMMAND, "Command"),
    (ACTION_SUBMENU, "Submenu"),
)
HINTS = {
    ACTION_APP: "Picked from your app menu, so there is no command to type.",
    ACTION_SHORTCUT: "Sent to the app once the ring has closed.",
    ACTION_BUILTIN: "Actions that come with the ring: media, screenshots, "
    "windows, power and workspaces.",
    ACTION_COMMAND: "Runs without a shell: quotes group words, nothing else is "
    "special.",
    ACTION_SUBMENU: "Opens another ring; its center goes back.",
}
# Combo ids for the extra rows. GTK cuts an id at a NUL byte, so these must
# not start with one; angle brackets never appear in a ring id or an action.
NEW_RING = "<new-ring>"
# A built-in group's "every action" choice: opens the group's ring.
ALL_ACTIONS = "<whole-ring>"


class RingPage(Gtk.Box):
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
        self.ring_id = DEFAULT_RING
        self.ring: Ring = Ring(DEFAULT_RING)
        self.sel = 0
        self._updating = False
        self._build()
        ctx.set_ring_editor(self.show_ring)
        ctx.on_rings_changed(self._fill_ring_combo)
        self.show_ring(DEFAULT_RING)

    # layout ----------------------------------------------------------------
    def _build(self) -> None:
        top = Gtk.Box(spacing=12)
        top.pack_start(
            page_header(
                "Actions Ring",
                "Tap the thumb panel to open it. Slots run clockwise from the top.",
            ),
            True,
            True,
            0,
        )
        editing = Gtk.Label(label="_Editing", use_underline=True)
        self.ring_combo = Gtk.ComboBoxText()
        editing.set_mnemonic_widget(self.ring_combo)
        self.ring_combo.connect("changed", self._on_ring_combo)
        self.delete_ring_button = Gtk.Button.new_from_icon_name(
            "user-trash-symbolic", Gtk.IconSize.BUTTON
        )
        self.delete_ring_button.set_tooltip_text("Delete this ring")
        self.delete_ring_button.connect("clicked", self._on_delete_ring)
        try_button = Gtk.Button(label="Try it")
        try_button.set_tooltip_text("Open this ring now")
        try_button.connect("clicked", self._on_try)
        for widget in (editing, self.ring_combo, self.delete_ring_button, try_button):
            widget.set_valign(Gtk.Align.START)
            top.pack_start(widget, False, False, 0)
        self.pack_start(top, False, False, 0)

        body = Gtk.Box(spacing=24)
        self.pack_start(body, True, True, 0)

        left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        self.preview = RingPreview(340)
        self.preview.connect("picked", lambda _w, index: self._select(index))
        left.pack_start(self.preview, False, False, 0)
        look, inner = card("Look of every ring")
        self.opacity = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 20, 100, 1)
        self.opacity.set_size_request(170, -1)
        self.opacity.set_value_pos(Gtk.PositionType.RIGHT)
        self.opacity.connect("value-changed", self._on_look)
        # A share of the screen's height, so the ring looks the same on every
        # screen; a percentage typed into config.ini shows as Custom.
        self.size_combo = Gtk.ComboBoxText()
        for key, text in RING_SIZES.items():
            self.size_combo.append(key, text)
        self.size_combo.append("custom", "Custom (config.ini)")
        self.size_combo.connect("changed", self._on_look)
        self.dim = Gtk.Switch()
        self.dim.connect("notify::active", self._on_look)
        self.icons_follow = Gtk.Switch()
        self.icons_follow.connect("notify::active", self._on_look)
        self.tint_switch = Gtk.Switch()
        self.tint_switch.connect("notify::active", self._on_look)
        self.tint_button = Gtk.ColorButton(use_alpha=False, title="Flat icon color")
        self.tint_button.set_tooltip_text("Color of the flat icons")
        self.tint_button.connect("color-set", self._on_look)
        inner.pack_start(
            setting_row(
                "Size",
                "Fits each screen: the same share of its height",
                self.size_combo,
                target=self.size_combo,
            ),
            False,
            False,
            0,
        )
        inner.pack_start(
            setting_row("Opacity", None, self.opacity, target=self.opacity),
            False,
            False,
            0,
        )
        inner.pack_start(
            setting_row("Dim the background", None, self.dim, target=self.dim),
            False,
            False,
            0,
        )
        inner.pack_start(
            setting_row(
                "Flat icons in one color",
                "Line icons take it; app logos keep theirs",
                self.tint_button,
                self.tint_switch,
                target=self.tint_switch,
            ),
            False,
            False,
            0,
        )
        inner.pack_start(
            setting_row(
                "Icons fade with the ring",
                None,
                self.icons_follow,
                target=self.icons_follow,
            ),
            False,
            False,
            0,
        )
        left.pack_start(look, False, False, 0)
        body.pack_start(left, False, False, 0)

        right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        body.pack_start(right, True, True, 0)
        bar = Gtk.Box(spacing=6)
        slots_title = Gtk.Label(xalign=0)
        slots_title.set_markup("<b>Slots</b>")
        bar.pack_start(slots_title, True, True, 0)
        self.left_button = self._icon_button(
            "go-previous-symbolic", "Move the slot counterclockwise", -1
        )
        self.right_button = self._icon_button(
            "go-next-symbolic", "Move the slot clockwise", 1
        )
        add = Gtk.Button(label="Add slot")
        add.connect("clicked", self._on_add)
        self.remove_button = Gtk.Button(label="Remove")
        self.remove_button.connect("clicked", self._on_remove)
        for widget in (self.left_button, self.right_button, add, self.remove_button):
            bar.pack_start(widget, False, False, 0)
        right.pack_start(bar, False, False, 0)

        scroller = Gtk.ScrolledWindow()
        scroller.set_shadow_type(Gtk.ShadowType.IN)
        scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroller.set_min_content_height(200)
        scroller.set_propagate_natural_height(True)
        scroller.set_max_content_height(320)
        self.slot_list = Gtk.ListBox()
        self.slot_list.get_style_context().add_class("mx4-list")
        self.slot_list.connect("row-selected", self._on_row_selected)
        scroller.add(self.slot_list)
        right.pack_start(scroller, False, False, 0)

        editor, box = card()
        line = Gtk.Box(spacing=10)
        label_label = Gtk.Label(
            label="_Label", use_underline=True, xalign=0, width_chars=8
        )
        self.label_entry = Gtk.Entry()
        label_label.set_mnemonic_widget(self.label_entry)
        self.label_entry.connect("changed", self._on_label)
        self.icon_button = Gtk.Button()
        self.icon_button.set_tooltip_text("Change the icon")
        self.icon_button.connect("clicked", self._on_icon)
        line.pack_start(label_label, False, False, 0)
        line.pack_start(self.label_entry, True, True, 0)
        line.pack_start(self.icon_button, False, False, 0)
        box.pack_start(line, False, False, 0)

        line = Gtk.Box(spacing=10)
        line.pack_start(
            Gtk.Label(label="Action", xalign=0, width_chars=8), False, False, 0
        )
        kinds = Gtk.Box()
        kinds.get_style_context().add_class("linked")
        self.kind_buttons: dict[str, Gtk.ToggleButton] = {}
        for kind, text in KIND_LABELS:
            button = Gtk.ToggleButton(label=text)
            button.get_style_context().add_class("mx4-kind")
            button.connect("toggled", self._on_kind, kind)
            kinds.pack_start(button, True, True, 0)
            self.kind_buttons[kind] = button
        line.pack_start(kinds, True, True, 0)
        box.pack_start(line, False, False, 0)

        line = Gtk.Box(spacing=10)
        self.detail_title = Gtk.Label(xalign=0, width_chars=8)
        line.pack_start(self.detail_title, False, False, 0)
        self.detail = Gtk.Stack()
        line.pack_start(self.detail, True, True, 0)
        box.pack_start(line, False, False, 0)
        self._build_details()
        # A slot that opens a ring can show it around this one instead: its
        # slots fan out beside it and this ring stays open (a group).
        self.expand_check = Gtk.CheckButton(
            label="Show around this ring, next to the slot (a group)"
        )
        self.expand_check.set_no_show_all(True)
        self.expand_check.connect("toggled", self._on_expand)
        box.pack_start(self.expand_check, False, False, 0)
        self.hint = Gtk.Label(xalign=0, wrap=True)
        self.hint.get_style_context().add_class("mx4-dim")
        box.pack_start(self.hint, False, False, 0)
        right.pack_start(editor, False, False, 0)

    def _icon_button(self, icon: str, tip: str, step: int) -> Gtk.Button:
        button = Gtk.Button.new_from_icon_name(icon, Gtk.IconSize.BUTTON)
        button.set_tooltip_text(tip)
        button.connect("clicked", lambda *_: self._move(step))
        return button

    def _build_details(self) -> None:
        # Open app
        box = Gtk.Box(spacing=8)
        self.app_name = Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.END)
        choose = Gtk.Button(label="Choose…")
        choose.connect("clicked", lambda *_: self._choose_app())
        box.pack_start(self.app_name, True, True, 0)
        box.pack_start(choose, False, False, 0)
        self.detail.add_named(box, ACTION_APP)
        # Shortcut
        box = Gtk.Box(spacing=8)
        self.keys_label = Gtk.Label(xalign=0)
        self.keys_label.get_style_context().add_class("mx4-keycap")
        record = Gtk.Button(label="Record…")
        record.connect("clicked", lambda *_: self._record())
        box.pack_start(self.keys_label, False, False, 0)
        box.pack_start(Gtk.Box(), True, True, 0)
        box.pack_start(record, False, False, 0)
        self.detail.add_named(box, ACTION_SHORTCUT)
        # Media
        # Built-in: a group (Media, Screenshot), then one of its actions or
        # all of them as a ring.
        box = Gtk.Box(spacing=8)
        self.group_combo = Gtk.ComboBoxText()
        for group in GROUPS:
            self.group_combo.append(group.id, group.label)
        self.group_combo.connect("changed", self._on_group)
        self.builtin_combo = Gtk.ComboBoxText()
        self.builtin_combo.connect("changed", self._on_builtin)
        box.pack_start(self.group_combo, False, False, 0)
        box.pack_start(self.builtin_combo, True, True, 0)
        self.detail.add_named(box, ACTION_BUILTIN)
        # Command
        self.command_entry = Gtk.Entry(
            placeholder_text="A command, e.g. gnome-screenshot -i"
        )
        self.command_entry.connect("changed", self._on_command)
        self.detail.add_named(self.command_entry, ACTION_COMMAND)
        # Submenu
        self.submenu_combo = Gtk.ComboBoxText()
        self.submenu_combo.connect("changed", self._on_submenu)
        self.detail.add_named(self.submenu_combo, ACTION_SUBMENU)
        # A stack only switches to a child that is shown.
        for child in self.detail.get_children():
            child.show_all()

    # rings ---------------------------------------------------------------
    def _fill_ring_combo(self) -> None:
        self._updating = True
        self.ring_combo.remove_all()
        for ring_id in self.ctx.doc.ring_ids():
            if ring_id not in DYNAMIC_RINGS:  # filled when shown: nothing to edit
                self.ring_combo.append(ring_id, self.ctx.ring_label(ring_id))
        self.ring_combo.append(NEW_RING, "New ring…")
        self.ring_combo.set_active_id(self.ring_id)
        self._updating = False

    def show_ring(self, ring_id: str) -> None:
        """Edit ``ring_id`` (called by the App rings page too)."""
        doc = self.ctx.doc
        editable = doc.has_ring(ring_id) and ring_id not in DYNAMIC_RINGS
        self.ring_id = ring_id if editable else DEFAULT_RING
        self.ring = doc.ring(self.ring_id)
        has_icon = Gtk.IconTheme.get_default().has_icon
        if self.ring_id == DEFAULT_RING and not self.ring.slots:
            # Nothing configured yet: start from the ring the overlay shows.
            self.ring = builtin_ring(has_icon=has_icon)
        elif self.ring_id in BUILTIN_RINGS and not self.ring.slots:
            self.ring = builtin_sub_ring(self.ring_id, has_icon=has_icon)
        self._fill_ring_combo()
        # A built-in ring cannot be deleted, only reset to the built-in one.
        self.delete_ring_button.set_sensitive(
            self.ring_id != DEFAULT_RING
            and (self.ring_id not in BUILTIN_RINGS or doc.has_section(self.ring_id))
        )
        self._load_look()
        self._fill_slots()
        self._select(1 if self.ring.slots else 0)
        parent = self.get_parent()
        if isinstance(parent, Gtk.Stack):
            parent.set_visible_child(self)

    def _on_ring_combo(self, combo) -> None:
        if self._updating:
            return
        ring_id = combo.get_active_id()
        if ring_id == NEW_RING:
            ring_id = self._new_ring("More")
        if ring_id:
            self.show_ring(ring_id)

    def _new_ring(self, name: str) -> str:
        doc = self.ctx.doc
        ring_id = doc.new_ring_id(name)
        doc.set_ring(Ring(ring_id, center=Slot("center", "Back", "go-previous", "")))
        self.ctx.changed()
        self.ctx.rings_changed()
        return ring_id

    def _on_delete_ring(self, *_args) -> None:
        if self.ring_id == DEFAULT_RING:
            return
        apps = self.ctx.doc.apps_using(self.ring_id)
        builtin = self.ring_id in BUILTIN_RINGS
        text = ("Reset the %s?" if builtin else "Delete the %s?") % self.ctx.ring_label(
            self.ring_id
        )
        dialog = Gtk.MessageDialog(
            transient_for=self.get_toplevel(),
            modal=True,
            message_type=Gtk.MessageType.QUESTION,
            buttons=Gtk.ButtonsType.NONE,
            text=text,
        )
        if builtin:
            secondary = "It goes back to the one that comes with the ring."
        elif apps:
            secondary = "Apps that use it go back to the main ring."
        else:
            secondary = "Slots that open it as a submenu will do nothing."
        dialog.format_secondary_text(secondary)
        dialog.add_buttons(
            "Cancel",
            Gtk.ResponseType.CANCEL,
            "Reset" if builtin else "Delete",
            Gtk.ResponseType.OK,
        )
        dialog.get_widget_for_response(
            Gtk.ResponseType.OK
        ).get_style_context().add_class("destructive-action")
        if dialog.run() == Gtk.ResponseType.OK:
            self.ctx.doc.delete_ring(self.ring_id)
            self.ctx.changed()
            # A reset built-in ring stays on screen, now the built-in one.
            self.ring_id = self.ring_id if builtin else DEFAULT_RING
            self.ctx.rings_changed()
            self.show_ring(self.ring_id)
        dialog.destroy()

    def _on_try(self, *_args) -> None:
        self._commit()
        self.ctx.save_now()
        self.ctx.daemon.show_ring(self.ring_id)

    # look ----------------------------------------------------------------
    def _load_look(self) -> None:
        doc = self.ctx.doc
        self._updating = True
        self.opacity.set_value(
            max(20, min(100, doc.get_float("radial", "opacity", 82)))
        )
        self.size_combo.set_active_id(ring_size_of(doc.get("radial", "size", "")))
        self.dim.set_active(doc.get_bool("radial", "backdrop", True))
        self.icons_follow.set_active(
            doc.get_bool("radial", "icons_follow_opacity", True)
        )
        color = doc.get("radial", "icon_color", "").strip()
        rgba = Gdk.RGBA()
        if not (parse_color(color) and rgba.parse(color)):
            rgba.parse(self.ctx.accent or "#89b4fa")
        self.tint_button.set_rgba(rgba)
        self.tint_switch.set_active(parse_color(color) is not None)
        self.tint_button.set_sensitive(self.tint_switch.get_active())
        self._updating = False

    def _icon_color(self):
        """The [radial] icon_color in effect, or None."""
        if not self.tint_switch.get_active():
            return None
        c = self.tint_button.get_rgba()
        return "#%02x%02x%02x" % tuple(
            int(round(v * 255)) for v in (c.red, c.green, c.blue)
        )

    def _on_look(self, *_args) -> None:
        if self._updating:
            return
        doc = self.ctx.doc
        doc.set("radial", "opacity", int(self.opacity.get_value()))
        size = self.size_combo.get_active_id()
        if size in RING_SIZES:
            doc.set("radial", "size", size)
        doc.set("radial", "backdrop", self.dim.get_active())
        doc.set("radial", "icons_follow_opacity", self.icons_follow.get_active())
        tint_before = doc.get("radial", "icon_color", "")
        doc.set("radial", "icon_color", self._icon_color() or "")
        self.tint_button.set_sensitive(self.tint_switch.get_active())
        self.ctx.changed()
        if doc.get("radial", "icon_color", "") != tint_before:
            self._fill_slots()
            self._select(self.sel)
        else:
            self._refresh_preview()

    # slots ---------------------------------------------------------------
    def _all(self) -> list[Slot]:
        return [self.ring.center] + self.ring.slots

    def _summary(self, slot: Slot) -> str:
        app = self.ctx.apps.for_command(slot.command) if slot.command else None
        if slot.action == ACTION_SUBMENU and slot.expand:
            return "Shows the " + self.ctx.ring_label(slot.submenu) + " around"
        if slot.action == ACTION_SUBMENU:
            return "Opens the " + self.ctx.ring_label(slot.submenu)
        return describe(slot, app.name if app else None)

    def _fill_slots(self) -> None:
        self._updating = True
        for row in self.slot_list.get_children():
            self.slot_list.remove(row)
        for i, slot in enumerate(self._all()):
            row = Gtk.ListBoxRow()
            line = Gtk.Box(
                spacing=10, margin_start=8, margin_end=8, margin_top=4, margin_bottom=4
            )
            num = Gtk.Label(label="C" if i == 0 else str(i), width_chars=2)
            num.get_style_context().add_class("mx4-dim")
            line.pack_start(num, False, False, 0)
            line.pack_start(
                icon_image(slot.icon, 18, self._icon_color()), False, False, 0
            )
            name = Gtk.Label(
                label=slot.label,
                xalign=0,
                width_chars=16,
                max_width_chars=16,
                ellipsize=Pango.EllipsizeMode.END,
            )
            line.pack_start(name, False, False, 0)
            summary = self._summary(slot)
            what = Gtk.Label(
                label=("Center: " + summary) if i == 0 else summary,
                xalign=0,
                ellipsize=Pango.EllipsizeMode.END,
            )
            what.get_style_context().add_class("mx4-dim")
            line.pack_start(what, True, True, 0)
            row.add(line)
            self.slot_list.add(row)
        self.slot_list.show_all()
        self._updating = False

    def _select(self, index: int) -> None:
        index = max(0, min(index, len(self.ring.slots)))
        self.sel = index
        row = self.slot_list.get_row_at_index(index)
        if row is not None and self.slot_list.get_selected_row() is not row:
            self._updating = True
            self.slot_list.select_row(row)
            self._updating = False
        self._load_editor()
        self._refresh_preview()

    def _on_row_selected(self, _listbox, row) -> None:
        if self._updating or row is None:
            return
        self._select(row.get_index())

    def _refresh_preview(self) -> None:
        self.preview.update(
            self.ring,
            self.sel,
            self.opacity.get_value() / 100.0,
            self.dim.get_active(),
            self.ctx.accent,
            self._icon_color(),
        )

    def _commit(self, refresh_list: bool = True) -> None:
        """Store the edited ring and schedule a save."""
        self.ctx.doc.set_ring(self.ring)
        self.ctx.changed()
        if refresh_list:
            self._fill_slots()
            self._select(self.sel)
        else:
            self._refresh_preview()

    def _move(self, step: int) -> None:
        i = self.sel - 1
        j = i + step
        slots = self.ring.slots
        if self.sel == 0 or not (0 <= j < len(slots)):
            return
        slots[i], slots[j] = slots[j], slots[i]
        self.sel = j + 1
        self._commit()

    def _on_add(self, *_args) -> None:
        taken = {s.id for s in self.ring.slots}
        n = len(self.ring.slots) + 1
        while "slot%d" % n in taken:
            n += 1
        slot = Slot("slot%d" % n, "New slot", "list-add", "")
        at = self.sel if self.sel > 0 else len(self.ring.slots)
        self.ring.slots.insert(at, slot)
        self.sel = at + 1
        self._commit()
        self.label_entry.grab_focus()

    def _on_remove(self, *_args) -> None:
        if self.sel == 0:
            return
        del self.ring.slots[self.sel - 1]
        self.sel = min(self.sel, len(self.ring.slots))
        self._commit()

    # editor --------------------------------------------------------------
    def _current(self) -> Slot:
        return self._all()[self.sel]

    def _kind(self, slot: Slot) -> str:
        """The action as the editor shows it: a command that just starts an
        installed app (``kitty``, a flatpak launcher) counts as Open app, and
        opening a built-in ring (Media controls, Screenshot) counts as Built-in."""
        kind = slot.action
        if kind == ACTION_SUBMENU and slot.submenu.strip() in BUILTIN_RINGS:
            return ACTION_BUILTIN
        if kind == ACTION_COMMAND and slot.command.strip():
            if self.ctx.apps.for_command(slot.command) is not None:
                return ACTION_APP
        return kind

    def _load_editor(self) -> None:
        slot = self._current()
        self._updating = True
        self.label_entry.set_text(slot.label)
        self.icon_button.set_image(icon_image(slot.icon, 20, self._icon_color()))
        kind = self._kind(slot)
        for name, button in self.kind_buttons.items():
            button.set_active(name == kind)
        self.detail.set_visible_child_name(kind)
        titles = {
            ACTION_APP: "App",
            ACTION_SHORTCUT: "Keys",
            ACTION_BUILTIN: "Built-in",
            ACTION_COMMAND: "Command",
            ACTION_SUBMENU: "Ring",
        }
        self.detail_title.set_text(titles[kind])
        app = self.ctx.apps.for_command(slot.command) if slot.command else None
        self.app_name.set_text(app.name if app else (slot.command or "No app chosen"))
        keys = shortcut_of(slot.command) if kind == ACTION_SHORTCUT else ""
        self.keys_label.set_text(shortcut_label(keys) if keys else "Not set")
        group = self._group_of(slot) or MEDIA_GROUP
        self.group_combo.set_active_id(group.id)
        self._fill_builtin(group, slot)
        if self.command_entry.get_text() != slot.command:
            self.command_entry.set_text(slot.command if kind == ACTION_COMMAND else "")
        self.submenu_combo.remove_all()
        for ring_id in self.ctx.doc.submenu_targets(self.ring_id):
            self.submenu_combo.append(ring_id, self.ctx.ring_label(ring_id))
        self.submenu_combo.append(NEW_RING, "New ring…")
        if slot.submenu:
            self.submenu_combo.set_active_id(slot.submenu)
        hint = group.hint if kind == ACTION_BUILTIN else HINTS[kind]
        if self.sel == 0 and self.ring_id != DEFAULT_RING:
            hint += (
                " Opened from another ring, the center goes back; this action is"
                " used when the ring opens on its own (a hold, or an app's ring)."
            )
        self.hint.set_text(hint)
        # Any slot (not the center) that opens a ring can be a group.
        can_expand = self.sel > 0 and bool(slot.submenu.strip())
        self.expand_check.set_visible(can_expand)
        self.expand_check.set_active(can_expand and slot.expand)
        self.left_button.set_sensitive(self.sel > 1)
        self.right_button.set_sensitive(0 < self.sel < len(self.ring.slots))
        self.remove_button.set_sensitive(self.sel > 0)
        self._updating = False

    def _on_expand(self, check) -> None:
        if self._updating:
            return
        self._current().expand = check.get_active()
        self._commit()

    def _on_label(self, entry) -> None:
        if self._updating:
            return
        self._current().label = entry.get_text()
        self._commit(refresh_list=False)
        row = self.slot_list.get_row_at_index(self.sel)
        if row is not None:
            labels = row.get_child().get_children()
            labels[2].set_text(entry.get_text())

    def _on_icon(self, *_args) -> None:
        icon = dialogs.choose_icon(self.get_toplevel(), self._current().icon)
        if icon:
            self._current().icon = icon
            self._commit()

    def _on_kind(self, button, kind: str) -> None:
        if self._updating:
            return
        slot = self._current()
        if not button.get_active():
            # Keep exactly one pressed: re-press the current kind.
            if kind == self._kind(slot):
                self._load_editor()
            return
        if kind == self._kind(slot):
            return
        old_command, old_submenu = slot.command, slot.submenu
        slot.submenu = ""
        ok = True
        if kind == ACTION_APP:
            ok = self._choose_app()
        elif kind == ACTION_SHORTCUT:
            ok = self._record()
        elif kind == ACTION_BUILTIN:
            # All media controls by default: the Media controls ring.
            self._use_group(slot, MEDIA_GROUP)
        elif kind == ACTION_COMMAND:
            slot.command = ""
        elif kind == ACTION_SUBMENU:
            # Never a built-in ring: the slot would show as Built-in at once.
            others = self.ctx.doc.submenu_targets(self.ring_id)
            slot.submenu = others[0] if others else self._new_ring(slot.label or "More")
            slot.command = ""
        if not ok:
            slot.command, slot.submenu = old_command, old_submenu
            self._load_editor()
            return
        self._commit()
        if kind == ACTION_COMMAND:
            self.command_entry.grab_focus()

    def _choose_app(self) -> bool:
        slot = self._current()
        old = self.ctx.apps.for_command(slot.command) if slot.command else None
        app = dialogs.choose_app(self.get_toplevel(), self.ctx.apps)
        if app is None:
            return False
        default_labels = {"", "New slot", "Custom"} | ({old.name} if old else set())
        if slot.label in default_labels or slot.label.startswith("Slot "):
            slot.label = app.name
        if app.icon and (
            slot.icon in ("list-add", "application-x-executable")
            or (old is not None and slot.icon == old.icon)
        ):
            slot.icon = app.icon
        slot.command = app_command(app.id)
        slot.submenu = ""
        if self._current().action == ACTION_APP:
            self._commit()
        return True

    def _record(self) -> bool:
        slot = self._current()
        current = shortcut_of(slot.command) if slot.action == ACTION_SHORTCUT else ""
        keys = dialogs.record_shortcut(self.get_toplevel(), current)
        if not keys:
            return False
        slot.command = shortcut_command(keys)
        slot.submenu = ""
        if slot.icon in ("list-add", "application-x-executable"):
            slot.icon = "input-keyboard"
        self._commit()
        return True

    # built-in actions -------------------------------------------------------
    def _group_of(self, slot: Slot) -> Optional[ActionGroup]:
        """The built-in group a slot uses (its ring or one of its actions)."""
        if slot.submenu.strip() in BUILTIN_RINGS:
            return group_by_id(slot.submenu.strip())
        found = builtin_of(slot.command)
        return found[0] if found else None

    def _fill_builtin(self, group: ActionGroup, slot: Slot) -> None:
        self.builtin_combo.remove_all()
        self.builtin_combo.append(ALL_ACTIONS, group.ring_label)
        for key, text in group.actions.items():
            self.builtin_combo.append(key, text)
        found = builtin_of(slot.command)
        if slot.submenu.strip() == group.id or not found or found[0] is not group:
            self.builtin_combo.set_active_id(ALL_ACTIONS)
        else:
            self.builtin_combo.set_active_id(found[1])

    def _use_group(
        self, slot: Slot, group: ActionGroup, previous: Optional[ActionGroup] = None
    ) -> None:
        """Point a slot at a group's ring, renaming it if it had a stock name."""
        slot.command, slot.submenu = "", group.id
        stock_labels = {"", "New slot", "Custom"}
        if previous is not None:
            stock_labels.add(previous.slot_label)
        if slot.label in stock_labels or slot.label.startswith("Slot "):
            slot.label = group.slot_label
        stock_icons = {"list-add", "application-x-executable"}
        if previous is not None:
            stock_icons.update(previous.slot_icons)
        if slot.icon in stock_icons:
            theme = Gtk.IconTheme.get_default()
            slot.icon = next(
                (icon for icon in group.slot_icons if theme.has_icon(icon)),
                group.slot_icons[0],
            )

    def _on_group(self, combo) -> None:
        group = group_by_id(combo.get_active_id() or "")
        if self._updating or group is None:
            return
        slot = self._current()
        previous = self._group_of(slot)
        if group is previous:
            return
        self._use_group(slot, group, previous)
        self._commit()

    def _on_builtin(self, combo) -> None:
        action = combo.get_active_id()
        group = group_by_id(self.group_combo.get_active_id() or "")
        if self._updating or action is None or group is None:
            return
        slot = self._current()
        if action == ALL_ACTIONS:
            slot.command, slot.submenu = "", group.id
        else:
            slot.command, slot.submenu = builtin_command(group, action), ""
        self._commit()

    def _on_command(self, entry) -> None:
        if self._updating:
            return
        slot = self._current()
        slot.command = entry.get_text()
        slot.submenu = ""
        # Typing may turn it into another kind (e.g. "mx4-keys ..."): only
        # refresh the list and preview, keep the editor as it is.
        self._commit(refresh_list=False)
        row = self.slot_list.get_row_at_index(self.sel)
        if row is not None:
            labels = row.get_child().get_children()
            labels[3].set_text(self._summary(slot))

    def _on_submenu(self, combo) -> None:
        if self._updating:
            return
        ring_id: Optional[str] = combo.get_active_id()
        if ring_id == NEW_RING:
            ring_id = self._new_ring(self._current().label or "More")
        if ring_id:
            self._current().submenu = ring_id
            self._current().command = ""
            self._commit()

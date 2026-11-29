"""Dialogs: choose an app, record a shortcut, choose an icon, pick a window."""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Optional

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, Gio, GLib, Gtk  # noqa: E402

from .apps import App, AppIndex  # noqa: E402
from .model import shortcut_label  # noqa: E402
from .widgets import icon_image  # noqa: E402


def choose_app(parent: Gtk.Window, index: AppIndex) -> Optional[App]:
    """A searchable list of installed apps; returns the chosen one."""
    dialog = Gtk.Dialog(title="Choose an app", transient_for=parent, modal=True)
    dialog.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Choose", Gtk.ResponseType.OK)
    dialog.set_default_size(420, 520)
    ok_button = dialog.get_widget_for_response(Gtk.ResponseType.OK)
    ok_button.get_style_context().add_class("suggested-action")
    ok_button.set_sensitive(False)
    box = dialog.get_content_area()
    box.set_spacing(8)
    box.set_border_width(12)
    search = Gtk.SearchEntry(placeholder_text="Search apps")
    box.pack_start(search, False, False, 0)
    scroller = Gtk.ScrolledWindow(vexpand=True)
    scroller.set_shadow_type(Gtk.ShadowType.IN)
    listbox = Gtk.ListBox()
    listbox.get_style_context().add_class("mx4-list")
    scroller.add(listbox)
    box.pack_start(scroller, True, True, 0)
    rows: dict[Gtk.ListBoxRow, App] = {}
    for app in index.apps:
        row = Gtk.ListBoxRow()
        line = Gtk.Box(spacing=10, margin=6)
        line.pack_start(icon_image(app.icon, 24), False, False, 0)
        line.pack_start(Gtk.Label(label=app.name, xalign=0), True, True, 0)
        row.add(line)
        listbox.add(row)
        rows[row] = app

    def visible(row) -> bool:
        text = search.get_text().strip().lower()
        return (
            not text or text in rows[row].name.lower() or text in rows[row].id.lower()
        )

    listbox.set_filter_func(visible)
    search.connect("search-changed", lambda *_: listbox.invalidate_filter())
    listbox.connect(
        "row-selected", lambda _lb, row: ok_button.set_sensitive(row is not None)
    )
    listbox.connect("row-activated", lambda *_: dialog.response(Gtk.ResponseType.OK))
    dialog.show_all()
    chosen = None
    if dialog.run() == Gtk.ResponseType.OK and listbox.get_selected_row() is not None:
        chosen = rows[listbox.get_selected_row()]
    dialog.destroy()
    return chosen


_MODIFIERS = (
    (Gdk.ModifierType.CONTROL_MASK, "ctrl"),
    (Gdk.ModifierType.MOD1_MASK, "alt"),
    (Gdk.ModifierType.SHIFT_MASK, "shift"),
    (Gdk.ModifierType.SUPER_MASK, "super"),
)
_MODIFIER_KEYS = {
    "Control_L",
    "Control_R",
    "Shift_L",
    "Shift_R",
    "Alt_L",
    "Alt_R",
    "Super_L",
    "Super_R",
    "Meta_L",
    "Meta_R",
    "ISO_Level3_Shift",
    "Caps_Lock",
    "Num_Lock",
}


def event_keys(event) -> Optional[str]:
    """xdotool key names for a key press (``ctrl+alt+p``), or None for a modifier.

    The key is named by its unshifted symbol on the current layout, so Shift+1
    is ``shift+1`` rather than ``exclam``, like the shortcut the user pressed.
    """
    keymap = Gdk.Keymap.get_for_display(Gdk.Display.get_default())
    ok, keyval, *_ = keymap.translate_keyboard_state(
        event.hardware_keycode, 0, event.group
    )
    if not ok:
        keyval = event.keyval
    name = Gdk.keyval_name(Gdk.keyval_to_lower(keyval))
    if not name or name in _MODIFIER_KEYS:
        return None
    state = event.state & Gtk.accelerator_get_default_mod_mask()
    mods = [label for mask, label in _MODIFIERS if state & mask]
    return "+".join(mods + [name])


def record_shortcut(parent: Gtk.Window, current: str = "") -> Optional[str]:
    """Wait for a key combination; returns xdotool keys or None if cancelled."""
    dialog = Gtk.Dialog(title="Record a shortcut", transient_for=parent, modal=True)
    dialog.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Use", Gtk.ResponseType.OK)
    use = dialog.get_widget_for_response(Gtk.ResponseType.OK)
    use.get_style_context().add_class("suggested-action")
    use.set_sensitive(bool(current))
    box = dialog.get_content_area()
    box.set_spacing(12)
    box.set_border_width(18)
    box.pack_start(
        Gtk.Label(
            label="Press the keys the app uses, for example Ctrl+Shift+P.", xalign=0
        ),
        False,
        False,
        0,
    )
    shown = Gtk.Label(label=shortcut_label(current) if current else "Waiting for keys…")
    shown.get_style_context().add_class("mx4-page-title")
    box.pack_start(shown, False, False, 6)
    state = {"keys": current}

    def on_key(_widget, event) -> bool:
        keys = event_keys(event)
        if keys is None:
            return True
        state["keys"] = keys
        shown.set_text(shortcut_label(keys))
        use.set_sensitive(True)
        return True  # swallow it, even Escape and Return

    dialog.connect("key-press-event", on_key)
    dialog.show_all()
    result = dialog.run()
    dialog.destroy()
    return state["keys"] if result == Gtk.ResponseType.OK and state["keys"] else None


def choose_icon(parent: Gtk.Window, current: str) -> Optional[str]:
    """Cinnamon's icon chooser (XApp) when installed, else a name entry."""
    try:
        gi.require_version("XApp", "1.0")
        from gi.repository import XApp

        chooser = XApp.IconChooserDialog()
        chooser.set_transient_for(parent)
        response = chooser.run_with_icon(current) if current else chooser.run()
        icon = chooser.get_icon_string() if response == Gtk.ResponseType.OK else None
        chooser.destroy()
        return icon or None
    except (ImportError, ValueError):
        pass
    dialog = Gtk.Dialog(title="Icon", transient_for=parent, modal=True)
    dialog.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Use", Gtk.ResponseType.OK)
    box = dialog.get_content_area()
    box.set_border_width(12)
    box.set_spacing(8)
    box.pack_start(
        Gtk.Label(label="Icon name from your theme, or an image file:", xalign=0),
        False,
        False,
        0,
    )
    entry = Gtk.Entry(text=current, activates_default=True)
    box.pack_start(entry, False, False, 0)
    dialog.set_default_response(Gtk.ResponseType.OK)
    dialog.show_all()
    result = dialog.run()
    icon = entry.get_text().strip()
    dialog.destroy()
    return icon if result == Gtk.ResponseType.OK and icon else None


_WM_CLASS = re.compile(r'"([^"]*)"')


def pick_window(on_done: Callable[[list[str]], None]) -> bool:
    """Let the user click a window; ``on_done`` gets its class names (or [])."""

    def run(argv, then) -> None:
        try:
            proc = Gio.Subprocess.new(argv, Gio.SubprocessFlags.STDOUT_PIPE)
        except GLib.Error:
            on_done([])
            return

        def finished(p, result) -> None:
            try:
                _, out, _ = p.communicate_utf8_finish(result)
            except GLib.Error:
                out = ""
            then(out or "")

        proc.communicate_utf8_async(None, None, finished)

    def got_window(out: str) -> None:
        window = out.strip().splitlines()[-1] if out.strip() else ""
        if not window.isdigit():
            on_done([])
            return
        run(["xprop", "-id", window, "WM_CLASS"], got_class)

    def got_class(out: str) -> None:
        names = []
        for name in _WM_CLASS.findall(out):
            low = name.strip().lower()
            if low and low not in names:
                names.append(low)
        on_done(names)

    if (
        GLib.find_program_in_path("xdotool") is None
        or GLib.find_program_in_path("xprop") is None
    ):
        return False
    run(["xdotool", "selectwindow"], got_window)
    return True

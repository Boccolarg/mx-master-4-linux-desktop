"""The settings window's view of config.ini: rings, app rings, other keys.

No GTK in here, so it is unit-tested like the daemon. The file is the one the
daemon (mx4d.config) and the overlay (MenuConfig.cpp) read: values are kept
verbatim (no ``%`` interpolation), sections and keys this window does not know
are kept, and every save goes through a temp file and a rename.

A ring is ``[radial]`` (id ``default``) or ``[radial:<id>]``::

    style = media                                  (media rings only)
    center/label, center/icon, center/command, center/submenu
    count = N
    1/id, 1/label, 1/icon, 1/command, 1/submenu   ... up to N
    1/expand = true          (a submenu slot shown as a group: its ring's
                              slots fan out around this ring beside it)

A slot's action is stored as a command line (no shell) or a ``submenu``; the
window shows it as one of the ACTION_* kinds below. Built-in actions come in
groups (GROUPS: media, screenshot), each run by its shipped helper and each with
a built-in ring of the same id, used until the file has a ``[radial:<id>]``.
Groups: media, screenshot, window, power, workspaces.
"""

from __future__ import annotations

import os
import re
import shlex
from dataclasses import dataclass, field
from typing import Optional

from ..config import CONFIG_PATH, MEDIA_RING, _new_parser, write_parser_atomically

DEFAULT_RING = "default"

# [radial] size: the ring's share of the height of the screen it opens on
# (common/RingSize.h); a number is a percentage. medium is the default.
RING_SIZES = {
    "small": "Small",
    "medium": "Medium",
    "large": "Large",
    "extra-large": "Extra large",
}
DEFAULT_RING_SIZE = "medium"


def ring_size_of(value: str) -> str:
    """The RING_SIZES key a [radial] size value means (a number: "custom")."""
    v = value.strip().lower()
    if v in ("", "auto"):
        return DEFAULT_RING_SIZE
    if v in ("xlarge", "extra large"):
        return "extra-large"
    return v if v in RING_SIZES else "custom"


MEDIA_STYLE = "media"
# A Window switcher ring: its slots are the windows open when it is shown.
WINDOWS_STYLE = "windows"
APP_RINGS_SECTION = "app_rings"

ACTION_APP = "app"
ACTION_SHORTCUT = "shortcut"
ACTION_BUILTIN = "builtin"
ACTION_COMMAND = "command"
ACTION_SUBMENU = "submenu"
ACTIONS = (
    ACTION_APP,
    ACTION_SHORTCUT,
    ACTION_BUILTIN,
    ACTION_COMMAND,
    ACTION_SUBMENU,
)

# Media actions run the shipped mx4-media helper (MPRIS and the sound server,
# no playerctl), or inside the overlay in a media ring. Keep in step with
# mediaVerbs() in common/DesktopDefaults.h and packaging/bin/mx4-media.
MEDIA_ACTIONS = {
    "play-pause": "Play or pause",
    "next": "Next track",
    "previous": "Previous track",
    "forward": "Forward 10 seconds",
    "rewind": "Back 10 seconds",
    "volume-up": "Volume up",
    "volume-down": "Volume down",
    "mute": "Mute or unmute",
    "raise": "Show the player",
}
# Older spellings the helper still accepts.
_MEDIA_ALIASES = {"toggle": "play-pause", "prev": "previous"}
MEDIA_PROGRAMS = ("mx4-media", "mx4-playpause")

# Screenshot actions run the shipped mx4-screenshot helper (the desktop's own
# screenshot tool). Keep in step with screenshotVerbs() in
# common/DesktopDefaults.h and packaging/bin/mx4-screenshot.
SCREENSHOT_RING = "screenshot"
SCREENSHOT_ACTIONS = {
    "area": "Area, saved",
    "window": "Window, saved",
    "screen": "Screen, saved",
    "area-copy": "Area, copied",
    "window-copy": "Window, copied",
    "screen-copy": "Screen, copied",
    "timer": "Screen in 5 seconds",
    "tool": "Screenshot app",
    "folder": "Open the screenshots folder",
}


@dataclass(frozen=True)
class ActionGroup:
    """A group of built-in actions: its helper, its actions and its ring."""

    id: str  # also the id of its built-in ring
    label: str  # "Media"
    programs: tuple[str, ...]  # the first is the one written
    actions: dict  # action -> label, in menu order
    default_action: str  # what the bare helper does
    ring_label: str  # the "every action" choice: opens the ring
    slot_label: str  # a new slot's label
    slot_icons: tuple[str, ...]  # a new slot's icon: the first the theme has
    hint: str
    aliases: dict = field(default_factory=dict)


MEDIA_GROUP = ActionGroup(
    id=MEDIA_RING,
    label="Media",
    programs=MEDIA_PROGRAMS,
    actions=MEDIA_ACTIONS,
    default_action="play-pause",
    ring_label="All media controls (a ring)",
    slot_label="Media",
    slot_icons=("applications-multimedia", "multimedia-player"),
    hint="Controls whatever is playing, even when it is not focused. The media "
    "controls ring stays open between actions.",
    aliases=_MEDIA_ALIASES,
)
SCREENSHOT_GROUP = ActionGroup(
    id=SCREENSHOT_RING,
    label="Screenshot",
    programs=("mx4-screenshot",),
    actions=SCREENSHOT_ACTIONS,
    default_action="area",
    ring_label="All screenshot actions (a ring)",
    slot_label="Screenshot",
    slot_icons=(
        "org.gnome.Screenshot",
        "applets-screenshooter",
        "accessories-screenshot",
        "spectacle",
    ),
    hint="Uses your desktop's screenshot tool. Saved shots go to its folder, "
    "and a notification opens them.",
)
# Window actions run the shipped mx4-window helper on the window the ring was
# opened over. Keep in step with windowVerbs() in common/DesktopDefaults.h and
# packaging/bin/mx4-window.
WINDOW_RING = "window"
WINDOW_ACTIONS = {
    "maximize": "Maximize or restore",
    "minimize": "Minimize",
    "close": "Close",
    "tile-left": "Left half",
    "tile-right": "Right half",
    "tile-up": "Top half",
    "tile-down": "Bottom half",
    "above": "Keep on top, or stop",
    "fullscreen": "Fullscreen, or leave it",
    "center": "Center on the screen",
    "next-monitor": "Move to the next monitor",
}
WINDOW_GROUP = ActionGroup(
    id=WINDOW_RING,
    label="Window",
    programs=("mx4-window",),
    actions=WINDOW_ACTIONS,
    default_action="maximize",
    ring_label="All window actions (a ring)",
    slot_label="Window",
    slot_icons=("preferences-system-windows", "window-duplicate"),
    hint="Acts on the window the ring was opened over, with your desktop's own "
    "window shortcuts where it has them.",
)
# Power actions run the shipped mx4-power helper; log out, restart and shut
# down always ask first. Keep in step with powerVerbs() in
# common/DesktopDefaults.h and packaging/bin/mx4-power.
POWER_RING = "power"
POWER_ACTIONS = {
    "lock": "Lock the screen",
    "screen-off": "Turn the screen off",
    "suspend": "Suspend",
    "logout": "Log out (asks first)",
    "reboot": "Restart (asks first)",
    "shutdown": "Shut down (asks first)",
    "switch-user": "Switch user",
}
POWER_GROUP = ActionGroup(
    id=POWER_RING,
    label="Power",
    programs=("mx4-power",),
    actions=POWER_ACTIONS,
    default_action="lock",
    ring_label="All power actions (a ring)",
    slot_label="Power",
    slot_icons=("system-shutdown", "system-log-out"),
    hint="Log out, restart and shut down always ask first, with your desktop's "
    "own dialog.",
)

# Workspace actions run the shipped mx4-workspace helper. Keep in step with
# workspaceVerbs() in common/DesktopDefaults.h and packaging/bin/mx4-workspace.
WORKSPACE_RING = "workspaces"
WORKSPACE_ACTIONS = {
    "left": "Workspace on the left",
    "right": "Workspace on the right",
    "move-left": "Take the window to the left workspace",
    "move-right": "Take the window to the right workspace",
    "overview": "All workspaces (overview)",
    "windows": "All windows of this workspace",
    "new": "New workspace",
    "desktop": "Show the desktop, or the windows again",
}
WORKSPACE_GROUP = ActionGroup(
    id=WORKSPACE_RING,
    label="Workspaces",
    programs=("mx4-workspace",),
    actions=WORKSPACE_ACTIONS,
    default_action="overview",
    ring_label="All workspace actions (a ring)",
    slot_label="Workspaces",
    slot_icons=(
        "preferences-desktop-workspaces",
        "virtual-desktops",
        "workspace-switcher",
    ),
    hint="Uses your desktop's own workspace actions and shortcuts.",
)
# The Window switcher: filled, each time it opens, with the windows on this
# workspace and monitor (the overlay's OpenWindows.h); picking one switches to
# it. No actions of its own, only the ring. Keep the id in step with
# kOpenWindowsRing in common/DesktopDefaults.h.
OPEN_WINDOWS_RING = "open-windows"
OPEN_WINDOWS_GROUP = ActionGroup(
    id=OPEN_WINDOWS_RING,
    label="Open windows",
    programs=(),
    actions={},
    default_action="",
    ring_label="Every window here (a ring)",
    slot_label="Windows",
    slot_icons=("view-multiple-objects", "preferences-system-windows"),
    hint="Shows the windows open on this workspace and screen when the ring "
    "opens; pick one to switch to it, middle-click one to close it. The dot "
    "marks the one you are in.",
)
GROUPS = (
    MEDIA_GROUP,
    SCREENSHOT_GROUP,
    WINDOW_GROUP,
    OPEN_WINDOWS_GROUP,
    POWER_GROUP,
    WORKSPACE_GROUP,
)
BUILTIN_RINGS = tuple(group.id for group in GROUPS)
# Rings filled when they are shown: nothing to edit in them.
DYNAMIC_RINGS = (OPEN_WINDOWS_RING,)

_SLOT_KEY = re.compile(r"^(\d+)/")


@dataclass
class Slot:
    """One ring slot, or a ring's center."""

    id: str = ""
    label: str = ""
    icon: str = "application-x-executable"
    command: str = ""
    submenu: str = ""
    # A submenu slot whose ring fans out around this ring (a group) instead of
    # replacing it.
    expand: bool = False

    @property
    def action(self) -> str:
        return classify(self.command, self.submenu)


@dataclass
class Ring:
    """A ring: its center plus its slots, clockwise from 12 o'clock."""

    id: str
    center: Slot = field(default_factory=Slot)
    slots: list[Slot] = field(default_factory=list)
    # "media" for a media ring (track, volume gauge, stays open), else "".
    style: str = ""


def section_for(ring_id: str) -> str:
    return "radial" if ring_id in ("", DEFAULT_RING) else "radial:" + ring_id


def argv_of(command: str) -> list[str]:
    """Split a command like the overlay does (quotes group, no shell)."""
    try:
        return shlex.split(command)
    except ValueError:
        return command.split()


def classify(command: str, submenu: str = "") -> str:
    """The kind of action a slot's command is, for the editor."""
    if submenu.strip():
        return ACTION_SUBMENU
    argv = argv_of(command)
    if not argv:
        return ACTION_COMMAND
    program = os.path.basename(argv[0])
    if program == "mx4-keys" and len(argv) > 1:
        return ACTION_SHORTCUT
    if builtin_of(command) is not None:
        return ACTION_BUILTIN
    if program == "gtk-launch" and len(argv) == 2:
        return ACTION_APP
    return ACTION_COMMAND


# -- actions <-> commands ----------------------------------------------------
def app_command(desktop_id: str) -> str:
    """Launch an installed app the way the menu does (its .desktop entry)."""
    app = desktop_id[:-8] if desktop_id.endswith(".desktop") else desktop_id
    return "gtk-launch " + shlex.quote(app)


def app_of(command: str) -> Optional[str]:
    """The .desktop id a gtk-launch command starts, if it is one."""
    argv = argv_of(command)
    if len(argv) == 2 and os.path.basename(argv[0]) == "gtk-launch":
        return argv[1] if argv[1].endswith(".desktop") else argv[1] + ".desktop"
    return None


def group_by_id(group_id: str) -> Optional[ActionGroup]:
    return next((g for g in GROUPS if g.id == group_id), None)


def builtin_of(command: str) -> Optional[tuple[ActionGroup, str]]:
    """The group and action a helper command runs, if it is one."""
    argv = argv_of(command)
    if not argv or len(argv) > 2:
        return None
    program = os.path.basename(argv[0])
    for group in GROUPS:
        if program in group.programs:
            action = argv[1] if len(argv) == 2 else group.default_action
            action = group.aliases.get(action, action)
            return (group, action) if action in group.actions else None
    return None


def builtin_command(group: ActionGroup, action: str) -> str:
    return group.programs[0] + " " + action


def media_command(action: str) -> str:
    return builtin_command(MEDIA_GROUP, action)


def media_of(command: str) -> str:
    found = builtin_of(command)
    return found[1] if found and found[0] is MEDIA_GROUP else "play-pause"


def screenshot_command(action: str) -> str:
    return builtin_command(SCREENSHOT_GROUP, action)


def window_command(action: str) -> str:
    return builtin_command(WINDOW_GROUP, action)


def power_command(action: str) -> str:
    return builtin_command(POWER_GROUP, action)


def workspace_command(action: str) -> str:
    return builtin_command(WORKSPACE_GROUP, action)


_MODIFIER_NAMES = {
    "ctrl": "Ctrl",
    "control": "Ctrl",
    "shift": "Shift",
    "alt": "Alt",
    "super": "Super",
    "meta": "Meta",
}


def shortcut_command(keys: str) -> str:
    """``mx4-keys`` command for xdotool key names, e.g. ``ctrl+alt+p``."""
    return "mx4-keys " + " ".join(shlex.quote(k) for k in keys.split())


def shortcut_of(command: str) -> str:
    """The xdotool keys an ``mx4-keys`` command sends (``ctrl+alt+p``)."""
    argv = argv_of(command)
    return " ".join(argv[1:]) if len(argv) > 1 else ""


def shortcut_label(keys: str) -> str:
    """Human form of xdotool keys: ``ctrl+shift+p`` -> ``Ctrl+Shift+P``."""
    chords = []
    for chord in keys.split():
        parts = []
        for part in chord.split("+"):
            low = part.lower()
            if low in _MODIFIER_NAMES:
                parts.append(_MODIFIER_NAMES[low])
            elif len(part) == 1:
                parts.append(part.upper())
            else:
                parts.append(part[:1].upper() + part[1:])
        chords.append("+".join(parts))
    return " ".join(chords)


def describe(slot: Slot, app_name: Optional[str] = None) -> str:
    """One line saying what a slot does, for lists."""
    action = slot.action
    if action == ACTION_SUBMENU and slot.expand:
        if slot.submenu.strip() == MEDIA_RING:
            return "Shows the media controls around the ring"
        if slot.submenu.strip() == OPEN_WINDOWS_RING:
            return "Shows the open windows around the ring"
        return "Shows the %s ring around this one" % slot.submenu
    if action == ACTION_SUBMENU and slot.submenu.strip() == MEDIA_RING:
        return "Opens the media controls"
    if action == ACTION_SUBMENU and slot.submenu.strip() == OPEN_WINDOWS_RING:
        return "Opens the Window switcher"
    if action == ACTION_SUBMENU:
        return "Opens the %s ring" % slot.submenu
    if action == ACTION_SHORTCUT:
        return "Sends " + shortcut_label(shortcut_of(slot.command))
    if action == ACTION_BUILTIN:
        group, verb = builtin_of(slot.command)
        return group.actions[verb]
    if action == ACTION_APP:
        return "Opens " + (app_name or app_of(slot.command) or "an app")
    if not slot.command.strip():
        return "Does nothing"
    if app_name:
        return "Opens " + app_name
    return "Runs " + slot.command.strip()


# -- the document ------------------------------------------------------------
class SettingsDoc:
    """config.ini, read once and saved whole (unknown keys are kept)."""

    def __init__(self, path: str = CONFIG_PATH) -> None:
        self.path = path
        self.parser = _new_parser()
        self.reload()

    def reload(self) -> None:
        parser = _new_parser()
        if os.path.exists(self.path):
            parser.read(self.path, encoding="utf-8")
        self.parser = parser

    def save(self) -> None:
        write_parser_atomically(self.parser, self.path)

    # generic keys ------------------------------------------------------------
    def get(self, section: str, key: str, fallback: str = "") -> str:
        return self.parser.get(section, key, fallback=fallback)

    def get_bool(self, section: str, key: str, fallback: bool) -> bool:
        value = self.get(section, key, "").strip().lower()
        if not value:
            return fallback
        return value in ("1", "true", "yes", "on")

    def get_float(self, section: str, key: str, fallback: float) -> float:
        try:
            return float(self.get(section, key, ""))
        except ValueError:
            return fallback

    def set(self, section: str, key: str, value) -> None:
        if not self.parser.has_section(section):
            self.parser.add_section(section)
        if isinstance(value, bool):
            value = "true" if value else "false"
        self.parser.set(section, key, str(value))

    # rings -------------------------------------------------------------------
    def ring_ids(self) -> list[str]:
        """``default``, then the built-in rings (always there), then every
        other ``[radial:<id>]`` in file order."""
        ids = [DEFAULT_RING, *BUILTIN_RINGS]
        for section in self.parser.sections():
            ring_id = section[7:] if section.startswith("radial:") else ""
            if ring_id and ring_id not in ids:
                ids.append(ring_id)
        return ids

    def submenu_targets(self, from_ring: str) -> list[str]:
        """The rings a Submenu slot on ``from_ring`` can open, in ``ring_ids``
        order. The built-in rings are left out: the editor shows a slot that
        opens one as Built-in, so offering them under Submenu would flip it."""
        return [
            ring_id
            for ring_id in self.ring_ids()
            if ring_id != from_ring and ring_id not in BUILTIN_RINGS
        ]

    def has_section(self, ring_id: str) -> bool:
        """Whether the file has this ring (``media`` may be the built-in one)."""
        return self.parser.has_section(section_for(ring_id))

    def has_ring(self, ring_id: str) -> bool:
        return ring_id in self.ring_ids()

    def ring(self, ring_id: str) -> Ring:
        section = section_for(ring_id)
        ring = Ring(id=ring_id)
        if not self.parser.has_section(section):
            return ring
        get = lambda key, fb="": self.parser.get(section, key, fallback=fb)  # noqa: E731
        # [radial:media] is a media ring, and [radial:open-windows] a Window
        # switcher, unless its style says otherwise.
        default_style = {MEDIA_RING: MEDIA_STYLE, OPEN_WINDOWS_RING: WINDOWS_STYLE}
        ring.style = get("style", default_style.get(ring_id, "")).strip().lower()
        ring.center = Slot(
            id="center",
            label=get(
                "center/label", "Task Manager" if ring_id == DEFAULT_RING else ""
            ),
            icon=get("center/icon", "utilities-system-monitor"),
            command=get("center/command"),
            submenu=get("center/submenu"),
        )
        try:
            count = int(get("count", "0"))
        except ValueError:
            count = 0
        for i in range(1, count + 1):
            p = "%d/" % i
            ring.slots.append(
                Slot(
                    id=get(p + "id", "slot%d" % i),
                    label=get(p + "label", "Slot %d" % i),
                    icon=get(p + "icon", "application-x-executable"),
                    command=get(p + "command"),
                    submenu=get(p + "submenu"),
                    expand=get(p + "expand").strip().lower()
                    in ("1", "true", "yes", "on"),
                )
            )
        return ring

    def set_ring(self, ring: Ring) -> None:
        """Write a ring back, replacing its center and slot keys only."""
        section = section_for(ring.id)
        if not self.parser.has_section(section):
            self.parser.add_section(section)
        for key in list(self.parser.options(section)):
            if key == "count" or key.startswith("center/") or _SLOT_KEY.match(key):
                self.parser.remove_option(section, key)
        if ring.style:
            self.parser.set(section, "style", ring.style)
        else:
            self.parser.remove_option(section, "style")
        self._write_slot(section, "center/", ring.center)
        self.parser.set(section, "count", str(len(ring.slots)))
        for i, slot in enumerate(ring.slots, start=1):
            if not slot.id:
                slot.id = "slot%d" % i
            self.parser.set(section, "%d/id" % i, slot.id)
            self._write_slot(section, "%d/" % i, slot)

    def _write_slot(self, section: str, prefix: str, slot: Slot) -> None:
        self.parser.set(section, prefix + "label", slot.label)
        self.parser.set(section, prefix + "icon", slot.icon)
        if slot.submenu.strip():
            self.parser.set(section, prefix + "submenu", slot.submenu.strip())
            if slot.expand and prefix != "center/":
                self.parser.set(section, prefix + "expand", "true")
        else:
            self.parser.set(section, prefix + "command", slot.command)

    def delete_ring(self, ring_id: str) -> None:
        if ring_id != DEFAULT_RING:
            self.parser.remove_section(section_for(ring_id))
            for app, ring in list(self.app_rings().items()):
                if ring == ring_id:
                    self.parser.remove_option(APP_RINGS_SECTION, app)

    def new_ring_id(self, name: str) -> str:
        """A free ring id made from ``name``: ``VS Code`` -> ``vs-code``."""
        base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "ring"
        ring_id, n = base, 2
        while self.has_ring(ring_id) or ring_id == DEFAULT_RING:
            ring_id, n = "%s-%d" % (base, n), n + 1
        return ring_id

    # app rings ---------------------------------------------------------------
    def app_rings(self) -> dict[str, str]:
        if not self.parser.has_section(APP_RINGS_SECTION):
            return {}
        return {
            app: ring.strip()
            for app, ring in self.parser.items(APP_RINGS_SECTION)
            if ring.strip()
        }

    def set_app_ring(self, app: str, ring_id: str) -> None:
        self.set(APP_RINGS_SECTION, app.strip().lower(), ring_id)

    def remove_app(self, app: str) -> None:
        if self.parser.has_section(APP_RINGS_SECTION):
            self.parser.remove_option(APP_RINGS_SECTION, app.strip().lower())

    def apps_using(self, ring_id: str) -> list[str]:
        return [app for app, ring in self.app_rings().items() if ring == ring_id]


def ring_name(ring_id: str) -> str:
    """How a ring is named in the window."""
    if ring_id == DEFAULT_RING:
        return "Main ring"
    if ring_id == MEDIA_RING:
        return "Media controls"
    if ring_id == OPEN_WINDOWS_RING:
        return "Window switcher"
    return ring_id.replace("-", " ").replace("_", " ").capitalize() + " ring"


__all__ = [
    "ACTIONS",
    "ACTION_APP",
    "ACTION_COMMAND",
    "ACTION_BUILTIN",
    "ActionGroup",
    "BUILTIN_RINGS",
    "DYNAMIC_RINGS",
    "GROUPS",
    "MEDIA_GROUP",
    "ACTION_SHORTCUT",
    "ACTION_SUBMENU",
    "APP_RINGS_SECTION",
    "DEFAULT_RING",
    "DEFAULT_RING_SIZE",
    "RING_SIZES",
    "MEDIA_ACTIONS",
    "MEDIA_RING",
    "MEDIA_STYLE",
    "WINDOWS_STYLE",
    "OPEN_WINDOWS_RING",
    "OPEN_WINDOWS_GROUP",
    "SCREENSHOT_ACTIONS",
    "SCREENSHOT_GROUP",
    "SCREENSHOT_RING",
    "POWER_ACTIONS",
    "POWER_GROUP",
    "POWER_RING",
    "WINDOW_ACTIONS",
    "WINDOW_GROUP",
    "WINDOW_RING",
    "WORKSPACE_ACTIONS",
    "WORKSPACE_GROUP",
    "WORKSPACE_RING",
    "Ring",
    "SettingsDoc",
    "Slot",
    "app_command",
    "app_of",
    "builtin_command",
    "builtin_of",
    "classify",
    "describe",
    "group_by_id",
    "media_command",
    "media_of",
    "ring_name",
    "ring_size_of",
    "screenshot_command",
    "power_command",
    "window_command",
    "workspace_command",
    "shortcut_command",
    "shortcut_label",
    "shortcut_of",
]

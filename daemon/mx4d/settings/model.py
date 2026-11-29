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

A slot's action is stored as a command line (no shell) or a ``submenu``; the
window shows it as one of the ACTION_* kinds below. ``media`` is the built-in
Media controls ring until the file has a ``[radial:media]`` of its own.
"""

from __future__ import annotations

import os
import re
import shlex
from dataclasses import dataclass, field
from typing import Optional

from ..config import CONFIG_PATH, MEDIA_RING, _new_parser, write_parser_atomically

DEFAULT_RING = "default"
MEDIA_STYLE = "media"
APP_RINGS_SECTION = "app_rings"

ACTION_APP = "app"
ACTION_SHORTCUT = "shortcut"
ACTION_MEDIA = "media"
ACTION_COMMAND = "command"
ACTION_SUBMENU = "submenu"
ACTIONS = (ACTION_APP, ACTION_SHORTCUT, ACTION_MEDIA, ACTION_COMMAND, ACTION_SUBMENU)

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

_SLOT_KEY = re.compile(r"^(\d+)/")


@dataclass
class Slot:
    """One ring slot, or a ring's center."""

    id: str = ""
    label: str = ""
    icon: str = "application-x-executable"
    command: str = ""
    submenu: str = ""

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
    if program in MEDIA_PROGRAMS and (
        len(argv) == 1
        or (len(argv) == 2 and _MEDIA_ALIASES.get(argv[1], argv[1]) in MEDIA_ACTIONS)
    ):
        return ACTION_MEDIA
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


def media_command(action: str) -> str:
    return "mx4-media " + action


def media_of(command: str) -> str:
    argv = argv_of(command)
    action = argv[1] if len(argv) > 1 else "play-pause"
    return _MEDIA_ALIASES.get(action, action)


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
    if action == ACTION_SUBMENU and slot.submenu.strip() == MEDIA_RING:
        return "Opens the media controls"
    if action == ACTION_SUBMENU:
        return "Opens the %s ring" % slot.submenu
    if action == ACTION_SHORTCUT:
        return "Sends " + shortcut_label(shortcut_of(slot.command))
    if action == ACTION_MEDIA:
        return MEDIA_ACTIONS.get(media_of(slot.command), "Media")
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
        """``default``, then ``media`` (built in, so always there), then every
        other ``[radial:<id>]`` in file order."""
        ids = [DEFAULT_RING, MEDIA_RING]
        for section in self.parser.sections():
            if section.startswith("radial:") and section[7:] not in ("", MEDIA_RING):
                ids.append(section[7:])
        return ids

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
        # [radial:media] is a media ring unless its style says otherwise.
        ring.style = (
            get("style", MEDIA_STYLE if ring_id == MEDIA_RING else "").strip().lower()
        )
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
    return ring_id.replace("-", " ").replace("_", " ").capitalize() + " ring"


__all__ = [
    "ACTIONS",
    "ACTION_APP",
    "ACTION_COMMAND",
    "ACTION_MEDIA",
    "ACTION_SHORTCUT",
    "ACTION_SUBMENU",
    "APP_RINGS_SECTION",
    "DEFAULT_RING",
    "MEDIA_ACTIONS",
    "MEDIA_RING",
    "MEDIA_STYLE",
    "Ring",
    "SettingsDoc",
    "Slot",
    "app_command",
    "app_of",
    "classify",
    "describe",
    "media_command",
    "media_of",
    "ring_name",
    "shortcut_command",
    "shortcut_label",
    "shortcut_of",
]

"""Installed applications (their .desktop entries), via Gio.

Used to offer "Open app" actions without typing a command, to show which app
an existing command or window name belongs to, and to name app rings.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Optional

from .model import app_of, argv_of


@dataclass(frozen=True)
class App:
    id: str  # desktop file id, e.g. "org.mozilla.firefox.desktop"
    name: str
    icon: str  # theme icon name or absolute path ("" when none)
    executable: str  # basename of the program it runs
    wm_class: str  # StartupWMClass, lowercased ("" when unset)


def _icon_name(info) -> str:
    icon = info.get_icon()
    if icon is None:
        return ""
    names = getattr(icon, "get_names", None)
    if names is not None:
        found = names()
        return found[0] if found else ""
    file_ = getattr(icon, "get_file", None)
    if file_ is not None and file_() is not None:
        return file_().get_path() or ""
    return ""


def installed_apps() -> list[App]:
    """Apps shown in the menu, sorted by name."""
    from gi.repository import Gio

    apps = []
    for info in Gio.AppInfo.get_all():
        if not info.should_show():
            continue
        wm_class = ""
        if isinstance(info, Gio.DesktopAppInfo):
            wm_class = (info.get_startup_wm_class() or "").lower()
        exe = os.path.basename(info.get_executable() or "")
        apps.append(
            App(
                id=info.get_id() or "",
                name=info.get_display_name() or info.get_name() or "",
                icon=_icon_name(info),
                executable=exe,
                wm_class=wm_class,
            )
        )
    apps.sort(key=lambda a: a.name.lower())
    return apps


class AppIndex:
    """Lookups over the installed apps, loaded once."""

    def __init__(self, apps: Optional[list[App]] = None) -> None:
        self.apps = installed_apps() if apps is None else apps
        self._by_id = {a.id.lower(): a for a in self.apps}

    def by_id(self, desktop_id: str) -> Optional[App]:
        key = desktop_id.lower()
        if not key.endswith(".desktop"):
            key += ".desktop"
        return self._by_id.get(key)

    def for_command(self, command: str) -> Optional[App]:
        """The app a slot's command starts: gtk-launch, or a matching program."""
        desktop_id = app_of(command)
        if desktop_id:
            return self.by_id(desktop_id)
        argv = argv_of(command)
        if len(argv) != 1:
            # Arguments: it is a command, unless it is a flatpak app's launcher.
            if (
                len(argv) > 2
                and os.path.basename(argv[0]) == "flatpak"
                and argv[1] == "run"
            ):
                return self.by_id(argv[-1])
            return None
        program = os.path.basename(argv[0])
        for app in self.apps:
            if app.executable == program:
                return app
        return self.by_id(program)

    def for_window(self, name: str) -> Optional[App]:
        """The app a window class name (as in [app_rings]) belongs to."""
        key = name.lower()
        for app in self.apps:
            if app.wm_class and app.wm_class == key:
                return app
        app = self.by_id(key)
        if app is not None:
            return app
        for app in self.apps:
            if app.executable.lower() == key:
                return app
        return None

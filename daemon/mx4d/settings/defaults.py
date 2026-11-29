"""The built-in ring, for a config that has none yet.

Mirrors ``builtinRing()`` in common/DesktopDefaults.h, which the overlay shows
until a ring is configured; keep the two in step. The center comes from
mx4d.config.detect_task_manager, which the daemon writes on first run.
"""

from __future__ import annotations

import shlex
import shutil
from collections.abc import Callable
from typing import Optional

from ..config import (
    DESKTOP_CINNAMON,
    DESKTOP_LXQT,
    DESKTOP_PLASMA,
    current_desktop,
    detect_task_manager,
)
from .model import DEFAULT_RING, Ring, Slot

Has = Callable[[str], bool]


def _first(has: Has, candidates: list[list[str]], fallback: list[str]) -> list[str]:
    for argv in candidates:
        if argv and has(argv[0]):
            return argv
    return fallback


def _first_icon(has_icon: Has, names: list[str]) -> str:
    for name in names:
        if has_icon(name):
            return name
    return names[0]


def terminal(desktop: str, has: Has) -> list[str]:
    candidates = [["x-terminal-emulator"]]
    own = {
        DESKTOP_CINNAMON: "gnome-terminal",
        DESKTOP_PLASMA: "konsole",
        DESKTOP_LXQT: "qterminal",
    }
    if desktop in own:
        candidates.append([own[desktop]])
    for name in (
        "gnome-terminal",
        "konsole",
        "qterminal",
        "xfce4-terminal",
        "mate-terminal",
        "kitty",
        "alacritty",
        "foot",
    ):
        candidates.append([name])
    return _first(has, candidates, ["xterm"])


def app_launcher(desktop: str, has: Has) -> list[str]:
    candidates = []
    if desktop == DESKTOP_CINNAMON:
        candidates.append(["xdotool", "key", "super"])
    candidates += [
        ["krunner"],
        ["lxqt-runner"],
        ["rofi", "-show", "drun"],
        ["wofi", "--show", "drun"],
        ["ulauncher"],
        ["albert", "toggle"],
        ["xfce4-appfinder"],
        ["synapse"],
        ["gmrun"],
        ["dmenu_run"],
    ]
    return _first(has, candidates, terminal(desktop, has))


def next_desktop(desktop: str, has: Has) -> list[str]:
    candidates = []
    if desktop == DESKTOP_CINNAMON:
        candidates.append(
            [
                "dbus-send",
                "--session",
                "--type=method_call",
                "--dest=org.Cinnamon",
                "/org/Cinnamon",
                "org.Cinnamon.switchWorkspaceRight",
            ]
        )
    kwin = ["org.kde.KWin", "/KWin", "nextDesktop"]
    if desktop == DESKTOP_PLASMA:
        candidates += [["qdbus6"] + kwin, ["qdbus"] + kwin]
    candidates.append(["xdotool", "set_desktop", "--relative", "1"])
    return _first(has, candidates, ["qdbus6"] + kwin)


def lock_screen(desktop: str, has: Has) -> list[str]:
    candidates = []
    if desktop == DESKTOP_CINNAMON:
        candidates.append(["cinnamon-screensaver-command", "--lock"])
    return _first(has, candidates, ["loginctl", "lock-session"])


def play_pause(has: Has) -> list[str]:
    return _first(has, [["mx4-playpause"]], ["playerctl", "play-pause"])


def builtin_ring(
    desktop: Optional[str] = None,
    has: Optional[Has] = None,
    has_icon: Optional[Has] = None,
) -> Ring:
    """The ring the overlay shows when the config has none."""
    desktop = current_desktop() if desktop is None else desktop
    has = has or (lambda name: shutil.which(name) is not None)
    has_icon = has_icon or (lambda name: True)
    cmd = lambda argv: " ".join(shlex.quote(a) for a in argv)  # noqa: E731
    cinnamon = desktop == DESKTOP_CINNAMON
    return Ring(
        id=DEFAULT_RING,
        center=Slot(
            "taskmanager",
            "Task Manager",
            "utilities-system-monitor",
            detect_task_manager(desktop),
        ),
        slots=[
            Slot(
                "appmenu",
                "Applications",
                _first_icon(
                    has_icon,
                    [
                        "applications-all",
                        "app-launcher",
                        "view-app-grid-symbolic",
                        "system-run",
                    ],
                ),
                cmd(app_launcher(desktop, has)),
            ),
            Slot(
                "switchdesktop",
                "Next Workspace" if cinnamon else "Next Desktop",
                _first_icon(
                    has_icon, ["virtual-desktops", "workspace-switcher", "user-desktop"]
                ),
                cmd(next_desktop(desktop, has)),
            ),
            Slot(
                "playpause",
                "Play / Pause",
                "media-playback-start",
                cmd(play_pause(has)),
            ),
            Slot(
                "lock",
                "Lock Screen",
                "system-lock-screen",
                cmd(lock_screen(desktop, has)),
            ),
            Slot(
                "terminal",
                "Terminal",
                "utilities-terminal",
                cmd(terminal(desktop, has)),
            ),
            Slot("custom", "Custom", "application-x-executable", ""),
        ],
    )

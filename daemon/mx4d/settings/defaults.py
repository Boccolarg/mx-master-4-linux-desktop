"""The built-in rings, for a config that has none yet.

Mirrors ``builtinRing()``, ``mediaRing()``, ``screenshotRing()`` and
``windowRing()`` in
common/DesktopDefaults.h, which
the overlay shows until a ring is configured; keep the two in step. The main
ring's center comes from mx4d.config.detect_task_manager, which the daemon
writes on first run.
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
from .model import (
    DEFAULT_RING,
    MEDIA_RING,
    MEDIA_STYLE,
    SCREENSHOT_RING,
    WINDOW_RING,
    Ring,
    Slot,
    media_command,
    screenshot_command,
    window_command,
)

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
                "media",
                "Media",
                _first_icon(has_icon, ["applications-multimedia", "multimedia-player"]),
                "",
                MEDIA_RING,
            ),
            Slot(
                "screenshot",
                "Screenshot",
                _first_icon(
                    has_icon,
                    [
                        "org.gnome.Screenshot",
                        "applets-screenshooter",
                        "accessories-screenshot",
                        "spectacle",
                    ],
                ),
                "",
                SCREENSHOT_RING,
            ),
            Slot(
                "window",
                "Window",
                _first_icon(
                    has_icon, ["preferences-system-windows", "window-duplicate"]
                ),
                "",
                WINDOW_RING,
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


def media_ring(has_icon: Optional[Has] = None) -> Ring:
    """The built-in Media controls ring (until ``[radial:media]`` exists).

    Mirrored left to right: play/pause on top, then Forward / Back 10 s,
    Next / Previous and Mute / Show Player down the two sides. The volume has
    no slots (the gauge and the wheel set it). The center plays or pauses
    when the ring opens on its own; as a sub-ring it goes back.
    """
    has_icon = has_icon or (lambda name: True)

    def slot(slot_id: str, label: str, icon: str, action: str) -> Slot:
        return Slot(slot_id, label, icon, media_command(action))

    return Ring(
        id=MEDIA_RING,
        style=MEDIA_STYLE,
        center=slot("playpause", "Play / Pause", "media-playback-start", "play-pause"),
        slots=[
            slot("playpause", "Play / Pause", "media-playback-start", "play-pause"),
            slot("forward", "Forward 10 s", "media-seek-forward", "forward"),
            slot("next", "Next", "media-skip-forward", "next"),
            slot("mute", "Mute", "audio-volume-muted", "mute"),
            slot(
                "player",
                "Show Player",
                _first_icon(has_icon, ["go-jump", "multimedia-player"]),
                "raise",
            ),
            slot("previous", "Previous", "media-skip-backward", "previous"),
            slot("rewind", "Back 10 s", "media-seek-backward", "rewind"),
        ],
    )


def screenshot_ring() -> Ring:
    """The built-in Screenshot ring (until ``[radial:screenshot]`` exists).

    Saves on the right, the same shots copied to the clipboard on the left at
    the same height, the screenshot app on top and the folder at the bottom.
    The center (used when the ring is opened on its own) selects an area.
    """

    def slot(slot_id: str, label: str, icon: str, action: str) -> Slot:
        return Slot(slot_id, label, icon, screenshot_command(action))

    return Ring(
        id=SCREENSHOT_RING,
        center=slot("area", "Area", "edit-select-all", "area"),
        slots=[
            slot("tool", "More options", "configure", "tool"),
            slot("area", "Area", "edit-select-all", "area"),
            slot("window", "Window", "window", "window"),
            slot("screen", "Screen", "view-fullscreen", "screen"),
            slot("folder", "Open folder", "document-open-folder", "folder"),
            slot("screencopy", "Copy screen", "edit-copy", "screen-copy"),
            slot("windowcopy", "Copy window", "edit-copy", "window-copy"),
            slot("areacopy", "Copy area", "edit-copy", "area-copy"),
        ],
    )


def window_ring(has_icon: Optional[Has] = None) -> Ring:
    """The built-in Window ring (until ``[radial:window]`` exists).

    Where the window goes on the axes (maximize up, minimize down, the halves
    to the sides), keep on top and fullscreen on the upper diagonals, Close and
    Center on the lower ones. The center maximizes when the ring opens on its
    own; as a sub-ring it goes back.
    """

    has_icon = has_icon or (lambda name: True)

    def slot(slot_id: str, label: str, icon: str, action: str) -> Slot:
        return Slot(slot_id, label, icon, window_command(action))

    def title_bar(name: str) -> str:
        # The symbolic title-bar icons are drawn full size, the plain ones (in
        # Papirus) as small title-bar glyphs.
        return _first_icon(has_icon, [name + "-symbolic", name])

    return Ring(
        id=WINDOW_RING,
        center=slot("maximize", "Maximize", title_bar("window-maximize"), "maximize"),
        slots=[
            slot("maximize", "Maximize", title_bar("window-maximize"), "maximize"),
            slot("above", "Keep on top", "window-pin", "above"),
            slot("right", "Right half", "align-horizontal-right", "tile-right"),
            slot("close", "Close", title_bar("window-close"), "close"),
            slot("minimize", "Minimize", title_bar("window-minimize"), "minimize"),
            slot("center", "Center", "align-horizontal-center", "center"),
            slot("left", "Left half", "align-horizontal-left", "tile-left"),
            slot("fullscreen", "Fullscreen", "view-fullscreen", "fullscreen"),
        ],
    )


def builtin_sub_ring(ring_id: str, has_icon: Optional[Has] = None) -> Optional[Ring]:
    """The built-in ring with this id (media, screenshot, window), else None."""
    if ring_id == MEDIA_RING:
        return media_ring(has_icon)
    if ring_id == SCREENSHOT_RING:
        return screenshot_ring()
    if ring_id == WINDOW_RING:
        return window_ring(has_icon)
    return None

"""The built-in rings, for a config that has none yet.

Mirrors ``builtinRing()``, ``mediaRing()``, ``screenshotRing()``,
``windowRing()``, ``powerRing()`` and ``workspaceRing()`` in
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
    OPEN_WINDOWS_RING,
    POWER_RING,
    SCREENSHOT_RING,
    WINDOW_RING,
    WINDOWS_STYLE,
    WORKSPACE_RING,
    Ring,
    Slot,
    media_command,
    power_command,
    screenshot_command,
    window_command,
    workspace_command,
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
                "workspaces",
                "Workspaces",
                _first_icon(
                    has_icon,
                    [
                        "preferences-desktop-workspaces",
                        "virtual-desktops",
                        "workspace-switcher",
                        "user-desktop",
                    ],
                ),
                "",
                WORKSPACE_RING,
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
                "power",
                "Power",
                _first_icon(has_icon, ["system-shutdown", "system-log-out"]),
                "",
                POWER_RING,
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


def power_ring() -> Ring:
    """The built-in Power ring (until ``[radial:power]`` exists).

    Lock on top, the ways to pause on the right (Screen off, Suspend), the ways
    to end the session on the left (Log out, Restart), Shut down at the
    bottom; those three ask first. The center locks when the ring opens on its
    own; as a sub-ring it goes back.
    """

    def slot(slot_id: str, label: str, icon: str, action: str) -> Slot:
        return Slot(slot_id, label, icon, power_command(action))

    return Ring(
        id=POWER_RING,
        center=slot("lock", "Lock", "system-lock-screen", "lock"),
        slots=[
            slot("lock", "Lock", "system-lock-screen", "lock"),
            slot("screenoff", "Screen off", "video-display", "screen-off"),
            slot("suspend", "Suspend", "system-suspend", "suspend"),
            slot("shutdown", "Shut down", "system-shutdown", "shutdown"),
            slot("reboot", "Restart", "system-reboot", "reboot"),
            slot("logout", "Log out", "system-log-out", "logout"),
        ],
    )


def workspace_ring(has_icon: Optional[Has] = None) -> Ring:
    """The built-in Workspaces ring (until ``[radial:workspaces]`` exists).

    The overview on top, the workspace to each side, taking the window along
    on the upper diagonals, the windows of this workspace at the bottom, then a
    new workspace and the desktop. The center shows the overview when the ring
    opens on its own; as a sub-ring it goes back.
    """
    has_icon = has_icon or (lambda name: True)

    def slot(slot_id: str, label: str, icon: str, action: str) -> Slot:
        return Slot(slot_id, label, icon, workspace_command(action))

    return Ring(
        id=WORKSPACE_RING,
        center=slot("overview", "Overview", "view-grid", "overview"),
        slots=[
            slot("overview", "Overview", "view-grid", "overview"),
            slot("moveright", "Move right", "window-next", "move-right"),
            slot("right", "Right", "go-next", "right"),
            slot("new", "New", "list-add", "new"),
            slot("windows", "Windows", "view-multiple-objects", "windows"),
            slot(
                "desktop",
                "Desktop",
                # A flat monitor: Papirus' user-desktop is a coloured folder.
                _first_icon(
                    has_icon,
                    ["computer-symbolic", "user-desktop-symbolic", "user-desktop"],
                ),
                "desktop",
            ),
            slot("left", "Left", "go-previous", "left"),
            slot("moveleft", "Move left", "window-previous", "move-left"),
        ],
    )


def open_windows_ring() -> Ring:
    """The Window switcher: no slots of its own, the open windows fill it when
    it is shown. Its center, when it opens on its own (a hold, an app's ring),
    shows every window of this workspace."""
    return Ring(
        OPEN_WINDOWS_RING,
        center=Slot(
            "windows", "All windows", "view-multiple-objects", "mx4-workspace windows"
        ),
        slots=[],
        style=WINDOWS_STYLE,
    )


def builtin_sub_ring(ring_id: str, has_icon: Optional[Has] = None) -> Optional[Ring]:
    """The built-in ring with this id (media, screenshot, window, open-windows,
    power, workspaces), else None."""
    if ring_id == MEDIA_RING:
        return media_ring(has_icon)
    if ring_id == SCREENSHOT_RING:
        return screenshot_ring()
    if ring_id == WINDOW_RING:
        return window_ring(has_icon)
    if ring_id == POWER_RING:
        return power_ring()
    if ring_id == WORKSPACE_RING:
        return workspace_ring(has_icon)
    if ring_id == OPEN_WINDOWS_RING:
        return open_windows_ring()
    return None

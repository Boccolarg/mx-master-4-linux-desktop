"""The settings window's config model (no GTK needed)."""

from __future__ import annotations

import os

from mx4d.config import DESKTOP_CINNAMON, DESKTOP_PLASMA, load_config
from mx4d.settings.defaults import builtin_ring
from mx4d.settings.model import (
    ACTION_APP,
    ACTION_COMMAND,
    ACTION_MEDIA,
    ACTION_SHORTCUT,
    ACTION_SUBMENU,
    DEFAULT_RING,
    SettingsDoc,
    Slot,
    app_command,
    app_of,
    classify,
    describe,
    media_command,
    ring_name,
    shortcut_command,
    shortcut_label,
    shortcut_of,
)

CONFIG = """[trigger]
waveform = SHARP_COLLISION

[radial]
center/command = nemo
center/label = Files
center/icon = system-file-manager
default_menu = default
opacity = 95
count = 3
1/id = firefox
1/label = Firefox
1/icon = firefox
1/command = firefox
2/id = playpause
2/label = Play / Pause
2/icon = media-playback-start
2/command = /home/u/.local/bin/mx4-playpause
3/id = shot
3/label = Schermata
3/icon = camera
3/command = gnome-screenshot --interactive

[app_rings]
com.microsoft.vscode = vscode

[radial:vscode]
center/label = Command Palette
center/icon = system-search
center/command = mx4-keys ctrl+alt+p
count = 1
1/id = gotofile
1/label = Go to File
1/icon = document-open
1/command = mx4-keys ctrl+p

[overlay]
command = mx4-radial
"""


def _doc(tmp_path, text=CONFIG):
    path = tmp_path / "config.ini"
    path.write_text(text, encoding="utf-8")
    return SettingsDoc(str(path)), path


def test_classify_and_describe():
    assert classify("mx4-keys ctrl+alt+p") == ACTION_SHORTCUT
    assert classify("/home/u/.local/bin/mx4-playpause") == ACTION_MEDIA
    assert classify("mx4-playpause next") == ACTION_MEDIA
    assert classify("gtk-launch firefox") == ACTION_APP
    assert classify("firefox") == ACTION_COMMAND
    assert classify("") == ACTION_COMMAND
    assert classify("firefox", submenu="apps") == ACTION_SUBMENU
    assert describe(Slot(command="mx4-keys ctrl+shift+p")) == "Sends Ctrl+Shift+P"
    assert describe(Slot(command="mx4-playpause previous")) == "Previous track"
    assert describe(Slot(command="")) == "Does nothing"
    assert describe(Slot(command="kitty"), app_name="kitty") == "Opens kitty"
    assert describe(Slot(submenu="tools")) == "Opens the tools ring"


def test_action_commands_round_trip():
    assert (
        app_command("org.mozilla.firefox.desktop") == "gtk-launch org.mozilla.firefox"
    )
    assert app_of("gtk-launch org.mozilla.firefox") == "org.mozilla.firefox.desktop"
    assert app_of("firefox") is None
    assert media_command("play-pause") == "mx4-playpause"
    assert media_command("next") == "mx4-playpause next"
    assert shortcut_command("ctrl+alt+p") == "mx4-keys ctrl+alt+p"
    assert shortcut_of("mx4-keys ctrl+k ctrl+c") == "ctrl+k ctrl+c"
    assert shortcut_label("ctrl+k ctrl+c") == "Ctrl+K Ctrl+C"
    assert shortcut_label("F12") == "F12"
    assert shortcut_label("super+Return") == "Super+Return"


def test_rings_load(tmp_path):
    doc, _ = _doc(tmp_path)
    assert doc.ring_ids() == [DEFAULT_RING, "vscode"]
    main = doc.ring(DEFAULT_RING)
    assert main.center.label == "Files" and main.center.command == "nemo"
    assert [s.label for s in main.slots] == ["Firefox", "Play / Pause", "Schermata"]
    assert main.slots[1].action == ACTION_MEDIA
    code = doc.ring("vscode")
    assert code.center.action == ACTION_SHORTCUT
    assert (
        ring_name("vscode") == "Vscode ring" and ring_name(DEFAULT_RING) == "Main ring"
    )


def test_set_ring_rewrites_only_ring_keys(tmp_path):
    doc, path = _doc(tmp_path)
    main = doc.ring(DEFAULT_RING)
    main.slots.pop(0)  # remove Firefox: 3 slots -> 2
    main.slots[0].submenu = "vscode"
    doc.set_ring(main)
    doc.save()
    again = SettingsDoc(str(path))
    ring = again.ring(DEFAULT_RING)
    assert [s.label for s in ring.slots] == ["Play / Pause", "Schermata"]
    assert ring.slots[0].action == ACTION_SUBMENU
    assert not again.parser.has_option("radial", "3/label")
    assert not again.parser.has_option("radial", "1/command")  # submenu wins
    # Everything else is kept, and the daemon still reads the file.
    assert again.get("radial", "opacity") == "95"
    assert again.get("trigger", "waveform") == "SHARP_COLLISION"
    assert load_config(str(path)).radial_center_action == "nemo"
    assert os.listdir(tmp_path) == ["config.ini"]


def test_app_rings(tmp_path):
    doc, _ = _doc(tmp_path)
    assert doc.app_rings() == {"com.microsoft.vscode": "vscode"}
    doc.set_app_ring("Antigravity-IDE", "editor")
    assert doc.app_rings()["antigravity-ide"] == "editor"
    assert doc.apps_using("vscode") == ["com.microsoft.vscode"]
    doc.remove_app("ANTIGRAVITY-IDE")
    assert "antigravity-ide" not in doc.app_rings()
    doc.delete_ring("vscode")
    assert doc.ring_ids() == [DEFAULT_RING] and doc.app_rings() == {}
    assert doc.new_ring_id("Visual Studio Code") == "visual-studio-code"
    doc.set_ring(doc.ring("visual-studio-code"))
    assert doc.new_ring_id("Visual Studio Code") == "visual-studio-code-2"


def test_generic_values(tmp_path):
    doc, _ = _doc(tmp_path)
    assert doc.get_bool("trigger", "flick", True) is True
    doc.set("trigger", "flick", False)
    assert doc.get("trigger", "flick") == "false"
    assert doc.get_float("trigger", "hold_threshold", 0.4) == 0.4
    doc.set("settings", "accent", "#89b4fa")
    assert doc.get("settings", "accent") == "#89b4fa"


def test_builtin_ring_matches_the_overlay_defaults():
    mint = {
        "xdotool",
        "dbus-send",
        "cinnamon-screensaver-command",
        "x-terminal-emulator",
        "gnome-terminal",
        "ulauncher",
        "playerctl",
        "mx4-playpause",
    }
    ring = builtin_ring(
        DESKTOP_CINNAMON,
        has=lambda n: n in mint,
        has_icon=lambda n: n in {"app-launcher", "workspace-switcher"},
    )
    cmds = {s.id: s.command for s in ring.slots}
    assert cmds["appmenu"] == "xdotool key super"
    assert cmds["switchdesktop"] == (
        "dbus-send --session --type=method_call --dest=org.Cinnamon /org/Cinnamon "
        "org.Cinnamon.switchWorkspaceRight"
    )
    assert cmds["lock"] == "cinnamon-screensaver-command --lock"
    assert cmds["terminal"] == "x-terminal-emulator"
    assert cmds["playpause"] == "mx4-playpause"
    assert cmds["custom"] == ""
    assert (
        ring.slots[0].icon == "app-launcher" and ring.slots[1].label == "Next Workspace"
    )
    plasma = builtin_ring(
        DESKTOP_PLASMA, has=lambda n: n in {"qdbus6", "krunner", "konsole"}
    )
    cmds = {s.id: s.command for s in plasma.slots}
    assert cmds["appmenu"] == "krunner"
    assert cmds["switchdesktop"] == "qdbus6 org.kde.KWin /KWin nextDesktop"
    assert cmds["lock"] == "loginctl lock-session"
    assert cmds["playpause"] == "playerctl play-pause"

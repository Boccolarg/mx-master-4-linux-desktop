"""The settings window's config model (no GTK needed)."""

from __future__ import annotations

import os

from mx4d.config import DESKTOP_CINNAMON, DESKTOP_PLASMA, load_config
from mx4d.settings.defaults import (
    builtin_ring,
    builtin_sub_ring,
    media_ring,
    power_ring,
    screenshot_ring,
    window_ring,
    workspace_ring,
)
from mx4d.settings.model import (
    ACTION_APP,
    ACTION_BUILTIN,
    ACTION_COMMAND,
    ACTION_SHORTCUT,
    ACTION_SUBMENU,
    BUILTIN_RINGS,
    DEFAULT_RING,
    DYNAMIC_RINGS,
    MEDIA_ACTIONS,
    MEDIA_RING,
    OPEN_WINDOWS_GROUP,
    OPEN_WINDOWS_RING,
    POWER_ACTIONS,
    POWER_RING,
    RING_SIZES,
    SCREENSHOT_ACTIONS,
    SCREENSHOT_GROUP,
    SCREENSHOT_RING,
    WINDOW_ACTIONS,
    WINDOW_RING,
    WINDOWS_STYLE,
    WORKSPACE_ACTIONS,
    WORKSPACE_RING,
    SettingsDoc,
    Slot,
    app_command,
    app_of,
    builtin_of,
    classify,
    describe,
    media_command,
    media_of,
    ring_name,
    ring_size_of,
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
    assert classify("/home/u/.local/bin/mx4-playpause") == ACTION_BUILTIN
    assert classify("mx4-playpause next") == ACTION_BUILTIN
    assert classify("mx4-media volume-up") == ACTION_BUILTIN
    assert classify("mx4-media prev") == ACTION_BUILTIN
    assert classify("mx4-media dance") == ACTION_COMMAND
    assert classify("mx4-media next now") == ACTION_COMMAND
    assert classify("mx4-screenshot window-copy") == ACTION_BUILTIN
    assert classify("/usr/bin/mx4-screenshot") == ACTION_BUILTIN
    assert classify("mx4-screenshot next") == ACTION_COMMAND
    assert classify("mx4-window tile-left") == ACTION_BUILTIN
    assert classify("mx4-window") == ACTION_BUILTIN  # maximizes
    assert describe(Slot(command="mx4-window above")) == "Keep on top, or stop"
    assert builtin_of("mx4-screenshot")[1] == "area"
    assert builtin_of("mx4-screenshot timer")[0] is SCREENSHOT_GROUP
    assert builtin_of("kitty") is None
    assert classify("gtk-launch firefox") == ACTION_APP
    assert classify("firefox") == ACTION_COMMAND
    assert classify("") == ACTION_COMMAND
    assert classify("firefox", submenu="apps") == ACTION_SUBMENU
    assert describe(Slot(command="mx4-keys ctrl+shift+p")) == "Sends Ctrl+Shift+P"
    assert describe(Slot(command="mx4-playpause previous")) == "Previous track"
    assert describe(Slot(command="")) == "Does nothing"
    assert describe(Slot(command="kitty"), app_name="kitty") == "Opens kitty"
    assert describe(Slot(submenu="tools")) == "Opens the tools ring"
    assert describe(Slot(submenu=MEDIA_RING)) == "Opens the media controls"
    assert describe(Slot(command="mx4-media mute")) == "Mute or unmute"
    assert describe(Slot(command="mx4-screenshot area-copy")) == "Area, copied"
    assert describe(Slot(submenu=SCREENSHOT_RING)) == "Opens the screenshot ring"


def test_action_commands_round_trip():
    assert (
        app_command("org.mozilla.firefox.desktop") == "gtk-launch org.mozilla.firefox"
    )
    assert app_of("gtk-launch org.mozilla.firefox") == "org.mozilla.firefox.desktop"
    assert app_of("firefox") is None
    assert media_command("play-pause") == "mx4-media play-pause"
    assert media_command("volume-down") == "mx4-media volume-down"
    assert media_of("mx4-playpause") == "play-pause"
    assert media_of("mx4-playpause prev") == "previous"
    assert media_of("mx4-media raise") == "raise"
    assert shortcut_command("ctrl+alt+p") == "mx4-keys ctrl+alt+p"
    assert shortcut_of("mx4-keys ctrl+k ctrl+c") == "ctrl+k ctrl+c"
    assert shortcut_label("ctrl+k ctrl+c") == "Ctrl+K Ctrl+C"
    assert shortcut_label("F12") == "F12"
    assert shortcut_label("super+Return") == "Super+Return"


def test_rings_load(tmp_path):
    doc, _ = _doc(tmp_path)
    assert doc.ring_ids() == [
        DEFAULT_RING,
        MEDIA_RING,
        SCREENSHOT_RING,
        WINDOW_RING,
        OPEN_WINDOWS_RING,
        POWER_RING,
        WORKSPACE_RING,
        "vscode",
    ]
    main = doc.ring(DEFAULT_RING)
    assert main.center.label == "Files" and main.center.command == "nemo"
    assert [s.label for s in main.slots] == ["Firefox", "Play / Pause", "Schermata"]
    assert main.slots[1].action == ACTION_BUILTIN
    code = doc.ring("vscode")
    assert code.center.action == ACTION_SHORTCUT
    assert (
        ring_name("vscode") == "Vscode ring" and ring_name(DEFAULT_RING) == "Main ring"
    )
    assert ring_name(MEDIA_RING) == "Media controls"


def test_submenu_targets_leave_out_built_in_rings(tmp_path):
    # Picking a built-in ring for a Submenu slot would show it as Built-in, so
    # the Submenu button could never stay pressed.
    doc, _ = _doc(tmp_path)
    assert doc.submenu_targets(DEFAULT_RING) == ["vscode"]
    assert doc.submenu_targets("vscode") == [DEFAULT_RING]
    # A saved built-in ring is still listed under Built-in, not Submenu.
    doc, _ = _doc(tmp_path, CONFIG + "\n[radial:media]\ncount = 0\n")
    assert doc.submenu_targets(DEFAULT_RING) == ["vscode"]
    assert doc.submenu_targets(MEDIA_RING) == [DEFAULT_RING, "vscode"]


def test_settings_strings_have_no_nul():
    # GTK cuts a combo row's id at a NUL byte: a "\x00new" id came back as ""
    # and "New ring…" did nothing. (The GTK modules can't be imported in CI.)
    import ast
    import pathlib

    package = pathlib.Path(__file__).parent.parent / "mx4d" / "settings"
    for path in sorted(package.glob("*.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                assert "\x00" not in node.value, f"{path.name}:{node.lineno}"


def test_window_switcher(tmp_path):
    # Filled with the open windows when shown: a Built-in group with only its
    # ring, no slots of its own, never offered for editing or as a Submenu.
    doc, _ = _doc(tmp_path)
    ring = builtin_sub_ring(OPEN_WINDOWS_RING)
    assert ring.slots == [] and ring.style == WINDOWS_STYLE
    assert ring.center.command == "mx4-workspace windows"
    assert OPEN_WINDOWS_RING in BUILTIN_RINGS and OPEN_WINDOWS_RING in DYNAMIC_RINGS
    assert OPEN_WINDOWS_GROUP.actions == {} and OPEN_WINDOWS_GROUP.programs == ()
    assert OPEN_WINDOWS_RING not in doc.submenu_targets(DEFAULT_RING)
    assert ring_name(OPEN_WINDOWS_RING) == "Window switcher"
    slot = Slot(submenu=OPEN_WINDOWS_RING)
    assert slot.action == ACTION_SUBMENU
    assert describe(slot) == "Opens the Window switcher"
    slot.expand = True
    assert describe(slot) == "Shows the open windows around the ring"
    # A [radial:open-windows] section (its own center) is still a switcher.
    doc, _ = _doc(tmp_path, CONFIG + "\n[radial:open-windows]\ncenter/label = Mine\n")
    assert doc.ring(OPEN_WINDOWS_RING).style == WINDOWS_STYLE


def test_media_ring_is_built_in_until_saved(tmp_path):
    doc, path = _doc(tmp_path)
    assert doc.has_ring(MEDIA_RING) and not doc.has_section(MEDIA_RING)
    assert doc.ring(MEDIA_RING).slots == []  # the window shows media_ring()
    ring = media_ring()
    ring.slots.pop()  # drop "Back 10 s"
    doc.set_ring(ring)
    doc.save()
    text = path.read_text(encoding="utf-8")
    assert "[radial:media]\nstyle = media\n" in text
    saved = doc.ring(MEDIA_RING)
    assert saved.style == "media" and len(saved.slots) == 6
    assert saved.center.command == "mx4-media play-pause"
    doc.delete_ring(MEDIA_RING)  # a reset: back to the built-in ring
    assert doc.has_ring(MEDIA_RING) and not doc.has_section(MEDIA_RING)
    assert doc.new_ring_id("Media") == "media-2"


def test_media_ring_matches_the_overlay():
    ring = media_ring(has_icon=lambda n: n == "go-jump")
    assert ring.id == MEDIA_RING and ring.style == "media"
    assert ring.center.command == "mx4-media play-pause"
    actions = [media_of(s.command) for s in ring.slots]
    # Clockwise from 12 o'clock, as mediaRing() in common/DesktopDefaults.h:
    # play/pause on top, then mirrored pairs; no volume slots (the gauge).
    assert actions == [
        "play-pause",
        "forward",
        "next",
        "mute",
        "raise",
        "previous",
        "rewind",
    ]
    assert set(actions) | {"volume-up", "volume-down"} == set(MEDIA_ACTIONS)
    assert all(s.action == ACTION_BUILTIN for s in ring.slots)
    assert ring.slots[4].icon == "go-jump"


def test_screenshot_ring_matches_the_overlay():
    ring = screenshot_ring()
    assert ring.id == SCREENSHOT_RING and ring.style == ""
    assert ring.center.command == "mx4-screenshot area"
    actions = [builtin_of(s.command)[1] for s in ring.slots]
    # Clockwise from 12 o'clock, as screenshotRing() in common/DesktopDefaults.h:
    # saves on the right, the same shots copied on the left.
    assert actions == [
        "tool",
        "area",
        "window",
        "screen",
        "folder",
        "screen-copy",
        "window-copy",
        "area-copy",
    ]
    assert set(actions) | {"timer"} == set(SCREENSHOT_ACTIONS)
    assert all(s.action == ACTION_BUILTIN for s in ring.slots)
    assert builtin_sub_ring(SCREENSHOT_RING).slots == ring.slots
    assert builtin_sub_ring(MEDIA_RING).id == MEDIA_RING
    assert builtin_sub_ring("vscode") is None


def test_window_ring_matches_the_overlay():
    ring = window_ring()
    assert ring.id == WINDOW_RING and ring.style == ""
    assert ring.center.command == "mx4-window maximize"
    actions = [builtin_of(s.command)[1] for s in ring.slots]
    # Clockwise from 12 o'clock, as windowRing() in common/DesktopDefaults.h.
    assert actions == [
        "maximize",
        "above",
        "tile-right",
        "close",
        "minimize",
        "center",
        "tile-left",
        "fullscreen",
    ]
    assert set(actions) <= set(WINDOW_ACTIONS)
    assert ring.slots[0].icon == "window-maximize-symbolic"
    plain = window_ring(has_icon=lambda name: not name.endswith("-symbolic"))
    assert plain.slots[0].icon == "window-maximize"
    assert builtin_sub_ring(WINDOW_RING).slots == ring.slots


def test_power_ring_matches_the_overlay():
    ring = power_ring()
    assert ring.id == POWER_RING and ring.center.command == "mx4-power lock"
    actions = [builtin_of(s.command)[1] for s in ring.slots]
    # Clockwise from 12 o'clock, as powerRing() in common/DesktopDefaults.h.
    assert actions == ["lock", "screen-off", "suspend", "shutdown", "reboot", "logout"]
    assert set(actions) | {"switch-user"} == set(POWER_ACTIONS)
    assert describe(Slot(command="mx4-power shutdown")) == "Shut down (asks first)"
    assert builtin_sub_ring(POWER_RING).slots == ring.slots


def test_workspace_ring_matches_the_overlay():
    ring = workspace_ring(has_icon=lambda name: name == "user-desktop")
    assert ring.id == WORKSPACE_RING
    assert ring.center.command == "mx4-workspace overview"
    actions = [builtin_of(s.command)[1] for s in ring.slots]
    # Clockwise from 12 o'clock, as workspaceRing() in common/DesktopDefaults.h.
    assert actions == [
        "overview",
        "move-right",
        "right",
        "new",
        "windows",
        "desktop",
        "left",
        "move-left",
    ]
    assert set(actions) == set(WORKSPACE_ACTIONS)
    assert ring.slots[5].icon == "user-desktop"
    assert workspace_ring().slots[5].icon == "computer-symbolic"
    assert classify("mx4-workspace move-left") == ACTION_BUILTIN


def test_ring_sizes():
    assert ring_size_of("") == "medium" and ring_size_of("auto") == "medium"
    assert ring_size_of(" Large ") == "large"
    assert ring_size_of("xlarge") == "extra-large"
    assert ring_size_of("28") == "custom"
    assert list(RING_SIZES) == ["small", "medium", "large", "extra-large"]


def test_group_slots_round_trip(tmp_path):
    doc, path = _doc(tmp_path)
    main = doc.ring(DEFAULT_RING)
    main.slots.append(
        Slot("system", "System", "preferences-system", "", "system", True)
    )
    main.slots.append(Slot("ai", "AI", "applications-science", "", "ai"))
    main.center.expand = True  # never written for the center
    doc.set_ring(main)
    doc.save()
    text = path.read_text(encoding="utf-8")
    n = len(main.slots)
    assert "%d/submenu = system\n%d/expand = true" % (n - 1, n - 1) in text
    assert "%d/expand" % n not in text and "center/expand" not in text
    again = doc.ring(DEFAULT_RING)
    assert again.slots[-2].expand and not again.slots[-1].expand
    assert describe(again.slots[-2]) == "Shows the system ring around this one"
    assert describe(Slot(submenu=MEDIA_RING, expand=True)) == (
        "Shows the media controls around the ring"
    )
    # A slot that stops opening a ring drops the flag.
    again.slots[-2].submenu = ""
    again.slots[-2].command = "kitty"
    doc.set_ring(again)
    doc.save()
    assert "%d/expand" % (n - 1) not in path.read_text(encoding="utf-8")


def test_screenshot_ring_saves_and_resets(tmp_path):
    doc, path = _doc(tmp_path)
    assert doc.has_ring(SCREENSHOT_RING) and not doc.has_section(SCREENSHOT_RING)
    ring = screenshot_ring()
    ring.slots[0].label = "App"
    doc.set_ring(ring)
    doc.save()
    text = path.read_text(encoding="utf-8")
    assert (
        "[radial:screenshot]" in text
        and "style" not in text.split("[radial:screenshot]")[1].split("[")[0]
    )
    assert doc.ring(SCREENSHOT_RING).slots[0].label == "App"
    doc.delete_ring(SCREENSHOT_RING)
    assert doc.has_ring(SCREENSHOT_RING) and not doc.has_section(SCREENSHOT_RING)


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
    assert doc.ring_ids() == [DEFAULT_RING, *BUILTIN_RINGS]
    assert BUILTIN_RINGS == (
        "media",
        "screenshot",
        "window",
        "open-windows",
        "power",
        "workspaces",
    )
    assert doc.app_rings() == {}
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
    }
    ring = builtin_ring(
        DESKTOP_CINNAMON,
        has=lambda n: n in mint,
        has_icon=lambda n: n in {"app-launcher", "workspace-switcher"},
    )
    cmds = {s.id: s.command for s in ring.slots}
    assert cmds["appmenu"] == "xdotool key super"
    assert cmds["terminal"] == "x-terminal-emulator"
    subs = {s.id: s.submenu for s in ring.slots}
    assert subs["workspaces"] == WORKSPACE_RING and subs["power"] == POWER_RING
    media = next(s for s in ring.slots if s.id == "media")
    assert media.submenu == MEDIA_RING and media.command == ""
    assert media.action == ACTION_SUBMENU
    shot = next(s for s in ring.slots if s.id == "screenshot")
    assert shot.submenu == SCREENSHOT_RING and shot.command == ""
    assert [s.id for s in ring.slots] == [
        "appmenu",
        "workspaces",
        "media",
        "screenshot",
        "window",
        "power",
        "terminal",
        "custom",
    ]
    assert cmds["custom"] == ""
    assert ring.slots[0].icon == "app-launcher"
    assert ring.slots[1].icon == "workspace-switcher"
    plasma = builtin_ring(
        DESKTOP_PLASMA, has=lambda n: n in {"qdbus6", "krunner", "konsole"}
    )
    cmds = {s.id: s.command for s in plasma.slots}
    assert cmds["appmenu"] == "krunner"
    assert cmds["terminal"] == "konsole"

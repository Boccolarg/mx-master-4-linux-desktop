# mx4-radial — MX Master 4 radial menu overlay

A C++/Qt6 + QML radial ("pie") menu overlay for the MX Master 4 Linux Desktop addon.
It is the GUI half of the project (the haptic daemon lives in `../daemon/`); the
two talk over D-Bus, but the overlay also runs **fully standalone** in demo mode
with no daemon present.

Targets **Cinnamon** (X11), **KDE Plasma 6** (Wayland + X11) and **LXQt** (X11).
Only depends on **Qt6** (and, on Wayland, **LayerShellQt**) — no KF6 — to keep the
build small and green.

## Build

```bash
cmake -S overlay -B overlay/build -G Ninja
cmake --build overlay/build
```

Requirements: Qt6 (Core Gui Qml Quick DBus), LayerShellQt,
cmake ≥ 3.16, a C++17 compiler. `extra-cmake-modules` (ECM) is used for install
paths *if present*; otherwise it falls back to `GNUInstallDirs`, so ECM is
optional. If LayerShellQt is missing, the overlay still builds as an X11-only
binary (Wayland code is compiled out).

## Run

Standalone demo (shows the ring immediately, dismiss with Escape / click /
outside, then it exits — no daemon needed):

```bash
./overlay/build/mx4-radial --demo
```

Service mode (registers on D-Bus and waits for the daemon to summon it):

```bash
./overlay/build/mx4-radial            # owns dev.usidiamond.mx4.Overlay, waits for Show()
./overlay/build/mx4-radial --menu foo # default menu id when Show("") is called
```

`--menu <id>` sets the *default* menu id used when `Show("")` is invoked with an
empty argument (and for `--demo`). A non-empty `Show("<id>")` arg overrides it.
The id selects the config section: `default` → `[radial]`; any other id →
`[radial:<id>]`, falling back to `[radial]` then the built-in default.

## D-Bus interface

The overlay **exports**:

| | |
|---|---|
| bus name | `dev.usidiamond.mx4.Overlay` |
| object | `/dev/usidiamond/mx4/Overlay` |
| interface | `dev.usidiamond.mx4.Overlay` |
| methods | `Show(s menuId)`, `Hide()`, `ShowFlickRing(s menuId)`, `BeginFlick()`, `SetFlickVector(i dx, i dy)`, `CommitFlick()`, `Commit(s actionId)->b`, `Activate(i index)->b` |
| signals | `ActionChosen(s actionId)`, `Dismissed()` |

`ShowFlickRing`/`SetFlickVector`/`CommitFlick` drive the thumb-slide
flick-to-pick gesture (open in flick mode, highlight by slide direction,
commit); `BeginFlick` steers a ring that is already shown (a hold opened it,
then the thumb slid). The daemon calls these while the panel is held — see
[`docs/ARCHITECTURE.md`](../docs/ARCHITECTURE.md).
`Dismissed` fires whenever the overlay closes (commit, cancel, or an external
`Hide`), so the daemon can track visibility for press-again-to-dismiss.

The overlay owns its **own** name `dev.usidiamond.mx4.Overlay`, *distinct* from
the daemon's `dev.usidiamond.mx4`, so both processes co-run cleanly: the daemon
drives the overlay through this name, and the overlay calls the daemon for
haptics through the daemon's name (below).

The overlay **calls** the daemon for haptics (no-op if absent):

| | |
|---|---|
| bus name | `dev.usidiamond.mx4` |
| object | `/dev/usidiamond/mx4` |
| interface | `dev.usidiamond.mx4.Daemon` |
| method | `PlayHaptic(s waveform)` |

Waveforms used (all in the observed firmware capability mask `0x0001003C`, so
they play directly without relying on the daemon's fallback — see
`docs/RESEARCH.md`): `SUBTLE_COLLISION` on segment-hover change, `HAPPY_ALERT`
on commit, `SUBTLE_COLLISION` on cancel. Hover ticks are debounced (~40 ms) so
the motor is never machine-gunned. Daemon presence is tracked via a `QDBusServiceWatcher`,
so the hot path never blocks on a synchronous bus probe.

Trigger a show by hand:

```bash
qdbus6 dev.usidiamond.mx4.Overlay /dev/usidiamond/mx4/Overlay \
       dev.usidiamond.mx4.Overlay.Show default
```

## Config

Shared config file (same one the daemon / KCM write):
`~/.config/mx4desktop/config.ini`, `[radial]` section. All keys optional; with
no file you get a sensible built-in default whose **center action is the
auto-detected Task Manager**.

```ini
[radial]
center/label=Task Manager
center/icon=utilities-system-monitor
center/command=gnome-system-monitor      ; quote-aware split, NO shell
count=6
1/id=launcher
1/label=Launcher
1/icon=system-run
1/command=krunner
2/id=lock
2/label=Lock
2/icon=system-lock-screen
2/command=loginctl lock-session
; ... up to <count>
```

Task-manager auto-detection: the running desktop's own monitor first
(`gnome-system-monitor` on Cinnamon, `plasma-systemmonitor` on KDE, `qps` /
`lxtask` on LXQt), then `plasma-systemmonitor` → `qps` → `lxtask` →
`gnome-system-monitor` → `ksysguard` → `xterm -e htop` (first on `PATH`). The
daemon and config GUI use the same order, so all three agree.

The built-in ring (shown until you configure one) is desktop-aware too, from
`common/DesktopDefaults.h`, shared with the settings window:

| Slot | Cinnamon | Plasma | Elsewhere |
|---|---|---|---|
| Applications | menu (Super, via `xdotool`) | `krunner` | `rofi`, `ulauncher`, … |
| Workspaces | opens the Workspaces ring (`mx4-workspace`) | same | same |
| Media | opens the Media controls ring | same | same |
| Screenshot | opens the Screenshot ring (`mx4-screenshot`) | same | same |
| Window | opens the Window ring (`mx4-window`) | same | same |
| Power | opens the Power ring (`mx4-power`) | same | same |
| Terminal | `x-terminal-emulator` | `x-terminal-emulator`, `konsole` | `x-terminal-emulator`, … |

Each is the first one installed, falling back down the list (`xterm` as the
last terminal).

**Media rings.** `Show("media")`, or a slot with `submenu=media`, opens
`[radial:media]`, or the built-in Media controls ring (`mediaRing()` in
`common/DesktopDefaults.h`) when that section is absent. A ring with
`style=media` (the media id implies it) draws the playing track above the ring,
the cover in the hub and a volume gauge around it; the wheel sets the volume,
the thumb wheel seeks, and right-click / Backspace goes back. Its slots whose
command is `mx4-media <action>` (or the older `mx4-playpause`) run inside the
overlay — MPRIS through `MprisController`, volume through `VolumeController`
(`wpctl`, else `pactl`) — and keep the ring open, except `raise`.

**Built-in sub-rings.** `media`, `screenshot`, `window`, `power` and
`workspaces` ship built in
(`builtinSubRing()` in `common/DesktopDefaults.h`, mirrored by the settings
window's `defaults.py`): a `submenu` naming one opens `[radial:<id>]` when the
config has it, otherwise the built-in ring. The Screenshot ring is an ordinary
ring of `mx4-screenshot` actions; the helper waits for the ring to close before
taking the picture. The Window ring's `mx4-window` actions likewise wait for the
focus to return to the window the ring was opened over.

**Size.** `[radial] size` (`small`, `medium`, `large`, `extra-large` or a
percentage, `common/RingSize.h`) is the ring's share of the height of the screen
under the pointer, in Qt's logical pixels, so it looks the same on any screen and
desktop scaling. `main.cpp` turns it into `ringScale` (1.0 = the 460 px ring in an
800 px window) and the QML draws everything at that scale. A label is as wide as
its wedge is where the text sits, and wraps onto a second line before it elides.

**Groups.** A submenu slot with `expand=true` is a group: committing it calls
`RadialController::toggleExpansion`, which loads that ring's slots as
`childSegments` (`expandedIndex` is the group's slot). The QML fans them out on
a band just outside the ring (outside the volume gauge in a media ring),
`Math.min(26, 360 / n)` degrees each, centred on the group's slot; the window is
800 px (at a size of 1.0) so the band fits. The pointer highlights the fan through
`highlightChild`, the main ring keeps working, and `collapse` (right-click, a
click outside) folds it. A fan holds one level: its groups open as rings.

Action launching uses `QProcess` with an **argv list** (quote-aware split) —
there is **no shell**, so menu labels/commands cannot inject.

**Icon colour.** `[radial] icon_color = #rrggbb` paints every flat,
single-colour icon (Papirus' action icons, `-symbolic` icons) in that colour,
keeping its shape and anti-aliasing, so a ring of shortcut icons matches the
desktop palette; colourful icons such as app logos are left as they are
(`common/IconTint.h`; the settings window's preview does the same). Empty or
unset means the icons look as the theme draws them.

**Per-app rings** are ordinary `[radial:<id>]` sections: the daemon maps the
focused window to an id through `[app_rings]` and passes it to `Show(menuId)`.
For keyboard-shortcut slots use `mx4-keys` (e.g. `1/command = mx4-keys
ctrl+shift+p`): the overlay starts an action just before it closes, so the
helper waits until the focus has left the ring and then sends the keys with
`xdotool`.

## Wayland vs X11 (honest note)

A normal Wayland client **cannot** read the global cursor position nor place a
surface at an absolute x,y, and `wlr-layer-shell` only centers a surface between
anchors. So:

- **Wayland / Plasma 6:** the overlay appears **center-screen** via LayerShellQt
  (layer `Overlay`, no anchors, exclusive-zone 0, keyboard `OnDemand` so Escape
  and arrow keys work — layer surfaces get no keyboard by default). This is
  expected and correct, not a bug.
- **X11 (Cinnamon, LXQt, Plasma-X11):** the overlay is a frameless `Qt::Tool` window
  placed **at the cursor** (X11 can query the pointer). Nicer UX, for free.

Cursor-anchoring on Wayland would require shipping a small C++ KWin effect
plugin (the Kando approach); that is deliberately out of scope for v1.

## Files

- `src/main.cpp` — app, arg parsing, D-Bus Overlay service, view lifecycle,
  theme-icon image provider.
- `src/RadialController.{h,cpp}` — QML-facing model + highlight/commit/cancel,
  haptic ticks, argv-safe launching.
- `src/DaemonHaptics.{h,cpp}` — QtDBus haptic client (graceful no-op + debounce).
- `src/MenuConfig.{h,cpp}` — INI loader + built-in default + task-mgr detection.
- `src/PlatformWindow.{h,cpp}` — Wayland LayerShellQt vs X11 cursor placement.
- `src/OverlayService.{h,cpp}` — the D-Bus surface: radial menu
  (`Show`/`Hide`/`Commit`/`Activate`/`ActionChosen`), flick-to-pick
  (`ShowFlickRing`/`BeginFlick`/`SetFlickVector`/`CommitFlick`), and
  `Dismissed`.
- `src/MprisController.{h,cpp}` — MPRIS2 client backing the media ring: finds
  the active `org.mpris.MediaPlayer2.*` player, exposes its metadata/playback
  state/position and its name and icon to QML, drives
  play-pause/next/previous/seek/raise.
- `src/VolumeController.{h,cpp}` — the default output's volume and mute for the
  media ring's gauge, through `wpctl` or `pactl`.
- `src/WindowList.{h,cpp}` — the open windows for the Window switcher ring
  (`open-windows`), read from the X server through Qt's xcb connection (EWMH),
  and activating the one picked; the rules (app, label, monitor) are in
  `common/OpenWindows.h`. Needs `libxcb1-dev` to build; without it that ring
  stays empty.
- `qml/RadialMenu.qml`, `qml/Segment.qml` — the ring (wedges painted on a
  `Canvas`, drawn through one multisampled layer), center hub, highlight,
  animations, pointer/keyboard input.

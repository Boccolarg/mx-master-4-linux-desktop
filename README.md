# MX Master 4 Linux Desktop

<p align="center">
  <img src="docs/images/actions-ring.svg" width="420" alt="Actions Ring radial menu">
</p>

Native **haptics** and the **Actions Ring** radial menu for the Logitech **MX Master 4**
on Linux — features Logitech ships only on Windows. Tap the thumb panel for a radial
menu, hold for the media controls ring, slide to flick-pick, and feel the motor on
notifications and window focus. Works on **Cinnamon** (X11), **KDE Plasma 6** and **LXQt**.

> **Maintained fork.** The original
> [UsiDiamond/mx-master-4-linux-desktop](https://github.com/UsiDiamond/mx-master-4-linux-desktop)
> has not been updated since August 2026. This fork carries the fixes offered upstream in
> [PR #5](https://github.com/UsiDiamond/mx-master-4-linux-desktop/pull/5) and focuses on
> **Cinnamon**, while keeping KDE Plasma working. Thanks to UsiDiamond for the original work.

> **Tested on** Linux Mint 22.3 Cinnamon (X11) and, upstream, KDE Plasma 6 (Wayland), with an
> MX Master 4 on a Logitech Bolt receiver. Other distributions are packaged but not yet
> verified — feedback welcome.

## Features

- **Actions Ring** — radial menu from the haptic thumb panel, with nested submenus
- **Flick-to-pick** — press and slide the thumb to aim a segment; release to run it
- **Media controls** — a ring for play/pause, skip, seek and volume, with the cover, the
  track and a volume gauge; it stays open between actions
- **Screenshots** — a ring for an area, a window or the screen, saved or copied, through
  your desktop's own screenshot tool
- **Window controls** — a ring to tile, maximize, minimize, close, center or keep on top the
  window under the ring
- **Power and Workspaces** — rings to lock, suspend or end the session (always asking
  first), and to switch workspaces, take a window along, or see them all
- **Native haptics** — real motor feedback on notifications, window focus, and menu nav
- **No cloud, no root** — local daemon over HID++ 2.0; one udev rule is the only sudo

<p align="center">
  <img src="docs/images/gestures.svg" width="760" alt="Gesture model: tap, hold, slide, hold+slide">
</p>

## Install

A one-time udev rule needs `sudo`; everything else installs under `~/.local`.

```bash
git clone https://github.com/Boccolarg/mx-master-4-linux-desktop
cd mx-master-4-linux-desktop
./install.sh                      # detects your distro, installs deps, builds, installs
./install.sh --enable-autostart   # …and start at every login (recommended)
```

The installer auto-detects the package manager. To manage deps yourself, add `--no-deps`.

| Distro | Dependencies |
|---|---|
| **Arch / Manjaro** | `sudo pacman -S --needed python python-dbus python-gobject python-xlib cmake ninja extra-cmake-modules gcc qt6-base qt6-declarative layer-shell-qt` |
| **Debian / Ubuntu** | `sudo apt install python3 python3-dbus python3-gi python3-xlib cmake ninja-build g++ pkg-config qt6-base-dev qt6-declarative-dev` |
| **Fedora** | `sudo dnf install python3 python3-dbus python3-gobject python3-xlib cmake ninja-build gcc-c++ extra-cmake-modules qt6-qtbase-devel qt6-qtdeclarative-devel layer-shell-qt-devel` |
| **Others** | install the equivalent packages, then `./install.sh --no-deps` |

Then build + install:

```bash
./install.sh --no-deps            # if you installed deps from the table above
```

Uninstall (restores the panel to its native state first):

```bash
packaging/uninstall.sh            # keeps your config
packaging/uninstall.sh --purge    # also removes ~/.config/mx4desktop/
```

## Usage

Once installed and started (autostart, or `mx4d &`):

| Gesture | Action |
|---|---|
| **Tap** the thumb panel | open the radial menu (pick with the mouse) |
| **Press + slide** | flick-to-pick — the highlight follows your slide; release to run |
| **Hold** | the Media controls ring (or another ring: `[trigger] hold_menu`) |
| **Hold + slide** | pick in that ring the same way; release to run |

Commands:

```bash
mx4-config      # settings window: rings, app rings, haptics, gestures
mx4-radial      # run the overlay by hand; --demo shows the ring standalone
mx4d --verbose  # run the daemon in the foreground
```

### Enable flick-to-pick

The slide gestures need the mouse's raw-XY reporting. The daemon turns it on together with
capturing the panel, so they work out of the box. Quit Solaar or Logi Options+, which
would otherwise fight over the receiver.

### With Familiar

[Familiar](https://github.com/Gingerbreadfork/familiar) can handle the buttons, gestures and
scrolling while this project handles the thumb panel and the haptics; that is the setup
this fork is tested with. Leave Familiar's `haptic` button unbound. Familiar resets every
button capture when it starts, so the daemon starts after it and takes the panel back if
Familiar restarts later. On Cinnamon, `mx4-session-start` also starts an enabled
`familiard.service` at login, since Cinnamon never starts it by itself.

## Configuration

Settings live in `~/.config/mx4desktop/config.ini` (created on first run). The
**MX Master 4 Settings** window (`mx4-config`, GTK 3) edits them: the main ring and app
rings with a live preview, apps picked from your menu, shortcuts recorded by pressing them,
haptics and the thumb-panel gestures. It follows your desktop theme; `[settings] accent =
#89b4fa` gives it a different accent. Changes are saved as you make them and the daemon
applies them within a second, no restart needed. Highlights:

```ini
[trigger]
hold_threshold = 0.4     ; seconds; longer press = "hold"
hold_menu = media        ; the ring a hold opens: media, default (main) or any id
flick = true             ; slide-to-pick, after a tap or a hold
flick_start = 260        ; slide distance that distinguishes a flick from a tap

[radial]
center/command = gnome-system-monitor   ; auto-detected: your desktop's own monitor
default_menu = default
size = medium                ; small / medium / large / extra-large, or a percentage:
                             ; the ring's share of the height of the screen it opens on
opacity = 82                 ; ring fill opacity, 20-100 (100 = solid)
icons_follow_opacity = true  ; false keeps icons/labels fully opaque
backdrop = true              ; dim square behind the ring
icon_color = #89b4fa         ; paint flat icons in one color (app logos keep theirs)

[source:focus]
enabled = true
waveform = SUBTLE_COLLISION
intensity = 40
```

A radial slot — or the center — can open another ring via a `submenu` key pointing at a
`[radial:<id>]` section; sub-rings get a **Back** hub automatically.

### Groups

A slot that opens a ring can instead be a **group**: picking it fans that ring's slots out
just beyond the main ring, beside the slot, and the main ring stays open. Pick one from
the fan (a ring in it opens as usual), pick the group again, right-click or click outside
to fold it. Group anything: a **System** group holding the Window, Workspaces and Power
rings, an **AI** group holding Claude, ChatGPT and your editor. In the settings window,
tick *Show around this ring* on a slot that opens a ring; in `config.ini`:

```ini
[radial]
8/label = System
8/submenu = system
8/expand = true          ; fan [radial:system] out around this ring

[radial:system]
count = 3
1/label = Window
1/submenu = window
2/label = Workspaces
2/submenu = workspaces
3/label = Power
3/submenu = power
```

A group slot has a short arc along its outer edge, and a slot that opens another ring has
a small chevron pointing outward there; a fan holds one level, so a group inside it opens
its ring instead.

Until you set up your own ring, the built-in one offers Applications, Workspaces, Media,
Screenshot, Window, Power, Terminal and a free slot. Its actions use your desktop's own
tools: on Cinnamon its menu, workspace actions and session dialogs; on Plasma KRunner and
KWin.

### Media controls

The **Media controls** ring opens on a hold of the panel, or from any slot with
`submenu = media` (the built-in ring's **Media** slot; in the settings window, a
*Built-in* slot set to Media, *All media controls*). It controls whatever is playing, even when the player
is not focused, and stays open between actions so you can skip several tracks or step the
volume in a row:

- Play/Pause on top, Forward 10 s and Next on the right, Back 10 s and Previous on the
  left, Mute and Show Player at the bottom;
- like every sub-ring, the hub goes back to the ring you came from (right-click and
  Backspace do too); opened on its own, by a hold, the hub plays or pauses over the cover;
- the track line on top shows the cover and the song; click it to bring the player
  forward;
- the gauge around the ring is the volume: drag it, or turn the **wheel** anywhere on the
  ring; click the level below it to mute; the **thumb wheel** seeks;
- Escape, a click outside or a tap of the panel closes it.

Edit it in the settings window like any ring (it is saved as `[radial:media]`, with
`style = media`; Reset brings the built-in one back). Any ring with `style = media` behaves
the same way. Media slots elsewhere run the `mx4-media` helper (`play-pause`, `next`,
`previous`, `forward`, `rewind`, `volume-up`, `volume-down`, `mute`, `raise`), which you can
also bind to keyboard shortcuts. The volume goes through `wpctl` (PipeWire) or `pactl`.

### Screenshots

The **Screenshot** ring opens from any slot with `submenu = screenshot` (the built-in
ring's **Screenshot** slot; in the settings window, a *Built-in* slot set to Screenshot,
*All screenshot actions*):

- **Area**, **Window** and **Screen** on the right save the shot;
- **Copy area**, **Copy window** and **Copy screen** on the left, at the same heights, put
  it on the clipboard instead;
- **More options** on top opens the screenshot app; **Open folder** at the bottom opens
  where shots are saved.

A notification shows each shot, with buttons to open it or its folder. The ring is out
of the way before the picture is taken. The work is done by the `mx4-screenshot` helper
(`area`, `window`, `screen`, the same with `-copy`, `timer` for the screen in 5 seconds,
`tool`, `folder`), which you can also bind to keyboard shortcuts. It uses your desktop's
own tool: `cinnamon-screenshot` (Cinnamon 6.8 and later, as in Linux Mint 27),
`gnome-screenshot` (older Cinnamon), Spectacle (Plasma) or `xfce4-screenshooter`. With
`cinnamon-screenshot` or `gnome-screenshot`, shots keep the tool's folder and file names.
Cinnamon copies shots to the clipboard itself (`cinnamon-screenshot` 6.8.5 or later);
with `gnome-screenshot`, copies need `xclip`.
Like the media ring, it is saved as `[radial:screenshot]` once you edit it, and Reset
brings the built-in one back.

### Window controls

The **Window** ring (`submenu = window`, the built-in ring's **Window** slot, or a
*Built-in* slot set to Window) acts on the window you opened the ring over. Where the
window goes sits on the axes: **Maximize** (again to restore) on top, **Minimize** below,
**Left half** and **Right half** to the sides. **Keep on top** and **Fullscreen** (each again
to undo) are on the upper diagonals, **Close** and **Center** on the lower ones.

The `mx4-window` helper (`maximize`, `minimize`, `close`, `tile-left`, `tile-right`,
`tile-up`, `tile-down`, `above`, `fullscreen`, `center`, `next-monitor`) does the work and
can be bound to keyboard shortcuts too. On Cinnamon it presses the window manager's own
shortcut for each action (read from its settings, so tiling is Cinnamon's own and a
rebound shortcut still works); actions without a shortcut go to the window manager
directly through `wmctrl`. On Plasma it runs KWin's own shortcuts.

### Window switcher

The **Window switcher** (`submenu = open-windows`, or a *Built-in* slot set to **Open
windows**) fills itself, each time it opens, with the windows open on the current
workspace and on the screen the pointer is on, in the taskbar's order (at most 12). Pick
one to switch to it; a minimized one comes back. Middle-click one to close it (as its close
button would): its wedge goes at once and the ring stays open, to close several in a row. Each wedge shows the app's icon and name,
or the window's title when the app has several windows there. A dot marks the window you
opened the ring over, and minimized windows are dimmed. With `N/expand = true` the windows
fan out around the main ring (a group); as the ring a hold opens (`[trigger] hold_menu =
open-windows`), its center shows every window of the workspace (Cinnamon's Scale). It needs
X11: the overlay reads the windows from the X server (EWMH) and asks the window manager to
activate the one you pick.

### Power

The **Power** ring (`submenu = power`, the built-in ring's **Power** slot): **Lock** on top,
the ways to pause on the right (**Screen off**, **Suspend**), the ways to end the session on
the left (**Log out**, **Restart**), **Shut down** at the bottom. Log out, Restart and Shut
down always ask first, with your desktop's own dialog (Cinnamon's, GNOME's, Plasma's,
MATE's, Xfce's), or `zenity` elsewhere; never without asking. The `mx4-power` helper
(`lock`, `screen-off`, `suspend`, `logout`, `reboot`, `shutdown`, `switch-user`) can be
bound to keyboard shortcuts too.

### Workspaces

The **Workspaces** ring (`submenu = workspaces`, the built-in ring's **Workspaces** slot):
**Overview** (every workspace, Cinnamon's Expo) on top, the workspace on the **Left** and
**Right** to the sides, **Move left** / **Move right** (take the window you opened the ring
over along) on the upper diagonals, **Windows** (every window of this workspace, Cinnamon's
Scale) at the bottom, **New** (a new workspace) and **Desktop** (show the desktop, again to
bring the windows back) beside it. The `mx4-workspace` helper (`left`, `right`,
`move-left`, `move-right`, `overview`, `windows`, `new`, `desktop`) uses Cinnamon's own
actions and shortcuts and KWin's on Plasma; elsewhere it switches and moves through EWMH.

### Per-app rings

Like Logi Options+, an app can have its own ring: tapping the panel (or running
`mx4-show`) over that app opens it instead of the main one. Map the app's window class
to a ring id in `[app_rings]`, and define that ring as `[radial:<id>]`:

```ini
[app_rings]
com.microsoft.vscode = editor   ; VS Code (older releases: code)
antigravity-ide = editor        ; the same ring for another editor

[radial:editor]
center/label = Command Palette
center/icon = system-search
center/command = mx4-keys ctrl+shift+p
count = 2
1/label = Go to File
1/icon = document-open
1/command = mx4-keys ctrl+p
2/label = Terminal
2/icon = utilities-terminal
2/command = mx4-keys ctrl+j
```

To find an app's name, tap the panel over it and run
`journalctl --user -u mx4desktop | grep "focused app"`, or run `xprop WM_CLASS` and click
the window; either of the two names works, in any case. `mx4-keys` sends a keyboard shortcut to the app once the ring has
closed (X11; needs `xdotool`). Edits apply on the next tap, no restart needed. Apps
without their own ring keep the main one.

## Notes

- **Waveforms are firmware-gated.** The tested unit supports `SHARP_COLLISION`,
  `DAMP_COLLISION`, `SUBTLE_COLLISION`, `HAPPY_ALERT`; unsupported waveforms fall back to
  the nearest available. The settings GUI marks what your device supports.
- **Overlay placement** is at the cursor on X11 and center-screen on Wayland.
- **Plasma Wayland focus haptics** use an optional KWin script (`mx4-focus-bridge`,
  installed by `install.sh`); enable it in *System Settings → KWin Scripts*.

## License

MIT — see [LICENSE](LICENSE). Not affiliated with or endorsed by Logitech.

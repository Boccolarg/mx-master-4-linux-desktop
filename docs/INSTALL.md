# Installing mx-master-4-desktop

This addon has three runtime components and a few data files. It is
**init-agnostic** (systemd *or* OpenRC / runit / s6 / …) and **DE-aware**
(Cinnamon, KDE Plasma 6 and LXQt; the core is DE-agnostic):

| Component | What it is | Built / shipped as |
|---|---|---|
| `mx4d` | the daemon (raw HID++, haptics, Actions-Ring trigger) | a Python package run on the **system** python via a launcher — **no venv, no pip at runtime** |
| `mx4-radial` | the radial-menu overlay | a C++/Qt6 + QML binary (CMake) |
| `mx4-config` | the settings GUI | a C++/Qt6 + QML binary (CMake) |
| config | shared INI | `~/.config/mx4desktop/config.ini`, written with sane defaults on first run |
| udev rule | grants the session r/w on the receiver's hidraw node | `70-mx-master-4.rules` (`uaccess`, Logitech VID `046d`) |
| autostart | the single login entry point | XDG `mx4desktop.desktop` (`Exec=mx4-session-start`) |
| KWin script | native-Wayland focus bridge | `mx4-focus-bridge` — **Plasma-Wayland-only, installed not enabled** |

> **One login entry point: `mx4-session-start`.** The XDG autostart entry runs it on
> every desktop. With a systemd user manager it starts `mx4desktop.service` and
> `mx4-overlay.service`; starting an already-running unit is a no-op, so autostart plus
> `systemctl --user enable` never gives two daemons. This also covers desktops such as
> Cinnamon, which never reach `graphical-session.target`, so enabled units would not
> start by themselves there. Without systemd it runs the daemon under `mx4d-supervise`,
> which relaunches it with backoff while the mouse is still asleep at login, and stops
> once the daemon exits cleanly. The daemon itself refuses to run twice: it exits if
> another `mx4d` already owns its D-Bus name.

## Dependencies

**Runtime**

- Python 3.11+ with, in the **system** site-packages: `python-dbus`, **PyGObject**
  (`gi`), and **python-Xlib**. Optional: `pactl` (PulseAudio) or `pw-mon`
  (PipeWire) for the opt-in system-sound source; each missing optional dep just
  disables that one source.
- Qt6 (`Core Gui Qml Quick QuickControls2 DBus`) + **LayerShellQt** for the
  overlay and the config GUI, plus the QML runtime modules
  (`QtQuick`, `QtQuick.Controls`, `QtQuick.Shapes`).

**Build**

- `cmake` (≥ 3.16), `ninja` (or make), a C++17 compiler (`gcc`/`g++`),
  `extra-cmake-modules` (ECM — optional; falls back to `GNUInstallDirs`),
  and the Qt6 **dev** packages + **LayerShellQt** dev headers.

---

## Quick start (from source, any distro)

```bash
git clone https://github.com/Boccolarg/mx-master-4-linux-desktop
cd mx-master-4-linux-desktop
packaging/install.sh                 # builds + installs under ~/.local (one sudo step for udev)
packaging/install.sh --enable-autostart   # …and start mx4d at every login
```

`install.sh` is **idempotent** and:

- builds `mx4-radial` + `mx4-config` (CMake) → `~/.local/bin/`,
- installs the daemon package → `~/.local/lib/mx4desktop/mx4d/` + a `~/.local/bin/mx4d`
  launcher (system python, no venv),
- installs a **portable XDG autostart template** →
  `~/.local/share/mx4desktop/autostart/mx4desktop.desktop` (enable with
  `--enable-autostart`, or copy it to `~/.config/autostart/`),
- **detects the init system**: on systemd it *also* installs the systemd **user**
  units and prints `systemctl --user` commands; on OpenRC / anything else it
  prints `mx4d &` / `pkill` guidance and **never calls systemctl**,
- **detects the desktop**: installs the KWin focus-bridge **only on Plasma**; on
  Cinnamon, LXQt and other X11 desktops it is skipped (the daemon's
  `_NET_ACTIVE_WINDOW` focus source is native and complete there),
- installs the udev rule to `/etc/udev/rules.d/` (the one `sudo` step; skip with
  `--no-udev`),
- writes the default config **only if none exists** (never overwrites yours).

Useful flags: `--enable-autostart`, `--no-udev`, `--prefix DIR` (install under
`DIR` instead of `~/.local`).

### Starting / stopping

**Every login, any desktop (recommended):**

```bash
packaging/install.sh --enable-autostart   # installs the XDG entry -> mx4-session-start
```

**systemd (user manager present):**

```bash
systemctl --user start  mx4desktop.service mx4-overlay.service   # this session
systemctl --user enable --now mx4desktop.service mx4-overlay.service   # every login*
systemctl --user stop   mx4-overlay.service mx4desktop.service   # graceful: restores the panel
```

\* `enable` only takes effect on desktops that reach `graphical-session.target`
(GNOME, Plasma); on Cinnamon use the autostart entry above. Using both is safe.
The autostart entry also starts [Familiar](https://github.com/Gingerbreadfork/familiar)'s
`familiard.service` when it is enabled, since on Cinnamon it would not start either;
the daemon is ordered after it.

**OpenRC / runit / s6 / no systemd user manager:**

```bash
mx4d --verbose &                          # daemon; lazy-launches the overlay on demand
pkill -TERM -f 'python.* -m mx4d'         # stop (graceful: restores the Actions Ring panel)
# autostart at login: packaging/install.sh --enable-autostart (as above)
#   or: cp ~/.local/share/mx4desktop/autostart/mx4desktop.desktop ~/.config/autostart/
```

Either way: edit settings with `mx4-config` (or "MX Master 4 Settings" in the menu),
and trigger the ring without a hardware tap with:

```bash
mx4-show            # or the raw call (--type=method_call is required):
dbus-send --session --type=method_call --dest=dev.usidiamond.mx4 /dev/usidiamond/mx4 \
  dev.usidiamond.mx4.Daemon.ShowMenu string:default
```

### Uninstall

```bash
packaging/uninstall.sh           # keeps your config
packaging/uninstall.sh --purge   # also removes ~/.config/mx4desktop/
```

It stops the daemon **first** (SIGTERM → restores the diverted Actions Ring panel),
then removes the binaries, daemon, autostart entry, systemd units (if any), and the
KWin script. It never deletes an autostart entry that is not ours.

### Wayland vs X11 (read this once)

- **Plasma 6 / Wayland:** the overlay appears **center-screen** (a Wayland client
  cannot read the global cursor or place a surface at an absolute x,y). This is
  correct, not a bug. Native-Wayland focus haptics need the optional
  **`mx4-focus-bridge` KWin script** (installed, not enabled):

  ```bash
  kwriteconfig6 --file kwinrc --group Plugins --key mx4-focus-bridgeEnabled true
  qdbus6 org.kde.KWin /KWin reconfigure
  # (or System Settings > Window Management > KWin Scripts)
  ```

- **X11 (Cinnamon, LXQt, Plasma-X11):** the overlay appears **at the cursor**, and
  focus haptics work natively via `_NET_ACTIVE_WINDOW` — **no KWin script needed**.

---

## Debian / Ubuntu

```bash
sudo apt install python3 python3-dbus python3-gi python3-xlib \
  qt6-base-dev qt6-declarative-dev liblayershellqtinterface-dev libxcb1-dev \
  cmake ninja-build g++   # extra-cmake-modules is OPTIONAL — omit it on
                          # Ubuntu 24.04 / Debian bookworm to avoid an ECM+Qt6
                          # versionless-target conflict; CMake falls back to
                          # GNUInstallDirs cleanly.
packaging/install.sh --enable-autostart
```

systemd: enable with `systemctl --user enable --now mx4desktop.service mx4-overlay.service`.
A `.deb` installs into `/usr/bin`, `/lib/udev/rules.d`, `/usr/lib/systemd/user`,
and `/etc/xdg/autostart` (LayerShellQt dev package name may be
`liblayershellqtinterface-dev` or `qml6-module-org-kde-layershell` depending on
release — verify on the target).

## Triggering the ring

The menu opens when the daemon receives `ShowMenu` over D-Bus. Pick whichever way
fits how you want to use the mouse:

1. **A global hotkey or a spare button — recommended, changes nothing else.** Bind the
   installed `mx4-show` helper to a shortcut:
   - **Cinnamon:** System Settings → Keyboard → Shortcuts → Custom Shortcuts → Add custom
     shortcut → command `mx4-show`.
   - **KDE Plasma:** System Settings → Shortcuts → Custom Shortcuts → new → command `mx4-show`.
   - **LXQt:** Preferences → Shortcut Keys → add → command `mx4-show`.

   This does **not** alter any mouse button's existing behaviour.

2. **The haptic touch panel — this REPLACES what the panel does today.** Diverting the
   panel to open the ring *takes it over*, so it stops doing whatever it did before
   (e.g. a window/focus action). Enable only if you want the panel to *be* the ring:
   - `[trigger] divert_panel = auto` (the default; `true` is the same) — the daemon
     captures the panel itself, giving you tap **and** hold. Don't run Solaar alongside
     it: two HID++ managers fight over the receiver.

3. **Directly, for testing:** `mx4-show` (or the raw `dbus-send … ShowMenu`).

> **A mouse button stopped doing its old job?** That's the panel/control having been
> *diverted* for the ring. Restore it: set `[trigger] divert_panel = false`, then trigger
> the ring with `mx4-show` on a hotkey instead. `false` guarantees the panel is never
> touched (the daemon still listens, in case another tool diverts it).

---

## Troubleshooting

- **Daemon can't open the device / permission denied:** the udev rule grants
  `uaccess` to the *active local session*. Re-plug the Bolt receiver or
  `sudo udevadm trigger --subsystem-match=hidraw`. Never run the daemon as root.
- **`mx4d: command not found`:** add `~/.local/bin` to `PATH`
  (`export PATH="$HOME/.local/bin:$PATH"`), or use the package install (`/usr/bin`).
- **Ring appears center-screen on Wayland:** expected (see *Wayland vs X11*).
- **Some waveforms do nothing:** waveforms are **firmware-gated**; the daemon
  falls back to the nearest supported one. `mx4-config` marks unsupported
  waveforms once the daemon is running.

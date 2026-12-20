# Architecture

How `mx-master-4-desktop` is built, as shipped. Three cooperating pieces over the
session D-Bus, sharing one INI file, on top of a single raw-`hidraw` HID++ link.
Runs on **Cinnamon** (X11), **KDE Plasma 6** (Wayland + X11) and **LXQt** (X11); the device + haptics
core is desktop-environment agnostic.

For the device-level reverse-engineering this stands on (HID++ features, the
haptic packet, the trigger control), see [RESEARCH.md](RESEARCH.md). For the
coding conventions, see [CODE_STANDARDS.md](CODE_STANDARDS.md).

---

## 1. Components at a glance

```mermaid
flowchart TB
    dev["MX Master 4<br/>(Bolt receiver / BT)<br/>/dev/hidrawN"]

    subgraph daemon["mx4d — daemon (Python)"]
        direction TB
        hid["HidppTransport<br/>raw HID++ 2.0"]
        eng["HapticEngine<br/>capability-gated plays"]
        trig["TriggerWatcher<br/>divert Actions Ring"]
        src["ambient sources<br/>notifications · focus · sounds"]
        ovc["OverlayController<br/>lazy-launch + Show"]
        io["device-I/O worker thread"]
    end

    overlay["mx4-radial — overlay (C++/Qt6 + QML)<br/>draws the ring · launches actions"]
    configui["mx4-config — settings window (Python + GTK 3)<br/>edits the shared INI · applies live"]
    kwin["mx4-focus-bridge<br/>(KWin script, Plasma-Wayland only)"]
    ini[("~/.config/mx4desktop/config.ini<br/>shared INI")]

    dev <-->|"HID++ read/write"| hid
    src --> io --> eng --> hid
    trig --> hid
    trig -->|"panel press"| ovc
    ovc -->|"D-Bus dev.usidiamond.mx4.Overlay<br/>Show(menuId)"| overlay
    overlay -->|"D-Bus dev.usidiamond.mx4<br/>PlayHaptic (hover/commit)"| eng
    configui -->|"PlayHaptic · SetLevel · GetCapabilities"| eng
    kwin -->|"FocusChanged(app)"| src
    daemon -. reads .-> ini
    overlay -. reads .-> ini
    configui -. reads/writes .-> ini
```

Two processes, **distinct D-Bus names**, so they co-run and each gracefully
no-ops if the other is absent. The daemon owns the HID link and all policy; the
overlay is a separate GUI process so a UI crash never drops the device
connection (and so it can hold a Wayland surface the daemon should not).

| Piece | Language | Binary | Responsibility |
|---|---|---|---|
| **Daemon** | Python (system interpreter, no venv) | `mx4d` (`python -m mx4d`) | device, haptics, trigger, ambient→haptic, overlay control, D-Bus |
| **Overlay** | C++/Qt6 + QML + LayerShellQt | `mx4-radial` | draw the radial ring; launch the chosen action (argv, no shell) |
| **Settings window** | Python + GTK 3 (`mx4d.settings`) | `mx4-config` | edit the rings, app rings, haptics and gestures in the shared INI; saves as you go and asks the daemon to reload; waveform test, capability marking |
| **Focus bridge** | KWin script (JS) | `mx4-focus-bridge` | forward pure-Wayland focus changes to the daemon (opt-in, Plasma only) |

---

## 2. Module map

**Daemon — `daemon/mx4d/`**

| Module | Role |
|---|---|
| `hidpp.py` | the only code that touches the wire: HID++ 2.0 transport, request/response matching, background reader, feature resolution via ROOT |
| `device.py` | locate the MX Master 4 (scan the receiver's HID++ interface, match name); resolve feature indices |
| `haptics.py` | `HapticEngine` — capability gating, level get/set, the proven fire-and-forget play packet, debounce |
| `trigger.py` | `TriggerWatcher` — divert the Actions Ring panel (`0x1B04`), decode press/release, **always restore** on stop |
| `daemon.py` | wires it all together under a GLib mainloop; the device-I/O worker; the session D-Bus object |
| `overlay.py` | `OverlayController` — lazy-launch the overlay and call `Show`, never blocking the mainloop |
| `config.py` | typed view over the INI; defaults; task-manager auto-detection; configparser-compatible save |
| `sources/` | ambient event producers: `notifications.py`, `focus.py`, `sounds.py` |

**Overlay — `overlay/src/`**

| Unit | Role |
|---|---|
| `main.cpp` | app wiring; per-`Show` recreates the `QQuickView` so the Wayland surface role is fresh |
| `OverlayService` | the `dev.usidiamond.mx4.Overlay` D-Bus surface — radial menu (`Show`/`Hide`/`Commit`/`Activate`) plus the flick-to-pick members (`ShowFlickRing`/`BeginFlick`/`SetFlickVector`/`CommitFlick`), and the `Dismissed` signal |
| `RadialController` | QML-facing model: segments, highlight from pointer angle / keyboard, commit → launch |
| `MprisController` | MPRIS2 client backing the media ring: finds the active player, exposes metadata/playback state/position and the player's name and icon to QML, drives play-pause/next/previous/seek/raise |
| `VolumeController` | the default output's volume and mute for the media ring's gauge, through `wpctl` or `pactl` (asynchronous, rapid changes merged) |
| `WindowList` | the open windows on this workspace and monitor for the Window switcher ring, read over Qt's xcb connection (EWMH, `_GTK_WORKAREAS_D<n>` for the monitors); activates the picked one with `_NET_ACTIVE_WINDOW`. The matching rules are in `common/OpenWindows.h` |
| `MenuConfig` | load the `[radial]` menu from the shared INI (or a built-in default) |
| `PlatformWindow` | backend setup: LayerShellQt (Wayland), at-cursor `Qt::Tool` (X11), or fallback |
| `DaemonHaptics` | thin QtDBus client that asks the daemon to buzz on hover/commit |

**Settings window — `daemon/mx4d/settings/`** (`python -m mx4d.settings`, GTK 3, follows the desktop theme): `model.py` (rings, app rings and actions over the shared INI; no GTK, unit-tested), `defaults.py` (the built-in ring, mirroring `common/DesktopDefaults.h`), `apps.py` (installed apps via Gio), `daemonclient.py` (async D-Bus: `ReloadConfig`, `PlayHaptic`, `GetLevel`/`SetLevel`, `GetCapabilities`, `ShowMenu`), `ringpage.py` / `apppage.py` / `hapticspage.py` (the three pages), `widgets.py` (the ring preview, the optional `[settings] accent` override). Every change is saved 0.3 s later through a temp file and a rename, then `ReloadConfig` applies it.

---

## 3. D-Bus contract

Two services on the session bus. **Changing one side requires changing the
other** — these signatures are the integration contract.

| Process | Bus name | Object | Members |
|---|---|---|---|
| Daemon | `dev.usidiamond.mx4` | `/dev/usidiamond/mx4` | `PlayHaptic(s)→b`, `SetLevel(i)→b`, `ShowMenu(s)→b`, `GetCapabilities()→u`, `FocusChanged(s)→b`; signals `TriggerPressed()`, `TriggerReleased()`, `DeviceLost()` |
| Overlay | `dev.usidiamond.mx4.Overlay` | `/dev/usidiamond/mx4/Overlay` | `Show(s menuId)`, `Hide()`, `ShowFlickRing(s menuId)`, `BeginFlick()`, `SetFlickVector(i dx, i dy)`, `CommitFlick()`, `Commit(s actionId)→b`, `Activate(i index)→b`; signals `ActionChosen(s)`, `Dismissed()` |

`ShowMenu` exposes the exact panel-press path over D-Bus, so the full
show → hover → commit → launch chain is testable **without a physical tap**
(`Commit`/`Activate` likewise drive the overlay programmatically on Wayland).
`ShowFlickRing`/`SetFlickVector`/`CommitFlick` drive the thumb-slide
flick-to-pick gesture, and `BeginFlick` turns the same steering on for a ring
already shown (a hold opened it, then the thumb slid) — all driven by the
daemon while the panel is held. A media pick in a media ring keeps the ring
open, so the daemon follows visibility through `Dismissed`, which fires
whenever the overlay closes (commit, cancel, or an external `Hide`), so the
daemon can track visibility for press-again-to-dismiss.

---

## 4. Threading model

The daemon is a single process with several threads. The invariant:
**blocking HID I/O never runs on the mainloop, and D-Bus/overlay work never runs
off it.**

```mermaid
flowchart LR
    subgraph mainloop["GLib mainloop thread"]
        dbus["D-Bus methods<br/>ShowMenu / PlayHaptic / SetLevel"]
        ovl["OverlayController<br/>(launch + bounded name-wait)"]
        sig["signal handlers · watchdog"]
    end
    subgraph reader["hidpp-reader thread"]
        rd["read reports<br/>→ replies / notifications"]
        tcb["trigger press/release callback"]
    end
    subgraph srcthreads["source threads"]
        ns["notifications (private bus monitor)"]
        fs["focus (Xlib)"]
        ss["sounds (pactl/pw-mon)"]
    end
    subgraph worker["mx4-io worker thread"]
        q["bounded queue (64)"]
        w["the ONLY haptic writer<br/>set_level + play"]
    end

    ns & fs & ss -->|"on_event: cheap gating + debounce"| q
    tcb -->|"force_play (buzz)"| q
    tcb -->|"GLib.idle_add"| ovl
    dbus -->|"enqueue"| q
    q --> w --> rd
```

- **`mx4-io` worker** owns *every* haptic write. A notification storm is
  debounced **before** it reaches the queue, so a burst issues zero HID
  round-trips; the queue is bounded so sustained storms coalesce by dropping.
- **`hidpp-reader`** classifies each report as a reply (routed to the waiting
  caller by `(device, feature, function, software-id)`) or an unsolicited
  notification (dispatched to callbacks). The trigger callback runs here and
  marshals overlay/D-Bus work onto the mainloop with `GLib.idle_add`.
- A **watchdog** on the mainloop notices if the reader dies (device unplugged)
  and shuts down cleanly instead of lingering as a zombie.

---

## 5. Ambient event → haptic

```mermaid
sequenceDiagram
    participant S as source thread
    participant D as Mx4Daemon.on_event<br/>(source thread)
    participant Q as io queue
    participant W as mx4-io worker
    participant H as HidppTransport
    participant M as the motor

    S->>D: Event(kind, meta)
    Note over D: master enable? quiet hours?<br/>per-source enabled?
    D->>D: should_play() — debounce here
    alt debounced / disabled
        D-->>S: drop (zero HID I/O)
    else play
        Note over D: critical notification →<br/>SHARP_COLLISION
        D->>Q: put_nowait(play, waveform, intensity)
        Q->>W: dequeue
        W->>H: set_level (cached, skipped if unchanged / coexist)
        W->>H: write play packet (fire-and-forget)
        H->>M: buzz
    end
```

Sources and their mechanisms (all degrade gracefully — a missing dependency
disables just that source):

| Source | Mechanism | Default waveform |
|---|---|---|
| **Notifications** | passive monitor of `org.freedesktop.Notifications.Notify` on a **private** bus connection (or a `dbus-monitor` subprocess fallback); urgency 2 → stronger | `HAPPY_ALERT` → critical `SHARP_COLLISION` |
| **Focus change** | X11 `_NET_ACTIVE_WINDOW` via Xlib (covers Xwayland); pure-Wayland via the optional KWin `FocusChanged` bridge | `SUBTLE_COLLISION` |
| **System sounds** | `pactl subscribe` / `pw-mon` new playback stream (coarse; **off by default**) | `DAMP_COLLISION` |

> The notifications monitor MUST use a **private** D-Bus connection.
> `BecomeMonitor` turns a whole connection receive-only; doing it on the shared
> session bus would silently destroy the daemon's own `dev.usidiamond.mx4`
> service name.

---

## 6. Summoning the ring (trigger → overlay → action)

```mermaid
sequenceDiagram
    participant U as user
    participant T as TriggerWatcher / ShowMenu
    participant O as OverlayController
    participant V as mx4-radial overlay
    participant H as HapticEngine

    U->>T: tap Actions Ring panel (or D-Bus ShowMenu)
    T->>H: force_play(trigger waveform) — confirm tick
    T->>O: show_menu(menuId)   [marshalled onto mainloop]
    alt overlay already on the bus
        O->>V: Overlay.Show(menuId)
    else overlay absent
        O->>V: launch process ([overlay] command)
        O->>O: bounded GLib poll for the bus name (≤5 s)
        O->>V: Overlay.Show(menuId) once it appears
    end
    V->>V: load [radial] menu, draw the ring (center = Task Manager)
    loop pointer moves between segments
        V->>H: PlayHaptic(SUBTLE_COLLISION) — debounced tick
    end
    U->>V: release on a segment (or center)
    V->>H: PlayHaptic(HAPPY_ALERT) — confirm
    V->>V: QProcess::startDetached(argv) — launch action, no shell
    V-->>O: ActionChosen(id) then ring dismisses, overlay stays resident
```

**Summoning the ring:**

1. **Panel tap / hold (primary).** Once the Actions Ring panel (`0x1B04`, CID
   `0x01A0`) is diverted, the daemon distinguishes a **tap** from a
   **press-and-hold** (threshold `[trigger] hold_threshold`); each summons a
   configurable ring: a tap the focused app's ring or `tap_menu` (the main
   ring by default), a hold `hold_menu` (the Media controls ring by default).
   The daemon owns the divert itself — see §7.
2. **`mx4-show`** — a tiny `dbus-send` wrapper (`packaging/bin/mx4-show`) calling
   `Daemon.ShowMenu`; bind it to any keyboard/mouse shortcut.
3. **D-Bus `ShowMenu(menuId)`** — the programmatic entry the others use, and the
   test seam (no physical tap needed).

---

## 7. Capturing the panel (`divert_panel`)

`[trigger] divert_panel` decides whether the daemon captures (diverts) the
Actions Ring panel:

* `auto` (the default) or `true` — the daemon diverts the panel, together with
  raw-XY reporting, via a confirmed HID++ request. Tap, hold and flick work out
  of the box. The divert is re-applied whenever the receiver reports that the
  mouse reconnected, or when another program's `setCidReporting` reply shows it
  released the panel (Familiar does, several times per start; at most ten
  times a minute, then once more when the minute clears),
  and always restored on shutdown.
* `false` — the daemon never touches the panel and only listens, in case
  another tool diverts it. Haptics, ambient mapping and overlay control still
  work.

**Only one HID++ manager can own the receiver.** Solaar or Logi Options+ running
at the same time would fight over the divert, so quit them. Tools that only
divert *other* controls, such as Familiar for the buttons and wheels, coexist
fine: replies are matched by software id, so each program only takes its own.
(An earlier "Solaar coexistence" mode, which deferred the panel to a running
Solaar, was removed in this fork.)

---

## 8. Configuration — one shared INI

`~/.config/mx4desktop/config.ini` (honoring `XDG_CONFIG_HOME`) is read by all
three programs. It is a **contract**: the daemon parses it with Python
`configparser`; the overlay and config GUI use Qt `QSettings`. Because
`QSettings`'s INI *writer* escapes section names and uses `\` subgroup
separators (which `configparser` cannot read), the config GUI **hand-emits** a
configparser-compatible INI (literal `:` in section names, literal `/` in keys)
and **preserves unknown keys** on save.

```ini
[ambient]
enabled = true          ; master switch for ambient haptics
quiet_hours = false
debounce_interval = 0.12

[source:notification]   ; + [source:focus], [source:sound]
enabled = true
waveform = HAPPY_ALERT  ; critical urgency upgrades to SHARP_COLLISION
intensity = 70

[trigger]
divert_panel = auto     ; auto / true = capture the panel | false = never touch it
waveform = HAPPY_ALERT  ; played on a trigger press

[radial]
center/command = gnome-system-monitor  ; auto-detected Task Manager (no shell)
center/label = Task Manager
center/icon = utilities-system-monitor
default_menu = default
count = 6               ; + 1/id, 1/label, 1/icon, 1/command … per segment

[app_rings]             ; per-app rings: window class = ring id
com.microsoft.vscode = editor  ; a tap over VS Code shows [radial:editor]

[overlay]
command = mx4-radial    ; how the daemon lazily launches the overlay
```

**Per-app rings.** On a tap, a flick or an empty `ShowMenu`, the daemon looks up
the focused window's `WM_CLASS` (X11 `_NET_ACTIVE_WINDOW`; the KWin bridge's last
`FocusChanged` app in a Wayland session) only when `[app_rings]` lists any app,
and passes the mapped ring id to `Overlay.Show()`. The overlay already resolves
any id to `[radial:<id>]`, so per-app rings needed no overlay change. The daemon
re-reads `[app_rings]` when the file changes, like the overlay re-reads rings on
every show. Shortcut slots use the `mx4-keys` helper, which waits for the focus
to leave the ring before sending keys with `xdotool`.

The radial **center action defaults to the auto-detected Task Manager**: the
running desktop's own monitor first (`gnome-system-monitor` on Cinnamon,
`plasma-systemmonitor` on KDE, `qps` / `lxtask` on LXQt), then
`plasma-systemmonitor` → `qps` → `lxtask` → `gnome-system-monitor` →
`ksysguard` → `xterm -e htop`, first present on `PATH`. The daemon, overlay and
config GUI use the **same order** so all three agree. The rest of the built-in
ring comes from `common/DesktopDefaults.h`, shared by the overlay and the config
GUI, and uses the desktop's own tools (Cinnamon's menu, D-Bus workspace switch
and screensaver; KRunner and KWin on Plasma).

---

## 9. Per-desktop behaviour

| Concern | Plasma 6 Wayland | Cinnamon / Plasma 6 / LXQt X11 |
|---|---|---|
| Overlay surface | LayerShellQt `LayerOverlay`, keyboard `OnDemand`, **center-screen** (Wayland can't read the cursor or place absolutely) | frameless `Qt::Tool`, top-most, **at the cursor** |
| Focus events | Xwayland via `_NET_ACTIVE_WINDOW`; pure-Wayland via opt-in `mx4-focus-bridge` | native `_NET_ACTIVE_WINDOW` (complete) |
| Init | systemd user units *or* XDG autostart | XDG autostart (no `systemctl --user` on OpenRC/runit/s6); on Cinnamon the autostart entry starts the systemd units, since `graphical-session.target` is never reached |

The installer is **init-agnostic** (XDG autostart primary; systemd user units
additionally on systemd) and installs the KWin focus-bridge **only on Plasma**
(never enabled automatically).

---

## 10. Gotchas (hard-won; don't relearn)

- **Firmware gates waveforms.** The tested unit's mask is `0x0001003C` — only
  `SHARP/DAMP/SUBTLE_COLLISION`, `HAPPY_ALERT`, and an undocumented `0x10`.
  `COMPLETED`, `WAVE`, `JINGLE`, … are silently ignored. Always gate + fall back.
- **`hidraw` node numbers are volatile** across reboots/re-pairing — never
  hardcode them; the daemon auto-detects the receiver's HID++ interface.
  `MX4_HIDRAW` / `MX4_DEVICE_INDEX` override deterministically.
- **`BecomeMonitor` on the shared bus is fatal** — it makes the connection
  receive-only and kills the daemon's own bus name. Use a private connection.
- **All blocking HID I/O must leave the GLib mainloop** (the device-I/O worker),
  or notification dispatch stalls and `set_level` times out.
- **Never probe the receiver's non-HID++ interfaces.** A write there fails with
  EPIPE and the stall also fails the *next* write on the receiver, even another
  program's. The scan only opens nodes whose report descriptor declares the
  HID++ reports (0x10/0x11).
- **Wayland overlay must be window type `toolbar`** (not `dock`) or it receives
  no keyboard (Escape-to-dismiss breaks).
- **Trigger-divert restore on shutdown may need a retry** — attempt 1 can time
  out; attempt 2 succeeds, then a fire-and-forget last resort. The panel always
  ends up non-diverted.

---

## Out of scope (v1)

- Driving the mouse's *internal* on-device Actions Ring (undecoded; would need a
  Windows USB capture). We render our own overlay instead.
- Custom/arbitrary haptic waveforms — firmware exposes only the pre-baked set
  plus a global 0–100 level.
- Cursor-anchoring the overlay on Wayland — needs a small C++ KWin effect plugin
  to expose the cursor position (the Kando pattern); center-screen for now.

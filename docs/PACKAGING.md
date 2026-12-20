# Packaging & Install Guide — mx-master-4-desktop

Packaging documentation for **mx-master-4-desktop** on Debian/Ubuntu (apt/dpkg).

On any other distribution, use `./install.sh` from a checkout: it installs the build and
runtime dependencies with apt, dnf, pacman or zypper, builds both apps, and installs
everything under `~/.local` (see `docs/INSTALL.md`). Distro recipes for Arch, Fedora and
Gentoo were dropped from this fork because nobody could build or test them.

## Overview

- **License:** MIT (see `LICENSE` at the repo root).
- **Version:** 0.1.0.
- **Runtime model:** the daemon runs on the **system Python** — there is **no virtualenv** —
  and it **never runs as root**. It runs as a per-user session process (XDG autostart or, where
  available, a `systemctl --user` unit). Hardware access is granted by the shipped udev
  `uaccess` rule, not by privilege.
- **Userland helpers** are shipped and must be present in every package:
  - `mx4-show` — invokes the Actions Ring overlay (requires `dbus-send`).
  - `mx4-media` — media actions: play/pause, skip, seek and show the player over MPRIS
    (`dbus-send`), volume and mute through `wpctl` or `pactl`. `mx4-playpause` is its older
    name, a small wrapper that must ship next to it.
  - `mx4-screenshot` — screenshots (area, window, screen; saved or copied) through the
    desktop's own tool: `cinnamon-screenshot` (Cinnamon 6.8), `gnome-screenshot`,
    Spectacle or `xfce4-screenshooter`. Notifies
    with `notify-send`.
  - `mx4-window` — window actions on the window under the ring: the desktop's own
    shortcuts (Cinnamon/GNOME settings via `gsettings` + `xdotool`, KWin over D-Bus), else
    EWMH through `wmctrl` and `xdotool`.
  - `mx4-power` — lock, screen off, suspend, and log out / restart / shut down through the
    desktop's own confirmation dialog (`zenity` elsewhere; never without asking).
  - `mx4-workspace` — switch workspaces, move a window along, overview, Scale, new
    workspace, show desktop (Cinnamon D-Bus and shortcuts, KWin, else EWMH).
  - `mx4-keys` — sends a keyboard shortcut to the app under the ring, for per-app rings
    (needs `xdotool` and `xprop`).

After installing, **re-plug the Logitech Bolt receiver once** so the shipped udev
uaccess rule grants your login session access to the device, then run `mx4-config` to set up
haptics and the Actions Ring.

### Build status

The Debian packaging is lint-checked; a full `dpkg-buildpackage` run has not been done yet.
CI builds both apps from source on Ubuntu 24.04 (the base of Linux Mint 22) on every push and
pull request, with the same dependency set `install.sh` uses.

---

## Debian / Ubuntu (apt / dpkg)

Packaging lives in `packaging/debian/`. Targets **Debian 12+ (bookworm/trixie) and Ubuntu
24.04+**.

### Build and install the .deb from source

```sh
# Build and install the .deb from source (Debian 12+/Ubuntu 24.04+):
sudo apt update
sudo apt install -y build-essential devscripts debhelper cmake ninja-build pkg-config qt6-base-dev qt6-declarative-dev liblayershellqtinterface-dev libxcb1-dev python3
cd mx-master-4-linux-desktop
cp -r packaging/debian debian
dpkg-buildpackage -us -uc -b
sudo apt install -y ../mx-master-4-desktop_0.1.0-2_*.deb   # apt pulls runtime deps (python3-dbus, python3-gi, python3-xlib, qml6 modules, dbus-bin, layer-shell runtime)
# Then, per-user: log out/in (or `systemctl --user enable --now mx4desktop.service mx4-overlay.service`), or run `mx4d --verbose &`. Configure with `mx4-config`.
# Re-plug the receiver once so the shipped udev uaccess rule (/lib/udev/rules.d/70-mx-master-4.rules) grants your session access.
```

### Build from source vs. install a built package

There is no prebuilt `.deb` published yet; you build it from the in-tree `packaging/debian/`
directory with `dpkg-buildpackage`, then `apt install` the resulting `.deb` (apt resolves the
runtime dependencies). The current changelog version is **`0.1.0-2`** (the `-2` revision records
the packaging corrections below).

### Dependencies

Package names were cross-checked against the live Debian package database.

- **Build-Depends:** `build-essential`, `debhelper`, `cmake`, `ninja-build`, `pkg-config`,
  `qt6-base-dev`, `qt6-declarative-dev`, `liblayershellqtinterface-dev`, `libxcb1-dev` (the
  Window switcher ring reads the open windows over xcb), `python3`.
- **Runtime Depends:** `python3` + `python3-dbus`, `python3-gi`, `python3-gi-cairo`,
  `gir1.2-gtk-3.0` (the `mx4-config` settings window is Python + GTK 3), `python3-xlib`; the
  overlay's QML modules including `qml6-module-qtquick-templates`; `dbus-bin | dbus` (`dbus-send` lives in `dbus-bin` on trixie, `dbus`
  on bookworm); and `liblayershellqtinterface6 | liblayershellqtinterface5` (trixie ships 6.x,
  bookworm/Ubuntu 24.04 ship 5.x).
- **Recommends:** `wireplumber | pulseaudio-utils` (`wpctl` or `pactl`, for the media
  ring's volume gauge and the `mx4-media` volume actions); `gnome-screenshot |
  cinnamon (>= 6.8.5) | kde-spectacle | xfce4-screenshooter` (Cinnamon 6.8.5 and later
  ship `cinnamon-screenshot`; `gnome-screenshot` stays first, so apt never pulls in a whole
  desktop for it), `libnotify-bin` and `xdg-user-dirs` (`mx4-screenshot`);
  `wmctrl` (`mx4-window` actions the desktop has no shortcut for); `zenity` (`mx4-power`'s
  confirmation where the desktop has no dialog of its own); `xdotool` and `x11-utils`
  (`mx4-keys` shortcut slots and the Cinnamon menu slot of the built-in ring).

### What was fixed

- `debian/rules` did not install `mx4-playpause`; added
  `install -Dm755 packaging/bin/mx4-playpause` to `override_dh_auto_install`.
- Added `Depends: dbus-bin | dbus` (needed by `mx4-show`; fallback for `mx4-playpause`).
- Added `Recommends: qdbus-qt6` for the `qdbus6` fast path.
- Re-pinned the layer-shell runtime to `liblayershellqtinterface6 | liblayershellqtinterface5`
  so Wayland layer-shell resolves on both bookworm/Ubuntu 24.04 (5.x) and trixie (6.x).
- Added `qml6-module-qtquick-templates` to Depends.
- Documented both helpers in the package long description; added the `0.1.0-2` changelog entry.

### Residual risks / caveats

- **Full `dpkg-buildpackage` + `lintian` were not run** (resource-aware skip; no native Debian
  toolchain on the Gentoo host, and the only cached image, `ubuntu:24.04`, lacks
  `dpkg-dev`/`devscripts`/`lintian`). Static structure, makefile parse (`make -f rules -n`),
  shell syntax, and every dependency name were verified instead. *Packaging is lint-checked;
  full build not yet run on Debian.*
- `Build-Depends liblayershellqtinterface-dev` resolves to 5.27 on bookworm/Ubuntu 24.04 and 6.x
  on trixie; the quilt patch `layershellqt-setdesiredsize-compat.patch` handles the 5.x vs 6.x
  API split, but the actual compile against both was not executed here.
- `shlibs:Depends` will add the concrete `liblayershellqtinterfaceN` runtime at build time from
  the linked `.so`; the explicit Recommends is a belt-and-suspenders fallback for X11-only builds
  where the lib is not linked.

---

## Notes

- **No release tag exists yet.** The Debian recipe builds from an in-tree tarball; cutting a
  `v0.1.0` tag is the prerequisite for a versioned release package.
- **Daemon is per-user, never root**, on system Python with no venv. It is not enabled by
  default — start it via XDG autostart or `systemctl --user enable --now`. After install,
  re-plug the receiver once for udev uaccess and run `mx4-config`.

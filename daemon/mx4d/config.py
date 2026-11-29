"""Configuration: INI at ``~/.config/mx4desktop/config.ini`` with sane defaults.

The config drives the daemon entirely: master enable, per-source waveform +
intensity + enable, trigger behaviour, quiet hours, and a ``[radial]`` section
whose default center action launches the auto-detected task manager / system
monitor for the running desktop environment.

The file is created with defaults on first run and never silently overwritten;
unknown keys are preserved on save.
"""

from __future__ import annotations

import configparser
import logging
import os
import shutil
from dataclasses import dataclass
from typing import Optional

from .sources import KIND_FOCUS, KIND_NOTIFICATION, KIND_SOUND

logger = logging.getLogger(__name__)

CONFIG_DIR = os.path.join(
    os.environ.get("XDG_CONFIG_HOME", os.path.expanduser("~/.config")),
    "mx4desktop",
)
CONFIG_PATH = os.path.join(CONFIG_DIR, "config.ini")

# [trigger] divert_panel: "auto" (the default) and "true" capture the Actions
# Ring panel; "false" never captures it (the daemon only listens, for a panel
# another tool diverts). "auto" used to mean "defer to a running Solaar"; that
# mode is gone, so existing configs keep working and now simply capture.
DIVERT_AUTO = "auto"
DIVERT_TRUE = "true"
DIVERT_FALSE = "false"
DIVERT_DEFAULT = DIVERT_AUTO

# [trigger] hold_menu: the ring a hold of the panel opens. "media" is the
# built-in Media controls ring (a [radial:media] section replaces it).
MEDIA_RING = "media"
HOLD_MENU_DEFAULT = MEDIA_RING


def parse_divert_panel(value: str) -> str:
    """Normalise a ``divert_panel`` value to ``"auto"`` / ``"true"`` / ``"false"``.

    Tri-state with exact bool back-compat: the legacy truthy spellings
    (``1``/``true``/``yes``/``on``) map to ``"true"`` and the falsy ones
    (``0``/``false``/``no``/``off``) to ``"false"`` — so existing configs behave
    identically to before. ``auto`` maps to ``"auto"``. Anything unrecognised
    falls back to the default (``"auto"``) so a typo never silently disables the
    trigger.
    """
    s = (value or "").strip().lower()
    if s == DIVERT_AUTO:
        return DIVERT_AUTO
    if s in ("1", "true", "yes", "on"):
        return DIVERT_TRUE
    if s in ("0", "false", "no", "off"):
        return DIVERT_FALSE
    return DIVERT_DEFAULT


DESKTOP_CINNAMON = "cinnamon"
DESKTOP_PLASMA = "plasma"
DESKTOP_LXQT = "lxqt"
DESKTOP_OTHER = ""


def current_desktop(environ: Optional[dict[str, str]] = None) -> str:
    """Return the running desktop: one of the ``DESKTOP_*`` constants.

    ``XDG_CURRENT_DESKTOP`` is a colon list ("X-Cinnamon", "KDE", "LXQt",
    "ubuntu:GNOME"); ``DESKTOP_SESSION`` is the fallback. Mirrors
    ``currentDesktop()`` in common/DesktopDefaults.h.
    """
    env = os.environ if environ is None else environ
    names = env.get("XDG_CURRENT_DESKTOP", "").split(":")
    if not any(n.strip() for n in names):
        names = [env.get("DESKTOP_SESSION", "")]
    for raw in names:
        name = raw.strip().lower()
        if name in ("x-cinnamon", "cinnamon"):
            return DESKTOP_CINNAMON
        if name in ("kde", "plasma"):
            return DESKTOP_PLASMA
        if name == "lxqt":
            return DESKTOP_LXQT
    return DESKTOP_OTHER


# Ordered task-manager candidates: (binary, full command). The center radial
# action defaults to the first candidate whose binary is present: the running
# desktop's own monitor first, then KDE, LXQt and generic ones, then a terminal
# htop as the universal fallback. Must match common/DesktopDefaults.h.
TASK_MANAGER_CANDIDATES: list[tuple[str, str]] = [
    ("plasma-systemmonitor", "plasma-systemmonitor"),
    ("qps", "qps"),
    ("lxtask", "lxtask"),
    ("gnome-system-monitor", "gnome-system-monitor"),
    ("ksysguard", "ksysguard"),
]
DESKTOP_TASK_MANAGERS: dict[str, list[tuple[str, str]]] = {
    DESKTOP_CINNAMON: [("gnome-system-monitor", "gnome-system-monitor")],
    DESKTOP_PLASMA: [("plasma-systemmonitor", "plasma-systemmonitor")],
    DESKTOP_LXQT: [("qps", "qps"), ("lxtask", "lxtask")],
}
# Final fallback always works if a terminal + htop exist; if not, still returned
# as the documented default so the config is never empty.
TASK_MANAGER_FALLBACK = "xterm -e htop"


def detect_task_manager(desktop: Optional[str] = None) -> str:
    """Return a command to launch the system task manager / monitor.

    Probes the desktop's own monitor, then :data:`TASK_MANAGER_CANDIDATES` in
    order, and returns the first whose binary is on ``PATH``; otherwise
    ``xterm -e htop``. ``desktop`` defaults to :func:`current_desktop`.
    """
    if desktop is None:
        desktop = current_desktop()
    candidates = DESKTOP_TASK_MANAGERS.get(desktop, []) + TASK_MANAGER_CANDIDATES
    for binary, command in candidates:
        if shutil.which(binary) is not None:
            return command
    # Prefer the documented terminal fallback only if both parts exist.
    if shutil.which("xterm") is not None and shutil.which("htop") is not None:
        return TASK_MANAGER_FALLBACK
    if shutil.which("htop") is not None:
        return "htop"
    return TASK_MANAGER_FALLBACK


@dataclass
class SourceConfig:
    """Per-source haptic mapping."""

    enabled: bool
    waveform: str
    intensity: int  # 0..100 master level applied while this source plays


@dataclass
class Mx4Config:
    """Typed view over the INI file."""

    # [ambient]
    ambient_enabled: bool
    quiet_hours_enabled: bool
    debounce_interval: float
    # Apply each source's ``intensity`` before it buzzes. The MX4 has only ONE
    # haptic level, shared with the thumb panel's own feedback and set by tools
    # like Familiar, so this changes the mouse's global haptic strength. Off by
    # default: ambient buzzes then play at whatever level the user has set.
    per_source_intensity: bool
    # per-source
    sources: dict[str, SourceConfig]
    # [trigger]
    # "auto" / "true" (capture the panel) or "false" (never capture it).
    divert_panel: str
    trigger_waveform: str
    # Press-and-hold threshold (s) splitting a panel tap from a hold.
    trigger_hold_threshold: float
    # Menu id shown on a tap vs. a hold of the panel. Empty -> the default menu
    # (radial_default_menu). The overlay resolves a menu id to its [radial:<id>]
    # section, falling back to [radial] / the built-in ring.
    trigger_tap_menu: str
    # The ring a hold of the panel opens (default: the Media controls ring).
    trigger_hold_menu: str
    # Thumb-slide (flick) gesture. Uses the raw-XY reporting the daemon enables
    # when it captures the panel; inert otherwise. ``trigger_flick`` gates
    # the whole slide-driven behaviour (flick-to-pick, also in a held ring);
    # ``trigger_flick_start`` is the raw-sensor displacement magnitude a press
    # must accumulate before it is treated as a flick rather than a tap/hold.
    trigger_flick: bool
    trigger_flick_start: int
    # [radial]
    radial_center_action: str
    radial_center_label: str
    radial_center_icon: str
    radial_default_menu: str
    # [overlay]
    overlay_command: str
    # raw parser kept so unknown keys survive a save().
    _parser: configparser.ConfigParser

    # -- per-source helpers ---------------------------------------------
    def source(self, kind: str) -> SourceConfig:
        """Return the :class:`SourceConfig` for a source kind."""
        return self.sources[kind]

    # -- persistence -----------------------------------------------------
    def save(self, path: str = CONFIG_PATH) -> None:
        """Write the current values back to ``path`` (creating the dir)."""
        # Sync dataclass fields back into the parser before writing.
        p = self._parser
        _set(p, "ambient", "enabled", _b(self.ambient_enabled))
        _set(p, "ambient", "quiet_hours", _b(self.quiet_hours_enabled))
        _set(p, "ambient", "debounce_interval", str(self.debounce_interval))
        _set(p, "ambient", "per_source_intensity", _b(self.per_source_intensity))
        for kind, sc in self.sources.items():
            section = "source:%s" % kind
            _set(p, section, "enabled", _b(sc.enabled))
            _set(p, section, "waveform", sc.waveform)
            _set(p, section, "intensity", str(sc.intensity))
        # Tri-state value written verbatim ("auto"/"true"/"false"); never coerced
        # through _b(), or "auto" would silently degrade to "false".
        _set(p, "trigger", "divert_panel", parse_divert_panel(self.divert_panel))
        _set(p, "trigger", "waveform", self.trigger_waveform)
        _set(p, "trigger", "hold_threshold", str(self.trigger_hold_threshold))
        _set(p, "trigger", "tap_menu", self.trigger_tap_menu)
        _set(p, "trigger", "hold_menu", self.trigger_hold_menu)
        _set(p, "trigger", "flick", _b(self.trigger_flick))
        _set(p, "trigger", "flick_start", str(self.trigger_flick_start))
        # Use the SAME key the C++ overlay reads (QSettings "center/command")
        # so a user editing the shared INI affects both processes. The legacy
        # "center_action" key is still read on load for backward compatibility.
        _set(p, "radial", "center/command", self.radial_center_action)
        # Preserve the GUI-set center label/icon (the config GUI is the authority
        # for these). Do NOT hardcode them, or a user's custom center label/icon
        # is silently lost whenever the daemon (re)writes the file.
        _set(p, "radial", "center/label", self.radial_center_label)
        _set(p, "radial", "center/icon", self.radial_center_icon)
        _set(p, "radial", "default_menu", self.radial_default_menu)
        # [overlay]: how the daemon lazily launches the radial overlay process.
        _set(p, "overlay", "command", self.overlay_command)

        write_parser_atomically(p, path)
        logger.debug("saved config to %s", path)


def write_parser_atomically(parser: configparser.ConfigParser, path: str) -> None:
    """Write ``parser`` to ``path`` via a temp file and a rename.

    The daemon re-reads the file when it changes, and the overlay on every
    show; an in-place write could be read half-done.
    """
    directory = os.path.dirname(path) or "."
    os.makedirs(directory, exist_ok=True)
    tmp = os.path.join(directory, ".%s.%d.tmp" % (os.path.basename(path), os.getpid()))
    try:
        with open(tmp, "w", encoding="utf-8") as fh:
            parser.write(fh)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _b(value: bool) -> str:
    return "true" if value else "false"


def _set(parser: configparser.ConfigParser, section: str, key: str, value: str) -> None:
    if not parser.has_section(section):
        parser.add_section(section)
    parser.set(section, key, value)


def _new_parser() -> configparser.ConfigParser:
    """A parser that keeps values verbatim (no ``%`` interpolation).

    Commands and URLs legitimately contain ``%`` (``date +%H:%M``, ``%20``);
    configparser's default interpolation raises on those and the daemon
    would fail to start. The overlay and settings window read values
    verbatim too (common/RawIni.h).
    """
    return configparser.ConfigParser(interpolation=None)


def _default_parser() -> configparser.ConfigParser:
    """Build a parser pre-populated with all default values."""
    p = _new_parser()
    p["ambient"] = {
        "enabled": "true",
        "quiet_hours": "false",
        "debounce_interval": "0.12",
        # Off: never change the mouse's global haptic level for ambient events
        # (see Mx4Config.per_source_intensity).
        "per_source_intensity": "false",
    }
    # Per-source defaults: notification (alert), focus (subtle), sound (knock).
    p["source:%s" % KIND_NOTIFICATION] = {
        "enabled": "true",
        "waveform": "HAPPY_ALERT",
        # critical-urgency notifications upgrade to SHARP_COLLISION in the daemon
        # (see daemon.py CRITICAL_WAVEFORM).
        "intensity": "70",
    }
    p["source:%s" % KIND_FOCUS] = {
        "enabled": "true",
        "waveform": "SUBTLE_COLLISION",
        "intensity": "40",
    }
    p["source:%s" % KIND_SOUND] = {
        "enabled": "false",  # opt-in; coarse + often redundant with notifications
        # KNOCK (0x0C) is not present on observed MX4 firmware; DAMP_COLLISION
        # is. The engine still falls back at runtime if a waveform is missing.
        "waveform": "DAMP_COLLISION",
        "intensity": "50",
    }
    p["trigger"] = {
        # "auto" / "true" capture the panel; "false" never captures it.
        "divert_panel": DIVERT_DEFAULT,
        # COMPLETED (0x07) is NOT supported by the observed MX4 firmware
        # (capability mask 0x0001003C). HAPPY_ALERT is, and reads as a clear
        # confirmation tick; the engine also falls back if this is unsupported.
        "waveform": "HAPPY_ALERT",
        # Press-and-hold threshold (s) splitting a tap from a hold of the panel.
        "hold_threshold": "0.4",
        # Which menu a tap vs. a hold opens. Empty -> the default menu. They are
        # separate so a tap and a hold can summon different rings if desired.
        "tap_menu": "",
        # The ring a hold opens; "media" is the built-in Media controls ring
        # (or [radial:media]), "default" the main ring, or any [radial:<id>].
        "hold_menu": HOLD_MENU_DEFAULT,
        # Thumb-slide gesture: while pressed, a slide opens the ring and the
        # highlighted segment follows the slide direction (release activates);
        # a slide after a hold steers the ring the hold opened the same way.
        # Uses the raw-XY reporting enabled together with the capture; harmless
        # when off. flick_start is the raw displacement that distinguishes a slide
        # from an incidental wobble during a tap/hold (bigger = harder to trigger).
        "flick": "true",
        "flick_start": "260",
    }
    # Shared with the C++ overlay's MenuConfig (QSettings "center/command").
    p["radial"] = {
        "center/command": detect_task_manager(),
        "center/label": "Task Manager",
        "center/icon": "utilities-system-monitor",
        # Menu id the daemon passes to Overlay.Show() on a trigger press; the
        # overlay maps "default" -> [radial], any other id -> [radial:<id>].
        "default_menu": "default",
    }
    # How the daemon launches the overlay process when its bus name is absent.
    # Default is the bare binary name (resolved on PATH, e.g. installed to
    # ~/.local/bin/mx4-radial); an absolute path is accepted for dev/testing.
    p["overlay"] = {
        "command": "mx4-radial",
    }
    return p


def _build(parser: configparser.ConfigParser) -> Mx4Config:
    """Construct a typed :class:`Mx4Config` from a parser (filling defaults)."""
    defaults = _default_parser()

    def get(section: str, key: str, fallback: Optional[str] = None) -> str:
        if parser.has_option(section, key):
            return parser.get(section, key)
        if fallback is not None:
            return fallback
        return defaults.get(section, key)

    def getbool(section: str, key: str) -> bool:
        return get(section, key).strip().lower() in ("1", "true", "yes", "on")

    def getint(section: str, key: str) -> int:
        try:
            return int(get(section, key))
        except ValueError:
            return int(defaults.get(section, key))

    def getfloat(section: str, key: str) -> float:
        try:
            return float(get(section, key))
        except ValueError:
            return float(defaults.get(section, key))

    sources: dict[str, SourceConfig] = {}
    for kind in (KIND_NOTIFICATION, KIND_FOCUS, KIND_SOUND):
        section = "source:%s" % kind
        sources[kind] = SourceConfig(
            enabled=getbool(section, "enabled"),
            waveform=get(section, "waveform"),
            intensity=getint(section, "intensity"),
        )

    # Radial center action. Prefer the overlay-shared "center/command" key, fall
    # back to the legacy "center_action", and finally auto-detect if both are
    # absent/empty so the contract (center == task manager) always holds.
    center = get("radial", "center/command", fallback="").strip()
    if not center:
        center = get("radial", "center_action", fallback="").strip()
    if not center:
        center = detect_task_manager()

    center_label = get("radial", "center/label", fallback="").strip() or "Task Manager"
    center_icon = (
        get("radial", "center/icon", fallback="").strip() or "utilities-system-monitor"
    )
    default_menu = get("radial", "default_menu", fallback="").strip() or "default"
    overlay_command = get("overlay", "command", fallback="").strip() or "mx4-radial"

    return Mx4Config(
        ambient_enabled=getbool("ambient", "enabled"),
        quiet_hours_enabled=getbool("ambient", "quiet_hours"),
        debounce_interval=getfloat("ambient", "debounce_interval"),
        per_source_intensity=getbool("ambient", "per_source_intensity"),
        sources=sources,
        divert_panel=parse_divert_panel(get("trigger", "divert_panel")),
        trigger_waveform=get("trigger", "waveform"),
        trigger_hold_threshold=getfloat("trigger", "hold_threshold"),
        trigger_tap_menu=get("trigger", "tap_menu", fallback="").strip(),
        trigger_hold_menu=get("trigger", "hold_menu", fallback="").strip()
        or HOLD_MENU_DEFAULT,
        trigger_flick=getbool("trigger", "flick"),
        trigger_flick_start=getint("trigger", "flick_start"),
        radial_center_action=center,
        radial_center_label=center_label,
        radial_center_icon=center_icon,
        radial_default_menu=default_menu,
        overlay_command=overlay_command,
        _parser=parser,
    )


def default_config() -> Mx4Config:
    """Return a config populated entirely with defaults (no file I/O)."""
    return _build(_default_parser())


def load_config(
    path: str = CONFIG_PATH, *, write_defaults: bool = True, strict: bool = False
) -> Mx4Config:
    """Load the config from ``path``, creating it with defaults if absent.

    :param write_defaults: write a fully-populated default file on first run so
        users have something to edit.
    :param strict: raise instead of falling back to defaults when the file
        cannot be read or parsed (a live reload keeps the running config).
    """
    parser = _new_parser()
    if os.path.exists(path):
        try:
            parser.read(path, encoding="utf-8")
        except (OSError, configparser.Error) as exc:
            if strict:
                raise
            logger.warning("could not read %s (%s); using defaults", path, exc)
            parser = _new_parser()
    config = _build(parser)
    if write_defaults and not os.path.exists(path):
        try:
            config.save(path)
            logger.info("wrote default config to %s", path)
        except OSError as exc:
            logger.warning("could not write default config: %s", exc)
    return config


# [app_rings]: the focused app's own ring. Keys are window classes (WM_CLASS
# instance or class, matched case-insensitively), values are ring ids, each a
# [radial:<id>] section the overlay already knows how to show:
#
#   [app_rings]
#   com.microsoft.vscode = editor
#   antigravity-ide = editor
#
# Read on every trigger (cached by mtime) so edits apply without a restart,
# the same way the overlay re-reads its rings on every show.
APP_RINGS_SECTION = "app_rings"


def read_app_rings(path: str = CONFIG_PATH) -> dict[str, str]:
    """Return the ``[app_rings]`` mapping (lowercased app -> ring id)."""
    parser = _new_parser()
    try:
        parser.read(path, encoding="utf-8")
    except (OSError, configparser.Error) as exc:
        logger.warning("could not read %s (%s); no app rings", path, exc)
        return {}
    if not parser.has_section(APP_RINGS_SECTION):
        return {}
    rings: dict[str, str] = {}
    for app, ring in parser.items(APP_RINGS_SECTION):
        app, ring = app.strip().lower(), ring.strip()
        if app and ring:
            rings[app] = ring
    return rings


class AppRings:
    """``[app_rings]`` lookups that follow edits to the config file."""

    def __init__(self, path: str = CONFIG_PATH) -> None:
        self.path = path
        self._stamp: Optional[tuple[int, int]] = None
        self._rings: dict[str, str] = {}

    def mapping(self) -> dict[str, str]:
        """The current mapping, re-read only when the file changed."""
        try:
            st = os.stat(self.path)
            stamp: Optional[tuple[int, int]] = (st.st_mtime_ns, st.st_size)
        except OSError:
            stamp = None
        if stamp != self._stamp:
            self._stamp = stamp
            self._rings = read_app_rings(self.path) if stamp is not None else {}
        return self._rings

    def ring_for(self, names: tuple[str, ...]) -> Optional[str]:
        """The ring id for the first of ``names`` that has one, else ``None``."""
        rings = self.mapping()
        for name in names:
            ring = rings.get(name.lower())
            if ring:
                return ring
        return None

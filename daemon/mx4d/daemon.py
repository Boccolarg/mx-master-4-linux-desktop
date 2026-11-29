"""The mx4 daemon: wires device + haptics + trigger + sources under a mainloop.

Run via ``python -m mx4d``. It:

* finds the MX Master 4 and resolves its feature indices,
* maps ambient source events to per-source haptic waveforms (honoring the
  master enable, per-source enable, debounce and a quiet-hours toggle),
* on an Actions-Ring press logs "menu requested", plays the configured trigger
  haptic (default ``HAPPY_ALERT`` — ``COMPLETED`` is not supported by the
  observed MX4 firmware), raises the radial overlay (lazily launching it via
  :class:`~mx4d.overlay.OverlayController`), and emits a D-Bus
  ``TriggerPressed`` signal,
* exposes a session D-Bus object ``dev.usidiamond.mx4`` with methods
  ``PlayHaptic(s)`` / ``SetLevel(i)`` / ``ShowMenu(s)`` / ``GetCapabilities()`` /
  ``FocusChanged(s)`` and signals ``TriggerPressed`` / ``TriggerReleased`` /
  ``DeviceLost``.

All blocking HID I/O runs on a dedicated device-I/O worker thread (never on the
GLib/dbus mainloop), and all overlay/D-Bus work is marshalled onto the mainloop
thread, so neither side can ever stall the other.
"""

from __future__ import annotations

import logging
import os
import queue
import signal
import threading
import time
from typing import Optional

from . import config as config_mod
from .activeapp import ActiveApp
from .config import DIVERT_FALSE, AppRings, Mx4Config, load_config
from .device import MX4Device, find_mx_master_4
from .haptics import HapticEngine
from .overlay import OverlayController
from .sources import (
    KIND_FOCUS,
    KIND_NOTIFICATION,
    KIND_SOUND,
    Event,
    Source,
)
from .sources.focus import FocusSource
from .sources.notifications import NotificationsSource
from .sources.sounds import SoundsSource
from .trigger import TriggerWatcher

# Ambient event sources, by kind; started only while enabled in the config.
_SOURCE_TYPES = {
    KIND_NOTIFICATION: NotificationsSource,
    KIND_FOCUS: FocusSource,
    KIND_SOUND: SoundsSource,
}
# How often (s) the daemon checks whether the config file changed.
CONFIG_POLL_SECONDS = 1

logger = logging.getLogger(__name__)

# D-Bus identity (session bus).
DBUS_BUS_NAME = "dev.usidiamond.mx4"
DBUS_OBJECT_PATH = "/dev/usidiamond/mx4"
DBUS_INTERFACE = "dev.usidiamond.mx4.Daemon"

# Critical-urgency notifications upgrade to this stronger waveform. It MUST be a
# distinct, broadly-supported waveform so urgency is felt even when per-source
# intensity differentiation is unavailable on a given firmware: SHARP_COLLISION
# (0x02) is in the observed MX4 mask 0x0001003C, whereas ANGRY_ALERT (0x06) is
# not and would gate down to the same buzz as a normal notification.
CRITICAL_WAVEFORM = "SHARP_COLLISION"

# Sentinel queued to make the device-I/O worker exit.
_STOP = object()

# Per-press gesture mode (the "slide distinguishes" model). A press starts
# PENDING; it resolves to FLICK the moment the thumb-slide crosses the start
# threshold (-> ring, segment follows the slide), to MEDIA when the hold timer
# fires first (-> media panel, later slides scrub the seek bar), or to neither
# (a quick release is a plain tap). Touched on the HID reader / hold-timer
# threads and the GLib mainloop; it is a single attribute written last-wins, and
# every consumer re-reads it, so minor races resolve to one branch, never both.
_PRESS_IDLE = "idle"
_PRESS_PENDING = "pending"
_PRESS_FLICK = "flick"
_PRESS_MEDIA = "media"

# Minimum wall-clock gap between flick/scrub vector updates pushed to the overlay
# (s). Raw-XY arrives far faster than the overlay needs to redraw; throttling
# keeps the bus quiet (~40 Hz) without making the highlight feel laggy.
_VECTOR_SEND_INTERVAL = 0.025


class Mx4Daemon:
    """Owns the device, engine, trigger and sources for the process lifetime."""

    def __init__(
        self,
        *,
        config: Optional[Mx4Config] = None,
        enable_trigger: bool = True,
        config_path: Optional[str] = None,
    ) -> None:
        self.config = config or load_config()
        self.enable_trigger = enable_trigger
        # The settings window saves as you change things; the daemon notices
        # the file changing and applies it (see reload_config).
        self.config_path = config_path or config_mod.CONFIG_PATH
        self._config_stamp: Optional[tuple[int, int]] = None
        # Per-app rings: the focused window's class picks its own ring from
        # [app_rings], re-read on every trigger (see ring_for_trigger).
        self.app_rings = AppRings(self.config_path)
        self.active_app = ActiveApp()
        self.device: Optional[MX4Device] = None
        self.haptics: Optional[HapticEngine] = None
        self.trigger: Optional[TriggerWatcher] = None
        self.sources: list[Source] = []
        self._dbus_service = None
        # Session bus + our claimed name (see _claim_bus_name); None without D-Bus.
        self._bus = None
        self._bus_name = None
        self._overlay: Optional[OverlayController] = None
        self._mainloop = None
        self._shutdown_done = False

        # Device-I/O worker: ALL haptic writes (which may block on a HID++
        # round-trip) run here, never on the GLib/dbus mainloop thread. The
        # queue has a small bound so a notification storm coalesces instead of
        # queueing unbounded work; the worker also caches the last level it set
        # so it never re-issues an identical (blocking) set_level.
        self._io_queue: "queue.Queue[object]" = queue.Queue(maxsize=64)
        self._io_thread: Optional[threading.Thread] = None
        self._last_level: Optional[int] = None
        # Set when the device is detected to have gone away mid-run, so the
        # mainloop can shut down cleanly instead of becoming a no-op zombie.
        self._device_lost = threading.Event()
        # Whether an overlay (ring or media panel) is currently up, so a second
        # thumb press toggles it closed. Set True when we Show; cleared on the
        # overlay's Dismissed signal (and when we ourselves Hide). Touched only
        # on the GLib mainloop, so no lock is needed.
        self._overlay_visible = False
        # Net thumb-slide accumulated during the current press, in raw sensor
        # units. Only ever advanced when raw-XY reporting is on (the daemon
        # enables it when it captures the panel); reset on each press. Touched on
        # the HID reader thread.
        self._flick_dx = 0
        self._flick_dy = 0
        # Gesture state machine for the current press (see _PRESS_* above), how
        # many raw-XY samples we have seen this press (to drop the firmware's
        # bogus first report), and the last vector-send time (for throttling).
        self._press_mode = _PRESS_IDLE
        self._raw_seen = 0
        self._last_vector_send = 0.0

    # -- setup -----------------------------------------------------------
    def setup(self) -> None:
        """Find the device, build the engine, trigger and sources."""
        # Resolve (and LOG) the capture decision before opening the device, so
        # it is logged even if the MX4 is asleep and the probe retries.
        divert = self._resolve_divert() if self.enable_trigger else False

        self.device = find_mx_master_4()
        self.haptics = HapticEngine(
            self.device.transport,
            self.device.haptic_index,
            min_interval=self.config.debounce_interval,
        )
        # Read capabilities once up front (cached; gates all plays).
        self.haptics.read_capabilities()

        if self.enable_trigger:
            # Capture (divert) so we can distinguish a tap from a press-and-hold
            # and summon the ring. With divert_panel = false we only listen, for
            # a panel that some other tool diverts.
            self.trigger = self._make_trigger(divert)

        # Build ambient sources gated by their per-source enable.
        self._build_sources()

    def _make_trigger(self, divert: bool) -> TriggerWatcher:
        assert self.device is not None
        return TriggerWatcher(
            self.device.transport,
            self.device.reprog_index,
            divert=divert,
            listen=not divert,
            hold_threshold=self.config.trigger_hold_threshold,
            on_press=self._on_trigger_press,
            on_tap=self._on_trigger_tap,
            on_hold=self._on_trigger_hold,
            on_release=self._on_trigger_release,
            on_raw_xy=self._on_trigger_raw_xy,
        )

    def _resolve_divert(self) -> bool:
        """Whether the daemon itself captures (diverts) the Actions Ring panel.

        Diverting the panel is what turns a tap and a press-and-hold into the
        raw press/release events the daemon times.

        * ``auto`` (the default) or ``true`` -> capture it.
        * ``false`` -> never capture. The daemon only listens (so it still reacts
          if another tool diverts the panel) and provides haptics + overlay.
        """
        if self.config.divert_panel == DIVERT_FALSE:
            logger.info(
                "trigger.divert_panel=false -> not capturing the Actions Ring panel "
                "(listening only; haptics + overlay still work)"
            )
            return False
        logger.info("capturing the Actions Ring panel for tap/hold")
        return True

    def _build_sources(self) -> None:
        for kind, source_type in _SOURCE_TYPES.items():
            cfg = self.config.sources.get(kind)
            if cfg is None or not cfg.enabled:
                logger.info("source %s disabled by config", kind)
                continue
            src = source_type()
            if not src.available():
                logger.info("source %s unavailable on this system; skipping", kind)
                continue
            self.sources.append(src)

    # -- live config reload ------------------------------------------------
    def _config_file_stamp(self) -> Optional[tuple[int, int]]:
        try:
            st = os.stat(self.config_path)
        except OSError:
            return None
        return (st.st_mtime_ns, st.st_size)

    def _poll_config(self) -> bool:
        """GLib timer: reload when the config file changed on disk."""
        stamp = self._config_file_stamp()
        if stamp is not None and stamp != self._config_stamp:
            self.reload_config()
        return True  # keep polling

    def reload_config(self) -> bool:
        """Re-read the config file and apply it to the running daemon.

        Most settings are read where they are used, so swapping ``self.config``
        applies them. The rest are pushed here: the debounce, the hold time,
        whether the panel is captured, which ambient sources run, and the
        overlay's command and default ring. A file that does not parse keeps
        the running config. Runs on the GLib mainloop.
        """
        self._config_stamp = self._config_file_stamp()
        try:
            new = load_config(self.config_path, write_defaults=False, strict=True)
        except Exception as exc:  # noqa: BLE001 - keep running on a bad file
            logger.warning("config not reloaded (%s); keeping the current one", exc)
            return False
        self.config = new
        if self.haptics is not None:
            self.haptics.min_interval = new.debounce_interval
        if self._overlay is not None:
            self._overlay.update_config(
                overlay_command=new.overlay_command,
                default_menu=new.radial_default_menu,
            )
        self._apply_trigger_config()
        self._apply_sources_config()
        logger.info("config reloaded from %s", self.config_path)
        return True

    def _apply_trigger_config(self) -> None:
        if self.trigger is None or self.device is None:
            return
        self.trigger.hold_threshold = self.config.trigger_hold_threshold
        divert = self.config.divert_panel != DIVERT_FALSE
        if divert == self.trigger.divert:
            return
        # Capture switched on or off: restore the old watcher (it releases a
        # panel it captured) and start one with the new mode.
        self.trigger.stop()
        self._resolve_divert()  # logs the new mode
        self.trigger = self._make_trigger(divert)
        self.trigger.start()

    def _apply_sources_config(self) -> None:
        def enabled(kind: str) -> bool:
            cfg = self.config.sources.get(kind)
            return cfg is not None and cfg.enabled

        for src in list(self.sources):
            if not enabled(src.kind):
                try:
                    src.stop()
                except Exception:  # noqa: BLE001
                    logger.exception("source %s failed to stop", src.kind)
                self.sources.remove(src)
                logger.info("source %s stopped (disabled in config)", src.kind)
        running = {src.kind for src in self.sources}
        for kind, source_type in _SOURCE_TYPES.items():
            if kind in running or not enabled(kind):
                continue
            src = source_type()
            if not src.available():
                logger.info("source %s unavailable on this system; skipping", kind)
                continue
            try:
                src.start(self.on_event)
            except Exception:  # noqa: BLE001 - a source must never kill the daemon
                logger.exception("source %s failed to start", kind)
                continue
            self.sources.append(src)
            logger.info("source %s started (enabled in config)", kind)

    # -- event mapping ---------------------------------------------------
    def on_event(self, event: Event) -> None:
        """Map an ambient :class:`Event` to a haptic play (with all gating).

        Runs on the *source* thread (often the GLib/dbus mainloop thread for the
        notifications monitor), so it must NEVER block on device I/O. We do all
        the cheap gating here and apply the debounce up front — a debounced event
        does zero HID I/O — then hand the (waveform, intensity) to the device-I/O
        worker thread, which performs the blocking HID++ writes.
        """
        if not self.config.ambient_enabled:
            return
        if self.config.quiet_hours_enabled:
            logger.debug("quiet hours on; suppressing %s event", event.kind)
            return
        cfg = self.config.sources.get(event.kind)
        if cfg is None or not cfg.enabled or self.haptics is None:
            return

        # Apply the debounce HERE (before any I/O): a coalesced burst drops
        # entirely instead of issuing one HID round-trip (set_level) per event.
        if not self.haptics.should_play():
            logger.debug("debounced %s event", event.kind)
            return

        waveform = cfg.waveform
        # Critical-urgency notifications get a distinct, stronger waveform.
        if event.kind == KIND_NOTIFICATION and int(event.meta.get("urgency", 1)) >= 2:
            waveform = CRITICAL_WAVEFORM

        # The MX4 has a single, global haptic level (shared with the thumb panel's
        # own feedback and owned by tools like Familiar). Only touch it when the
        # user opted in to per-source intensity; otherwise play at their level.
        intensity = int(cfg.intensity) if self.config.per_source_intensity else None

        # Hand off to the device-I/O worker (non-blocking). If the queue is full
        # (a sustained storm) we simply drop this event — the motor is already
        # busy and coalescing is exactly the desired behaviour.
        try:
            self._io_queue.put_nowait(("play", waveform, intensity))
        except queue.Full:
            logger.debug("io queue full; dropping %s event", event.kind)

    # -- device-I/O worker ----------------------------------------------
    def _io_worker(self) -> None:
        """Single thread that owns ALL haptic device writes.

        Keeping every blocking HID++ round-trip here means a slow/idle device
        can never stall the GLib/dbus mainloop or a source thread. The level is
        cached so an unchanged intensity never re-issues a (blocking) set_level.
        """
        while True:
            item = self._io_queue.get()
            if item is _STOP:
                return
            self._handle_io_item(item)

    def _handle_io_item(self, item: tuple) -> None:
        """Perform one queued device write (runs on the device-I/O worker)."""
        if item[0] == "get_level":
            # A read with a caller waiting on the answer: always answer.
            _, on_done = item
            level = -1
            # The first request after an idle spell only wakes the mouse and
            # can time out; the second one answers.
            for attempt in range(2):
                if self.haptics is None:
                    break
                try:
                    level = int(self.haptics.get_level())
                    self._last_level = level
                    break
                except Exception as exc:  # noqa: BLE001
                    if attempt:
                        logger.warning("could not read the haptic level (%s)", exc)
            on_done(level)
            return
        if self.haptics is None:
            return
        try:
            kind = item[0]
            if kind == "play":
                _, waveform, intensity = item
                if intensity is not None:
                    self._apply_level(intensity)
                self.haptics.play(waveform, force=True)
            elif kind == "force_play":
                _, waveform = item
                self.haptics.play(waveform, force=True)
            elif kind == "set_level":
                _, level = item
                self._apply_level(level, force=True)
        except OSError as exc:
            # One failed write is not proof the device is gone: a sibling
            # interface's EPIPE stall or a busy receiver can fail a single
            # write. A device that really left kills the HID reader thread,
            # and the mainloop watchdog shuts us down within ~2 s.
            logger.warning("device write failed (%s); continuing", exc)
        except Exception:  # noqa: BLE001 - worker must never die on one event
            logger.debug("haptic I/O error", exc_info=True)

    def _apply_level(self, level: int, *, force: bool = False) -> None:
        """Set the device level only when it actually changes (cached).

        ``set_level`` is a blocking HID++ round-trip; caching avoids re-issuing
        it for every event and avoids perturbing the motor with redundant writes.
        Failures are logged at debug WITHOUT a traceback so the log is not
        spammed on the hot path.
        """
        level = max(0, min(100, int(level)))
        if not force and self._last_level == level:
            return
        if self.haptics is None:
            return
        try:
            self.haptics.set_level(level)
            self._last_level = level
        except OSError:
            raise  # logged by the worker (_handle_io_item)
        except Exception as exc:  # noqa: BLE001
            logger.debug("could not set haptic level to %d: %s", level, exc)

    def _note_device_lost(self) -> None:
        """Flag the device as gone and ask the mainloop to shut down cleanly.

        Safe from any thread: the flag is a threading.Event, and the D-Bus
        signal + mainloop exit are marshalled onto the mainloop (dbus-python
        must only be touched there).
        """
        if self._device_lost.is_set():
            return
        self._device_lost.set()
        logger.error("MX Master 4 appears to be gone; shutting down")
        from gi.repository import GLib

        GLib.idle_add(self._finish_device_lost)

    def _finish_device_lost(self) -> bool:
        """Mainloop side of :meth:`_note_device_lost`: emit DeviceLost, quit."""
        if self._dbus_service is not None:
            try:
                self._dbus_service.DeviceLost()
            except Exception:  # noqa: BLE001
                pass
        if self._mainloop is not None:
            self._mainloop.quit()
        return False

    # -- trigger ---------------------------------------------------------
    # The panel callbacks run on the HID *reader* thread (or, for the hold timer,
    # a Timer thread), NOT the GLib/dbus mainloop. dbus-python and the
    # OverlayController's GLib-timeout machinery must be touched only from the
    # mainloop, so every overlay-show / D-Bus emit is marshalled there via
    # ``GLib.idle_add``; the buzz goes to the (thread-safe) device-I/O worker.
    # The ring opens on a *tap* or a *hold*, never the bare press, so a press
    # that becomes a hold does not double-open.
    def _on_trigger_press(self, cid: int) -> None:
        """Actions-Ring pressed: start a fresh gesture (resolved on tap/hold/slide)."""
        logger.debug("Actions Ring pressed (CID 0x%04X)", cid)
        # Start a new gesture. Runs on the HID reader thread, ahead of any raw-XY
        # event for this press (the press notification always precedes the
        # movement ones), so the accumulator and mode start clean.
        self._flick_dx = 0
        self._flick_dy = 0
        self._raw_seen = 0
        self._press_mode = _PRESS_PENDING
        from gi.repository import GLib

        GLib.idle_add(self._emit_trigger_pressed)

    def _on_trigger_raw_xy(self, dx: int, dy: int) -> None:
        """Drive the slide gesture from a raw-XY sample (HID reader thread).

        Accumulates the net slide and advances the per-press state machine: in
        PENDING, crossing the start threshold promotes the press to FLICK and
        opens the ring; in FLICK we stream the slide vector to the ring; in MEDIA
        we stream it to the seek-scrub. Cheap, GIL-safe work only — every overlay
        call is marshalled to the mainloop. Fires solely when raw-XY reporting is
        enabled on the panel (the daemon does that when it captures it).
        """
        self._raw_seen += 1
        if self._raw_seen == 1:
            # The firmware's first movement report after a press is bogus (a huge
            # spurious delta — Solaar discards it too for REPROG_CONTROLS_V4 >=5).
            # Dropping it keeps the net direction honest.
            logger.debug("dropping bogus first rawXY sample d=(%+d,%+d)", dx, dy)
            return
        self._flick_dx += dx
        self._flick_dy += dy
        logger.debug(
            "Actions Ring slide d=(%+d,%+d) total=(%+d,%+d) mode=%s",
            dx,
            dy,
            self._flick_dx,
            self._flick_dy,
            self._press_mode,
        )
        if not self.config.trigger_flick:
            return
        from gi.repository import GLib

        mode = self._press_mode
        if mode == _PRESS_PENDING:
            start = self.config.trigger_flick_start
            if self._flick_dx * self._flick_dx + self._flick_dy * self._flick_dy >= (
                start * start
            ):
                self._press_mode = _PRESS_FLICK
                GLib.idle_add(self._begin_flick)
        elif mode == _PRESS_FLICK:
            self._maybe_send(self._send_flick_vector)
        elif mode == _PRESS_MEDIA:
            self._maybe_send(self._send_scrub)

    def _maybe_send(self, fn) -> None:
        """Marshal ``fn`` to the mainloop, throttled to _VECTOR_SEND_INTERVAL.

        Raw-XY arrives much faster than the overlay needs updates; this caps the
        bus traffic without threading state through the reader loop.
        """
        now = time.monotonic()
        if now - self._last_vector_send < _VECTOR_SEND_INTERVAL:
            return
        self._last_vector_send = now
        from gi.repository import GLib

        GLib.idle_add(fn)

    def _on_trigger_tap(self, cid: int) -> None:
        """A short tap of the panel: toggle the tap overlay (radial menu).

        Suppressed when the press already became a flick — a flick gesture is a
        slide-and-release that commits on release, not a tap (and a quick flick
        can still release within the tap window).
        """
        if self._press_mode == _PRESS_FLICK:
            logger.debug("release after flick -> commit, not tap")
            return
        logger.info("Actions Ring tapped (CID 0x%04X)", cid)
        from gi.repository import GLib

        GLib.idle_add(self._gesture, "tap")

    def _on_trigger_hold(self, cid: int) -> None:
        """A press-and-hold of the panel: toggle the hold overlay (media panel).

        Suppressed when the press already became a flick (the ring is up and the
        slide is steering it); otherwise we enter MEDIA mode so a subsequent slide
        scrubs the seek bar.
        """
        if self._press_mode == _PRESS_FLICK:
            logger.debug("hold during flick -> ignored (ring already up)")
            return
        logger.info("Actions Ring held (CID 0x%04X)", cid)
        # Mark MEDIA now (on the hold-timer thread) so a slide arriving before the
        # mainloop opens the panel routes to scrub, not a late flick promotion.
        self._press_mode = _PRESS_MEDIA
        from gi.repository import GLib

        GLib.idle_add(self._gesture, "hold")

    def _gesture(self, kind: str) -> bool:
        """Open the per-gesture overlay, or dismiss whatever is already up.

        Runs on the GLib mainloop (serialized with the overlay's ``Dismissed``
        signal), so ``_overlay_visible`` needs no lock. A thumb press while an
        overlay is showing dismisses it — press-again-to-dismiss, for either
        gesture and whichever overlay (ring or media panel) is up.
        """
        if self._overlay_visible:
            logger.info("overlay already up -> dismiss")
            if self._overlay is not None:
                self._overlay.hide()
            self._overlay_visible = False
            # This press was a dismiss, not a media open: drop out of MEDIA so a
            # slide during it does not scrub the (now closing) panel.
            self._press_mode = _PRESS_IDLE
            return False
        # Nothing up: buzz a confirm tick (off the mainloop) and open the
        # per-gesture overlay. A hold raises the media panel; a tap the ring.
        self._buzz_trigger()
        if kind == "hold":
            self.show_media()
        else:
            self.show_menu(self.ring_for_trigger())
        return False

    def ring_for_trigger(self) -> Optional[str]:
        """The ring a tap, flick or ``mx4-show`` opens.

        The focused app's own ring when ``[app_rings]`` names it, otherwise
        ``[trigger] tap_menu``, otherwise ``None`` (the default ring). The
        focused window is only looked up when some app has a ring.
        """
        if self.app_rings.mapping():
            names = self.active_app.names()
            ring = self.app_rings.ring_for(names)
            if ring:
                logger.info("focused app %s -> ring %r", names[0], ring)
                return ring
            # INFO on purpose: this is how users find the name to put in
            # [app_rings] (journalctl --user -u mx4desktop | grep "focused app").
            logger.info(
                "focused app %s has no ring of its own",
                " / ".join(names) if names else "unknown",
            )
        return self.config.trigger_tap_menu or None

    def _buzz_trigger(self) -> None:
        """Play the trigger confirm tick on the device-I/O worker (best-effort)."""
        if self.haptics is not None:
            try:
                self._io_queue.put_nowait(("force_play", self.config.trigger_waveform))
            except queue.Full:
                logger.debug("io queue full; dropping trigger buzz")

    def _on_overlay_dismissed(self) -> None:
        """The overlay reported it closed (committed action / cancel / our Hide)."""
        self._overlay_visible = False

    def _emit_trigger_pressed(self) -> bool:
        """Emit ``TriggerPressed`` on the mainloop (fires once)."""
        if self._dbus_service is not None:
            self._dbus_service.TriggerPressed()
        return False

    def show_menu(self, menu_id: Optional[str] = None) -> bool:
        """Raise the radial overlay for ``menu_id`` (async; never blocks).

        Shared by the Actions-Ring trigger path and the ``ShowMenu`` D-Bus
        method, so integration is testable without a physical panel tap. When
        ``menu_id`` is empty/None the configured ``[radial] default_menu`` is
        used. Returns whether the show request was dispatched.
        """
        if self._overlay is None:
            logger.warning("overlay controller unavailable; cannot show menu")
            return False
        ok = self._overlay.show_menu(menu_id)
        if ok:
            self._overlay_visible = True
        return ok

    def show_media(self) -> bool:
        """Raise the MPRIS media-controls panel (async; never blocks)."""
        if self._overlay is None:
            logger.warning("overlay controller unavailable; cannot show media")
            return False
        ok = self._overlay.show_media()
        if ok:
            self._overlay_visible = True
        return ok

    def _on_trigger_release(self, cid: int) -> None:
        """Actions-Ring released: commit the gesture and emit ``TriggerReleased``.

        A FLICK release activates the highlighted ring segment; a MEDIA release
        that moved applies the previewed seek. Both are marshalled to the
        mainloop (D-Bus must not be touched from the reader thread).
        """
        logger.debug("Actions Ring released (CID 0x%04X)", cid)
        mode = self._press_mode
        self._press_mode = _PRESS_IDLE
        if self._flick_dx or self._flick_dy:
            logger.info(
                "Actions Ring slide on release: net=(%+d,%+d) mode=%s",
                self._flick_dx,
                self._flick_dy,
                mode,
            )
        from gi.repository import GLib

        if mode == _PRESS_FLICK:
            GLib.idle_add(self._commit_flick)
        elif mode == _PRESS_MEDIA and (self._flick_dx or self._flick_dy):
            GLib.idle_add(self._commit_seek)
        GLib.idle_add(self._emit_trigger_released)

    # -- flick / seek-scrub (all run on the GLib mainloop) ---------------
    def _begin_flick(self) -> bool:
        """A slide crossed the threshold: open the ring in flick mode."""
        logger.info(
            "flick gesture -> ring (net=(%+d,%+d))", self._flick_dx, self._flick_dy
        )
        self._buzz_trigger()
        if self._overlay is not None:
            self._overlay.show_flick_ring(self.ring_for_trigger())
            self._overlay_visible = True
        return False

    def _send_flick_vector(self) -> bool:
        """Push the current net slide to the ring so it highlights that direction."""
        if self._overlay is not None:
            self._overlay.set_flick_vector(self._flick_dx, self._flick_dy)
        return False

    def _commit_flick(self) -> bool:
        """Release in flick mode: activate the highlighted segment and dismiss."""
        if self._overlay is not None:
            self._overlay.commit_flick()
        self._overlay_visible = False
        return False

    def _send_scrub(self) -> bool:
        """Push the current horizontal slide to the media panel's seek preview."""
        if self._overlay is not None:
            self._overlay.scrub_seek(self._flick_dx)
        return False

    def _commit_seek(self) -> bool:
        """Release in media mode after a slide: apply the previewed seek."""
        if self._overlay is not None:
            self._overlay.commit_seek()
        return False

    def _emit_trigger_released(self) -> bool:
        """Emit ``TriggerReleased`` on the mainloop (fires once)."""
        if self._dbus_service is not None:
            self._dbus_service.TriggerReleased()
        return False

    # -- run -------------------------------------------------------------
    def run(self) -> int:
        """Set up everything and enter the GLib mainloop. Returns exit code."""
        if not self._claim_bus_name():
            logger.warning(
                "another mx4d already owns %s; not starting a second daemon",
                DBUS_BUS_NAME,
            )
            return 0
        self.setup()
        self._start_dbus()

        # Start the device-I/O worker before anything can enqueue to it.
        self._io_thread = threading.Thread(
            target=self._io_worker, name="mx4-io", daemon=True
        )
        self._io_thread.start()

        if self.trigger is not None:
            self.trigger.start()

        for src in self.sources:
            try:
                src.start(self.on_event)
            except Exception:  # noqa: BLE001 - a source must never kill the daemon
                logger.exception("source %s failed to start", src.kind)

        # Install signal handlers so we always restore the diverted control.
        from gi.repository import GLib

        self._mainloop = GLib.MainLoop()

        def _handle_signal() -> bool:
            logger.info("signal received; shutting down")
            self._mainloop.quit()
            return False

        for sig in (signal.SIGINT, signal.SIGTERM):
            GLib.unix_signal_add(GLib.PRIORITY_HIGH, sig, _handle_signal)

        # Liveness watchdog: if the HID reader thread dies (device unplugged),
        # shut down cleanly instead of running on as a no-op zombie.
        def _watchdog() -> bool:
            transport = self.device.transport if self.device else None
            if transport is not None and not transport.reader_alive():
                self._note_device_lost()
                return False  # stop the timer; mainloop.quit() was requested
            return True  # keep polling

        GLib.timeout_add_seconds(2, _watchdog)
        # Apply config edits (the settings window saves as you change things).
        self._config_stamp = self._config_file_stamp()
        GLib.timeout_add_seconds(CONFIG_POLL_SECONDS, self._poll_config)

        logger.info(
            "mx4 daemon running (device=%s)", self.device.name if self.device else "?"
        )
        try:
            self._mainloop.run()
        finally:
            self.shutdown()
        return self.exit_code()

    def exit_code(self) -> int:
        """Process exit status: non-zero when we stopped because the device left.

        A lost device (receiver unplugged, re-enumerated after suspend) is a
        failure, so ``Restart=on-failure`` units bring the daemon back; a clean
        stop (SIGTERM / SIGINT) exits 0.
        """
        return 1 if self._device_lost.is_set() else 0

    def _claim_bus_name(self) -> bool:
        """Own our D-Bus name before touching the mouse; False if it is taken.

        Claimed with do_not_queue, so a second daemon (autostart plus an
        enabled unit, a manual start, ...) learns at once that one is already
        running and exits before diverting the panel: two daemons would fight
        over it. Without a usable session bus we carry on (D-Bus is optional).
        """
        try:
            import dbus
            import dbus.exceptions
            import dbus.mainloop.glib
            import dbus.service
        except ImportError:
            return True
        try:
            dbus.mainloop.glib.DBusGMainLoop(set_as_default=True)
            bus = dbus.SessionBus()
            self._bus_name = dbus.service.BusName(DBUS_BUS_NAME, bus, do_not_queue=True)
            self._bus = bus
        except dbus.exceptions.NameExistsException:
            return False
        except Exception as exc:  # noqa: BLE001 - no session bus: run without it
            logger.warning("no usable session D-Bus (%s); continuing without it", exc)
        return True

    def _start_dbus(self) -> None:
        """Publish the daemon object on the name claimed by _claim_bus_name."""
        if self._bus is None or self._bus_name is None:
            logger.warning("no session D-Bus name; D-Bus service not published")
            return
        try:
            bus = self._bus
            name = self._bus_name
            service_cls = _make_dbus_service_class()
            self._dbus_service = service_cls(self, bus, name)
            # Overlay control shares this connection (its async Show/Hide calls
            # and the bounded name-wait poll run on the same mainloop).
            self._overlay = OverlayController(
                bus,
                overlay_command=self.config.overlay_command,
                default_menu=self.config.radial_default_menu,
                on_dismissed=self._on_overlay_dismissed,
            )
            logger.info("D-Bus service published at %s", DBUS_BUS_NAME)
        except Exception:  # noqa: BLE001 - D-Bus is optional, daemon still useful
            logger.exception("failed to publish D-Bus service; continuing without it")
            self._dbus_service = None

    # -- shutdown --------------------------------------------------------
    def shutdown(self) -> None:
        """Restore the diverted control first, then stop sources and the device.

        The divert is restored *before* anything else so the user's mouse is
        left clean even if a later teardown step (e.g. the D-Bus monitor, a C
        extension) misbehaves. :meth:`TriggerWatcher.stop` is idempotent, so the
        atexit hook restoring it again is harmless.
        """
        if self._shutdown_done:
            return
        self._shutdown_done = True

        # 1. ALWAYS restore the panel to non-diverted, first and in isolation.
        if self.trigger is not None:
            try:
                self.trigger.stop()
            except Exception:  # noqa: BLE001
                logger.exception("error restoring diverted panel")

        # 2. Stop the device-I/O worker so nothing writes during teardown.
        if self._io_thread is not None:
            try:
                self._io_queue.put_nowait(_STOP)
            except queue.Full:
                # Drain one item to make room for the stop sentinel.
                try:
                    self._io_queue.get_nowait()
                    self._io_queue.put_nowait(_STOP)
                except queue.Empty:
                    pass
            self._io_thread.join(timeout=2.0)
            self._io_thread = None

        # 3a. Terminate a lazily-launched overlay (a user-started one is left).
        if self._overlay is not None:
            try:
                self._overlay.stop()
            except Exception:  # noqa: BLE001
                logger.debug("error stopping overlay", exc_info=True)

        # 3. Stop ambient sources (the dbus monitor teardown lives here).
        for src in self.sources:
            try:
                src.stop()
            except Exception:  # noqa: BLE001
                logger.debug("error stopping source %s", src.kind, exc_info=True)

        # 4. Close the HID transport last.
        if self.device is not None:
            try:
                self.device.close()
            except Exception:  # noqa: BLE001
                logger.debug("error closing device", exc_info=True)
        logger.info("mx4 daemon stopped")


def _make_dbus_service_class():
    """Construct the D-Bus service class lazily (needs dbus.service imported).

    Kept in a factory so importing :mod:`mx4d.daemon` never hard-requires dbus.
    """
    import dbus.service

    class Mx4DBusService(dbus.service.Object):
        """Session D-Bus object exposing PlayHaptic/SetLevel + trigger signals."""

        def __init__(self, daemon: "Mx4Daemon", bus, name):
            super().__init__(bus, DBUS_OBJECT_PATH, name)
            self._daemon = daemon

        @dbus.service.method(DBUS_INTERFACE, in_signature="s", out_signature="b")
        def PlayHaptic(self, waveform):  # noqa: N802 - D-Bus method name
            """Play a named/index waveform on demand (e.g. overlay tick).

            The blocking HID++ write is dispatched to the device-I/O worker so
            this D-Bus call never stalls the shared bus dispatch thread (the
            overlay hammers this on every hover tick). Returns whether the
            request was accepted/queued; the overlay treats it as
            fire-and-forget anyway.
            """
            if self._daemon.haptics is None:
                return False
            try:
                self._daemon._io_queue.put_nowait(("force_play", str(waveform)))
                return True
            except Exception:  # noqa: BLE001
                return False

        @dbus.service.method(DBUS_INTERFACE, in_signature="i", out_signature="b")
        def SetLevel(self, level):  # noqa: N802
            """Set the global haptic level (0..100).

            The actual blocking HID++ write is dispatched to the device-I/O
            worker so this D-Bus call never stalls on a slow/idle device (the
            shared bus dispatch must stay responsive). Returns whether the
            request was accepted/queued.
            """
            if self._daemon.haptics is None:
                return False
            try:
                self._daemon._io_queue.put_nowait(("set_level", int(level)))
                return True
            except Exception:  # noqa: BLE001
                return False

        @dbus.service.method(
            DBUS_INTERFACE,
            in_signature="",
            out_signature="i",
            async_callbacks=("reply", "error"),
        )
        def GetLevel(self, reply, error):  # noqa: N802 - D-Bus method name
            """Return the mouse's haptic level (0..100), or -1 if unreadable.

            The level is one setting on the device, shared with the panel's
            own clicks and with Familiar, so it is read from the mouse rather
            than from the config. The HID++ read runs on the device-I/O worker
            and the reply is sent from the mainloop, so the bus never blocks.
            """
            from gi.repository import GLib

            def done(level: int) -> None:
                GLib.idle_add(lambda: reply(int(level)) and False)

            if self._daemon.haptics is None:
                reply(-1)
                return
            try:
                self._daemon._io_queue.put_nowait(("get_level", done))
            except Exception:  # noqa: BLE001 - queue full: answer anyway
                reply(-1)

        @dbus.service.method(DBUS_INTERFACE, in_signature="", out_signature="u")
        def GetCapabilities(self):  # noqa: N802 - D-Bus method name
            """Return the firmware's supported-waveform capability bitmask.

            Bit ``i`` set means waveform index ``i`` is supported (see
            ``haptics.WAVEFORMS``). The config GUI reads this to mark which
            waveforms the hardware actually plays; ``0`` means "unknown" (no
            device / capabilities not yet read), which the GUI treats as
            "show all, grey out none".
            """
            if self._daemon.haptics is None:
                return 0
            try:
                return int(self._daemon.haptics.capabilities) & 0xFFFFFFFF
            except Exception:  # noqa: BLE001
                return 0

        @dbus.service.method(DBUS_INTERFACE, in_signature="s", out_signature="b")
        def FocusChanged(self, app_name):  # noqa: N802 - D-Bus method name
            """Feed a native-Wayland focus change into the focus haptic mapping.

            A KWin script (packaging/kwin/) calls this on
            ``workspace.windowActivated`` so focus events surface even for pure
            Wayland clients that never touch X11 ``_NET_ACTIVE_WINDOW``. It runs
            the SAME per-source gating + haptic mapping as the X11 ``focus``
            source (master/quiet/per-source enable + debounce + waveform), so
            the two paths are interchangeable and the X11 baseline still works.

            Returns whether the event was dispatched (it is then gated like any
            ambient event; a debounced/disabled event still returns ``True``
            because it was accepted, just not played).
            """
            try:
                self._daemon.active_app.remember(str(app_name))
                self._daemon.on_event(
                    Event(KIND_FOCUS, {"app": str(app_name), "source": "kwin"})
                )
                return True
            except Exception:  # noqa: BLE001 - never let a bad event kill the bus
                logger.debug("FocusChanged dispatch failed", exc_info=True)
                return False

        @dbus.service.method(DBUS_INTERFACE, in_signature="", out_signature="b")
        def ReloadConfig(self):  # noqa: N802 - D-Bus method name
            """Re-read the config file now (the settings window calls this).

            The daemon also notices a changed file by itself within a second.
            Returns whether the new file was applied.
            """
            return bool(self._daemon.reload_config())

        @dbus.service.method(DBUS_INTERFACE, in_signature="s", out_signature="b")
        def ShowMenu(self, menu_id):  # noqa: N802 - D-Bus method name
            """Raise the radial overlay for ``menu_id`` (programmatic trigger).

            Performs exactly what an Actions-Ring press does for the overlay
            (ensure the overlay is running, then ``Overlay.Show(menuId)``), so
            integration is testable without a physical panel tap. An empty
            ``menu_id`` opens what a tap would (the focused app's ring, else
            the tap/default ring). Returns whether the show request was
            dispatched. Non-blocking.
            """
            menu = str(menu_id).strip()
            return bool(self._daemon.show_menu(menu or self._daemon.ring_for_trigger()))

        @dbus.service.signal(DBUS_INTERFACE, signature="")
        def TriggerPressed(self):  # noqa: N802
            """Emitted when the Actions Ring panel is pressed."""

        @dbus.service.signal(DBUS_INTERFACE, signature="")
        def TriggerReleased(self):  # noqa: N802
            """Emitted when the Actions Ring panel is released."""

        @dbus.service.signal(DBUS_INTERFACE, signature="")
        def DeviceLost(self):  # noqa: N802
            """Emitted when the MX Master 4 disappears (unplugged/powered off)."""

    return Mx4DBusService

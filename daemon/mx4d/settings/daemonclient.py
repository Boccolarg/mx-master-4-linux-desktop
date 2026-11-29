"""Asynchronous calls to the mx4d daemon (dev.usidiamond.mx4) over D-Bus.

Every call is fire-and-forget or answered through a callback on the GTK main
loop, so the window never freezes while the daemon or the mouse is busy. When
the daemon is not running, calls fail quietly and the window says so.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any, Optional

from gi.repository import Gio, GLib

logger = logging.getLogger(__name__)

BUS_NAME = "dev.usidiamond.mx4"
OBJECT_PATH = "/dev/usidiamond/mx4"
INTERFACE = "dev.usidiamond.mx4.Daemon"


class DaemonClient:
    def __init__(self, on_presence: Optional[Callable[[bool], None]] = None) -> None:
        self._bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        self.running = False
        self._on_presence = on_presence
        Gio.bus_watch_name_on_connection(
            self._bus,
            BUS_NAME,
            Gio.BusNameWatcherFlags.NONE,
            lambda *_: self._presence(True),
            lambda *_: self._presence(False),
        )

    def _presence(self, running: bool) -> None:
        self.running = running
        if self._on_presence is not None:
            self._on_presence(running)

    def _call(
        self,
        method: str,
        params: Optional[GLib.Variant] = None,
        on_reply: Optional[Callable[[Any], None]] = None,
    ) -> None:
        def done(bus, result) -> None:
            try:
                value = bus.call_finish(result).unpack()
            except GLib.Error as exc:
                logger.debug("%s failed: %s", method, exc.message)
                if on_reply is not None:
                    on_reply(None)
                return
            if on_reply is not None:
                on_reply(value[0] if value else None)

        self._bus.call(
            BUS_NAME,
            OBJECT_PATH,
            INTERFACE,
            method,
            params,
            None,
            Gio.DBusCallFlags.NO_AUTO_START,
            5000,
            None,
            done,
        )

    def reload_config(self) -> None:
        self._call("ReloadConfig")

    def play(self, waveform: str) -> None:
        self._call("PlayHaptic", GLib.Variant("(s)", (waveform,)))

    def set_level(self, level: int) -> None:
        self._call("SetLevel", GLib.Variant("(i)", (int(level),)))

    def get_level(self, on_reply: Callable[[Optional[int]], None]) -> None:
        self._call("GetLevel", None, on_reply)

    def capabilities(self, on_reply: Callable[[Optional[int]], None]) -> None:
        self._call("GetCapabilities", None, on_reply)

    def show_ring(self, ring_id: str) -> None:
        self._call("ShowMenu", GLib.Variant("(s)", (ring_id,)))

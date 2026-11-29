"""State shared by the window's pages: the config, apps, daemon, saving."""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Optional

from gi.repository import GLib, Gtk

from .apps import AppIndex
from .daemonclient import DaemonClient
from .model import DEFAULT_RING, SettingsDoc, ring_name

logger = logging.getLogger(__name__)

SAVE_DELAY_MS = 300


class Context:
    def __init__(self, doc: SettingsDoc, apps: AppIndex, daemon: DaemonClient) -> None:
        self.doc = doc
        self.apps = apps
        self.daemon = daemon
        self.window: Optional[Gtk.Window] = None
        self.accent: Optional[str] = doc.get("settings", "accent", "").strip() or None
        self._save_source = 0
        self._rings_listeners: list[Callable[[], None]] = []
        self._edit_ring: Optional[Callable[[str], None]] = None
        self.on_saved: Optional[Callable[[bool], None]] = None

    # saving --------------------------------------------------------------
    def changed(self) -> None:
        """Something changed: save shortly (coalescing quick edits)."""
        if self._save_source:
            GLib.source_remove(self._save_source)
        self._save_source = GLib.timeout_add(SAVE_DELAY_MS, self._save)

    def save_now(self) -> None:
        if self._save_source:
            GLib.source_remove(self._save_source)
            self._save()

    def _save(self) -> bool:
        self._save_source = 0
        try:
            self.doc.save()
        except OSError as exc:
            logger.error("could not save %s: %s", self.doc.path, exc)
            if self.on_saved is not None:
                self.on_saved(False)
            return False
        self.daemon.reload_config()
        if self.on_saved is not None:
            self.on_saved(True)
        return False

    # rings ---------------------------------------------------------------
    def ring_label(self, ring_id: str) -> str:
        """A ring's name in the window: the apps it serves, else its id."""
        if ring_id == DEFAULT_RING:
            return "Main ring"
        names = []
        for window_name in self.doc.apps_using(ring_id):
            app = self.apps.for_window(window_name)
            name = app.name if app else window_name
            if name not in names:
                names.append(name)
        if names:
            return " / ".join(names) + " ring"
        return ring_name(ring_id)

    def on_rings_changed(self, listener: Callable[[], None]) -> None:
        self._rings_listeners.append(listener)

    def rings_changed(self) -> None:
        for listener in self._rings_listeners:
            listener()

    def set_ring_editor(self, edit: Callable[[str], None]) -> None:
        self._edit_ring = edit

    def edit_ring(self, ring_id: str) -> None:
        if self._edit_ring is not None:
            self._edit_ring(ring_id)

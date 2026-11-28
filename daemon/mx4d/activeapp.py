"""Which application has the focus, so a tap can open that app's own ring.

Asked once per trigger, not tracked continuously: on X11 (and Xwayland) it
reads ``_NET_ACTIVE_WINDOW`` and that window's ``WM_CLASS``. Under a Wayland
session the optional KWin bridge reports native Wayland windows through the
daemon's ``FocusChanged`` D-Bus method; the last app it named is used there.

Names are returned lowercased: the WM_CLASS instance first (e.g. ``code``),
then the class (``Code``), so ``[app_rings]`` keys match either.
"""

from __future__ import annotations

import logging
import os
from typing import Optional

logger = logging.getLogger(__name__)


class ActiveApp:
    """Look up the focused application's names on demand."""

    def __init__(self) -> None:
        self._display = None
        self._atom_active = None
        self._wayland_app: Optional[str] = None

    def remember(self, app_name: str) -> None:
        """Record the app the KWin bridge reported (native Wayland focus)."""
        name = (app_name or "").strip().lower()
        self._wayland_app = name or None

    def names(self) -> tuple[str, ...]:
        """The focused app's names, most specific first; ``()`` if unknown."""
        if os.environ.get("WAYLAND_DISPLAY") and self._wayland_app:
            # Xwayland's active window would be stale while a native Wayland
            # window has the focus, so the bridge wins in a Wayland session.
            return (self._wayland_app,)
        names = self._x11_names()
        if not names and self._wayland_app:
            return (self._wayland_app,)
        return names

    def _x11_names(self) -> tuple[str, ...]:
        for attempt in range(2):
            try:
                if self._display is None:
                    self._connect()
                return self._query()
            except Exception:  # noqa: BLE001 - no X server, dead connection, ...
                logger.debug("active window lookup failed", exc_info=True)
                self.close()
                if attempt:
                    return ()
        return ()

    def _connect(self) -> None:
        from Xlib import display

        self._display = display.Display()
        self._atom_active = self._display.intern_atom("_NET_ACTIVE_WINDOW")

    def _query(self) -> tuple[str, ...]:
        from Xlib import X

        root = self._display.screen().root
        prop = root.get_full_property(self._atom_active, X.AnyPropertyType)
        if prop is None or not prop.value or not int(prop.value[0]):
            return ()
        window = self._display.create_resource_object("window", int(prop.value[0]))
        wm_class = window.get_wm_class()
        if not wm_class:
            return ()
        names: list[str] = []
        for part in wm_class:
            name = (part or "").strip().lower()
            if name and name not in names:
                names.append(name)
        return tuple(names)

    def close(self) -> None:
        """Drop the X connection (reopened on the next lookup)."""
        if self._display is not None:
            try:
                self._display.close()
            except Exception:  # noqa: BLE001
                pass
        self._display = None

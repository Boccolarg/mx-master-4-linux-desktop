"""Entry point: ``python -m mx4d.settings`` (installed as ``mx4-config``)."""

from __future__ import annotations

import argparse
import logging
import sys

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, Gio, GLib, Gtk  # noqa: E402

from ..config import CONFIG_PATH  # noqa: E402
from .apps import AppIndex  # noqa: E402
from .context import Context  # noqa: E402
from .daemonclient import DaemonClient  # noqa: E402
from .model import SettingsDoc  # noqa: E402
from .widgets import apply_css  # noqa: E402

APP_ID = "dev.usidiamond.mx4.Settings"


class SettingsApp(Gtk.Application):
    def __init__(self, config_path: str) -> None:
        super().__init__(application_id=APP_ID, flags=Gio.ApplicationFlags.FLAGS_NONE)
        self.config_path = config_path
        self.window = None

    def do_activate(self) -> None:
        if self.window is None:
            from .window import SettingsWindow

            doc = SettingsDoc(self.config_path)
            ctx = Context(doc, AppIndex(), DaemonClient())
            apply_css(ctx.accent)
            self.window = SettingsWindow(self, ctx)
            self.window.show_all()
        self.window.present()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="mx4-config", description="MX Master 4 settings"
    )
    parser.add_argument("--config", default=CONFIG_PATH, help="config file to edit")
    parser.add_argument("--verbose", action="store_true", help="debug logging")
    args = parser.parse_args(argv)
    # Window class "mx4-config", matching StartupWMClass in mx4-config.desktop,
    # so the panel groups the window under the menu entry's icon.
    GLib.set_prgname("mx4-config")
    Gdk.set_program_class("mx4-config")
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(levelname)s %(name)s: %(message)s",
    )
    return SettingsApp(args.config).run([sys.argv[0]])


if __name__ == "__main__":
    sys.exit(main())

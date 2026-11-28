"""Per-app rings: [app_rings] parsing, live reload, and which ring a tap opens."""

from __future__ import annotations

import os

import pytest

from mx4d.activeapp import ActiveApp
from mx4d.config import AppRings, default_config, read_app_rings
from mx4d.daemon import Mx4Daemon

CID = 0x01A0


def _write(path, text: str) -> None:
    path.write_text(text, encoding="utf-8")


def test_read_app_rings_lowercases_and_skips_blanks(tmp_path):
    cfg = tmp_path / "config.ini"
    _write(
        cfg,
        "[app_rings]\nCode = editor\nantigravity = editor\nfirefox =\n"
        "[radial:editor]\ncount = 1\n",
    )
    assert read_app_rings(str(cfg)) == {"code": "editor", "antigravity": "editor"}


def test_read_app_rings_without_section_or_file(tmp_path):
    cfg = tmp_path / "config.ini"
    assert read_app_rings(str(cfg)) == {}
    _write(cfg, "[radial]\ncount = 0\n")
    assert read_app_rings(str(cfg)) == {}


def test_app_rings_follow_file_edits(tmp_path):
    cfg = tmp_path / "config.ini"
    rings = AppRings(str(cfg))
    assert rings.ring_for(("code",)) is None
    _write(cfg, "[app_rings]\ncode = editor\n")
    assert rings.ring_for(("code", "Code")) == "editor"
    # The first name with a ring wins (WM_CLASS instance before class).
    _write(cfg, "[app_rings]\ncode = editor\nfirefox = web\n")
    os.utime(cfg, ns=(1, 1))  # force a new stamp even on coarse filesystems
    assert rings.ring_for(("firefox", "code")) == "web"
    cfg.unlink()
    assert rings.ring_for(("code",)) is None


class FakeActiveApp:
    def __init__(self, names=()):
        self.result = tuple(names)
        self.calls = 0

    def names(self):
        self.calls += 1
        return self.result

    def remember(self, name):
        self.result = (name.lower(),)


class RecordingOverlay:
    def __init__(self):
        self.calls = []

    def show_menu(self, menu=None):
        self.calls.append(("show_menu", menu))
        return True

    def show_flick_ring(self, menu=None):
        self.calls.append(("show_flick_ring", menu))
        return True

    def set_flick_vector(self, dx, dy):
        pass


@pytest.fixture
def daemon(tmp_path, monkeypatch):
    from gi.repository import GLib

    monkeypatch.setattr(GLib, "idle_add", lambda fn, *a: (fn(*a), 0)[1])
    cfg_path = tmp_path / "rings.ini"
    d = Mx4Daemon(config=default_config(), config_path=str(cfg_path))
    d.haptics = None
    d._overlay = RecordingOverlay()
    d.active_app = FakeActiveApp()
    return d, cfg_path


def test_tap_opens_the_focused_apps_ring(daemon):
    d, cfg = daemon
    _write(cfg, "[app_rings]\ncode = editor\n")
    d.active_app.result = ("code", "code")
    d._on_trigger_press(CID)
    d._on_trigger_tap(CID)
    d._on_trigger_release(CID)
    assert d._overlay.calls == [("show_menu", "editor")]


def test_other_apps_get_the_tap_ring(daemon):
    d, cfg = daemon
    _write(cfg, "[app_rings]\ncode = editor\n")
    d.active_app.result = ("firefox",)
    d.config.trigger_tap_menu = ""
    assert d.ring_for_trigger() is None
    d.config.trigger_tap_menu = "work"
    assert d.ring_for_trigger() == "work"


def test_no_app_rings_means_no_window_lookup(daemon):
    d, _cfg = daemon
    assert d.ring_for_trigger() is None
    assert d.active_app.calls == 0


def test_flick_opens_the_focused_apps_ring(daemon):
    d, cfg = daemon
    _write(cfg, "[app_rings]\nantigravity = editor\n")
    d.active_app.result = ("antigravity",)
    d._on_trigger_press(CID)
    d._on_trigger_raw_xy(99999, 99999)  # the firmware's bogus first sample
    d._on_trigger_raw_xy(300, 0)
    assert ("show_flick_ring", "editor") in d._overlay.calls


def test_active_app_prefers_the_wayland_bridge(monkeypatch):
    app = ActiveApp()
    monkeypatch.setattr(app, "_x11_names", lambda: ("xterm",))
    monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)
    app.remember("Code")
    # X11 session: the X server knows best.
    assert app.names() == ("xterm",)
    # Wayland session: Xwayland's active window may be stale.
    monkeypatch.setenv("WAYLAND_DISPLAY", "wayland-0")
    assert app.names() == ("code",)


def test_active_app_without_x_server(monkeypatch):
    app = ActiveApp()

    def no_display():
        raise RuntimeError("no X server")

    monkeypatch.setattr(app, "_connect", no_display)
    monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)
    assert app.names() == ()
    app.remember("konsole")
    assert app.names() == ("konsole",)

"""One daemon at a time: the D-Bus name guard and mx4d-supervise's exit rule."""

from __future__ import annotations

import os
import subprocess
import time

import dbus
import dbus.exceptions
import dbus.mainloop.glib
import dbus.service

from mx4d.config import default_config
from mx4d.daemon import Mx4Daemon

SUPERVISE = os.path.join(
    os.path.dirname(__file__), "..", "..", "packaging", "bin", "mx4d-supervise"
)


def _fake_bus(monkeypatch, bus_name_factory):
    monkeypatch.setattr(dbus.mainloop.glib, "DBusGMainLoop", lambda **kw: None)
    monkeypatch.setattr(dbus, "SessionBus", lambda: object())
    monkeypatch.setattr(dbus.service, "BusName", bus_name_factory)


def test_second_daemon_exits_before_touching_the_mouse(monkeypatch):
    def name_taken(*args, **kwargs):
        assert kwargs.get("do_not_queue") is True
        raise dbus.exceptions.NameExistsException("dev.usidiamond.mx4")

    _fake_bus(monkeypatch, name_taken)
    d = Mx4Daemon(config=default_config())

    def must_not_run():
        raise AssertionError("setup() opened the device despite a running daemon")

    monkeypatch.setattr(d, "setup", must_not_run)
    assert d.run() == 0


def test_without_a_session_bus_the_daemon_still_runs(monkeypatch):
    def no_bus():
        raise dbus.exceptions.DBusException("no session bus")

    monkeypatch.setattr(dbus.mainloop.glib, "DBusGMainLoop", lambda **kw: None)
    monkeypatch.setattr(dbus, "SessionBus", no_bus)
    d = Mx4Daemon(config=default_config())
    assert d._claim_bus_name() is True  # carry on; D-Bus is optional
    assert d._bus is None


def test_supervise_stops_after_a_clean_exit():
    # Exit 0 (e.g. "another mx4d already runs") ends supervision at once.
    proc = subprocess.run(
        ["bash", SUPERVISE, "sh", "-c", "exit 0"], timeout=5, capture_output=True
    )
    assert proc.returncode == 0


def test_supervise_restarts_a_failing_daemon(tmp_path):
    # Exit 1 (device lost / not found yet) is retried with backoff.
    runs = tmp_path / "runs"
    proc = subprocess.Popen(
        ["bash", SUPERVISE, "sh", "-c", f'echo x >> "{runs}"; exit 1'],
    )
    try:
        time.sleep(2.5)  # first run, 1 s backoff, second run
        assert proc.poll() is None  # still supervising
        assert len(runs.read_text().split()) >= 2
    finally:
        proc.terminate()
        proc.wait(timeout=5)

"""The daemon applies config edits live (the settings window saves as you go)."""

from __future__ import annotations

import configparser
import os

import pytest

import mx4d.daemon as daemon_mod
from mx4d.config import default_config, load_config
from mx4d.daemon import Mx4Daemon


class FakeTrigger:
    def __init__(self, divert):
        self.divert = divert
        self.hold_threshold = 0.4
        self.started = False
        self.stopped = False

    def start(self):
        self.started = True
        return True

    def stop(self):
        self.stopped = True


class FakeSource:
    instances: list = []

    def __init__(self):
        self.running = False
        FakeSource.instances.append(self)

    def available(self):
        return True

    def start(self, emit):
        self.running = True
        return True

    def stop(self):
        self.running = False


def _source_type(kind):
    return type("Fake_" + kind, (FakeSource,), {"kind": kind})


class FakeOverlay:
    def __init__(self):
        self.updates = []

    def update_config(self, **kw):
        self.updates.append(kw)


class FakeHaptics:
    min_interval = 0.12


def _edit(path, section, key, value):
    p = configparser.ConfigParser(interpolation=None)
    p.read(path, encoding="utf-8")
    if not p.has_section(section):
        p.add_section(section)
    p.set(section, key, value)
    with open(path, "w", encoding="utf-8") as fh:
        p.write(fh)


@pytest.fixture
def daemon(tmp_path, monkeypatch):
    FakeSource.instances = []
    monkeypatch.setattr(
        daemon_mod,
        "_SOURCE_TYPES",
        {kind: _source_type(kind) for kind in ("notification", "focus", "sound")},
    )
    path = str(tmp_path / "config.ini")
    default_config().save(path)
    d = Mx4Daemon(config=load_config(path), config_path=path)
    d.device = object()
    d.haptics = FakeHaptics()
    d._overlay = FakeOverlay()
    d.trigger = FakeTrigger(divert=True)
    monkeypatch.setattr(d, "_make_trigger", lambda divert: FakeTrigger(divert))
    d._build_sources()
    for src in d.sources:
        src.start(d.on_event)
    return d, path


def test_reload_applies_plain_settings(daemon):
    d, path = daemon
    _edit(path, "trigger", "waveform", "SHARP_COLLISION")
    _edit(path, "trigger", "hold_threshold", "0.6")
    _edit(path, "ambient", "debounce_interval", "0.3")
    _edit(path, "radial", "default_menu", "work")
    assert d.reload_config() is True
    assert d.config.trigger_waveform == "SHARP_COLLISION"
    assert d.trigger.hold_threshold == 0.6
    assert d.haptics.min_interval == 0.3
    assert d._overlay.updates[-1]["default_menu"] == "work"


def test_turning_capture_off_and_on_swaps_the_watcher(daemon):
    d, path = daemon
    first = d.trigger
    _edit(path, "trigger", "divert_panel", "false")
    d.reload_config()
    assert first.stopped and d.trigger is not first
    assert d.trigger.divert is False and d.trigger.started
    second = d.trigger
    _edit(path, "trigger", "divert_panel", "auto")
    d.reload_config()
    assert second.stopped and d.trigger.divert is True
    # An unrelated change keeps the same watcher.
    third = d.trigger
    _edit(path, "trigger", "flick", "false")
    d.reload_config()
    assert d.trigger is third and not third.stopped


def test_sources_follow_their_switches(daemon):
    d, path = daemon
    kinds = lambda: sorted(s.kind for s in d.sources)  # noqa: E731
    assert kinds() == ["focus", "notification"]  # the defaults
    _edit(path, "source:focus", "enabled", "false")
    _edit(path, "source:sound", "enabled", "true")
    d.reload_config()
    assert kinds() == ["notification", "sound"]
    stopped = [s for s in FakeSource.instances if s.kind == "focus"]
    assert stopped and not stopped[0].running
    assert all(s.running for s in d.sources)


def test_a_broken_file_keeps_the_running_config(daemon):
    d, path = daemon
    before = d.config
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("this is not an ini file\n")
    assert d.reload_config() is False
    assert d.config is before


def test_poll_reloads_only_when_the_file_changed(daemon, monkeypatch):
    d, path = daemon
    calls = []
    monkeypatch.setattr(d, "reload_config", lambda: calls.append(1) or True)
    d._config_stamp = d._config_file_stamp()
    assert d._poll_config() is True
    assert calls == []
    _edit(path, "trigger", "flick", "false")
    os.utime(path, ns=(1, 1))
    d._poll_config()
    assert calls == [1]


def test_save_is_atomic(tmp_path):
    path = str(tmp_path / "config.ini")
    cfg = default_config()
    cfg.save(path)
    cfg.trigger_waveform = "DAMP_COLLISION"
    cfg.save(path)
    assert load_config(path).trigger_waveform == "DAMP_COLLISION"
    assert os.listdir(tmp_path) == ["config.ini"]


def test_get_level_is_read_on_the_io_worker(tmp_path):
    class Haptics:
        def __init__(self, level=None, wakes_after=0):
            self.level = level
            self.wakes_after = wakes_after

        def get_level(self):
            if self.wakes_after:
                self.wakes_after -= 1
                raise OSError("no reply: the mouse was asleep")
            if self.level is None:
                raise OSError("asleep")
            return self.level

    d = Mx4Daemon(config=default_config(), config_path=str(tmp_path / "c.ini"))
    got = []
    d.haptics = Haptics(25)
    d._handle_io_item(("get_level", got.append))
    d.haptics = Haptics(30, wakes_after=1)  # first read only wakes it
    d._handle_io_item(("get_level", got.append))
    d.haptics = Haptics(None)
    d._handle_io_item(("get_level", got.append))
    d.haptics = None
    d._handle_io_item(("get_level", got.append))
    assert got == [25, 30, -1, -1]

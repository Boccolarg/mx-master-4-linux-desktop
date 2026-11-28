"""Regression tests for the second batch of audit fixes (B6, B7, B9)."""

from __future__ import annotations

from mx4d.config import default_config
from mx4d.daemon import Mx4Daemon
from mx4d.trigger import TriggerWatcher


# -- B6: device loss is finished on the mainloop -----------------------------
class _RecordingService:
    def __init__(self) -> None:
        self.calls: list[str] = []

    def DeviceLost(self) -> None:  # noqa: N802 - D-Bus signal name
        self.calls.append("DeviceLost")


def test_device_lost_emits_dbus_only_on_the_mainloop(monkeypatch):
    from gi.repository import GLib

    scheduled = []
    monkeypatch.setattr(GLib, "idle_add", lambda fn, *a: scheduled.append(fn) or 1)
    d = Mx4Daemon(config=default_config())
    service = _RecordingService()
    d._dbus_service = service

    d._note_device_lost()  # e.g. from the watchdog or a worker thread
    assert d.exit_code() == 1
    assert service.calls == []  # nothing touched D-Bus off the mainloop
    assert scheduled == [d._finish_device_lost]

    scheduled[0]()  # the mainloop runs it
    assert service.calls == ["DeviceLost"]
    d._note_device_lost()  # idempotent
    assert len(scheduled) == 1


# -- B7: one failed write does not shut the daemon down ----------------------
class _FailingHaptics:
    def play(self, waveform, *, force=False):
        raise BrokenPipeError(32, "Broken pipe")


def test_single_write_error_is_not_device_loss():
    d = Mx4Daemon(config=default_config())
    d.haptics = _FailingHaptics()
    d._handle_io_item(("force_play", "SUBTLE_COLLISION"))
    assert d.exit_code() == 0  # the watchdog decides if the device is gone


# -- B9: a press resolves to exactly one of tap or hold ----------------------
def _watcher(transport):
    events: list[str] = []
    w = TriggerWatcher(
        transport,
        0x0D,
        divert=False,
        listen=True,
        hold_threshold=60.0,  # the test fires the hold by hand
        on_tap=lambda cid: events.append("tap"),
        on_hold=lambda cid: events.append("hold"),
    )
    return w, events


def test_hold_firing_after_release_is_ignored(transport):
    w, events = _watcher(transport)
    w._on_press()
    w._on_release()
    w._fire_hold()  # the timer lost the race against the release
    assert events == ["tap"]


def test_release_after_hold_is_not_a_tap(transport):
    w, events = _watcher(transport)
    w._on_press()
    w._fire_hold()  # the timer won
    w._on_release()
    assert events == ["hold"]

"""Regression tests for the second batch of audit fixes (B3, B6, B7, B9)."""

from __future__ import annotations

from mx4d.config import default_config
from mx4d.daemon import Mx4Daemon
from mx4d.device import parse_solaar_show
from mx4d.trigger import TriggerWatcher

# Shaped like real `solaar show` output (identifiers removed): an older
# Unifying receiver first, then the Bolt receiver with the MX Master 4 in slot 1
# and an MX Master 3S in slot 2.
SOLAAR_SHOW = """solaar version 1.1.20

Unifying Receiver
  Device path  : /dev/hidraw9
  USB id       : 046d:C52B
  1: MX Master 4 (not really here)

Bolt Receiver
  Device path  : /dev/hidraw4
  USB id       : 046d:C548
  Has 2 paired device(s) out of a maximum of 6.
  Device activity counters: 1=132

  1: MX Master 4
     Device path  : None
     WPID         : B042
     Codename     : MX Master 4
     Kind         : mouse

  2: MX Master 3S
     Device path  : None
     Codename     : MX Master 3S
"""


# -- B3: Solaar mode reads the receiver slot instead of assuming 2 -----------
def test_solaar_show_gives_bolt_node_and_mx4_slot():
    assert parse_solaar_show(SOLAAR_SHOW) == ("/dev/hidraw4", 1)


def test_solaar_show_without_mx4():
    text = SOLAAR_SHOW.replace("1: MX Master 4\n", "1: MX Keys\n")
    assert parse_solaar_show(text) == ("/dev/hidraw4", None)
    assert parse_solaar_show("") == (None, None)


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

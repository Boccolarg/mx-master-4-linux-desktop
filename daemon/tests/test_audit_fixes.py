"""Regression tests for the 2026-11 audit fixes (haptic level, exit code, %)."""

from __future__ import annotations

from mx4d.config import default_config, load_config
from mx4d.daemon import Mx4Daemon
from mx4d.sources import KIND_NOTIFICATION, Event


class _AlwaysPlay:
    """Stand-in haptic engine: the debounce never drops an event."""

    def should_play(self) -> bool:
        return True


def _queued_play(daemon: Mx4Daemon) -> tuple:
    return daemon._io_queue.get_nowait()


def test_ambient_event_does_not_touch_the_global_level_by_default():
    # The MX4 has ONE haptic level, shared with the thumb panel and owned by
    # tools like Familiar: by default an ambient buzz must not change it.
    cfg = default_config()
    assert cfg.per_source_intensity is False
    d = Mx4Daemon(config=cfg)
    d.haptics = _AlwaysPlay()
    d.on_event(Event(KIND_NOTIFICATION, {"app": "x", "urgency": 1}))
    kind, waveform, intensity = _queued_play(d)
    assert kind == "play"
    assert waveform == cfg.sources[KIND_NOTIFICATION].waveform
    assert intensity is None  # -> the worker skips set_level


def test_per_source_intensity_is_opt_in():
    cfg = default_config()
    cfg.per_source_intensity = True
    d = Mx4Daemon(config=cfg)
    d.haptics = _AlwaysPlay()
    d.on_event(Event(KIND_NOTIFICATION, {"app": "x", "urgency": 1}))
    _, _, intensity = _queued_play(d)
    assert intensity == cfg.sources[KIND_NOTIFICATION].intensity


def test_exit_code_is_failure_after_device_loss():
    # Restart=on-failure units only restart a non-zero exit.
    d = Mx4Daemon(config=default_config())
    assert d.exit_code() == 0
    d._device_lost.set()
    assert d.exit_code() == 1


def test_percent_in_values_does_not_break_loading(tmp_path):
    # configparser's default interpolation raised on '%' and the daemon
    # failed to start; values must be read verbatim.
    path = tmp_path / "config.ini"
    path.write_text(
        "[radial]\n"
        'center/command = sh -c "date +%H:%M | xclip"\n'
        "center/label = 100% CPU\n",
        encoding="utf-8",
    )
    c = load_config(str(path), write_defaults=False)
    assert c.radial_center_action == 'sh -c "date +%H:%M | xclip"'
    assert c.radial_center_label == "100% CPU"
    # And it survives a save + reload unchanged.
    c.save(str(path))
    again = load_config(str(path), write_defaults=False)
    assert again.radial_center_action == 'sh -c "date +%H:%M | xclip"'

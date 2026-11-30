"""The shipped systemd user units."""

from __future__ import annotations

import configparser
import os

UNITS = os.path.join(os.path.dirname(__file__), "..", "..", "packaging", "systemd")


def _service_section(name: str) -> dict[str, str]:
    parser = configparser.ConfigParser(strict=False, interpolation=None)
    parser.optionxform = str  # keep systemd's CamelCase keys
    with open(os.path.join(UNITS, name), encoding="utf-8") as fh:
        parser.read_file(fh)
    return dict(parser["Service"])


def test_overlay_unit_lets_launched_programs_gain_privileges():
    # The overlay launches apps; a no_new_privs flag on it would be inherited by
    # every one of them, and sudo/pkexec would refuse to run there.
    service = _service_section("mx4-overlay.service")
    assert service.get("NoNewPrivileges", "false").lower() not in {
        "true",
        "yes",
        "1",
        "on",
    }


def test_daemon_unit_keeps_its_hardening():
    # The daemon launches no user programs, so it keeps the flag.
    assert _service_section("mx4desktop.service")["NoNewPrivileges"] == "true"

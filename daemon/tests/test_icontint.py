"""Flat icons take the [radial] icon_color; colourful ones keep their colours."""

from __future__ import annotations

from mx4d.settings.icontint import is_flat, parse_color, tint

W = H = 16
STRIDE = W * 4


def _icon(color=(0xDF, 0xDF, 0xDF)):
    """A grey square with a half-transparent rim, as raw RGBA rows."""
    px = bytearray(STRIDE * H)
    for y in range(3, 13):
        for x in range(3, 13):
            rim = x in (3, 12) or y in (3, 12)
            i = y * STRIDE + 4 * x
            px[i : i + 4] = bytes((*color, 120 if rim else 255))
    return px


def test_parse_color():
    assert parse_color(" #89b4fa ") == (0x89, 0xB4, 0xFA)
    assert parse_color("") is None
    assert parse_color("blue") is None
    assert parse_color("#89b4f") is None


def test_flat_icon_takes_the_color():
    px = _icon()
    assert is_flat(bytes(px), W, H, STRIDE)
    out = tint(bytes(px), W, H, STRIDE, (0x89, 0xB4, 0xFA))
    body = 8 * STRIDE + 4 * 8
    rim = 8 * STRIDE + 4 * 3
    assert out[body : body + 4] == bytes((0x89, 0xB4, 0xFA, 255))
    assert out[rim + 3] == 120 and out[rim + 2] == 0xFA  # rim keeps its alpha
    assert out[3] == 0  # transparent stays transparent


def test_colourful_icon_is_left_alone():
    px = _icon()
    for x in range(3, 13):
        i = 8 * STRIDE + 4 * x
        px[i : i + 4] = bytes((0xF3, 0x8B, 0xA8, 255))
    assert not is_flat(bytes(px), W, H, STRIDE)
    assert tint(bytes(px), W, H, STRIDE, (0, 0, 255)) is None


def test_slight_shading_still_counts_as_flat():
    px = _icon()
    i = 8 * STRIDE + 4 * 8
    px[i : i + 3] = bytes((0xD0, 0xD0, 0xD0))
    assert is_flat(bytes(px), W, H, STRIDE)
    assert not is_flat(bytes(STRIDE * H), W, H, STRIDE)  # empty: not an icon

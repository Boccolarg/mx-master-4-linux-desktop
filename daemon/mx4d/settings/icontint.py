"""Recolour flat icons, for [radial] icon_color (mirrors common/IconTint.h).

Works on raw RGBA rows (a GdkPixbuf's pixels) so it needs no GTK and is
unit-tested. A flat icon is one whose clearly visible pixels all have about the
same colour, like Papirus' light grey action icons; colourful icons (app logos)
are left as they are.
"""

from __future__ import annotations

import re
from typing import Optional

FLAT_ALPHA = 200  # pixels at least this opaque decide flatness
FLAT_TOLERANCE = 40  # per-channel drift still counted as the same colour

_HEX = re.compile(r"^#([0-9a-fA-F]{6})$")


def parse_color(value: str) -> Optional[tuple[int, int, int]]:
    """``#rrggbb`` -> (r, g, b); anything else -> None (leave icons alone)."""
    match = _HEX.match((value or "").strip())
    if not match:
        return None
    n = int(match.group(1), 16)
    return (n >> 16) & 255, (n >> 8) & 255, n & 255


def is_flat(pixels: bytes, width: int, height: int, rowstride: int) -> bool:
    """True when every clearly visible RGBA pixel has about the same colour."""
    ref = None
    seen = 0
    for y in range(height):
        row = y * rowstride
        for x in range(width):
            i = row + 4 * x
            if pixels[i + 3] < FLAT_ALPHA:
                continue
            r, g, b = pixels[i], pixels[i + 1], pixels[i + 2]
            if ref is None:
                ref = (r, g, b)
            elif (
                abs(r - ref[0]) > FLAT_TOLERANCE
                or abs(g - ref[1]) > FLAT_TOLERANCE
                or abs(b - ref[2]) > FLAT_TOLERANCE
            ):
                return False
            seen += 1
    return seen >= 8


def tint(
    pixels: bytes, width: int, height: int, rowstride: int, color: tuple[int, int, int]
) -> Optional[bytes]:
    """The RGBA rows recoloured in ``color`` (alpha kept), or None if not flat."""
    if not is_flat(pixels, width, height, rowstride):
        return None
    out = bytearray(pixels)
    r, g, b = color
    for y in range(height):
        row = y * rowstride
        for x in range(width):
            i = row + 4 * x
            out[i], out[i + 1], out[i + 2] = r, g, b
    return bytes(out)

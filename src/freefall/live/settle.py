"""Bounded visual waits for change-gated Live frame streams."""

import asyncio
import time
from io import BytesIO

from PIL import Image, ImageChops

# saadkamal/opensky app/controls/guard.js, lymvista/DeskDive src/frame.rs.
SAMPLE = 0.1
FIRST = 0.12
STABLE = 0.3
LAUNCH_STABLE = 1.0
LAUNCH_TIMEOUT = 2.0
CLICK_TIMEOUT = 1.2
# MiG-NJU/MiniSkydive agent/runtime.py: normalized visual difference threshold.
DIFF = 0.015


def signature(frame):
    if frame is None:
        return None
    try:
        with Image.open(BytesIO(frame.jpeg)) as im:
            size = im.size
            im.draft("L", (256, 160))
            return size, im.convert("L").resize((256, 160), Image.Resampling.BOX)
    except (ValueError, OSError, Image.DecompressionBombError):
        return None


def changed(a, b):
    if a is None or b is None or a[0] != b[0]:
        return True
    # One moving cell counts, even for a small menu on a large desktop.
    return ImageChops.difference(a[1], b[1]).getextrema()[1] > 255 * DIFF


async def wait_still(ring, timeout=CLICK_TIMEOUT, *, launch=False):
    """A silent stream can mean no change. Once moving, require a quiet interval."""
    start = time.monotonic()
    deadline = start + timeout
    quiet_until = start + FIRST
    frame = ring.newest()
    previous = signature(frame)
    while (now := time.monotonic()) < deadline:
        await asyncio.sleep(min(SAMPLE, deadline - now, max(0, quiet_until - now)))
        latest = ring.newest()
        if latest is not frame:
            current = signature(latest)
            if changed(previous, current):
                quiet_until = time.monotonic() + (LAUNCH_STABLE if launch else STABLE)
            frame, previous = latest, current
        if previous is not None and time.monotonic() >= quiet_until:
            return True
        if previous is None:
            quiet_until = time.monotonic() + SAMPLE
    return False

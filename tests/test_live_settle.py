import asyncio
from io import BytesIO
from types import SimpleNamespace

import pytest
from PIL import Image

from freefall.live import settle
from freefall.types import Frame


def frame(level):
    buf = BytesIO()
    Image.new("L", (320, 200), level).save(buf, "JPEG")
    return Frame(buf.getvalue(), 320, 200, 0)


@pytest.mark.parametrize("changes,expected,elapsed", [
    (0, True, 0.12), (3, True, 0.6), (100, False, 0.8),
])
def test_wait_still(monkeypatch, changes, expected, elapsed):
    now = 0
    frames = iter([frame(i % 2 * 255) for i in range(changes)])
    current = frame(255)

    async def sleep(dt):
        nonlocal now, current
        now += dt
        current = next(frames, current)

    monkeypatch.setattr(settle, "time", SimpleNamespace(monotonic=lambda: now))
    monkeypatch.setattr(settle, "asyncio", SimpleNamespace(sleep=sleep))
    ring = SimpleNamespace(newest=lambda: current)
    assert asyncio.run(settle.wait_still(ring, timeout=0.8)) is expected
    assert now == pytest.approx(elapsed)

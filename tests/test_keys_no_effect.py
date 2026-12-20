"""Echo: key presses that change nothing on screen are reported to the planner."""

from io import BytesIO
from types import SimpleNamespace

from PIL import Image, ImageDraw

from freefall.brain.loop import KEYS_NO_EFFECT_HINT, SAME_CLICK_HINT, Brain, screen_changed
from freefall.types import Frame


def _frame(seq, tile_at=None, caret=False):
    im = Image.new("RGB", (1280, 720), "#faf8ef")
    d = ImageDraw.Draw(im)
    d.rectangle((517, 209, 763, 455), fill="#bbada0")  # a 2048 board
    if tile_at is not None:
        x, y = tile_at
        d.rectangle((x, y, x + 56, y + 56), fill="#eee4da")
    if caret:
        d.line((40, 30, 40, 44), fill="#000000")  # a blinking caret
    buf = BytesIO()
    im.save(buf, "JPEG", quality=80)
    return Frame(jpeg=buf.getvalue(), width=1280, height=720, t=float(seq), seq=seq)


def test_one_moved_tile_is_a_change_but_noise_is_not():
    assert screen_changed(_frame(1, (522, 214)), _frame(2, (522, 394)))
    assert not screen_changed(_frame(1, (522, 214)), _frame(2, (522, 214)))
    assert not screen_changed(_frame(1, (522, 214)), _frame(2, (522, 214), caret=True))


def _brain(confirmed, prev):
    return SimpleNamespace(confirmed=confirmed, _prev_turn_frame=prev)


def test_presses_that_moved_nothing_get_the_hint():
    presses = ["press down (ok)", "press left (ok)", "press down (ok)"]
    b = _brain(presses, _frame(1, (522, 214)))
    assert Brain._keys_effect_hint(b, _frame(2, (522, 214))) == [KEYS_NO_EFFECT_HINT]
    b = _brain(presses, _frame(1, (522, 214)))
    assert Brain._keys_effect_hint(b, _frame(2, (522, 394))) == []


def test_no_hint_after_varied_clicks_or_on_the_first_turn():
    clicks = ["click 10 10 (ok)", "click 50 50 (ok)", "click 10 10 (ok)"]
    assert Brain._keys_effect_hint(_brain(clicks, _frame(1)), _frame(2)) == []
    assert Brain._keys_effect_hint(_brain(["press up (ok)"] * 3, None), _frame(2)) == []


def test_the_same_click_that_changed_nothing_gets_its_hint():
    same = ["click 571 147 (ok)"] * 3
    assert Brain._keys_effect_hint(_brain(same, _frame(1, (522, 214))), _frame(2, (522, 214))) == [SAME_CLICK_HINT]
    assert Brain._keys_effect_hint(_brain(same, _frame(1, (522, 214))), _frame(2, (522, 394))) == []

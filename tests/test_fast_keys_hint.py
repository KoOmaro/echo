"""Echo: an ongoing task whose recent commands were only key presses gets the
fast key-loop hint (more presses per screenshot); anything else does not."""

from types import SimpleNamespace

from freefall.brain.loop import FAST_KEYS_HINT, Brain


def _fast(task, confirmed):
    return Brain._fast_keys(SimpleNamespace(task=task, confirmed=confirmed))


def test_a_game_of_key_presses_gets_the_hint():
    done = ["press down (ok)", "press left (ok)", "press down (ok)", "press right (ok)"]
    assert _fast("Play 2048 as fast as you can", done)


def test_a_one_off_task_never_gets_it():
    assert not _fast("Open Calculator and work out 7*6", ["press down (ok)"] * 4)


def test_clicks_or_typing_turn_it_off():
    assert not _fast("Keep playing the game", ["press down (ok)", "click 10 10 (ok)", "press left (ok)"])
    assert not _fast("Keep going until done", ['type "x" (ok)'] * 4)


def test_not_before_a_few_presses():
    assert not _fast("Play the game until it's over", ["press up (ok)"])


def test_the_hint_asks_for_moves_that_change_the_screen():
    assert "8-10" in FAST_KEYS_HINT and "changes the screen" in FAST_KEYS_HINT

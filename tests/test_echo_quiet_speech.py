"""Echo: quiet and short speech still makes an utterance; room noise does not."""

import array
import math

from freefall.live.local import Vad

RATE = 16_000


def tone(rms: float, ms: int) -> bytes:
    n = RATE * ms // 1000
    amp = rms * math.sqrt(2)
    return array.array("h", (int(amp * math.sin(i * 0.3)) for i in range(n))).tobytes()


def run(chunks):
    v, out = Vad(), None
    for rms, ms in chunks:
        for _ in range(ms // 20):
            got = v.feed(tone(rms, 20), RATE)
            out = out or got
    return out


def test_a_quiet_short_continue_is_heard():
    assert run([(60, 400), (550, 320), (60, 800)])


def test_a_soft_ending_stays_in_the_utterance():
    out = run([(60, 400), (900, 300), (380, 300), (60, 800)])
    assert out and len(out) / 2 / RATE >= 0.6


def test_room_noise_is_not_speech():
    assert run([(200, 2000)]) is None


def test_a_click_is_not_speech():
    assert run([(60, 400), (3000, 60), (60, 800)]) is None

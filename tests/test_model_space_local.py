"""Echo: local Qwen3.5+ and Holo-3.x models answer on the 0-1000 grid."""

from freefall.commands import NORM1000, PIXELS, model_space


def test_qwen35_and_holo3_use_the_grid():
    for m in ("qwen3.5-9b", "Qwen3.5-9B-Q4_K_M", "unsloth/qwen3.6-35b-a3b", "holo-3.1-4b", "Hcompany/Holo-3.1-9B", "holo3-7b"):
        assert model_space(m) == NORM1000, m


def test_older_models_keep_their_convention():
    assert model_space("qwen3-vl:8b") == NORM1000
    assert model_space("qwen2.5-vl-7b") == PIXELS
    assert model_space("claude-haiku-5-5") == PIXELS
    assert model_space("holo1-7b") == PIXELS

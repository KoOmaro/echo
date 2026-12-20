"""Echo: `llamacpp:<model>` is llama.cpp's llama-server on this machine
(OpenAI-compatible chat completions at its default port), with images."""

from freefall.config import Config
from freefall.providers import get_provider


def test_llamacpp_points_at_the_local_llama_server():
    p = get_provider("llamacpp:holo-3.1-4b", Config())
    assert p.base_url == "http://127.0.0.1:8080/v1"
    assert p.name == "llamacpp:holo-3.1-4b"
    assert p.supports_images


def test_no_key_is_sent_to_the_local_server(monkeypatch):
    monkeypatch.delenv("OPENAI_COMPATIBLE_API_KEY", raising=False)
    p = get_provider("llamacpp:qwen3.5-9b", Config())
    assert "authorization" not in p.headers()


def test_llamacpp_counts_as_local_only_on_this_machine():
    from freefall.safety.egress import is_local

    assert is_local("provider", "llamacpp:holo-3.1-4b", Config())

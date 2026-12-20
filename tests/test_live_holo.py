"""Offline Holo integration with the Live fixture session."""

import asyncio
import base64
import json
from io import BytesIO

import httpx
import pytest
from PIL import Image
from test_live import local_session

from freefall.capture.gate import encode_jpeg
from freefall.live import HoloGrounder, LiveEvent
from freefall.types import Frame

SPEC = "holo:http://fixture.invalid/v1"


def reply(name, **args):
    fn = {"name": name, "arguments": json.dumps(args)}
    return httpx.Response(200, json={"choices": [{"message": {"tool_calls": [{"function": fn}]}}]})


def test_grounder_resize_and_map():
    requests = []

    def serve(request):
        requests.append(request)
        return reply("click", element="cut", x=500, y=1000)

    frame = Frame(encode_jpeg(Image.new("RGB", (1920, 1080))), 1920, 1080, 0)
    grounder = HoloGrounder(SPEC, transport=httpx.MockTransport(serve))
    assert asyncio.run(grounder.locate("cut", frame)) == (960, 1079)
    assert grounder.calls == 1
    (request,) = requests
    assert request.url.path == "/v1/chat/completions"
    assert request.extensions["timeout"]["read"] == 8
    data = json.loads(request.content)
    assert data["tool_choice"] == "required" and data["temperature"] == 0
    assert data["chat_template_kwargs"] == {"enable_thinking": False}
    url = data["messages"][-1]["content"][-1]["image_url"]["url"]
    assert Image.open(BytesIO(base64.b64decode(url.split(",")[1]))).size == (1280, 720)


@pytest.mark.parametrize("response", [
    reply("click", element="x", x=1001, y=0),
    reply("click", element="x", x=10, y=-1),
    reply("click", element="x", x=True, y=0),
    reply("press", keys="x"),
    httpx.Response(200, json={"choices": [{"message": {}}]}),
    httpx.Response(503),
])
def test_grounder_miss(response):
    session, _ = local_session()
    grounder = HoloGrounder(SPEC, transport=httpx.MockTransport(lambda _: response))
    assert asyncio.run(grounder.locate("cut", session.ring.newest())) is None


def fake_server(monkeypatch, serve):
    from freefall.live import holo

    client = holo.client
    monkeypatch.setattr(holo, "client", lambda spec: client(spec, httpx.MockTransport(serve)))


def test_opt_in_and_session_grounder():
    async def run():
        session, _ = local_session()
        session.cfg.grounder = SPEC
        await session.live_start()
        try:
            assert isinstance(session.live.resolver.grounder, HoloGrounder)
            assert "operate" not in session.live.backend.tools
            assert not (await session.live.tool_operate("test"))["ok"]
        finally:
            await session.live_stop()

    asyncio.run(run())


def test_operator_conversation(monkeypatch):
    replies = iter([
        reply("click", element="cut", x=500, y=0, button="right"),
        reply("click", element="clip", x=1000, y=1000, button="double"),
        reply("drag", x1=0, y1=0, x2=500, y2=500),
        reply("scroll", x=500, y=0, direction="down", amount=40),
        reply("press", keys="ctrl+z"),
        reply("write", content='a"b\nc', press_enter=True),
        reply("answer", content="Edited"),
    ])
    requests, lines = [], []

    def serve(request):
        requests.append(json.loads(request.content))
        return next(replies)

    fake_server(monkeypatch, serve)

    async def run():
        session, _ = local_session()
        session.cfg.operator = SPEC

        async def act(batch):
            assert session.acting
            lines.extend(batch)
            session.ring.push(Frame(str(len(lines)).encode(), 1280, 831, session.clock.now()))
            return [batch[0] + " (ok)"]

        session.live_act = act
        await session.live_start()
        agent = session.live
        try:
            assert "operate" in agent.backend.tools and "operate(goal)" in agent.backend.system
            await agent._tool(LiveEvent("tool_call", name="operate", args={"goal": "edit clip"}))
            result = agent.backend.results[-1][1]
            assert result["ok"] and result["steps"] == 7 and result["summary"] == "Edited", result
            for entry in result["trace"]:
                assert entry in agent.trace and entry["model_ms"] >= 0 and entry["exec_ms"] >= 0
            assert not (await agent.tool_act(["click 640 0"]))["ok"]
        finally:
            await session.live_stop()

    asyncio.run(run())
    assert lines == ["click 640 0 right", "double 1279 830", "drag 0 0 640 415", "scroll 640 0 0 40",
                     "press ctrl+z", r'type "a\"b\nc"', "press enter"]
    for i, data in enumerate(requests):
        assert "edit clip" in data["messages"][0]["content"]
        assert json.dumps(data).count("data:image/jpeg;base64,") == min(i + 1, 3)
        if i:
            url = data["messages"][-1]["content"][-1]["image_url"]["url"]
            assert base64.b64decode(url.split(",")[1]) == str(i if i < 6 else 7).encode()


@pytest.mark.parametrize("case", ["denial", "guard", "invalid", "limit", "impossible", "stale"])
def test_operator_stops(monkeypatch, case):
    lines = []

    def serve(request):
        if case == "invalid":
            return reply("press", keys="ctrl+z\npress enter")
        if case == "impossible":
            return reply("answer", content="Impossible: no clip")
        if case == "limit":
            return reply("press", keys="ctrl+z")
        return reply("write", content="new.txt", press_enter=True)

    fake_server(monkeypatch, serve)
    monkeypatch.setattr("freefall.live.agent.explorer_hides_extensions", lambda: True)

    async def run():
        session, _ = local_session()
        session.cfg.operator = SPEC

        async def act(batch):
            lines.extend(batch)
            if case == "denial":
                return [batch[0] + " (denied: not confirmed)"]
            if case != "stale":
                session.ring.push(Frame(b"x", 1280, 831, session.clock.now()))
            return [batch[0] + " (ok)"]

        session.live_act = act
        await session.live_start()
        try:
            session.state = {"front_program": "echo" if case == "guard" else "explorer"}
            session.live.last_line = "press f2"
            result = await session.live.tool_operate("rename")
            assert not result["ok"] and result["steps"] == (20 if case in ("limit", "stale") else 1)
            assert not session.acting
            return result["summary"]
        finally:
            await session.live_stop()

    summary = asyncio.run(run())
    if case == "denial":
        assert "not confirmed" in summary and lines == ['type "new"']
    elif case == "limit":
        assert lines == ["press ctrl+z"] * 20
    elif case == "stale":
        # Echo: no new frame means the screen did not change; the operator
        # goes on with the newest one instead of giving up.
        assert "limit" in summary and lines[:2] == ['type "new"', "press enter"]
    else:
        assert not lines
        if case == "guard":
            assert "keys refused" in summary


@pytest.mark.parametrize("cancel", ["interrupted", "tool_cancel", "stop", "activity", "transcript_in"])
def test_operator_cancel(monkeypatch, cancel):
    async def run():
        session, _ = local_session()
        session.cfg.operator = SPEC
        started = asyncio.Event()

        async def serve(request):
            started.set()
            await asyncio.Event().wait()

        fake_server(monkeypatch, serve)
        await session.live_start()
        agent = session.live
        try:
            await agent._on_event(LiveEvent("tool_call", name="operate", call_id="1", args={"goal": "edit"}))
            task = agent._tool_tasks["1"]
            await asyncio.wait_for(started.wait(), 2)
            if cancel == "stop":
                await session.stop()
            else:
                await agent._on_event(LiveEvent(cancel, active=True, text="instead", args={"ids": ["1"]}))
            with pytest.raises(asyncio.CancelledError):
                await task
            assert not session.acting and not agent.act_lock.locked()
        finally:
            await session.live_stop()

    asyncio.run(run())


def test_operator_uses_session_gate(monkeypatch):
    replies = iter([reply("click", element="cut", x=500, y=0, button="left"), reply("answer", content="ok")])
    fake_server(monkeypatch, lambda request: next(replies))

    async def run():
        session, _ = local_session()
        session.cfg.operator = SPEC
        await session.live_start()
        try:
            agent = session.live
            result = await agent.tool_operate("cut")
            assert session.last_live_brain.timings
            assert any(row.get("line") == "click 640 0" for row in agent.trace)
            assert result["trace"][0]["action"] == "click"
        finally:
            await session.live_stop()

    asyncio.run(run())


def test_operator_rejects_multiple_actions(monkeypatch):
    call = {"function": {"name": "press", "arguments": '{"keys":"ctrl+z"}'}}
    fake_server(monkeypatch, lambda _: httpx.Response(200, json={
        "choices": [{"message": {"tool_calls": [call, call]}}],
    }))

    async def run():
        session, _ = local_session()
        session.cfg.operator = SPEC
        await session.live_start()
        try:
            result = await session.live.tool_operate("undo")
            assert not result["ok"] and result["steps"] == 1
            assert not any("line" in row for row in session.live.trace)
        finally:
            await session.live_stop()

    asyncio.run(run())


def test_operator_endpoint_requires_trusted_config(tmp_path, monkeypatch):
    from freefall import config

    path = tmp_path / "freefall.toml"
    path.write_text(f'operator = "{SPEC}"')
    monkeypatch.delenv("FREEFALL_OPERATOR", raising=False)
    monkeypatch.setattr(config, "CONFIG_PATHS", [path])
    monkeypatch.setattr(config, "CWD_CONFIG", path)
    assert config.load_config().operator == ""
    assert config.load_config(path).operator == SPEC


def test_gemini_operator_uses_nonblocking_default():
    from freefall.live.agent import OPERATE_TOOL
    from freefall.live.gemini import GeminiLiveBackend
    from freefall.providers.gemini_live import build_setup_message

    backend = GeminiLiveBackend(api_key="fixture")
    setup = build_setup_message("gemini-4-live", backend.config, system_instruction="sys", tools=[OPERATE_TOOL])
    declaration = setup["setup"]["tools"][0]["functionDeclarations"][0]
    assert declaration["name"] == "operate" and declaration.get("behavior", "NON_BLOCKING") == "NON_BLOCKING"

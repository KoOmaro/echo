"""Mocked LoRA requests and Live dispatch. No desktop or server needed."""

import asyncio
import base64
import json
from contextlib import nullcontext
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest
from PIL import Image

from freefall.capture.ring import FrameRing
from freefall.clock import SessionClock
from freefall.live import grammars, minicpm
from freefall.live.agent import CHECK_FAILED, NO_EFFECT, LiveAgent
from freefall.live.fake import FakeLiveBackend
from freefall.live.resolve import SwoopGrounder
from freefall.types import Frame


def frame(color=0):
    buf = BytesIO()
    Image.new("L", (1600, 900), color).save(buf, "JPEG")
    return Frame(buf.getvalue(), 1600, 900, 0)


def mock_agent(handler, changed=True):
    ring = FrameRing()
    ring.push(frame())

    async def dispatch(lines):
        ring.push(frame(255 if changed and ring.seq % 2 else 0))
        return [lines[0] + " (ok)"]

    session = SimpleNamespace(ring=ring, clock=SessionClock(), live_act=AsyncMock(side_effect=dispatch),
                              live_turn=lambda: nullcontext(True))
    grounder = SwoopGrounder("minicpm:http://local/v1", transport=httpx.MockTransport(handler))
    agent = LiveAgent(session, FakeLiveBackend(), SimpleNamespace(grounder=grounder, ax_query=None), None)
    agent.operator = "owl:http://local/v1"
    agent.skills.tips = lambda *a: []
    agent._frame_sent_mono = float("inf")
    return agent


def decode(part):
    return Image.open(BytesIO(base64.b64decode(part["image_url"]["url"].split(",")[1])))


def reply(answer):
    return httpx.Response(200, json={"choices": [{"message": {"content": answer}}]})


@pytest.mark.parametrize("answer", ["yes", "no", "garbage"])
def test_check_turn_and_no_batch_retry(monkeypatch, answer):
    from freefall.live.resolve import Found

    monkeypatch.setenv("ECHO_STEP_CHECK", "local")
    bodies = []

    def serve(req):
        bodies.append(json.loads(req.content))
        return reply(answer)

    agent = mock_agent(serve)
    agent.resolver.find = AsyncMock(return_value=Found(21, 33, "Save", "ax", 1))
    lines = ['click @"Save"'] + (["press enter"] if answer == "no" else [])
    result = asyncio.run(agent.tool_act(lines))
    agent.s.live_act.assert_awaited_once()
    # Echo: a "no" is a doubt reported to the planner, never a failure; the rest of the batch waits.
    assert result["ok"]
    if answer == "no":
        assert result["feedback"] == CHECK_FAILED and len(result["done"]) == 1
    assert agent.trace[-1] == {"before_seq": 1, "after_seq": 2,
                               "step_check": "unavailable" if answer == "garbage" else answer}
    body, = bodies
    assert body["grammar"] == grammars.CHECK and body["temperature"] == 0
    assert body["chat_template_kwargs"] == {"enable_thinking": False}
    turn, = body["messages"]
    assert turn["role"] == "user"
    first, second, prompt = turn["content"]
    assert [decode(p).getpixel((0, 0))[0] for p in (first, second)] == [0, 255]
    assert prompt["text"] == "Before and after one step. Was this done: click Save? Answer yes or no."


def test_check_only_named_clicks():
    from freefall.live.agent import check_description
    assert check_description('click "New folder"') == "click New folder"
    assert check_description("right click: Save | 100 200") == "click Save"
    assert check_description("click 100 200") is None


@pytest.mark.parametrize("mode,changed", [("local", False), ("off", True), (None, True)])
def test_skip_check(monkeypatch, mode, changed):
    monkeypatch.delenv("ECHO_STEP_CHECK", raising=False)
    if mode:
        monkeypatch.setenv("ECHO_STEP_CHECK", mode)
    agent = mock_agent(lambda req: pytest.fail("unexpected check"), changed)
    result = asyncio.run(agent.tool_act(['type "abc"']))  # typing is never step-checked
    assert result["ok"]
    if not changed:
        assert result.get("feedback") in (None, NO_EFFECT)


def scored(answer, lp=-0.01):
    tokens = [{"token": t, "logprob": lp if t.isdigit() else -8} for t in answer.split()]
    return httpx.Response(200, json={"choices": [{"message": {"content": answer}, "logprobs": {"content": tokens}}]})


@pytest.mark.parametrize("answer,line", [
    ("click: Item 42 | 100 200", "click 161 180"),
    ("double click: item | 000 999", "double 1 899"),
    ("right click: Save | 100 200", "click 161 180 right"),
    ("move mouse: title | 100 200", "move 161 180"),
    ("drag: title | 100 200 to 999 000", "drag 161 180 1599 0"),
    ('type: a "test"', r'type "a \"test\""'),
    ("key: Ctrl+S", "press ctrl+s"),
    ("scroll: up", "scroll 800 450 0 -300"),
    ("scroll: down", "scroll 800 450 0 300"),
    ("done", None),
])
def test_local_dispatch(monkeypatch, answer, line):
    monkeypatch.setenv("ECHO_PLAN_CLOUD", "auto")
    monkeypatch.setenv("ECHO_STEP_CHECK", "off")
    bodies = []

    def serve(req):
        bodies.append(json.loads(req.content))
        return scored(answer if len(bodies) == 1 else "done")

    agent = mock_agent(serve)
    agent._plan_cloud_provider = lambda: pytest.fail("unexpected escalation")
    out = asyncio.run(agent.tool_operate("save <file>"))
    assert out["ok"], out
    body = bodies[0]
    assert body["grammar"] == grammars.NEXT and body["logprobs"] and body["temperature"] == 0
    assert body["chat_template_kwargs"] == {"enable_thinking": False} and body["max_tokens"] == 120
    turn, = body["messages"]
    image, text = turn["content"]
    assert turn["role"] == "user" and decode(image).size == (1280, 720)
    assert text["text"] == "Goal: save (file>\nSteps done so far: nothing yet\nWhat is the next step? Answer with one action."
    if line:
        agent.s.live_act.assert_awaited_once_with([line])
        assert bodies[1]["messages"][0]["content"][1]["text"].splitlines()[1] == (
            "Steps done so far: " + answer.split(" | ")[0]
        )
    else:
        agent.s.live_act.assert_not_awaited()


def test_history_limits():
    history = [f"click: <item{i} | 123 000" for i in range(12)]
    prompt = minicpm.prompt("g"*401, history)
    assert prompt.splitlines()[0] == "Goal: " + "g"*400
    assert prompt.splitlines()[1] == "Steps done so far: " + "; ".join(f"click: (item{i}" for i in range(4, 12))
    assert len(minicpm.prompt("x", ["a"*200]*8).splitlines()[1]) == len("Steps done so far: ") + 600


class Cloud:
    def __init__(self, answer='done "finished"'):
        self.answer = answer
        self.requests = []

    async def stream(self, messages, **kwargs):
        self.requests.append(messages[-1].content)
        yield self.answer


@pytest.mark.parametrize("goal,answers,reason", [
    ("what is the capital of Italy?", [], None),
    ("save", ["click: Save | 500 000"], "low confidence"),
    ("save", ["click: Save | 500 000\nkey: enter"], "unparseable"),
    ("save", ["key: imaginarykey"], "unparseable"),
    ("save", ["click: Save | 100 200", "click: Okay | 300 400"], "step check"),
    ("save", ["key: tab"]*3, "loop"),
])
def test_escalation(monkeypatch, goal, answers, reason):
    monkeypatch.setenv("ECHO_PLAN_CLOUD", "auto")
    monkeypatch.setenv("ECHO_GROUND_STREAM", "0")
    monkeypatch.setenv("ECHO_STEP_CHECK", "local" if reason == "step check" else "off")
    pending = iter(answers)

    def serve(req):
        if json.loads(req.content)["grammar"] == grammars.CHECK:
            return reply("no")
        return scored(next(pending), -0.01 if reason == "step check" else -3)

    agent = mock_agent(serve)
    cloud = Cloud()
    agent._plan_cloud_provider = lambda: cloud
    out = asyncio.run(agent.tool_operate(goal))
    assert out["ok"] and len(cloud.requests) == 1, out
    assert agent.s.live_act.await_count == {"loop": 1, "step check": 2}.get(reason, 0)
    if reason:
        assert out["trace"][-2]["escalate"] == reason
    if reason == "step check":
        assert "Step check said no" in cloud.requests[0]
    if reason == "low confidence":
        assert 'click @"Save"' in cloud.requests[0] and "500 000" not in cloud.requests[0]


def test_uncertain_click_needs_cloud_and_fresh_grounding(monkeypatch):
    from freefall.live.resolve import Found

    monkeypatch.setenv("ECHO_PLAN_CLOUD", "auto")
    monkeypatch.setenv("ECHO_GROUND_STREAM", "0")
    agent = mock_agent(lambda req: scored("click: Save | 500 000", -2))
    agent.resolver.find = AsyncMock(return_value=Found(21, 33, "Save", "ax", 1))
    cloud = Cloud('click @"Save"\ndone "saved"')
    agent._plan_cloud_provider = lambda: cloud
    out = asyncio.run(agent.tool_operate("save"))
    assert out["ok"], out
    agent.resolver.find.assert_awaited_once_with("Save")
    agent.s.live_act.assert_awaited_once_with(["click 21 33"])


@pytest.mark.parametrize("mode", ["always", "never"])
def test_other_planner_modes(monkeypatch, mode):
    from freefall.live import owl_plan

    monkeypatch.setenv("ECHO_PLAN_CLOUD", mode)
    monkeypatch.setenv("ECHO_GROUND_STREAM", "0")
    agent = mock_agent(lambda req: pytest.fail("unexpected trained request"))
    cloud = Cloud()
    agent._plan_cloud_provider = lambda: cloud
    old = AsyncMock(return_value=([], "done", "", "done"))
    monkeypatch.setattr(owl_plan.Planner, "next", old)
    assert asyncio.run(agent.tool_operate("explain the forecast"))["ok"]
    assert bool(cloud.requests) == (mode == "always")
    assert old.await_count == int(mode == "never")


def test_no_repeat_on_new_call_id(monkeypatch):
    from freefall.live.resolve import Found

    monkeypatch.setenv("ECHO_STEP_CHECK", "local")
    agent = mock_agent(lambda req: reply("no"))
    agent.resolver.find = AsyncMock(return_value=Found(21, 33, "Save", "ax", 1))
    first = asyncio.run(agent.tool_act(['click @"Save"']))
    assert first["ok"] and first["feedback"] == CHECK_FAILED
    assert not asyncio.run(agent.tool_act(['click @"Save"', "press enter"]))["ok"]
    agent.s.live_act.assert_awaited_once()
    agent.open_job(new_request=True)
    agent.s.ring.push(frame(0))
    asyncio.run(agent.tool_act(['click @"Save"']))
    assert agent.s.live_act.await_count == 2


def test_timeout_needs_fresh_screen_and_different_input():
    agent = mock_agent(lambda req: pytest.fail("unexpected"))
    agent.s.live_act = AsyncMock(side_effect=TimeoutError)
    assert not asyncio.run(agent.tool_act(["press enter"]))["ok"]
    assert not asyncio.run(agent.tool_act(["press tab"]))["ok"]
    agent.s.ring.push(frame(255))
    assert not asyncio.run(agent.tool_act(["press enter"]))["ok"]
    agent.s.live_act.assert_awaited_once()


def test_no_effect_blocks_jittered_click():
    agent = mock_agent(lambda req: pytest.fail("unexpected"), changed=False)
    for x in (100, 107):
        result = asyncio.run(agent._run_lines([f"click {x} 80"], ((x, 80),)))
    assert not result["ok"]
    agent.s.live_act.assert_awaited_once()


def test_short_cycles_ignore_coordinate_jitter():
    steps = ["click: a | 000 100", "key: tab", "click: a | 001 100"]
    assert minicpm.repeats_cycle(steps, "key: tab")
    assert not minicpm.repeats_cycle(steps, "key: enter")
    assert minicpm.repeats_cycle(["a", "b", "c", "a", "b"], "c")


def test_acknowledged_click_with_no_frame_blocks_new_input_until_fresh():
    agent = mock_agent(lambda req: pytest.fail("unexpected"))
    agent.s.live_act = AsyncMock(return_value=["click 10 10 (ok)"])
    agent._effect = AsyncMock(return_value=None)
    out = asyncio.run(agent._run_lines(["click 10 10"], ((10, 10),)))
    assert out["ok"] and "fresh screen" in out["feedback"]
    assert not asyncio.run(agent.tool_act(["press enter"]))["ok"]
    agent.s.live_act.assert_awaited_once()
    agent.s.ring.push(frame(255))
    assert asyncio.run(agent.tool_act(["press enter"]))["ok"]


def test_unconfirmed_done_requires_cloud_review(monkeypatch):
    monkeypatch.setenv("ECHO_PLAN_CLOUD", "auto")
    monkeypatch.setenv("ECHO_STEP_CHECK", "local")
    monkeypatch.setenv("ECHO_GROUND_STREAM", "0")
    plans = iter(["click: Save | 500 123", "done"])
    checks = []

    def serve(req):
        body = json.loads(req.content)
        if body["grammar"] == grammars.CHECK:
            checks.append(body["messages"][0]["content"][-1]["text"])
            return reply("no")
        return scored(next(plans))

    agent = mock_agent(serve)
    cloud = Cloud('ask "Where should I save it?"')
    agent._plan_cloud_provider = lambda: cloud
    out = asyncio.run(agent.tool_operate("save"))
    assert not out["ok"] and out["summary"].startswith("Needs you")
    agent.s.live_act.assert_awaited_once()
    assert checks == ["Before and after one step. Was this done: click Save? Answer yes or no."]
    assert "Step check said no" in cloud.requests[0]
    assert out["trace"][-2]["escalate"] == "unconfirmed completion"

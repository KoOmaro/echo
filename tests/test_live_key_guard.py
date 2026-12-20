"""Echo: Live sends keys only to the app it opened or clicked into."""

import asyncio
import time
from contextlib import contextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock

from freefall.capture.ring import FrameRing
from freefall.clock import SessionClock
from freefall.live.agent import LiveAgent, launcher_to_open
from freefall.live.fake import FakeLiveBackend


def agent_with(front):
    """An agent whose client reports `front` as the program in front; an
    open or click changes it to the value in `after`."""
    sent: list[str] = []
    session = SimpleNamespace(ring=FrameRing(), clock=SessionClock(), state={"front_program": front}, state_t=0.0)

    async def live_act(lines):
        sent.extend(lines)
        line = lines[0]
        if line.startswith(("open", "click")) and session.after:
            session.state["front_program"] = session.after
            session.state_t = time.monotonic() + 1
        return [f"{line} (ok)"]

    @contextmanager
    def live_turn():
        yield True

    session.live_act, session.live_turn, session.after = live_act, live_turn, None
    agent = LiveAgent(session, FakeLiveBackend(), None, None)
    agent._resolve_line = AsyncMock(side_effect=lambda line: (line, None))
    return agent, session, sent


def test_keys_into_claude_with_no_app_chosen_are_refused():
    agent, _s, sent = agent_with("claude")
    r = asyncio.run(agent.tool_act(['type "play 2048"', "press enter"]))
    assert r["ok"] is False and sent == []


def test_keys_never_go_to_claude_even_after_clicking_it():
    agent, s, sent = agent_with("msedge")
    s.after = "claude"
    r = asyncio.run(agent.tool_act(['click @"chat box"', 'type "hi"']))
    assert r["ok"] is False and sent == ['click @"chat box"']


def test_keys_after_opening_the_app_go_through():
    agent, s, sent = agent_with("claude")
    s.after = "msedge"
    r = asyncio.run(agent.tool_act(['open "Microsoft Edge"', "press ctrl+t", 'type "play2048.co"', "press enter"]))
    assert r["ok"] is True and len(sent) == 4


def test_keys_stop_when_another_app_comes_to_the_front():
    agent, s, sent = agent_with("claude")
    s.after = "msedge"
    assert asyncio.run(agent.tool_act(['open "Microsoft Edge"', "press up"]))["ok"] is True
    s.state["front_program"] = "discord"
    r = asyncio.run(agent.tool_act(["press up"]))
    assert r["ok"] is False and "discord" in r["error"]


def test_a_spoken_request_uses_the_app_in_front():
    # "up" said while 2048 is open in Edge: no click needed.
    agent, s, sent = agent_with("msedge")
    agent.user_t = time.monotonic()
    assert asyncio.run(agent.tool_act(["press up"]))["ok"] is True
    # A new request after the user switched to Notepad follows them there.
    s.state["front_program"] = "notepad"
    agent.user_t = time.monotonic() + 5
    assert asyncio.run(agent.tool_act(['type "hi"']))["ok"] is True


def test_a_new_request_never_adopts_claude():
    agent, s, sent = agent_with("claude")
    agent.user_t = time.monotonic()
    assert asyncio.run(agent.tool_act(['type "play 2048"']))["ok"] is False and sent == []


def test_no_client_report_means_no_check():
    agent, s, sent = agent_with(None)
    assert asyncio.run(agent.tool_act(["press tab"]))["ok"] is True


def test_launcher_typing_becomes_open():
    assert launcher_to_open(["press win", 'type "calculator"', "press enter", 'click @"7"']) == [
        'open "calculator"',
        'click @"7"',
    ]
    assert launcher_to_open(['click @"search"', 'type "hello"', "press enter"]) == [
        'click @"search"',
        'type "hello"',
        "press enter",
    ]

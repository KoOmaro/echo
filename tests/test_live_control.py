import asyncio
import json

import pytest
from test_live import local_session

from freefall.live import LiveEvent


@pytest.mark.parametrize("kind", ["activity", "transcript_in", "interrupted", "typed"])
def test_redirect_act(kind):
    async def run():
        s, _ = local_session()
        started = asyncio.Event()
        calls = []

        async def act(lines):
            calls.extend(lines)
            started.set()
            await asyncio.Future()

        s.live_act = act
        await s.live_start()
        a = s.live
        try:
            for cid in ("one", "two"):
                await a._on_event(LiveEvent("tool_call", call_id=cid, name="act",
                                            args={"lines": ["press a", "press b"]}))
            await asyncio.wait_for(started.wait(), 1)
            if kind == "typed":
                await a.user_text_in("instead")
            else:
                await a._on_event(LiveEvent(kind, text="instead", active=True))
            await asyncio.wait_for(asyncio.gather(*a.tasks, return_exceptions=True), 1)
            assert calls == ["press a"] and not s.acting
            if kind in ("typed", "transcript_in"):
                assert a.request_text == "instead"
        finally:
            await s.close()

    asyncio.run(run())


@pytest.mark.parametrize("reason", ["question", "takeover"])
def test_wait_for_new_request(reason):
    async def run():
        s, _ = local_session()
        await s.live_start()
        a = s.live
        try:
            await a.user_text_in("edit")
            a.schedule_nudge()
            if reason == "question":
                await a._on_event(LiveEvent("transcript_out", text="Which layer? "))
            else:
                await s.stop()
            await a._on_event(LiveEvent("turn_complete"))
            assert not a.job_open and not a._nudge_task
            await a._on_event(LiveEvent("tool_call", name="act", args={"lines": ["press a"]}))
            assert not a.tasks and not a.backend.results[-1][1]["ok"]
            await a._on_event(LiveEvent("transcript_in", text="second", final=True))
            assert a.job_open and a.request_text == "second"
        finally:
            await s.close()

    asyncio.run(run())


@pytest.mark.parametrize("phrase,count", [("Undo that!", 1), ("go back two steps", 2), ("deshaz 3", 2)])
def test_local_undo(phrase, count):
    async def run():
        s, _ = local_session()
        s.state = {"front_program": "editor"}
        lines, notes = [], []

        async def act(batch):
            lines.extend(batch)
            return [batch[0] + " (ok)"]

        async def note(text):
            notes.append(text)

        s.live_act = act
        await s.live_start()
        a = s.live
        a.backend.send_text = note
        try:
            a.user_t = 1
            await a.tool_act(['type "old"'])
            await a.tool_act(['type "new"', 'press ctrl+a', 'press delete'])
            await a._on_event(LiveEvent("transcript_in", text=phrase, final=True))
            await asyncio.gather(*a.tasks)
            assert lines.count("press ctrl+z") == count
            assert len(notes) == 1 and f"{count} Ctrl+Z to editor" in notes[0]
            assert not a.job_open
            s.state["front_program"] = "other"
            await a.user_text_in("undo")
            await asyncio.gather(*a.tasks)
            assert lines.count("press ctrl+z") == count
        finally:
            await s.close()

    asyncio.run(run())


def test_gemini_fragmented_undo():
    from test_live import StubGeminiSession

    from freefall.live.gemini import GeminiLiveBackend

    async def run():
        b = GeminiLiveBackend(api_key="fixture")
        b.session = StubGeminiSession([
            {"serverContent": {"interrupted": True, "inputTranscription": {"text": "go"}}},
            {"serverContent": {"inputTranscription": {"text": " back"}}},
            {"serverContent": {"inputTranscription": {"finished": True}}},
        ])
        events = [ev async for ev in b.events()]
        assert events[0].kind == "interrupted"
        assert events[3] == LiveEvent("transcript_in", text="go back", final=True)

    asyncio.run(run())


def test_phone_cancel_and_undo_operator(monkeypatch):
    from test_live_holo import SPEC, fake_server, reply

    from freefall.types import Frame

    async def run():
        s, _ = local_session()
        s.cfg.operator = SPEC
        s.state = {"front_program": "editor"}
        lines = []
        responses = iter([reply("write", content="one", press_enter=False),
                          reply("write", content="two", press_enter=False),
                          reply("answer", content="finished")])
        fake_server(monkeypatch, lambda _: next(responses))

        async def act(batch):
            lines.extend(batch)
            s.ring.push(Frame(b"image", 1280, 831, s.clock.now()))
            return [batch[0] + " (ok)"]

        s.live_act = act
        await s.live_start()
        a = s.live
        try:
            a.user_t = 1
            assert (await a.tool_operate("edit"))["ok"]
            assert a.undo_count == 2
            with pytest.raises(ValueError):
                await s.receive(json.dumps({"type": "live.undo", "data": {"steps": True}}))
            await s.receive(json.dumps({"type": "live.undo", "data": {"steps": 2}}))
            await asyncio.gather(*a.tasks)
            assert lines[-2:] == ["press ctrl+z"] * 2 and a.undo_count == 0
            await a.user_text_in("continue")
            await s.receive(json.dumps({"type": "live.cancel_turn", "data": {}}))
            assert s.live is a and not a.job_open and not a.closed
        finally:
            await s.close()

    asyncio.run(run())


def test_local_undo_respects_guard_denial_and_new_speech():
    async def run():
        s, _ = local_session()
        s.state = {"front_program": "editor"}
        lines = []

        async def act(batch):
            lines.extend(batch)
            return [batch[0] + (" (denied: rejected)" if len(lines) > 1 else " (ok)")]

        s.live_act = act
        await s.live_start()
        a = s.live
        try:
            await a._on_event(LiveEvent("transcript_in", text="edit", final=True))
            assert not (await a.tool_act(['type "a"', 'type "b"']))["ok"]
            assert a.undo_count == 1
            s.state["front_program"] = "claude"
            await a._on_event(LiveEvent("transcript_in", text="undo", final=True))
            await asyncio.gather(*a.tasks)
            assert len(lines) == 2 and a.undo_count == 1
            s.state["front_program"] = "editor"
            await a.user_text_in("deshaz eso")
            await asyncio.gather(*a.tasks)
            assert len(lines) == 3 and a.undo_count == 1
        finally:
            await s.close()

    asyncio.run(run())


def test_interrupted_before_dispatch_replies_but_never_acts():
    async def run():
        s, _ = local_session()
        await s.live_start()
        a = s.live
        try:
            await a._on_event(LiveEvent("tool_call", name="act", call_id="early", args={"lines": ["press a"]}))
            await a._on_event(LiveEvent("interrupted"))
            await asyncio.gather(*a.tasks, return_exceptions=True)
            await asyncio.sleep(0)
            assert not s.acted
            assert a.backend.results == [("act", {"ok": False, "error": "stopped by the user"})]
        finally:
            await s.close()

    asyncio.run(run())


def test_teaching_prompt():
    from freefall.live.agent import _live_prompt

    for operator in (True, False):
        assert "where, how, or show me questions, use draw only. Never act" in _live_prompt(operator)


def test_go_back_with_nothing_recorded_hands_it_to_live():
    # Echo: "go back" in a browser means the previous page; with no recorded
    # edits Live must handle it from the screen, not be told to do nothing.
    async def run():
        s, _ = local_session()
        s.state = {"front_program": "msedge"}
        lines, notes = [], []

        async def act(batch):
            lines.extend(batch)
            return [batch[0] + " (ok)"]

        async def note(text):
            notes.append(text)

        s.live_act = act
        await s.live_start()
        a = s.live
        a.backend.send_text = note
        try:
            a.user_t = 1
            await a._on_event(LiveEvent("transcript_in", text="go back", final=True))
            await asyncio.gather(*a.tasks)
            assert "press ctrl+z" not in lines
            assert len(notes) == 1 and "Handle the user's request yourself" in notes[0] and "alt+left" in notes[0]
            assert "Do not retry" not in notes[0]
        finally:
            await s.close()

    asyncio.run(run())

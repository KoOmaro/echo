"""WebSocket Session + EarlyTranscriber + Brain integration tests for early-start:
- Reversible instant commands run before input.audio.end and never run twice.
- Planned reversible steps run while talking; irreversible steps (type/enter/send)
  hold until final confirms, then release without re-planning.
- Diverged or cancelled finals drop held steps (no stray input), Escape open
  menus, and run the true final request cleanly.
- Config validation for early_start.
"""

import asyncio
import json

import pytest

from freefall.config import CWD_CONFIG_UNTRUSTED, ConfigError, load_config
from freefall.providers.fake import FakeProvider
from test_early_stt import CountingSTT, quiet, voiced
from test_server import HEADER, client, send, until


def test_early_start_config_validation_and_untrusted_cwd(monkeypatch):
    assert "early_start" in CWD_CONFIG_UNTRUSTED
    monkeypatch.setenv("FREEFALL_EARLY_START", " ON ")
    assert load_config(overrides={}).early_start == "on"
    monkeypatch.setenv("FREEFALL_EARLY_START", "maybe")
    with pytest.raises(ConfigError, match="early_start must be auto, on or off"):
        load_config(overrides={})


def test_session_early_instant_scroll_runs_before_audio_end_and_once(monkeypatch):
    stt = CountingSTT(text="Scroll down.")
    monkeypatch.setattr("freefall.server.session.make_stt", lambda *a, **kw: stt)

    async def run():
        async with client(mode="background", target_app="FixtureSim") as (ws, s):
            s.cfg.early_start = "on"
            s.cfg.stt_early = "on"
            cmds = []

            async def drain_and_ack():
                while True:
                    msg = json.loads(await ws.recv())
                    if msg["type"] == "computer.commands":
                        for c in msg["data"]["cmds"]:
                            cmds.append(c["line"])
                            await send(
                                ws,
                                "computer.command.results",
                                results=[dict(cmd_id=c["cmd_id"], ok=True, at=1.0)],
                            )
                    elif msg["type"] == "task.updated" and msg["data"]["state"] == "done":
                        return msg["data"]

            reader = asyncio.create_task(drain_and_ack())
            seq = 1
            for chunk in (voiced(500), quiet(300)):
                for i in range(0, len(chunk), 960):
                    await ws.send(HEADER.pack(2, 0, seq) + chunk[i : i + 960])
                    seq += 1
            # Wait for speculative scroll BEFORE input.audio.end is sent!
            for _ in range(50):
                if cmds:
                    break
                await asyncio.sleep(0.01)
            assert len(cmds) == 1 and cmds[0].startswith("scroll "), cmds

            await send(ws, "input.audio.end")
            final_task = await asyncio.wait_for(reader, 5.0)
            assert final_task["title"] == "Scroll down."
            # Never scrolled twice!
            assert len(cmds) == 1
            assert len(stt.calls) == 1

    asyncio.run(run())


def test_session_early_plan_runs_reversible_holds_irreversible_until_final(monkeypatch):
    stt = CountingSTT(text="Click the search field and type Jev.")
    planner = FakeProvider("scripted", 'focus #1\ntype #1 "Jev"\ndone "typed"\n')
    monkeypatch.setattr("freefall.server.session.make_stt", lambda *a, **kw: stt)
    monkeypatch.setattr("freefall.server.session.get_provider", lambda *a, **kw: planner)

    async def run():
        async with client(mode="background", target_app="FixtureSim") as (ws, s):
            s.cfg.early_start = "on"
            s.cfg.stt_early = "on"
            # Provide an element table with #1 as a text field
            await send(
                ws,
                "ax.elements",
                table="e1",
                frame_seq=s.ring.newest().seq,
                frame=[s.ring.newest().width, s.ring.newest().height],
                elements=[dict(n=1, role="AXTextField", placeholder="Search", id="search", x=20, y=20, w=200, h=40)],
            )
            cmds = []

            async def drain_and_ack():
                while True:
                    msg = json.loads(await ws.recv())
                    if msg["type"] == "computer.commands":
                        for c in msg["data"]["cmds"]:
                            cmds.append(c["line"])
                            await send(
                                ws,
                                "computer.command.results",
                                results=[dict(cmd_id=c["cmd_id"], ok=True, at=1.0)],
                            )
                    elif msg["type"] == "task.updated" and msg["data"]["state"] == "done":
                        return msg["data"]

            reader = asyncio.create_task(drain_and_ack())
            seq = 1
            for chunk in (voiced(500), quiet(300)):
                for i in range(0, len(chunk), 960):
                    await ws.send(HEADER.pack(2, 0, seq) + chunk[i : i + 960])
                    seq += 1

            # Wait for reversible focus #1 to run while type #1 "Jev" is HELD!
            for _ in range(80):
                if s._spec_state is not None and s._spec_state.held_lines:
                    break
                await asyncio.sleep(0.01)

            assert cmds == ["focus #1"], cmds
            assert s._spec_state is not None
            assert any("type #1" in ln for ln in s._spec_state.held_lines)

            # Confirm via input.audio.end -> held type #1 "Jev" releases without a second planner call!
            await send(ws, "input.audio.end")
            final_task = await asyncio.wait_for(reader, 5.0)
            assert final_task["title"] == "Click the search field and type Jev."
            assert cmds == ["focus #1", 'type #1 "Jev"', 'done "typed"'], cmds
            assert len(planner.calls) == 1

    asyncio.run(run())


def test_session_diverged_final_drops_held_type_escapes_menu_and_runs_new_intent(monkeypatch):
    class TwoPhaseSTT:
        name = "fake:two"

        def __init__(self):
            self.n = 0

        async def transcribe(self, pcm, rate):
            self.n += 1
            if self.n == 1:
                return "Open File menu"
            return "Open File menu, actually scroll down"

    stt = TwoPhaseSTT()
    planner = FakeProvider("scripted", 'press shift+f10\ntype "SHOULD NOT RUN"\ndone "no"\n')
    monkeypatch.setattr("freefall.server.session.make_stt", lambda *a, **kw: stt)
    monkeypatch.setattr("freefall.server.session.get_provider", lambda *a, **kw: planner)

    async def run():
        async with client(mode="background", target_app="FixtureSim") as (ws, s):
            s.cfg.early_start = "on"
            s.cfg.stt_early = "on"
            cmds = []
            done_titles = []

            async def drain_and_ack():
                while True:
                    msg = json.loads(await ws.recv())
                    if msg["type"] == "computer.commands":
                        for c in msg["data"]["cmds"]:
                            cmds.append(c["line"])
                            await send(
                                ws,
                                "computer.command.results",
                                results=[dict(cmd_id=c["cmd_id"], ok=True, at=1.0)],
                            )
                    elif msg["type"] == "task.updated" and msg["data"]["state"] == "done":
                        done_titles.append(msg["data"]["title"])
                        if "scroll down" in msg["data"]["title"]:
                            return

            reader = asyncio.create_task(drain_and_ack())
            seq = 1
            for chunk in (voiced(500), quiet(300)):
                for i in range(0, len(chunk), 960):
                    await ws.send(HEADER.pack(2, 0, seq) + chunk[i : i + 960])
                    seq += 1

            # Wait for reversible context menu open + held type
            for _ in range(80):
                if s._spec_state is not None and s._spec_state.held_lines:
                    break
                await asyncio.sleep(0.01)

            assert cmds == ["press shift+f10"], cmds
            assert s._spec_state.opened_menus == 1

            # Speaker continues with a correction -> final differs!
            for chunk in (voiced(400), quiet(200)):
                for i in range(0, len(chunk), 960):
                    await ws.send(HEADER.pack(2, 0, seq) + chunk[i : i + 960])
                    seq += 1
            await send(ws, "input.audio.end")

            # Wait for Escape rollback (dismisses open context menu)
            for _ in range(80):
                if "press escape" in cmds:
                    break
                await asyncio.sleep(0.01)

            assert "press escape" in cmds, cmds
            assert not any("SHOULD NOT RUN" in c for c in cmds), cmds
            reader.cancel()

    asyncio.run(run())


def test_session_cancelled_final_escapes_open_menu_with_zero_stray_input(monkeypatch):
    class CancelSTT:
        name = "fake:cancel"

        def __init__(self):
            self.n = 0

        async def transcribe(self, pcm, rate):
            self.n += 1
            return "Open File menu" if self.n == 1 else "never mind"

    stt = CancelSTT()
    planner = FakeProvider("scripted", 'press shift+f10\ntype "NEVER TYPE THIS"\n')
    monkeypatch.setattr("freefall.server.session.make_stt", lambda *a, **kw: stt)
    monkeypatch.setattr("freefall.server.session.get_provider", lambda *a, **kw: planner)

    async def run():
        async with client(mode="background", target_app="FixtureSim") as (ws, s):
            s.cfg.early_start = "on"
            s.cfg.stt_early = "on"
            cmds = []

            async def drain_and_ack():
                while True:
                    msg = json.loads(await ws.recv())
                    if msg["type"] == "computer.commands":
                        for c in msg["data"]["cmds"]:
                            cmds.append(c["line"])
                            await send(
                                ws,
                                "computer.command.results",
                                results=[dict(cmd_id=c["cmd_id"], ok=True, at=1.0)],
                            )

            reader = asyncio.create_task(drain_and_ack())
            seq = 1
            for chunk in (voiced(500), quiet(300)):
                for i in range(0, len(chunk), 960):
                    await ws.send(HEADER.pack(2, 0, seq) + chunk[i : i + 960])
                    seq += 1

            for _ in range(80):
                if s._spec_state is not None and s._spec_state.held_lines:
                    break
                await asyncio.sleep(0.01)
            assert cmds == ["press shift+f10"], cmds

            for chunk in (voiced(300), quiet(200)):
                for i in range(0, len(chunk), 960):
                    await ws.send(HEADER.pack(2, 0, seq) + chunk[i : i + 960])
                    seq += 1
            await send(ws, "input.audio.end")

            for _ in range(80):
                if "press escape" in cmds:
                    break
                await asyncio.sleep(0.01)

            assert "press escape" in cmds, cmds
            assert not any("NEVER TYPE THIS" in c for c in cmds), cmds
            reader.cancel()

    asyncio.run(run())


@pytest.mark.parametrize("stt_mode,start_mode", [("off", "on"), ("on", "off"), ("auto", "auto")])
def test_session_disabled_never_plans_or_dispatches(monkeypatch, stt_mode, start_mode):
    stt = CountingSTT(text="Scroll down")
    monkeypatch.setattr("freefall.server.session.make_stt", lambda *a, **kw: stt)

    async def run():
        async with client(mode="background", target_app="FixtureSim") as (_, s):
            s.cfg.early_start, s.cfg.stt_early = start_mode, stt_mode
            s.audio.extend(voiced(800) + quiet(400))
            s.feed_early(s.audio)
            await asyncio.sleep(0.02)
            assert s._spec_state is None and s._spec_task is None
            if stt_mode == "off":
                assert not stt.calls

    asyncio.run(run())


@pytest.mark.parametrize("delayed", [False, True])
def test_extended_request_discards_partial_stream_even_if_it_arrives_late(monkeypatch, delayed):
    stt = CountingSTT(text="Click the search field")
    planner = FakeProvider("scripted", [
        'type "stale"\npress enter\ndone "partial"\n',
        'done "fresh"\n',
    ], first_token_s=0.25 if delayed else 0)
    monkeypatch.setattr("freefall.server.session.make_stt", lambda *a, **kw: stt)
    monkeypatch.setattr("freefall.server.session.get_provider", lambda *a, **kw: planner)

    async def run():
        async with client(mode="background", target_app="FixtureSim") as (ws, s):
            s.cfg.early_start = s.cfg.stt_early = "on"
            await ws.send(HEADER.pack(2, 0, 1) + voiced(500) + quiet(300))
            async with asyncio.timeout(4):
                while not planner.calls or (not delayed and not s._spec_state.held_lines):
                    await asyncio.sleep(0.01)
                stt.text = "Click the search field and tell me what it contains"
                await ws.send(HEADER.pack(2, 0, 2) + voiced(500))
                await send(ws, "input.audio.end")
                while True:
                    msg = json.loads(await ws.recv())
                    if msg["type"] == "computer.commands":
                        for cmd in msg["data"]["cmds"]:
                            assert cmd["line"] == 'done "fresh"'
                            await send(ws, "computer.command.results",
                                       results=[dict(cmd_id=cmd["cmd_id"], ok=True, at=1.0)])
                    if msg["type"] == "task.updated" and msg["data"]["state"] == "done":
                        assert msg["data"]["title"] == stt.text
                        break
            assert len(planner.calls) == 2

    asyncio.run(run())

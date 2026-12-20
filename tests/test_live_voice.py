"""Echo voice: speech while working holds the next action, then what the
user meant (live/voice.py, the main model) decides the move."""

import asyncio

from freefall.live import voice
from freefall.live.local import LocalLiveBackend


class Host:
    def __init__(self, confirm=None):
        self.calls = []
        self.confirm = confirm

    def hold(self, on):
        self.calls.append(("hold", on))

    def steer(self, text):
        self.calls.append(("steer", text))

    def stop_task(self):
        self.calls.append(("stop",))

    def open_confirm(self):
        return self.confirm

    def voice_confirm(self, approved):
        self.calls.append(("confirm", approved))
        self.confirm = None
        return True

    def recent_steps(self):
        return 'click @"File"'


def run(heard, move, busy=True, confirm=None, question=""):
    seen = {}

    async def interpreter(text, state, confirm_open, question_open):
        seen.update(text=text, state=state, confirm_open=confirm_open, question_open=question_open)
        return move

    async def go():
        async def stt(pcm, rate):
            return heard

        b = LocalLiveBackend(stt=stt, interpreter=interpreter)
        b.host = Host(confirm)
        b._busy, b._goal, b._question = busy, "export the video", question
        await b._heard(b"x", 16000)
        events = []
        while not b._q.empty():
            events.append(b._q.get_nowait())
        return b, events

    b, events = asyncio.run(go())
    return b, events, seen


def kinds(events):
    return [e.kind for e in events]


def test_idle_speech_is_a_new_request_without_asking_the_model():
    b, events, seen = run("open spotify", {"do": "continue"}, busy=False)
    assert not seen and "transcript_in" in kinds(events)
    assert events[-1].kind == "tool_call" and events[-1].args["goal"] == "open spotify"


def test_noise_while_working_lets_go_of_the_hold_and_goes_on():
    b, events, seen = run("hey can you pass me that", {"do": "continue", "say": ""})
    assert seen["text"] == "hey can you pass me that" and "export the video" in seen["state"]
    assert b.host.calls == [("hold", False)]
    assert "tool_call" not in kinds(events) and "transcript_out" not in kinds(events)


def test_redirect_starts_the_new_goal():
    b, events, _ = run("no wait, instead open spotify", {"do": "new", "goal": "open Spotify", "add": "", "say": ""})
    assert events[-1].kind == "tool_call" and events[-1].args["goal"] == "open Spotify"
    assert ("activity" in kinds(events)) and b._busy
    # the old task is cancelled before the hold is let go
    assert b.host.calls.index(("stop",)) < b.host.calls.index(("hold", False))


def test_stop_cancels_and_says_so():
    b, events, _ = run("hold on stop", {"do": "stop", "goal": "", "add": "", "say": ""})
    assert ("stop",) in b.host.calls and not b._busy
    assert any(e.kind == "transcript_out" and "stopped" in e.text.lower() for e in events)


def test_yes_but_approves_and_adds_the_condition():
    b, events, seen = run(
        "yes but save it in downloads",
        {"do": "approve", "goal": "", "add": "save it in Downloads", "say": ""},
        confirm=("c1", "press enter (Save)"),
    )
    assert seen["confirm_open"] and "Open confirmation" in seen["state"]
    assert ("confirm", True) in b.host.calls and ("steer", "save it in Downloads") in b.host.calls


def test_a_short_no_reaches_the_model_while_a_confirmation_is_open():
    b, events, seen = run("no", {"do": "deny", "goal": "", "add": "", "say": ""}, confirm=("c1", "delete"))
    assert seen and ("confirm", False) in b.host.calls


def test_answer_to_echos_question_continues_the_request():
    b, events, seen = run(
        "the one called final",
        {"do": "answer", "goal": "export the video called final", "add": "", "say": ""},
        busy=False,
        question="Which video?",
    )
    assert seen["question_open"] and events[-1].args["goal"] == "export the video called final"
    assert b._question == ""


def test_a_progress_question_is_answered_and_the_task_goes_on():
    b, events, _ = run("how is it going", {"do": "reply", "goal": "", "add": "", "say": "Almost done, exporting now."})
    assert ("stop",) not in b.host.calls and b._busy
    assert any(e.kind == "transcript_out" and e.text.startswith("Almost") for e in events)


def test_parse_guards_moves_that_do_not_fit():
    assert voice.parse('{"do": "approve"}', confirm_open=False, question_open=False)["do"] == "continue"
    assert voice.parse('{"do": "approve", "add": "in Downloads"}', False, False)["do"] == "add"
    assert voice.parse('{"do": "new"}', False, False)["do"] == "continue"
    assert voice.parse("garbage", False, False)["do"] == "continue"
    assert voice.parse('ok {"do": "deny"} done', True, False)["do"] == "deny"


def test_planner_ask_ends_the_batch_with_a_question():
    from freefall.live import owl_plan

    lines, end, said = owl_plan.parse('click @"File"\nask "Which folder should I save it in?"')
    assert lines == ['click @"File"'] and end == "ask" and said == "Which folder should I save it in?"


def test_typed_text_while_working_is_understood_not_restarted():
    async def go():
        seen = []

        async def interpreter(text, state, confirm_open, question_open):
            seen.append(text)
            return {"do": "add", "goal": "", "add": "in Downloads", "say": ""}

        b = LocalLiveBackend(interpreter=interpreter)
        b.host = Host()
        assert not b.listening()
        b._busy = True
        assert b.listening()
        await b.understand("put it in downloads")
        return b, seen

    b, seen = asyncio.run(go())
    assert seen == ["put it in downloads"] and ("steer", "in Downloads") in b.host.calls


def test_a_page_button_beats_the_browsers_own_button_of_the_same_name():
    from freefall.live.resolve import match_ax

    cands = [
        {"role": "button", "title": "Sign in", "x": 1100, "y": 50, "w": 60, "h": 30},  # Edge toolbar
        {"role": "document", "title": "Echo Test Login", "x": 0, "y": 100, "w": 1280, "h": 600},
        {"role": "button", "title": "Sign in", "x": 80, "y": 300, "w": 70, "h": 30},  # the page
    ]
    c, _ = match_ax("Sign in", cands)
    assert c["y"] == 300


def test_an_exact_name_beats_a_longer_toolbar_name():
    from freefall.live.resolve import match_ax

    cands = [
        {"role": "button", "title": "Manage your passwords", "x": 2035, "y": 128, "w": 24, "h": 24},
        {"role": "button", "title": "Sign in, Personal Profile", "x": 2208, "y": 124, "w": 112, "h": 32},
        {"role": "field", "title": "Password", "x": 658, "y": 347, "w": 178, "h": 22},
        {"role": "button", "title": "Sign in", "x": 574, "y": 387, "w": 57, "h": 22},
    ]
    assert match_ax("Password", cands)[0]["x"] == 658
    assert match_ax("Sign in", cands)[0]["x"] == 574

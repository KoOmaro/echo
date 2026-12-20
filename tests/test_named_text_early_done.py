"""Echo: no early "done" before the text a task names has been typed.

A real run: "Create a new folder on my Desktop called Echo Test" opened the
Desktop folder, clicked twice, and an early step_done (p=0.89) ended it as
done; no folder existed."""

from types import SimpleNamespace

from freefall.brain.loop import Brain, named_text


def test_names_are_found_in_everyday_requests():
    assert named_text("Create a new folder on my Desktop called Echo Test") == "Echo Test"
    assert named_text('create a folder called "Q4 plans" in Documents') == "Q4 plans"
    assert named_text("type hello world and press enter") == "hello world"
    assert named_text("Open Calculator and work out 7*6") is None
    assert named_text("Search Amazon for a USB-C hub") is None


def _untyped(task, confirmed):
    return Brain._named_text_untyped(SimpleNamespace(task=task, confirmed=confirmed))


def test_early_done_waits_until_the_name_was_typed():
    task = "Create a new folder on my Desktop called Echo Test"
    assert _untyped(task, ['open "Desktop" (ok)', "click 518 181 (ok)"])
    assert not _untyped(task, ['open "Desktop" (ok)', "press ctrl+shift+n (ok)", 'type "Echo Test" (ok)'])


def test_tasks_without_a_name_are_unaffected():
    assert not _untyped("Show me the weather in Madrid", [])

"""Unit tests for early-start clause stability, reversibility gate, confirmation and rollback."""

import asyncio

import pytest

from freefall.commands import parse_line
from freefall.early_start import (
    ClauseTracker,
    SpeculativeState,
    classify_command,
    classify_line,
    extract_instant_reversible,
    final_confirms_partial,
    is_complete_clause,
    remaining_after_clause,
    split_reversible_prefix,
)


# ------------------------------------------------------------- clause stability


@pytest.mark.parametrize(
    "text",
    [
        "Open Notepad",
        "open Chrome please",
        "Scroll down",
        "Click the search field",
        "Open the File menu",
        "Type Jev into the search field",
        "Go to YouTube",
        "back",
        "reload",
        "Abre la configuración",
    ],
)
def test_complete_clauses_are_accepted(text):
    assert is_complete_clause(text), text


@pytest.mark.parametrize(
    "text",
    [
        "",
        "um",
        "uh",
        "stop",
        "cancel",
        "never mind",
        "open",
        "open the",
        "click on the",
        "go to",
        "type",
        "search for",
        "open notepad and",
        "click the search field and then",
        "open my notes app is what",
        "[BLANK_AUDIO]",
    ],
)
def test_incomplete_or_stop_clauses_are_rejected(text):
    assert not is_complete_clause(text), text


def test_clause_tracker_fires_on_punctuation_and_conjunction_and_suppresses_duplicates():
    t = ClauseTracker()
    assert t.feed("open the") is None
    assert t.feed("open notepad, and") == "open notepad"
    # Duplicate / prefix of already dispatched clause is suppressed
    assert t.feed("open notepad, and type") is None
    assert t.feed("open notepad, and type hello") is None

    gen = t.reset()
    assert gen == 1
    assert t.feed("click the search field then type") == "click the search field"
    assert t.feed("click the search field then type jev") is None


def test_clause_tracker_fires_on_pause_or_rolling_agreement_without_splitting_ui_nouns():
    t = ClauseTracker()
    # Rolling agreement waits when next word completes a UI noun ("search" -> "search button")
    assert t.feed("click the search") is None
    assert t.feed("click the search button") is None  # not yet repeated or paused
    assert t.feed("click the search button") == "click the search button"

    t.reset()
    assert t.feed("scroll down", paused=True) == "scroll down"
    assert t.feed("scroll down", paused=True) is None  # no duplicate

    t.reset()
    assert t.feed("stop", paused=True) is None
    assert t.saw_stop is True


def test_extract_instant_reversible_matches_harmless_leading_clauses_only():
    hit = extract_instant_reversible("Open Notepad and type hello world")
    assert hit is not None and hit[0].kind == "open" and hit[0].text == "Notepad"

    hit2 = extract_instant_reversible("Scroll down, then click the second result")
    assert hit2 is not None and hit2[0].kind == "scroll"

    # Irreversible instant commands never qualify for early execution
    assert extract_instant_reversible("type hello") is None
    assert extract_instant_reversible("press enter") is None
    assert extract_instant_reversible("press alt+f4") is None
    assert extract_instant_reversible("undo that") is None
    assert extract_instant_reversible("click here") is None


# ------------------------------------------------------------ reversibility gate


@pytest.mark.parametrize(
    "line,expect_menu",
    [
        ('open "Notepad"', False),
        ('open "Documents"', False),
        ("scroll 640 360 0 360", False),
        ("move 100 200", False),
        ("focus #1", False),
        ("press ctrl+f", False),
        ("press alt+left", False),
        ("press ctrl+tab", False),
        ("press escape", False),
        ("press shift+f10", True),
        ('click @"Search field"', False),
        ('click @"Address bar"', False),
        ('click @"File menu"', True),
        ('click @"File"', True),
        ('click @"Settings"', False),
        ("click 300 400 right", True),
    ],
)
def test_reversible_lines_allowed(line, expect_menu):
    s = classify_line(line)
    assert s.reversible is True, (line, s)
    assert s.opens_menu is expect_menu, (line, s)


@pytest.mark.parametrize(
    "line",
    [
        'type "hello world"',
        'type #1 "Jev"',
        "press enter",
        "press return",
        "press space",
        "press delete",
        "press backspace",
        "press alt+f4",
        "press ctrl+w",
        "press cmd+w",
        "press cmd+q",
        "press ctrl+s",
        "press ctrl+enter",
        "press alt+s",
        "press f2",
        "press ctrl+shift+n",
        "press ctrl+z",
        "press a",
        'open "https://en.wikipedia.org/wiki/Main_Page"',
        'open "custom:run"',
        'open "mailto:bob@example.com"',
        'click @"Send"',
        'click @"Send email"',
        'click @"Delete selected"',
        'click @"Buy now"',
        'click @"Place order"',
        'click @"Pay $19"',
        'click @"Submit"',
        'click @"Close"',
        'click @"Save"',
        'click @"Confirm"',
        'click @"Sign out"',
        'click @"Unknown Action"',
        "click 500 500",
        "drag 10 10 200 200",
        "hold mouse",
        'done "finished"',
        'say "hello"',
    ],
)
def test_irreversible_lines_held_until_final(line):
    s = classify_line(line)
    assert s.reversible is False, (line, s)


def test_element_metadata_classifies_ax_targets_and_blocks_dialogs():
    field = {"role": "AXTextField", "placeholder": "Search", "id": "search-field"}
    menu = {"role": "AXMenuBarItem", "title": "File"}
    search_btn = {"role": "AXButton", "title": "Search"}
    send_btn = {"role": "AXButton", "title": "Send"}
    dialog_btn = {"role": "AXButton", "title": "Search", "dialog": "Confirm deletion"}

    assert classify_line("press #1", element=field).reversible is True
    assert classify_line("click 100 100", element=field).reversible is True
    assert classify_line("click 100 100", element=menu).opens_menu is True
    assert classify_line("click 100 100", element=search_btn).reversible is False
    assert classify_line("click 100 100", element=send_btn).reversible is False
    assert classify_line("click 100 100", element=dialog_btn).reversible is False

    cmd = parse_line("click 700 144", width=1000, height=600)
    assert classify_command(cmd, targets=[send_btn]).reversible is False
    assert classify_command(cmd, targets=[field]).reversible is True


def test_split_reversible_prefix_never_reorders_past_irreversible_step():
    lines = ['click @"Search field"', 'type "Jev"', 'click @"Search"']
    prefix, tail = split_reversible_prefix(lines)
    assert prefix == ['click @"Search field"']
    assert tail == ['type "Jev"', 'click @"Search"']

    prefix2, tail2 = split_reversible_prefix(['open "Notepad"', 'click @"File"', 'click @"Save"'])
    assert prefix2 == ['open "Notepad"', 'click @"File"']
    assert tail2 == ['click @"Save"']


# ---------------------------------------------- final confirmation & rollback


@pytest.mark.parametrize(
    "partial,final,expected",
    [
        ("Open Notepad", "Open Notepad.", "exact"),
        ("Open Notepad", "Please open Notepad", "exact"),
        ("Open Notepad", "Open Notepad and type hello world", "extends"),
        ("open note pad", "open notepad and write hi", "extends"),
        ("Click the search field", "Click the search field, then type Jev.", "extends"),
        ("Open File menu", "Open File menu, actually no, open Spotify", "diverged"),
        ("Open Notepad", "Open Calculator", "diverged"),
        ("Open cat", "Open catalog", "diverged"),
        ("Open Notepad and type hello", "Open Notepad and type goodbye", "diverged"),
        ("Open File menu", "never mind", "cancelled"),
        ("Open Notepad", "stop", "cancelled"),
        ("Open File menu", "Cancel that.", "cancelled"),
    ],
)
def test_final_confirms_partial_outcomes(partial, final, expected):
    assert final_confirms_partial(partial, final) == expected


def test_remaining_after_clause():
    assert remaining_after_clause("Open Notepad", "Open Notepad and type hello world") == "type hello world"
    assert remaining_after_clause("Open Notepad", "Open Notepad") == ""


def test_speculative_state_waits_confirms_and_rolls_back_menus():
    async def run():
        st = SpeculativeState(clause="Open File menu")
        st.record_ran('click @"File menu"', classify_line('click @"File menu"'))
        st.record_held('click @"Save"')
        assert st.opened_menus == 1
        assert st.rollback_lines() == ["press escape"]

        waiter = asyncio.create_task(st.wait_final(timeout=2.0))
        await asyncio.sleep(0)
        assert not waiter.done()
        st.confirm("Open File menu and click Save", "extends")
        assert await waiter is True
        assert st.confirmed and not st.abandoned

        st2 = SpeculativeState(clause="Open File menu")
        st2.record_ran('open "Notepad"', classify_line('open "Notepad"'))
        assert st2.rollback_lines() == []
        st2.record_ran('click @"File"', classify_line('click @"File"'))
        st2.abandon("actually open Calculator", "diverged")
        assert await st2.wait_final(timeout=1.0) is False
        assert st2.abandoned and st2.rollback_lines() == ["press escape"]

    asyncio.run(run())


@pytest.mark.parametrize("final", ["type a b", "type A-B", "type a-b again", "type a-b but don't send"])
def test_changed_dictation_cannot_release_a_partial_plan(final):
    assert final_confirms_partial("type a-b", final) == "diverged"


def test_resolved_target_beats_optimistic_planner_description():
    for role, name in [
        ("AXButton", "Search"),
        ("AXButton", "Send"),
        ("AXLink", "Sign me up"),
        ("AXMenuItem", "Empty folder"),
        ("AXMenuItem", "Discard changes"),
        ("AXTextField", "Buy now"),
        ("", "Search field"),
    ]:
        command = parse_line("click 12 14")
        target = {"role": role, "title": name}
        assert not classify_command(command, targets=[target], target_text="File menu").reversible
    for line in ("click 12 14 x2", "click 12 14 middle", "double 12 14"):
        assert not classify_command(parse_line(line), targets=[{"role": "field"}]).reversible


def test_changed_amount_or_recipient_cannot_confirm_held_input():
    assert final_confirms_partial("send 1.50", "send 150") == "diverged"
    assert final_confirms_partial("send 1", "send 1.50") == "diverged"
    assert final_confirms_partial("send to Ann", "send to Ann Marie") == "diverged"
    assert final_confirms_partial("delete it", "delete it, stop") == "cancelled"

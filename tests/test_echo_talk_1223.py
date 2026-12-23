"""What was asked before reaches the planner, only for a request that points back at it."""
import pytest

from freefall.live import owl_plan
from freefall.live.agent import already_back, missing_path, refusal_hint
from freefall.live.local import _ACK
from freefall.live.talk import FRESH_S, Talk, points_back


@pytest.mark.parametrize("text", ["make it bigger", "Do the same for March", "Bigger.", "The blue one", "undo that", "what have we done so far?",
                                  "ahora ponlo en la otra carpeta", "bórralo", "No, the second", "and save that as a PDF too"])
def test_points_back(text):
    assert points_back(text)


@pytest.mark.parametrize("text", ["open the calculator please", "Search YouTube for piano music", "What is the capital of France",
                                  "Create a folder called Trip on my desktop"])
def test_stands_on_its_own(text):
    assert not points_back(text)
    t = Talk()
    t.note("write a poem about rain", "Here is the poem")
    assert t.before(text) == ""


def test_the_last_requests_are_told_with_how_they_ended():
    t = Talk()
    t.note("open Excel", "", now=0)
    t.note("make a table of my costs", "Saved as costs.xlsx in Documents.", ['ran 1 command(s) [python.run "..."], result: wrote costs.xlsx'], now=10)
    said = t.before("make it bigger", now=20)
    assert "make a table of my costs" in said and "costs.xlsx" in said and "open Excel" in said and "never do any of it again" in said
    assert t.before("make it bigger", now=20 + FRESH_S) == ""


def test_nothing_before_is_said_for_a_question_about_the_past():
    assert "not Echo's work" in Talk().before("so what have we done so far?")
    assert Talk().before("make it bigger") == ""


def test_the_same_request_opened_twice_is_not_its_own_past():
    t = Talk()
    t.note("make it bigger")
    assert t.before("make it bigger") == ""


def test_the_planner_gets_it_under_the_request():
    p = owl_plan.Planner("make it bigger", [])
    assert "Asked before" not in str(p.messages("", []))
    p.before = "Asked before this one: x"
    text = p.messages("", [])[1]["content"][1]["text"]
    assert text.index("Request:") < text.index("Asked before") < text.index("Done so far")


@pytest.mark.parametrize("text,ack", [("Yeah.", True), ("Oh, okay", True), ("ok open Word", False), ("continue", False), ("no", False)])
def test_a_mere_yeah_is_no_new_request(text, ack):
    assert bool(_ACK.match(text)) is ack


@pytest.mark.parametrize("line,title,there", [
    ('click @"Back to the board"', "Team board", True), ('click @"← Back to Inbox"', "Inbox - Post", True), ('click @"Volver a la lista de clientes"', "Clientes", True),
    ('click @"Back to Inbox"', "Bill for December - Post", False), ('click @"Back"', "Back", False), ('click @"Save"', "Save", False),
    ('click @"Back to store"', "Checkout - Acme Store", False), ('click @"Back to orders"', "Cancel order 12 - My orders", False)])
def test_back_when_already_there(line, title, there):
    assert already_back(line, title) is there


def test_a_wrong_file_name_gets_the_names_that_are_there(tmp_path, monkeypatch):
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    d = tmp_path / "Trip"
    d.mkdir()
    for n in ("scan_003.txt", "scan_004.txt", "photo.png"):
        (d / n).write_text("x")
    err = f'open "{d}\\scan_003.pdf" (error: open_not_found)'.replace("\\", "\\\\")
    said = missing_path(err)
    assert "scan_003.txt" in said and "photo.png" not in said and "No app by that name" not in refusal_hint(err)
    assert "could not be opened in Paint" in missing_path(f'open "{d}\\photo.png in Paint" (error: open_not_found)')
    assert "No app by that name" in refusal_hint('open "Excel" (error: open_not_found)')


def test_old_steps_keep_their_end():
    p = owl_plan.Planner("x", [])
    p.history = ["file.list C:/demo/v105/Trip with a very long line " + "y" * 200 + " -> 14 files in Trip Stuff"] + ["a"] * 8
    assert "14 files in Trip Stuff" in p.messages("", [])[1]["content"][1]["text"]

"""Echo: F2 in File Explorer may only rename an item the request names
(2026-12-17: a missed click left the user's Adobe folder selected and a test renamed it)."""

import asyncio
from types import SimpleNamespace

from freefall.live.agent import LiveAgent


def problem(front: str, focus_name: str | None, goal: str, selected=None):
    import freefall.live.agent as A
    A.explorer_selection = lambda: selected
    agent = LiveAgent.__new__(LiveAgent)
    focus = {"role": "ListItem", "name": focus_name} if focus_name is not None else None
    state = {"front_program": front}
    if focus is not None:
        state["ax_focus"] = focus
    agent.s = SimpleNamespace(state=state)
    agent._goal_text = goal
    return asyncio.run(agent._f2_target_problem())


GOAL = "In my Documents folder, rename the file Echo Rename Test.txt to Echo Renamed.txt"


def test_the_named_file_may_be_renamed():
    assert problem("explorer.exe", "Echo Rename Test.txt", GOAL) is None
    assert problem("explorer.exe", "Echo Rename Test", GOAL) is None  # extensions hidden


def test_another_selected_folder_is_not_renamed():
    why = problem("explorer.exe", "Adobe", GOAL)
    assert why and "Adobe" in why


def test_nothing_selected_is_not_renamed():
    assert problem("explorer.exe", "", GOAL)
    assert problem("explorer.exe", None, GOAL)


def test_other_apps_keep_their_f2():
    assert problem("Code.exe", "main.py", "rename the variable x to y") is None


def test_explorer_selection_wins_over_focus_report():
    # Explorer says the Adobe folder is selected, even if the focus report is empty
    assert "Adobe" in problem("explorer.exe", None, GOAL, selected=["Adobe"])
    assert problem("explorer.exe", None, GOAL, selected=["Echo Rename Test.txt"]) is None
    assert problem("explorer.exe", None, GOAL, selected=[]) is not None


def test_return_in_a_windows_search_box_does_not_ask():
    from freefall.safety.gate import return_may_send
    assert not return_may_send({"role": "combobox", "title": "Search"})
    assert not return_may_send({"role": "field", "title": "Search YouTube"})
    assert return_may_send({"role": "field", "title": "Message"})
    assert return_may_send({"role": "document", "title": "Search notes"})


def test_explorer_rename_and_address_fields_commit_on_return():
    from freefall.safety.gate import return_may_send
    assert not return_may_send({"role": "field", "title": "Echo Trip"}, "win:explorer")
    assert not return_may_send({"role": "field", "title": "Address Bar"}, "win:explorer")
    assert return_may_send({"role": "field", "title": "Message"}, "win:msedge")
    assert return_may_send({"role": "field", "title": "Echo Trip"})


def test_vscode_editor_return_is_a_new_line_but_its_chat_still_asks():
    from freefall.safety.gate import return_may_send
    ed = {"role": "field", "title": "The editor is not accessible at this time. To enable screen reader optimized mode, use Shift+Alt+F1"}
    assert not return_may_send(ed, "win:code")
    assert return_may_send({"role": "field", "title": "Ask Copilot"}, "win:code")


def test_save_dialog_file_name_commits_on_return():
    from freefall.safety.gate import return_may_send
    assert not return_may_send({"role": "combobox", "title": "File name:"}, "win:code")
    assert not return_may_send({"role": "field", "title": "File name:"})

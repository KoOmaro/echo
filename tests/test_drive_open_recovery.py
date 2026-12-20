"""Echo: a failed `open` posts nothing, so Drive mode recovers from it too."""

from freefall.server.dispatch import recoverable


def test_open_not_found_recovers_in_drive():
    assert recoverable("open_not_found", "drive")
    assert recoverable("open_not_found", "background")


def test_other_drive_refusals_still_stop():
    assert recoverable("off_target_window: another window came to the front", "drive") is None
    assert recoverable("no_target_app", "drive") is None
    assert recoverable(None, "drive") is None

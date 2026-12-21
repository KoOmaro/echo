"""Echo: Return in a one-line Windows box only asks when it can send."""

from freefall.safety.gate import return_may_send


def test_flight_search_boxes_do_not_ask():
    for name in ("Where to?", "To", "From", "Departure date", "Check-in", "City"):
        assert not return_may_send({"role": "combobox", "title": name})
        assert not return_may_send({"role": "field", "title": name})


def test_message_password_and_payment_boxes_still_ask():
    for name in ("Type a message", "Ask Copilot", "Name", "Add a comment", "Password", "Card number", "Email"):
        assert return_may_send({"role": "field", "title": name})


def test_text_areas_still_ask():
    assert return_may_send({"role": "document", "title": "Notes"})


def test_mac_text_fields_unchanged():
    assert return_may_send({"role": "AXTextField", "title": "Search"})

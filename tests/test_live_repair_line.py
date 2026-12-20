"""Echo: Live's near-miss command lines are repaired, not refused (from real traces)."""

from freefall.live.agent import LIVE_PROMPT, repair_line


def test_bare_quoted_targets_get_their_at():
    assert repair_line('click "Microsoft Edge"') == 'click @"Microsoft Edge"'
    assert repair_line('double "file.txt"') == 'double @"file.txt"'
    assert repair_line('scroll "page" 0 5') == 'scroll @"page" 0 5'


def test_refs_and_unclosed_quotes():
    assert repair_line('click "@t1"') == "click @t1"
    assert repair_line('click @"t1"') == "click @t1"
    assert repair_line('click @"address bar') == 'click @"address bar"'


def test_good_lines_are_untouched():
    for line in ('click @"Search"', 'type "hello"', "press enter", "click 200 10", 'open "Edge"', "click @t2"):
        assert repair_line(line) == line


def test_the_prompt_sends_websites_to_open():
    assert "youtube.com/results?search_query" in LIVE_PROMPT

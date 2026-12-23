"""What a request is about: the words few apps use decide, not those one map happens to use once (2026-12-22)."""

from freefall.live import uimap_text as T


def _map(*facts, recipes=()):
    return {"app": "x", "title": "X", "screens": {}, "links": [], "programs": {},
            "facts": [{"text": f, "status": "unverified"} for f in facts],
            "recipes": [{"goal": g, "status": "unverified", "steps": [{"do": "Do it", "check": "it is done"}]} for g in recipes]}


def _said(m, request):
    return T.log_entry(m, request, allow_unverified=True)


def test_the_rare_word_wins_even_when_the_map_uses_it_often():
    subs = [f"Subtitle thing number {n} for the film." for n in ("a", "b", "c", "d")]
    got = _said(_map("Turning a sideways video changes the view.", *subs), "turn on subtitles")
    assert "Subtitle thing" in got and "sideways" not in got


def test_an_everyday_word_alone_brings_nothing():
    assert _said(_map("Turning a sideways video changes the view."), "turn it on") == ""


def test_a_request_in_everyday_words_is_found_when_most_of_it_fits():
    m = _map("Page numbers: Insert, Page Number, then the place.", "Add a comment in the margin.")
    assert "Page Number, then" in _said(m, "add page numbers")


def test_one_rare_word_is_enough_for_a_recipe_that_is_about_it():
    m = _map(recipes=("Make a poster or thumbnail", "Swap the sky in a photo"))
    assert "How to make a poster or thumbnail" in _said(m, "make a thumbnail for my video")
    assert _said(m, "make it louder") == ""


def test_the_word_table_ships():
    assert T._SHARE["show"] > 0.8 and "subtitl" not in T._SHARE


def test_every_common_browser_gets_the_map_of_the_page_it_shows(tmp_path):
    import json

    from freefall.live import uimap

    (tmp_path / "gmail.json").write_text(json.dumps({"format": 1, "app": "gmail", "site": ["mail.google.com"], "facts": []}), encoding="utf-8")
    bar = [uimap.Seen("field", "address and search bar", value="mail.google.com/mail/u/0")]
    maps = uimap.MapLibrary(tmp_path)
    said = {b: maps.front(b, bar) for b in ("chrome.exe", "msedge.exe", "firefox.exe", "brave.exe", "vivaldi.exe", "opera.exe")}
    assert set(said.values()) == {("gmail", "mail.google.com/mail/u/0")}, said

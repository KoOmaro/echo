"""Expand the tiny GBNF subset used here into Python regex for offline tests."""

import asyncio
import json
import re

import httpx
from PIL import Image

from freefall.live import grammars, owl, swoop


def expand(grammar):
    rules = dict(line.split(" ::= ") for line in grammar.splitlines())

    def rule(name):
        def replace(m):
            token = m[0]
            if token.startswith('"'):
                return re.escape(token[1:-1])
            if token.isalpha():
                return "(?:" + rule(token) + ")"
            return token.strip()

        return re.sub(r'"[^"]*"|\[[^\]]+\]|[a-z]+| +', replace, rules[name])

    return re.compile(rule("root"))


def test_grounding_and_verification():
    point = expand(grammars.GROUND)
    assert all(point.fullmatch(s) for s in ("000 999", "501 023", "none"))
    assert not any(point.fullmatch(s) for s in ("1 2", "000  123", "click 100 200", "100 1000", "999 999\n"))
    assert owl.parse("000 999") == (0.0005, 0.9995)
    check = expand(grammars.CHECK)
    assert check.fullmatch("yes") and check.fullmatch("no")
    assert not any(check.fullmatch(s) for s in ("Yes", "no.", "yes\nno", ""))


def test_one_action():
    valid = ["click: Save button | 123 000", "double click: item | 123 999",
             "right click: A | 123 321", "move mouse: here | 000 100",
             "drag: handle | 000 010 to 999 888", "type: Hola!", "key: ctrl+s",
             "scroll: up", "scroll: down", "done", "type: " + "x" * 200]
    invalid = ["click: x", "type: ", "type: x|y", "key: a\rb", "scroll: left", "done.",
               "type: a\nkey: enter", "drag: x | 123 456", "click: a | 1 2",
               "key: \t", "type: " + "x" * 201, "wait", "click: A | B | 010 090"]
    for pattern in (expand(grammars.NEXT), grammars.ACTION):
        for value in valid + invalid:
            assert bool(pattern.fullmatch(value)) == (value in valid), value


def test_both_point_endpoints_accept_bare_bins_or_none():
    async def run():
        for answer, expected in (("100 999", (0.1005, 0.9995)), ("none", None)):
            def handle(req):
                assert json.loads(req.content)["grammar"] == grammars.GROUND
                if req.url.path.endswith("/completion"):
                    return httpx.Response(200, json={"content": answer})
                return httpx.Response(200, json={"choices": [{"message": {"content": answer}}]})

            img = Image.new("RGB", (256, 256))
            async with httpx.AsyncClient(base_url="http://local", transport=httpx.MockTransport(handle)) as client:
                assert await swoop.swoop_look(client, "<m>", img, "Save", 64) == expected
                assert await owl.ask(client, img, "Save") == expected

    asyncio.run(run())

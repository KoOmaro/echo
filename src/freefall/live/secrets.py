"""Echo: passwords the user gives, kept on this PC.

The user may say or type "log into X, the password is hunter2". The value is
taken out of the request before anything sees it (transcripts, run logs, the
cloud planner, the decider, saved recipes, training data): the request then
reads `the password is {{password}}`, the planner writes
`type "{{password}}"`, and only the line sent to the client, right before
typing, carries the real value. Values live in this process's memory only.
"""

from __future__ import annotations

import re

STORE: dict[str, str] = {}
GIVEN_T = 0.0  # time.monotonic() when the user last gave a value

PLACEHOLDER = re.compile(r"\{\{(password|pin|code|username)\}\}")

# "password is X", "password: X", "the pin is X", "contraseña es X", "la clave es X".
# A quoted value may hold spaces; otherwise the value ends at whitespace.
_GIVE = re.compile(
    r"""(?P<lead>\b(?P<kind>password|passcode|passwd|pass|pin|code|contraseña|contrasena|clave|código|codigo)\b
        \s*(?:is|es|=|:|-)?\s*(?:is\s+)?)
        (?P<val>"[^"]+"|'[^']+'|“[^”]+”|[^\s"'“”]+)""",
    re.I | re.X,
)
_KIND = {"passcode": "password", "passwd": "password", "pass": "password", "contraseña": "password",
         "contrasena": "password", "clave": "password", "código": "code", "codigo": "code"}
_TRAIL = ".,;"


def contains_assignment(text: str) -> bool:
    """Defer possible credential assignments until a final transcript."""
    return bool(_GIVE.search(text))


def capture(text: str) -> str:
    """Store any password in `text` and return the text with its placeholder.
    A word after "password" counts only when "is", ":" or "=" (or "es") sits
    between them, so "open the password manager" is left alone."""

    def take(m: re.Match) -> str:
        sep = m.group("lead")[len(m.group("kind")):]
        if not re.search(r"\b(is|es)\b|[:=]", sep, re.I):
            return m.group(0)
        val = m.group("val")
        if val[0] in "\"'“":
            val = val[1:-1]
        elif val[-1] in _TRAIL and len(val) > 1 and m.end() == len(text):
            val = val[:-1]  # "...the password is abc." ends a sentence; quote a value that ends in . , ;
        if PLACEHOLDER.fullmatch(val):
            return m.group(0)
        kind = _KIND.get(m.group("kind").lower(), m.group("kind").lower())
        STORE[kind] = val
        global GIVEN_T
        import time

        GIVEN_T = time.monotonic()
        return f"{m.group('lead')}{{{{{kind}}}}}"

    return _GIVE.sub(take, text)


def fill(line: str) -> tuple[str, str | None]:
    """The line with stored values in place of placeholders, quoted for
    Freefall's parser; (line, error) when a placeholder has no value."""
    missing = [m.group(1) for m in PLACEHOLDER.finditer(line) if m.group(1) not in STORE]
    if missing:
        return line, f"no {missing[0]} given yet: ask the user for it"

    def put(m: re.Match) -> str:
        v = STORE[m.group(1)]
        return v.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n").replace("\t", "\\t")

    return PLACEHOLDER.sub(put, line), None


def redact(text: str) -> str:
    """Any stored value that shows up in `text` (an echo of a field, a
    screen read) is replaced by its placeholder."""
    for k, v in STORE.items():
        if len(v) >= 3:
            text = text.replace(v, f"{{{{{k}}}}}")
    return text

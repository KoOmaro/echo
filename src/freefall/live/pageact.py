"""Echo: `select "words"`, `scroll to @"item"`, a click on an item further down, a scroll over a spot that does not
scroll, and `x3` after a key or a click.

What people do in any app and Echo could not: mark exactly these words (to make them bold, copy or replace them), reach
an item that is on the page but not in view, press the same key or button a number of times. Before this a click on a
name below the fold went to the click model, which points at something on the screen in any case, and `press down 3`
pressed once and said ok (2026-12-22). The work in the window is done by pageact.ps1, through UI Automation."""

from __future__ import annotations

import asyncio
import base64
import os
import re
import sys
import time
from dataclasses import dataclass
from io import BytesIO

from PIL import Image, ImageChops

from ..commands import normalize_key, parse_combo
from ..decide.local import risky

TIMES_MAX = 20
SELECT = re.compile(r"\s*select\b", re.I)
SCROLL_TO = re.compile(r"""\s*scroll\s+(?:down\s+|up\s+)?to\s+@?["'\u201c](.+?)["'\u201d]\s*$""", re.I)
_QUOTED = r'"((?:[^"\\]|\\.)*)"'
_SELECT = re.compile(rf"\s*select\s+@?{_QUOTED}(?:\s+(?:to|until|through|\.\.\.?|-)\s+@?{_QUOTED})?(?:\s+(\d{{1,2}}))?\s*$", re.I)
_ROLE = re.compile(r"\s+(?:button|link|tab|field|box|checkbox|check box|option|item|row|entry|icon|text|heading|menu item)$", re.I)

# ------------------------------------------------------------------ the same key or click several times

_COUNT = r"(?:[x×*]\s*(\d{1,2})|(\d{1,2})\s*(?:x|times)?)"
_PRESS = re.compile(r"(\s*press)\s+(\S.*)$", re.I)
_CLICK = re.compile(rf'(\s*click\s+@"[^"]+")\s+{_COUNT}\s*$', re.I)


class Again(str):
    """The second and later of `x3`: asked for, so parse() does not drop it as a line written twice."""


def spelled_out(line: str) -> list[str]:
    """`press down x3` and `click @"Next month" x3` as three lines, `press tab tab enter` as its keys: each goes through
    the same checks as any other. A button that sends, pays or deletes is clicked once, whatever the number says."""
    if m := _CLICK.match(line):
        n = int(m[2] or m[3])
        return [m[1]] + [Again(m[1])] * (0 if risky(m[1].split('@"', 1)[1][:-1]) else min(max(n, 1), TIMES_MAX) - 1)
    m = _PRESS.match(line)
    if not m or len(m[2].split()) == 1 and not re.search(r"\w[*×]\d", m[2]):
        return [line]
    keys = re.sub(r"\bpage (?=(?:up|down)\b)", "page", m[2].strip(), flags=re.I)
    keys = re.sub(r"\barrow (up|down|left|right)\b|\b(up|down|left|right) arrow\b", lambda k: k[1] or k[2], keys, flags=re.I)
    if keys != m[2].strip() and len(keys.split()) == 1:
        return [f"{m[1]} {keys}"]
    if c := re.fullmatch(rf"(\S+?)(?:\s+{_COUNT}|[*×](\d{{1,2}}))", keys, re.I):
        n = int(c[2] or c[3] or c[4])
        # "press 1 2" are two keys
        if n and (parse_combo(c[1]) if "+" in c[1] else normalize_key(c[1])) and not (c[1].isdigit() and c[3] and keys[-1].isdigit()):
            return [f"{m[1]} {c[1]}"] * min(n, TIMES_MAX)
    each = re.split(r"\s*,\s*|\s+(?:then\s+)?", keys)
    if 1 < len(each) <= TIMES_MAX and all((parse_combo(k) if "+" in k else normalize_key(k)) for k in each):
        return [f"{m[1]} {k}" for k in each]
    return [line]


def counted(lines: list[str]) -> list[str]:
    """The same line several times in a row as one, `press down x3`: how it is told in the history."""
    out: list[list] = []
    for ln in lines:
        if out and out[-1][0] == ln and re.match(r"\s*(?:press|click)\b", ln, re.I):
            out[-1][1] += 1
        else:
            out.append([ln, 1])
    return [ln if n == 1 else f"{ln} x{n}" for ln, n in out]


# ------------------------------------------------------------------ words

def _pattern(words: str) -> str:
    """These words in a page's text: any space, line break or picture between them, any kind of quote or dash."""
    out = []
    for w in words.replace("\ufffc", " ").split():
        w = re.escape(w)
        w = re.sub(r"['\u2018\u2019]", "['\u2018\u2019]", w)
        w = re.sub(r"[\"\u201c\u201d]", "[\"\u201c\u201d]", w)
        out.append(re.sub(r"\\-|[\u2013\u2014]", "[-\u2013\u2014]", w))
    return "[\\s\ufffc]+".join(out)


def wanted(line: str) -> tuple[str, int, str] | None:
    """(what to look for, which one of them, the words as told) of a select line."""
    from .files import _unescape

    m = _SELECT.match(line)
    if not m or not (first := _unescape(m[1]).strip()):
        return None
    last = _unescape(m[2] or "").strip()
    find = _pattern(first) + (r"[\s\S]*?" + _pattern(last) if last else "")
    return find, max(1, int(m[3] or 1)), first if not last else f"{first} ... {last}"


def on() -> bool:
    """ECHO_PAGE_ACT=0 turns off what is done through pageact.ps1 (the tests do)."""
    return sys.platform == "win32" and os.environ.get("ECHO_PAGE_ACT", "1") != "0"


def warm() -> None:
    """Start the page reader beside the first look of a task: 0.4 s that the first click below the fold would wait."""
    from . import pagetext

    if on():
        asyncio.get_running_loop().run_in_executor(None, pagetext._WORKER.warm)


async def _ask(job: dict, seconds: float) -> list[str] | None:
    from . import pagetext

    if not on():
        return None
    return await asyncio.to_thread(pagetext._WORKER.act, job, seconds)


async def select(a, line: str) -> tuple[str, str]:
    """(what was done, "") or ("", why not)."""
    if not (what := wanted(line)):
        return "", 'select needs the words in quotes: select "first words" to "last words"'
    find, nth, told = what
    told = told if len(told) <= 70 else f"{told[:40]} ... {told[-25:]}"
    await a.wait_voice()
    if a.steer_notes:
        return "", "the request changed"
    got = await _ask({"do": "select", "find": find, "nth": nth}, 6.0)
    if not got or got[0] != "ok":
        why = (got or ["no", ""])[1]
        return "", (f'"{told}" is not in the text of this page or document, letter for letter: use words that read shows' if why == "missing"
                    else "this window does not share its text: drag from the first word to the last one"
                    if why == "notext" else "the words could not be selected here: click the text and use the keyboard (ctrl+a, shift+end), or drag over it")
    text = base64.b64decode(got[2]).decode("utf-8", "replace").strip("\ufffc \r\n\t")
    if not re.fullmatch(find, text, re.I):
        return "", (f'the selection now holds "{" ".join(text.split())[:60]}" and not "{told}": drag over the words instead' if text
                    else "nothing is selected: the app did not take it. Drag over the words instead")
    a._uncertain_input = None
    more = f"; these words stand there {got[1]} times, this is number {nth}" if int(got[1]) > 1 else ""
    return f'select "{told}" -> selected, {len(text)} characters{more}', ""


# ------------------------------------------------------------------ items that are not in view

def _names(target: str) -> list[str]:
    t = " ".join(target.split()).strip("'\"")
    short = _ROLE.sub("", t)
    return [t] if short == t or len(short) < 3 else [t, short]


class Below:
    """Is this name further down? Asked only when Windows lists it nowhere on the screen. A program that was slow to
    answer twice is not asked again (the first time may be the start of the reader)."""

    SLOW_S, LIMIT_S = 0.7, 2.0

    def __init__(self):
        self.slow: dict[str, int] = {}

    async def show(self, target: str, app: str) -> str:
        """"shown" when it was brought into view, else why not ("here", "missing", "many 3", "")."""
        names = _names(target)
        if self.slow.get(app, 0) >= 2 or len(names[0]) < 2 or len(names[0]) > 200:
            return ""
        t0 = time.monotonic()
        got = await _ask({"do": "show", "names": names}, self.LIMIT_S)
        if time.monotonic() - t0 > self.SLOW_S and not (got and got[:2] == ["ok", "shown"]):
            self.slow[app] = self.slow.get(app, 0) + 1
        return " ".join(got[1:]) if got else ""


async def in_view(a, target: str, find):
    """The item once it has been scrolled to, or None: it is not further down, or it is not clear which one."""
    from .settle import wait_still

    below = a._below = getattr(a, "_below", None) or Below()
    if await below.show(target, a._app()) != "shown":
        return None
    await wait_still(a.s.ring, timeout=0.6)
    a.resolver.prefetched = None  # what was read before the page moved
    hit = await find(target, uia_only=True, wait_s=0.8)
    if isinstance(getattr(a, "trace", None), list):
        a.trace.append({"t": "scrolled to", "item": target[:60], "found": hit is not None})
    return hit


async def scroll_to(a, target: str) -> tuple[str, str]:
    """(what was done, "") or ("", why not)."""
    from .settle import wait_still

    await a.wait_voice()
    if a.steer_notes:
        return "", "the request changed"
    got = await _ask({"do": "show", "names": _names(target)}, 4.0)
    said = " ".join(got[1:]) if got else ""
    if said in ("shown", "here"):
        await wait_still(a.s.ring, timeout=0.6)
        return f'scroll to "{target[:60]}" -> ' + ("in view now" if said == "shown" else "it is in view already"), ""
    many = re.match(r"many (\d+)", said)
    return "", (f'{many[1]} things further down are called "{target[:60]}": scroll and look which one' if many
                else f'"{target[:60]}" is not further down under that name: read the page, or scroll and look')


async def box_notches(target: str) -> float:
    """The height of the list around this item in wheel notches; 0 when not known."""
    got = await _ask({"do": "notches", "names": _names(target)[:1]}, 0.6)
    try:
        return float(got[1]) if got and got[0] == "ok" else 0.0
    except (IndexError, ValueError):
        return 0.0


# ------------------------------------------------------------------ a scroll that moved nothing

AREAS_S = 1.5  # for the answer of the window; asked only after a scroll that moved nothing
AT_END, HARDLY = 3, 40  # pixels: so near the end is the end; a page that only moves this much is no list
_SCROLL = re.compile(r"\s*scroll\b(?!\s+@t\d)", re.I)


@dataclass(frozen=True)
class Area:
    """A part of the window that scrolls that way: its place in frame pixels, how far it can still go, how far in all."""

    x: int
    y: int
    w: int
    h: int
    page: bool
    left: int
    whole: int

    @property
    def middle(self) -> tuple[int, int]:
        return self.x + self.w // 2, self.y + self.h // 2

    def holds(self, at) -> bool:
        return self.x <= at[0] < self.x + self.w and self.y <= at[1] < self.y + self.h


def _window(frame) -> str:
    return str(frame.meta.get("window") or "") if frame is not None else ""


async def areas(a, frame, way: str) -> list[Area] | None:
    """Every part of the window in front that scrolls `way`. None: not known."""
    from . import sight

    screen, front = sight.display_of(frame, getattr(a.s, "displays", None) or {}), sight.stamp(frame)
    slow = a._areas_slow = getattr(a, "_areas_slow", None) or {}
    if screen is None or front is None or slow.get(a._app(), 0) >= 2:
        return None
    got = await _ask({"do": "areas", "way": way}, AREAS_S)
    if not got or got[0] != "ok":
        slow[a._app()] = slow.get(a._app(), 0) + (got is None and on())
        return None
    (l, t, r, b), size, out = front[2], (screen[2] - screen[0], screen[3] - screen[1]), []
    for said in got[1:]:  # places in ten-thousandths of the window: the reader may count other pixels than the frame does
        try:
            x0, y0, x1, y1, page, left, whole = (int(v) for v in said.split())
        except ValueError:
            continue
        x0, x1 = (min(max(l + v * (r - l) / 10000 - screen[0], 0), size[0]) for v in (x0, x1))
        y0, y1 = (min(max(t + v * (b - t) / 10000 - screen[1], 0), size[1]) for v in (y0, y1))
        if x1 - x0 >= 24 and y1 - y0 >= 24:
            out.append(Area(*sight.in_frame((x0, y0, x1, y1), size, frame), bool(page), left, whole))
    return out


def around(found: list[Area], at) -> Area | None:
    """The innermost part that scrolls at this spot."""
    return min((p for p in found if p.whole > HARDLY and p.holds(at)), key=lambda p: p.w * p.h, default=None)


def which(found: list[Area], at, worked=None) -> tuple[Area | None, str]:
    """(the part to scroll instead of the spot `at`, "") or (None, "end", "nothing" or "" for not known).
    A list that is at its end stays the one that was meant: no other one is moved for it."""
    this = around(found, at)
    if this and this.left <= AT_END:
        return None, "end"
    free = [p for p in found if p.left > AT_END]
    if not free:
        return None, "end" if found else "nothing"
    here = this is not None and all(abs(m - v) <= 8 for m, v in zip(this.middle, at))
    if this and not this.page:
        return (None, "") if here else (this, "")
    rest = sorted((p for p in free if p is not this), key=lambda p: (not (worked and p.holds(worked)), -p.w * p.h))
    rest += [this] if this and not here else []
    return (rest[0], "") if rest else (None, "")


def list_spot(cands, at, frame) -> tuple[int, int] | None:
    """The middle of a list, for a program that does not tell what scrolls (Chrome says nothing of a list inside a page,
    2026-12-23): where a name comes again and again, one under the other, as the buttons of its items do."""
    rows: dict = {}
    for c in cands or []:
        name = str(c.get("title") or c.get("label") or c.get("id") or "").strip().lower()
        x, y = c.get("x", 0) + c.get("w", 0) / 2, c.get("y", 0) + c.get("h", 0) / 2
        if name and c.get("w", 0) > 0 and c.get("h", 0) > 0 and 0 <= x < frame.width and 0 <= y < frame.height:
            rows.setdefault((name, round(x / 12)), {})[round(y)] = (int(x), int(y))
    best = max((list(v.values()) for v in rows.values() if len(v) > 1), key=len, default=None)
    if best is None:
        return None
    best.sort(key=lambda p: p[1])
    spot = best[len(best) // 2]
    return None if max(abs(spot[0] - at[0]), abs(spot[1] - at[1])) <= 8 else spot


def moved_inside(before, after, area: Area) -> bool:
    """Did what this part shows move? A small list is too few pixels for the whole screen's measure; a row that only lights
    up under the mouse is not enough."""
    if before is None or after is None or (before.width, before.height) != (after.width, after.height):
        return False
    box = (area.x, area.y, area.x + area.w, area.y + area.h)
    try:
        with Image.open(BytesIO(before.jpeg)) as a, Image.open(BytesIO(after.jpeg)) as b:
            diff = ImageChops.difference(a.convert("L").crop(box), b.convert("L").crop(box))
    except (OSError, ValueError, Image.DecompressionBombError):
        return False
    rows = diff.point(lambda v: 255 if v >= 40 else 0).resize((1, area.h), Image.Resampling.BOX).tobytes()
    return sum(v >= 2 for v in rows) >= 0.35 * area.h


def _side(area: Area, frame) -> str:
    x, y = area.middle[0] / frame.width, area.middle[1] / frame.height
    words = ("top" if y < 0.35 else "bottom" if y > 0.65 else ""), ("left" if x < 0.4 else "right" if x > 0.6 else "")
    return f"at the {' '.join(w for w in words if w)}" if any(words) else "in the middle"


def scrolled_here(a, resolved: str, frame) -> None:
    """A scroll that moved something: the first guess when the next one in this window does not."""
    if (at := re.match(r"\s*scroll\s+(\d+)\s+(\d+)\s", resolved)) and _window(frame):
        a._scrolled = (_window(frame), int(at[1]), int(at[2]))


def not_there_again(a, frame, at: tuple[int, int]) -> tuple[int, int]:
    """Where to scroll when nothing is named: not the spot that was just found to move nothing."""
    from .pending import foreground

    known = a._scroll_instead
    return known[3] if known and known[:3] == (_window(frame), foreground(a.s), at) else at


async def scroll_that_moves(a, line: str, resolved: str, before, effect: dict, status: str) -> tuple[str, dict | None]:
    """A scroll moved nothing. The part of the window that can go that way is scrolled instead, once; if there is none,
    `a._scroll_why` says so. (the line that counts, what it did). 2026-12-22: a list beside the middle of the window was
    scrolled at the wrong spot eight times, until the time was up."""
    from .agent import FRESH_FRAME_WAIT_S, pointer_effect
    from .pending import PendingLine, foreground
    from .resolve import Found

    a._scroll_why = ""
    m = re.match(r"\s*scroll\s+(\d+)\s+(\d+)\s+(-?\d+)\s+(-?\d+)\s*$", resolved)
    if not on() or not m or not _SCROLL.match(line) or line.strip() == resolved.strip():
        return resolved, effect  # a spot given by its numbers or its ref is meant to be that one
    x, y, dx, dy = (int(v) for v in m.groups())
    way = ("down" if dy > 0 else "up") if dy else ("right" if dx > 0 else "left")
    job, frame = a.job_id, a.s.ring.newest()
    found = await areas(a, frame, way)
    if job != a.job_id:
        return resolved, effect
    now = a.s.ring.newest()  # it may only have been slow, or a small list
    late = await asyncio.to_thread(pointer_effect, before, now, x, y, True)
    this = around(found or [], (x, y))
    if late and late["changed"] or this and await asyncio.to_thread(moved_inside, before, now, this):
        scrolled_here(a, resolved, now)
        return resolved, {**effect, "changed": True}
    worked = a._scrolled[1:] if a._scrolled and a._scrolled[0] == _window(now) else None
    part, why = which(found, (x, y), worked) if found is not None else (None, "")
    to = part.middle if part else None
    if part and worked and part.holds(worked) and max(abs(worked[0] - x), abs(worked[1] - y)) > 8:
        to = worked
    if to is None and not found and worked and max(abs(worked[0] - x), abs(worked[1] - y)) > 8:
        to = worked  # a program that does not tell what scrolls
    if to is None and not found and now is not None:
        to = list_spot(getattr(a.resolver, "last_cands", None), (x, y), now)
    if to is not None and _window(now) == _window(frame):
        again, front = f"scroll {to[0]} {to[1]} {dx} {dy}", foreground(a.s)
        hit = Found(*to, "page", "scroll", 0, source=now, job_id=job, foreground=front)
        try:
            out = await a.s.live_act(PendingLine(again, a, job, front, now, [(hit, *to)]))
        except TimeoutError:
            return again, None  # sent, and nobody knows
        said = str(out[-1]) if out else ""
        a.trace.append({"t": round(a.s.clock.now(), 3), "line": again, "after": "dead scroll", "status": said[-80:]})
        if not said.endswith("(ok)"):
            return resolved, effect
        did = await a._effect(now, again, FRESH_FRAME_WAIT_S)
        if did is None:
            return again, None
        if not did["changed"] and part and await asyncio.to_thread(moved_inside, now, a.s.ring.newest(), part):
            did = {**did, "changed": True}
        if did["changed"]:
            scrolled_here(a, again, now)
            a._scroll_instead = (_window(now), front, (x, y), to)
            where = _side(part or Area(*to, 1, 1, False, 0, 0), now)
            kept = {"status": status, "line": line.strip(), "page": "", "instead": f"nothing moved at that spot: scrolled the part {where} instead"}
            same = a._clicked and a._clicked[-1]["status"] == status and a._clicked[-1]["line"] == line.strip()
            a._clicked = (*(a._clicked[:-1] if same else a._clicked[-60:]), {**(a._clicked[-1] if same else {}), **kept})
            return again, did
        effect = did
    if why == "end":
        other = next((p for p in sorted(found, key=lambda p: -p.w * p.h) if p.left > AT_END and p is not this), None)
        a._scroll_why = (f"this list or page is already at the end, it goes no further {way}. Do not scroll it {way} again."
                         + (f" The part {_side(other, now)} can still scroll {way}: name an item in it." if other else ""))
    elif why == "nothing":  # many pages do not tell of a list inside them
        a._scroll_why = f'nothing moved at that spot. A list inside the page scrolls only when an item in it is named: scroll @"<an item in the list>" {way} 3.'
    return resolved, effect

"""Echo: small things without a name, found exactly: boxes in rows and columns, the squares of a board, colour swatches, a
row of icons under a post.

2026-12-22: of a grid of 28 nameless checkboxes the click model hit the first one again and again, at 2 s a try, and the
heart under a post became the share icon. Windows lists such a checkbox with its place, only without a name, and the list
for the planner left it out. What Windows does not list at all is seen in the picture: closed shapes of one size, side by
side at even distances. The planner is told in one line what is there and how to say it ("box row 2 column 3", "icon 3
under Id. Auctor."); the picture tells it which one it wants. A phrase that fits one group for certain is clicked exactly
there; everything else goes the way it always went."""

from __future__ import annotations

import asyncio
import re
import time
from dataclasses import dataclass, field
from io import BytesIO

import numpy as np
from PIL import Image

from .uimap import fold

EDGE = 14  # steps of 255 between two neighbours that are more than JPEG
SMALL, LARGE = 7, 96  # the side of a shape, in frame pixels
CUT = 148  # the client lists 150 things at most
Box = tuple[float, float, float, float]  # x, y, w, h


@dataclass
class Group:
    """Shapes in rows and columns. `cells[r][c]`: x, y, w, h in frame pixels."""

    cells: list[list[Box]]
    kind: str = "square"  # what the planner calls one of them: box, square, icon
    role: str = ""  # by Windows' list ("checkbox"); "" when only the picture shows them
    states: dict[tuple[int, int], str] = field(default_factory=dict)  # as Windows tells it
    elements: dict[tuple[int, int], dict] = field(default_factory=dict)
    closed: bool = True  # areas with an edge all around; False: marks on a plain ground
    missing: set[tuple[int, int]] = field(default_factory=set)  # places on the lattice where nothing is
    where: str = ""  # below, under, right of, left of
    anchor: dict | None = None
    about: str = ""  # what else that item says over those words: "Wong @dignissim"
    fills: dict[tuple[int, int], tuple[int, int, int]] = field(default_factory=dict)  # the one colour a cell is filled with

    @property
    def rows(self) -> int:
        return len(self.cells)

    @property
    def cols(self) -> int:
        return len(self.cells[0])

    @property
    def box(self) -> Box:
        a, b = self.cells[0][0], self.cells[-1][-1]
        return a[0], a[1], b[0] + b[2] - a[0], b[1] + b[3] - a[1]

    def at(self, r: int, c: int) -> tuple[int, int]:
        x, y, w, h = self.cells[r][c]
        return int(x + w / 2), int(y + h / 2)


# ------------------------------------------------------------------ the picture

def _components(mask: np.ndarray, corners: bool = False) -> np.ndarray:
    """x0, y0, x1, y1 (exclusive), area of each connected part of the mask."""
    h, w = mask.shape
    pad = np.zeros((h, w + 2), np.int8)
    pad[:, 1:-1] = mask
    d = np.diff(pad, axis=1).ravel()
    s, e = np.flatnonzero(d == 1), np.flatnonzero(d == -1)
    n, k = len(s), w + 1
    if not n:
        return np.zeros((0, 5), int)
    row, x0, x1 = s // k, s % k, e % k
    out = 1 if corners else 0
    # the runs of the next row that touch each run
    lo = np.searchsorted(e, s + k - out, "right")
    hi = np.maximum(np.searchsorted(s, e + k + out, "left"), lo)
    many = hi - lo
    a = np.repeat(np.arange(n), many)
    b = np.arange(len(a)) - np.repeat(np.cumsum(many) - many, many) + np.repeat(lo, many)
    ok = row[b] == row[a] + 1
    a, b = a[ok], b[ok]
    label = np.arange(n)
    while len(a):
        la, lb = label[a], label[b]
        differ = la != lb
        if not differ.any():
            break
        a, b, la, lb = a[differ], b[differ], la[differ], lb[differ]
        np.minimum.at(label, np.maximum(la, lb), np.minimum(la, lb))
        while True:  # to the root
            up = label[label]
            if (up == label).all():
                break
            label = up
    order = np.argsort(label, kind="stable")
    first = np.flatnonzero(np.r_[True, np.diff(label[order]) > 0])
    return np.stack([np.minimum.reduceat(x0[order], first), row[order][first], np.maximum.reduceat(x1[order], first),
                     np.maximum.reduceat(row[order], first) + 1, np.add.reduceat((x1 - x0)[order], first)], 1)


def shapes(rgb: np.ndarray, scale: float = 1.0) -> list[np.ndarray]:
    """[closed plain areas, marks on a plain ground], each x, y, w, h. `scale`: picture pixels for one frame pixel."""
    a = rgb
    h, w = a.shape[:2]
    edge = np.zeros((h, w), bool)
    dx = (np.maximum(a[:, 1:], a[:, :-1]) - np.minimum(a[:, 1:], a[:, :-1])).max(2) > EDGE
    dy = (np.maximum(a[1:], a[:-1]) - np.minimum(a[1:], a[:-1])).max(2) > EDGE
    edge[:, :-1] |= dx
    edge[:-1] |= dy
    plain = _components(~edge)
    lo, hi = SMALL * scale, LARGE * scale
    pw, ph = plain[:, 2] - plain[:, 0], plain[:, 3] - plain[:, 1]
    keep = (pw >= lo * 0.7) & (ph >= lo * 0.7) & (pw <= hi) & (ph <= hi) & (plain[:, 4] >= 0.45 * pw * ph)
    closed = plain[keep]
    # what stands on it: the edges of one mark hang together, and so do the letters of a word
    ink, g = edge.copy(), max(1, round(1.2 * scale))
    for i in range(1, g + 1):
        ink[:, i:] |= edge[:, :-i]
    marks = _components(ink, corners=True)
    marks[:, 2] -= g
    mw, mh = marks[:, 2] - marks[:, 0], marks[:, 3] - marks[:, 1]
    marks = marks[(np.maximum(mw, mh) >= lo) & (np.minimum(mw, mh) >= 0.4 * lo) & (mw <= hi) & (mh <= hi)]
    return [np.stack([p[:, 0], p[:, 1], p[:, 2] - p[:, 0], p[:, 3] - p[:, 1]], 1) / scale for p in (closed, marks)]



def _even(gaps: list[float], loose: float = 0.14) -> bool:
    """One distance, but for a tenth or a pixel and a half (a gap may be a double one where a shape is not seen)."""
    if not gaps:
        return True
    unit = float(np.median(gaps)) if len(gaps) < 3 else float(np.percentile(gaps, 30, method="nearest"))
    return all(abs(g / unit - round(g / unit)) * unit <= max(1.6, loose * unit) and 1 <= round(g / unit) <= 3 for g in gaps)


def _lines(v: np.ndarray, near: float) -> tuple[np.ndarray, list[float]]:
    """(which line each value is on, the place of each line)"""
    order = np.argsort(v)
    line = np.zeros(len(v), int)
    line[order] = np.cumsum(np.r_[0, np.diff(v[order]) > near])
    return line, [float(np.median(v[line == i])) for i in range(line.max() + 1)]


def _full(places: list[float]) -> list[float]:
    """The lines with those put in that nobody saw (a row in which every shape is different)."""
    gaps = np.diff(places)
    if not len(gaps):
        return places
    unit = float(np.percentile(gaps, 30, method="nearest"))
    out = [places[0]]
    for g, p in zip(gaps, places[1:]):
        k = max(1, round(g / unit))
        out += [out[-1] + g * i / k for i in range(1, k)] + [p]
    return out


def _lattice(b: np.ndarray, least: int) -> Group | None:
    """All of these shapes on one lattice, or None."""
    if len(b) < 4:
        return None
    w, h = float(np.median(b[:, 2])), float(np.median(b[:, 3]))
    r, ys = _lines(b[:, 1] + b[:, 3] / 2, 0.3 * h + 1)
    c, xs = _lines(b[:, 0] + b[:, 2] / 2, 0.3 * w + 1)
    if len(ys) < 2 or len(xs) < 2 or not _even(list(np.diff(ys))) or not _even(list(np.diff(xs))):
        return None
    ys, xs = _full(ys), _full(xs)
    n = len(ys) * len(xs)
    if len(b) < 0.55 * n or len(b) < min(least, n) or n > 1000:
        return None
    return Group([[(x - w / 2, y - h / 2, w, h) for x in xs] for y in ys])


def lattices(boxes: np.ndarray, *, reach: float = 2.3, least: int = 6) -> list[Group]:
    """Shapes of one size at even distances in at least two rows and two columns."""
    out: list[Group] = []
    left = np.asarray(boxes, float).reshape(-1, 4)
    left = left[(left[:, 2] < 3 * left[:, 3]) & (left[:, 3] < 3 * left[:, 2])]
    left = left[np.argsort(-left[:, 2] * left[:, 3], kind="stable")]
    used = np.zeros(len(left), bool)
    cx, cy = left[:, 0] + left[:, 2] / 2, left[:, 1] + left[:, 3] / 2

    def together(ids: np.ndarray, rx: float, ry: float) -> list[np.ndarray]:
        """The parts of `ids` that hang together: one beside or under another within that distance."""
        X, Y = np.abs(cx[ids][:, None] - cx[ids]), np.abs(cy[ids][:, None] - cy[ids])
        near = (Y <= 0.2 * h + 1) & (X <= rx) | (X <= 0.2 * w + 1) & (Y <= ry)
        parts, todo = [], np.ones(len(ids), bool)
        while todo.any():
            mine = np.zeros(len(ids), bool)
            mine[np.flatnonzero(todo)[0]] = True
            while (more := near[mine].any(0)).sum() > mine.sum():
                mine = more
            parts.append(ids[mine])
            todo &= ~mine
        return parts

    for seed in range(len(left)):
        if used[seed]:
            continue
        w, h = left[seed, 2:]
        ids = np.flatnonzero(~used & (np.abs(left[:, 2] - w) <= max(2.2, 0.2 * w)) & (np.abs(left[:, 3] - h) <= max(2.2, 0.2 * h)))
        if len(ids) < 4:
            continue
        for part in together(ids, reach * w + 2, reach * h + 2):
            if seed in part:
                used[part] = True
            if len(part) < 4 or len(part) > 1000:
                continue
            tries = [part]
            # another group stands beside it, at other distances: only what is as near as most are
            X, Y = np.abs(cx[part][:, None] - cx[part]), np.abs(cy[part][:, None] - cy[part])
            sx = np.where((Y <= 0.2 * h + 1) & (X > 0.5 * w), X, np.inf).min(1)
            sy = np.where((X <= 0.2 * w + 1) & (Y > 0.5 * h), Y, np.inf).min(1)
            if np.isfinite(sx).sum() > 3 and np.isfinite(sy).sum() > 3:
                tries.append((float(np.median(sx[np.isfinite(sx)])), float(np.median(sy[np.isfinite(sy)]))))
            if (g := _lattice(left[part], least)) is not None:
                used[part] = True
                out.append(g)
                continue
            if len(tries) > 1:
                for some in together(part, 1.12 * tries[1][0] + 1, 1.12 * tries[1][1] + 1):
                    if (g := _lattice(left[some], least)) is not None:
                        used[some] = True
                        out.append(g)
    return out


def rows(boxes: np.ndarray, *, reach: float = 6.0, even: bool = True, apart: float = 0.35) -> list[Group]:
    """Three to twelve marks of about one size in one row, all of them: a row with a mark at its end that does not fit is
    left out, or "the third" would be another one. `even`: at even distances. `apart`: the least gap, in widths."""
    out: list[Group] = []
    b = np.asarray(boxes, float).reshape(-1, 4)
    cx, cy = b[:, 0] + b[:, 2] / 2, b[:, 1] + b[:, 3] / 2
    used = np.zeros(len(b), bool)

    def fits(i: int, j: int) -> bool:
        big, small = np.maximum(b[i, 2:], b[j, 2:]), np.minimum(b[i, 2:], b[j, 2:])
        return bool((big - small <= np.maximum(3, 0.42 * big)).all()) and abs(cy[i] - cy[j]) <= max(2, 0.25 * max(b[i, 3], b[j, 3]))

    def like(i: int, j: int) -> bool:  # another icon it could be, not a scroll bar or a line
        a, c = b[i, 2:].max(), b[j, 2:].max()
        return bool(0.4 * a <= c <= 2 * a)

    for i in np.argsort(cx):
        if used[i] or not 0.5 <= b[i, 2] / b[i, 3] <= 2:
            continue
        line = np.flatnonzero((np.minimum(b[:, 1] + b[:, 3], b[i, 1] + b[i, 3]) - np.maximum(b[:, 1], b[i, 1]) > 0.4 * np.minimum(b[:, 3], b[i, 3])) & (cx > cx[i]))
        size, got, whole = b[i, 2:].max(), [i], True
        for j in line[np.argsort(cx[line])]:
            last = got[-1]
            step = cx[j] - cx[last]
            if step > reach * size + 2:
                break
            gap = b[j, 0] - (b[last, 0] + b[last, 2])
            steady = not even or len(got) < 2 or abs(step - (cx[last] - cx[got[-2]])) <= max(2, 0.14 * step)
            if not fits(got[0], j) or used[j] or gap < apart * b[last, 2] or not steady:
                whole = not like(got[0], j) or len(got) > 2 and step > 1.6 * (cx[last] - cx[got[-2]])
                break
            got.append(j)
        before = (cx < cx[i]) & (cx > cx[i] - 1.5 * (cx[got[1]] - cx[i] if len(got) > 1 else size)) & (np.abs(cy - cy[i]) <= 0.5 * b[i, 3])
        before &= np.array([like(i, k) for k in range(len(b))])
        used[got] = True
        if 3 <= len(got) <= 12 and whole and not before.any():
            out.append(Group([[tuple(float(v) for v in b[k]) for k in got]], "icon"))
    return out


def _overlap(a: Box, b: Box) -> bool:
    return a[0] < b[0] + b[2] and b[0] < a[0] + a[2] and a[1] < b[1] + b[3] and b[1] < a[1] + a[3]


def _whole(g: Group, gray: np.ndarray, scale: float) -> None:
    """Add the rows and columns that look just like it but were not seen as shapes of their own (a line runs through
    them): "row 3" must be the third one for the planner too."""
    x, y, w, h = g.cells[0][0]
    pw, ph = int(w * scale) + 3, int(h * scale) + 3

    def patch(cell: Box, dx: int = 0, dy: int = 0):
        px, py = round((cell[0] + cell[2] / 2) * scale - pw / 2) + dx, round((cell[1] + cell[3] / 2) * scale - ph / 2) + dy
        return gray[py:py + ph, px:px + pw] if px >= 0 and py >= 0 and py + ph <= gray.shape[0] and px + pw <= gray.shape[1] else None

    known = [p.astype(np.int16) for line in g.cells for c in line if (p := patch(c)) is not None][:40]
    known = [p for p in known if p.std() > 10]
    if not known:
        return
    model = np.median(np.stack(known), 0)
    flat, spread = model - model.mean(), float(model.std())
    if spread < 8:
        return

    def same(cell: Box) -> tuple[int, int] | None:
        """How far beside its place it stands, in picture pixels. None: something else is there."""
        best = None
        for dx in (0, -1, 1):
            for dy in (0, -1, 1):
                p = patch(cell, dx, dy)
                if p is None or (sd := float(p.std())) < 0.6 * spread or float(np.abs(p - model).mean()) > 0.5 * spread:
                    continue
                like = float(((p - p.mean()) * flat).mean()) / (sd * spread)
                if like > 0.72 and (best is None or like > best[0] + 0.02):
                    best = like, dx, dy
        return best and best[1:]

    for _ in range(40):
        sx = (g.cells[0][-1][0] - g.cells[0][0][0]) / (g.cols - 1)
        sy = (g.cells[-1][0][1] - g.cells[0][0][1]) / (g.rows - 1)
        for side in range(4):
            for k in (1, 2):
                if side < 2:
                    base = [line[-1] if side else line[0] for line in g.cells]
                    new = [[(c[0] + (sx if side else -sx) * n, *c[1:]) for c in base] for n in range(1, k + 1)]
                else:
                    base = g.cells[-1] if side == 3 else g.cells[0]
                    new = [[(c[0], c[1] + (sy if side == 3 else -sy) * n, *c[2:]) for c in base] for n in range(1, k + 1)]
                found = [f for c in new[-1] if (f := same(c)) is not None]
                if len(found) >= max(2, 0.6 * len(base)):
                    ox, oy = (float(np.median([f[i] for f in found])) / scale for i in (0, 1))
                    new = [[(c[0] + ox * n / k, c[1] + oy * n / k, *c[2:]) for c in line] for n, line in enumerate(new, 1)]
                    break
            else:
                continue
            for line in new:
                if side < 2:
                    g.cells = [[*old, c] if side else [c, *old] for old, c in zip(g.cells, line)]
                else:
                    g.cells = [*g.cells, line] if side == 3 else [line, *g.cells]
            break
        else:
            return


def _gaps(g: Group, gray: np.ndarray, scale: float, seen: np.ndarray) -> None:
    mx, my = seen[:, 0] + seen[:, 2] / 2, seen[:, 1] + seen[:, 3] / 2
    for r, line in enumerate(g.cells):
        for c, (x, y, w, h) in enumerate(line):
            if not ((np.abs(mx - x - w / 2) < 0.3 * w) & (np.abs(my - y - h / 2) < 0.3 * h)).any():
                part = gray[max(0, int((y - 1) * scale)):int((y + h + 1) * scale) + 1, max(0, int((x - 1) * scale)):int((x + w + 1) * scale) + 1]
                if part.size and part.std() < 5:
                    g.missing.add((r, c))


def _ends(g: Group, rgb: np.ndarray, scale: float, named: list[Box]) -> bool:
    """Nothing drawn like these stands one step before the first or after the last: a pale one that was missed would make
    "the third" the second."""
    line = g.cells[0]
    w, h = max(c[2] for c in line), max(c[3] for c in line)
    mid = float(np.median([c[1] + c[3] / 2 for c in line]))

    def drawn(cx: float) -> int:
        top, tall = int((mid - h / 2) * scale), int(h * scale)
        y0, x0 = max(0, top - tall // 2), max(0, int((cx - w / 2) * scale))
        part = rgb[y0:top + tall + tall // 2, x0:int((cx + w / 2) * scale)].astype(np.int16)
        if part.shape[0] < tall or part.shape[1] < 2:
            return 0
        marks = np.abs(np.diff(part, axis=1)).max(2) > EDGE * 0.7
        a, b = top - y0, top - y0 + tall
        lines = marks[a:b].mean(0) >= 0.85  # a border, a scroll bar
        inside = marks[a:b] & ~(lines | np.r_[lines[1:], False] | np.r_[False, lines[:-1]])
        across = np.flatnonzero(inside.any(0))
        return int(inside.sum()) if len(across) and across[-1] - across[0] >= 0.55 * w * scale else 0

    xs = [c[0] + c[2] / 2 for c in line]
    least = max(1, 0.5 * min(map(drawn, xs)))
    for at in (2 * xs[0] - xs[1], 2 * xs[-1] - xs[-2]):
        if at - w / 2 >= 0 and drawn(at) >= least and not any(n[0] < at + w / 2 and at - w / 2 < n[0] + n[2] and n[1] < mid < n[1] + n[3] for n in named):
            return False
    return True


def _spaced(closed: np.ndarray, taken: list[Group], named: list[Box]) -> list[Group]:
    """Boards whose shapes stand far apart (colour swatches): three rows were told apart, and "second row, second" was clicked
    in the third (2026-12-22). Only areas with an edge all around, nine or more, and no words between them: the icons under
    each of three posts are no board."""
    free = np.array([b for b in closed if not any(_overlap(tuple(b), g.box) for g in taken)], float).reshape(-1, 4)
    return [g for g in lattices(free, reach=5.0, least=9) if min(g.rows, g.cols) >= 3 and not any(_overlap(g.box, n) for n in named)]


def _fills(g: Group, rgb: np.ndarray) -> None:
    """The colour of each cell that is filled with one. Before the cells are moved to frame pixels."""
    for r, line in enumerate(g.cells):
        for c, (x, y, w, h) in enumerate(line):
            part = rgb[max(0, int(y + 0.2 * h)):int(y + 0.8 * h), max(0, int(x + 0.2 * w)):int(x + 0.8 * w)].reshape(-1, 3).astype(int)
            if len(part) and (r, c) not in g.missing:
                mid = np.median(part, axis=0)
                if (np.abs(part - mid).max(axis=1) <= 24).mean() >= 0.95:
                    g.fills[r, c] = tuple(int(v) for v in mid)


_COLOURS = {
    "black": "000000", "white": "ffffff", "gray": "808080 a9a9a9 c0c0c0 696969", "light gray": "d3d3d3 e0e0e0", "dark gray": "404040",
    "red": "ff0000 dc143c e53935", "dark red": "8b0000 800000", "orange": "ffa500 ff8c00 ff7300", "yellow": "ffff00 ffd700 ffeb3b", "light yellow": "ffffb3",
    "olive": "808000", "brown": "8b4513 a52a2a 795548 5d4037", "beige": "f5f5dc f5deb3 d2b48c", "lime green": "00ff00 32cd32 7fff00", "green": "008000 228b22 4caf50",
    "dark green": "006400 004d00", "light green": "90ee90 98fb98 c8f7c8", "teal": "008080 009688", "cyan": "00ffff 40e0d0 00bcd4", "light blue": "add8e6 87ceeb 87cefa b3d9ff 96afe6 a5b8f0",
    "blue": "0000ff 1e90ff 4169e1 2196f3", "dark blue": "000080 00008b 191970", "purple": "800080 8a2be2 9400d3 673ab7", "light purple": "dda0dd c9a7eb b39ddb",
    "magenta": "ff00ff ee00cc", "pink": "ffc0cb ffb6c1 ff69b4 f48fb1", "dark pink": "ff1493 e91e63"}


def _lab(rgb) -> np.ndarray:
    """OKLab, times 100. In plain Lab a strong blue lies nearest to purple."""
    v = np.asarray(rgb, float) / 255
    v = np.where(v > 0.04045, ((v + 0.055) / 1.055) ** 2.4, v / 12.92)
    v = np.cbrt(np.array([[0.4122215, 0.5363325, 0.0514459], [0.2119035, 0.6806995, 0.1073970], [0.0883025, 0.2817188, 0.6299787]]) @ v)
    return 100 * np.array([[0.2104543, 0.7936178, -0.0040720], [1.9779985, -2.4285922, 0.4505937], [0.0259040, 0.7827718, -0.8086758]]) @ v


_NAMED_LAB = [(name, _lab([int(h[i:i + 2], 16) for i in (0, 2, 4)])) for name, all_ in _COLOURS.items() for h in all_.split()]


def colour(rgb) -> str:
    """What a colour is called."""
    at = _lab(rgb)
    chroma = float(np.hypot(at[1], at[2]))
    # A pale or dark blue is a blue, however near to gray it lies; the lightness counts for less than the hue.
    near = [(float(np.hypot(0.6 * (at[0] - lab[0]), np.hypot(*(at[1:] - lab[1:])))), name) for name, lab in _NAMED_LAB
            if (chroma < 2) == (name in ("black", "white") or name.endswith("gray"))]
    return min(near)[1]


def _colours(g: Group) -> str:
    """"; colours: row 1 olive, purple; ..." where the cells are swatches. A planner on this PC took the orange one for the
    pink (2026-12-22)."""
    if g.states or not g.closed or len(g.fills) != g.rows * g.cols or len(g.fills) > 48:
        return ""
    called = [[colour(g.fills[r, c]) for c in range(g.cols)] for r in range(g.rows)]
    if len(kinds := {n for line in called for n in line}) < 2 or all(n in ("black", "white") or n.endswith("gray") for n in kinds):
        return ""  # a board of chess, or empty boxes
    return "; colours: " + "; ".join(f"row {r} {', '.join(line)}" for r, line in enumerate(called, 1))


def _taken(g: Group) -> str:
    """"; something in: row 2 column 2+3" on a board where some cells are empty: which ones are free was left to a look at
    the picture, and taken ones were clicked again (2026-12-22)."""
    if g.states or not g.closed or not g.fills or _colours(g):
        return ""
    full = [(r, c) for r in range(g.rows) for c in range(g.cols) if (r, c) not in g.fills and (r, c) not in g.missing]
    if not full or len(full) > 24:
        return ""
    by = {}
    for r, c in full:
        by.setdefault(r, []).append(str(c + 1))
    return "; not empty: " + ", ".join(f"row {r + 1} column {'+'.join(cs)}" for r, cs in by.items())


def in_picture(rgb: np.ndarray, scale: float = 1.0, at: tuple[float, float] = (0, 0), named: list[dict] | None = None) -> list[Group]:
    """The groups in a picture, in frame pixels. `at`: where its corner is in the frame. `named`: what Windows has a name
    for: no mark to look at."""
    closed, marks = shapes(rgb, scale)
    out: list[Group] = []
    boards = lattices(closed)
    solid = len(boards)
    boards += lattices(marks)
    if boards:
        gray = np.asarray(Image.fromarray(rgb).convert("L"))
        for i, g in enumerate(boards):
            if not any(_overlap(g.box, o.box) for o in out):
                _whole(g, gray, scale)
                g.closed = i < solid
                if not g.closed and (g.rows * g.cols < 6 or not 0.6 <= g.cells[0][0][2] / g.cells[0][0][3] <= 1.67):
                    continue  # four words can stand in a square, and the columns of a table in a grid
                _gaps(g, gray, scale, np.concatenate([closed, marks]))
                out.append(g)
    names_at = [(b[0] - at[0], b[1] - at[1], *b[2:]) for b in map(_box, named or ())]
    if named is not None and (wide := _spaced(closed, out, names_at)):
        gray = np.asarray(Image.fromarray(rgb).convert("L"))
        for g in wide:
            _gaps(g, gray, scale, np.concatenate([closed, marks]))
        out += wide
    left = [tuple(m) for m in marks if not any(_overlap(tuple(m), g.box) for g in out)]
    if named:
        here = _speaks([(x + at[0], y + at[1], w, h) for x, y, w, h in left], named)
        left = [m for m, said_ in zip(left, here) if not said_]
    out += [g for g in rows(np.array(left), reach=8.0 if named else 6.0, even=not named) if _ends(g, rgb, scale, names_at)]
    for g in out:
        if g.closed and g.rows > 1 and g.cols > 1:
            _fills(g, rgb)
        g.cells = [[(x + at[0], y + at[1], w, h) for x, y, w, h in line] for line in g.cells]
    return out


def pixels(jpeg: bytes) -> np.ndarray:
    with Image.open(BytesIO(jpeg)) as im:
        return np.asarray(im.convert("RGB"))


# ------------------------------------------------------------------ Windows' list

_ROLES = ("checkbox", "radio", "button", "image", "link", "cell")
_BIG = {"document", "window", "group", "pane", "list", "table", "tree", "toolbar", "titlebar", "menubar"}


def _role(c: dict) -> str:
    r = str(c.get("win_role") or c.get("role") or "")
    return {"AXCheckBox": "checkbox", "AXRadioButton": "radio", "AXButton": "button", "AXImage": "image", "AXLink": "link",
            "AXCell": "cell", "AXStaticText": "text", "AXWebArea": "document"}.get(r, r)


def _name(c: dict) -> str:
    return next((" ".join(str(c[k]).split()) for k in ("title", "label", "placeholder") if str(c.get(k) or "").strip()), "")


def _box(c: dict) -> Box:
    return float(c["x"]), float(c["y"]), float(c["w"]), float(c["h"])


def _inside(x: float, y: float, b: Box) -> bool:
    return b[0] <= x < b[0] + b[2] and b[1] <= y < b[1] + b[3]


def _named(cands: list[dict]) -> list[dict]:
    return [c for c in cands if _name(c) and _role(c) not in _BIG and c.get("w", 0) > 0 and c.get("h", 0) > 0]


def _speaks(boxes: list[Box], named: list[dict]) -> list[bool]:
    """Which of these have a name after all: something named lies on their middle, or its middle in them."""
    if not named or not boxes:
        return [False] * len(boxes)
    n = np.array([_box(c) for c in named])
    mx, my = n[:, 0] + n[:, 2] / 2, n[:, 1] + n[:, 3] / 2
    out = []
    for x, y, w, h in boxes:
        cx, cy = x + w / 2, y + h / 2
        on = (n[:, 0] <= cx) & (cx < n[:, 0] + n[:, 2]) & (n[:, 1] <= cy) & (cy < n[:, 1] + n[:, 3])
        out.append(bool((on | (mx >= x) & (mx < x + w) & (my >= y) & (my < y + h)).any()))
    return out


def in_table(cands: list[dict]) -> list[Group]:
    """The groups among what Windows lists without a name."""
    named, out = _named(cands), []
    for role in _ROLES:
        mine = [c for c in cands if _role(c) == role and not _name(c) and SMALL * 0.8 <= min(c.get("w", 0), c.get("h", 0)) and max(c["w"], c["h"]) <= 2 * LARGE]
        mine = [c for c, said in zip(mine, _speaks([_box(c) for c in mine], named)) if not said]
        if not mine:
            continue
        boxes = np.array([_box(c) for c in mine])
        kind = "box" if role in ("checkbox", "radio") else "square" if role == "cell" else "icon"
        groups = lattices(boxes, reach=4.0, least=4)
        taken = [g.box for g in groups]
        rest = np.array([b for b in boxes if not any(_overlap(tuple(b), t) for t in taken)]).reshape(-1, 4)
        groups += rows(rest, reach=12.0, even=False, apart=-0.1)
        if kind == "box":  # each beside its own text: a list to tick off
            taken = [g.box for g in groups]
            groups += [Group([[tuple(b)]]) for b in rest if not any(_overlap(tuple(b), t) for t in taken)]
        for g in groups:
            g.kind, g.role = kind, role
            if role != "checkbox" and g.rows > 1 and g.cols > 1 and kind == "icon":
                g.kind = "square"
            for r, line in enumerate(g.cells):
                for c, cell in enumerate(line):
                    mid = cell[0] + cell[2] / 2, cell[1] + cell[3] / 2
                    el = next((e for e in mine if _inside(*mid, _box(e))), None)
                    if el is not None:
                        g.elements[r, c] = el
                        line[c] = _box(el)
                        if el.get("value"):
                            g.states[r, c] = str(el["value"])
        out += groups
    return out


# ------------------------------------------------------------------ both, with the words beside them

def _usable_anchor(c: dict) -> bool:
    name = _name(c)
    return _role(c) in ("text", "heading", "AXHeading", "link", "button", "cell", "row") and len(re.sub(r"[\W\d_]", "", name)) >= 2


def _anchor(g: Group, texts: list[dict]) -> None:
    """The words it stands under or beside, as a person would say it."""
    x, y, w, h = g.box
    if g.rows == g.cols == 1 or g.kind == "icon":  # the words on the same line come first
        line = [t for t in texts if min(y + h, t["y"] + t["h"]) - max(y, t["y"]) > 0.5 * min(h, t["h"])]
        near = [(max(t["x"] - (x + w), x - (t["x"] + t["w"])), t) for t in line]
        near = [(d, t) for d, t in near if 0 <= d <= (60 if g.kind == "box" else 40)]
        if near:
            g.anchor = min(near, key=lambda n: n[0])[1]
            g.where = "right of" if g.anchor["x"] < x else "left of"
            return
    above = [t for t in texts if t["y"] + t["h"] <= y + 3 and y - (t["y"] + t["h"]) <= 90
             and t["x"] < x + w + 8 and t["x"] + t["w"] > x - 30]
    if above:
        low = max(t["y"] + t["h"] for t in above)
        g.anchor = min((t for t in above if t["y"] + t["h"] >= low - 3), key=lambda t: t["x"])
        g.where = "under"


def _about(found: list[Group], texts: list[dict]) -> None:
    """Whose item it is: the short words between the row before and the words this row is under. All names were in the list,
    but not which belonged to which post, and "all posts by @keli" pressed Like under another's (2026-12-22)."""
    icons = sorted((g for g in found if g.kind == "icon" and g.rows == 1 and g.where == "under" and g.anchor), key=lambda g: g.box[1])
    for i, g in enumerate(icons):
        ax, ay, aw, _ = _box(g.anchor)
        over = max((o.box[1] + o.box[3] for o in icons[:i] if o.box[0] < ax + max(aw, 200) and o.box[0] + o.box[2] > ax - 40), default=0.0)
        near, top = [], ay
        for t in sorted((t for t in texts if t is not g.anchor and over - 2 <= t["y"] and t["y"] + t["h"] / 2 < ay and -30 <= t["x"] - ax <= max(aw, g.box[0] + g.box[2] - ax)), key=lambda t: -t["y"]):
            if top - (t["y"] + t["h"]) > max(12, t["h"]) or len(near) == 4:
                break  # a gap: something else stands there
            near.append(t)
            top = min(top, t["y"])
        words = " ".join(_name(t) for t in sorted(near, key=lambda t: (round(t["y"] / 6), t["x"])))
        g.about = _short(words, 48) if words else ""


def _split(g: Group, texts: list[dict]) -> list[Group]:
    """Rows of icons with words between them are a row under each text, not a board."""
    if g.rows < 2 or g.kind == "box" and g.role == "checkbox" and g.cols > 1 and g.cells[1][0][1] - g.cells[0][0][1] < 2.5 * g.cells[0][0][3]:
        return [g]
    gaps = [(a[0][1] + a[0][3], b[0][1]) for a, b in zip(g.cells, g.cells[1:])]
    x, _, w, _ = g.box
    between = sum(any(top - 2 <= t["y"] + t["h"] / 2 <= low + 2 and t["x"] < x + w and t["x"] + t["w"] > x for t in texts) for top, low in gaps)
    if not between or between < len(gaps) / 2:
        return [g]
    out = []
    for r, line in enumerate(g.cells):
        one = Group([line], "icon" if g.kind != "box" else "box", g.role)
        one.states = {(0, c): v for (k, c), v in g.states.items() if k == r}
        one.elements = {(0, c): v for (k, c), v in g.elements.items() if k == r}
        out.append(one)
    return out


def groups(cands: list[dict], seen: list[Group]) -> list[Group]:
    """What Windows lists and what the picture shows, together: only what has no name, each with the words beside it."""
    named = _named(cands)
    texts = [c for c in named if _usable_anchor(c)]
    listed = in_table(cands)
    board = any(g.rows > 1 and g.cols > 1 for g in listed)
    if len(cands) >= CUT:  # the list was cut off, and texts are the first to go: a mark may well be one of them
        seen = [g for g in seen if g.closed and g.kind != "icon"]
    for g in seen:
        cells = [c for line in g.cells for c in line]
        said = _speaks(cells, named)
        if sum(said) >= (1 if g.rows == 1 else 0.4 * len(cells)) or any(_overlap(g.box, o.box) for o in listed) or board and g.rows > 1 and g.cols > 1:
            continue
        listed.append(g)
    out = [one for g in listed for one in _split(g, texts)]
    for g in out:
        _anchor(g, texts)
    _about(out, texts)
    return sorted(out, key=lambda g: (g.box[1], g.box[0]))


def _short(name: str, n: int = 40) -> str:
    name = name.replace('"', "").replace("'", "\u2019").replace("<<<", "").replace(">>>", "")
    return name if len(name) <= n else name[:n].rsplit(" ", 1)[0]


def _ticked(g: Group) -> str:
    on = {k for k, v in g.states.items() if v in ("on", "selected")}
    if not g.states:
        return ""
    if not on:
        return " (none ticked)"
    rows_ = []
    for r in range(g.rows):
        cs = [str(c + 1) for c in range(g.cols) if (r, c) in on]
        if cs:
            rows_.append((f"row {r + 1} column {'+'.join(cs)}" if g.rows > 1 else f"{'+'.join(cs)}"))
    return f" (ticked: {', '.join(rows_)})"


def _listed(same: list[Group]) -> str:
    return ", ".join(f'"{_short(_name(g.anchor))}"' + (f" ({_short(g.about, 48)})" if g.about else "") for g in same[:6])


def said(found: list[Group]) -> list[str]:
    """What the planner reads, one entry a kind. Nothing without such groups."""
    out = []
    boards = [g for g in found if g.rows > 1 and g.cols > 1 and not g.missing]  # with holes the size would mislead: "how many are there"
    for g in boards[:3]:
        at = f' {"below" if g.where == "under" else g.where} "{_short(_name(g.anchor))}"' if g.anchor else ""
        example = f"{g.kind} row 2 column {min(3, g.cols)}"
        if len(boards) > 1 and g.anchor:
            example += f" {g.where} {_short(_name(g.anchor), 24)}"
        out.append(f'{g.kind}{"es" if g.kind == "box" else "s"} without names, {g.rows} rows x {g.cols} columns{at}: say "{example}"{_ticked(g)}{_colours(g)}{_taken(g)}')
    lines: dict[tuple, list[Group]] = {}
    for g in found:
        if g.rows == 1 and g.cols > 1 and g.anchor:
            called = tuple(_called(g, 0, c) for c in range(g.cols)) if g.kind == "icon" else ()
            lines.setdefault((g.kind, g.cols, g.where, called if all(called) and len(set(called)) == g.cols <= 8 else ()), []).append(g)
    for (kind, n, where, called), same in list(lines.items())[:3]:
        names = [_short(_name(g.anchor)) for g in same]
        if called:
            out.append(f"icons {', '.join(_short(x, 24) for x in called)} in a row {where} {'each of ' if len(names) > 1 else ''}"
                       + _listed(same) + f': say "{_short(called[0], 24)} {where} {names[0]}"')
            continue
        what = "what it shows, " if kind == "icon" else ""
        out.append(f'{n} {kind}{"es" if kind == "box" else "s"} without names in a row {where} each of ' * (len(names) > 1)
                   + f'{n} {kind}{"es" if kind == "box" else "s"} without names in a row {where} ' * (len(names) == 1)
                   + _listed(same) + f': say "{what}{kind} {min(3, n)} {where} {names[0]}"')
    single = [g for g in found if g.rows == g.cols == 1 and g.anchor]
    if single:
        on = [_short(_name(g.anchor), 24) for g in single if g.states.get((0, 0)) in ("on", "selected")]
        out.append(f'{len(single)} box{"es" * (len(single) > 1)} without a name beside texts: say "box next to {_short(_name(single[0].anchor))}"'
                   + (f" (ticked: {', '.join(on[:12])})" if on else " (none ticked)"))
    return out


# ------------------------------------------------------------------ what the planner says

_NTH = {w: i for i, ws in enumerate(("first 1st top", "second 2nd", "third 3rd", "fourth 4th", "fifth 5th", "sixth 6th", "seventh 7th", "eighth 8th"), 1) for w in ws.split()}
_NOUN = r"(?:check ?box(?:es)?|box(?:es)?|cell|square|tile|field|swatch|spot|slot)"
_N = r"(\d{1,2}|" + "|".join(_NTH) + ")"
_ROWCOL = (re.compile(rf"\brow\s*#?{_N}\W*(?:and\s+)?(?:col(?:umn)?|{_NOUN})\s*#?{_N}\b"), re.compile(rf"\bcol(?:umn)?\s*#?{_N}\W*(?:(?:and|in|of)\s+)?(?:the\s+)?row\s*#?{_N}\b"),
           re.compile(rf"\b{_N}\s+row\W+(?:and\s+)?{_N}\s+col(?:umn)?\b"), re.compile(rf"\b{_N}\s+col(?:umn)?\W+(?:(?:and|in|of)\s+)?(?:the\s+)?{_N}\s+row\b"))
_V = {"top": 0, "upper": 0, "middle": 1, "center": 1, "centre": 1, "central": 1, "bottom": 2, "lower": 2}
_H = {"left": 0, "middle": 1, "center": 1, "centre": 1, "central": 1, "right": 2}
_PLACE = re.compile(rf"^(?:({'|'.join(_V)})[\s-]+)?({'|'.join(_H)})(?:[\s-]+most)?\s+(?:empty\s+|blank\s+)?{_NOUN}$|^({'|'.join(_V)})\s+{_NOUN}$")
_FILL = re.compile(rf"\b(?:the|a|an|in|of|on|at|empty|blank|open|unchecked|unticked|nameless|grid|board|{_NOUN})\b|[\W_]+")
_JOIN = re.compile(r"\s+(?:under|below|beneath|next to|beside|right of|left of|to the right of|to the left of|for|of|on|in|with|at|from)\s+", re.I)
_COUNTED = re.compile(rf"^(?:(.*?)[\s,:=(-]+)?(icon|button|box|check ?box|square|swatch|symbol)\s+#?(\d{{1,2}})\)?$|^{_N}\s+(icon|box|check ?box|square|swatch|symbol)$")
_PLAIN = re.compile(r"^(?:the\s+)?(?:unlabell?ed\s+|unnamed\s+|nameless\s+)?(?:check ?box|box|tick ?box|radio button)$")


def _n(t: str) -> int:
    return int(t) if t.isdigit() else _NTH[t]


@dataclass
class Want:
    row: int = 0  # 1, 2, ...; with `thirds`: 0, 1, 2 for top, middle, bottom
    col: int = 0
    thirds: bool = False
    beside: str = ""  # the words it is said to be under or beside
    icon: str = ""  # what it shows: "heart"
    kind: str = ""  # board, count, icon, box
    noun: str = ""


def parse(target: str) -> Want | None:
    """What a target means when it is one of a group. None: it is said in another way."""
    text = fold(target).strip(" .,;")
    whole = " ".join(text.split())
    noun = "checkbox" if re.search(r"check ?box", whole) else ""
    for i, rx in enumerate(_ROWCOL):
        if m := rx.search(whole):
            a, b = _n(m[1]), _n(m[2])
            before, after = whole[:m.start()], whole[m.end():]
            beside = ""
            if j := _JOIN.match(after):
                beside, after = after[j.end():].strip(" '\""), ""
                if not re.sub(_FILL, "", beside):
                    beside = ""
            if re.sub(_FILL, "", before) or re.sub(_FILL, "", after):
                return None  # something else in that row
            return Want(*((a, b) if i in (0, 2) else (b, a)), beside=beside, kind="board", noun=noun)
    if m := _PLACE.match(re.sub(r"^the\s+", "", whole)):
        if m[3]:
            return Want(1, 1, True, kind="board", noun=noun) if _V[m[3]] == 1 else None
        if m[1] is None and _H[m[2]] != 1:
            return None  # "left cell": of which row?
        return Want(_V[m[1]] if m[1] else 1, _H[m[2]], True, kind="board", noun=noun)
    for j in _JOIN.finditer(whole):
        head, beside = re.sub(r"^the\s+", "", whole[:j.start()].strip()), whole[j.end():].strip(" '\"")
        if len(beside) < 2:
            continue
        if m := _COUNTED.match(head):
            return Want(1, int(m[3]) if m[3] else _n(m[4]), beside=beside, icon=(m[1] or "").strip(" ,:=(-"), kind="count", noun=m[2] or m[5])
        if _PLAIN.match(head):
            return Want(1, 1, beside=beside, kind="box", noun=noun)
        if head and len(head) <= 40 and not re.search(r"\b(?:field|menu|tab|text|title|link)\b", head):
            return Want(1, 0, beside=beside, icon=head, kind="icon")
    return None


_ITEM = re.compile(r"^(?:the\s+)?(?:(?:post|row|line|card|item|message|entry|text)\s+(?:of|with|by|that says)\s+)?(?:the\s+)?|\s+(?:post|row|line|card|item|message|entry)$")


def one_line(target: str, texts) -> str:
    """"share under Vyky @sergio Auctor. Urna": two lines of the page that was read, written as one. The line that stands
    there once is enough, and further down on the page only that can be looked for (2026-12-22)."""
    want = parse(target)
    if want is None or not want.beside or want.kind == "board":
        return target
    said = fold(want.beside).strip(" .,;")
    for text in reversed(list(texts or ())):
        lines = [ln.strip() for ln in str(text).split("\n") if ln.strip()]
        plain = [fold(ln).strip(" .,;") for ln in lines]
        if said in plain:
            return target
        for n in (2, 3):
            for i in range(len(lines) - n + 1):
                if re.sub(r"[.,;]", "", " ".join(plain[i:i + n])) == re.sub(r"[.,;]", "", said):
                    once = [k for k in range(i + n - 1, i - 1, -1) if plain.count(plain[k]) == 1 and len(plain[k]) >= 3]
                    at = target.lower().rfind(said)
                    return f"{target[:at]}{lines[once[0]]}" if once and at > 0 else target
    return target


def _owner(beside: str, cands: list[dict]) -> list[dict]:
    """The words on the screen that `beside` names: one text, or a few that stand together ("Larson @deneen Id. Auctor.").
    More than one when the same words stand there twice."""
    want = _ITEM.sub("", _ITEM.sub("", fold(beside))).strip(" '\"")
    texts = [(fold(_name(c)), c) for c in _named(cands)]
    if len(want) < 2:
        return []
    same = [c for n, c in texts if n == want or fold(_short(n)) == want]
    if same:
        return same
    # the longest text that stands in it as a whole; then a text that it is a part of
    parts = [(len(n), n) for n, _ in texts if len(n) >= 3 and re.search(rf"(?<!\w){re.escape(n)}(?!\w)", want)]
    if parts:
        size, best = max(parts)
        got = [c for n, c in texts if n == best]
        others = [n for k, n in parts if n != best]
        if len(got) > 1 and others:  # twice: the one that has the other words near it
            got = [c for c in got if all(any(m == n and abs(d["y"] - c["y"]) < 60 for m, d in texts) for n in others)]
        left = want
        for n in sorted({n for _, n in parts}, key=len, reverse=True):
            left = left.replace(n, " ")
        return got if len(re.findall(r"\w{3,}", left)) <= 1 + len(want.split()) // 4 else []
    if len(want) >= 4:
        return [c for n, c in texts if len(n) <= 200 and re.search(rf"(?<!\w){re.escape(want)}(?!\w)", n)]
    return []


def _of(owner: dict, found: list[Group], cands: list[dict]) -> Group | None:
    """The row of shapes that belongs to these words: on their line, or the first one under them before the next item."""
    ox, oy, ow, oh = _box(owner)
    line = [g for g in found if min(oy + oh, g.box[1] + g.box[3]) - max(oy, g.box[1]) > 0.5 * min(oh, g.box[3])]
    if line:
        return min(line, key=lambda g: abs(g.box[0] + g.box[2] / 2 - ox - ow / 2))
    under = sorted((g for g in found if g.box[1] >= oy + oh - 4 and g.box[0] < ox + max(ow, 300) and g.box[0] + g.box[2] > ox - 40), key=lambda g: g.box[1])
    if not under:
        return None
    first = under[0]
    # From the row up to the words nothing but more words of the same item: a wide gap is another item, whose own row
    # was not seen ("Larson / Id. Auctor." and then the row of the next post).
    x0, x1 = min(ox, first.box[0]) - 8, max(ox + ow, first.box[0] + first.box[2])
    lines = sorted((_box(t) for t in _named(cands) if oy - 2 <= t["y"] and t["y"] + t["h"] <= first.box[1] + 4 and t["x"] < x1 and t["x"] + t["w"] > x0 and t is not owner),
                   key=lambda b: b[1])
    low = oy + oh
    for _, y, _, h in lines:
        if y - low > 1.6 * min(h, 24):
            return None
        low = max(low, y + h)
    return first if first.box[1] - low < max(3.5 * first.box[3], 40) else None


def pick(want: Want, found: list[Group], cands: list[dict]) -> tuple[Group, int, int] | None:
    """(group, row, column) from 0, when it is certain. Column -1: this row, but which of its icons is not said."""
    if want.kind == "board":
        boards = [g for g in found if g.rows > 1 and g.cols > 1]
        if want.noun == "checkbox" and any(g.role == "checkbox" for g in boards):
            boards = [g for g in boards if g.role == "checkbox"]
        if want.beside:
            owners = _owner(want.beside, cands)
            boards = [g for g in boards if any(g.anchor is o for o in owners)] or ([g for g in boards if len(owners) == 1 and _of(owners[0], boards, cands) is g])
        if want.thirds:
            boards = [g for g in boards if (g.rows % 2 or want.row != 1) and (g.cols % 2 or want.col != 1)]
        if len(boards) != 1:
            return None
        g = boards[0]
        r, c = ((want.row * (g.rows - 1) // 2, want.col * (g.cols - 1) // 2) if want.thirds else (want.row - 1, want.col - 1))
        return (g, r, c) if 0 <= r < g.rows and 0 <= c < g.cols and (r, c) not in g.missing else None
    owners = _owner(want.beside, cands)
    if want.kind == "box":
        mine = [g for g in found if g.role in ("checkbox", "radio") and g.rows == g.cols == 1]
        hits = {id(g): g for o in owners for g in mine if g.anchor is o or _of(o, mine, cands) is g and min(o["y"] + o["h"], g.box[1] + g.box[3]) > max(o["y"], g.box[1])}
        return (next(iter(hits.values())), 0, 0) if len(hits) == 1 else None
    lines = [g for g in found if g.rows == 1 and g.cols > 1]
    hits = {id(g): g for o in owners if (g := _of(o, lines, cands)) is not None}
    if len(hits) != 1:
        return None
    g = next(iter(hits.values()))
    if want.kind == "icon":
        return g, 0, -1
    return (g, 0, want.col - 1) if 1 <= want.col <= g.cols else None


# ------------------------------------------------------------------ in a task

SHARP = 1_700_000  # real pixels of a part that is looked at in full sharpness on every step; a larger one only when it is asked for
CROP_S = 0.3
STEP = 24  # steps of luminance that are more than JPEG
_WORDS = re.compile(r"\b(?:the|icon|button|symbol|small|little|grey|gray|a|an)\b|[\W_]+")


@dataclass
class Seen:
    frame: object
    cands: list[dict]
    groups: list[Group]
    ms: float = 0.0


def _region(agent, frame, cands: list[dict]) -> tuple[int, int, int, int]:
    """Where to look: the page, else the window in front. x, y, w, h in frame pixels."""
    from . import sight

    fw, fh = frame.width, frame.height
    docs = [_box(c) for c in cands if _role(c) == "document" and c.get("w", 0) >= 60 and c.get("h", 0) >= 60]
    x, y, w, h = max(docs, key=lambda d: d[2] * d[3]) if docs else (0, 0, fw, fh)
    if not docs and (where := sight.place(frame, getattr(agent.s, "displays", None) or {})) and where[1]:
        x, y, w, h = sight.in_frame(where[1], where[0], frame)
    x0, y0, x1, y1 = max(0, int(x)), max(0, int(y)), min(fw, int(x + w)), min(fh, int(y + h))
    return (x0, y0, x1 - x0, y1 - y0) if x1 - x0 > 20 and y1 - y0 > 20 else (0, 0, fw, fh)


async def look(agent, frame, cands: list[dict] | None, *, sharp: bool = False) -> Seen | None:
    """The groups on this frame. In full sharpness where that is cheap (or `sharp`), else in the frame Echo has anyway."""
    if frame is None or not getattr(frame, "jpeg", None):
        return None
    t0, cands = time.perf_counter(), cands or []
    s, rect = agent.s, _region(agent, frame, cands)
    rgb, scale, at = None, 1.0, (0.0, 0.0)
    full = (getattr(s, "displays", None) or {}).get(frame.meta.get("display")) or {}
    zoom = float(full.get("width_pt") or 0) / frame.width if isinstance(full.get("width_pt"), (int, float)) else 0
    if zoom > 1.2 and "capture.crop" in getattr(s, "capabilities", ()) and (sharp or rect[2] * rect[3] * zoom * zoom <= SHARP):
        try:
            async with asyncio.timeout(CROP_S):
                part = await s.capture_crop(frame, rect)
            if part is not None:
                rgb, scale = np.asarray(part.image), part.size[0] / frame.width
                at = part.rect[0] / scale, part.rect[1] / scale
        except Exception:  # noqa: BLE001 - the frame shows it too
            pass

    def work():
        named = _named(cands)
        if rgb is not None and (got := groups(cands, in_picture(rgb, scale, at, named))):
            return got
        # No close-up, or it shows nothing: right after a page changed it can still be the page before (2026-12-22: the
        # squares were in the planner's picture and not in its list, at the first step of every such task).
        x, y, w, h = rect
        return groups(cands, in_picture(pixels(frame.jpeg)[y:y + h, x:x + w], 1.0, (float(x), float(y)), named))

    try:
        found = await asyncio.to_thread(work)
    except Exception:  # noqa: BLE001 - never worth a step
        return None
    return Seen(frame, cands, found, (time.perf_counter() - t0) * 1000)


async def names(agent, frame, cands: list[dict] | None) -> list[str]:
    """What to tell the planner about them, and what is remembered for its next lines."""
    agent._shapes = await look(agent, frame, cands) if cands else None
    return said(agent._shapes.groups) if agent._shapes else []


def _gray(frame) -> np.ndarray:
    with Image.open(BytesIO(frame.jpeg)) as im:
        return np.asarray(im.convert("L"))


def still(before, now, g: Group) -> bool:
    """Is this group where it was? Its surroundings and the words beside it are the same, and so are most of its shapes."""
    if before is now or before.jpeg == now.jpeg:
        return True
    if (before.width, before.height) != (now.width, now.height) or before.meta.get("window") != now.meta.get("window"):
        return False
    x, y, w, h = g.box
    m = 1.2 * max(g.cells[0][0][2:])
    x0, y0, x1, y1 = x - m, y - m, x + w + m, y + h + m
    if g.anchor:
        ax, ay, aw, ah = _box(g.anchor)
        x0, y0, x1, y1 = min(x0, ax), min(y0, ay), max(x1, min(ax + aw, x1 + 60)), max(y1, ay + ah)
    x0, y0, x1, y1 = max(0, int(x0)), max(0, int(y0)), min(now.width, int(x1) + 1), min(now.height, int(y1) + 1)
    a, b = _gray(before)[y0:y1, x0:x1], _gray(now)[y0:y1, x0:x1]
    moved = (np.maximum(a, b) - np.minimum(a, b)) > STEP
    same = 0
    for line in g.cells:
        for cx, cy, cw, ch in line:
            part = moved[max(0, int(cy - y0) - 3):int(cy + ch - y0) + 4, max(0, int(cx - x0) - 3):int(cx + cw - x0) + 4]
            same += part.sum() <= 0.03 * part.size
            part[:] = False
    return bool(moved.sum() <= 12 and same >= 0.5 * g.rows * g.cols)


def _called(g: Group, r: int, c: int) -> str:
    """What the page's own code calls this icon ("reply", "trash"): the client gives nameless ones the words of their class."""
    el = g.elements.get((r, c)) or {}
    return fold(str(el.get("id") or "")) if not _name(el) else ""


def _by_class(g: Group, what: str) -> int:
    """The one icon of this row that is called so. A picture of two curved arrows was taken for "reply" (2026-12-22). -1: none, or more."""
    want = {w for w in re.findall(r"[a-z]{3,}", re.sub(_WORDS, " ", fold(what)))}
    hits = [c for c in range(g.cols) if any(w == k or min(len(w), len(k)) >= 4 and (w.startswith(k) or k.startswith(w)) for w in want for k in _called(g, 0, c).split())]
    return hits[0] if len(hits) == 1 else -1


def others_row(agent, target: str, x: float, y: float) -> bool:
    """`Reply next to post C`, and this place is an icon in the row of post A: the click model takes the one it sees when C's
    own row is cut off."""
    want, seen = parse(target), getattr(agent, "_shapes", None)
    if not seen or not want or want.kind != "icon" or pick(want, seen.groups, seen.cands) is not None:
        return False
    owners = _owner(want.beside, seen.cands)
    row = next((g for g in seen.groups if g.kind == "icon" and g.rows == 1 and g.cols > 1 and _inside(x, y, g.box)), None)
    return bool(row and owners and row.anchor is not None and all(row.anchor is not o and abs(row.anchor["y"] - o["y"]) > 4 for o in owners))


async def _own_row(agent, want: Want, seen: Seen):
    """The words are there and their icons are cut off by the edge: scrolled a little until they show. (what is seen now, the hit)."""
    from .controls import _look, _shove
    from .settle import wait_still

    for _ in range(3):
        owners = _owner(want.beside, seen.cands)
        rows_ = [g for g in seen.groups if g.kind == "icon" and g.rows == 1 and g.cols > 1]
        if len(owners) != 1 or not rows_ or any(g.box[1] > owners[0]["y"] for g in rows_ if abs(g.box[0] - owners[0]["x"]) < 200):
            break  # nothing here has such a row, or there is one further down: it is not the edge
        await _shove(agent, owners[0]["x"] + min(owners[0]["w"], 60) / 2, owners[0]["y"] + owners[0]["h"] / 2, 120)
        await wait_still(agent.s.ring, timeout=0.6)
        cands, frame = await _look(agent), agent.s.ring.newest()
        now = await look(agent, frame, cands) if cands else None
        if now is None:
            break
        seen = now
        if (hit := pick(want, seen.groups, seen.cands)) is not None:
            return seen, hit
    return seen, None


async def _which(agent, frame, g: Group, what: str) -> int:
    """Which icon of this row is the "heart"? The click model is shown the row alone, enlarged, and has to point into one. -1: not sure."""
    from . import swoop

    grounder = getattr(agent.resolver, "grounder", None)
    if getattr(grounder, "kind", "") not in ("minicpm", "planner") or "capture.crop" not in getattr(agent.s, "capabilities", ()):
        return -1
    x, y, w, h = g.box
    m = max(g.cells[0][0][2:]) * 0.8
    x0, y0, x1, y1 = max(0, int(x - m)), max(0, int(y - m)), min(frame.width, int(x + w + m) + 1), min(frame.height, int(y + h + m) + 1)
    try:
        import httpx

        if grounder.kind == "planner":
            grounder = await grounder.sight()
        limit = 8 if grounder.kind == "planner" else 3
        async with asyncio.timeout(limit):
            part = await agent.s.capture_crop(frame, (x0, y0, x1 - x0, y1 - y0))
            if part is None:
                return -1
            k = max(1.0, min(4.0, 720 / part.image.width))
            image = part.image.resize((round(part.image.width * k), round(part.image.height * k)), Image.Resampling.LANCZOS)
            async with httpx.AsyncClient(base_url=grounder.url, timeout=limit, transport=grounder.transport, trust_env=False) as client:
                if grounder.kind == "planner":
                    p = await swoop.planner_look(client, image, what, grounder.way)
                else:
                    body = swoop.minicpm_body(image, what, detail=True, use_lora=await swoop._has_lora(client))
                    p, _ = await swoop.minicpm_look(client, body)
    except Exception:  # noqa: BLE001 - then in the way it was always done
        return -1
    if not p:
        return -1
    px, py = (v * n for v, n in zip(part.project(*p), (frame.width, frame.height)))
    hits = [c for c, (cx, cy, cw, ch) in enumerate(g.cells[0]) if cx - 0.2 * cw <= px <= cx + 1.2 * cw and cy - 0.3 * ch <= py <= cy + 1.3 * ch]
    return hits[0] if len(hits) == 1 else -1


NOT_SAID = 'say what the icon shows as well, like "heart, icon 3 under ..."'


def unsaid(target: str) -> bool:
    """An icon told only by its number: nobody could judge the click (a bin is asked about, "icon 4" would not be)."""
    want = parse(target)
    return bool(want and want.kind == "count" and want.noun in ("icon", "button", "symbol") and not re.sub(_WORDS, "", want.icon))


def exact(target: str) -> bool:
    """It is said by its place among others: the click model is not asked ahead of time."""
    want = parse(target)
    return want is not None and want.kind != "icon"


_CLICK = re.compile(r'\s*click\s+@"([^"]+)"\s*$', re.I)


def goes_on(line: str, rest) -> bool:
    """This click and the next one are both on boxes of a group."""
    a, b = _CLICK.match(line), _CLICK.match(rest[0]) if rest else None
    return bool(a and b and exact(a[1]) and exact(b[1]))


def _says_icon(m, icon: str) -> bool:
    """The thing found by name has the icon's own words in it: "Reply next to Diam integer" is not the text "Diam integer"."""
    said = fold(_name(m[0])) if m else ""
    return any(re.search(rf"(?<!\w){re.escape(w)}", said) for w in re.findall(r"\w{3,}", re.sub(_WORDS, " ", icon)))


def not_its_words(target: str, c: dict) -> bool:
    """`icon next to words`, and this is only the words."""
    want = parse(target)
    return bool(want and want.kind == "icon" and (c.get("win_role") or c.get("role")) in ("text", "AXStaticText", "heading") and not _says_icon((c, 1), want.icon))


_COLOURED = re.compile(rf"^(?:the\s+)?({'|'.join(sorted(_COLOURS, key=len, reverse=True))})(?:[\s-]+colou?red)?(?:\s+(?:colou?r|{_NOUN}))?$")


async def _swatch(agent, target: str):
    """"orange", "the pink square": the one cell of that colour among those the planner was told of (2026-12-22: "orange"
    was looked for by sight and the click changed nothing)."""
    from .resolve import Found

    m, seen, frame = _COLOURED.match(fold(target).replace("grey", "gray").strip(" .")), getattr(agent, "_shapes", None), agent.s.ring.newest()
    if m is None or not isinstance(seen, Seen) or frame is None or any(fold(_name(c)) == fold(target) for c in seen.cands):
        return None
    boards = [g for g in seen.groups if _colours(g)]
    hits = [(g, r, c) for g in boards for (r, c), v in g.fills.items() if colour(v) == m[1]]
    if len(hits) != 1 or not await asyncio.to_thread(still, seen.frame, frame, hits[0][0]):
        return None
    g, r, c = hits[0]
    return Found(*g.at(r, c), target, "shapes", 0, source=frame)


async def find(agent, target: str, *, uia_only: bool = False):
    """The place of a nameless thing the target names by its row and column or by the words beside it, on the screen as it
    is now. None: it is not said that way, not there, or not certain."""
    from .resolve import Found, mac_roles, match_ax

    want = parse(target)
    if want is None and not uia_only and (there := await _swatch(agent, target)) is not None:
        return there
    if want is None or unsaid(target):
        return None
    t0, r = time.perf_counter(), agent.resolver
    frame = agent.s.ring.newest()
    if frame is None or getattr(r, "ax_query", None) is None:
        return None
    seen: Seen | None = getattr(agent, "_shapes", None)
    hit = pick(want, seen.groups, seen.cands) if seen else None
    if hit is None or not await asyncio.to_thread(still, seen.frame, frame, hit[0]):
        kept = getattr(r, "_take_prefetched", lambda: None)()
        try:
            cands = kept[0] if kept else await r.ax_query()
        except Exception:  # noqa: BLE001
            return None
        if cands is None:
            return None
        frame = agent.s.ring.newest()
        if want.kind == "icon" and not _owner(want.beside, cands):
            return None
        seen = await look(agent, frame, cands)
        hit = pick(want, seen.groups, seen.cands) if seen else None
        if hit is None and seen and want.kind != "icon":
            seen = await look(agent, frame, cands, sharp=True) or seen
            hit = pick(want, seen.groups, seen.cands)
        if hit is None and seen and want.kind == "icon" and not uia_only:
            agent._shapes = seen
            seen, hit = await _own_row(agent, want, seen)
            frame = seen.frame
        if hit is None:
            return None
        agent._shapes = seen
    said_so = fold(target)
    if any(fold(_name(c)) == said_so for c in seen.cands) or want.kind == "icon" and _says_icon(match_ax(target, mac_roles(seen.cands)), want.icon):
        return None  # it has that name after all
    g, row, col = hit
    if col < 0:
        col = _by_class(g, want.icon)
    if col < 0 and not uia_only:
        col = await _which(agent, frame, g, want.icon)
    if col < 0 or uia_only and (row, col) not in g.elements:
        return None
    el = g.elements.get((row, col))
    if el is not None and el.get("enabled") is False:
        return None
    x, y = g.at(row, col)
    el = mac_roles([el])[0] if el is not None else None
    return Found(x, y, target, "ax" if el else "shapes", (time.perf_counter() - t0) * 1000, 1.0, (el or {}).get("role", ""), source=frame, element=el)


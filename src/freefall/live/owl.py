"""GUI-Owl-1.5 grounding (mPLUG, MIT): constrained points, legacy tool-call fallback.

Measured on 72 real Windows targets (bench/ground, 2026-12-17): 69% in one pass
at 0.5 s; with a second look at a native-resolution crop around the first
answer, 81% at 1.5 s, fully on the GPU (7 GB at Q6_K).
"""

from __future__ import annotations

import base64
import json
import re
from io import BytesIO

import httpx
from PIL import Image

from ..types import Frame
from . import grammars
from .crop import close_up, pixel

SYSTEM = ("For computer_use, return the centre of the requested target on a 0-999 grid. "
          "Answer with three digits for x, a space and three digits for y, or none if absent.")

FACTOR = 32  # Qwen3-VL ViT patch_size (16) * spatial_merge_size (2)
WIDTH = 1440  # best measured input width (45 * 32)
CROP = (768, 512)  # fallback native-resolution crop (24x16 tokens = 384)
CROP_CHROME = (1024, 384)  # top/bottom toolbar & ribbon band (32x12 = 384 tokens, +0.0 s)
CROP_WIDE_ROW = (1280, 384)  # horizontal card/settings row (40x12 = 480 tokens, ~+0.12 s)
_SMALL_TARGET_RE = re.compile(
    r"\b(button|icon|tab|radio|checkbox|collapse|close|swatch|color|crop|picker|outline|eraser|back|chevron|toggle|switch|slider|keep on top)\b",
    re.I,
)
_ROW_ACTION_RE = re.compile(r"\b(button|toggle|switch|chevron|setting|settings)\b", re.I)


def _snap32(v: float) -> int:
    """Snap a pixel dimension to Qwen3-VL's exact 32-pixel visual token grid."""
    return max(FACTOR, round(v / FACTOR) * FACTOR)


def _should_zoom(target: str, x: float, y: float, sw: int, sh: int) -> str | None:
    """Choose Pass-2 crop mode ('chrome', 'wide_row', 'default') or None to skip Pass 2.

    Offline-verified on 72 fresh Windows cases: skipping Pass 2 for large mid-screen
    list/menu/text targets saves ~350-400 ms average latency with zero accuracy loss.
    """
    if sw <= CROP[0] and sh <= CROP[1]:
        return None
    top_chrome = max(180, round(sh * 0.125))
    bot_chrome = max(120, round(sh * 0.085))
    if y < top_chrome or y > sh - bot_chrome:
        return "chrome"
    # Wide horizontal rows (e.g. Windows Settings cards): Pass 1 often hits row center
    # or the toggle left of a right-aligned chevron (>384 px away from the chevron or label).
    if _ROW_ACTION_RE.search(target) and x > sw * 0.35:
        return "wide_row"
    if _SMALL_TARGET_RE.search(target):
        return "default"
    return None


def _crop_rect(x: float, y: float, sw: int, sh: int, mode: str) -> tuple[int, int, int, int]:
    """Return (x0, y0, cw, ch) in native pixels, all snapped to 32 px.

    For 'wide_row' when Pass 1 lands in the right half (e.g. on a Settings toggle or
    chevron), bias the crop leftward (72% left / 28% right of x) so both the left-aligned
    row label and the right-aligned action icon stay inside the same crop.
    """
    cw_raw, ch_raw = CROP_CHROME if mode == "chrome" else (CROP_WIDE_ROW if mode == "wide_row" else CROP)
    cw, ch = min(sw, cw_raw), min(sh, ch_raw)
    if mode == "wide_row" and x > sw * 0.6:
        x0 = max(0, min(sw - cw, round(x - cw * 0.72)))
    else:
        x0 = max(0, min(sw - cw, round(x - cw / 2)))
    y0 = max(0, min(sh - ch, round(y - ch / 2)))
    return x0, y0, cw, ch


def _zoom_target(target: str) -> str:
    """Clarify Pass-2 zoomed clicks so the model centers on the control, not shortcut badges."""
    clean = target.rstrip(".")
    return f"{clean} (zoomed view: click the center of the control or icon itself, not any shortcut key badge)"


def parse(text: str) -> tuple[float, float] | None:
    """Bin centres, with legacy tool calls as a fallback."""
    text = re.sub(r"<think>.*?</think>", "", text or "", flags=re.S)
    if re.fullmatch(grammars.PAIR, text.strip()):
        x, y = text.split()
        return (int(x) + 0.5) / 1000, (int(y) + 0.5) / 1000
    for block in re.findall(r"<tool_call>\s*(.*?)\s*</tool_call>", text, flags=re.S) + [text]:
        m = re.search(r"\{.*\}", block, flags=re.S)
        if not m:
            continue
        try:
            obj = json.loads(m.group(0))
        except ValueError:
            continue
        args = obj.get("arguments", obj) if isinstance(obj, dict) else {}
        if isinstance(args, str):
            try:
                args = json.loads(args)
            except ValueError:
                continue
        if not isinstance(args, dict) or args.get("action") in ("terminate", "refusal"):
            return None
        c = args.get("coordinate")
        if isinstance(c, (list, tuple)) and len(c) >= 2:
            x, y = float(c[0]), float(c[1])
            if len(c) >= 4:
                x, y = (x + float(c[2])) / 2, (y + float(c[3])) / 2
            return min(1.0, max(0.0, x / 1000)), min(1.0, max(0.0, y / 1000))
    return None


def _url(img: Image.Image) -> str:
    # Fine detail matters for icons: high quality and no chroma subsampling.
    buf = BytesIO()
    img.save(buf, "JPEG", quality=95, subsampling=0)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode("ascii")


def body(img, target, system=SYSTEM):
    return {
        "grammar": grammars.GROUND,
        "cache_prompt": True,
        "model": "gui-owl",
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": [
                {"type": "image_url", "image_url": {"url": _url(img)}},
                {"type": "text", "text": target.rstrip(".")},
            ]},
        ],
        "temperature": 0,
        "max_tokens": 12,
    }


def first_image(full):
    sw, sh = full.size
    if sw <= WIDTH:
        return full
    return full.resize((WIDTH, _snap32(sh * WIDTH / sw)), Image.Resampling.LANCZOS)


async def ask(client, img, target, *, system=SYSTEM, observe=None):
    r = await client.post("/chat/completions", json=body(img, target, system))
    r.raise_for_status()
    data = r.json()
    if observe:
        observe(data)
    return parse(data["choices"][0]["message"].get("content") or "")


async def locate(
    client: httpx.AsyncClient, frame: Frame, target: str, *, zoom: bool = True, capture_crop=None, observe=None
) -> tuple[int, int] | None:
    with Image.open(BytesIO(frame.jpeg)) as im:
        full = im.convert("RGB")
    sw, sh = full.size
    first = await ask(client, first_image(full), target, observe=observe)
    if first is None:
        return None
    x, y = first[0] * sw, first[1] * sh
    mode = _should_zoom(target, x, y, sw, sh) if zoom else None
    if mode is not None:
        x0, y0, cw, ch = _crop_rect(x, y, sw, sh, mode)
        crop = await close_up(frame, full, (x0, y0, cw, ch), capture_crop)
        second = await ask(client, crop.image, _zoom_target(target))
        if second is not None:
            return pixel(frame, crop.project(*second))
    # Frames are in screen pixels when the client sent native size.
    return (min(frame.width - 1, round(x * frame.width / sw)), min(frame.height - 1, round(y * frame.height / sh)))

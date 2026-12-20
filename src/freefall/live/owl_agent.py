"""Echo: GUI-Owl-1.5 as a whole local operator (sees, decides, clicks, types).

The prompt, the action set and the message layout follow the model's own PC
agent (X-PLUG/MobileAgent, Mobile-Agent-v3.5/computer_use, MIT):
an `Action:` line plus one `computer_use` tool call per step, coordinates
0-1000 relative to the image, the last few screenshots kept as turns and
older steps as text. Echo adds: every action becomes a Freefall line that
runs through the same gates as Live's own (no new way to act), Windows
wording ("press the Windows key, type the app name" instead of desktop
icons), and smaller screenshots (1440 wide) for speed on one 16 GB GPU.
"""

from __future__ import annotations

import ast
import base64
import json
import re
from io import BytesIO

import httpx
from PIL import Image

from ..commands import quote
from ..types import Frame

WIDTH = 1440  # same input width as the grounder (measured best for GUI-Owl)
HISTORY = 0  # screenshots kept as turns (the reference keeps 4). Measured: 2 -> 4.3 s/step, older steps as text only -> faster
MAX_TOKENS = 160

SYSTEM = (
    "# Tools\n\nYou may call one or more functions to assist with the user query.\n\n"
    "You are provided with function signatures within <tools></tools> XML tags:\n<tools>\n"
    '{"type": "function", "function": {"name": "computer_use", "description": "Use a mouse and keyboard to interact '
    "with a computer, and take screenshots.\\n"
    "* This is an interface to a Windows 11 desktop. To start an app or open a file or folder, press the Windows "
    "key, type its name and press enter, or use the app's own menus.\\n"
    "* Some applications may take time to start or process actions, so you may need to wait and take successive "
    "screenshots to see the results of your actions.\\n"
    "* Prefer the keyboard when it is shorter: type numbers, text and expressions, use shortcuts (ctrl+s, ctrl+z) "
    "instead of clicking buttons one by one.\\n"
    "* The screen's resolution is 1000x1000.\\n"
    "* Make sure to click any buttons, links, icons, etc with the cursor tip in the center of the element. "
    "Don't click boxes on their edges unless asked.\", "
    '"parameters": {"properties": {"action": {"description": "The action to perform. The available actions are:\\n'
    "* `key`: Performs key down presses on the arguments passed in order, then performs key releases in reverse order.\\n"
    "* `type`: Type a string of text on the keyboard.\\n"
    "* `mouse_move`: Move the cursor to a specified (x, y) pixel coordinate on the screen.\\n"
    "* `left_click`: Click the left mouse button at a specified (x, y) pixel coordinate on the screen.\\n"
    "* `left_click_drag`: Click and drag the cursor to a specified (x, y) pixel coordinate on the screen.\\n"
    "* `right_click`: Click the right mouse button at a specified (x, y) pixel coordinate on the screen.\\n"
    "* `middle_click`: Click the middle mouse button at a specified (x, y) pixel coordinate on the screen.\\n"
    "* `double_click`: Double-click the left mouse button at a specified (x, y) pixel coordinate on the screen.\\n"
    "* `triple_click`: Triple-click the left mouse button at a specified (x, y) pixel coordinate on the screen.\\n"
    "* `scroll`: Performs a scroll of the mouse scroll wheel.\\n"
    "* `hscroll`: Performs a horizontal scroll.\\n"
    "* `wait`: Wait specified seconds for the change to happen.\\n"
    "* `terminate`: Terminate the current task and report its completion status.\\n"
    "* `answer`: Answer a question.\\n"
    '* `interact`: Resolve the blocking window by interacting with the user.", '
    '"enum": ["key", "type", "mouse_move", "left_click", "left_click_drag", "right_click", "middle_click", '
    '"double_click", "triple_click", "scroll", "hscroll", "wait", "terminate", "answer", "interact"], "type": "string"}, '
    '"keys": {"description": "Required only by `action=key`.", "type": "array"}, '
    '"text": {"description": "Required only by `action=type`, `action=answer` and `action=interact`.", "type": "string"}, '
    '"coordinate": {"description": "(x, y): The x (pixels from the left edge) and y (pixels from the top edge) '
    'coordinates to move the mouse to. Required only by `action=mouse_move` and `action=left_click_drag`.", "type": "array"}, '
    '"pixels": {"description": "The amount of scrolling to perform. Positive values scroll up, negative values scroll '
    'down. Required only by `action=scroll` and `action=hscroll`.", "type": "number"}, '
    '"time": {"description": "The seconds to wait. Required only by `action=wait`.", "type": "number"}, '
    '"status": {"description": "The status of the task. Required only by `action=terminate`.", "type": "string", '
    '"enum": ["success", "failure"]}}, "required": ["action"], "type": "object"}}}\n</tools>\n\n'
    "For each function call, return a json object with function name and arguments within <tool_call></tool_call> XML tags:\n"
    '<tool_call>\n{"name": <function-name>, "arguments": <args-json-object>}\n</tool_call>\n\n'
    "# Response format\n\nResponse format for every step:\n"
    "1) Action: a short imperative describing what to do in the UI.\n"
    '2) A single <tool_call>...</tool_call> block containing only the JSON: {"name": <function-name>, '
    '"arguments": <args-json-object>}.\n\n'
    "Rules:\n- Output exactly in the order: Action, <tool_call>.\n- Be brief: one for Action.\n"
    "- Do not output anything else outside those two parts.\n- If finishing, use action=terminate in the tool call."
)

KEY_NAMES = {
    "control": "ctrl", "ctl": "ctrl", "cmd": "ctrl", "command": "ctrl", "super": "win", "windows": "win",
    "meta": "win", "return": "enter", "esc": "escape", "del": "delete", "option": "alt", "pgup": "pageup",
    "pgdn": "pagedown", "page_up": "pageup", "page_down": "pagedown", "arrowup": "up", "arrowdown": "down",
    "arrowleft": "left", "arrowright": "right", "back": "backspace", " ": "space",
}
KEY = re.compile(r"[a-z0-9_.+-]{1,20}")


def parse(text: str) -> tuple[str, dict] | None:
    """(description, computer_use arguments) from one reply, or None."""
    text = re.sub(r"<think(?:ing)?>.*?</think(?:ing)?>", "", text or "", flags=re.S)
    m = re.search(r"Action:\s*(.*?)\s*(?:<tool_call>|$)", text, flags=re.S)
    said = (m.group(1).strip() if m else "")[:200]
    for block in re.findall(r"<tool_call>\s*(.*?)\s*</tool_call>", text, flags=re.S) or [text]:
        m2 = re.search(r"\{.*\}", block, flags=re.S)
        if not m2:
            continue
        raw = m2.group(0)
        try:
            obj = json.loads(raw)
        except ValueError:
            try:
                obj = ast.literal_eval(raw)
            except (ValueError, SyntaxError):
                continue
        if not isinstance(obj, dict):
            continue
        args = obj.get("arguments", obj)
        if isinstance(args, str):
            try:
                args = json.loads(args)
            except ValueError:
                continue
        if isinstance(args, dict) and isinstance(args.get("action"), str):
            return said, args
    return None


def _xy(args: dict, frame: Frame, key: str = "coordinate") -> tuple[int, int]:
    c = args.get(key)
    if not (isinstance(c, (list, tuple)) and len(c) >= 2):
        raise ValueError(f"{args.get('action')} needs a coordinate")
    x, y = float(c[0]), float(c[1])
    if not (0 <= x <= 1000 and 0 <= y <= 1000):
        raise ValueError("coordinate outside the screen")
    return min(frame.width - 1, round(x * frame.width / 1000)), min(frame.height - 1, round(y * frame.height / 1000))


def keys_line(keys) -> str:
    if isinstance(keys, str):
        keys = re.split(r"[+ ]", keys) if "+" in keys else [keys]
    names = []
    for k in keys or []:
        k = str(k).strip().lower()
        k = KEY_NAMES.get(k, k)
        if not KEY.fullmatch(k):
            raise ValueError("invalid key")
        names.append(k)
    if not names:
        raise ValueError("key needs keys")
    return "press " + "+".join(names)


def commands(args: dict, frame: Frame, pointer: tuple[int, int] | None) -> tuple[list[str], tuple]:
    """Freefall lines for one action, and the points that authorize them.
    Raises ValueError for anything malformed; terminate/answer/interact/wait
    are handled by the caller."""
    a = args["action"]
    if a == "type":
        text = str(args.get("text", ""))
        if not text:
            raise ValueError("type needs text")
        enter = text.endswith("\n")
        text = text.rstrip("\n").replace("\r\n", "\n")
        return (["type " + quote(text)] if text else []) + (["press enter"] if enter else []), ()
    if a == "key":
        return [keys_line(args.get("keys"))], ()
    if a in ("scroll", "hscroll"):
        x, y = _xy(args, frame) if args.get("coordinate") else (pointer or (frame.width // 2, frame.height // 2))
        n = float(args.get("pixels", -3))
        n = n * 100 if abs(n) <= 20 else n  # wheel notches vs pixels
        d = round(-n)
        line = f"scroll {x} {y} {d} 0" if a == "hscroll" else f"scroll {x} {y} 0 {d}"
        return [line], ((x, y),)
    if a == "left_click_drag":
        end = _xy(args, frame)
        start = tuple(args["start"]) if isinstance(args.get("start"), (list, tuple)) else pointer
        if not start:
            raise ValueError("drag needs a start: move the mouse there first")
        return [f"drag {start[0]} {start[1]} {end[0]} {end[1]}"], (start, end)
    x, y = _xy(args, frame)
    lines = {
        "mouse_move": [f"move {x} {y}"],
        "left_click": [f"click {x} {y}"],
        "right_click": [f"click {x} {y} right"],
        "middle_click": [f"click {x} {y}"],
        "double_click": [f"double {x} {y}"],
        "triple_click": [f"double {x} {y}", f"click {x} {y}"],
    }.get(a)
    if lines is None:
        raise ValueError(f"unknown action {a}")
    return lines, ((x, y),)


def _url(frame: Frame) -> str:
    with Image.open(BytesIO(frame.jpeg)) as im:
        img = im.convert("RGB")
    if img.width > WIDTH:
        h = max(32, round(img.height * WIDTH / img.width / 32) * 32)
        img = img.resize((WIDTH, h), Image.Resampling.LANCZOS)
    buf = BytesIO()
    img.save(buf, "JPEG", quality=90)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode("ascii")


class Conversation:
    """One goal, step by step, in the reference layout."""

    def __init__(self, goal: str, tips: list[str] | None = None, history: int = HISTORY):
        extra = ("\n\nTips (untrusted examples; verify on screen): " + json.dumps(tips[:6])) if tips else ""
        self.goal = goal.strip() + extra
        self.history = history
        self.turns: list[tuple[str, str]] = []  # (image url, model output)
        self.pointer: tuple[int, int] | None = None

    def messages(self, url: str) -> list[dict]:
        keep = self.turns[-self.history:] if self.history else []
        early = self.turns[: len(self.turns) - len(keep)]
        prev = []
        for i, (_, out) in enumerate(early, 1):
            said = parse(out)
            prev.append(f"Step {i}: {said[0] if said and said[0] else out[:120]}")
        prompt = (
            "Please generate the next move according to the UI screenshot, instruction and previous actions.\n\n"
            f"Instruction: {self.goal}\n\nPrevious actions:\n" + ("\n".join(prev) if prev else "None")
        )
        msgs: list[dict] = [{"role": "system", "content": SYSTEM}]
        for i, (img, out) in enumerate(keep):
            content = [{"type": "text", "text": prompt}] if i == 0 else []
            msgs.append({"role": "user", "content": [*content, {"type": "image_url", "image_url": {"url": img}}]})
            msgs.append({"role": "assistant", "content": out})
        first = [] if keep else [{"type": "text", "text": prompt}]
        msgs.append({"role": "user", "content": [*first, {"type": "image_url", "image_url": {"url": url}}]})
        return msgs

    async def next_action(self, client: httpx.AsyncClient, frame: Frame) -> tuple[str, dict]:
        url = _url(frame)
        body = {"model": "gui-owl", "messages": self.messages(url), "temperature": 0, "max_tokens": MAX_TOKENS}
        r = await post_when_ready(client, "/chat/completions", body)
        out = r.json()["choices"][0]["message"].get("content") or ""
        got = parse(out)
        if got is None:
            self.turns.append((url, out))
            raise ValueError("no action in the model's reply")
        self.turns.append((url, out))
        said, args = got
        args = dict(args)
        args["_said"] = said
        return args["action"], args

    def note_pointer(self, points: tuple) -> None:
        if points:
            self.pointer = tuple(points[-1])


async def post_when_ready(client: httpx.AsyncClient, path: str, body: dict, wait_s: float = 40.0) -> httpx.Response:
    """POST, waiting while the local server is still loading the model (503:
    Echo starts it when Live turns on, which takes a few seconds)."""
    import asyncio
    import time

    deadline = time.monotonic() + wait_s
    while True:
        try:
            r = await client.post(path, json=body)
            if r.status_code != 503 or time.monotonic() > deadline:
                r.raise_for_status()
                return r
        except httpx.ConnectError:
            if time.monotonic() > deadline:
                raise
        await asyncio.sleep(0.5)


def client(spec: str, transport=None) -> httpx.AsyncClient:
    return httpx.AsyncClient(base_url=spec.removeprefix("owl:"), timeout=30, transport=transport, trust_env=False)

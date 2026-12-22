"""Echo: a planner that runs on this PC (llama.cpp llama-server), no API key, nothing leaves the computer.

`local-planner:muse` at ECHO_LOCAL_PLANNER_URL (default http://127.0.0.1:8095/v1). What was measured on
35 recorded planner steps (2026-12-22, RX 7800 XT 16 GB): Muse 1.5 at 3 bits answers about as well as the
cloud planner, in 6-8 s a look instead of 2.5 s. The time goes into reading the prompt again, so what
stays the same in a task (request, tips) stands before the picture and is kept from the last look."""

from __future__ import annotations

import itertools
import os
import re
import time
from typing import AsyncIterator, Sequence
from urllib.parse import urlsplit

from ..config import _is_loopback
from .base import Frame, Message, ProviderError, ToolSpec
from .openai_compatible import OpenAICompatibleProvider

URL = "http://127.0.0.1:8095/v1"
# How each model wants to be asked. Muse thinks a little; Inkling does not think, and its own sampling is plain.
MUSE = {"temperature": 0.7, "top_p": 0.8, "top_k": 20, "reasoning_effort": "low",
        "chat_template_kwargs": {"reasoning_effort": "low", "enable_thinking": False}}
# 200001 is its "a new message starts" mark: without this it answers, then opens a second message and thinks in it
# until the length limit (15 of 40 recorded steps, up to 5 s each).
INKLING = {"temperature": 1.0, "top_p": 1.0, "top_k": 0, "reasoning_effort": "none", "logit_bias": [[200001, False]],
           "chat_template_kwargs": {"reasoning_effort": "none"}}
ONLY_LINES = "\n\nWrite only command lines, nothing before or between them. The first line starts at once with a command."
_COMMAND = re.compile(r"\s*(?:click|double|drag|scroll|type|press|open|wait|read|plan|check|remember|fill|paste|done|ask|fail|pc\.info|web\.read|\w+\.run|file\.)\b", re.I)

# What a planner's reply may look like (llama.cpp grammar): command lines and nothing else. Without it Inkling often
# wrote what it was about to do instead of doing it, a lost step each time (long_contacts, 2026-12-22: 10 of 24).
LINES = r"""root ::= (line "\n"){0,39} (line | stop) "\n"? END
stop ::= ("done" | "ask" | "fail") " " str
line ::= one | "fill" (" " str " " str){1,24} | "press " [^"\n]{1,40} | ("click" | "double") " " at | "drag " at " " at | scroll | wait | read | "check " num | file | "web.read" (" " str){1,9} | script | "pc.info" | "echo.update" | ("note." ("show" | "update" | "hide") " {" | "premiere.timeline ") [^\n]+
one ::= ("open" | "type" | "paste" | "plan" | "remember" | "menu") " " str
scroll ::= "scroll " (at " ")? ("up" | "down" | "left" | "right") (" " num)?
wait ::= "wait" (" for " str | " gone " str)? (" " num)?
read ::= "read" (" each" (" " str){1,7} | " " str)?
file ::= "file.undo" | "file." ("mkdir" | "write" | "move" | "copy" | "rename" | "list" | "read" | "find" | "zip" | "unzip") (" " str){1,20}
script ::= ("python" | "blender" | "photoshop" | "aftereffects") ".run" (" " str){1,4}
at ::= "@" str | num " " num
num ::= [0-9]{1,4}
str ::= "\"" ([^"\\\n] | "\\" [^\n])+ "\"" """


def lines_without(prompt: str) -> str:
    """LINES, without the looking commands Echo says were run again and again: a small model repeats them anyway
    (the same file.read 16 times in long_contacts, 2026-12-22). Only while it is also what the step just before did: after
    anything else it may look again (long3_form needed its file on every page). Clicking and typing always stay."""
    said = re.search(r"You already ran these again and again; do something else: (.*)", prompt)
    before = prompt[:said.start()] if said else ""
    last = before[max((m.start() for m in re.finditer(r"(?m)^\d+\. ", before)), default=0):]
    g = LINES
    for verb in set(re.findall(r"\[(file\.(?:read|list|find)|web\.read|read|open|python\.run) ?", said[1])) if said else ():
        if not re.search(r"[\[/] ?%s\b" % re.escape(verb), last):
            continue
        if verb.startswith("file."):
            g = re.sub(r'(?m)^(file ::= .*)"%s" \| ' % verb[5:], r"\1", g)
        elif verb == "web.read":
            g = g.replace(' "web.read" (" " str){1,9} |', "")
        elif verb == "read":
            g = g.replace("| wait | read |", "| wait |")
        else:
            g = g.replace('"%s" | ' % verb.split(".")[0], "", 1)
    return g


_ids = itertools.count()
_reading: dict[int, float] = {}  # requests whose answer has not begun, and since when


def reading() -> bool:
    """A planner on this PC reads its screen: the live stream leaves the card to it (omnistream.run)."""
    return any(time.monotonic() - t < 30 for t in _reading.values())


class LocalPlannerProvider(OpenAICompatibleProvider):
    vendor = "local-planner"
    slow = True  # the first words take seconds: no short time limit

    def payload(self, messages: list[Message], images: Sequence[Frame], max_tokens: int) -> dict:
        p = super().payload(messages, images, max_tokens)
        for m in p["messages"]:
            if m["role"] == "system" and isinstance(m["content"], str) and "JSON" not in m["content"][:200]:
                m["content"] += ONLY_LINES
        parts = p["messages"][-1]["content"]
        if isinstance(parts, list) and len(parts) == 2 and parts[1]["type"] == "text":
            cut = re.search(r"\n\n(?=In front: |On screen \(|Your plan \(|Your notes \(|Done so far:)", parts[1]["text"])
            if cut:
                text = parts[1]["text"]
                p["messages"][-1]["content"] = [{"type": "text", "text": text[:cut.start()]}, parts[0], {"type": "text", "text": text[cut.end():]}]
        p.pop("stream_options", None)
        if any(m["role"] == "system" and '\ndone "' in str(m["content"]) for m in p["messages"]):  # the planner, not a yes/no question
            p["grammar"] = lines_without(str(p["messages"][-1]["content"])).replace("END", "<[200010]>?" if "inkling" in self.model.lower() else "")  # its own end mark
        p.update(max_tokens=min(max_tokens, 2500), **(INKLING if "inkling" in self.model.lower() else MUSE))
        return p

    async def stream(self, messages: list[Message], *, images: Sequence[Frame] = (), tools: Sequence[ToolSpec] = (),
                     max_tokens: int = 800) -> AsyncIterator[str]:
        line, me = "", next(_ids)
        _reading[me] = time.monotonic()
        try:
            async for piece in super().stream(messages, images=images, tools=tools, max_tokens=max_tokens):
                _reading.pop(me, None)
                # Its note to the user and its command lines are two messages, and the server glues them together:
                # "Opening Paint.open "Paint"". A sentence goes on with a space, a command line does not.
                # One word with a dot is no sentence but a command being written: "file." + "list".
                if line[-1:] in (".", "!", "?", "…", ":") and " " in line.strip() and piece[:1].islower() and not _COMMAND.match(line):
                    yield "\n"
                    line = ""
                yield piece
                line = (line + piece).rsplit("\n", 1)[-1][:2000]
        finally:
            _reading.pop(me, None)


def create(model: str, config) -> LocalPlannerProvider:
    url = os.environ.get("ECHO_LOCAL_PLANNER_URL", URL)
    if not _is_loopback(urlsplit(url).hostname):
        raise ProviderError("the local planner answers on this PC only")
    return LocalPlannerProvider(model, None, url)

"""Echo: what was asked just before, for a request that points back at it ("make it bigger", "the same for the other one",
"what did you do?"). 2026-12-23: "So what have we done so far?" was answered with what another app's window showed, because
the planner only ever saw the one request.

Kept in memory only, for one session, a few requests and a quarter of an hour. A request that stands on its own gets
nothing: old words would only draw the planner back to an old task."""
from __future__ import annotations

import re
import time
from collections import deque

KEEP, FRESH_S = 4, 15 * 60

_BACK = re.compile(
    r"\b(?:it|its|that|this|them|those|these|they|one|ones|again|same|other|others|another|also|too|as well|instead|else|more|less|"
    r"undo|redo|back|previous|earlier|before|last|just now|so far|already|continue|keep going|go on|actually|wrong|not what|"
    r"(?:did|have|had|were) (?:you|we|i)|you (?:did|just|said|made|put|sent|saved|wrote|opened)|"
    r"eso|esto|ese|esa|esos|esas|este|esta|lo|los|las|le|otra vez|de nuevo|mismo|misma|otro|otra|otros|otras|tambi[eé]n|adem[aá]s|m[aá]s|menos|"
    r"deshaz|antes|anterior|hiciste|has hecho|hemos hecho|dijiste|"
    r"es|das|noch|nochmal|wieder|auch|andere[nrs]?|encore|aussi|autres?|m[eê]me|de novo|tamb[eé]m|outr[oa]s?)\b|"
    r"\w{3,}(?:lo|la|los|las)\b(?=[\s.,!?]*$)", re.I)
_PAST = re.compile(r"\b(?:what|which|where|when|how many|why)\b.{0,40}\b(?:did|have|had|was|were)\b.{0,12}\b(?:you|we|i)\b|\bso far\b|\bdid you\b|"
                   r"\bqu[eé]\b.{0,30}\b(?:hiciste|has hecho|hemos hecho|dijiste|ped[ií])\b", re.I)


def points_back(request: str) -> bool:
    """Does the request need what came before it to be understood? A few words alone ("Bigger.", "The blue one") do too."""
    words = re.findall(r"\w+", request)
    return 0 < len(words) <= 3 or bool(_BACK.search(request[:400]))


def _cut(s: str, n: int) -> str:
    s = " ".join(str(s or "").split()).replace("<<<", "").replace(">>>", "")
    return s if len(s) <= n else f"{s[:n * 3 // 5].rstrip()} ... {s[-(n * 2 // 5):].lstrip()}"


class Talk:
    def __init__(self) -> None:
        self.kept: deque = deque(maxlen=KEEP)

    def note(self, request: str, said: str = "", steps=(), now: float | None = None) -> None:
        request = request.split("\n", 1)[0].strip()
        if request and re.search(r"\w", request):
            self.kept.append({"asked": request, "said": said, "steps": list(steps)[-2:], "t": time.monotonic() if now is None else now})

    def forget(self) -> None:
        self.kept.clear()

    def before(self, request: str, now: float | None = None, always: bool = False) -> str:
        """What the planner is told of it, "" when the request stands on its own."""
        if not (always or points_back(request)):
            return ""
        now = time.monotonic() if now is None else now
        kept = [k for k in self.kept if now - k["t"] <= FRESH_S]
        if kept and not kept[-1]["said"] and kept[-1]["asked"] == request.strip():
            kept.pop()  # this very request, opened twice
        if not kept:
            return "Nothing was asked of Echo before this. What other windows show is not Echo's work." if _PAST.search(request) else ""
        out = []
        for k in kept[-3:]:
            newest = k is kept[-1]
            line = f'- "{_cut(k["asked"], 220 if newest else 120)}"'
            if newest and k["steps"]:
                line += f" | Echo's last steps: {' / '.join(_cut(s, 220) for s in k['steps'])}"
            if k["said"]:
                line += f' | Echo said: "{_cut(k["said"], 200 if newest else 90)}"'
            out.append(line)
        return ("Asked before this one, oldest first (over: never do any of it again by yourself. Only for understanding words like \"it\" or "
                "\"the same\" in the request, and for questions about what Echo did):\n" + "\n".join(out))

"""Whole-answer llama.cpp GBNF. Keep the regex fallback on untrusted replies."""

import re

# ggml-org/llama.cpp grammars/README.md: bounded repeats instead of chains of optionals.
XY = r'[0-9]{3} " " [0-9]{3}'
TEXT = r'[^\x00-\x1f\x7f-\x9f|\u2028\u2029]{1,200}'
GROUND = f'root ::= "none" | {XY}'
CHECK = 'root ::= "yes" | "no"'
NEXT = f"""root ::= point | drag | input | scroll | "done"
point ::= ("click" | "double click" | "right click" | "move mouse") ": " text " | " xy
drag ::= "drag: " text " | " xy " to " xy
input ::= ("type" | "key") ": " text
scroll ::= "scroll: " ("up" | "down")
text ::= {TEXT}
xy ::= {XY}"""

# Same character classes as GBNF. Tests compare against the expanded grammar.
PAIR = XY.replace(' " " ', " ")
ACTION = re.compile(
    rf"(?:(?:click|double click|right click|move mouse): {TEXT} \| {PAIR}"
    rf"|drag: {TEXT} \| {PAIR} to {PAIR}|(?:type|key): {TEXT}|scroll: (?:up|down)|done)"
)

"""Echo 1.0.4 vs 1.0.3 on the same real tasks, and Echo's click model vs other open models.
usage: release_104.py <matrix log of bench/run_matrix.sh>  -> echo-1.0.4.png"""
import re
import sys
from pathlib import Path

from PIL import Image, ImageDraw

import bench_grid as g

S, OUT = g.S, Path(__file__).with_name("echo-1.0.4.png")
NAMES = {"calc": "Add numbers in Calculator", "folder": "Make a folder", "eiffel": "Look up a fact online",
         "currency": "Convert dollars to euros", "releases": "Find a GitHub page", "display": "Open display settings",
         "waa_calc_to_notepad": "Calculator to Notepad, save", "obs_video_specs": "Read OBS video settings",
         "waa20_fe_02": "Sort files into a folder", "waa20_paint_03": "Resize a Paint canvas",
         "ps_canvas_undo": "Photoshop canvas, export"}


def read(log):
    runs = {}
    for line in Path(log).read_text(encoding="utf-8", errors="replace").splitlines():
        m = re.match(r"(v103|stream)-new \| [\d:]+ \| (\w+) \| live \| (\w+) \| ([\d.]*) \|", line)
        if m:
            runs.setdefault((m[2], m[1]), []).append(float(m[4]) if m[3] == "OK" else None)
    return runs


def mean(xs):
    ok = [x for x in xs if x is not None]
    return sum(ok) / len(ok) if ok else None


def bar(img, d, x, y, w, h, echo):
    w = max(int(w), 3 * S)
    if echo:
        img.paste(g.gradient_bar(w, h).rotate(90, expand=True).resize((w, h)), (x, y), g.rounded_mask(w, h, 4 * S))
    else:
        d.rounded_rectangle([x, y, x + w, y + h], 4 * S, fill=g.GREYS[0])


def main(log):
    runs = read(log)
    tasks = [t for t in NAMES if (t, "v103") in runs and (t, "stream") in runs]
    both = [t for t in tasks if None not in runs[t, "v103"] + runs[t, "stream"]]
    old, new = (sum(mean(runs[t, v]) for t in both) for v in ("v103", "stream"))
    done = {v: (sum(x is not None for t in tasks for x in runs[t, v]), sum(len(runs[t, v]) for t in tasks)) for v in ("v103", "stream")}
    print(f"{len(both)} tasks both always finished: {old:.1f} s -> {new:.1f} s, {100 * (1 - new / old):.0f}% less time, {old / new:.2f}x; done {done}")
    W, H, pad = 1600 * S, 900 * S, 56 * S
    img = Image.new("RGB", (W, H), (255, 255, 255))
    d = ImageDraw.Draw(img)
    F = g.font
    d.text((pad, 34 * S), "Echo 1.0.4", font=F(g.FONT_B, 36), fill=g.INK)
    d.text((pad + 206 * S, 51 * S), "voice-controlled AI agent for Windows, free and open source", font=F(g.FONT, 18), fill=g.SUB)
    # left: seconds per task
    x, y, pw = pad, 118 * S, 830 * S
    d.text((x, y), "Seconds per task: new Echo vs old Echo", font=F(g.FONT_B, 23), fill=g.INK)
    sub = f"{len(both)} tasks together: {old:.0f} s before, {new:.0f} s now ({100 * (1 - new / old):.0f}% less time)"
    d.text((x, y + 34 * S), sub, font=F(g.FONT_SB, 17), fill=g.PURPLE)
    ly = y + 66 * S
    bar(img, d, x, ly + 4 * S, 16 * S, 14 * S, True)
    d.text((x + 24 * S, ly), "Echo 1.0.4", font=F(g.FONT_SB, 14), fill=g.INK)
    bar(img, d, x + 120 * S, ly + 4 * S, 16 * S, 14 * S, False)
    d.text((x + 144 * S, ly), "Echo 1.0.3", font=F(g.FONT, 14), fill=g.SUB)
    d.text((x + 240 * S, ly), "Shorter is better", font=F(g.FONT, 14), fill=g.SUB)
    order = sorted(tasks, key=lambda t: mean(runs[t, "stream"]) or 0)
    top, bottom, lab = y + 98 * S, H - 84 * S, 236 * S
    row = (bottom - top) / len(order)
    vmax = max(mean(runs[t, v]) or 0 for t in order for v in ("v103", "stream"))
    for i, t in enumerate(order):
        cy = top + row * (i + 0.5)
        d.text((x, cy - 11 * S), NAMES[t], font=F(g.FONT, 15), fill=g.INK)
        bh = int(row * 0.34)
        for v, by in (("stream", cy - bh - S), ("v103", cy + S)):
            echo, m, bad = v == "stream", mean(runs[t, v]), runs[t, v].count(None)
            w = (pw - lab - 150 * S) * m / vmax if m else 0
            if m:
                bar(img, d, x + lab, int(by), w, bh, echo)
            text = (f"{m:.1f} s" if m else "") + (f"{'  ' if m else ''}failed {bad} of {len(runs[t, v])}" if bad else "")
            d.text((x + lab + w + 8 * S, by + bh / 2 - 10 * S), text, font=F(g.FONT_SB if echo else g.FONT, 13), fill=g.INK if echo else g.SUB)
    # right: click accuracy against other models
    x2, pw2 = pad + 890 * S, 598 * S
    d.line([(x2 - 34 * S, y), (x2 - 34 * S, H - 84 * S)], fill=g.LINE, width=S)
    d.text((x2, y), "Clicks on the right spot", font=F(g.FONT_B, 23), fill=g.INK)
    d.text((x2, y + 34 * S), "Echo's own vision model vs others, same 72 Windows targets", font=F(g.FONT, 16), fill=g.SUB)
    d.text((x2, ly), "Longer is better", font=F(g.FONT, 14), fill=g.SUB)
    row = (bottom - top) / len(g.MODELS)
    for i, (label, acc, _, echo) in enumerate(g.MODELS):
        cy, bh = top + row * (i + 0.5), int(row * 0.42)
        d.text((x2, cy - 11 * S), label, font=F(g.FONT_B if echo else g.FONT, 15), fill=g.INK)
        w = (pw2 - 200 * S - 70 * S) * acc / 100
        bar(img, d, x2 + 200 * S, int(cy - bh / 2), w, bh, echo)
        d.text((x2 + 200 * S + w + 8 * S, cy - 11 * S), f"{acc:.1f}%", font=F(g.FONT_B if echo else g.FONT, 15), fill=g.INK if echo else g.SUB)
    n = len(runs[tasks[0], "stream"])
    note = (f"Measured on one PC (Ryzen 5 7600, RX 7800 XT), {n} runs per version, each starting with nothing learned; average of finished runs. "
            "Tasks one version failed are not in the total.")
    d.text((pad, H - 56 * S), note, font=F(g.FONT, 13), fill=(110, 112, 122))
    img.resize((W // S, H // S), Image.LANCZOS).save(OUT, optimize=True)


if __name__ == "__main__":
    main(sys.argv[1])

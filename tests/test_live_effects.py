"""Echo job 4: pointer effect check, key bursts, Holo confidence and conditional zoom."""
import asyncio
import io
import json

import httpx
from PIL import Image, ImageDraw

from freefall.live import holo
from freefall.live.agent import key_burst, pointer_effect
from freefall.live.resolve import HoloGrounder
from freefall.types import Frame


def frame(draw_box=None, size=(2560, 1440)):
    im = Image.new("RGB", size, (30, 30, 30))
    if draw_box:
        ImageDraw.Draw(im).rectangle(draw_box, fill=(240, 240, 240))
    b = io.BytesIO(); im.save(b, "JPEG", quality=90)
    return Frame(b.getvalue(), size[0], size[1], 0.0)


def test_pointer_effect_sees_change_near_the_click_and_none_when_static():
    before = frame()
    assert pointer_effect(before, frame(), 500, 500) == {"changed": False, "near_point": False}
    near = pointer_effect(before, frame((480, 480, 540, 540)), 500, 500)
    assert near == {"changed": True, "near_point": True}
    far = pointer_effect(before, frame((1800, 900, 2200, 1200)), 500, 500)
    assert far["changed"] is True and far["near_point"] is False
    assert pointer_effect(before, frame(size=(1920, 1080)), 10, 10) is None


def test_key_burst_only_for_multi_key_batches():
    assert key_burst(["press left", "press up", "press right"])
    assert not key_burst(["press left"])
    assert not key_burst(['click @"Play"', "press enter"])


def test_coordinate_confidence_uses_the_weakest_digit():
    toks = ['{"', 'x', '":', ' 5', '12', ', "', 'y', '":', ' 3', '40', '}']
    lps = [0, 0, 0, -0.01, -0.9, 0, 0, 0, -0.02, -0.05, 0]
    choice = {"logprobs": {"content": [{"token": t, "logprob": l} for t, l in zip(toks, lps)]}}
    c = holo.coordinate_confidence(choice, {"x": 512, "y": 340})
    assert abs(c - 2.718281828 ** -0.9) < 1e-6
    assert holo.coordinate_confidence({}, {"x": 1, "y": 2}) is None


def _transport(answers, seen):
    def handler(request):
        body = json.loads(request.content)
        seen.append(body)
        x, y, lp = answers[len(seen) - 1]
        args = json.dumps({"element": "Eraser button", "x": x, "y": y})
        toks = ['{"', 'x', '":', f" {x}", ', "', 'y', '":', f" {y}", '}']
        return httpx.Response(200, json={"choices": [{
            "message": {"tool_calls": [{"function": {"name": "click", "arguments": args}}]},
            "logprobs": {"content": [{"token": t, "logprob": (lp if t.strip().isdigit() else 0.0)} for t in toks]}}]})
    return httpx.MockTransport(handler)


def test_zoom_runs_only_when_unsure_or_small():
    big = frame()
    seen = []
    g = HoloGrounder("holo:http://x/v1", transport=_transport([(500, 500, -0.01)], seen))
    assert asyncio.run(g.locate("Save button", big)) == (1280, 720)
    assert len(seen) == 1 and seen[0]["logprobs"] is True
    seen = []
    g = HoloGrounder("holo:http://x/v1", transport=_transport([(500, 500, -2.0), (500, 500, -0.01)], seen))
    x, y = asyncio.run(g.locate("Save button", big))
    assert len(seen) == 2 and (x, y) == (640 + 640, 360 + 360)  # crop centred on the first point
    seen = []
    g = HoloGrounder("holo:http://x/v1", transport=_transport([(500, 500, -0.01), (0, 0, -0.01)], seen))
    assert asyncio.run(g.locate("eraser icon", big)) == (640, 360)  # small target: zoomed, crop origin
    seen = []
    g = HoloGrounder("holo:http://x/v1", transport=_transport([(500, 500, -2.0)], seen), zoom=False)
    asyncio.run(g.locate("Save button", big))
    assert len(seen) == 1


def test_owl_parses_official_tool_calls_and_zooms_on_the_native_crop():
    from freefall.live import owl
    from freefall.live.resolve import OwlGrounder

    assert owl.parse('<tool_call>\n{"name": "computer_use", "arguments": {"action": "left_click", "coordinate": [500, 250]}}\n</tool_call>') == (0.5, 0.25)
    assert owl.parse('{"name":"computer_use","arguments":{"action":"terminate","status":"failure"}}') is None
    assert owl.parse("no idea") is None
    sizes = []

    def handler(request):
        body = json.loads(request.content)
        assert body["messages"][0]["role"] == "system" and "computer_use" in body["messages"][0]["content"]
        url = body["messages"][1]["content"][0]["image_url"]["url"]
        im = Image.open(io.BytesIO(__import__("base64").b64decode(url.split(",", 1)[1])))
        sizes.append(im.size)
        c = [500, 500]
        return httpx.Response(200, json={"choices": [{"message": {"content":
            '<tool_call>{"name":"computer_use","arguments":{"action":"left_click","coordinate":%s}}</tool_call>' % c}}]})

    g = OwlGrounder("owl:http://x/v1", transport=httpx.MockTransport(handler))
    assert asyncio.run(g.locate("Save button", frame())) == (1280, 720)
    assert sizes == [(1440, 800), (1280, 384)]  # 32-px grid; a "button" right of centre gets the wide-row crop


def test_drive_paths_are_folders_not_link_schemes():
    from freefall.open_links import instant_link, link_error

    for path in (r"C:\Users\Owner\Documents", "D:/Videos"):
        assert link_error(path) is None and instant_link(path) is None
    for refused in ("shell:Personal", "file:///C:/x", "c:evil", "ms-settings:display;x"):
        assert link_error(refused)


def _resolver(cands_seq, choose_result, ground_delay=0.4, choose_delay=0.4):
    import time as _t
    from freefall.live.resolve import Resolver

    calls = {"ground": 0, "cancelled": 0}

    class G:
        name = "stub"

        async def locate(self, target, frame):
            calls["ground"] += 1
            try:
                await asyncio.sleep(ground_delay)
            except asyncio.CancelledError:
                calls["cancelled"] += 1
                raise
            return (5, 5)

    seq = iter(cands_seq)
    last = [None]

    async def query():
        last[0] = next(seq, last[0])
        return last[0]

    r = Resolver(query, G(), lambda: frame(size=(64, 64)), chooser=object())

    async def choose(target, cands):
        await asyncio.sleep(choose_delay)
        return choose_result

    r._choose = choose
    return r, calls, _t


def test_grounder_runs_in_parallel_with_the_choice_question():
    cands = [{"role": "button", "title": "Other", "x": 1, "y": 1, "w": 5, "h": 5}]
    r, calls, t = _resolver([cands, cands], None)
    t0 = t.perf_counter()
    f = asyncio.run(r.find("Export frame", wait_s=0.6))
    took = t.perf_counter() - t0
    assert f is not None and f.via.startswith("grounder") and (f.x, f.y) == (5, 5)
    assert calls["ground"] == 1 and took < 0.75, took  # was choice 0.4 + retry 0.25 + grounder 0.4


def test_an_ax_choice_cancels_the_early_grounder():
    cands = [{"role": "button", "title": "Other", "x": 1, "y": 1, "w": 5, "h": 5}]
    r, calls, _ = _resolver([cands], cands[0], ground_delay=2.0, choose_delay=0.1)
    f = asyncio.run(r.find("Export frame", wait_s=0.6))
    assert f is not None and f.via == "ax+choice"
    assert calls["cancelled"] == 1


def test_a_changed_screen_drops_the_early_answer():
    a = [{"role": "button", "title": "Other", "x": 1, "y": 1, "w": 5, "h": 5}]
    b = [{"role": "button", "title": "Menu item", "x": 9, "y": 9, "w": 5, "h": 5}]
    r, calls, _ = _resolver([a, b, b], None, ground_delay=0.1, choose_delay=0.05)
    f = asyncio.run(r.find("Export frame", wait_s=0.6))
    assert f is not None and calls["ground"] == 2


def test_stream_sized_holo_and_owl_use_native_detail_or_fall_back():
    import base64

    from freefall.live.crop import Crop
    from freefall.live.resolve import OwlGrounder

    source = frame(size=(1280, 720))
    source.meta.update(region=[-1920, -50, 1920, 1080], scale=2 / 3)
    requested = []

    async def capture(f, rect):
        assert f is source
        requested.append(rect)
        native = tuple(v * 3 // 2 for v in rect)
        return Crop(Image.new("RGB", native[2:], "red"), native, (1920, 1080))

    def image_size(body):
        content = body["messages"][-1]["content"]
        url = next(c["image_url"]["url"] for c in content if c["type"] == "image_url")
        with Image.open(io.BytesIO(base64.b64decode(url.split(",")[1]))) as im:
            return im.size

    seen = []
    g = HoloGrounder("holo:http://x/v1", transport=_transport([(500, 500, -0.01), (250, 750, -0.01)], seen))
    g.capture_crop = capture
    assert asyncio.run(g.locate("tiny icon", source)) == (448, 488)
    assert requested == [(256, 104, 768, 512)]
    assert image_size(seen[1]) == (1152, 768)

    def serve(request):
        seen.append(json.loads(request.content))
        answer = {"coordinate": [500, 500] if len(seen) == 1 else [250, 750]}
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(answer)}}]})

    async def stale(f, rect):
        return None

    g = OwlGrounder("owl:http://x/v1", transport=httpx.MockTransport(serve))
    for get, size in ((capture, (1152, 768)), (stale, (768, 512))):
        seen.clear()
        g.capture_crop = get
        assert asyncio.run(g.locate("tiny icon", source)) == (448, 488)
        assert image_size(seen[1]) == size


def test_blinking_caret_alone_does_not_confirm_click():
    before = frame()
    assert not pointer_effect(before, frame((500, 500, 501, 527)), 500, 500)["changed"]
    assert pointer_effect(before, frame((500, 500, 508, 527)), 500, 500)["changed"]

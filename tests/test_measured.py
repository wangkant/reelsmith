"""What code measures in a film's drawings and frames: clothes that change colour, a ghost or see-through drawing, a
thing whose size against people jumps in a drawing of several, the share of the frame a shot uses, and a drawing
that runs past the safe area. Thresholds were calibrated on a real film's drawings (see measure.py)."""
import json
import os
import re
from types import SimpleNamespace

from PIL import Image, ImageDraw

from reelsmith import measure as M
from reelsmith import picplan as P
from reelsmith import refine as F
from reelsmith import story as S
from reelsmith.profiles import DOUYIN

INK = (15, 15, 15, 255)
WHITE = (254, 254, 254, 255)
GREY = (205, 205, 205, 255)
RED = (195, 80, 58, 255)
ORANGE = (223, 150, 63, 255)


def figure(d, x, y, h, robe, cap=RED, open_robe=False, hips=False):
    """A stick person as the look draws them: cap, round white face, a filled robe, stick legs; x = the middle."""
    r = 0.11 * h
    d.ellipse([x - r, y, x + r, y + 2 * r], fill=WHITE, outline=INK, width=max(3, round(h / 90)))
    d.ellipse([x - 0.4 * r, y + 0.8 * r, x - 0.2 * r, y + r], fill=INK)
    d.ellipse([x + 0.2 * r, y + 0.8 * r, x + 0.4 * r, y + r], fill=INK)
    d.chord([x - 1.1 * r, y - 0.35 * r, x + 1.1 * r, y + 0.9 * r], 180, 360, fill=cap, outline=INK, width=4)
    top, bot = y + 2.3 * r, y + 0.62 * h
    w = 0.16 * h
    poly = [(x - 0.7 * w, top), (x + 0.7 * w, top), (x + w, bot), (x - w, bot)]
    d.polygon(poly, fill=None if open_robe else robe, outline=INK, width=max(4, round(h / 80)))
    if hips:
        # hands on hips: the arms make a thin loop with the body
        for s in (-1, 1):
            d.line([(x + s * 0.7 * w, top + 0.1 * h), (x + s * 1.5 * w, top + 0.16 * h), (x + s * 0.8 * w, top + 0.24 * h)],
                   fill=INK, width=6)
    for s in (-1, 1):
        d.line([(x + s * 0.4 * w, bot), (x + s * 0.5 * w, y + 0.97 * h)], fill=INK, width=8)
        d.ellipse([x + s * 0.5 * w - 14, y + 0.97 * h - 6, x + s * 0.5 * w + 14, y + 0.97 * h + 8], fill=WHITE,
                  outline=INK, width=4)


def block(d, x0, y0, x1, y1):
    """A rough white marble block with cracks and an ochre foot, as a thing beside people."""
    d.rectangle([x0, y0, x1, y1], fill=WHITE, outline=INK, width=8)
    h = y1 - y0
    for k in range(1, 6):
        d.line([(x0 + 10, y0 + k * h / 6), (x1 - 10, y0 + k * h / 6 - 30)], fill=INK, width=3)
    d.rectangle([x0 + 6, y1 - 0.12 * h, x1 - 6, y1 - 6], fill=ORANGE)


def cutout(path, size, *people, thing=None, ghost=False):
    im = Image.new("RGBA", size, (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    if thing:
        block(d, *thing)
    for p in people:
        figure(d, **p)
    if ghost:
        # a second cap drawn faded beside the first: the doubled outline a bad drawing has
        p = people[0]
        layer = Image.new("RGBA", size, (0, 0, 0, 0))
        r = 0.11 * p["h"]
        ImageDraw.Draw(layer).chord([p["x"] - 1.1 * r - 40, p["y"] - 0.35 * r - 10, p["x"] + 1.1 * r - 40,
                                     p["y"] + 0.9 * r - 10], 180, 360, fill=(195, 80, 58, 110))
        ImageDraw.Draw(layer).ellipse([p["x"] - r + 50, p["y"] + 20, p["x"] + r + 50, p["y"] + 2 * r + 20],
                                      outline=(80, 80, 80, 120), width=26)
        im = Image.alpha_composite(layer, im)
    im.save(path)
    return path


def sheet(path, robe):
    """A model sheet on white paper: the person four times, no alpha."""
    im = Image.new("RGB", (1620, 1080), (254, 254, 254))
    d = ImageDraw.Draw(im)
    for k in range(4):
        figure(d, x=200 + 405 * k, y=200, h=700, robe=robe[:3] if len(robe) == 4 else robe)
    im.save(path)
    return path


def lone(path, robe, **kw):
    return cutout(path, (500, 1000), dict(x=250, y=40, h=920, robe=robe, **kw))


# ------------------------------------------------------------------ clothes colour
def test_clothes_that_leave_a_persons_words_are_found_and_repainted_the_lead_never(tmp_path):
    files = {
        "boss_sheet": sheet(tmp_path / "boss_sheet.png", WHITE),           # words say grey, sheet drawn white
        "boss_points": lone(tmp_path / "boss_points.png", WHITE),
        "boss_taps": lone(tmp_path / "boss_taps.png", GREY),
        "lead_sheet": sheet(tmp_path / "lead_sheet.png", RED),
        "lead_walks": lone(tmp_path / "lead_walks.png", RED),
        "lead_hips": lone(tmp_path / "lead_hips.png", ORANGE, hips=True),  # ochre next to red: one look
    }
    story = {"cast": {
        "boss": {"who": "a works foreman, a stout man with a short beard, a grey tunic and a flat red cap",
                 "poses": ["points", "taps"]},
        "lead": {"who": "a young sculptor, a leather apron over a short belted ochre tunic", "lead": True,
                 "poses": ["walks", "hips"]}}}
    old = os.stat(files["boss_sheet"]).st_mtime_ns
    found = M.findings(story, lambda aid: files.get(aid))
    assert set(found) == {"boss_sheet", "boss_points"}, found
    assert "white" in found["boss_points"]["what"] and "grey" in found["boss_points"]["fix"]
    assert found["boss_sheet"]["mend"] == [("paint", "grey", None, True)]
    for aid, f in found.items():
        assert M.mend(files[aid], f["mend"], f.get("pair"), f.get("avoid"))
    assert M.findings(story, lambda aid: files.get(aid)) == {}
    assert M.sheet_clothes(files["boss_sheet"]) == "grey"
    # a model sheet mended keeps its time: drawings made from it stay newer than it
    assert os.stat(files["boss_sheet"]).st_mtime_ns == old
    # the face, the cap and the lines are left as drawn
    with Image.open(files["boss_points"]) as im:
        assert im.getpixel((250, 100))[:3] == WHITE[:3]


def test_a_pair_and_a_group_are_held_to_each_persons_colour(tmp_path):
    files = {"boss_sheet": sheet(tmp_path / "boss_sheet.png", GREY), "lead_sheet": sheet(tmp_path / "lead_sheet.png", RED)}
    files["pair1_pulls"] = cutout(tmp_path / "pair1_pulls.png", (1000, 900),
                                  dict(x=260, y=40, h=820, robe=WHITE), dict(x=740, y=40, h=820, robe=RED))
    files["crowd_round"] = cutout(tmp_path / "crowd_round.png", (1200, 900), dict(x=200, y=40, h=820, robe=GREY),
                                  dict(x=600, y=60, h=800, robe=RED), dict(x=1000, y=50, h=810, robe=GREY))
    files["crowd_turn"] = cutout(tmp_path / "crowd_turn.png", (1200, 900), dict(x=200, y=40, h=820, robe=WHITE),
                                 dict(x=600, y=60, h=800, robe=RED), dict(x=1000, y=50, h=810, robe=WHITE))
    story = {"cast": {
        "boss": {"who": "a foreman in a grey tunic", "poses": []},
        "lead": {"who": "a sculptor in a red tunic", "poses": []},
        "pair1": {"who": "", "pair": ["boss", "lead"], "poses": ["pulls"]},
        "crowd": {"who": "painters: a tall man in a long grey robe, a man in a red cap and tunic, an old man in a "
                         "grey robe", "group": 3, "poses": ["round", "turn"]}}}
    found = M.findings(story, lambda aid: files.get(aid))
    assert set(found) == {"pair1_pulls", "crowd_turn"}, found
    assert "boss wears white" in found["pair1_pulls"]["what"]
    # the pair is repainted on the left side only; the group is drawn again with the fix
    assert found["pair1_pulls"]["mend"] == [("paint", None, (0,), False)] and "mend" not in found["crowd_turn"]
    assert M.mend(files["pair1_pulls"], found["pair1_pulls"]["mend"], found["pair1_pulls"]["pair"])
    assert [g["cls"] for g in M.clothes(files["pair1_pulls"], 2)] == ["grey", "red"]


def held(path, frame=True):
    """A grey-robed person holding a gilt frame over the chest, or a pane of clear glass in front of the body."""
    im = Image.new("RGBA", (500, 1000), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    figure(d, x=250, y=40, h=920, robe=GREY)
    if frame:
        d.rectangle([110, 300, 390, 620], fill=ORANGE, outline=INK, width=8)
        d.rectangle([160, 350, 340, 570], fill=(120, 150, 200, 255), outline=INK, width=6)
        im.save(path)
        return path
    pane = Image.new("RGBA", im.size, (0, 0, 0, 0))
    ImageDraw.Draw(pane).rectangle([40, 120, 460, 900], outline=INK, width=8)
    im.alpha_composite(pane)
    # the glass is clear: everything inside the pane but the person is cut away
    clear = Image.new("L", im.size, 0)
    ImageDraw.Draw(clear).rectangle([48, 128, 452, 892], fill=255)
    a = im.getchannel("A")
    body = a.point(lambda v: 255 if v else 0)
    im.putalpha(Image.composite(body, a, clear))
    im.save(path)
    return path


def test_a_held_frame_or_pane_is_never_painted_or_filled_and_an_unnamed_one_is_asked(tmp_path):
    files = {"perugia_sheet": sheet(tmp_path / "ps.png", GREY), "painting": cutout(tmp_path / "painting.png", (300, 300)),
             "perugia_hugs": held(tmp_path / "hugs.png"), "perugia_grins": held(tmp_path / "grins.png"),
             "perugia_pane": held(tmp_path / "pane.png", frame=False)}
    pic = Image.new("RGBA", (300, 300), (0, 0, 0, 0))
    ImageDraw.Draw(pic).rectangle([10, 10, 290, 290], fill=ORANGE, outline=INK, width=8)
    ImageDraw.Draw(pic).rectangle([60, 60, 240, 240], fill=(120, 150, 200, 255), outline=INK, width=6)
    pic.save(files["painting"])
    before = {k: files[k].read_bytes() for k in ("perugia_hugs", "perugia_grins", "perugia_pane")}
    story = {"cast": {"perugia": {"who": "a workman with a flat cap", "poses": ["hugs", "grins", "pane"],
                                  "holds": {"hugs": "painting", "pane": "glass"}}},
             "props": {"painting": {"what": "a portrait in a gilt frame"}, "glass": {"what": "a pane of clear glass"}}}
    found = M.findings(story, lambda aid: files.get(aid))
    # declared: the frame's own colours and the clear pane are part of the picture
    assert "perugia_hugs" not in found and "perugia_pane" not in found, found
    # not declared: eyes say what the orange is; nothing is repainted
    assert found["perugia_grins"].get("ask") == "orange" and "mend" not in found["perugia_grins"]
    for aid, f in found.items():
        if f.get("mend"):
            M.mend(files[aid], f["mend"], f.get("pair"), f.get("avoid"))
    assert all(files[k].read_bytes() == v for k, v in before.items())


def test_a_model_sheet_its_drawings_agree_with_outvotes_the_words(tmp_path):
    files = {"poggi_sheet": sheet(tmp_path / "s.png", WHITE), "poggi_walk": lone(tmp_path / "w.png", WHITE),
             "poggi_reach": lone(tmp_path / "r.png", WHITE)}
    old = {k: v.read_bytes() for k, v in files.items()}
    story = {"cast": {"poggi": {"who": "an old director in a long black formal coat", "poses": ["walk", "reach"]}}}
    found = M.findings(story, lambda aid: files.get(aid))
    assert set(found) == {"poggi_sheet"} and found["poggi_sheet"].get("note") and "mend" not in found["poggi_sheet"]
    assert "may stay" in found["poggi_sheet"]["fix"] and "(3 tries)" in found["poggi_sheet"]["fix"]
    assert all(files[k].read_bytes() == v for k, v in old.items())


# ------------------------------------------------------------------ ghost and see-through
def test_a_ghost_drawing_and_see_through_clothes_are_measured_and_the_holes_filled(tmp_path):
    clean = lone(tmp_path / "clean.png", RED)
    hips = lone(tmp_path / "hips.png", RED, hips=True)
    ghost = cutout(tmp_path / "ghost.png", (500, 1000), dict(x=250, y=60, h=900, robe=RED), ghost=True)
    open_ = lone(tmp_path / "open.png", WHITE, open_robe=True)
    # calibrated on a real film: good drawings 0.0000-0.0006, its doubled cap 0.017
    assert M.ghost(clean) < 0.001 and M.ghost(hips) < 0.001 and M.ghost(ghost) >= M.GHOST_MIN
    # arm loops (0.05 or less on the real film) are not see-through clothes; a robe left open (0.21) is
    assert M.see_through(clean) == 0 and M.see_through(hips) < M.SEE_THROUGH <= M.see_through(open_)
    story = {"cast": {"ann": {"who": "a baker in a grey tunic", "poses": ["clean", "ghost", "open"]}}}
    files = {"ann_clean": lone(tmp_path / "c.png", GREY), "ann_ghost": ghost, "ann_open": open_}
    found = M.findings(story, lambda aid: files.get(aid))
    assert set(found) == {"ann_ghost", "ann_open"}
    assert "half see-through" in found["ann_ghost"]["what"] and "mend" not in found["ann_ghost"]
    assert found["ann_open"]["mend"] == [("fill",), ("paint", "grey", None, False)]
    assert M.mend(open_, found["ann_open"]["mend"])
    assert M.see_through(open_) == 0 and M.clothes(open_)[0]["cls"] == "grey"


# ------------------------------------------------------------------ a thing's size in drawings of several people
def size_build(tmp_path, men_h, group_block):
    """Three drawings of one person beside a block twice their height and a group drawing of the same block."""
    assets, cast = {}, {}
    for k in range(3):
        aid = f"ann_by{k}"
        cutout(tmp_path / f"{aid}.png", (900, 1100), dict(x=170, y=560, h=520, robe=RED), thing=(330, 20, 860, 1080))
        assets[aid] = {"kind": "image", "path": f"{aid}.png"}
    y = 970 - men_h
    cutout(tmp_path / "men_stand.png", (1000, 1000), dict(x=180, y=y, h=men_h, robe=RED),
           dict(x=820, y=y, h=men_h, robe=GREY), thing=group_block)
    assets["men_stand"] = {"kind": "image", "path": "men_stand.png"}
    P_ = SimpleNamespace
    cast["ann"] = P_(poses=["by0", "by1", "by2"], beside={"by0": "block", "by1": "block", "by2": "block"}, group=0,
                     pair=None, holds={}, hands={}, facing="right", size=1.0, scale_as=None)
    cast["men"] = P_(poses=["stand"], beside={"stand": "block"}, group=2, pair=None, holds={}, hands={},
                     facing="right", size=1.0, scale_as=None)
    b = S.Build.__new__(S.Build)
    b.root, b.assets, b.rep = tmp_path, assets, S.Report()
    b.story = SimpleNamespace(cast=cast, props={"block": SimpleNamespace(asset=None, what="a block")})
    return b


def test_a_thing_drawn_with_several_people_keeps_its_size_against_them(tmp_path):
    # a block half as tall as the men, where every other drawing has it twice a person's height
    odd = size_build(tmp_path, 940, (380, 520, 640, 990)).odd_sizes()
    assert [(a, t) for a, t, _ in odd] == [("men_stand", "block")] and odd[0][2] < 1 / S.THING_STEP
    # smaller men by a block at its usual size against their heads: nothing to say
    assert size_build(tmp_path, 450, (380, 20, 640, 990)).odd_sizes() == []


# ------------------------------------------------------------------ staging: the safe area and the frame
def fit_build():
    b = S.Build.__new__(S.Build)
    b.W, b.H, b.profile, b.floor, b.fig_h = 1080, 1920, DOUYIN, 1229.0, 0.44 * 1920
    b.story = SimpleNamespace(cast={"ann": SimpleNamespace(group=0, pair=None, beside={"by": "block"}),
                                    "kids": SimpleNamespace(group=3, pair=None, beside={})})
    return b


def fig(top, left, right, x, head=(480, 400, 600, 520)):
    return {"top": top, "left": left, "right": right, "x": x, "headbox": head}


def test_a_drawing_past_the_safe_area_stands_smaller_until_heads_and_its_thing_are_inside():
    b = fit_build()
    ann = {"cast": "ann", "beats": [{"t": 0.0, "pose": "by", "flip": False}]}
    plain = {"cast": "ann", "beats": [{"t": 0.0, "pose": "walk", "flip": False}]}
    safe = DOUYIN.safe
    # a block drawn up to 23 px from the top of the frame (the real film's worst): smaller about the feet
    k = b.subject_fit(ann, fig(23.0, 300, 800, 450), 0.0)
    assert abs(b.floor - (b.floor - 23.0) * k - (safe.y + 0.01 * b.H)) < 1
    # a hand raised past the top is not the subject; the head inside is all that counts
    assert b.subject_fit(plain, fig(23.0, 300, 800, 450), 0.0) == 1.0
    # a group drawing with a statue 1031 px wide past the 880 px safe edge comes inside it
    kids = {"cast": "kids", "beats": [{"t": 0.0, "pose": "look", "flip": False}]}
    k = b.subject_fit(kids, fig(250.0, 49, 1031, 540), 0.0)
    assert abs(540 + (1031 - 540) * k - (safe.x + safe.w)) < 1 and 540 - (540 - 49) * k >= safe.x
    assert b.subject_fit(kids, fig(250.0, 200, 860, 540), 0.0) == 1.0
    # the warning the build gives is the one the stager acts on: the scene alone stands smaller
    text = f"scene l7a: ann's drawing runs past the safe area (a head or the thing drawn with them under the " \
           f"platform's UI): needs size x{0.8:.2f}."
    m = re.search(P.SUBJECT_FIT, text)
    assert m and m.group(1) == "l7a" and float(m.group(2)) == 0.8
    st = P.Stager.__new__(P.Stager)
    st.d = SimpleNamespace(b=None)
    run = [SimpleNamespace(n=7, k=2, other=None, figure=None, bubble=None, thing=None, where="yard")]
    st.shrink, st.caps, st.fit = {}, {id(run[0]): 0.8}, {"l7a": 0.8}      # the scene's cap for its tall thing
    assert abs(st._size(run)[1] - 0.8 * 0.8) < 1e-9 and st._size(run)[0] == "l7a"
    assert P.FIT_MIN * P.CAP_MIN * S.STAGE["figure"] >= 0.2


def test_frame_use_is_measured_per_shot_and_a_small_wide_shot_comes_closer():
    b = fit_build()
    head = b.floor - 0.4 * b.H                       # people 40 % of the frame: smaller than a wide shot keeps
    b.cur = {"items": []}
    b.story = SimpleNamespace(cast={"ann": SimpleNamespace(size=1.0)})
    b.fig_at = lambda p, t: {"top": head, "head": head, "left": 380.0, "right": 700.0, "x": 540.0,
                             "headbox": (500.0, head, 580.0, head + 120)}
    people = {"ann": {"cast": "ann", "on": 0.0, "off": None, "walks": [], "beats": []}}
    x, y, z = b._wide(people, 0.0, 2.0)
    assert z > 1.04 and abs((b.floor - y) * z + b.H / 2 - b.floor) < 1
    b.scenes = [{"id": "l1", "people": list(people.values()), "items": [],
                 "shots": [{"t": 0.0, "x": 540.0, "y": 960.0, "z": 1.0, "kind": "wide"},
                           {"t": 2.0, "x": x, "y": y, "z": z, "kind": "wide"}]}]
    b.pos_at = lambda it, t: (0, 0)
    use = b.frame_use()
    cap, safe = DOUYIN.captions, DOUYIN.safe
    assert abs(use[0]["used"] - (b.floor - head) / (cap.y - safe.y)) < 1e-3
    assert use[1]["used"] > use[0]["used"] and abs(use[1]["under"] - use[0]["under"]) < 1e-3
    # a good film's people span about 0.17-0.66 of the frame (~0.9 of this band); a small wide shot comes to ~0.8
    assert use[1]["used"] >= 0.78


# ------------------------------------------------------------------ fed into the comparison
def test_measured_findings_are_mended_or_drawn_again_whatever_the_answer(tmp_path):
    root = tmp_path / "film"
    (root / "assets").mkdir(parents=True)
    sheet(root / "assets" / "boss_sheet.png", GREY)
    lone(root / "assets" / "boss_points.png", WHITE)
    cutout(root / "assets" / "boss_taps.png", (500, 1000), dict(x=250, y=60, h=900, robe=GREY), ghost=True)
    assets = {a: {"kind": "image", "path": f"assets/{a}.png"} for a in ("boss_sheet", "boss_points", "boss_taps")}
    (root / "project.json").write_text(json.dumps({"version": 1, "assets": assets, "tracks": []}), encoding="utf-8")
    story = {"cast": {"boss": {"who": "a foreman in a grey tunic", "poses": ["points", "taps"]}}}
    old = (root / "assets" / "boss_points.png").read_bytes()
    mended, measured, asks, notes = F.measure_drawings(root, story)
    assert list(mended) == ["boss_points"] and M.clothes(root / "assets" / "boss_points.png")[0]["cls"] == "grey"
    assert list(measured) == ["boss_taps"] and "one clean, solid outline" in measured["boss_taps"]["fix"]
    assert asks == {} and notes == {}
    # every mend keeps its original, and a wrong one is undone from it
    assert (root / F.MENDED / "boss_points.png").read_bytes() == old
    assert F._mended_sheet(root, mended) and (root / F.OUT / "mended_sheet.png").is_file()
    assert F._undo(root, {"boss_points": "the grey covers the hammer"}, mended) == (["boss_points"], [])
    assert (root / "assets" / "boss_points.png").read_bytes() == old


def test_a_mend_that_loses_the_head_is_put_back_and_drawn_again(tmp_path, monkeypatch):
    import importlib
    Dr = importlib.import_module("reelsmith.providers.draw")
    root = tmp_path / "film"
    (root / "assets").mkdir(parents=True)
    sheet(root / "assets" / "boss_sheet.png", GREY)
    lone(root / "assets" / "boss_points.png", WHITE)
    assets = {a: {"kind": "image", "path": f"assets/{a}.png"} for a in ("boss_sheet", "boss_points")}
    (root / "project.json").write_text(json.dumps({"version": 1, "assets": assets, "tracks": []}), encoding="utf-8")
    story = {"cast": {"boss": {"who": "a foreman in a grey tunic", "poses": ["points"]}}}
    old = (root / "assets" / "boss_points.png").read_bytes()
    real = Dr.head_of
    # the mended file reads only its cap as the head (a filled face merged with the robe)
    monkeypatch.setattr(Dr, "head_of", lambda p, avoid=None: (0.4, 0.02, 0.6, 0.06) if "assets" in str(p) and
                        open(p, "rb").read() != old else real(p, avoid))
    mended, measured, _, _ = F.measure_drawings(root, story)
    assert mended == {} and list(measured) == ["boss_points"]
    assert (root / "assets" / "boss_points.png").read_bytes() == old
    assert not (root / F.MENDED / "boss_points.png").exists()


# ------------------------------------------------------------------ a second head
def stick(d, x, y, r, body=True, face=WHITE):
    """A hollow-faced stick person: a paper disc with two dot eyes and a mouth, a body and legs below."""
    d.ellipse([x - r, y, x + r, y + 2 * r], fill=face, outline=INK, width=6)
    for s in (-1, 1):
        d.ellipse([x + s * 0.4 * r - 6, y + 0.8 * r - 6, x + s * 0.4 * r + 6, y + 0.8 * r + 6], fill=INK)
    d.line([(x - 0.3 * r, y + 1.4 * r), (x + 0.3 * r, y + 1.4 * r)], fill=INK, width=5)
    if not body:
        return
    d.rectangle([x - 0.9 * r, y + 2.3 * r, x + 0.9 * r, y + 5 * r], fill=RED, outline=INK, width=6)
    for s in (-1, 1):
        d.line([(x + s * 0.5 * r, y + 5 * r), (x + s * 0.6 * r, y + 7.5 * r)], fill=INK, width=8)


def extras(path, *what):
    im = Image.new("RGBA", (600, 1100), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    stick(d, 300, 330, 100)
    for kind in what:
        if kind == "head":                  # a second face above the bar, as a bad bench press drawing had
            stick(d, 300, 60, 85, body=False)
        elif kind == "ball":
            d.ellipse([440, 700, 580, 840], fill=ORANGE, outline=INK, width=6)
            d.line([(510, 700), (510, 840)], fill=INK, width=4)
        elif kind == "plates":              # paper-white plates with a hole: round, no eyes
            for x in (40, 450):
                d.ellipse([x, 120, x + 120, 240], fill=WHITE, outline=INK, width=6)
                d.ellipse([x + 52, 172, x + 68, 188], fill=INK)
        elif kind == "clock":               # a white face with twelve ticks and two hands
            import math
            d.ellipse([20, 20, 200, 200], fill=WHITE, outline=INK, width=6)
            for k in range(12):
                a = k * math.pi / 6
                d.ellipse([110 + 70 * math.cos(a) - 5, 110 + 70 * math.sin(a) - 5, 110 + 70 * math.cos(a) + 5,
                           110 + 70 * math.sin(a) + 5], fill=INK)
            d.line([(110, 110), (110, 60)], fill=INK, width=5)
    im.save(path)
    return path


def test_a_second_head_in_a_one_person_drawing_is_measured_and_drawn_again(tmp_path):
    assert M.heads(extras(tmp_path / "one.png")) == 1
    assert M.heads(extras(tmp_path / "things.png", "ball", "plates", "clock")) == 1
    two = extras(tmp_path / "lead_lifts.png", "head")
    assert M.heads(two) == 2
    story = {"cast": {"lead": {"who": "a lifter in a red vest", "poses": ["lifts"]}}}
    found = M.findings(story, lambda aid: {"lead_lifts": two}.get(aid))
    assert "2 faces drawn for 1 person" in found["lead_lifts"]["what"] and "one head only" in found["lead_lifts"]["fix"]
    # no mend: code cannot take a head out, so it is drawn again
    assert "mend" not in found["lead_lifts"] and "ask" not in found["lead_lifts"]


def test_a_drawing_with_a_second_head_is_drawn_again_and_never_picked(tmp_path):
    root = tmp_path / "film"
    (root / "assets").mkdir(parents=True)
    extras(root / "assets" / "lead_lifts.png", "head")
    assets = {"lead_lifts": {"kind": "image", "path": "assets/lead_lifts.png"}}
    (root / "project.json").write_text(json.dumps({"version": 1, "assets": assets, "tracks": []}), encoding="utf-8")
    story = {"cast": {"lead": {"who": "a lifter in a red vest", "poses": ["lifts"]}}}
    _, measured, _, _ = F.measure_drawings(root, story)
    assert "a second head" in measured["lead_lifts"]["what"]
    # the before/after pick holds a new drawing with a second head to "before"
    assert "a second head" in F._measure_now(root, story, {"lead_lifts"})["lead_lifts"]


def test_a_cup_raised_over_the_head_is_never_taken_for_the_head(tmp_path, monkeypatch):
    import importlib
    Dr = importlib.import_module("reelsmith.providers.draw")
    im = Image.new("RGBA", (600, 1100), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    stick(d, 300, 330, 100)
    gold = (236, 170, 40, 255)
    d.ellipse([200, 20, 400, 200], fill=gold, outline=INK, width=6)          # the bowl
    d.rectangle([285, 190, 315, 250], fill=gold, outline=INK, width=4)       # the stem: a neck
    d.rectangle([240, 245, 360, 280], fill=INK)                              # the foot
    for s in (-1, 1):
        d.line([(300 + s * 90, 560), (300 + s * 120, 200)], fill=INK, width=10)
    im.save(tmp_path / "up.png")
    head = Dr.head_of(tmp_path / "up.png")
    assert head is not None and 0.28 <= head[1] <= 0.33, head
    # with no colour test the cup reads as the head
    Dr._HEADS.clear()
    monkeypatch.setattr(Dr, "HEAD_COLOUR", 2.0)
    assert Dr.head_of(tmp_path / "up.png")[1] < 0.05


def test_black_clothes_are_never_measured_as_the_tie_or_shirt_on_them(tmp_path):
    path = lone(tmp_path / "coach_claps.png", (30, 30, 30, 255))
    with Image.open(path) as im:
        im = im.convert("RGBA")
        ImageDraw.Draw(im).rectangle([235, 300, 265, 520], fill=RED, outline=INK, width=3)     # a red tie
        im.save(path)
    story = {"cast": {"coach": {"who": "a coach with a grey moustache, a black suit jacket", "poses": ["claps"]}}}
    assert M.findings(story, lambda aid: {"coach_claps": path}.get(aid)) == {}


def test_black_worn_with_another_colour_is_measured_by_that_colour(tmp_path):
    green = lone(tmp_path / "coach_green.png", (60, 150, 70, 255))
    story = {"cast": {"coach": {"who": "a coach in a black jacket over a red shirt", "poses": ["green"]}}}
    found = M.findings(story, lambda aid: {"coach_green": green}.get(aid))
    assert "coach_green" in found
    # the red shirt, or the white one under a black jacket, fits
    red = lone(tmp_path / "coach_red.png", RED)
    story["cast"]["coach"]["poses"] = ["red"]
    assert M.findings(story, lambda aid: {"coach_red": red}.get(aid)) == {}
    assert M._not_black(["black", "red"]) == ["red", "white", "grey"] and M._not_black(["black"]) == []


def test_a_tan_or_brown_face_is_the_head_though_it_is_strong_colour(tmp_path):
    import importlib
    Dr = importlib.import_module("reelsmith.providers.draw")
    for skin in ((198, 134, 66, 255), (141, 85, 36, 255)):
        im = Image.new("RGBA", (600, 1100), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        stick(d, 300, 330, 100, face=skin)
        im.save(tmp_path / "tan.png")
        Dr._HEADS.clear()
        head = Dr.head_of(tmp_path / "tan.png")
        assert head is not None and 0.28 <= head[1] <= 0.33, head
    # with no eyes looked for, the strong colour hides the face
    Dr._HEADS.clear()
    real = Dr._eyed
    Dr._eyed = lambda *a: False
    try:
        head = Dr.head_of(tmp_path / "tan.png")
    finally:
        Dr._eyed = real
    assert head is None or head[1] > 0.33

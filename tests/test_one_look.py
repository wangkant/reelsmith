"""What a film is about is seen, a thing keeps one look and one size, a person keeps one scale in a place, a wall
behind the heads keeps its surface, and a person reads as their trade with the thing they hold in the hand."""
import copy
import importlib
import json
from pathlib import Path
from types import SimpleNamespace

from PIL import Image, ImageDraw
from test_direct import LINES, stage  # noqa: F401 - the fixture
from test_picplan import plan
from test_stock import Painter, plate, ws  # noqa: F401 - the fixture
from test_story import voice

from reelsmith import direct as R
from reelsmith import story as S
from reelsmith import stock as K

D = importlib.import_module("reelsmith.providers.draw")
INK = (20, 20, 20, 255)


# ------------------------------------------------------------------ the subject is seen
def titled(stage) -> dict:
    voice(stage, [("Ann holds up the key to 《Loaf》.", 0.0, 2.4)] + LINES[1:])
    return plan()


def about(d) -> list[str]:
    return [e for e in d.errors if "what the film is about" in e or "at nothing" in e]


def test_a_title_the_hook_names_must_be_a_thing_and_be_seen(stage):
    script = titled(stage)
    rows = about(R.direct(stage, script))
    assert len(rows) == 1 and "《Loaf》" in rows[0] and '"aka": ["Loaf"]' in rows[0] and "statue" in rows[0], rows
    script["things"]["loaf"] = {"what": "a marble statue of a baker on a plinth", "aka": ["Loaf"]}
    rows = about(R.direct(stage, script))
    # never seen at the outcome, nor in the hook that is the later moment
    assert any("from the outcome (line 7)" in e and '"by": "loaf"' in e for e in rows), rows
    assert any('"ahead"' in e and "first picture of line 1" in e for e in rows), rows
    fixed = copy.deepcopy(script)
    fixed["lines"][0]["pictures"][0]["by"] = "loaf"
    fixed["lines"][6]["pictures"][0]["thing"] = "loaf"
    d = R.direct(stage, fixed)
    assert about(d) == [], about(d)
    # a statue is drawn as a plain stone figure in the look, so it is always fine to show
    rep = S.build(stage, d.story)
    prompt = rep.prompts["loaf"]["prompt"]
    # a nude work gets a playful sticker, never a drape
    assert "never realistic" in prompt and "cartoon bird" in prompt and "drape" not in prompt


def test_a_thing_only_mentioned_in_the_hook_is_not_the_subject(stage):
    assert about(R.direct(stage, plan())) == []


def test_people_in_the_hook_or_close_who_look_up_look_at_a_thing(stage):
    script = titled(stage)
    script["things"]["loaf"] = {"what": "a golden loaf on a board", "aka": ["Loaf"]}
    script["lines"][0]["pictures"][0]["by"] = "loaf"
    script["lines"][6]["pictures"][0]["thing"] = "loaf"
    script["lines"][7]["pictures"][0]["does"] = "cranes her neck and gazes up, both hands on her cheeks"
    rows = about(R.direct(stage, script))
    assert len(rows) == 1 and "line 8 picture 1" in rows[0] and '"by": "loaf"' in rows[0], rows
    script["lines"][7]["pictures"][0]["by"] = "loaf"
    assert about(R.direct(stage, script)) == []


# ------------------------------------------------------------------ a person reads as their trade
def test_a_lead_drawn_only_as_hair_and_a_plain_garment_is_refused(stage):
    script = plan()
    script["cast"]["ann"]["who"] = "a baker in her thirties, curly hair, a plain tunic"
    rows = [e for e in R.direct(stage, script).errors if "names only hair" in e]
    assert len(rows) == 1 and rows[0].startswith("cast.ann") and "apron" in rows[0], rows
    script["cast"]["ann"]["who"] = "a baker in her thirties, curly hair, a white cap and apron over a plain tunic"
    assert not [e for e in R.direct(stage, script).errors if "names only hair" in e]


def test_a_sheet_draws_a_tunic_short_and_a_held_thing_in_the_hand():
    look = {"character": "Stick figures. Both hands are empty: the person holds and carries nothing, no tool. Ink.",
            "set": "S", "prop": "P", "mouth": "shut"}
    tunic = K.sheet_picture({"id": "mic", "who": "a sculptor in a cap and a short tunic"}, look, False)["prompt"]
    robe = K.sheet_picture({"id": "leo", "who": "a painter in a long red robe"}, look, False)["prompt"]
    assert K.SHORT_WEAR in tunic and K.SHORT_WEAR not in robe
    cast = {"id": "mic", "who": "a sculptor"}
    held = K.pictures_for("pose", {"id": "tap", "view": "front", "pose": "taps the block", "hold": "a wooden mallet",
                                   "hold_asset": "mallet", "near_asset": "block"}, look, True, cast)[0]
    assert "hands are empty" not in held["prompt"] and "carries nothing" not in held["prompt"]
    assert "passing through it" in held["prompt"] and "Stick figures." in held["prompt"]
    assert held["hold_asset"] == "mallet" and held["near_asset"] == "block"
    empty = K.pictures_for("pose", {"id": "wave", "view": "front", "pose": "waves"}, look, True, cast)[0]
    assert "Both hands are empty" in empty["prompt"]
    # a group gazing at a statue is drawn with it, from its picture, like one person is
    crowd = {"id": "fans", "who": "a crowd: a tall man, a woman in a scarf", "group": 2}
    gaze = K.pictures_for("pose", {"id": "gaze", "view": "front", "pose": "gaze up", "beside": "a stone statue",
                                   "near_asset": "statue"}, look, True, crowd)[0]
    assert "with a stone statue (exactly as described" in gaze["prompt"] and gaze["near_asset"] == "statue"
    assert "; nothing else in the picture" not in gaze["prompt"]


def test_a_pose_with_a_thing_beside_it_and_one_in_hand_is_shown_both(ws, tmp_path, monkeypatch):  # noqa: F811
    painter = Painter(tmp_path)
    Image.new("RGBA", (300, 500), (250, 250, 250, 255)).save(ws / "assets" / "ann_sheet.png")
    Image.new("RGBA", (200, 120), (200, 160, 40, 255)).save(ws / "assets" / "mallet.png")
    Image.new("RGBA", (300, 600), (240, 240, 240, 255)).save(ws / "assets" / "block.png")
    raw = json.loads((ws / "project.json").read_text(encoding="utf-8"))
    for aid in ("ann_sheet", "mallet", "block"):
        raw["assets"][aid] = {"path": f"assets/{aid}.png", "kind": "image", "alpha": aid != "ann_sheet"}
    (ws / "project.json").write_text(json.dumps(raw), encoding="utf-8")
    fit = lambda src, dst, size, **_: size  # noqa: E731
    text, err = D.draw(str(ws), "ann_tap", "Ann taps the block", style_ref_asset="ann_sheet", cutout=True,
                       hold_asset="mallet", near_asset="block", provider=painter, fit=fit)
    assert not err, text
    call = painter.calls[-1]
    assert call["ref_note"].startswith("The attached image has three parts") and "far right" in call["ref_note"]
    with Image.open(Path(D.context(str(ws)).cache_dir) / "hold" / "ann_tap" / "ref-hold.png") as ref:
        assert ref.width > 768 * 300 / 500 + 384 + 300      # the sheet, the mallet and the block side by side
    text, err = D.draw(str(ws), "ann_by", "Ann by the block", style_ref_asset="ann_sheet", cutout=True,
                       near_asset="block", provider=painter, fit=fit)
    assert not err and painter.calls[-1]["ref_note"].startswith("The attached image has two parts"), text
    assert "in the character's hands" not in painter.calls[-1]["ref_note"]


# ------------------------------------------------------------------ cut-outs made solid, heads found
def stick_by(path: Path, block: bool = True, hollow_block: bool = False, head_y: int = 260) -> None:
    """A small person on the left, a tall block on the right whose top stands higher than the head."""
    im = Image.new("RGBA", (600, 900), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.ellipse([60, head_y, 160, head_y + 100], fill=(250, 248, 240, 255), outline=INK, width=8)
    d.line([110, head_y + 100, 110, 700], fill=INK, width=8)
    d.line([110, 700, 60, 890], fill=INK, width=8)
    d.line([110, 700, 160, 890], fill=INK, width=8)
    d.line([110, 450, 300, 420], fill=INK, width=8)
    if block:
        fill = (0, 0, 0, 0) if hollow_block else (240, 240, 240, 255)
        d.rectangle([300, 20, 580, 890], fill=fill, outline=INK, width=10)
        d.polygon([(310, 200), (570, 120), (570, 180), (310, 260)], fill=(190, 60, 50, 255))
        for y in range(330, 860, 90):
            d.line([300, y, 580, y + 40], fill=INK, width=6)
    im.save(path)


def test_a_hollow_face_and_a_see_through_body_are_filled_but_an_arm_loop_stays_clear(tmp_path):
    im = Image.new("RGBA", (400, 800), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.ellipse([140, 20, 260, 140], outline=INK, width=8)                  # a head drawn as an empty circle
    d.ellipse([175, 60, 185, 70], fill=INK)
    d.ellipse([215, 60, 225, 70], fill=INK)
    d.line([200, 140, 200, 600], fill=INK, width=8)
    d.polygon([(200, 250), (300, 330), (200, 410)], outline=(20, 20, 20, 255), width=8)   # an arm on the hip
    out, n = D.fill_holes(im)
    assert n == 1 and out.getpixel((200, 100))[3] == 255 and out.getpixel((235, 330))[3] == 0
    path = tmp_path / "by.png"
    stick_by(path, hollow_block=True)
    with Image.open(path) as src:
        solid, n = D.fill_holes(src.convert("RGBA"))
    assert n >= 1 and solid.getpixel((440, 600))[3] == 255


def test_the_head_is_found_beside_a_taller_thing_not_on_its_top(tmp_path):
    path = tmp_path / "by.png"
    stick_by(path)
    box = D.head_of(path)
    assert box is not None and box[2] < 0.4 and 0.25 < box[1] < 0.32, box
    alone = tmp_path / "alone.png"
    stick_by(alone, block=False)
    assert D.head_of(alone)[0] < 0.2


def test_a_thing_in_a_drawing_and_a_piece_floating_apart_are_measured(tmp_path):
    path = tmp_path / "by.png"
    stick_by(path)
    box = D.thing_in(path)
    assert box[0] > 0.45 and box[3] - box[1] > 0.85
    assert D.loose_part(path) is None
    im = Image.new("RGBA", (400, 800), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.ellipse([140, 20, 260, 140], fill=(250, 248, 240, 255), outline=INK, width=8)
    d.line([200, 140, 200, 600], fill=INK, width=8)
    d.line([200, 300, 300, 350], fill=INK, width=8)
    d.rectangle([330, 200, 390, 420], fill=(200, 140, 40, 255), outline=INK, width=6)  # a mallet off the hand
    im.save(tmp_path / "loose.png")
    assert D.loose_part(tmp_path / "loose.png")[0] > 0.75


# ------------------------------------------------------------------ one look, one size, one scale
def bare_build(root: Path, cast: dict, assets: dict, props: dict) -> S.Build:
    b = S.Build.__new__(S.Build)
    b.root, b.assets, b.rep = root, assets, S.Report()
    b.story = SimpleNamespace(cast=cast, props=props)
    return b


def person(poses, beside=None, holds=None, **kw):
    return S.Person(who="a sculptor in a cap", poses=poses, beside=beside or {}, holds=holds or {}, **kw)


def test_a_thing_drawn_blank_or_off_size_beside_a_person_is_named_for_drawing_again(tmp_path):
    assets = {}
    for aid, kw in (("ann_a", {}), ("ann_b", {}), ("ann_c", {}), ("ann_blank", {"hollow_block": False})):
        stick_by(tmp_path / f"{aid}.png", **kw)
        assets[aid] = {"path": f"{aid}.png", "kind": "image", "alpha": True}
    # the blank stand-in: the same block without its red mark
    with Image.open(tmp_path / "ann_blank.png") as im:
        im = im.convert("RGBA")
        ImageDraw.Draw(im).polygon([(310, 200), (570, 120), (570, 180), (310, 260)], fill=(240, 240, 240, 255))
        im.save(tmp_path / "ann_blank.png")
    block = Image.new("RGBA", (300, 900), (0, 0, 0, 0))
    bd = ImageDraw.Draw(block)
    bd.rectangle([10, 10, 290, 890], fill=(240, 240, 240, 255), outline=INK, width=10)
    bd.polygon([(20, 200), (280, 120), (280, 180), (20, 260)], fill=(190, 60, 50, 255))
    block.save(tmp_path / "block.png")
    assets["block"] = {"path": "block.png", "kind": "image", "alpha": True}
    cast = {"ann": person(["a", "b", "c", "blank"], beside={p: "block" for p in ("a", "b", "c", "blank")})}
    b = bare_build(tmp_path, cast, assets, {"block": S.Prop(w=0.5)})
    b._drawn_things()
    rows = b.rep.warnings
    assert len(rows) == 1 and rows[0].startswith("ann_blank: the block in it does not look like its own picture"), rows


def test_people_beside_a_nude_statue_are_drawn_with_its_sticker_never_the_word(tmp_path):
    cast = {"ann": person(["gaze"], beside={"gaze": "david"})}
    b = bare_build(tmp_path, cast, {}, {"david": S.Prop(w=0.36, what="a marble statue of a youth, nude like the "
                                                                     "original, on a plinth")})
    prompt = b._pose_rows("ann", cast["ann"], "gaze", None)[0]["prompt"]
    assert "nude" not in prompt and "bird sticker over its hips" in prompt and "on a plinth" in prompt, prompt


def test_a_mallet_floating_beside_the_hand_is_named_for_drawing_again(tmp_path):
    im = Image.new("RGBA", (400, 800), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.ellipse([140, 20, 260, 140], fill=(250, 248, 240, 255), outline=INK, width=8)
    d.line([200, 140, 200, 600], fill=INK, width=8)
    d.rectangle([330, 200, 390, 420], fill=(200, 140, 40, 255), outline=INK, width=6)
    im.save(tmp_path / "ann_lift.png")
    b = bare_build(tmp_path, {"ann": person(["lift"], holds={"lift": "mallet"})},
                   {"ann_lift": {"path": "ann_lift.png", "kind": "image", "alpha": True}}, {"mallet": S.Prop()})
    b._drawn_things()
    assert len(b.rep.warnings) == 1 and "the mallet floats apart" in b.rep.warnings[0]


def test_a_head_misread_is_sized_by_height_and_a_thing_beside_never_sets_the_head_size():
    pics = {"ann_a": {"w": 100, "h": 300, "headbox": (0.3, 0.0, 0.7, 0.133)},
            "ann_b": {"w": 100, "h": 300, "headbox": (0.3, 0.0, 0.7, 0.133)},
            "ann_by": {"w": 100, "h": 300, "headbox": (0.1, 0.0, 0.9, 0.25)},
            "ann_by2": {"w": 100, "h": 300, "headbox": (0.1, 0.0, 0.9, 0.27)},
            "ann_odd": {"w": 100, "h": 300, "headbox": (0.45, 0.0, 0.55, 0.033)}}
    b = S.Build.__new__(S.Build)
    b.rep = S.Report()
    b.story = SimpleNamespace(cast={"ann": person(["a", "b", "by", "by2", "odd"],
                                                  beside={"by": "block", "by2": "block"})})
    b.picture = pics.get
    assert abs(b.head_ref("ann") - b.head_share(pics["ann_a"])) < 1e-9
    assert 0.5 <= b.pose_k("ann", "by") < 0.55
    assert b.pose_k("ann", "odd") == 1.0 and list(b.rep.head_off) == ["ann_odd"] and b.rep.head_off["ann_odd"] > 3


def held_build(pics: dict, holds: dict) -> S.Build:
    b = S.Build.__new__(S.Build)
    b.rep = S.Report()
    b.story = SimpleNamespace(cast={"ann": person(["a", "b", *holds], holds=holds)})
    b.picture = pics.get
    b.floor, b.fig_h = 1600.0, 800.0
    b.profile = SimpleNamespace(safe=SimpleNamespace(y=500.0))
    return b


UPRIGHT = {"w": 100, "h": 300, "headbox": (0.3, 0.0, 0.7, 0.133), "inset": None}


def test_a_thing_held_at_the_chest_keeps_the_person_s_head_size():
    # the head at the top of the drawing: nothing is held over it, so nothing caps its size
    pics = {"ann_a": UPRIGHT, "ann_b": UPRIGHT,
            "ann_board": {"w": 100, "h": 300, "headbox": (0.36667, 0.03, 0.63333, 0.11889), "inset": None}}
    b = held_build(pics, {"board": "board"})
    assert not b.held_over("ann", "board")
    # 1.5x runs past the safe top, but with nothing held over the head the frame takes care of it, not a cap
    assert abs(b.pose_k("ann", "board") - 1.5) < 0.01 and not b.rep.head_off


def test_a_thing_held_over_the_head_is_kept_under_the_safe_top_by_the_drawing_s_own_top():
    pics = {"ann_a": UPRIGHT, "ann_b": UPRIGHT,
            "ann_up": {"w": 100, "h": 300, "headbox": (0.4, 0.3, 0.6, 0.36667), "inset": (0, 30)}}
    b = held_build(pics, {"up": "cup"})
    assert b.held_over("ann", "up")
    # the floor to the safe top is 1100 px; the drawing above its foot inset is 0.9 of its height at 800 px a figure
    assert abs(b.pose_k("ann", "up") - 1100 / (0.9 * 800)) < 0.01
    # its head says 2x: over the cap by more than HOLD_FIT, so it is asked to be drawn again, in words that say so
    assert b.rep.head_off == {"ann_up": 2.0} and b.rep.held == {"ann_up"}
    assert "what the hands hold up stays on screen" in S.head_size_ask("ann_up", 2.0, held=True)
    assert "sized by its height" in S.head_size_ask("ann_up", 2.0)


def still(path: Path, head_y: int, colour=(200, 60, 50, 255)) -> None:
    """A cut-out of a head over a body: where the head is, and the body's colour."""
    im = Image.new("RGBA", (200, 400), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.ellipse([50, head_y, 150, head_y + 100], fill=(250, 250, 250, 255), outline=INK, width=4)
    d.rectangle([70, head_y + 104, 130, 396], fill=colour, outline=INK, width=4)
    im.save(path)


def test_an_off_size_pose_is_drawn_again_once_or_kept_before_render(tmp_path):
    still(tmp_path / "ann_up.png", 4)
    assets = {"ann_up": {"path": "ann_up.png", "kind": "image"}}
    due = S.head_size_due(tmp_path, {"ann_up": 1.8}, assets)
    assert due == {"ann_up": 1.8}
    ask = S.head_size_ask("ann_up", 1.8)
    assert 'draw_many(p, [{"id": "ann_up", "fix": "arms raised over the head leave the head the same size' in ask
    assert '"keep: <why>"' in ask and ask.endswith(S.HEAD_ASK_END) and "1.8x smaller" in ask
    assert "2.5x bigger" in S.head_size_ask("ann_up", 0.4)
    # asked again until drawn again; one redraw is all, then it is sized by its height without a word
    assert S.head_size_due(tmp_path, {"ann_up": 1.8}, assets) == {"ann_up": 1.8}
    still(tmp_path / "ann_up.png", 60)
    assert S.head_size_due(tmp_path, {"ann_up": 1.7}, assets) == {}
    assert S.head_size_due(tmp_path, {"ann_up": 1.7}, assets) == {}
    # or kept with a reason
    still(tmp_path / "ann_hi.png", 4)
    assets["ann_hi"] = {"path": "ann_hi.png", "kind": "image"}
    assert S.head_size_due(tmp_path, {"ann_hi": 2.6}, assets) == {"ann_hi": 2.6}
    kept, probs, rest = S.head_size_keep(tmp_path, {"ann_hi": "keep it", "3": "nothing: x"})
    assert kept == [] and 'answer "keep: <why it is right as it is>"' in probs[0] and rest == {"3": "nothing: x"}
    kept, probs, rest = S.head_size_keep(tmp_path, {"ann_hi": "keep: she stands on a chair, so she is taller"})
    assert kept == ["ann_hi"] and not probs and not rest
    assert S.head_size_due(tmp_path, {"ann_hi": 2.6}, assets) == {}


def test_a_drawing_mended_by_the_tool_is_still_owed_its_redraw(tmp_path):
    still(tmp_path / "ann_up.png", 4)
    assets = {"ann_up": {"path": "ann_up.png", "kind": "image"}}
    assert S.head_size_due(tmp_path, {"ann_up": 1.8}, assets) == {"ann_up": 1.8}
    # clothes repainted in place: the file changes, the drawing does not
    still(tmp_path / "ann_up.png", 4, colour=(60, 90, 200, 255))
    assert S.head_size_due(tmp_path, {"ann_up": 1.8}, assets) == {"ann_up": 1.8}


def test_only_a_keep_answer_is_taken_for_an_off_size_drawing_and_the_rest_go_on(tmp_path):
    still(tmp_path / "ann_up.png", 4)
    S.head_size_due(tmp_path, {"ann_up": 1.8}, {"ann_up": {"path": "ann_up.png", "kind": "image"}})
    for said in ("ok: she holds the cup up", "the cup is cut off at the top of the frame", "keeps the cup high"):
        kept, probs, rest = S.head_size_keep(tmp_path, {"ann_up": said})
        assert (kept, probs, rest) == ([], [], {"ann_up": said})


def test_a_person_who_changes_size_in_one_place_is_named():
    b = S.Build.__new__(S.Build)
    b.rep = S.Report()
    heads = {"a": 100.0, "b": 105.0, "c": 300.0}
    b.fig_at = lambda p, t: {"headbox": (0, 0, 10, heads[p["beats"][0]["pose"]] if t < 1 else heads["c"])}
    b._cut_at = lambda t, out: {"z": 1.0}
    yard = {"plate": "yard_plate"}
    b.scenes = [{"id": "l1", "set": yard, "people": [{"cast": "ann", "on": 0.0, "beats": [{"t": 0.0, "pose": "a"}]}]},
                {"id": "l2", "set": yard, "people": [{"cast": "ann", "on": 0.5, "beats": [{"t": 0.5, "pose": "b"}]}]}]
    b._scale_steps()
    assert b.rep.warnings == []
    b.scenes.append({"id": "l3", "set": yard, "people": [{"cast": "ann", "on": 2.0, "beats": [{"t": 2.0,
                                                                                               "pose": "c"}]}]})
    b._scale_steps()
    assert len(b.rep.warnings) == 1 and "ann changes size" in b.rep.warnings[0] and "scene l3" in b.rep.warnings[0]


# ------------------------------------------------------------------ the wall behind the heads
def brick_plate(erase: bool) -> Image.Image:
    im = plate()
    d = ImageDraw.Draw(im)
    w, h = im.size
    for y in range(int(0.34 * h), int(0.5 * h), 24):
        d.line([0, y, w, y], fill=(60, 60, 60), width=3)
        for x in range(0 if (y // 24) % 2 else 30, w, 60):
            d.line([x, y, x, y + 24], fill=(60, 60, 60), width=3)
    if erase:
        d.rectangle([int(0.2 * w), int(0.35 * h), int(0.8 * w), int(0.49 * h)], fill=(248, 242, 230))
    return im


def test_a_blank_patch_walled_in_behind_the_heads_fails_the_plate_check(tmp_path):
    full, blot = tmp_path / "full.png", tmp_path / "blot.png"
    brick_plate(False).save(full)
    brick_plate(True).save(blot)
    assert D.plate_fill(full)["hole"] < D.PLATE_RULE["hole"]
    assert D.plate_problem(D.plate_fill(full), D.PLATE_RULE) == ""
    why = D.plate_problem(D.plate_fill(blot), D.PLATE_RULE)
    assert "blank patch" in why and D.plate_fix(why) == D.PLATE_PATCH
    # the prompt asks for the wall's surface behind the heads, never a plain patch
    assert "never a blank" in D.plate_heads(0.15, 0.27) and "is plain" not in D.plate_heads(0.15, 0.27)
    assert "nothing hangs low" not in D.PLATE_CLEAR


# ------------------------------------------------------------------ restaging after a thing is added
def test_a_drawn_pose_given_a_thing_beside_it_is_drawn_again_and_seen_whole(stage):
    d = R.direct(stage, plan())
    assert d.errors == [], d.errors
    S.save(stage, d.story)
    pid = d.story["scenes"][0]["people"]["ann"]["pose"]
    stick_by(stage / "assets" / f"ann_{pid}.png", block=False)
    raw = json.loads((stage / "project.json").read_text(encoding="utf-8"))
    raw["assets"][f"ann_{pid}"] = {"path": f"assets/ann_{pid}.png", "kind": "image", "alpha": True}
    (stage / "project.json").write_text(json.dumps(raw), encoding="utf-8")
    again = R.direct(stage, plan())
    assert again.story["scenes"][0]["people"]["ann"]["pose"] == pid       # nothing changed: the drawing is kept
    script = plan()
    script["lines"][0]["pictures"][0]["by"] = "sign"
    moved = R.direct(stage, script)
    first = moved.story["scenes"][0]
    # the old drawing has no sign in it: a new one is asked for, and the picture is seen wide, the sign whole
    assert first["people"]["ann"]["pose"] != pid and moved.story["cast"]["ann"]["beside"]
    assert all(s["shot"] == "wide" for s in first["shots"])


def test_a_person_drawn_only_with_things_takes_the_head_size_of_the_others():
    tall = {"w": 100, "h": 300, "headbox": (0.3, 0.0, 0.7, 0.133)}
    wide = {"w": 300, "h": 300, "headbox": (0.1, 0.4, 0.3, 0.6)}
    b = S.Build.__new__(S.Build)
    b.rep = S.Report()
    b.story = SimpleNamespace(cast={"ann": person(["a", "b"]),
                                    "bob": person(["x", "y"], beside={"x": "block", "y": "block"})})
    b.picture = lambda aid: tall if aid.startswith("ann") else wide
    assert b.head_ref("bob") == b.head_ref("ann")


def test_the_head_of_a_person_beside_a_statue_is_never_the_statue_s(tmp_path):
    im = Image.new("RGBA", (600, 900), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.ellipse([60, 300, 150, 390], fill=(250, 248, 240, 255), outline=INK, width=8)      # the person, lower
    d.line([105, 390, 105, 890], fill=INK, width=8)
    d.ellipse([380, 20, 480, 120], fill=(240, 235, 225, 255), outline=INK, width=8)      # the statue's head
    d.polygon([(330, 130), (530, 130), (560, 890), (300, 890)], fill=(240, 235, 225, 255), outline=INK)
    im.save(tmp_path / "s.png")
    path = tmp_path / "s.png"
    thing = D.thing_in(path)
    assert D.head_of(path)[0] > 0.5 and D.head_of(path, thing)[2] < 0.3


# ------------------------------------------------------------------ the rules refuse only what they are for
def test_ordinary_clothes_that_say_their_time_are_not_refused(stage):
    for who in ("a young woman with a long ponytail in a plain blue dress",
                "a seven-year-old boy with short hair in a red t-shirt and shorts",
                "a tall thin man with short hair in a grey suit and a red tie",
                "a slim Italian workman with dark hair in blue overalls"):
        script = plan()
        script["cast"]["ann"]["who"] = who
        script["cast"]["bob"]["role"] = "the landlord"
        script["cast"]["bob"]["who"] = who
        assert not [e for e in R.direct(stage, script).errors if "names only hair" in e], who


def looked(stage, does: str) -> list[str]:
    script = titled(stage)
    script["things"]["loaf"] = {"what": "a golden loaf on a board", "aka": ["Loaf"]}
    script["lines"][0]["pictures"][0]["by"] = "loaf"
    script["lines"][6]["pictures"][0]["thing"] = "loaf"
    script["lines"][7]["pictures"][0]["does"] = does
    return about(R.direct(stage, script))


def test_a_stare_at_someone_or_into_space_is_not_looking_at_nothing(stage):
    for does in ("stares at him in shock", "gazes out of the window", "admires it with a proud grin",
                 "stares into space, chin in hand", "looks up at the sky, smiling"):
        assert looked(stage, does) == [], does
    rows = looked(stage, "looks up at it, mouth open")
    assert len(rows) == 1 and "look up at nothing" in rows[0] and '"by": "loaf"' in rows[0], rows


def test_a_title_nobody_sees_needs_no_drawing(stage):
    voice(stage, [("Ann hums 《Loaf》这首歌.", 0.0, 2.4)] + LINES[1:])
    assert about(R.direct(stage, plan())) == []


def ring(path: Path) -> None:
    im = Image.new("RGBA", (500, 500), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.ellipse([50, 50, 450, 450], outline=(200, 150, 40, 255), width=30)
    d.line([150, 160, 200, 120], fill=(255, 255, 255, 255), width=8)       # a shine inside
    im.save(path)


def test_a_thing_alone_keeps_its_holes_and_only_a_person_is_filled(tmp_path):
    ring(tmp_path / "ring.png")
    assert D._cutter(D.cut_out, "a gold ring", None, None, None) is D.cut_out
    assert D._cutter(D.cut_out, "a gold ring", D.SHEET_REF, None, None) is D.cut_out
    D.cut_out(tmp_path / "ring.png", tmp_path / "out.png", (800, 800))
    with Image.open(tmp_path / "out.png") as im:
        assert im.getpixel((im.width // 2, im.height // 2))[3] == 0
    assert D.fill_holes(Image.open(tmp_path / "ring.png").convert("RGBA"), body=False)[1] == 0
    # a person's drawing: the head only, and with a thing beside them the body too
    assert D._cutter(D.cut_out, "Ann waves", "ann_sheet", None, None) is not D.cut_out
    path = tmp_path / "by.png"
    stick_by(path, hollow_block=True)
    D._cutter(D.cut_out, "Ann waves", "ann_sheet", None, "block")(path, tmp_path / "by_out.png", (900, 900))
    with Image.open(tmp_path / "by_out.png") as im, Image.open(path) as src:
        x, y = round(440 * im.width / src.width), round(600 * im.height / src.height)
        assert im.getpixel((x, y))[3] == 255


def test_drawings_from_an_earlier_who_are_drawn_again(tmp_path):
    old = "a sculptor with curly hair, a plain ochre tunic"
    new = "a sculptor with curly hair, a dusty cap and a leather apron over a short tunic"
    assets = {"ann_sheet": {"kind": "image", "note": f"Character model sheet of one original character: {old}. Four"},
              "ann_tap": {"kind": "image", "note": f"The same character as the reference model sheet ({old}), in ex"},
              "ann_bow": {"kind": "image", "note": f"The same character as the reference model sheet ({new[:60]} (feet 0.5)"},
              "ann_odd": {"kind": "image", "note": "a hand-made drawing"}}
    b = bare_build(tmp_path, {"ann": S.Person(who=new, poses=["tap", "bow", "odd"])}, assets, {})
    assert b.stale("ann_sheet") and b.stale("ann_tap")
    assert not b.stale("ann_bow") and not b.stale("ann_odd") and not b.stale("ann_none")
    assert not b._drawn_as("ann", "ann_tap") and b._drawn_as("ann", "ann_bow")


def test_a_drawing_of_two_is_drawn_again_once_either_one_s_sheet_is_newer(tmp_path):
    import os
    for name, t in (("ann_sheet", 1000), ("bob_sheet", 1000), ("pair1_tug", 2000)):
        (tmp_path / f"{name}.png").write_bytes(b"x")
        os.utime(tmp_path / f"{name}.png", (t, t))
    assets = {n: {"kind": "image", "path": f"{n}.png"} for n in ("ann_sheet", "bob_sheet", "pair1_tug")}
    cast = {"ann": person(["wave"]), "bob": person(["wave"]),
            "pair1": person(["tug"], pair=["ann", "bob"])}
    b = bare_build(tmp_path, cast, assets, {})
    assert not b.stale("pair1_tug")
    os.utime(tmp_path / "bob_sheet.png", (3000, 3000))      # bob was drawn again since
    assert b.stale("pair1_tug")


def test_a_scene_that_shows_a_tall_thing_whole_stands_small_enough_to_keep_it_whole():
    from reelsmith import picplan as P
    tops = {"by": 100.0, "plain": 700.0}                 # floor 1200, platform top 200: room 1000
    bld = SimpleNamespace(floor=1200.0, profile=SimpleNamespace(safe=SimpleNamespace(y=200.0)),
                          figure=lambda cid, pose, x, flip, size: {"top": 1200.0 - (1200.0 - tops[pose]) * size})
    pic = lambda where, pose, by=None: SimpleNamespace(where=where, pose=pose, by=by, who="ann",  # noqa: E731
                                                       figure=None)
    st = P.Stager.__new__(P.Stager)
    whole = pic("yard", "by", "block")
    st.d = SimpleNamespace(b=bld)
    st.caps, st._group, st._whole = {}, lambda who: False, lambda q: q is whole
    assert abs(st._cap([whole]) - 1000 / 1100) < 1e-6     # the thing's top lands on the platform's top
    assert st._cap([pic("street", "plain")]) > 2          # no tall thing: no cap
    # the same thing in a picture that may crop it: no cap, the thing runs off the top of a closer shot
    assert st._cap([pic("yard", "by", "block")]) > 2
    tops["by"] = -2000.0
    st.caps = {}
    assert st._cap([whole]) == P.CAP_MIN
    # never under ~30 % of the frame: a very tall thing runs up past the safe top instead
    assert P.CAP_MIN * S.STAGE["figure"] >= 0.3


def test_one_drawing_of_a_thing_drawn_too_tall_does_not_shrink_the_place():
    from reelsmith import picplan as P
    tops = {"a": 100.0, "b": 150.0, "huge": -1500.0}     # floor 1200, platform top 200: room 1000
    bld = SimpleNamespace(floor=1200.0, profile=SimpleNamespace(safe=SimpleNamespace(y=200.0)),
                          figure=lambda cid, pose, x, flip, size: {"top": 1200.0 - (1200.0 - tops[pose]) * size})
    st = P.Stager.__new__(P.Stager)
    st.d = SimpleNamespace(b=bld)
    run = [SimpleNamespace(where="yard", pose=p, by="block", who="ann", figure=None) for p in ("a", "b", "huge")]
    st.caps, st._group, st._whole = {}, lambda who: False, lambda q: True
    assert abs(st._cap(run) - 1000 / 1100) < 1e-6         # the drawing in the middle, not the tallest


def wide_build(tall: float, top: float, x0: float = 340.0, x1: float = 740.0) -> S.Build:
    """A vertical scene under a platform UI: one person `tall` px high, their drawing up to `top`."""
    from reelsmith.profiles import DOUYIN
    b = S.Build.__new__(S.Build)
    b.W, b.H, b.profile, b.floor, b.fig_h = 1080, 1920, DOUYIN, 1229.0, 0.44 * 1920
    b.story = SimpleNamespace(cast={"ann": SimpleNamespace(size=tall / b.fig_h)})
    b.cur = {"items": []}
    head = b.floor - tall
    b.fig_at = lambda p, t: {"top": min(top, head), "head": head, "left": x0, "right": x1,
                             "headbox": (500.0, head, 580.0, head + 0.2 * tall)}
    return b


def test_a_wide_shot_of_people_standing_small_comes_closer_with_feet_over_the_captions():
    people = {"ann": {"cast": "ann", "size": 1.0, "on": 0.0, "off": None, "walks": [], "beats": []}}
    for tall, top in ((0.28 * 1920, 1229.0 - 0.36 * 1920), (0.26 * 1920, 1229.0 - 0.26 * 1920)):
        b = wide_build(tall, top)
        x, y, z = b._wide(people, 0.0, 2.0)
        assert z > 1.04
        feet = (b.floor - y) * z + b.H / 2
        assert abs(feet - b.floor) < 1 and feet < b.profile.captions.y            # captions stay clear
        assert b.floor - (b.floor - top) * z >= b.profile.safe.y                  # the top stays under the UI
        # a thing no more than ~2x a person tall: the person reaches 40 % of the frame
        assert tall * z / b.H >= 0.4 - 1e-6 or b.floor - (b.floor - top) * z < b.profile.safe.y + 0.02 * b.H
        assert (b.H - feet) / b.H < 0.45                                          # little empty floor
    # people standing full size, or a thing already up to the safe top: the whole canvas
    assert wide_build(0.5 * 1920, 600.0)._wide(people, 0.0, 2.0) == (540, 960, 1.0)
    # a person drawn with a thing that may run off the top: only the head limits the frame
    crop = {"ann": {**people["ann"], "crop": True}}
    assert wide_build(0.3 * 1920, 250.0)._wide(crop, 0.0, 2.0)[2] > 1.04
    assert wide_build(0.3 * 1920, 250.0)._wide(people, 0.0, 2.0)[2] == 1.0
    # heads that would leave the safe width keep the frame wide
    assert wide_build(0.28 * 1920, 700.0, 0.0, 1080.0)._wide(people, 0.0, 2.0)[2] == 1.0


def test_drawings_to_draw_again_never_block_check_or_render():
    rep = S.Report(todraw=['draw_many(p, [{"id": "ann_tap"}])'], stale=["ann_tap"])
    assert rep.rows()[0].startswith("warning: 1 drawing(s) from an earlier design")
    rep.missing = ["ann_wave"]
    assert rep.rows()[0].startswith("Not drawn yet")


def test_a_plate_with_plain_sides_is_drawn_again_with_its_sides_filled(tmp_path):
    import importlib

    from PIL import Image, ImageDraw
    DR = importlib.import_module("reelsmith.providers.draw")
    full, plain = tmp_path / "full.png", tmp_path / "plain.png"
    for path, things in ((full, True), (plain, False)):
        img = Image.new("RGB", (1080, 1920), (246, 240, 228))
        dr = ImageDraw.Draw(img)
        if things:
            for x0 in (20, 740):
                for y0 in range(260, 1140, 180):
                    for dx in (0, 110, 220):
                        dr.rectangle((x0 + dx, y0, x0 + dx + 90, y0 + 140), outline=(30, 30, 30), width=8)
        img.save(path)
    assert DR._sides(full, 0.64) >= DR.PLATE_RULE["sides"] > DR._sides(plain, 0.64)
    problem = DR.plate_problem({"floor": 1, "back": 1, "sides": DR._sides(plain, 0.64)}, DR.PLATE_RULE)
    assert "sides of the place are sparse" in problem and DR.plate_fix(problem) == DR.PLATE_SIDES


def test_render_waits_for_an_off_size_pose_and_a_keep_answer_lets_it_go(tmp_path, monkeypatch):
    from reelsmith import tools as T
    (tmp_path / "project.json").write_text('{"version": 1, "assets": {}, "tracks": []}', encoding="utf-8")
    (tmp_path / "ann_up.png").write_bytes(b"x")
    S.head_size_due(tmp_path, {"ann_up": 1.9}, {"ann_up": {"path": "ann_up.png", "kind": "image"}})
    monkeypatch.setattr(S, "head_size_wait", lambda root: "Not rendered: " + S.head_size_ask("ann_up", 1.9))
    res = T.render(str(tmp_path))
    assert not res.ok and 'draw_many(p, [{"id": "ann_up"' in str(res)
    res = T.story(str(tmp_path), "looked", answers={"ann_up": "keep: she stands on a crate in this one"})
    assert res.ok and "kept as drawn: ann_up" in str(res)
    assert S.head_size_state(tmp_path)["ann_up"]["keep"] == "she stands on a crate in this one"


def test_a_shot_of_a_thing_held_over_the_head_shows_it_whole_under_the_safe_top():
    b = S.Build.__new__(S.Build)
    b.W, b.H = 1080.0, 1920.0
    b.profile = SimpleNamespace(safe=SimpleNamespace(y=150.0))
    b.held_over = lambda cast, pose: True
    b._state = lambda p, t: {"pose": "up"}
    hb = (490.0, 690.0, 590.0, 790.0)
    for top in (400.0, 100.0):
        b.fig_at = lambda p, t, top=top: {"top": top}
        y, z = b._held_top({"cast": "ann"}, 1.0, hb, 960.0, 2.13)
        half = b.H / (2 * z)
        # the thing's top under the safe top, the head inside the frame's upper part
        assert (top - (y - half)) * z >= 150 - 1 and hb[3] <= y - half + 2 * half * S.THING_TOP_HEAD + 1
        assert (z == 2.13) == (top == 400.0)
    # a pose holding nothing up keeps the frame
    b.held_over = lambda cast, pose: False
    assert b._held_top({"cast": "ann"}, 1.0, hb, 960.0, 2.13) == (960.0, 2.13)

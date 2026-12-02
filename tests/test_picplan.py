"""The picture plan: what the screenplay must say per picture, the refusals with their fixes, the staging of a picture
(only its people, big, two facing each other), drawing in two steps and answering for every review sheet."""
import copy
import json
import os
import time
from types import SimpleNamespace

import pytest
from PIL import Image, ImageDraw
from test_direct import stage  # noqa: F401 - the fixture
from test_story import base, ws  # noqa: F401 - the fixture

from reelsmith import direct as R
from reelsmith import picplan as P
from reelsmith import story as S
from reelsmith import tools as T


def plan() -> dict:
    return {
        "cast": {"ann": {"name": "Ann", "role": "the baker", "who": "a baker in her thirties, white apron",
                         "lead": True},
                 "bob": {"name": "Bob", "who": "an old landlord in a brown coat"}},
        "sets": {"street": {"what": "a quiet street of shops: striped awnings, a lamp post, flower boxes, a stone kerb"},
                 "shop": {"what": "an empty bakery: bare shelves on the walls, a counter at the back, a chalkboard, "
                                  "a tiled floor"},
                 "kitchen": {"what": "a small kitchen: a stove, shelves of jars, a window"},
                 "door": {"what": "a bakery door: a painted sign, a bell, a step"}},
        "things": {"key": {"what": "a big iron key", "w": 0.1},
                   "tray": {"what": "a black baking tray of golden bread loaves", "w": 0.2},
                   "sign": {"what": "a painted wooden sign", "w": 0.2, "at": "wall"}},
        "lines": [
            {"n": 1, "part": "hook", "ahead": True, "pictures": [
                {"where": "street", "who": "ann", "does": "holds the key up high, grinning, kicking one heel back",
                 "holds": "key"}]},
            {"n": 2, "part": "who", "link": "back", "pictures": [
                {"where": "kitchen", "who": "ann", "does": "kneads dough with both fists, flour on her nose"},
                {"on": "baker", "who": "ann", "does": "pulls the tray of loaves from the stove, beaming",
                 "holds": "tray"}]},
            {"n": 3, "part": "want", "link": "so", "pictures": [
                {"where": "shop", "who": "ann", "does": "clasps her hands in front of her chest, pleading",
                 "with": {"who": "bob", "does": "folds his arms, chin up"}},
                {"on": "for", "who": "ann", "does": "points at the shop door behind him, eyebrows up",
                 "with": {"who": "bob", "does": "shakes his head, wagging one finger"}}]},
            {"n": 4, "part": "obstacle", "link": "but", "pictures": [
                {"who": "bob", "does": "blocks the door with both arms spread wide",
                 "with": {"who": "ann", "does": "steps back, both palms up"}, "mark": "anger"},
                {"on": "blocks", "who": "bob", "does": "slams the door shut with one hand",
                 "with": {"who": "ann", "does": "jumps back in fright, hands over her mouth"}}]},
            {"n": 5, "link": "so", "pictures": [
                {"where": "street", "who": "ann", "does": "sits on the kerb hugging her knees, shivering",
                 "card": "整夜"}]},
            {"n": 6, "part": "turn", "link": "then", "pictures": [
                {"where": "door", "who": "bob", "does": "holds the key out at arm's length, a grudging frown",
                 "holds": "key",
                 "with": {"who": "ann", "does": "reaches out with both hands to take it"}},
                {"on": "key", "who": "ann", "does": "hugs the key to her chest, eyes shining", "holds": "key"}]},
            {"n": 7, "part": "outcome", "link": "so", "pictures": [
                {"who": "ann", "does": "throws both arms up, kicking one heel", "thing": "sign"}]},
            {"n": 8, "part": "close", "link": "so", "pictures": [
                {"where": "street", "who": "ann", "does": "sniffs the air with her eyes shut, smiling"},
                {"on": "bread", "who": "ann", "does": "bites into the bread on the tray, cheeks puffed",
                 "holds": "tray"}]}]}


def direct(project, script):
    return R.direct(project, script)


def errors(project, script, needle):
    d = direct(project, script)
    rows = [e for e in d.errors if needle in e]
    assert rows, d.errors
    return rows[0]


def ln(script, n):
    return next(x for x in script["lines"] if x["n"] == n)


# ------------------------------------------------------------------ the plan staged
def test_a_picture_plan_is_staged_picture_by_picture(stage):
    d = direct(stage, plan())
    assert d.errors == [], d.errors
    story = d.story
    rep = S.build(stage, story)
    assert rep.errors == [], rep.errors
    scenes = {sc["id"]: sc for sc in story["scenes"]}
    # one person per picture is alone and big; two face each other, nobody else is there
    assert list(scenes["l1"]["people"]) == ["ann"] and scenes["l1"]["people"]["ann"]["size"] == 1.0
    two = scenes["l3"]["people"]
    assert set(two) == {"ann", "bob"} and two["bob"].get("mirror") and two["ann"]["at"] < two["bob"]["at"]
    # every picture is a drawing of that moment; the thing it holds is drawn in its hands, from the thing's picture
    ann = story["cast"]["ann"]
    held = [p for p, t in ann["holds"].items() if t == "key"]
    assert held and ann["draw"][held[0]].startswith("holds the key up high")
    row = rep.prompts[f"ann_{held[0]}"]
    assert row["hold_asset"] == "key" and row["style_ref_asset"] == "ann_sheet"
    # a picture with someone faces right and is drawn turned that way
    assert story["cast"]["bob"]["views"][scenes["l3"]["people"]["bob"]["pose"]] == "three-quarter"
    # a place seen for the first time opens wide, then every picture is a mid shot of its people; the name tag
    # comes on the word that names the person
    assert [s["shot"] for s in scenes["l2"]["shots"]] == ["wide", "mid"]
    assert all(p.get("tag") is False for sc in scenes.values() for p in sc["people"].values())
    tags = [w for sc in scenes.values() for w in sc.get("words", []) if w["kind"] == "tag"]
    assert {w["of"] for w in tags} == {"ann", "bob"}
    # a card, a mark and a thing on the wall
    assert any(w["kind"] == "card" and w["text"] == "整夜" for w in scenes["l5"]["words"])
    assert scenes["l4"]["marks"][0]["mark"] == "anger"
    sign = [t for sc in scenes.values() for t in sc.get("things", []) if t["prop"] == "sign"]
    assert sign[0]["level"] == "wall" and sign[0]["on"] == "7"
    # the plan's first step: places, sheets, things and three moments
    first = json.loads((stage / P.DRAW_STATE).read_text(encoding="utf-8"))
    assert {"street_plate", "ann_sheet", "bob_sheet", "key"} <= set(first["first"])
    assert len([a for a in first["first"] if a.startswith(("ann_", "bob_")) and not a.endswith("_sheet")]) <= 3


def test_hands_that_meet_over_a_thing_handed_over_are_allowed(stage):
    d = direct(stage, plan())
    sc = next(s for s in d.story["scenes"] if s["id"] == "l6")
    assert sc["touch"] == [["bob", "ann"]]
    # closer than two people side by side: the drawings may meet at the hands
    far = next(s for s in d.story["scenes"] if s["id"] == "l3")
    gap = lambda s: abs(s["people"]["ann"]["at"] - s["people"]["bob"]["at"])  # noqa: E731
    assert gap(sc) < gap(far) + 0.05


def test_two_people_who_touch_are_one_drawing_from_both_sheets(stage):
    script = plan()
    ln(script, 6)["pictures"][0] = {"where": "door", "who": "bob", "does": "shakes her hand warmly",
                                    "with": {"who": "ann", "does": "shakes his hand, beaming"}, "touch": True}
    d = direct(stage, script)
    assert d.errors == [], d.errors
    pair = d.story["cast"]["pair1"]
    assert pair["pair"] == ["bob", "ann"] and pair["scale_as"] == "bob" and pair["name"] == ""
    sc = next(s for s in d.story["scenes"] if s["id"] == "l6")
    assert list(sc["people"]) == ["pair1"]
    rep = S.build(stage, d.story)
    row = rep.prompts[f"pair1_{pair['poses'][0]}"]
    assert row["style_ref_asset"] == "bob_sheet" and row["hold_asset"] == "ann_sheet"
    assert "Two characters together" in row["prompt"] and len(row["prompt"]) <= 3200


# ------------------------------------------------------------------ what the plan is refused for
def test_a_screenplay_without_pictures_is_refused_with_an_example(stage, monkeypatch):
    monkeypatch.setattr(R.P, "required", lambda d: True)
    script = plan()
    for x in script["lines"]:
        x.pop("pictures")
        x["does"] = [{"who": "ann", "act": "stand"}]
    e = errors(stage, script, "pictures")
    assert "every line needs its picture plan" in e and '"does":' in e


def test_a_picture_held_over_three_seconds_needs_the_next_one(stage):
    from test_story import voice
    script = plan()
    # a line of 4.2 s with one picture
    lines = [("Ann holds up the key.", 0.0, 2.4), ("Years ago Ann was a baker with a dream.", 2.6, 5.4),
             ("She asks Bob for the key to the shop, again and again and again.", 5.6, 9.8),
             ("But Bob says no and blocks the door.", 10.0, 12.8), ("So she waits outside all night.", 13.0, 15.4),
             ("Then Bob gives her the key at dawn.", 15.6, 18.6), ("Ann opens the shop and cheers.", 18.8, 21.2),
             ("The street smells of bread again.", 21.4, 23.0)]
    voice(stage, lines)
    e = errors(stage, script, "line 3 picture")
    assert "is on screen" in e and "add a picture" in e and '"on": "' in e


def test_pictures_that_say_nothing_visible_are_refused(stage):
    script = plan()
    ln(script, 2)["pictures"][0]["does"] = "stands there"
    ln(script, 5)["pictures"][0]["does"] = "looks sad"
    e = errors(stage, script, "shows nothing the viewer can see")
    assert "say what the hands and body do" in e
    one = plan()
    ln(one, 2)["pictures"][0]["does"] = "talks"
    assert not [x for x in direct(stage, one).errors if "shows nothing" in x]       # one in ten may


def test_one_place_for_most_of_the_film_is_refused_with_how_to_split(stage):
    script = plan()
    for x in script["lines"]:
        for p in x["pictures"]:
            p["where"] = "shop" if p.get("where") or x["n"] in (2, 3) else p.get("where")
    ln(script, 1)["pictures"][0]["where"] = "shop"
    e = errors(stage, script, "one place holds at most 40%")
    assert '"shop" is the place of' in e and 'write "where": "shop2" on line' in e


def test_a_card_that_repeats_the_narration_is_refused(stage):
    script = plan()
    ln(script, 5)["pictures"][0]["card"] = "she waits outside all night"
    e = errors(stage, script, '"card"')
    assert "repeats the narration" in e and "at most 6 characters or 3 words" in e
    script = plan()
    ln(script, 5)["pictures"][0]["card"] = "all night"           # short, but the line's own words
    assert "repeats the narration" in errors(stage, script, '"card"')


def test_one_thing_in_two_pairs_of_hands_is_refused(stage):
    script = plan()
    ln(script, 6)["pictures"][0]["with"]["holds"] = "key"
    assert "in both people's hands" in errors(stage, script, "both people")


def test_a_picture_word_not_in_the_line_and_a_late_picture_without_on(stage):
    script = plan()
    ln(script, 2)["pictures"].append({"who": "ann", "does": "wipes flour off her nose with a sleeve"})
    assert "the word of line 2 it starts on" in errors(stage, script, 'needs "on"')
    script = plan()
    ln(script, 2)["pictures"].append({"on": "unicorn", "who": "ann", "does": "wipes flour off her nose"})
    assert "is not in line 2" in errors(stage, script, "unicorn")


def test_a_picture_cut_off_too_soon_and_a_bubble_that_shows_nothing_are_refused(stage):
    script = plan()
    ln(script, 2)["pictures"][1]["on"] = "ago"
    err = errors(stage, script, "leaves picture 1 on screen")
    # the fix names a word late enough
    assert "under 0.8 s: start picture 2 on" in err and '"ago"' in err
    script = plan()
    ln(script, 5)["pictures"][0]["bubble"] = "x"
    assert "too short to draw" in errors(stage, script, '"bubble": "x"')
    script = plan()
    script["cast"]["crowd"] = json.loads("{" + P.GROUP_EXAMPLE + "}")["crowd"]
    ln(script, 5)["pictures"][0].update({"who": "crowd", "does": "gawk at the shop door", "bubble": "a loaf of bread"})
    assert "no bubble fits beside it" in errors(stage, script, "crowd is a group")


# ------------------------------------------------------------------ drawing in two steps
def _draw_file(project, aid):
    path = project / "assets" / f"{aid}.png"
    Image.new("RGBA", (300, 600), (0, 0, 0, 0)).save(path)
    raw = json.loads((project / "project.json").read_text(encoding="utf-8"))
    raw["assets"][aid] = {"path": f"assets/{aid}.png", "kind": "image", "alpha": True, "width": 300, "height": 600}
    (project / "project.json").write_text(json.dumps(raw), encoding="utf-8")


def test_step_two_waits_until_every_step_one_picture_was_answered(stage):
    d = direct(stage, plan())
    state = json.loads((stage / P.DRAW_STATE).read_text(encoding="utf-8"))
    later = state["rest"][0]
    wait = P.gate(stage, [later])
    assert wait and "step 1 comes first" in wait
    res = T.draw_many(str(stage), [{"id": later, "prompt": "x"}])
    assert not res.ok and "not step 1 of the drawing" in res
    # a step 2 picture under a new id is held back all the same
    assert P.gate(stage, ["ann_something_new"])
    for aid in state["first"]:
        if not (stage / "assets" / f"{aid}.png").exists():
            _draw_file(stage, aid)
    assert "story(p, \"looked\"" in P.gate(stage, [later])
    prompts = S.build(stage, d.story).prompts
    moment = next(a for a in state["first"] if a.startswith("ann_") and a != "ann_sheet")
    text, ok = P.looked(stage, {state["first"][0]: "ok"}, prompts)
    assert not ok and 'say what you see after "ok"' in text
    text, ok = P.looked(stage, {a: f"ok: picture {a} shown whole" for a in state["first"] if a != moment}
                        | {moment: "the key is missing"}, prompts)
    assert ok and f'{{"id": "{moment}", "fix": "the key is missing"}}' in text
    # the redraw is given by id: draw_many fills the plan's prompt and adds the fix
    row = P.fill([{"id": moment, "fix": "the key is missing"}], prompts)[0]
    assert row["prompt"].startswith(prompts[moment]["prompt"]) and "do not repeat this: the key is missing." in \
        row["prompt"] and row["style_ref_asset"] == prompts[moment]["style_ref_asset"]
    assert P.gate(stage, [later])                       # the one with a problem is still open
    time.sleep(0.02)
    _draw_file(stage, moment)                           # drawn again
    os.utime(stage / "assets" / f"{moment}.png")
    text, ok = P.looked(stage, {moment: "ok: Ann holds the iron key up high"}, prompts)
    assert ok and "step 1 is done" in text and P.gate(stage, [later]) is None
    # the plan now lists step 2
    rep = S.build(stage, d.story)
    steps = "\n".join(P.plan_steps(stage, rep) or [])
    assert "Step 2 of 2" in steps and later in steps


def test_an_answer_for_a_picture_not_in_step_one_or_not_drawn_says_so(stage):
    direct(stage, plan())
    state = json.loads((stage / P.DRAW_STATE).read_text(encoding="utf-8"))
    text, ok = P.looked(stage, {"nobody_here": "ok: a street", state["first"][0]: "ok: a street of shops"}, {})
    assert not ok and "is not a step 1 picture" in text


# ------------------------------------------------------------------ fix from pictures
def test_a_render_waits_for_an_answer_per_sheet_and_a_change_on_that_sheet(stage, monkeypatch):
    R.save(stage, plan())
    direct(stage, plan())
    review = stage / "build" / "review"
    review.mkdir(parents=True, exist_ok=True)
    for k in (1, 2):
        Image.new("RGB", (8, 8)).save(review / f"sheet_0{k}.png")
    pics = P._pictures(stage)
    cut = pics[len(pics) // 2].t0
    monkeypatch.setattr(P, "_spans", lambda root, n: [(0.0, cut), (cut, 99.0)])
    ask = P.after_render(stage)
    assert 'story(p, "seen"' in ask and "sheets 1-2" in ask
    assert "answer for the 2 review sheets" in P.render_gate(stage)
    text, ok = P.seen(stage, {"1": "nothing"})
    assert not ok and "sheet(s) 2" in text
    # "nothing" alone is no proof of looking: it says what the sheet shows, in words of its own per sheet
    text, ok = P.seen(stage, {"1": "nothing", "2": "nothing"})
    assert not ok and "say what the sheet shows" in text
    text, ok = P.seen(stage, {"1": "nothing: the street, the kitchen", "2": "nothing: the street, the kitchen"})
    assert not ok and "the same words" in text
    text, ok = P.seen(stage, {"1": "nothing: Ann holds the key up in the street", "sheet_02": "Bob covers Ann's face"})
    assert ok and "sheet 2: Bob covers Ann's face" in text
    assert "nothing changed on sheet 2" in P.render_gate(stage)
    # a word changed in a row of sheet 1, or a drawing of sheet 1 redrawn, does not fix sheet 2
    data = json.loads((stage / "screenplay.json").read_text(encoding="utf-8"))
    data["lines"][0]["pictures"][0]["does"] += " "
    (stage / "screenplay.json").write_text(json.dumps(data), encoding="utf-8")
    first = pics[0]
    time.sleep(0.02)
    _draw_file(stage, f"{first.who}_{first.pose}")
    assert "nothing changed on sheet 2" in P.render_gate(stage)
    late = pics[-1]
    _draw_file(stage, f"{late.who}_{late.pose}")        # a drawing on sheet 2 changed
    assert P.render_gate(stage) is None
    res = T.story(str(stage), "seen", answers={"1": "nothing"})
    assert not res.ok


# ------------------------------------------------------------------ the tool gaps the benchmark met
def _figure(path, w=300, h=600, head=(100, 12, 200, 112), body=None):
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.ellipse(head, fill=(250, 245, 230, 255), outline=(20, 20, 20, 255), width=8)
    for line in body or []:
        d.line(line, fill=(20, 20, 20, 255), width=8)
    im.save(path)


def test_a_sitting_drawing_keeps_the_size_of_the_person(stage):
    a = stage / "assets"
    stand = [(150, 112, 150, 400), (150, 400, 70, 596), (150, 400, 230, 596), (150, 180, 40, 260), (150, 180, 260, 260)]
    _figure(a / "ann_neutral.png", body=stand)
    _figure(a / "ann_explain.png", body=stand)
    # a sitting drawing: about two thirds the height, the same head
    _figure(a / "ann_worried.png", 300, 400, head=(100, 12, 200, 112),
            body=[(150, 112, 150, 300), (150, 300, 280, 300), (280, 300, 280, 396), (150, 180, 260, 240)])
    raw = json.loads((stage / "project.json").read_text(encoding="utf-8"))
    raw["assets"]["ann_worried"].update(width=300, height=400)
    (stage / "project.json").write_text(json.dumps(raw), encoding="utf-8")
    story = {"story": 1, "cast": {"ann": {"name": "Ann", "who": "a baker in her thirties",
                                         "poses": ["neutral", "explain", "worried"]}},
             "sets": {"shop": {}}, "scenes": [{"start": "1", "set": "shop",
                                                "people": {"ann": {"at": "middle", "pose": "neutral"}}}]}
    b = S.Build(stage, story)
    b.run()
    up, sit = b.figure("ann", "neutral", 540, False, 1), b.figure("ann", "worried", 540, False, 1)
    head = lambda f: f["headbox"][2] - f["headbox"][0]  # noqa: E731
    assert head(sit) == pytest.approx(head(up), rel=0.1)
    assert sit["h"] < 0.8 * up["h"]                     # by its height it would stand as tall as the standing one


def one_line(project):
    from test_story import voice
    voice(project, [("Ann holds up the key.", 0.0, 2.4)])


def test_a_thing_sits_at_a_given_height_and_a_stamp_sits_on_a_thing(stage):
    one_line(stage)
    story = {"story": 1, "cast": {"ann": {"name": "Ann", "who": "a baker in her thirties", "poses": ["neutral"]}},
             "sets": {"shop": {}}, "props": {"key": {"w": 0.2}},
             "scenes": [{"start": "1", "set": "shop", "people": {"ann": {"at": "left", "pose": "neutral"}},
                         "things": [{"prop": "key", "do": "appear", "at": 0.7, "y": 0.3, "on": "1"}],
                         "words": [{"kind": "stamp", "text": "NO", "of": "key", "on": "1+0.5"}]}]}
    b = S.Build(stage, story)
    rep = b.run()
    assert rep.errors == [], rep.errors
    it = b.scenes[0]["items"][0]
    assert abs((it["y"] - it["h"] / 2) - 0.3 * b.H) < 0.02 * b.H or abs(it["y"] - 0.3 * b.H) < 0.2 * b.H
    stamp = next(w for w in b.scenes[0]["words"] if w["kind"] == "stamp")
    assert stamp.get("pinned") and abs(stamp["x"] - it["x"]) < 0.05 * b.W


def test_a_person_carrying_a_thing_glides_in_the_drawing_that_holds_it(stage):
    one_line(stage)
    story = {"story": 1, "cast": {"ann": {"name": "Ann", "who": "a baker in her thirties",
                                         "poses": ["neutral", "hold_up", "walk", "walk_pass"],
                                         "walk": ["walk", "walk_pass"], "holds": {"hold_up": "key"}}},
             "sets": {"shop": {}}, "props": {"key": {"w": 0.1}},
             "scenes": [{"start": "1", "set": "shop",
                         "people": {"ann": {"at": "left", "pose": "hold_up",
                                            "exit": {"by": "walk", "on": "1+1.0", "to": "off_right"}}}}]}
    rep = S.build(stage, story)
    assert rep.errors == [], rep.errors
    walks = rep.compiled["scenes"][0]["people"][0]["walks"]
    assert walks and walks[-1].get("glide") is True


def test_hands_may_meet_for_a_pair_the_scene_names(stage):
    one_line(stage)
    base = {"story": 1, "cast": {"ann": {"name": "Ann", "who": "a baker in her thirties", "poses": ["neutral"]},
                                 "bob": {"name": "Bob", "who": "an old landlord in a coat", "poses": ["neutral"]}},
            "sets": {"shop": {}},
            "scenes": [{"start": "1", "set": "shop", "people": {"ann": {"at": 0.42, "pose": "neutral"},
                                                                "bob": {"at": 0.58, "pose": "neutral",
                                                                        "mirror": True}}}]}
    assert any("overlap" in e for e in S.build(stage, base).errors)
    met = copy.deepcopy(base)
    met["scenes"][0]["touch"] = [["ann", "bob"]]
    assert not any("overlap" in e for e in S.build(stage, met).errors)


def test_the_draw_tool_takes_a_prompt_with_the_whole_look(stage):
    import importlib

    from reelsmith import stock
    Dw = importlib.import_module("reelsmith.providers.draw")
    assert Dw.MAX_PROMPT_CHARS >= 3000 and stock.PROMPT_MAX == Dw.MAX_PROMPT_CHARS


# ------------------------------------------------------------------ what the reviews found let through
def test_a_film_of_stock_gestures_is_refused(stage):
    script = plan()
    lazy = ["raises one hand", "raises both hands", "points one finger", "holds the key up"]
    k = 0
    for x in script["lines"]:
        for p in x["pictures"]:
            p["does"] = lazy[k % len(lazy)]
            k += 1
            if "with" in p:
                p["with"]["does"] = lazy[k % len(lazy)]
    e = errors(stage, script, "shows nothing the viewer can see")
    assert "a raised hand, a pointing finger or holding the thing is not a moment" in e


def test_an_object_named_only_in_words_is_refused_and_by_draws_a_thing_with_the_person(stage):
    script = plan()
    ln(script, 5)["pictures"][0]["does"] = "sits in a wooden bathtub, scrubbing his back"
    e = errors(stage, script, "wooden bathtub")
    assert 'which is not in things' in e and '"by"' in e and '"bathtub": {"what"' in e
    # named in things but not given to the picture
    script = plan()
    script["things"]["bench"] = {"what": "a green park bench"}
    ln(script, 5)["pictures"][0]["does"] = "sits on the bench hugging her knees, shivering"
    assert 'write "holds": "bench"' in errors(stage, script, "does not draw it")
    ln(script, 5)["pictures"][0]["by"] = "bench"
    ln(script, 1)["pictures"][0]["by"] = "bench"          # drawn twice: its own picture keeps it alike
    d = direct(stage, script)
    assert d.errors == [], d.errors
    rep = S.build(stage, d.story)
    pid = next(p for p, t in d.story["cast"]["ann"]["beside"].items() if "sits on the bench" in
               d.story["cast"]["ann"]["draw"][p])
    row = rep.prompts[f"ann_{pid}"]
    assert "a green park bench" in row["prompt"] and "alone, nothing else in the picture" not in row["prompt"]
    # the thing beside the person is shown as its own picture, never as a thing in the hands
    assert row["near_asset"] == "bench" and "hold_asset" not in row and "bench" in rep.missing


def test_a_short_word_of_the_held_thing_names_it(stage):
    script = plan()
    script["things"]["goldcup"] = {"what": "a tall golden championship trophy cup with two handles"}
    pic = ln(script, 5)["pictures"][0]
    pic["does"] = "hoists the golden cup over his head with both hands"
    pic["holds"] = "goldcup"
    assert not any("cup" in e and "does" in e for e in direct(stage, script).errors)
    # not held: the error names the thing it is, not a new one to add
    del pic["holds"]
    e = errors(stage, script, '"golden cup"')
    assert 'the thing "goldcup"' in e and 'write "holds": "goldcup"' in e.lower() and '"cup": {"what"' not in e


def test_another_cup_or_a_word_inside_a_thing_s_name_is_not_that_thing():
    things = {"goldcup": SimpleNamespace(what="a tall golden championship trophy cup"),
              "pennant": SimpleNamespace(what="a red felt pennant")}
    assert P._same_thing(things, "golden cup", "cup") == "goldcup" and P._same_thing(things, "cup", "cup") == "goldcup"
    assert P._same_thing(things, "paper cup", "cup") is None
    assert P._same_thing(things, "pen", "pen") is None


def test_arms_over_the_head_drop_the_hands_below_the_head_clause():
    from reelsmith import stock
    look = {"character": "Ink lines.", "set": "Ink.", "prop": "Ink."}
    cast = {"id": "ann", "who": "a baker"}
    up = stock.pictures_for("pose", {"id": "cheer", "view": "front", "pose": "throws both arms up, laughing"},
                            look, True, cast)[0]["prompt"]
    low = stock.pictures_for("pose", {"id": "sniff", "view": "front", "pose": "sniffs the air, eyes shut"},
                             look, True, cast)[0]["prompt"]
    assert "hands stay below the top of the head" not in up and "hands stay below the top of the head" in low
    assert "In a front view" in low
    stick = stock.pictures_for("pose", {"id": "w", "view": "front", "pose": "writes with a stick in the sand"},
                               look, True, cast)[0]["prompt"]
    assert "no staff, stick" not in stick


def test_a_hold_on_another_person_needs_one_drawing_of_both(stage):
    script = plan()
    ln(script, 4)["pictures"][1] = {"on": "blocks", "who": "bob", "does": "grabs ann by the arm, scowling"}
    e = errors(stage, script, "holds on to another person")
    assert '"touch": true' in e and '"who": "ann"' in e
    ln(script, 4)["pictures"][1]["with"] = {"who": "ann", "does": "pulls away, wincing"}
    assert 'write "touch": true' in errors(stage, script, "holds on to")
    ln(script, 4)["pictures"][1]["touch"] = True
    d = direct(stage, script)
    assert d.errors == [], d.errors
    fid = next(c for c in d.story["cast"] if d.story["cast"][c].get("pair"))
    text = next(iter(d.story["cast"][fid]["draw"].values()))
    # the artist gets a description of the other person, never a cast id
    assert "grabs the baker by the arm" in text and " ann " not in f" {text} "


def test_a_moment_in_other_clothes_is_drawn_in_them(stage):
    script = plan()
    ln(script, 5)["pictures"][0]["wears"] = "a thick wool blanket over her shoulders"
    d = direct(stage, script)
    assert d.errors == [], d.errors
    rep = S.build(stage, d.story)
    pid = next(iter(d.story["cast"]["ann"]["wears"]))
    prompt = rep.prompts[f"ann_{pid}"]["prompt"]
    assert "wearing a thick wool blanket over her shoulders, not the clothes of the sheet" in prompt
    assert "in exactly the clothes of the sheet" not in prompt


def test_the_one_place_message_names_the_lines_that_move_and_following_it_passes(stage):
    import re
    script = plan()
    ln(script, 2)["pictures"][1]["does"] = "pulls the tray of loaves off the counter, beaming"
    for x in script["lines"]:
        for p in x["pictures"]:
            if p.get("where"):
                p["where"] = "shop"
    e = errors(stage, script, "one place holds at most 40%")
    assert '"where": "shop2"' in e, e
    for new, what in (("shop2", "a back yard behind the bakery: a wooden fence, a water pump, sacks of flour, a "
                               "washing line"),
                      ("shop3", "a market square: a fountain, fruit stalls, a church tower, a clock")):
        m = re.search(rf'write "where": "{new}" on ((?:line \d+ picture \d+(?:, )?)+)', e)
        if not m:
            continue
        script["sets"][new] = {"what": what}
        for n, k in re.findall(r"line (\d+) picture (\d+)", m.group(1)):
            ln(script, int(n))["pictures"][int(k) - 1]["where"] = new
    d = direct(stage, script)
    assert not [x for x in d.errors if "one place holds" in x], d.errors


def test_thin_places_and_one_place_twice_are_refused(stage):
    script = plan()
    script["sets"]["shop"]["what"] = "a bakery"
    assert "too thin to draw" in errors(stage, script, "sets.shop")
    script = plan()
    script["sets"]["door"]["what"] = script["sets"]["shop"]["what"].replace("an empty bakery", "another corner")
    assert "describe the same place" in errors(stage, script, "describe the same place")


def test_every_kind_of_problem_is_shown_the_plan_shape_first(stage):
    script = plan()
    for x in script["lines"]:
        for p in x["pictures"]:
            p["does"] = "stands there"
            if p.get("where"):
                p["where"] = "shop"
    ln(script, 5)["pictures"][0]["card"] = "she waits outside all night"
    ln(script, 6)["pictures"][0]["with"]["holds"] = "key"   # a field problem: the director stops early
    d = direct(stage, script)
    shown = P.order(d.errors)
    assert any("one place holds" in e for e in shown) and any("repeats the narration" in e for e in shown)
    assert shown.index(next(e for e in shown if "one place holds" in e)) < \
        shown.index(next(e for e in shown if "shows nothing" in e))
    # every problem is shown, none hidden behind a count
    assert len(shown) == len(d.errors) and not any("more" in e and e.startswith("(") for e in shown)


def test_a_long_picture_gets_as_many_words_as_it_needs_never_inside_a_name(stage):
    from test_story import voice
    voice(stage, [("偷走蒙娜丽莎的不是神偷。", 0.0, 2.3),
                  ("是个从意大利来的工人，在卢浮宫装过玻璃，把画藏在自己巴黎的屋里两年多。", 2.5, 9.4)])
    script = {"cast": {"ann": {"name": "佩鲁贾", "who": "a slim workman with a flat cap", "aka": ["意大利"],
                               "lead": True}},
              "sets": plan()["sets"],
              "things": {}, "lines": [
                  {"n": 1, "pictures": [{"where": "street", "who": "ann", "does": "tiptoes past, glancing back "
                                                                                     "over his shoulder"}]},
                  {"n": 2, "pictures": [{"who": "ann", "does": "rubs his hands together, grinning greedily"}]}]}
    e = errors(stage, script, "line 2 picture 1")
    assert "add 3 pictures" in e and e.count('"on": "') == 3
    assert '"on": "大利' not in e and '"on": "利来' not in e


def test_a_repeated_picture_and_a_named_person_not_shown_are_refused(stage):
    script = plan()
    pics = ln(script, 2)["pictures"]
    pics[1] = dict(pics[0], on="baker")
    assert "same as the picture before" in errors(stage, script, "same as the picture before")
    script = plan()
    ln(script, 4)["pictures"] = [{"who": "ann", "does": "kicks the shut door, fists clenched, red-faced"},
                                 {"on": "blocks", "who": "ann", "does": "slumps against the door, both palms flat on it"}]
    e = errors(stage, script, "but no picture of it shows")
    assert "line 4 says Bob (bob)" in e and '"on": "Bob"' in e


def test_a_thing_held_is_not_also_worn(stage):
    script = plan()
    script["cast"]["ann"]["who"] = "a baker in her thirties, white apron, an iron key on a string round her neck"
    assert "every drawing would show two" in errors(stage, script, '"who" has a key')


def test_the_first_step_draws_the_hardest_moments(stage):
    script = plan()
    ln(script, 6)["pictures"][0] = {"where": "door", "who": "bob", "does": "shakes her hand warmly",
                                    "with": {"who": "ann", "does": "shakes his hand, beaming"}, "touch": True}
    d = direct(stage, script)
    assert d.errors == [], d.errors
    first = json.loads((stage / P.DRAW_STATE).read_text(encoding="utf-8"))["first"]
    assert any(a.startswith("pair1_") for a in first)


def test_two_people_keep_their_sides_from_cut_to_cut(stage):
    script = plan()
    ln(script, 4)["pictures"][0]["with"]["does"] = "steps back, both palms up"
    # line 4 names bob first, line 3 ann first: bob must stay right
    d = direct(stage, script)
    assert d.errors == [], d.errors
    sc = {s["id"]: s for s in d.story["scenes"]}
    for sid in ("l3", "l4"):
        two = sc[sid]["people"]
        assert two["ann"]["at"] < two["bob"]["at"] and two["bob"].get("mirror") and not two["ann"].get("mirror")


def test_someone_who_walks_in_enters_and_someone_who_walks_off_leaves(stage):
    script = plan()
    ln(script, 8)["pictures"][0]["does"] = "strides in sniffing the air, eyes shut, smiling"
    ln(script, 8)["pictures"][1] = {"on": "bread", "who": "ann", "does": "walks off munching bread from the tray",
                                    "holds": "tray"}
    d = direct(stage, script)
    assert d.errors == [], d.errors
    scenes = [s for s in d.story["scenes"] if s["id"].startswith("l8")]
    ann = [s["people"]["ann"] for s in scenes]
    assert ann[0].get("enter", {}).get("by") == "walk" and ann[-1].get("exit", {}).get("by") == "walk"
    assert S.build(stage, d.story).errors == []


def test_a_question_mark_sits_beside_the_head_not_on_it(stage):
    one_line(stage)
    a = stage / "assets"
    _figure(a / "ann_neutral.png", body=[(150, 112, 150, 400), (150, 400, 70, 596), (150, 400, 230, 596)])
    story = {"story": 1, "cast": {"ann": {"name": "Ann", "who": "a baker in her thirties", "poses": ["neutral"]}},
             "sets": {"shop": {}}, "scenes": [{"start": "1", "set": "shop",
                                                "people": {"ann": {"at": "middle", "pose": "neutral"}},
                                                "marks": [{"mark": "question", "of": "ann", "on": "1"}]}]}
    b = S.Build(stage, story)
    rep = b.run()
    assert rep.errors == [], rep.errors
    mk = b.cur["marks"][0] if getattr(b, "cur", None) and b.cur.get("marks") else b.scenes[0]["marks"][0]
    f = b.figure("ann", "neutral", mk["x"], False, 1)
    hb = b.figure("ann", "neutral", 0.5 * b.W, False, 1)["headbox"]
    assert mk["x"] > hb[2] or mk["x"] < hb[0]
    assert f


def test_a_stamp_goes_across_a_bubble_of_the_picture(stage):
    script = plan()
    ln(script, 3)["pictures"][1] = {"on": "for", "who": "ann", "does": "wags one finger, scowling at the idea",
                                    "bubble": "Bob counting a pile of gold coins", "stamp": "NO"}
    d = direct(stage, script)
    assert d.errors == [], d.errors
    words = [w for s in d.story["scenes"] for w in s.get("words", []) if w["kind"] == "stamp"]
    assert words and words[0]["of"].startswith("bubble_")


def test_one_drawing_of_two_is_seen_whole_and_a_picture_has_one_sound(stage):
    script = plan()
    ln(script, 6)["pictures"][0] = {"where": "door", "who": "bob", "does": "shakes her hand warmly",
                                    "with": {"who": "ann", "does": "shakes his hand, beaming"}, "touch": True,
                                    "mark": "sparkles", "card": "1999"}
    d = direct(stage, script)
    assert d.errors == [], d.errors
    sc = next(s for s in d.story["scenes"] if s["id"] == "l6")
    assert sc["shots"][0]["shot"] == "wide"
    assert len([s for s in sc["sounds"] if s["on"] == "6"]) == 1
    assert S.build(stage, d.story).errors == []


# ------------------------------------------------------------------ what a weak model met
def test_words_of_how_the_hands_move_are_not_things_and_the_fix_names_the_noun():
    allowed = {"handcuffs", "coin", "curtains", "key", "rags", "coat"}
    for text in ("snaps the handcuffs open with a flick of both wrists", "flips the coin forward",
                 "twists the key hard", "holds the opened handcuffs high", "pulls the curtain aside",
                 "waves the torn rags of his coat"):
        assert P.objects(text, allowed) == [], text
    # a possessive names a thing as an article does; the noun names it, never a word after it
    assert P.objects("checks his silver watch", allowed) == ["silver watch"]
    assert P.objects("waves the torn flags of", allowed) == ["torn flags"]
    # a preposition ends the phrase: "statue before" is never a thing called "before"
    assert P.objects("stands beside the finished statue before the doorway", {"statue", "doorway"}) == []


def test_a_drawing_added_after_step_one_is_listed_and_never_waits_on_it(stage):
    d = direct(stage, plan())
    state = json.loads((stage / P.DRAW_STATE).read_text(encoding="utf-8"))
    state["done"] = True
    (stage / P.DRAW_STATE).write_text(json.dumps(state), encoding="utf-8")
    rep = S.build(stage, d.story)
    steps = "\n".join(P.plan_steps(stage, rep) or [])
    # step 1 files drawn again later (a comparison's redraw) leave the answers older than the files
    assert "After step 1" not in steps and "Step 2 of 2" in steps and 'draw_many(p, [{"id": "' in steps


def test_an_object_not_in_things_offers_rewriting_does_first(stage):
    script = plan()
    ln(script, 5)["pictures"][0]["does"] = "sits on the kerb winding his silver watch, shivering"
    e = errors(stage, script, "silver watch")
    assert 'write "does" without it' in e and 'add "watch"' in e


def test_answers_are_judged_by_their_head():
    for fine in ("ok: the painting is in his hands, not on the wall", "ok: 手里拿着画，没缺东西",
                 "nothing: 他不对劲地低着头", "好的：街道两边是商店", "keep: the hat cannot be drawn smaller"):
        assert P.is_ok(fine), fine
    for wrong in ("ok, but the key is missing", "the key is missing", "not ok: two heads", "但是钥匙不见了"):
        assert not P.is_ok(wrong), wrong


def test_a_step_one_picture_can_be_skipped_and_directing_again_keeps_the_key_moments(stage):
    direct(stage, plan())
    state = json.loads((stage / P.DRAW_STATE).read_text(encoding="utf-8"))
    moment = next(a for a in state["first"] if a.startswith(("ann_", "bob_")) and not a.endswith("_sheet"))
    text, ok = P.looked(stage, {moment: "skip"}, {})
    assert not ok and 'say why after "skip:"' in text
    text, ok = P.looked(stage, {moment: "skip: the two hands never meet"}, {})
    assert ok and "drawn with step 2" in text
    state = json.loads((stage / P.DRAW_STATE).read_text(encoding="utf-8"))
    assert moment not in state["first"] and moment in state["rest"]
    keep = state["moments"]
    direct(stage, plan())
    again = json.loads((stage / P.DRAW_STATE).read_text(encoding="utf-8"))
    assert again["moments"] == [m for m in keep if m != moment] and moment not in again["first"]
    # a stuck step 1 says how to get past it
    assert "skip: <why>" in P.gate(stage, [again["rest"][0]])


def test_the_plan_gives_drawings_by_id_and_check_points_to_the_plan(stage):
    d = direct(stage, plan())
    rep = S.build(stage, d.story)
    steps = "\n".join(P.plan_steps(stage, rep) or [])
    assert 'draw_many(p, [{"id": "' in steps and '"prompt"' not in steps
    assert rep.two_steps and 'story(p, "plan") lists the drawing calls in two steps' in rep.r7()
    filled = P.fill([{"id": rep.draw_rows[0]["id"]}], rep.prompts)[0]
    assert filled == rep.prompts[rep.draw_rows[0]["id"]]


def test_a_plan_over_the_drawing_tries_is_refused_with_what_to_repeat(stage):
    ws = stage.parent.parent / "workspace.json"
    ws.write_text('{"profile": "vertical", "locale": "en", "providers": {"image": {"max_draws": 24}}}',
                  encoding="utf-8")
    e = errors(stage, plan(), "tries left")
    assert "kept for drawing again" in e and "word for word" in e
    assert not (stage / P.DRAW_STATE).exists()          # a refused plan sets no drawing steps


def test_a_render_after_a_new_sound_is_not_called_done(stage):
    direct(stage, plan())
    review = stage / "build" / "review"
    review.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (8, 8)).save(review / "sheet_01.png")
    (stage / "out").mkdir(exist_ok=True)
    (stage / "out" / "film.mp4").write_bytes(b"x")
    P.after_render(stage)
    text, ok = P.seen(stage, {"1": "nothing: Ann holds the key up in the street"})
    assert ok and "the film is done" in P.render_gate(stage)
    time.sleep(0.02)
    (stage / "assets" / "sfx_new.wav").write_bytes(b"RIFF")
    later = time.time() + 5
    os.utime(stage / "assets" / "sfx_new.wav", (later, later))
    assert P.render_gate(stage) is None
    # a sheet that cannot be fixed is kept with why, and answering it alone keeps the others' answers
    text, ok = P.seen(stage, {"1": "keep: the street is as the plan says"})
    assert ok


def test_plot_problems_come_with_picture_problems_and_pictures_count_from_one(stage):
    script = plan()
    ln(script, 2)["pictures"][0]["with"] = {"who": "bob", "does": "peers in at the window, frowning"}
    ln(script, 7)["pictures"][0]["does"] = "throws both arms up, kicking one heel by the lantern"
    d = direct(stage, script)
    assert any("lantern" in e for e in d.errors) and any("before the narration introduces" in e for e in d.errors)
    script = plan()
    ln(script, 2)["pictures"][1]["colour"] = "red"
    rows = R.direct(stage, script).errors
    assert any("line 2 picture 2" in e for e in rows), rows


# ------------------------------------------------------------------ a group seen as one
def _crowd(who: str, group: int | None = 4) -> dict:
    s = plan()
    s["cast"]["crowd"] = {"name": "", "who": who, **({"group": group} if group else {})}
    ln(s, 5)["pictures"].append({"on": "outside", "who": "crowd", "does": "peers at her together, whispering behind "
                                                                       "their hands"})
    return s


MIXED = "a crowd of neighbours: a tall man in a top hat, a short woman in a bonnet, a boy in a cap, an old man"


def test_a_crowd_written_as_one_person_is_refused_with_how_to_write_a_group(stage):
    e = errors(stage, _crowd("a crowd of four neighbours in dark coats", None), "is several people")
    assert '"group": <how many, 2-6>' in e and '"group": 4' in e
    e = errors(stage, _crowd("a crowd of neighbours in dark coats"), "describes 1 of them")
    assert "height, hat and clothes" in e
    s = plan()
    s["cast"].update({f"fan{k}": {"name": "", "who": "a neighbour in a dark coat"} for k in (1, 2, 3)})
    assert '"fan" with "group": 3' in errors(stage, s, "one group split into entries")
    s = plan()
    ln(s, 8)["pictures"][1] = {"on": "bread", "who": "a crowd", "does": "sniffs the air, smiling"}
    assert '"group"' in errors(stage, s, 'is not in cast')


def test_a_group_is_one_wide_drawing_of_different_people_from_a_sheet_of_them(stage):
    d = direct(stage, _crowd(MIXED))
    assert d.errors == [], d.errors
    assert d.story["cast"]["crowd"]["group"] == 4
    sc = next(sc for sc in d.story["scenes"] if "crowd" in sc["people"])
    assert sc["shots"][0]["shot"] == "wide" and "enter" not in sc["people"]["crowd"]
    rep = S.build(stage, d.story)
    sheet = rep.prompts["crowd_sheet"]
    assert sheet["prompt"].startswith("Model sheet of a group of 4 different people") and "No two alike" in \
        sheet["prompt"]
    pose = rep.prompts[f"crowd_{sc['people']['crowd']['pose']}"]
    assert pose["size"] == "1:1" and pose["style_ref_asset"] == "crowd_sheet"
    assert pose["prompt"].startswith("The same 4 different people") and "one group" in pose["prompt"]


def test_a_groups_sheet_drawn_as_one_person_is_drawn_again(stage):
    d = direct(stage, _crowd(MIXED))
    pose = next(sc for sc in d.story["scenes"] if "crowd" in sc["people"])["people"]["crowd"]["pose"]
    data = json.loads((stage / "project.json").read_text(encoding="utf-8"))
    for aid, note in (("crowd_sheet", "Character model sheet of one original character"),
                      (f"crowd_{pose}", "The same character as the reference model sheet")):
        Image.new("RGBA", (300, 600), (20, 20, 20, 255)).save(stage / "assets" / f"{aid}.png")
        data["assets"][aid] = {"path": f"assets/{aid}.png", "kind": "image", "alpha": True, "width": 300,
                               "height": 600, "note": note}
    (stage / "project.json").write_text(json.dumps(data), encoding="utf-8")
    rep = S.build(stage, d.story)
    assert {"crowd_sheet", f"crowd_{pose}"} <= set(rep.missing)
    for aid in ("crowd_sheet", f"crowd_{pose}"):
        data["assets"][aid]["note"] = "The same 4 different people as the reference group sheet"
    (stage / "project.json").write_text(json.dumps(data), encoding="utf-8")
    assert not {"crowd_sheet", f"crowd_{pose}"} & set(S.build(stage, d.story).missing)


def test_with_a_look_a_group_is_drawn_wide_as_its_different_people():
    from reelsmith import stock
    look = {"character": "STYLE-C.", "set": "STYLE-S.", "prop": "STYLE-P.", "mouth": "shut"}
    cast = {"id": "crowd", "who": MIXED, "group": 4}
    sheet = stock.sheet_picture(cast, look, True)
    assert sheet["prompt"].startswith("Model sheet of a group of 4") and sheet["prompt"].endswith("STYLE-C.")
    rows = stock.pictures_for("pose", {"id": "gawk", "view": "front", "pose": "pointing at the wall"}, look, True,
                              cast)
    assert rows[0]["size"] == "1:1" and rows[0]["style_ref_asset"] == "crowd_sheet"
    assert rows[0]["prompt"].startswith("The same 4 different people") and "as one group" in rows[0]["prompt"]
    one = stock.pictures_for("pose", {"id": "gawk", "view": "front", "pose": "pointing"}, look, True,
                             {"id": "ann", "who": "a baker"})
    assert one[0]["size"] == "2:3" and "group" not in one[0]["prompt"]


def test_a_place_is_drawn_with_a_small_plain_patch_behind_the_heads_and_its_things_close_round_it(stage):
    from reelsmith.providers.draw import plate_heads
    d = direct(stage, plan())
    assert d.errors == [], d.errors
    b = S.Build(stage, d.story)
    rep = b.run()
    top, bottom = b.head_band()
    assert 0.1 < top < bottom < 0.4
    prompt = rep.prompts["street_plate"]["prompt"]
    assert plate_heads(top, bottom) in prompt and "nothing hung on or set into the wall" in prompt
    assert f"from {top:.0%} to {bottom:.0%}" in prompt and "across the middle fifth" in prompt
    # the wall runs on behind the heads: never a blank patch
    assert "runs on unbroken behind the people" in prompt and "never a blank" in prompt
    # the trade's things close beside the heads, in the accent colours, and one large thing at one side
    assert "at shoulder to head height" in prompt and "trade and time" in prompt and "accent colours" in prompt
    assert "one large thing stands at one side" in prompt and len(prompt) <= 3200


def test_one_person_whose_who_mentions_others_is_never_made_a_group(stage):
    for who in ("a slim Italian workman with a moustache who owes many debts",
                "a police inspector who leads a group of detectives, in a long coat",
                "an old landlord who has seen several tenants come and go"):
        s = plan()
        s["cast"]["bob"]["who"] = who
        d = direct(stage, s)
        assert not [e for e in d.errors if "several people" in e or "group" in e], (who, d.errors)
    s = plan()
    s["cast"]["bob"]["who"] = "a police inspector who leads a group of detectives, in a long coat"
    assert any("names a group. If bob is one person, this is fine" in w for w in direct(stage, s).warnings)


def test_a_group_of_alike_people_or_too_few_described_is_refused(stage):
    e = errors(stage, _crowd("four tourists, all in identical grey coats, with cameras"), "makes them alike")
    assert '"identical"' in e
    s = _crowd("a crowd: a tall man in a top hat, a woman in a bonnet, a boy in a cap", 6)
    assert "name at least 4" in errors(stage, s, "describes 3 of them")


def test_numbered_people_told_apart_are_not_a_group(stage):
    s = plan()
    s["cast"].update({"louis14": {"name": "", "who": "the old Sun King in a huge curly black wig and ermine robe"},
                      "louis16": {"name": "", "who": "a young plump king with a powdered white wig, blue coat"}})
    assert not [e for e in direct(stage, s).errors if "split into entries" in e]


def test_a_group_takes_no_second_person_and_never_walks(stage):
    s = _crowd(MIXED)
    ln(s, 5)["pictures"][-1]["with"] = {"who": "ann", "does": "hides her face"}
    assert "Make it two pictures" in errors(stage, s, "takes no \"with\"")
    s = _crowd(MIXED)
    ln(s, 5)["pictures"][-1]["does"] = "walks in together, whispering behind their hands"
    assert "where they stand" in errors(stage, s, "cannot walk in or off")


def test_a_drawn_group_fills_the_safe_width_and_gets_no_rim(stage):
    d = direct(stage, _crowd(MIXED))
    sc = next(sc for sc in d.story["scenes"] if "crowd" in sc["people"])
    pose = sc["people"]["crowd"]["pose"]
    data = json.loads((stage / "project.json").read_text(encoding="utf-8"))
    im = Image.new("RGBA", (900, 900), (0, 0, 0, 0))
    dr = ImageDraw.Draw(im)
    for k in range(4):                                                   # four people bunched in two rows
        x = 120 + 210 * k
        dr.ellipse([x - 60, 40 + 60 * (k % 2), x + 60, 160 + 60 * (k % 2)], fill=(30, 30, 30, 255))
        dr.rectangle([x - 20, 160 + 60 * (k % 2), x + 20, 890], fill=(30, 30, 30, 255))
    for aid in ("crowd_sheet", f"crowd_{pose}"):
        im.save(stage / "assets" / f"{aid}.png")
        data["assets"][aid] = {"path": f"assets/{aid}.png", "kind": "image", "alpha": True, "width": 900,
                               "height": 900, "note": "The same 4 different people as the reference group sheet"}
    (stage / "project.json").write_text(json.dumps(data), encoding="utf-8")
    d = direct(stage, _crowd(MIXED))
    assert d.errors == [], d.errors
    sc = next(sc for sc in d.story["scenes"] if "crowd" in sc["people"])
    b = S.Build(stage, d.story)
    b.run()
    who = sc["people"]["crowd"]
    f = b.figure("crowd", pose, who["at"] * b.W, False, who["size"])
    safe = b.profile.safe
    assert f["w"] == pytest.approx(P.GROUP_FILL * safe.w, rel=0.02) or f["top"] >= safe.y - 1
    assert safe.x - 1 <= f["left"] and f["right"] <= safe.x + safe.w + 1
    assert not any("halo" in r for p in b.rep.compiled["scenes"] for q in p["people"] if q["cast"] == "crowd"
                   for r in q["poses"].values())


def test_someone_walking_off_in_the_films_last_picture_is_not_cut_close_on_after_leaving(stage):
    s = plan()
    ln(s, 8)["pictures"][1] = {"on": "bread", "who": "ann", "does": "walks off with the tray, humming",
                               "holds": "tray"}
    d = direct(stage, s)
    assert d.errors == [], d.errors
    last = d.story["scenes"][-1]
    assert "exit" in last["people"]["ann"] and not any(sh["shot"] == "close" for sh in last["shots"])


# ------------------------------------------------------------------ heads kept off a busy wall
def _stager(ws, things=None):
    from types import SimpleNamespace as NS
    b = S.Build(ws, base())
    assert b.run().errors == []
    d = NS(b=b, W=b.W, script=NS(cast={}, things=things or {}))
    return P.Stager(d), b


def _alone(pose="think", thing=None):
    from types import SimpleNamespace as NS
    return NS(where="kitchen", figure=None, who="ann", pose=pose, other=None, opose=None, bubble=None, thing=thing)


def test_one_person_moves_aside_or_stands_back_from_a_lamp_touching_the_head_and_stays_put_on_a_plain_wall(ws):
    st, b = _stager(ws)
    assert st._quiet([_alone()], "s1", {"ann": 0.5}, 1.0, (0.0, -0.06, 0.06)) == {"ann": 0.5}
    assert "s1" not in st.back                                  # a plain wall: the middle at full size
    cx, cy, r = b.figure("ann", "think", 540, False, 1.0)["disc"]
    plate = Image.new("RGB", (1080, 1920), (240, 232, 214))
    ImageDraw.Draw(plate).ellipse([cx - 0.8 * r, cy - 2.2 * r, cx + 0.8 * r, cy - 0.95 * r], fill=(214, 160, 70))
    plate.save(ws / "assets" / "kitchen_plate.png")             # a brass lamp right on top of the head
    st, b = _stager(ws)
    xs = st._quiet([_alone()], "s1", {"ann": 0.5}, 1.0, (0.0, -0.06, 0.06, -0.1, 0.1))
    k = st.back.get("s1", 1.0)
    busy = b.head_busy({"plate": "kitchen_plate"}, "ann", "think", xs["ann"] * b.W, False, k)
    assert busy < b.head_busy({"plate": "kitchen_plate"}, "ann", "think", 540, False, 1.0) and busy <= S.HALO_BUSY
    # where the scenes before and after in that place stand her wins a near tie
    st, _ = _stager(ws)
    st.near = {"ann": [0.4]}
    assert st._quiet([_alone()], "s2", {"ann": 0.5}, 1.0, (0.0, -0.1, 0.1))["ann"] == 0.4


def test_a_thing_beside_one_person_moves_with_them_and_stays_inside_the_safe_area(ws):
    from types import SimpleNamespace as NS
    st, b = _stager(ws, {"coins": NS(w=0.2), "trunk": NS(w=0.3)})
    safe = b.profile.safe
    right = (safe.x + safe.w) / b.W
    assert st._thing_x("coins", 0.3, False) == pytest.approx(0.62)
    assert st._thing_x("coins", 0.5, False) + 0.1 <= right + 1e-9
    assert st._thing_x("coins", 0.3, True) == pytest.approx(0.66)
    assert st._room("coins") == pytest.approx(0.22) and st._room("trunk") == pytest.approx(P.THING_ROOM)
    assert st._bubble_max("bubble_x") >= 0.3 + P.THING_GAP + 0.04


def _solid_face(ws):
    im = Image.open(ws / "assets" / "ann_think.png")
    ImageDraw.Draw(im).ellipse([100, 12, 200, 112], fill=(255, 255, 255, 255), outline=(20, 20, 20, 255), width=8)
    im.save(ws / "assets" / "ann_think.png")


def test_a_head_standing_on_a_dome_behind_the_face_moves_off_it(ws):
    _solid_face(ws)
    st, b = _stager(ws)
    cx, cy, r = b.figure("ann", "think", 540, False, 1.0)["disc"]
    plate = Image.new("RGB", (1080, 1920), (240, 232, 214))
    ImageDraw.Draw(plate).ellipse([cx - 0.6 * r, cy - 0.6 * r, cx + 0.6 * r, cy + 0.4 * r], fill=(214, 120, 96))
    plate.save(ws / "assets" / "kitchen_plate.png")
    st, b = _stager(ws)
    assert st._quiet([_alone()], "s1", {"ann": 0.5}, 1.0, (0.0, -0.2, 0.2))["ann"] != 0.5


def test_a_scene_never_takes_over_a_shift_it_may_not_use_or_one_from_another_kind_of_scene(ws):
    from types import SimpleNamespace as NS
    st, _ = _stager(ws)
    bub = NS(**{**vars(_alone()), "bubble": "a cake"})
    st.last = (("kitchen", "thing", (("ann", 0.3),)), (0.16, 1.0), "s0")       # a thing scene before
    assert st._quiet([bub], "s1", {"ann": 0.3}, 1.0, (0.0, -0.04, -0.08)) == {"ann": 0.3}
    st.last = (("kitchen", "bubble", (("ann", 0.3),)), (0.16, 1.0), "s0")      # not a shift this scene allows
    assert st._quiet([bub], "s1", {"ann": 0.3}, 1.0, (0.0, -0.04, -0.08)) == {"ann": 0.3}
    st.last = (("kitchen", "bubble", (("ann", 0.3),)), (-0.04, 1.0), "s0")     # allowed and quiet: kept
    assert st._quiet([bub], "s1", {"ann": 0.3}, 1.0, (0.0, -0.04, -0.08)) == {"ann": 0.26}
    assert st._thing_at("bubble_cake", 0.5, 1) <= st._bubble_max("bubble_cake") + 1e-9   # never past its edge


def test_a_thing_goes_on_the_persons_left_when_only_that_keeps_the_head_off_a_busy_wall(ws):
    from types import SimpleNamespace as NS
    st, b = _stager(ws, {"coins": NS(w=0.2, at=None)})
    q = NS(**{**vars(_alone()), "thing": "coins"})
    xs, far, turn = st._beside([q], "ann", 1)
    assert st._quiet([q], "s1", xs, 1.0, far, turn, alt=st._beside([q], "ann", -1)) == {"ann": 0.3}
    assert "s1" not in st.turned                                              # a plain wall: the usual right
    plate = Image.new("RGB", (1080, 1920), (240, 232, 214))
    d = ImageDraw.Draw(plate)
    for y in range(0, 1100, 24):                                              # a window full of lines on the left
        d.line([0, y, 560, y], fill=(20, 20, 20), width=8)
    plate.save(ws / "assets" / "kitchen_plate.png")
    st, b = _stager(ws, {"coins": NS(w=0.2, at=None)})
    got = st._quiet([q], "s1", xs, 1.0, far, turn, alt=st._beside([q], "ann", -1))
    assert got["ann"] > 0.6 and "s1" in st.turned
    at = st._thing_at("coins", got["ann"], -1)
    assert at < got["ann"] - st._room("coins") + 1e-9 and at >= b.profile.safe.x / b.W + 0.1


def test_a_share_just_over_the_cap_never_reads_as_the_cap():
    assert P.over_share(0.4043, 0.40) == "40.5%" and P.over_share(0.40001, 0.40) == "40.1%"
    assert P.over_share(0.42, 0.40) == "42%"


def test_a_picture_held_through_the_pause_after_its_line_is_told_the_word_to_split_on(stage):
    from test_story import voice
    script = plan()
    lines = [("Ann holds up the key.", 0.0, 2.4), ("Years ago Ann was a baker with a dream.", 2.6, 5.4),
             ("She asks Bob for the key to the shop.", 5.6, 7.6),
             ("But Bob says no and blocks the door.", 7.8, 10.6), ("So she waits outside all night.", 10.8, 13.2),
             ("Then Bob gives her the key at dawn.", 13.4, 16.4), ("Ann opens the shop and cheers.", 16.6, 17.8),
             ("The street smells of bread again.", 22.0, 23.6)]
    voice(stage, lines)
    e = errors(stage, script, "line 7 picture")
    assert "is on screen" in e and '"on": "' in e, e

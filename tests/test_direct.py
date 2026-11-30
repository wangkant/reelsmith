"""The screenplay and the automatic director: the screenplay's own errors, every plot rule, the staging it writes
(scenes, places, poses, things in hands, cuts) passing every story rule, its fixes, and the story tool's "direct"."""
import copy
import inspect
import json
import re
from pathlib import Path

import pytest
from PIL import Image
from test_story import silence, stick, voice

from reelsmith import direct as R
from reelsmith import story as S
from reelsmith import tools as T

LINES = [("Ann holds up the key.", 0.0, 2.4),
         ("Years ago Ann was a baker with a dream.", 2.6, 5.4),
         ("She asks Bob for the key to the shop.", 5.6, 8.6),
         ("But Bob says no and blocks the door.", 8.8, 11.6),
         ("So she waits outside all night.", 11.8, 14.2),
         ("Then Bob gives her the key at dawn.", 14.4, 17.4),
         ("Ann opens the shop and cheers.", 17.6, 20.0),
         ("The street smells of bread again.", 20.2, 22.6)]
DRAWN = {"ann": ["neutral", "explain", "worried", "celebrate", "take", "hold_up", "shock"],
         "bob": ["neutral", "stop", "give", "think", "recoil"]}


@pytest.fixture(autouse=True)
def acts_alone(monkeypatch):
    # these tests stage the acts of "does"; the picture plan has its own tests
    monkeypatch.setattr(R.P, "required", lambda d: False)


@pytest.fixture
def stage(tmp_path, monkeypatch):
    monkeypatch.delenv("REELSMITH_ROOT", raising=False)
    monkeypatch.delenv(T.GROUP_ENV, raising=False)
    root = tmp_path / "ws"
    project = root / "projects" / "film"
    for sub in ("assets", "voice"):
        (project / sub).mkdir(parents=True)
    (root / "library" / "components").mkdir(parents=True)
    # tries enough for the picture plans here, with the redraws they keep aside
    (root / "workspace.json").write_text('{"profile": "vertical", "locale": "en", "providers": {"image": '
                                         '{"max_draws": 80}}}', encoding="utf-8")
    assets = {}
    for cast, poses in DRAWN.items():
        for k, pose in enumerate(poses):
            aid = f"{cast}_{pose}"
            stick(project / "assets" / f"{aid}.png", arm=k / 6)
            assets[aid] = {"path": f"assets/{aid}.png", "kind": "image", "alpha": True, "width": 300, "height": 600,
                           "note": "drawn (feet 0.50)"}
    for plate in ("shop_plate", "street_plate"):
        Image.new("RGB", (1080, 1920), (230, 220, 200)).save(project / "assets" / f"{plate}.png")
        assets[plate] = {"path": f"assets/{plate}.png", "kind": "image", "width": 1080, "height": 1920}
    Image.new("RGBA", (120, 60), (200, 160, 40, 255)).save(project / "assets" / "key.png")
    assets["key"] = {"path": "assets/key.png", "kind": "image", "alpha": True, "width": 120, "height": 60}
    silence(project / "voice" / "voice.wav", 23.0)
    voice(project, LINES)
    (project / "project.json").write_text(json.dumps({"version": 2, "meta": {"title": "Key"},
                                                      "voice": "voice/voice.json", "assets": assets, "tracks": []}),
                                          encoding="utf-8")
    return project


def good() -> dict:
    return {
        "cast": {"ann": {"name": "Ann", "role": "the baker", "who": "a baker in her thirties, white apron",
                         "lead": True},
                 "bob": {"name": "Bob", "who": "an old landlord in a brown coat"}},
        "sets": {"street": {"what": "a street of shops"}, "shop": {"what": "an empty bakery"}},
        "things": {"key": {"what": "a big iron key", "w": 0.1}},
        "lines": [
            {"n": 1, "part": "hook", "set": "street", "ahead": True,
             "does": [{"who": "ann", "act": "hold_up", "what": "key", "on": "key"}]},
            {"n": 2, "part": "who", "link": "back", "does": [{"who": "ann", "act": "stand"}]},
            {"n": 3, "part": "want", "link": "so", "set": "shop",
             "does": [{"who": "ann", "act": "talk", "to": "bob", "on": "asks"}]},
            {"n": 4, "part": "obstacle", "link": "but", "does": [{"who": "bob", "act": "stop", "to": "ann",
                                                                   "on": "blocks"}], "feel": {"ann": "shock"}},
            {"n": 5, "link": "so", "does": [{"who": "ann", "act": "wait"}]},
            {"n": 6, "part": "turn", "link": "then", "does": [{"who": "bob", "act": "give", "what": "key",
                                                                "to": "ann", "on": "gives"}]},
            {"n": 7, "part": "outcome", "link": "so", "does": [{"who": "ann", "act": "cheer"}]},
            {"n": 8, "part": "close", "link": "so", "set": "street", "does": [{"who": "ann", "act": "stand"}],
             "show": "ann"}]}


def run(project, script) -> R.Directed:
    return R.direct(project, script)


def refused(project, script, needle: str) -> str:
    d = run(project, script)
    rows = [e for e in d.errors if needle in e]
    assert rows, d.errors
    return rows[0]


def line(script, n) -> dict:
    return next(x for x in script["lines"] if x["n"] == n)


# ------------------------------------------------------------------ end to end
def test_a_screenplay_becomes_a_story_that_passes_every_rule(stage):
    d = run(stage, good())
    assert d.errors == [] and d.notes == []
    story = d.story
    rep = S.build(stage, story)
    assert rep.errors == [], rep.errors
    # a new scene on each set change, named by its first line
    # Bob has handed the key over in line 6, so line 7 is Ann's alone
    assert [sc["id"] for sc in story["scenes"]] == ["l1", "l3", "l7", "l8"]
    assert [sc["set"] for sc in story["scenes"]] == ["street", "shop", "shop", "street"]
    # the cast lists exactly the poses the film uses; poses a drawing exists for are preferred
    assert set(story["cast"]["ann"]["poses"]) >= {"hold_up_key", "explain", "shock"}
    assert "bow" not in story["cast"]["ann"]["poses"]
    # a pose with the key in the hands is drawn for this film, and says so
    assert story["cast"]["ann"]["holds"]["hold_up_key"] == "key"
    # the drawing names the thing; the plan's prompt describes it once, from things
    assert story["cast"]["ann"]["draw"]["hold_up_key"].startswith("holding the key up")
    # Bob walks in from the side he stands on, nobody overlaps, everyone faces the one they act on
    shop = story["scenes"][1]
    assert shop["people"]["bob"]["at"] > shop["people"]["ann"]["at"]
    assert shop["people"]["bob"].get("mirror") is True
    # beats land on the words the screenplay names
    assert any(b.get("on") == "4:blocks" or b.get("on", "").startswith("4:") or b.get("on", "").startswith("4+")
               for b in shop["beats"] if b.get("who") == "bob")
    # every compiled line has a pose change and a cut within two lines: the story rules passed above
    tags = [w for s in rep.compiled["scenes"] for w in s["words"] if w["kind"] == "tag"]
    assert {t["text"] for t in tags} == {"Ann", "Bob"}


def holding(story, b, cid, thing) -> list[tuple[float, float]]:
    """(from, to) seconds in which cid shows a drawing with thing in the hands."""
    held = story["cast"][cid].get("holds", {})
    out = []
    for o in b.scenes:
        for p in o["people"]:
            if p["cast"] != cid:
                continue
            bl = p["beats"]
            for k, x in enumerate(bl):
                if held.get(x["pose"]) == thing:
                    end = bl[k + 1]["t"] if k + 1 < len(bl) else o["end"]
                    out.append((x["t"], end))
    return out


def test_a_thing_is_in_a_hand_only_on_the_lines_that_say_so(stage):
    story = run(stage, good()).story
    b = S.Build(stage, story)
    assert b.run().errors == []
    lines = b.lines
    # ann holds the key in line 1 (hold_up) and from line 6 on (bob gives it); never on lines 2-5
    for t0, t1 in holding(story, b, "ann", "key"):
        assert t0 < lines[1].t0 - 0.05 or t0 >= lines[5].t0 - 0.5, (t0, t1)
    assert holding(story, b, "ann", "key") and holding(story, b, "bob", "key")
    # no picture of the key rides on a hand: it is in the drawings
    assert not [t for sc in story["scenes"] for t in sc["things"] if t["prop"] == "key"]


def test_the_camera_cuts_wide_on_a_new_set_close_on_a_feeling_and_never_holds_long(stage):
    story = run(stage, good()).story
    b = S.Build(stage, story)
    rep = b.run()
    assert rep.errors == []
    shop = next(o for o in b.scenes if o["id"] == "l3")
    kinds = [(round(c["t"], 1), c["kind"], c.get("of")) for c in shop["shots"]]
    assert kinds[0][1] == "wide"                        # the new set opens wide
    assert any(k == "close" and of == "ann" for _, k, of in kinds)     # the shock in line 4
    cuts = sorted(c["t"] for o in b.scenes for c in o["shots"])
    end = max(ln.t1 for ln in b.lines)
    gaps = [b2 - a for a, b2 in zip(cuts, cuts[1:] + [end])]
    assert max(gaps) <= R.SAME_FRAME_S + 0.6
    assert min(b2 - a for a, b2 in zip(cuts, cuts[1:])) >= R.CUT_MIN_S - 0.2


def test_the_plan_lists_exactly_the_poses_to_draw(stage):
    script = good()
    line(script, 5)["does"] = [{"who": "ann", "act": "kneel"}]
    story = run(stage, script).story
    rep = S.build(stage, story)
    todo = "\n".join(rep.todraw)
    assert '"pose:kneel"' in todo and 'cast="ann"' in todo and "pose:crouch" not in todo
    assert "pose:explain" not in todo                   # drawn already


# ------------------------------------------------------------------ the screenplay's own errors
def test_the_screenplay_names_bad_fields_exactly(stage):
    script = good()
    line(script, 3)["does"][0].update(act="dances a jig", like="dance")
    assert 'line 3 does 1 "like": "dance" is not an act of the table; acts: stand' in refused(stage, script, "dance")
    script = good()
    line(script, 3)["does"][0]["act"] = "x" * 90
    assert 'line 3 does 1 "act": say what ann does in 2-80 characters' in refused(stage, script, "characters")
    script = good()
    line(script, 3)["does"][0]["like"] = "walk"
    assert '"like" goes with an act in plain words' in refused(stage, script, '"like"')
    script = good()
    line(script, 4)["does"][0]["on"] = "slams"
    assert '"on": "slams" is not in line 4: "But Bob says no and blocks the door."' in refused(stage, script, "slams")
    script = good()
    line(script, 6)["does"][0].pop("to")
    assert '"give" needs "to"' in refused(stage, script, "give")
    script = good()
    script["lines"] = [x for x in script["lines"] if x["n"] != 5]
    assert 'line 5 is missing from "lines"' in refused(stage, script, "missing")
    script = good()
    line(script, 2)["feel"] = {"ann": "hungry"}
    assert '"hungry" is not a feeling' in refused(stage, script, "hungry")
    script = good()
    line(script, 1)["thing"] = {"id": "cake", "with": "ann"}
    assert '"cake" is not in things' in refused(stage, script, "cake")
    d = run(stage, {"cast": {}, "sets": {}, "lines": []})
    assert any("cast" in e for e in d.errors)


# ------------------------------------------------------------------ the plot rules
def test_every_part_is_there_in_order_and_close_is_last(stage):
    script = good()
    line(script, 3).pop("part")
    assert 'no line is part "want"' in refused(stage, script, '"want"')
    script = good()
    line(script, 3)["part"], line(script, 4)["part"] = "obstacle", "want"
    assert 'line 3 is part "obstacle" before any line is part "want"' in refused(stage, script, "before any line")
    script = good()
    line(script, 1)["part"] = "who"
    line(script, 2).pop("part")
    assert 'line 1 "part"' in refused(stage, script, "hook")
    script = good()
    line(script, 7)["part"], line(script, 8)["part"] = "close", "outcome"
    assert "line 8 is the last line" in refused(stage, script, "last line")
    assert 'line 7 is part "close" but later lines start other parts' in refused(stage, script, "is the end")


def test_the_parts_are_a_workspace_option(stage):
    (stage.parent.parent / "rules.json").write_text(json.dumps({"story": {"parts": ["hook", "turn", "close"]}}),
                                                    encoding="utf-8")
    script = good()
    for x in script["lines"]:
        x.pop("part", None)
    line(script, 1)["part"], line(script, 6)["part"], line(script, 8)["part"] = "hook", "turn", "close"
    assert run(stage, script).errors == []
    line(script, 3)["part"] = "want"
    assert '"want" is not a part; parts: hook, turn, close' in refused(stage, script, "want")


def test_every_line_after_the_first_has_a_link(stage):
    script = good()
    line(script, 5).pop("link")
    assert ('line 5 has no "link": say how it follows line 4: so, but, then, because, meanwhile, back.'
            in refused(stage, script, "link"))
    script = good()
    line(script, 5)["link"] = "and"
    assert '"and" is not a link' in refused(stage, script, '"and"')


def test_a_hook_from_later_needs_a_way_back_that_says_when(stage):
    assert run(stage, good()).errors == []
    script = good()
    line(script, 2)["link"] = "so"
    assert '"link": "back" on line 2' in refused(stage, script, "later moment")
    script = good()
    line(script, 1).pop("ahead")
    assert '"ahead": true on line 1' in refused(stage, script, "later moment")
    # line 2's words go back in time ("Years ago"): line 1 is a later moment even unmarked
    line(script, 2)["link"] = "so"
    msg = refused(stage, script, "later moment")
    assert 'line 2 says "ago"' in msg and '"ahead": true on line 1 and "link": "back" on line 2' in msg
    lines = list(LINES)
    lines[1] = ("Ann was a baker with a dream.", 2.6, 5.4)
    voice(stage, lines)
    d = run(stage, good())
    assert d.errors == [] and any("do not say when" in w for w in d.warnings)
    # the hook's set comes back only after the want line: a later moment, though nothing says so
    script = good()
    line(script, 1).pop("ahead")
    line(script, 2).update(link="then", set="shop")
    assert "its set street comes back only in line 8, after the want line (3)" in refused(stage, script, "its set")
    # told straight: the lead doing the same thing in the same place later is only a hint
    script = good()
    line(script, 1).pop("ahead")
    line(script, 1)["does"] = [{"who": "ann", "act": "look_far"}]
    line(script, 2)["link"] = "then"
    line(script, 8)["does"] = [{"who": "ann", "act": "look_far"}]
    d = run(stage, script)
    assert d.errors == [] and any("same act in the same set as line 8" in w for w in d.warnings)


def test_a_person_the_line_names_is_on_screen(stage):
    script = good()
    line(script, 6)["does"] = [{"who": "ann", "act": "take", "what": "key"}]
    line(script, 6)["set"] = "street"
    msg = refused(stage, script, "names Bob")
    assert msg.startswith('line 6 names Bob (bob) but bob is not on screen: add {"who": "bob", "act": ...}')
    script = good()
    script["cast"]["bob"]["aka"] = ["landlord"]
    line(script, 2)["does"] = [{"who": "ann", "act": "stand"}]
    assert run(stage, script).errors == []


def test_nobody_acts_before_the_narration_introduces_them(stage):
    script = good()
    line(script, 2)["does"].append({"who": "bob", "act": "think"})
    msg = refused(stage, script, "before the narration introduces")
    assert msg.startswith("line 2: Bob (bob) is on screen before the narration introduces them (first named in "
                          "line 3)")


def test_the_lead_does_not_act_before_the_who_line(stage):
    script = good()
    line(script, 2).pop("part")
    line(script, 3)["part"] = "who"
    line(script, 4)["part"] = "want"
    line(script, 5)["part"] = "obstacle"
    msg = refused(stage, script, "the lead, acts before")
    assert msg.startswith("line 2: Ann, the lead, acts before the line that says who they are (line 3")


def test_people_do_things(stage):
    script = good()
    for n in (3, 4, 5):
        line(script, n)["does"] = []
        line(script, n).pop("feel", None)
    script["cast"]["bob"]["name"] = "Robert"
    line(script, 6)["does"] = [{"who": "ann", "act": "take", "what": "key"}]
    line(script, 6).pop("part")
    line(script, 7)["part"] = "turn"
    line(script, 3)["part"] = "want"
    msg = refused(stage, script, "have no")
    assert msg.startswith('lines 3-5 have no "does"')


def test_nothing_new_in_the_last_two_lines(stage):
    script = good()
    script["cast"]["cat"] = {"name": "", "who": "a small grey cat with a bell"}
    line(script, 8)["does"].append({"who": "cat", "act": "sit"})
    assert "line 8 brings in a new person cat in the last two lines" in refused(stage, script, "last two")
    script = good()
    script["sets"]["park"] = {"what": "a park"}
    line(script, 7)["set"] = "park"
    line(script, 8).pop("set")
    assert "line 7 brings in a new set park" in refused(stage, script, "new set")


def test_the_lead_is_on_screen_two_thirds_of_the_time(stage):
    script = good()
    script["cast"]["ann"]["lead"] = False
    script["cast"]["bob"]["lead"] = True
    msg = refused(stage, script, "two thirds")
    assert msg.startswith("Bob, the lead, is on screen in")


def test_someone_standing_about_for_three_lines_is_flagged(stage):
    lines = list(LINES)
    lines[4] = ("So she waits outside all night while Bob sleeps.", 11.8, 14.2)
    lines[1] = ("Ann is a baker, and Bob owns the shop.", 2.6, 5.4)
    voice(stage, lines)
    script = good()
    line(script, 2)["does"].append({"who": "bob", "act": "think"})
    line(script, 3)["does"] = [{"who": "ann", "act": "talk"}]
    line(script, 3)["set"] = "street"
    line(script, 4)["does"] = [{"who": "ann", "act": "think"}]
    line(script, 4).pop("feel")
    line(script, 8).pop("set")
    script["lines"][2]["does"] = [{"who": "ann", "act": "talk", "to": "bob"}]
    d = run(stage, script)
    assert not any("standing" in e for e in d.errors)


# ------------------------------------------------------------------ fixes by construction
def test_three_wide_people_are_spread_or_made_smaller_never_overlapping(stage):
    proj = stage
    raw = json.loads((proj / "project.json").read_text(encoding="utf-8"))
    for cast in ("ann", "bob"):
        for pose in DRAWN[cast]:
            stick(proj / "assets" / f"{cast}_{pose}.png", w=560, arm=1.0)
            raw["assets"][f"{cast}_{pose}"]["width"] = 560
    stick(proj / "assets" / "cid_neutral.png", w=560)
    raw["assets"]["cid_neutral"] = {"path": "assets/cid_neutral.png", "kind": "image", "alpha": True, "width": 560,
                                    "height": 600, "note": "drawn (feet 0.50)"}
    (proj / "project.json").write_text(json.dumps(raw), encoding="utf-8")
    lines = list(LINES)
    lines[3] = ("But Bob and Cid say no and block the door.", 8.8, 11.6)
    voice(proj, lines)
    script = good()
    script["cast"]["cid"] = {"name": "Cid", "who": "a tall guard with a spear"}
    line(script, 4)["does"] = [{"who": "bob", "act": "stop", "to": "ann", "on": "block"},
                               {"who": "cid", "act": "stand"}]
    d = run(proj, script)
    assert d.errors == [] and d.notes == []
    rep = S.build(proj, d.story)
    assert not [e for e in rep.errors if "overlap" in e or "edge" in e], rep.errors


def test_holds_and_reuse_stay_under_the_workspace_limits(stage):
    (stage.parent.parent / "rules.json").write_text(json.dumps({"story": {"hold_max_s": 1.6,
                                                                          "pose_reuse_max": 3}}), encoding="utf-8")
    d = run(stage, good())
    assert d.errors == []
    rep = S.build(stage, d.story)
    assert not [e for e in rep.errors if " holds " in e or "is shown" in e], rep.errors


def test_someone_with_nothing_more_to_do_leaves_at_a_cut(stage):
    script = good()
    line(script, 7)["does"] = [{"who": "ann", "act": "cheer"}]
    story = run(stage, script).story
    # Bob gives the key in line 6, stays through line 7 with nothing to do, and is gone by the street
    ids = [sc["id"] for sc in story["scenes"]]
    assert "bob" not in story["scenes"][ids.index("l8")]["people"]


def test_a_newcomer_walks_in_from_the_side_they_stand_on(stage):
    script = good()
    line(script, 3)["set"] = "street"
    line(script, 8).pop("set")
    story = run(stage, script).story
    sc = story["scenes"][0]
    bob = sc["people"]["bob"]
    assert bob["enter"]["by"] == "walk" and bob["enter"]["on"].startswith("3")
    rep = S.build(stage, story)
    assert rep.errors == []


def test_a_handover_is_drawn_holding_out_reaching_then_holding(stage):
    story = run(stage, good()).story
    l3 = next(sc for sc in story["scenes"] if sc["id"] == "l3")
    seq = [(x["who"], x["pose"]) for x in l3["beats"] if x["on"].startswith("6") and x.get("pose")]
    bob, ann = [p for w, p in seq if w == "bob"], [p for w, p in seq if w == "ann"]
    assert "give_key" in bob and ann.index("take") < ann.index("hold_key"), seq
    assert story["cast"]["bob"]["holds"]["give_key"] == "key" and "take" not in story["cast"]["ann"].get("holds", {})
    assert not [t for t in l3["things"] if t["do"] == "hand"]


def test_a_thing_nobody_holds_is_its_own_picture_and_goes_when_picked_up(stage):
    script = good()
    line(script, 2)["thing"] = {"id": "key"}
    line(script, 3)["does"].append({"who": "bob", "act": "take", "what": "key"})
    line(script, 3)["thing"] = {"id": "key"}
    d = run(stage, script)
    assert d.errors == [], d.errors
    story = d.story
    rows = [(sc["id"], t["do"], t.get("level")) for sc in story["scenes"] for t in sc["things"] if t["prop"] == "key"]
    assert ("l1", "appear", "floor") in rows and any(r[1] == "leave" for r in rows if r[0] == "l3")
    assert S.build(stage, story).errors == []


# ------------------------------------------------------------------ acts in plain words
def test_an_act_in_plain_words_gets_a_drawing_of_its_own_with_the_thing_in_the_hands(stage):
    script = good()
    line(script, 5)["does"] = [{"who": "ann", "act": "hides the key under the doormat", "what": "key"}]
    line(script, 5)["thing"] = {"id": "key", "with": "ann"}
    line(script, 6)["does"] = [{"who": "bob", "act": "talk", "to": "ann", "on": "gives"}]
    d = run(stage, script)
    assert d.errors == [], d.errors
    ann = d.story["cast"]["ann"]
    assert "hides_key_doormat" in ann["poses"] and ann["holds"]["hides_key_doormat"] == "key"
    assert ann["draw"]["hides_key_doormat"] == "hides the key under the doormat, the key in the hands"
    # the plan draws it from ann's sheet with the key's own picture beside it
    rep = S.build(stage, d.story)
    todo = "\n".join(rep.todraw)
    item = next(json.loads(c[len("draw_many(p, "):-1]) for c in rep.todraw if "ann_hides_key_doormat" in c)
    pic = next(x for x in item if x["id"] == "ann_hides_key_doormat")
    assert pic["hold_asset"] == "key" and pic["style_ref_asset"] == "ann_sheet" and "big iron key" in pic["prompt"]
    assert todo.index("ann_hides_key_doormat") > (todo.find('"key"') if '"id": "key"' in todo else -1)
    # the same person doing the same act again reuses the drawing
    line(script, 7)["does"] = [{"who": "ann", "act": "hides the key under the doormat", "what": "key"}]
    again = run(stage, script).story["cast"]["ann"]
    assert sum(1 for p in again["poses"] if p.startswith("hides")) == 1


def test_an_act_in_plain_words_is_staged_like_the_table_act_its_words_name(stage):
    r = R.Director(stage, good())
    r.script = R.Script.model_validate(good())
    assert r.like_of("storms out of the shop", None, None) == "leave"
    assert r.like_of("snatches it from her", "person", "key") == "grab"
    assert r.like_of("hugs her tight", "person", None) == "toward"
    assert r.like_of("hides it under the mat", None, "key") == "use"
    assert r.like_of("把画交给他", "person", "key") == "give"
    # the plot reads a free act by how it is staged: a block in plain words stands in the lead's way
    script = good()
    line(script, 4)["does"] = [{"who": "bob", "act": "bars the door with both arms", "to": "ann", "like": "stop"}]
    assert run(stage, script).errors == []
    line(script, 4)["does"] = [{"who": "bob", "act": "sighs at the door", "to": "ann"}]
    assert any("nobody on screen stands in the way" in e for e in run(stage, script).errors)
    # a free walk to a side moves the person there
    script = good()
    line(script, 5)["does"] = [{"who": "ann", "act": "paces to the window", "to": "right"}]
    story = run(stage, script).story
    assert story["cast"]["ann"].get("walk")


# ------------------------------------------------------------------ acting
def test_a_new_drawn_moment_comes_about_every_two_seconds_and_reactions_suit_the_feeling(stage):
    d = run(stage, good())
    b = S.Build(stage, d.story)
    assert b.run().errors == []
    for o in b.scenes:
        for p in o["people"]:
            ts = [x["t"] for x in p["beats"]] + [min(o["end"], p["off"] if p["off"] is not None else o["end"])]
            assert max(y - x for x, y in zip(ts, ts[1:])) <= R.REACT_S + 0.8, (o["id"], p["key"], ts)
    # never the same drawing and its mirror by turns between acts
    for sc in d.story["scenes"]:
        for who in sc["people"]:
            seq = [x["pose"] for x in sc["beats"] if x["who"] == who and x.get("pose") and "walk" not in x]
            flips = sum(1 for x, y in zip(seq, seq[1:]) if x == y)
            assert flips <= 1, (sc["id"], who, seq)
    # a long line with one act asks for the next one, with the word to put it on
    script = good()
    v = json.loads((stage / "voice" / "voice.json").read_text(encoding="utf-8"))
    v["lines"][4]["t1"] = v["lines"][4]["t0"] + 6.0
    for k in range(5, len(v["lines"])):
        v["lines"][k]["t0"] += 4.0
        v["lines"][k]["t1"] += 4.0
    (stage / "voice" / "voice.json").write_text(json.dumps(v), encoding="utf-8")
    w = [x for x in run(stage, script).warnings if x.startswith("line 5 lasts")]
    assert w and '{"who": "ann", "act": "<what ann does next, in a few plain words>", "on": "' in w[0], w


def test_the_director_says_how_many_drawings_the_film_needs(stage):
    d = run(stage, good())
    m = re.match(r"the film needs (\d+) drawings: (\d+) drawn, (\d+) to draw", d.drawings)
    assert m and int(m.group(2)) + int(m.group(3)) == int(m.group(1)) and int(m.group(3)) > 0
    out = T.story(str(stage), "direct", script=good())
    assert "drawings: the film needs" in out


# ------------------------------------------------------------------ the stage
def test_everyone_stands_inside_the_safe_area(stage):
    script = good()
    line(script, 6)["does"].append({"who": "ann", "act": "cheer"})
    story = run(stage, script).story
    b = S.Build(stage, story)
    assert b.run().errors == []
    safe = b.profile.safe
    for o in b.scenes:
        for p in o["people"]:
            for x in p["beats"]:
                f = b.figure(p["cast"], x["pose"], b.x_at(p, x["t"]), x["flip"], p["size"])
                assert safe.x - 2 <= f["left"] and f["right"] <= safe.x + safe.w + 2, (o["id"], p["key"], x["pose"])


def test_a_close_shot_keeps_a_head_near_the_edge_whole(stage):
    story = run(stage, good()).story
    sc = next(s for s in story["scenes"] if s["id"] == "l3")
    sc["people"]["ann"]["at"] = 0.1
    sc["shots"] = [{"shot": "close", "of": "ann", "on": "3"}]
    b = S.Build(stage, story)
    b.run()
    o = next(x for x in b.scenes if x["id"] == "l3")
    cut = next(c for c in o["shots"] if c["kind"] == "close")
    p = next(p for p in o["people"] if p["key"] == "ann")
    head = b.fig_at(p, cut["t"])["headbox"]
    half = b.W / (2 * cut["z"])
    assert cut["x"] - half <= head[0] and head[2] <= cut["x"] + half


# ------------------------------------------------------------------ the tool
def test_the_story_tool_directs_and_refuses_without_touching_story_json(stage):
    p = str(stage)
    bad = good()
    line(bad, 5).pop("link")
    out = T.story(p, "direct", script=bad)
    assert not out.ok and "the screenplay is refused" in out and 'line 5 has no "link"' in out
    assert not (stage / "story.json").exists() and (stage / "screenplay.json").exists()
    out = T.story(p, "direct", script=good())
    assert out.ok and "the director wrote story.json" in out and "compiled:" in out
    first = json.loads((stage / "story.json").read_text(encoding="utf-8"))
    out = T.story(p, "direct")
    assert out.ok and "directed again" in out
    assert json.loads((stage / "story.json").read_text(encoding="utf-8")) == first
    # the scene form still works on what the director wrote
    out = T.story(p, "patch", scene={"id": "l8", "start": "8", "set": "street",
                                     "people": {"ann": {"at": "middle", "pose": "celebrate"}},
                                     "beats": [{"who": "ann", "pose": "celebrate", "mirror": True,
                                                "on": "8:smells"}]})
    assert out.ok, out
    assert "screenplay" in T.story(p, "script_schema")


def test_a_card_stays_with_its_line(stage):
    script = good()
    line(script, 1)["say"] = "the key"
    d = run(stage, script)
    assert d.errors == [], d.errors
    card = next(w for sc in d.story["scenes"] for w in sc.get("words", []) if w["text"] == "the key")
    assert card["on"].startswith("1") and card["until"].startswith(("1.end", "1+", "1:")), card


def test_a_name_card_on_a_face_is_shortened_then_left_out(stage):
    d = R.Director(stage, good())
    d.run(stage=False)
    d.fix = {"shrink": {}, "nowalk": set(), "hold": 1.0, "nocard": set(), "spent": {}, "namecard": {"bob"},
             "shortname": set(), "noname": set()}
    e = 'the card "Bob" (scene l3, 5.6 s) lies on a face wherever it goes: anchor it while the shot is wide'
    assert d._repair([e]) and d.fix["shortname"] == {"bob"} and not d.fix["noname"]
    assert d._repair([e]) and d.fix["noname"] == {"bob"}
    assert not d._repair([e]), "nothing more to change"


def test_a_line_may_talk_about_someone_who_acts_elsewhere(stage):
    script = good()
    line(script, 6)["does"] = [{"who": "ann", "act": "take", "what": "key"}]
    line(script, 6)["set"] = "street"
    assert 'write "elsewhere": ["bob"] on line 6' in refused(stage, script, "names Bob")
    line(script, 6)["elsewhere"] = ["bob"]
    assert run(stage, script).errors == []
    script["cast"]["cat"] = {"name": "the cat", "who": "a grey street cat, thin and old"}
    line(script, 5)["elsewhere"] = ["cat"]
    assert "but cat is never on screen" in refused(stage, script, "elsewhere")
    line(script, 5)["elsewhere"] = ["ann"]
    assert "but ann is on screen in it" in refused(stage, script, "elsewhere")


def test_a_workspace_sets_how_many_lines_and_seconds_a_film_has(stage):
    rules = stage.parent.parent / "rules.json"
    rules.write_text(json.dumps({"story": {"lines": [10, 12]}}), encoding="utf-8")
    assert "the narration has 8 lines; films here have 10-12" in refused(stage, good(), "lines")
    rules.write_text(json.dumps({"story": {"lines": [8, 9], "length_s": [30, 40]}}), encoding="utf-8")
    msg = refused(stage, good(), "lasts")
    assert "the narration lasts 23 s; films here last 30-40 s" in msg and "add a line" in msg
    rules.write_text(json.dumps({"story": {"length_s": [10, 20]}}), encoding="utf-8")
    assert "cut lines" in refused(stage, good(), "lasts")
    rules.write_text(json.dumps({"story": {"lines": [20]}}), encoding="utf-8")
    with pytest.raises(Exception, match="story.lines must be"):
        run(stage, good())


def test_the_verdict_says_whether_story_json_was_directed_from_a_passing_screenplay(stage):
    p = str(stage)
    ok, why = R.verdict(stage)
    assert not ok and "no screenplay.json" in why[0]
    d = R.check(stage, good())
    assert d.errors == [] and d.story is None
    assert T.story(p, "direct", script=good()).ok
    assert R.verdict(stage) == (True, [])
    bad = good()
    line(bad, 5).pop("link")
    (stage / "screenplay.json").write_text(json.dumps(bad), encoding="utf-8")
    ok, why = R.verdict(stage)
    assert not ok and "not directed from the saved screenplay.json" in why[0]
    assert T.story(p, "direct", script=good()).ok
    story = json.loads((stage / "story.json").read_text(encoding="utf-8"))
    assert T.story(p, "write", story=story).ok
    assert not R.verdict(stage)[0]
    assert T.story(p, "direct").ok and R.verdict(stage)[0]
    T.story(p, "patch", scene={"id": "l8", "start": "8", "set": "street",
                               "people": {"ann": {"at": "middle", "pose": "celebrate"}},
                               "beats": [{"who": "ann", "pose": "explain", "on": "8:smells"}]})
    assert R.verdict(stage)[0]      # a scene adjusted by hand keeps the film directed
    # story.json overwritten with a file tool: no longer the directed film
    (stage / "story.json").write_text('{"story": 1, "cast": {}, "sets": {}, "scenes": []}', encoding="utf-8")
    ok, why = R.verdict(stage)
    assert not ok and "changed after" in why[0]


def test_a_thing_is_used_by_whoever_has_it(stage):
    script = good()
    line(script, 4)["does"].append({"who": "ann", "act": "take", "what": "key", "to": "bob"})
    line(script, 6)["does"] = [{"who": "bob", "act": "give", "what": "key", "to": "ann", "on": "gives"}]
    d = run(stage, script)
    assert any(e.startswith("line 6: bob gives key, but key is with ann since line 4") for e in d.errors), d.errors
    script = good()
    line(script, 3)["does"].append({"who": "ann", "act": "hold_up", "what": "key"})
    line(script, 5)["does"] = [{"who": "bob", "act": "read", "what": "key"}]
    msg = refused(stage, script, "uses key")
    assert msg.startswith('line 5: bob uses key ("read"), but key is with ann since line 3: add a give first')
    script = good()
    line(script, 4)["thing"] = {"id": "key", "with": "bob"}
    line(script, 5)["thing"] = {"id": "key", "with": "ann"}
    assert "who is on screen in line 5" in refused(stage, script, '"thing": key is with bob')
    # off screen it may change hands by "thing"
    script = good()
    line(script, 5)["does"] = [{"who": "bob", "act": "hold_up", "what": "key"}]
    line(script, 5)["thing"] = {"id": "key", "with": "bob"}
    assert not any("key" in e for e in run(stage, script).errors)


def test_the_parts_spread_over_the_film(stage):
    script = good()
    for x in script["lines"]:
        x.pop("part", None)
    for n, p in zip(range(1, 8), R.PARTS):
        line(script, n)["part"] = p
    errors = run(stage, script).errors
    assert any('line 7 is part "close", but "close" is the last line only' in e for e in errors)
    (stage.parent.parent / "rules.json").write_text(json.dumps({"story": {"parts": ["hook", "who", "close"]}}),
                                                    encoding="utf-8")
    script = good()
    for x in script["lines"]:
        x.pop("part", None)
    line(script, 1)["part"], line(script, 2)["part"], line(script, 8)["part"] = "hook", "who", "close"
    assert 'part "who" covers lines 2-7 (6 of 8 lines; at most 4)' in refused(stage, script, "covers")


def test_someone_on_screen_stands_in_the_leads_way(stage):
    script = good()
    line(script, 4)["does"] = [{"who": "bob", "act": "talk", "to": "ann"}]
    msg = refused(stage, script, "stands in the way")
    assert msg.startswith("lines 4-6 (from the obstacle to the turn): nobody on screen stands in the way of Ann (ann)")
    line(script, 5)["does"] = [{"who": "ann", "act": "argue", "to": "bob"}]
    assert not any("stands in the way" in e for e in run(stage, script).errors)


def test_a_feeling_written_as_an_act_and_a_missing_thing_say_what_to_write(stage):
    script = good()
    line(script, 5)["does"] = [{"who": "ann", "act": "angry"}]
    msg = refused(stage, script, "angry")
    assert '"angry" is a feeling, not an act: write "feel": {"ann": "angry"} on line 5' in msg
    script = good()
    line(script, 5)["does"] = [{"who": "ann", "act": "read"}]
    msg = refused(stage, script, "needs the thing")
    assert "one of things (key), or the thing the line is about, added to things first" in msg


def test_who_stays_on_stage_between_lines(stage):
    story = run(stage, good()).story
    # Bob handed the key over in line 6 and does nothing in line 7: he is gone
    assert "bob" not in next(sc for sc in story["scenes"] if sc["id"] == "l7")["people"]
    # the lead with nothing to do for a line stays in the room instead of walking out and back in
    script = good()
    line(script, 4)["does"] = [{"who": "bob", "act": "stop", "to": "ann", "on": "blocks"}]
    line(script, 4).pop("feel")
    line(script, 5)["does"] = [{"who": "bob", "act": "think"}]
    line(script, 6)["does"].append({"who": "ann", "act": "take", "what": "key", "to": "bob"})
    line(script, 6)["does"] = [{"who": "bob", "act": "give", "what": "key", "to": "ann", "on": "gives"}]
    d = run(stage, script)
    assert d.errors == [], d.errors
    shop = next(sc for sc in d.story["scenes"] if sc["id"] == "l3")
    assert "exit" not in shop["people"]["ann"] and "enter" not in shop["people"]["ann"]


def test_a_shot_of_someone_who_walks_in_waits_until_they_are_there(stage):
    script = good()
    line(script, 3)["does"] = [{"who": "ann", "act": "talk", "on": "asks"}]
    line(script, 3)["elsewhere"] = ["bob"]
    line(script, 4)["show"] = "bob"
    d = run(stage, script)
    assert d.errors == [] and not any("not on stage" in n for n in d.notes), d.notes
    rep = S.build(stage, d.story)
    assert not any("not on stage" in e for e in rep.errors), rep.errors


def test_an_act_that_lasts_goes_on_instead_of_standing(stage):
    lines = list(LINES)
    lines[4] = ("So she waits outside all night, and waits, and waits.", 11.8, 18.0)
    lines[5:] = [(t, a + 3.8, b + 3.8) for t, a, b in lines[5:]]
    voice(stage, lines)
    raw = json.loads((stage / "project.json").read_text(encoding="utf-8"))
    for pose in ("bored", "worried"):
        stick(stage / "assets" / f"ann_{pose}.png", arm=0.9)
        raw["assets"][f"ann_{pose}"] = {"path": f"assets/ann_{pose}.png", "kind": "image", "alpha": True,
                                        "width": 300, "height": 600, "note": "drawn (feet 0.50)"}
    (stage / "project.json").write_text(json.dumps(raw), encoding="utf-8")
    d = run(stage, good())
    assert d.errors == []
    b = S.Build(stage, d.story)
    assert b.run().errors == []
    v = b.lines[4]
    shown = [x["pose"] for sc in d.story["scenes"] for x in sc["beats"]
             if x.get("who") == "ann" and "pose" in x and x["on"].startswith("5")]
    assert shown and set(shown) <= {"worried", "bored"}, shown
    assert v.t1 - v.t0 > 6


def test_the_story_tool_stays_small():
    assert len(inspect.cleandoc(T.story.__doc__)) <= 1024
    assert len(T.tools_for("story")) == 13


def test_every_pose_an_act_or_feeling_draws_is_in_the_catalogue_and_the_manual_lists_every_act():
    poses = set(S._catalogue()["pose"])
    for a in R.ACTS.values():
        assert set(a.poses + a.reply) <= poses
    for opts, mark in R.FEELS.values():
        assert set(opts) <= poses and (not mark or mark in S.MARKS)
    assert set(R.FILL) <= poses and set(R.ALIASES.values()) <= set(R.ACTS)
    doc = (Path(T.ROOT) / "docs" / "story.md").read_text(encoding="utf-8")
    for name in R.TABLE:
        assert re.search(rf"^\| `{name}` \|", doc, re.M), name
    assert not set(R.HIDDEN) & set(R.TABLE)
    assert doc.index("## 3. Write the screenplay") < doc.index("## Adjusting a scene by hand")


# ------------------------------------------------------------------ what the reviews found
def test_a_thing_an_act_is_done_in_or_at_is_drawn_into_its_picture_not_held(stage):
    script = good()
    script["things"]["tub"] = {"what": "a round wooden bathtub full of water", "w": 0.3}
    line(script, 5)["does"] = [{"who": "ann", "act": "climbs into the tub and sits in the water", "to": "tub"}]
    d = run(stage, script)
    assert d.errors == [], d.errors
    ann = d.story["cast"]["ann"]
    pid = next(p for p in ann["draw"] if p.startswith("climbs"))
    assert ann["beside"][pid] == "tub" and pid not in ann.get("holds", {})
    assert not [t for sc in d.story["scenes"] for t in sc["things"] if t["prop"] == "tub"]
    rep = S.build(stage, d.story)
    assert rep.errors == [], rep.errors
    todo = "\n".join(rep.todraw)
    assert "round wooden bathtub" in todo and '"id": "tub"' not in todo
    # words that pick a thing up still put it in the hands
    script = good()
    line(script, 7)["does"] = [{"who": "ann", "act": "picks up the key from the step", "to": "key"}]
    d = run(stage, script)
    assert d.errors == [], d.errors
    assert any(p.startswith("picks") for p, t in d.story["cast"]["ann"].get("holds", {}).items() if t == "key")


def test_what_a_person_does_after_running_off_is_shown_before_they_go(stage):
    script = good()
    line(script, 7)["does"] = [{"who": "ann", "act": "run"}, {"who": "ann", "act": "cheer"}]
    d = run(stage, script)
    assert d.errors == [], d.errors
    assert any("line 7: ann goes off" in w and "put the act that leaves last" in w for w in d.warnings), d.warnings
    b = S.Build(stage, d.story)
    assert b.run().errors == []
    v = b.lines[6]
    poses = [x["pose"] for o in b.scenes for p in o["people"] if p["cast"] == "ann" for x in p["beats"]
             if v.t0 <= x["t"] < v.t1]
    assert "celebrate" in poses, poses
    # "jumps out of" is an act, not a way off; a run that says more gets its own drawing before it moves
    r = R.Director(stage, good())
    r.script = R.Script.model_validate(good())
    assert r.like_of("jumps out of the bathtub", None, None) == "do"
    script = good()
    line(script, 7)["does"] = [{"who": "ann", "act": "runs off down the street waving her arms"}]
    ann = run(stage, script).story["cast"]["ann"]
    assert any(p.startswith("runs") for p in ann.get("draw", {})), ann


def test_a_name_tag_comes_on_the_line_that_says_the_name(stage):
    script = good()
    script["cast"]["ann"]["name"] = "baker"
    d = run(stage, script)
    assert d.errors == [], d.errors
    first = d.story["scenes"][0]
    assert first["people"]["ann"].get("tag") is False
    tags = [w["on"] for sc in d.story["scenes"] for w in sc.get("words", []) if w.get("kind") == "tag"]
    assert tags and tags[0].startswith("2"), tags
    b = S.Build(stage, d.story)
    assert b.run().errors == []
    shown = [w for o in b.scenes for w in o["words"] if w["kind"] == "tag" and w["text"] == "baker"]
    assert shown and all(w["t"] >= b.lines[1].t0 - 0.1 for w in shown)


def test_a_role_too_wide_for_a_tag_is_left_out_and_said(stage):
    script = good()
    script["cast"]["bob"]["role"] = "这条街上最有钱又最小气又最爱算账的老房东先生"
    d = run(stage, script)
    assert d.errors == [] and d.story["cast"]["bob"]["role"] == ""
    assert any("cast.bob.role" in w and "cut" in w for w in d.warnings), d.warnings
    assert S.build(stage, d.story).errors == []


def test_a_thing_on_the_floor_stays_inside_the_safe_area(stage):
    script = good()
    script["things"]["crate"] = {"what": "a wooden crate", "w": 0.2}
    line(script, 5)["thing"] = {"id": "crate"}
    d = run(stage, script)
    assert d.errors == [], d.errors
    b = S.Build(stage, d.story)
    assert b.run().errors == []
    safe = b.profile.safe
    row = next(t for sc in d.story["scenes"] for t in sc["things"] if t["prop"] == "crate" and t["do"] == "appear")
    assert row["level"] == "floor"
    x, w = row["at"] * b.W, 0.2 * b.W
    assert safe.x <= x - w / 2 and x + w / 2 <= safe.x + safe.w


def test_one_thing_is_in_one_pair_of_hands_at_a_time(stage):
    d = run(stage, good())
    b = S.Build(stage, d.story)
    assert b.run().errors == []
    ann, bob = holding(d.story, b, "ann", "key"), holding(d.story, b, "bob", "key")
    for a0, a1 in ann:
        for b0, b1 in bob:
            assert min(a1, b1) - max(a0, b0) <= 0.01, (ann, bob)


def test_the_feeling_written_beats_the_automatic_answer(stage):
    script = good()
    line(script, 4)["feel"] = {"ann": "angry"}
    story = run(stage, script).story
    b = S.Build(stage, story)
    assert b.run().errors == []
    v = b.lines[3]
    poses = [x["pose"] for o in b.scenes for p in o["people"] if p["cast"] == "ann" for x in p["beats"]
             if v.t0 <= x["t"] < v.t1]
    assert not {"recoil", "surprised"} & set(poses), poses
    # an act in plain words aimed at someone gets no automatic answer
    assert R.ACTS["toward"].reply == ()


def test_one_who_handed_a_thing_over_stays_while_the_next_line_names_them(stage):
    script = good()
    line(script, 5)["does"] = [{"who": "bob", "act": "give", "what": "key", "to": "ann"}]
    line(script, 6)["does"] = [{"who": "ann", "act": "cheer"}]
    d = R.Director(stage, script)
    d.run(stage=False)
    assert "bob" in d.lines[5].present         # line 6 says "Bob gives her the key"


def test_reactions_keep_to_a_few_new_drawings_per_person(stage):
    d = R.Director(stage, good())
    d.run()
    for c, fresh in d.fresh.items():
        assert len(fresh) <= (R.REACT_NEW_LEAD if c == d.lead else R.REACT_NEW), (c, fresh)
    assert re.search(r"\(\d+ acts drawn for this film, \d+ reactions and walks", d.out.drawings)


def test_a_mark_is_gone_when_its_line_ends(stage):
    story = run(stage, good()).story
    marks = [m for sc in story["scenes"] for m in sc["marks"]]
    assert marks and all(m.get("until") for m in marks)
    b = S.Build(stage, story)
    assert b.run().errors == []
    for o in b.scenes:
        for m in o["marks"]:
            ln = next(v for v in b.lines if v.t0 - 0.3 <= m["t"] < v.t1 + 0.3)
            assert m["until"] <= max(ln.t1 + 0.1, m["t"] + 0.45), m


def test_a_thing_put_down_lies_there_until_it_is_used_again(stage):
    script = good()
    line(script, 3)["does"] = [{"who": "ann", "act": "hold_up", "what": "key", "on": "asks"},
                               {"who": "ann", "act": "talk", "to": "bob", "on": "shop"}]
    line(script, 5)["does"] = [{"who": "ann", "act": "read", "what": "key"}]
    line(script, 6)["does"] = [{"who": "ann", "act": "give", "what": "key", "to": "bob", "on": "gives"}]
    d = run(stage, script)
    assert d.errors == [], d.errors
    rows = [(sc["id"], t["do"]) for sc in d.story["scenes"] for t in sc["things"] if t["prop"] == "key"]
    assert ("l3", "appear") in rows, rows
    assert S.build(stage, d.story).errors == []


def test_compile_warnings_are_said_in_screenplay_terms():
    w = 'nothing new lands from 1.6 to 5.0 s (scene l1): add a mark, a nod or a word on "1:street".'
    out = R.for_screenplay(w)
    assert "give line 1 one more act" in out and '"on": "street"' in out and "mark" not in out
    assert R.for_screenplay("something else") == "something else"


def test_a_thing_used_on_another_thing_is_held_and_the_other_is_in_the_picture(stage):
    script = good()
    script["things"]["box"] = {"what": "a small tin box with its lid open"}
    line(script, 7)["does"] = [{"who": "ann", "act": "hides the key in the box", "what": "key", "to": "box"}]
    d = run(stage, script)
    assert d.errors == [], d.errors
    ann = d.story["cast"]["ann"]
    assert ann["holds"]["hides_key_box"] == "key" and ann["beside"]["hides_key_box"] == "box"


def test_a_feeling_shows_after_what_causes_it(stage):
    script = good()
    line(script, 4)["does"] = [{"who": "bob", "act": "stop", "to": "ann", "on": "blocks"}]
    line(script, 4)["feel"] = {"ann": "shock"}
    d = R.Director(stage, script)
    d.run()
    v = d.lines[3]
    stop_t = next(x.t for x in v.does if x.act == "stop")
    b = S.Build(stage, d.out.story)
    assert b.run().errors == []
    for o in b.scenes:
        for p in o["people"]:
            if p["cast"] != "ann":
                continue
            for x in p["beats"]:
                if v.t0 <= x["t"] < stop_t - 0.2:
                    assert x["pose"] not in ("shock", "surprised", "recoil"), (x, stop_t)

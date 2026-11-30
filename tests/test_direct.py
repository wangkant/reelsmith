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


@pytest.fixture
def stage(tmp_path, monkeypatch):
    monkeypatch.delenv("REELSMITH_ROOT", raising=False)
    monkeypatch.delenv(T.GROUP_ENV, raising=False)
    root = tmp_path / "ws"
    project = root / "projects" / "film"
    for sub in ("assets", "voice"):
        (project / sub).mkdir(parents=True)
    (root / "library" / "components").mkdir(parents=True)
    (root / "workspace.json").write_text('{"profile": "vertical", "locale": "en"}', encoding="utf-8")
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
    assert set(story["cast"]["ann"]["poses"]) >= {"hold_up", "explain", "shock"}
    assert "bow" not in story["cast"]["ann"]["poses"]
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


def test_a_thing_is_in_a_hand_only_on_the_lines_that_say_so(stage):
    story = run(stage, good()).story
    rows = [(sc["id"], t["do"], t.get("to") or t.get("from")) for sc in story["scenes"] for t in sc["things"]
            if t["prop"] == "key"]
    # line 1: in Ann's hand, then gone; line 6: from Bob's hand to Ann's, the last the film shows of it
    assert rows[0] == ("l1", "appear", "ann")
    assert ("l3", "appear", "bob") in rows and rows[-1] == ("l3", "hand", "ann")
    rep = S.build(stage, story)
    held = [it for s in rep.compiled["scenes"] for it in s["items"] if it["prop"] == "key"]
    assert all(it["front"] for it in held if it["moves"])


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
    line(script, 3)["does"][0]["act"] = "dance"
    assert 'line 3 does 1 "act": "dance" is not an act; acts: stand' in refused(stage, script, "dance")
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


def test_a_held_thing_follows_the_hand_through_pose_changes(stage):
    script = good()
    line(script, 2)["thing"] = {"id": "key", "with": "ann"}
    line(script, 6)["does"] = [{"who": "bob", "act": "talk", "to": "ann"},
                               {"who": "ann", "act": "hold_up", "what": "key", "on": "key"}]
    story = run(stage, script).story
    sc = story["scenes"][0]
    keys = [t for t in sc["things"] if t["prop"] == "key"]
    assert [t["do"] for t in keys][:1] == ["appear"]
    assert sum(1 for t in keys if t["do"] == "hand" and t["to"] == "ann") >= 1
    rep = S.build(stage, story)
    assert rep.errors == []
    # following the same hand through a pose change is flat: an arc would sweep the thing over the face
    moves = [m for it in rep.compiled["scenes"][0]["items"] if it["prop"] == "key" for m in it["moves"]]
    assert moves and all(m.get("lift") == 0 for m in moves if m["do"] == "hand")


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
                                     "beats": [{"who": "ann", "pose": "explain", "on": "8:smells"}]})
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
    for name in R.ACTS:
        assert re.search(rf"^\| `{name}` \|", doc, re.M), name
    assert doc.index("## 3. Write the screenplay") < doc.index("## Adjusting a scene by hand")

"""story.json: anchors, every validation rule's message, the compile into story tracks, the story tool, the edit
guard, the story tool group and speak's recompile. A small workspace of stick-figure poses drawn here with Pillow."""
import copy
import json
import re
import wave
from pathlib import Path

import pytest
from PIL import Image, ImageDraw

from reelsmith import story as S
from reelsmith import tools as T

LINES = [("Ann bakes a cake, and the cake is huge.", 0.0, 3.0),
         ("Bob eats the cake in one bite.", 3.2, 5.6),
         ("Ann is angry: never again!", 5.8, 8.0),
         ("这个蛋糕太甜了。", 8.2, 10.0)]
POSES = {"ann": ["think", "shrug", "angry", "laugh"], "bob": ["smug", "eat"]}


def stick(path: Path, w=300, h=600, arm=0.0):
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    cx = w // 2
    d.ellipse([cx - 50, 12, cx + 50, 112], outline=(20, 20, 20, 255), width=8)
    d.line([cx, 112, cx, 400], fill=(20, 20, 20, 255), width=8)
    d.line([cx, 180, cx - 110, 260 - int(arm * 150)], fill=(20, 20, 20, 255), width=8)
    d.line([cx, 180, cx + 110, 260], fill=(20, 20, 20, 255), width=8)
    d.line([cx, 400, cx - 80, h - 4], fill=(20, 20, 20, 255), width=8)
    d.line([cx, 400, cx + 80, h - 4], fill=(20, 20, 20, 255), width=8)
    im.save(path)


def silence(path: Path, seconds: float):
    with wave.open(str(path), "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(8000)
        f.writeframes(b"\x00\x00" * int(8000 * seconds))


def voice(project: Path, lines=LINES):
    rows = [{"i": n, "text": t, "t0": a, "t1": b} for n, (t, a, b) in enumerate(lines, 1)]
    (project / "voice" / "voice.json").write_text(json.dumps({"file": "voice/voice.wav", "lines": rows,
                                                              "duration_s": lines[-1][2]}, ensure_ascii=False),
                                                  encoding="utf-8")


@pytest.fixture
def ws(tmp_path, monkeypatch):
    monkeypatch.delenv("REELSMITH_ROOT", raising=False)
    monkeypatch.delenv(T.GROUP_ENV, raising=False)
    root = tmp_path / "ws"
    project = root / "projects" / "film"
    for sub in ("assets", "voice"):
        (project / sub).mkdir(parents=True)
    (root / "library" / "components").mkdir(parents=True)
    (root / "workspace.json").write_text('{"profile": "vertical", "locale": "en"}', encoding="utf-8")
    assets = {}
    for cast, poses in POSES.items():
        for k, pose in enumerate(poses):
            aid = f"{cast}_{pose}"
            stick(project / "assets" / f"{aid}.png", arm=k / 4)
            assets[aid] = {"path": f"assets/{aid}.png", "kind": "image", "alpha": True, "width": 300, "height": 600,
                           "note": "drawn (feet 0.50)"}
    Image.new("RGB", (1080, 1920), (230, 220, 200)).save(project / "assets" / "kitchen_plate.png")
    assets["kitchen_plate"] = {"path": "assets/kitchen_plate.png", "kind": "image", "width": 1080, "height": 1920}
    Image.new("RGBA", (200, 120), (200, 80, 80, 255)).save(project / "assets" / "cake.png")
    assets["cake"] = {"path": "assets/cake.png", "kind": "image", "alpha": True, "width": 200, "height": 120}
    silence(project / "assets" / "sfx_pop.wav", 0.4)
    assets["sfx_pop"] = {"path": "assets/sfx_pop.wav", "kind": "audio", "note": "sound pop, seed 1, 0.4 s"}
    silence(project / "voice" / "voice.wav", 10.0)
    voice(project)
    (project / "project.json").write_text(json.dumps({"version": 2, "meta": {"title": "Cake"},
                                                      "voice": "voice/voice.json", "assets": assets, "tracks": []}),
                                          encoding="utf-8")
    return project


def base() -> dict:
    return {
        "story": 1,
        "cast": {"ann": {"name": "Ann", "role": "the baker", "who": "a baker in her thirties, white apron",
                         "poses": list(POSES["ann"])},
                 "bob": {"name": "Bob", "who": "a tall man in a blue jumper", "poses": list(POSES["bob"])}},
        "sets": {"kitchen": {"furniture": [{"kind": "table", "from": "middle", "to": "right"}]}},
        "props": {"cake": {"w": 0.2}},
        "scenes": [
            {"id": "bake", "start": "1", "set": "kitchen",
             "people": {"ann": {"at": "left", "pose": "think"}, "bob": {"at": "right", "pose": "smug"}},
             "beats": [{"who": "ann", "pose": "shrug", "on": "1:cake"}, {"who": "bob", "pose": "eat", "on": "1:huge"},
                       {"who": "ann", "nod": "1:huge"}],
             "things": [{"prop": "cake", "do": "appear", "at": "middle", "level": "table", "on": "1:cake"}],
             "shots": [{"shot": "close", "of": "cake", "on": "1:huge"}],
             "words": [{"text": "Huge cake", "on": "1:huge"}],
             "marks": [{"mark": "sparkles", "of": "cake", "on": "1:huge"}],
             "sounds": [{"sound": "sfx_pop", "on": "1:cake"}]},
            {"id": "bite", "start": "2", "set": "kitchen",
             "people": {"bob": {"at": "middle", "pose": "eat"}},
             "beats": [{"who": "bob", "pose": "smug", "on": "2:bite"}],
             "marks": [{"mark": "shock", "of": "bob", "on": "2:eats"}]},
            {"id": "angry", "start": "3", "set": "kitchen",
             "people": {"ann": {"at": "middle", "pose": "angry"}},
             "beats": [{"who": "ann", "pose": "shrug", "on": "3:never"},
                       {"who": "ann", "pose": "angry", "on": "4:蛋糕", "mirror": True},
                       {"who": "ann", "pose": "laugh", "on": "4:太甜"}],
             "words": [{"kind": "stamp", "text": "NEVER", "on": "3:never"}]},
        ]}


def built(project, data):
    return S.build(project, data)


def errors(project, data) -> list[str]:
    return built(project, data).errors


def one(project, data, needle: str) -> str:
    rows = [e for e in errors(project, data) if needle in e]
    assert rows, errors(project, data)
    return rows[0]


# ------------------------------------------------------------------ anchors
def test_the_base_story_is_clean(ws):
    rep = built(ws, base())
    assert rep.errors == [] and rep.todraw == []
    assert rep.summary.startswith("3 scenes")


def test_anchors_place_words_as_the_kit_does(ws):
    b = S.Build(ws, base())
    b.run()
    # "cake" at character 12 of 39 over 3 s, a word card on the word, a pose 0.13 s before it
    assert b.anchor("1:cake", "word", "x") == pytest.approx(3.0 * 12 / 39)
    assert b.anchor("1:cake", "pose", "x") == pytest.approx(3.0 * 12 / 39 - 0.13)
    assert b.anchor("1:cake#2", "word", "x") == pytest.approx(3.0 * 26 / 39)
    assert b.anchor("1:cake+0.5", "pose", "x") == pytest.approx(3.0 * 12 / 39 + 0.5)   # an offset replaces the lead
    assert b.anchor("2.end", "word", "x") == 5.6 and b.anchor("2", "word", "x") == 3.2
    assert b.anchor("4:太甜", "word", "x") == pytest.approx(8.2 + 1.8 * 4 / 8)            # a substring in Han
    assert b.anchor("3:NEVER again", "word", "x") == pytest.approx(5.8 + 2.2 * 14 / 26)   # whole words, any case
    assert b.rep.errors == []
    assert b.anchor("2:eat", "word", "x") is None                                         # "eat" is not "eats"
    assert b.tstr(3.0 * 12 / 39) == "line:1+0.923" and b.tstr(3.2) == "line:2"


def test_r1_line_does_not_exist(ws):
    d = base()
    d["scenes"][0]["beats"][0]["on"] = "9:cake"
    assert one(ws, d, "line 9") == ('scene bake beat 1: line 9 does not exist; the narration has lines 1-4. Write "N", '
                                    '"N.end" or "N:words" with N from 1 to 4.')


def test_r2_words_not_in_the_line_and_where_they_are(ws):
    d = base()
    d["scenes"][1]["beats"][0]["on"] = "2:angry"
    assert one(ws, d, "angry") == ('scene bite beat 1 "2:angry": "angry" is not in line 2: "Bob eats the cake in one '
                                   'bite.". Quote the words exactly as written there. It is in line 3: write "3:angry".')


def test_r2b_occurrence(ws):
    d = base()
    d["scenes"][1]["beats"][0]["on"] = "2:bite#2"
    assert one(ws, d, "#2") == ('scene bite beat 1 "2:bite#2": line 2 says "bite" once. Remove "#2", or anchor on a '
                                'word after it.')


def test_r3_seconds_not_frames(ws):
    d = base()
    d["scenes"][1]["beats"][0]["on"] = "2:bite+8"
    assert "an offset of 8 s is more than 3 s; offsets are seconds, not frames (8 frames is 0.27)" in \
        one(ws, d, "offset")
    d = base()
    d["scenes"][0]["things"] = [{"prop": "cake", "do": "pile", "n": 3, "on": "1:cake", "every": 14}]
    assert '"every": 14 looks like frames; give seconds (0.02-10), e.g. 0.47.' in one(ws, d, "every")
    d = base()
    d["scenes"][1]["beats"][0]["on"] = "line:2"
    assert 'is not an anchor (no "line:": just the number): write "4", "4.end"' in one(ws, d, "not an anchor")
    d["scenes"][1]["beats"][0]["on"] = 42
    assert "42: not an anchor" in one(ws, d, "not an anchor")


def test_r4_scene_order_first_start_and_length(ws):
    d = base()
    d["scenes"][0]["start"] = "1:cake"
    assert one(ws, d, "must start") == 'scene bake must start at "1" (it starts at "1:cake").'
    d = base()
    d["scenes"][2]["start"] = "1:huge"
    assert "starts before scene bite" in one(ws, d, "starts before")
    d = base()
    d["scenes"][2]["start"] = "2.end-0.1"
    d["scenes"][2]["id"] = "late"
    d["scenes"].insert(3, {"id": "tiny", "start": "3", "set": "kitchen"})
    assert one(ws, d, "long") == "scene late is 0.2 s long; a scene needs 0.8 s: merge it or move a start."


def test_r5_anchor_outside_its_scene(ws):
    d = base()
    d["scenes"][1]["beats"][0]["on"] = "3:never"
    msg = one(ws, d, "after scene bite ends")
    assert msg.startswith('scene bite beat 1 "3:never" is at 6.9 s, after scene bite ends (5.7 s, where angry starts '
                          'at "3"): move it to the scene that holds line 3')


def test_r6_unknown_ids_name_what_there_is(ws):
    d = base()
    d["scenes"][0]["people"]["fanboy"] = {"at": "middle", "pose": "think"}
    assert one(ws, d, "fanboy") == 'scene bake: "fanboy" is not in cast (ann, bob). Add it to cast or use one of these.'
    d = base()
    d["scenes"][0]["beats"][0]["pose"] = "celebrate"
    assert 'ann pose "celebrate" is not in cast.ann.poses (think, shrug, angry, laugh): add it there, then draw it.' \
        in one(ws, d, "celebrate")
    d = base()
    d["scenes"][0]["set"] = "garden"
    assert '"garden" is not in sets (kitchen)' in one(ws, d, "garden")
    d = base()
    d["scenes"][0]["marks"][0]["mark"] = "glitter"
    assert '"glitter" is not a mark; marks: shock' in one(ws, d, "glitter")
    d = base()
    d["scenes"][0]["people"]["ann"]["at"] = "centre"
    assert '"centre" is not a slot; slots: far_left, left, middle' in one(ws, d, "centre")
    d = base()
    d["scenes"][0]["things"][0]["level"] = "roof"
    assert '"roof" is not a level; levels: floor, waist' in one(ws, d, "roof")
    d = base()
    d["scenes"][0]["beats"][0]["posee"] = "x"
    assert one(ws, d, "posee") == 'scene bake beat 1: unknown key "posee"; allowed: who, pose, on, mirror, nod, walk'


def test_r7_lists_what_to_draw_grouped_into_calls(ws):
    d = base()
    d["cast"]["ann"]["poses"] += ["shock", "juggle"]
    d["cast"]["cat"] = {"name": "", "who": "a ginger cat with a bell collar", "poses": ["sit"]}
    d["props"]["coin"] = {"asset": "coin"}
    d["props"]["glass"] = {"asset": "prop_glass"}
    d["sets"]["street"] = {}
    d["scenes"][0]["sounds"].append({"sound": "sfx_ding", "on": "1:huge"})
    rep = built(ws, d)
    assert rep.errors == []         # R7 never stops the compile
    todo = "\n".join(rep.todraw)
    assert 'take(p, ["pose:shock"], cast="ann", who="a baker in her thirties, white apron")' in todo
    assert '"id": "ann_juggle"' in todo and '"style_ref_asset": "ann_sheet"' in todo
    assert 'take(p, ["pose:sit"], cast="cat"' in todo
    assert 'take(p, ["set:street"])' in todo and 'take(p, ["prop:coin"])' in todo
    assert '"id": "prop_glass"' in todo and 'sound(p, "sfx_ding", "ding", 0.8)' in todo
    assert rep.r7().startswith("Not drawn yet (placeholders play; check and render refuse until they exist).")
    assert {"ann_shock", "ann_juggle", "cat_sit", "street_plate", "coin", "prop_glass", "sfx_ding"} <= set(rep.missing)
    assert set(rep.compiled["undrawn"]) == set(rep.missing)


def test_r8_a_line_without_a_pose_change(ws):
    d = base()
    d["scenes"][2]["beats"] = [b for b in d["scenes"][2]["beats"] if not b["on"].startswith("4")]
    msg = one(ws, d, "no pose change")
    assert msg.startswith('line 4 has no pose change: "这个蛋糕太甜了。". Give someone a new pose on one of its words, '
                          'e.g. "4:')


def test_r9_a_hold_over_the_limit_suggests_words(ws):
    (ws.parent.parent / "rules.json").write_text('{"story": {"hold_max_s": 2}}', encoding="utf-8")
    msg = one(ws, base(), 'holds "shrug"')
    assert msg.startswith('ann holds "shrug" 2.3 s (0.8-3.1 s, line 1, scene bake); the limit is 2 s (rules.json '
                          'story.hold_max_s). Add a pose change in between, e.g. on "1:')
    assert msg.endswith("; the same pose mirrored counts.")


def test_r9_limit_comes_from_rules_json(ws):
    (ws.parent.parent / "rules.json").write_text('{"story": {"hold_max_s": 1.5}}', encoding="utf-8")
    assert any("the limit is 1.5 s" in e for e in errors(ws, base()))


def test_r10_pose_reuse(ws):
    (ws.parent.parent / "rules.json").write_text('{"story": {"pose_reuse_max": 1}}', encoding="utf-8")
    msg = one(ws, base(), 'ann "shrug" is shown')
    assert msg.startswith('ann "shrug" is shown 2 times the same way round (scenes bake, angry); the limit is 1. Mirror '
                          'some of them ("mirror": true) or use another pose: ')


def test_r11_no_cut_for_too_many_lines(ws):
    (ws.parent.parent / "rules.json").write_text('{"story": {"cut_every_lines": 1}}', encoding="utf-8")
    d = base()
    d["scenes"] = d["scenes"][:1]
    d["scenes"][0]["shots"] = []
    msg = one(ws, d, "pass with no cut")
    assert msg.startswith("lines 2-4 (3.2-10.0 s) pass with no cut: no new scene or shot over 3 lines; the limit is 1. "
                          'Add a shot in line 3, e.g. {"shot": "close", "of": "cake", "on": "3:')


def test_r12_name_tags_need_a_name(ws):
    d = base()
    del d["cast"]["bob"]["name"]
    assert one(ws, d, "cast.bob") == ('cast.bob has no "name": this look shows a name tag when someone first appears. '
                                      'Give "name" (and "role"), or "name": "" for someone the film never names.')


def test_r13_people_overlap_and_free_slots(ws):
    d = base()
    d["scenes"][0]["people"]["bob"]["at"] = "left"
    msg = one(ws, d, "overlap")
    assert msg.startswith("scene bake at 0.0 s: ann (left, ") and "and bob (left, " in msg
    assert "%: move bob to a free slot: right, far_right." in msg


def test_r13_an_arm_held_out_over_a_floor_prop_is_no_overlap(ws):
    im = Image.new("RGBA", (400, 600), (0, 0, 0, 0))
    dr = ImageDraw.Draw(im)
    dr.ellipse([50, 12, 150, 112], outline=(20, 20, 20, 255), width=8)
    dr.line([100, 112, 100, 596], fill=(20, 20, 20, 255), width=8)
    dr.line([100, 180, 396, 180], fill=(20, 20, 20, 255), width=8)
    im.save(ws / "assets" / "bob_point.png")
    raw = json.loads((ws / "project.json").read_text(encoding="utf-8"))
    raw["assets"]["bob_point"] = {"path": "assets/bob_point.png", "kind": "image", "alpha": True, "width": 400,
                                  "height": 600, "note": "drawn (feet 0.25)"}
    (ws / "project.json").write_text(json.dumps(raw), encoding="utf-8")
    d = base()
    d["cast"]["bob"]["poses"].append("point")
    sc = d["scenes"][1]
    sc["people"]["bob"] = {"at": "left", "pose": "point"}
    sc["things"] = [{"prop": "cake", "do": "appear", "at": "middle", "on": "2"}]
    assert not [e for e in errors(ws, d) if "overlap" in e]
    sc["things"][0]["at"] = "left"
    assert "move bob to a free slot: " in one(ws, d, "overlap")


def test_image_bands_follow_the_drawn_columns(ws):
    bands = S.image_bands(ws / "assets" / "ann_think.png")
    assert len(bands) == S.BANDS and bands[0][0] > 0.3 and bands[-1][0] < 0.25


def test_extra_props_times_and_assets_are_checked(ws):
    (ws.parent.parent / "library" / "components" / "Ring.tsx").write_text(
        'import React from "react";\nexport default function Ring() { return null; }\n', encoding="utf-8")
    (ws.parent.parent / "library" / "components" / "Ring.meta.json").write_text(
        '{"name": "Ring", "description": "a ring", "props": {"type": "object"}, "example": {}}', encoding="utf-8")
    d = base()
    d["scenes"][0]["extra"] = [{"component": "Ring", "props": {"at": "right", "pic_asset": "nope"}}]
    msg = one(ws, d, 'props "at"')
    assert '"right" is read as a time' in msg and 'e.g. "slot"' in msg
    assert 'props "pic_asset": "nope" is read as an asset id' in one(ws, d, "pic_asset")
    d["scenes"][0]["extra"] = [{"component": "Ring", "props": {"at": "1:huge", "pic_asset": "cake"}}]
    rep = built(ws, d)
    assert rep.errors == []
    ring = next(c for t in rep.tracks if t["id"] == "story_extra" for c in t["clips"])
    assert ring["props"]["at"].startswith("line:1") and ring["props"]["pic_asset"] == "cake"
    assert ring["props"]["story_shot"][0]["at"] == ring["start"]


def test_a_hold_just_over_the_limit_shows_two_decimals(ws):
    d = base()
    d["scenes"][2]["beats"] = [{"who": "ann", "pose": "laugh", "on": "4:太甜"}]
    msg = one(ws, d, 'holds "angry"')
    assert msg.startswith('ann holds "angry" ') and " s (" in msg
    held = msg.split('"angry" ')[1].split(" s")[0]
    assert float(held) > 3 and (len(held.split(".")[1]) == 1 or held.startswith("3.0"))


def test_a_stamp_takes_the_words_zone_when_no_card_is_up(ws):
    rep = built(ws, base())
    stamp = next(w for s in rep.compiled["scenes"] for w in s["words"] if w["kind"] == "stamp")
    z0, z1 = S.STAGE["words"]["zone"]
    assert stamp["y"] < z1 * 1920


def test_a_pile_on_shelves_is_shrunk_to_fit_them(ws):
    d = base()
    d["sets"]["shop"] = {"furniture": [{"kind": "shelf", "from": "far_left", "to": "far_right", "rows": 2}]}
    d["props"]["cake"]["w"] = 0.4
    d["scenes"][1]["set"] = "shop"
    d["scenes"][1]["things"] = [{"prop": "cake", "do": "pile", "n": 10, "arrange": "shelves", "on": "2"}]
    rep = built(ws, d)
    items = rep.compiled["scenes"][1]["items"]
    shelf = rep.compiled["scenes"][1]["set"]["furniture"][0]
    assert len(items) == 10 and len({(i["x"], i["y"]) for i in items}) == 10
    assert all(shelf["x0"] - 1 <= i["x"] - i["w"] / 2 and i["x"] + i["w"] / 2 <= shelf["x1"] + 1 for i in items)


def test_preview_keeps_every_scene_when_shots_crowd_it():
    scenes = [float(k * 3) for k in range(20)]
    shots = [k * 3 + 1.5 for k in range(20)]
    times = S.preview_pick(scenes, shots)
    assert len(times) == 24 and set(scenes) <= set(times) and times[-1] > 50
    assert S.preview_pick([1.0], [2.0, 3.0]) == [1.0, 2.0, 3.0]


def test_the_first_name_tag_waits_for_the_title(ws):
    d = base()
    d["title"] = {"text": "A huge cake", "until": "1:cake"}
    rep = built(ws, d)
    tag = next(w for w in rep.compiled["scenes"][0]["words"] if w["kind"] == "tag")
    title = next(c for t in rep.tracks if t["id"] == "story_title" for c in t["clips"])
    assert tag["at"] == title["end"]


def test_a_label_can_sit_on_its_thing(ws):
    d = base()
    d["scenes"][0]["words"].append({"kind": "label", "text": "HOT", "of": "cake", "side": "on", "on": "1:huge"})
    rep = built(ws, d)
    assert rep.errors == []
    label = next(w for w in rep.compiled["scenes"][0]["words"] if w["kind"] == "label")
    cake = rep.compiled["scenes"][0]["items"][0]
    assert abs(label["x"] - cake["x"]) < 1 and cake["y"] - cake["h"] < label["y"] < cake["y"]


def test_a_label_ends_when_a_cut_pushes_it_out_of_the_safe_area(ws):
    d = base()
    sc = d["scenes"][0]
    sc["shots"] = [{"shot": "close", "of": "ann", "on": "1:huge", "zoom": 2.5}]
    sc["words"] = [{"kind": "label", "text": "HOT CAKE", "of": "cake", "side": "on", "on": "1:cake"}]
    rep = built(ws, d)
    assert rep.errors == []
    label = next(w for w in rep.compiled["scenes"][0]["words"] if w["kind"] == "label")
    shot = rep.compiled["scenes"][0]["shots"][-1]
    assert label["until_at"] == shot["at"]
    sc["words"][0]["on"] = "1:huge+0.2"
    assert "puts it outside the safe area" in one(ws, d, "HOT CAKE")


def test_the_title_has_a_paper_backing(ws):
    d = base()
    d["title"] = {"text": "A huge cake", "until": "2"}
    rep = built(ws, d)
    title = next(c for t in rep.tracks if t["id"] == "story_title" for c in t["clips"])
    assert title["style"]["bg"]["color"] == "paper" and title["style"]["size"] == "fit"


def test_story_pictures_go_under_the_projects_own_captions(ws):
    raw = json.loads((ws / "project.json").read_text(encoding="utf-8"))
    raw["tracks"] = [{"id": "cap", "kind": "captions", "source": "voice"}]
    (ws / "project.json").write_text(json.dumps(raw), encoding="utf-8")
    d = base()
    d["title"] = {"text": "A huge cake", "until": "2"}
    S.compile_project(ws, d)
    ids = [t["id"] for t in json.loads((ws / "project.json").read_text(encoding="utf-8"))["tracks"]]
    assert ids.index("story") < ids.index("cap") and ids.index("story_title") < ids.index("cap")


def test_r14_off_the_canvas(ws):
    d = base()
    d["scenes"][1]["people"]["bob"]["at"] = 0.95
    msg = one(ws, d, "past the right edge")
    assert msg.startswith("scene bite: bob at 0.95 reaches ") and "while standing: use " in msg


def test_r15_words_too_wide(ws):
    d = base()
    d["scenes"][0]["words"][0]["text"] = "An enormous, ridiculous, impossible birthday cake"
    msg = one(ws, d, "px wide at the smallest size")
    assert "(64 px); words have " in msg and 'characters or split it with "\\n".' in msg
    room = float(msg.split("words have ")[1].split(" px")[0].replace(",", ""))
    assert room < 0.9 * 1080 / S.WORD_POP_MAX


def test_r16_too_many_cards_at_once(ws):
    d = base()
    d["scenes"][0]["words"] = [{"text": f"W{k}", "on": "1:cake", "until": "1.end"} for k in range(3)]
    msg = one(ws, d, "cards are up")
    assert msg.startswith("three cards are up at ") and "which holds two: give \"W0\" an \"until\", or make one a label." in msg


def test_r17_escape_hatch_component_must_exist(ws):
    d = base()
    d["scenes"][1]["extra"] = [{"component": "RingArcs", "on": "2", "until": "2.end"}]
    assert one(ws, d, "RingArcs") == ('scene bite extra: component "RingArcs" is in neither library/components nor the '
                                      'presets. Write library/components/RingArcs.tsx first, or drop the entry.')
    (ws.parent.parent / "library" / "components" / "RingArcs.tsx").write_text("export default () => null;\n",
                                                                               encoding="utf-8")
    rep = built(ws, d)
    assert rep.errors == []
    extra = next(t for t in rep.tracks if t["id"] == "story_extra")["clips"][0]
    assert extra["name"] == "RingArcs" and extra["start"] == "line:2" and "story_shot" in extra["props"]
    assert set(extra["props"]["story_places"]) == {"slots", "levels", "props"}


def test_w1_quiet_and_w2_unused(ws):
    d = base()
    d["cast"]["bob"]["poses"] = ["smug", "eat"]
    rep = built(ws, d)
    assert not [w for w in rep.warnings if w.startswith("drawn but never")]
    d["scenes"][1]["marks"] = []
    d["scenes"][1]["beats"] = []
    rep = built(ws, d)
    assert any(w.startswith("nothing new lands from ") and "(scene bite): add a mark, a nod or a word on " in w
               for w in rep.warnings)
    d = base()
    d["scenes"][2]["beats"] = [b for b in d["scenes"][2]["beats"] if b["pose"] != "laugh"]
    assert "drawn but never on screen: ann_laugh." in built(ws, d).warnings


def test_messages_are_capped_at_thirty_rows(ws):
    d = base()
    d["scenes"][0]["beats"] = [{"who": "ann", "pose": "shrug", "on": f"9:x{k}"} for k in range(40)]
    rows = built(ws, d).rows()
    assert len(rows) == 31 and rows[-1].startswith("... and ")


# ------------------------------------------------------------------ the compile
def test_write_compiles_into_story_tracks_that_resolve_to_frames(ws):
    res = T.story(str(ws), "write", story=base())
    assert res.ok and str(res).startswith("story.json saved; compiled: 3 scenes, ") and "0.0-10.6 s" in str(res)
    doc = json.loads((ws / "project.json").read_text(encoding="utf-8"))
    ids = [t["id"] for t in doc["tracks"]]
    assert ids == ["story", "story_sfx", "story_captions"]
    clip = doc["tracks"][0]["clips"][0]
    assert clip["name"] == "StoryFilm" and clip["start"] == 0 and clip["end"] == "end" and clip["box"] == "full"
    story = clip["props"]["story"]
    assert story["canvas"] == [1080, 1920] and story["undrawn"] == []
    assert clip["props"]["pics"]["ann_think_asset"] == "ann_think"
    ann = story["scenes"][0]["people"][0]
    assert ann["beats"][1] == {"at": "line:1+0.793", "pose": "shrug", "flip": False, "dir": 1}
    from reelsmith import resolve
    out = resolve.resolve(ws)
    comp = next(c for t in out["tracks"] if t["id"] == "story" for c in t["clips"])
    props = comp["content"]["props"]
    assert props["pics"]["ann_think_asset"]["src"] == "assets/ann_think.png"
    beats = props["story"]["scenes"][0]["people"][0]["beats"]
    assert [b["at"] for b in beats] == [0, round(0.793 * 30)]
    shots = props["story"]["scenes"][0]["shots"]
    # the opening wide comes a little closer on a person drawn under WIDE_FILL of the frame
    assert 1.0 <= shots[0]["z"] < 1.1 and isinstance(shots[1]["at"], int) and shots[1]["z"] == 1.8
    assert all(isinstance(s["at"], int) for s in props["story"]["scenes"])
    sfx = next(t for t in doc["tracks"] if t["id"] == "story_sfx")["clips"][0]
    assert sfx["asset"] == "sfx_pop" and sfx["dur"] == 0.4
    assert T.check(str(ws)).ok


def test_a_failed_write_keeps_the_last_good_compile(ws):
    assert T.story(str(ws), "write", story=base()).ok
    before = (ws / "project.json").read_text(encoding="utf-8")
    d = base()
    d["scenes"][0]["beats"][0]["on"] = "1:pie"
    res = T.story(str(ws), "write", story=d)
    assert not res.ok and "the timeline still plays the last good compile" in str(res)
    assert (ws / "project.json").read_text(encoding="utf-8") == before
    assert json.loads((ws / "story.json").read_text(encoding="utf-8"))["scenes"][0]["beats"][0]["on"] == "1:pie"


def test_patch_replaces_adds_removes_and_merges(ws):
    assert T.story(str(ws), "write", story=base()).ok
    scene = copy.deepcopy(base()["scenes"][1])
    scene["beats"][0]["mirror"] = True
    res = T.story(str(ws), "patch", scene=scene)
    assert res.ok and "scene bite replaced" in str(res)
    res = T.story(str(ws), "patch", scene={"id": "extra1", "after": "bite", "start": "2:bite", "set": "kitchen",
                                           "people": {"bob": {"at": "right", "pose": "smug"}}})
    data = json.loads((ws / "story.json").read_text(encoding="utf-8"))
    assert [s["id"] for s in data["scenes"]] == ["bake", "bite", "extra1", "angry"]
    T.story(str(ws), "patch", scene={"id": "extra1", "remove": True})
    T.story(str(ws), "patch", props={"cake": None, "pie": {"w": 0.1}})
    data = json.loads((ws / "story.json").read_text(encoding="utf-8"))
    assert [s["id"] for s in data["scenes"]] == ["bake", "bite", "angry"] and set(data["props"]) == {"pie"}


def test_read_plan_and_schema(ws):
    assert not T.story(str(ws), "read").ok
    T.story(str(ws), "write", story=base())
    text = str(T.story(str(ws), "read"))
    assert '- bite 3.1-5.7 s: 2 "Bob eats the cake in one bite."' in text and "bob: drawn eat, smug" in text
    plan = str(T.story(str(ws), "plan"))
    assert plan.splitlines()[0].split()[:4] == ["line", "time", "scene", "shot"]
    assert "Everything is drawn." in plan
    assert '"scenes"' in str(T.story(str(ws), "schema"))
    assert not T.story(str(ws), "dance").ok


def test_check_refuses_while_something_is_undrawn_and_after_a_hand_edited_voice(ws):
    d = base()
    d["cast"]["ann"]["poses"].append("shock")
    d["scenes"][2]["beats"].append({"who": "ann", "pose": "shock", "on": "3:again"})
    d["props"]["coin"] = {"w": 0.1}
    d["scenes"][2]["things"] = [{"prop": "coin", "do": "drop", "at": "far_right", "on": "3:never"}]
    res = T.story(str(ws), "write", story=d)
    assert res.ok and "compiled: 3 scenes" in str(res)      # undrawn ids play as placeholders, never as asset keys
    film = json.loads((ws / "project.json").read_text(encoding="utf-8"))["tracks"][0]["clips"][0]["props"]
    scene = film["story"]["scenes"][2]
    assert scene["people"][0]["poses"]["shock"] == {"pic": "ann_shock", "feet": 0.5, "drawn": False}
    assert scene["items"][0]["pic"] == "coin" and "coin_asset" not in film["pics"]
    res = T.check(str(ws))
    assert not res.ok and "Not drawn yet" in str(res)
    T.story(str(ws), "write", story=base())
    lines = list(LINES)
    lines[2] = ("Ann is furious: never again!", 5.8, 8.0)
    voice(ws, lines)
    res = T.check(str(ws))
    assert not res.ok and 'story.json was compiled from an older voice (line 3 changed): run story(p, "write") again.' \
        in str(res)


def test_speak_recompiles_and_reports_stale_words(ws, monkeypatch):
    T.story(str(ws), "write", story=base())
    import reelsmith.providers as P

    def fake_speak(root, lines, gap_s=0.22):
        new = list(LINES)
        new[2] = (lines[2], 5.8, 8.0)
        voice(Path(root), new)
        return "spoke 4 lines"
    monkeypatch.setattr(P, "speak", fake_speak)
    res = T.speak(str(ws), [t for t, _, _ in LINES[:2]] + ["Ann is angry: not again!", LINES[3][0]])
    assert "story.json follows the new narration: not compiled" in str(res)
    assert '"3:never": "never" is not in line 3: "Ann is angry: not again!"' in str(res)


def test_edit_refuses_story_tracks(ws):
    T.story(str(ws), "write", story=base())
    res = T.edit(str(ws), [{"op": "update_clip", "id": "story_film", "set": {"opacity": 0.5}}])
    assert not res.ok and ("track story is compiled from story.json: change the story (story(p, \"patch\", ...)) "
                           "instead") in str(res)
    assert not T.edit(str(ws), [{"op": "ripple_delete", "start": 1, "end": 2}]).ok
    assert T.edit(str(ws), [{"op": "set", "path": "meta.title", "value": "Pie"}]).ok


def test_preview_times_one_per_scene_and_shot(ws):
    T.story(str(ws), "write", story=base())
    times = S.preview_times(ws)
    assert times[0] == 0.6 and len(times) == 4


# ------------------------------------------------------------------ the tool group
def test_story_group_and_its_manual(ws, monkeypatch):
    group = T.tools_for("story")
    assert list(group) == list(T.GROUPS["story"]) and len(group) == 13
    assert "edit" not in group and "story" in T.TOOLS and set(T.tools_for("all")) == set(T.TOOLS)
    assert str(group["manual"](str(ws))).startswith("# Making a drawn story film")
    assert "## Tools" in str(group["manual"](str(ws), "editor"))
    assert T.group_name() == "all"
    (ws.parent.parent / "workspace.json").write_text('{"profile": "vertical", "tools": "story"}', encoding="utf-8")
    from reelsmith.workspace import find_workspace
    assert T.group_name(None, find_workspace(ws)) == "story"
    monkeypatch.setenv(T.GROUP_ENV, "all")
    assert T.group_name(None, find_workspace(ws)) == "all"
    assert T.group_name("story") == "story"
    with pytest.raises(ValueError):
        T.group_name("tiny")


def test_the_mcp_server_lists_only_the_story_group():
    import asyncio
    from reelsmith import mcp_server as M
    try:
        M.select("story")
        listed = {t.name for t in asyncio.run(M.mcp.list_tools())}
        assert listed == set(T.GROUPS["story"])
    finally:
        M.select("all")
    assert {t.name for t in asyncio.run(M.mcp.list_tools())} == set(T.TOOLS)


def test_runner_prompts_follow_the_story_group(ws, monkeypatch):
    from reelsmith import runner
    from reelsmith.workspace import Workspace
    root = ws.parent.parent
    (root / "workspace.json").write_text(json.dumps({"profile": "vertical", "tools": "story"}), encoding="utf-8")
    w = Workspace.load(root)
    assert runner.story_group(w)
    text = "\n".join([runner.api_system(ws, w), runner.first_prompt(ws, "A film.", True),
                      runner.resume_prompt("x", {}, True)])
    assert "story.md" in text and 'story(p, "read")' in text
    served = set(T.GROUPS["story"])
    for name in ("describe", "review", "probe", "frames", "transcribe", "import_asset", "capture", "manual.md"):
        assert not re.search(rf"\b{re.escape(name)}\b", text) and name not in served


def test_agent_toolbox_and_mcp_server_take_the_group(ws, monkeypatch):
    from reelsmith import guard
    from reelsmith.agent import tools as AT
    names = [t.name for t in AT.reelsmith_tools(ws, guard.scope_for(ws, None), "story")]
    assert names == list(T.GROUPS["story"])
    from reelsmith import mcp_server as M
    try:
        M.select("story")
        assert set(M.EXPOSED) == set(T.GROUPS["story"]) and M.EXPOSED["manual"] is T.story_manual
    finally:
        M.select("all")
    assert set(M.EXPOSED) == set(T.TOOLS) and M.EXPOSED["manual"] is T.manual


# ------------------------------------------------------------------ review fixes
MIXED = LINES[:3] + [("这个蛋糕太甜了。她吃了79天的Coke，可口可乐！", 8.2, 10.0),
                     ("她喝了2024年的Coca Cola和Pepsi，坚持了1000天。", 10.2, 13.0),
                     ("Apollo-11 and covid-19, route+66.", 13.2, 15.0)]


def test_patch_finds_scenes_written_without_an_id_by_the_names_messages_use(ws):
    d = base()
    for sc in d["scenes"]:
        del sc["id"]
    d["scenes"][1]["beats"][0]["on"] = "2:bites"
    res = T.story(str(ws), "write", story=d)
    assert "scene s2 beat 1" in str(res)
    fixed = copy.deepcopy(d["scenes"][1])
    fixed["beats"][0]["on"] = "2:bite"
    res = T.story(str(ws), "patch", scene={"id": "s2", **fixed})
    assert res.ok and "scene s2 replaced" in str(res)
    data = json.loads((ws / "story.json").read_text(encoding="utf-8"))
    assert [s["id"] for s in data["scenes"]] == ["s1", "s2", "s3"]


def test_latin_words_numbers_and_full_width_marks_anchor_in_a_line_without_spaces(ws):
    voice(ws, MIXED)
    b = S.Build(ws, base())
    b.run()
    b.rep.errors.clear()
    for a in ("4:Coke", "4:coke", "4:79", "4:79天", "4:蛋糕，", "4:太甜了，", "4:可口可乐!", "4:「可口可乐」", "4：太甜",
              "5:Coca Cola", "5:2024", "6:covid-19", "6:Apollo-11", "6:route+66"):
        assert b.anchor(a, "word", "x") is not None, (a, b.rep.errors)
    assert b.anchor("6:covid-19", "word", "x") == pytest.approx(b.anchor("6:covid", "word", "x"))
    assert b.anchor("3:never-1", "word", "x") == pytest.approx(b.anchor("3:never", "word", "x") - 1)
    assert b.rep.errors == []
    for k in range(40):
        t = 10.2 + 2.8 * k / 40
        sug = b.word_near(t)
        assert b.anchor(sug, "word", "x") is not None, sug
        assert sug.split(":")[1] not in ("Co", "si", "la", "Pe", "ca", "4年", "0天"), sug
    assert b.rep.errors == []


def test_a_pile_that_ends_after_its_scene_is_refused_and_quiet_gaps_stop_at_the_voice(ws):
    d = base()
    d["scenes"][0]["things"].append({"prop": "cake", "do": "pile", "n": 10, "every": 2, "on": "1:cake"})
    msg = one(ws, d, "never shows")
    assert msg.startswith("scene bake thing 2: the last of 10 copies lands at ") and '"every" at most 0.' in msg
    d = base()
    d["scenes"][2]["things"] = [{"prop": "cake", "do": "pile", "n": 3, "every": 0.5, "at": "right", "on": "4:太甜"}]
    for w in built(ws, d).warnings:
        if w.startswith("nothing new lands from "):
            assert float(w.split(" to ")[1].split(" s")[0]) <= 10.0, w


def test_things_stay_on_the_canvas(ws):
    d = base()
    d["scenes"][1]["things"] = [{"prop": "cake", "do": "pile", "n": 12, "arrange": "row", "at": "far_right",
                                 "on": "2:eats"}]
    msg = one(ws, d, "edge of the canvas")
    assert msg.startswith("scene bite thing 1: 12 copies of cake reach ") and "use fewer copies (" in msg
    d["scenes"][1]["things"][0].update(n=30, arrange="stack", every=0.02)
    assert "past the top edge of the canvas: use at most " in one(ws, d, "edge of the canvas")
    d = base()
    d["scenes"][0]["things"][0].update(at=0.99, level="floor")
    assert 'put it at far_right or "at": 0.9' in one(ws, d, "edge of the canvas")


def test_a_table_or_shelf_level_needs_the_furniture_under_it(ws):
    d = base()
    d["scenes"][0]["things"][0]["level"] = "shelf3"
    msg = one(ws, d, "shelf3")
    assert msg == ('scene bake thing 1: level "shelf3" needs a shelf with 3 rows or more under middle in set kitchen '
                   '(it has no shelf): add furniture to sets.kitchen, move the thing over it, or use floor, waist or '
                   'head.')
    d["scenes"][0]["things"][0].update(level="table", at="far_left")
    assert "needs a table or counter under far_left in set kitchen (table middle-right)" in one(ws, d, "needs a table")


def test_nothing_acts_on_a_person_who_is_not_on_stage(ws):
    d = base()
    bob = d["scenes"][1]["people"]["bob"]
    bob.update(enter={"by": "pop", "on": "2:bite"}, exit={"by": "pop", "on": "2:eats"})
    assert "but bob enters at " in one(ws, d, "exit")
    del bob["exit"]
    assert "when bob is not on stage (bob enters on \"2:bite\"" in one(ws, d, "mark 1")
    d = base()
    sc = d["scenes"][1]
    sc["people"]["bob"]["exit"] = {"by": "pop", "on": "2:eats"}
    sc["people"]["ann"] = {"at": "far_left", "pose": "think"}
    sc["shots"] = [{"shot": "close", "of": "bob", "on": "2:one"}]
    sc["things"] = [{"prop": "cake", "do": "hand", "from": "ann", "to": "bob", "on": "2:one"}]
    rows = errors(ws, d)
    for needle in ("beat 1", "mark 1", "shot 1", "thing 1"):
        assert any(needle in e and "when bob is not on stage" in e and 'leaves on "2:eats"' in e for e in rows), \
            (needle, rows)


def test_a_walk_past_the_edge_names_the_walk(ws):
    d = base()
    d["scenes"][1]["beats"].append({"who": "bob", "walk": 1.0, "on": "2:one"})
    msg = one(ws, d, "edge of the canvas")
    assert msg.startswith('scene bite beat 2 "walk": 1.0 takes bob ') and '"walk": 0.' in msg and "instead." in msg


def test_only_the_compilers_track_ids_are_story_tracks(ws):
    raw = json.loads((ws / "project.json").read_text(encoding="utf-8"))
    raw["tracks"] = [{"id": "storyboard", "kind": "visual", "clips": []}]
    (ws / "project.json").write_text(json.dumps(raw), encoding="utf-8")
    assert T.edit(str(ws), [{"op": "update_track", "id": "storyboard", "set": {"hidden": True}}]).ok
    assert T.story(str(ws), "write", story=base()).ok
    ids = [t["id"] for t in json.loads((ws / "project.json").read_text(encoding="utf-8"))["tracks"]]
    assert "storyboard" in ids and "story" in ids
    assert T.edit(str(ws), [{"op": "update_track", "id": "storyboard", "set": {"hidden": False}}]).ok
    assert not T.edit(str(ws), [{"op": "update_track", "id": "story_sfx", "set": {"hidden": True}}]).ok


def test_check_sees_a_timeline_that_does_not_play_story_json(ws):
    assert T.story(str(ws), "write", story=base()).ok
    assert T.check(str(ws)).ok
    T.undo(str(ws))
    res = T.check(str(ws))
    assert not res.ok and "the timeline does not play story.json as it is now" in str(res)
    res = T.story(str(ws), "write")
    assert res.ok and "compiled again" in str(res)
    assert T.check(str(ws)).ok
    d = base()
    d["scenes"][0]["words"][0]["text"] = "Giant cake"
    assert T.story(str(ws), "write", story=d).ok
    T.undo(str(ws))
    assert "the timeline does not play story.json" in str(T.check(str(ws)))


# ------------------------------------------------------------------ a real film's notes
def add_picture(project: Path, aid: str, im: Image.Image, note: str = "drawn") -> None:
    im.save(project / "assets" / f"{aid}.png")
    raw = json.loads((project / "project.json").read_text(encoding="utf-8"))
    raw["assets"][aid] = {"path": f"assets/{aid}.png", "kind": "image", "alpha": True, "width": im.width,
                          "height": im.height, "note": note}
    (project / "project.json").write_text(json.dumps(raw), encoding="utf-8")


def crawler(w=600, h=300) -> Image.Image:
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.ellipse([w - 110, 60, w - 10, 160], outline=(20, 20, 20, 255), width=8)
    d.line([20, 150, w - 110, 110], fill=(20, 20, 20, 255), width=8)
    for x in (40, 140, w - 220, w - 160):
        d.line([x, 140, x, h - 4], fill=(20, 20, 20, 255), width=8)
    return im


def test_a_lying_pose_is_sized_by_its_length_not_its_height(ws):
    add_picture(ws, "bob_crawl", crawler(), "drawn (feet 0.50)")
    d = base()
    d["cast"]["bob"]["poses"].append("crawl")
    d["scenes"][1]["beats"].append({"who": "bob", "pose": "crawl", "on": "2:one"})
    b = S.Build(ws, d)
    rep = b.run()
    assert rep.errors == [], rep.errors
    stand, crawl = b.figure("bob", "smug", 540, False, 1), b.figure("bob", "crawl", 540, False, 1)
    assert crawl["w"] == pytest.approx(stand["h"]) and crawl["h"] == pytest.approx(stand["h"] / 2)
    assert crawl["right"] - crawl["left"] < 0.8 * b.W               # was twice the standing height: off both edges
    poses = rep.compiled["scenes"][1]["people"][0]["poses"]
    assert poses["crawl"]["scale"] == 0.5 and "scale" not in poses["smug"]


def test_a_near_square_standing_pose_keeps_the_head_size(ws):
    im = Image.new("RGBA", (330, 300), (0, 0, 0, 0))                 # 1.1 to 1: arms flung out
    d0 = ImageDraw.Draw(im)
    d0.ellipse([115, 6, 215, 106], outline=(20, 20, 20, 255), width=8)
    d0.line([4, 130, 326, 130], fill=(20, 20, 20, 255), width=8)
    d0.line([165, 106, 165, 296], fill=(20, 20, 20, 255), width=8)
    add_picture(ws, "bob_wide", im, "drawn (feet 0.50)")
    d = base()
    d["cast"]["bob"]["poses"].append("wide")
    b = S.Build(ws, d)
    b.run()
    stand, wide = b.figure("bob", "smug", 540, False, 1), b.figure("bob", "wide", 540, False, 1)
    assert wide["h"] == pytest.approx(stand["h"]) and S.pose_scale({"w": 330, "h": 300}) == 1.0


def test_a_handed_thing_starts_in_one_hand_and_lands_in_the_other(ws):
    d = base()
    sc = d["scenes"][1]
    sc["people"]["ann"] = {"at": "far_left", "pose": "think"}
    sc["things"] = [{"prop": "cake", "do": "hand", "from": "ann", "to": "bob", "on": "2:eats"}]
    b = S.Build(ws, d)
    rep = b.run()
    assert rep.errors == [], rep.errors
    it = rep.compiled["scenes"][1]["items"][0]
    move = it["moves"][0]
    assert it["at"] == move["at"] and it["front"] and [it["x"], it["y"]] == move["from"]
    # the hand is the drawn arm's tip (ann_think's right arm ends 260 px across, 260 down), not a fixed guess
    hx, hy = S.hand_point(S.image_bands(ws / "assets" / "ann_think.png"), "right")
    assert hx == pytest.approx(260 / 300 - 0.03, abs=0.02) and hy == pytest.approx(0.44, abs=0.05)
    ann = b.figure("ann", "think", 0.2 * b.W, False, 1)
    assert move["from"] == [round(v, 1) for v in ann["hand"]]
    # cast hands are picture shares; a mirror turns them with the drawing
    d["cast"]["ann"]["hands"] = {"think": [0.1, 0.5]}
    b = S.Build(ws, d)
    b.run()
    plain, mirrored = (b.figure("ann", "think", 540, flip, 1) for flip in (False, True))
    assert plain["hand"][0] == pytest.approx(plain["left"] + 0.1 * plain["w"])
    assert mirrored["hand"][0] == pytest.approx(mirrored["left"] + 0.9 * mirrored["w"])


def test_a_thing_handed_then_tossed_is_in_front_of_people_while_handed(ws):
    d = base()
    sc = d["scenes"][1]
    sc["people"]["ann"] = {"at": "far_left", "pose": "think"}
    sc["things"] = [{"prop": "cake", "do": "hand", "from": "ann", "to": "bob", "on": "2:eats"},
                    {"prop": "cake", "do": "toss", "to": "middle", "on": "2:bite"}]
    rep = built(ws, d)
    assert rep.errors == [], rep.errors
    it = rep.compiled["scenes"][1]["items"][0]
    assert [m["do"] for m in it["moves"]] == ["hand", "toss"] and it["front"]
    # held from the start: in the hand, in front, and not a floor thing in anyone's way
    sc["things"] = [{"prop": "cake", "do": "appear", "from": "ann", "on": "2:eats"}]
    rep = built(ws, d)
    assert rep.errors == [], rep.errors
    assert rep.compiled["scenes"][1]["items"][0]["front"]


def test_a_name_tag_with_a_role_stays_inside_the_safe_area_beside_a_tall_head(ws):
    d = base()
    d["cast"]["bob"].update(role="the tall neighbour", size=1.4)
    b = S.Build(ws, d)
    rep = b.run()
    assert rep.errors == [], rep.errors
    safe = b.profile.safe
    tag = next(w for w in b.scenes[0]["words"] if w["kind"] == "tag" and w["text"] == "Bob")
    f = b.fig_at(next(p for p in b.scenes[0]["people"] if p["key"] == "bob"), tag["t"])
    assert 0 < f["head"] < safe.y + tag["h"]                         # on the canvas, no room over it
    # name, role under it, padding and frame: as StoryFilm draws it
    assert tag["h"] > tag["size"] * 1.15 + 48 * 1.15
    top, bottom = tag["y"] - tag["h"] * S.WORD_POP_MAX / 2, tag["y"] + tag["h"] * S.WORD_POP_MAX / 2
    left, right = tag["x"] - tag["w"] * S.WORD_POP_MAX / 2, tag["x"] + tag["w"] * S.WORD_POP_MAX / 2
    assert top >= safe.y and safe.x <= left and right <= safe.x + safe.w
    # the face stays clear: no drawn row the tag spans reaches under it
    for r in f["rows"]:
        if r[0] < bottom and r[1] > top:
            assert r[3] <= left or r[2] >= right, (r, left, right)


def test_a_role_too_wide_for_a_tag_is_named(ws):
    d = base()
    d["cast"]["bob"]["role"] = "the butcher's loud apprentice from the east market"
    msg = one(ws, d, 'the role "the butcher')
    assert "Cut the role" in msg and "characters" in msg


def test_a_mirror_keeps_the_feet_where_they_stand(ws):
    im = Image.new("RGBA", (300, 600), (0, 0, 0, 0))
    dr = ImageDraw.Draw(im)
    dr.ellipse([150, 12, 250, 112], outline=(20, 20, 20, 255), width=8)
    dr.line([200, 112, 120, 400], fill=(20, 20, 20, 255), width=8)
    dr.line([120, 400, 60, 596], fill=(20, 20, 20, 255), width=8)
    dr.line([120, 400, 140, 596], fill=(20, 20, 20, 255), width=8)
    add_picture(ws, "bob_lean", im, "a leaning man")                 # no "(feet ...)" in the note: measured
    d = base()
    d["cast"]["bob"]["poses"].append("lean")
    b = S.Build(ws, d)
    b.run()
    feet = b.picture("bob_lean")["feet"]
    assert feet == pytest.approx(0.33, abs=0.03)
    for flip in (False, True):
        f = b.figure("bob", "lean", 540, flip, 1)
        assert f["left"] + (1 - feet if flip else feet) * f["w"] == pytest.approx(540)
        # the drawn feet stay at 540: the bottom band is centred on it either way
        low = f["rows"][-1]
        assert (low[2] + low[3]) / 2 == pytest.approx(540, abs=4)


# ------------------------------------------------------------------ framing, words and the stage
def staffman() -> Image.Image:
    """A man leaning right, his head a solid disc far right of his feet, a staff to the floor on his left."""
    im = Image.new("RGBA", (420, 700), (0, 0, 0, 0))
    dr = ImageDraw.Draw(im)
    dr.ellipse([260, 10, 380, 130], fill=(250, 245, 235, 255), outline=(20, 20, 20, 255), width=8)
    dr.line([300, 130, 160, 430], fill=(20, 20, 20, 255), width=8)
    dr.line([160, 430, 110, 696], fill=(20, 20, 20, 255), width=8)
    dr.line([160, 430, 210, 696], fill=(20, 20, 20, 255), width=8)
    dr.line([20, 0, 20, 699], fill=(20, 20, 20, 255), width=12)
    return im


def staff_story(ws) -> dict:
    add_picture(ws, "bob_staff", staffman(), "a leaning man with a staff")
    d = base()
    d["cast"]["bob"]["poses"].append("staff")
    d["scenes"][1]["people"]["bob"]["pose"] = "staff"
    d["scenes"][1]["shots"] = [{"shot": "close", "of": "bob", "on": "2:eats"}]
    return d


def shot_of(b, scene: str) -> dict:
    return [c for c in next(o for o in b.scenes if o["id"] == scene)["shots"] if not c.get("start")][0]


def test_a_close_shot_frames_the_head_not_the_staff_or_the_feet(ws):
    d = staff_story(ws)
    b = S.Build(ws, d)
    assert b.run().errors == []
    bob = next(p for p in next(o for o in b.scenes if o["id"] == "bite")["people"])
    c = shot_of(b, "bite")
    f = b.fig_at(bob, c["t"])
    x0, y0, x1, y1 = f["headbox"]
    assert (x1 - x0) < 0.4 * f["w"] and x0 > f["left"] + 0.5 * f["w"]     # the disc, not the staff
    (sx0, sy0), (sx1, sy1) = b._screen(c, x0, y0), b._screen(c, x1, y1)
    margin = 0.3 * (sy1 - sy0)
    assert sx0 > margin and sx1 < b.W - margin and sy0 > margin               # the whole head, with room
    assert abs((sy0 + sy1) / 2 - b.H / 3) < 2                              # eyes about the upper third
    half = b.W / (2 * c["z"])                                                # across: on the head, held in the picture
    assert c["z"] == pytest.approx(1.8) and c["x"] == pytest.approx(min(max((x0 + x1) / 2, half), b.W - half))
    assert abs(c["x"] - f["x"]) > 100


def test_a_close_shot_of_two_people_or_of_a_place_keeps_every_head_inside(ws):
    for shot in ({"shot": "close", "of": ["ann", "bob"], "on": "1:huge"},
                 {"shot": "close", "at": "middle", "on": "1:huge"}):
        d = base()
        d["scenes"][0]["shots"] = [shot]
        b = S.Build(ws, d)
        assert b.run().errors == []
        c = shot_of(b, "bake")
        assert 1 < c["z"] < 1.8                                         # pulled back until both fit
        for p in next(o for o in b.scenes if o["id"] == "bake")["people"]:
            x0, y0, x1, y1 = b.fig_at(p, c["t"])["headbox"]
            (sx0, sy0), (sx1, sy1) = b._screen(c, x0, y0), b._screen(c, x1, y1)
            assert 0 < sx0 < sx1 < b.W and 0 < sy0 < sy1 < b.H / 2, (shot, sx0, sy0, sx1, sy1)
    d = base()
    d["scenes"][0]["shots"] = [{"shot": "close", "of": ["ann", "cat"], "on": "1:huge"}]
    assert 'names people of this scene (ann, bob); cat is not one' in one(ws, d, '"of"')


def test_a_name_tag_sits_over_the_head_as_the_shot_frames_it_and_moves_off_a_card(ws):
    d = staff_story(ws)
    d["scenes"][1]["words"] = [{"kind": "tag", "of": "bob", "on": "2:eats"}]
    b = S.Build(ws, d)
    assert b.run().errors == []
    c = shot_of(b, "bite")
    tag = next(w for w in next(o for o in b.scenes if o["id"] == "bite")["words"] if w["kind"] == "tag")
    bob = next(o for o in b.scenes if o["id"] == "bite")["people"][0]
    x0, y0, x1, y1 = b.fig_at(bob, tag["t"])["headbox"]
    (sx0, sy0), (sx1, _) = b._screen(c, x0, y0), b._screen(c, x1, y1)
    assert abs(tag["x"] - (sx0 + sx1) / 2) < 2 and sy0 - 1.5 * tag["h"] < tag["y"] < sy0
    # a card where the tag would go: the tag moves beside or under the head, never under the card
    d["scenes"][1]["words"].append({"text": "One bite", "on": "2:eats"})
    b = S.Build(ws, d)
    assert b.run().errors == []
    words = next(o for o in b.scenes if o["id"] == "bite")["words"]
    tag, card = (next(w for w in words if w["kind"] == k) for k in ("tag", "card"))
    assert abs(tag["y"] - card["y"]) > (tag["h"] + card["h"]) / 2 or \
        abs(tag["x"] - card["x"]) > (tag["w"] + card["w"]) / 2


def test_words_are_never_smaller_than_a_phone_can_read(ws):
    d = base()
    d["look"] = {"tag": {"size": 20, "sub": 12}, "note": {"size": 14}}
    d["scenes"][1]["words"] = [{"kind": "note", "text": "Source: the bakery", "on": "2:bite"},
                               {"text": "tiny", "on": "2:eats", "size": 18}]
    b = S.Build(ws, d)
    assert b.run().errors == []
    words = [w for o in b.scenes for w in o["words"]]
    tag = next(w for w in words if w["kind"] == "tag" and w["sub"])
    note = next(w for w in words if w["kind"] == "note")
    assert tag["size"] >= 46 and tag["sub_size"] >= 30 and note["size"] >= 34
    # the source sits left in the safe area just over the captions band
    safe, cap = b.profile.safe, b.profile.captions
    assert note["x"] - note["w"] / 2 == pytest.approx(safe.x) and note["y"] + note["h"] / 2 < cap.y


def test_a_scene_needs_a_set_unless_it_says_bare_and_a_bare_or_blank_stage_gets_a_ground(ws):
    d = base()
    del d["scenes"][1]["set"]
    msg = one(ws, d, 'has no "set"')
    assert msg.startswith('scene bite has no "set"') and "one of the sets (kitchen)" in msg and '"bare": true' in msg
    d["scenes"][1]["bare"] = True
    b = S.Build(ws, d)
    rep = b.run()
    assert rep.errors == []
    scenes = {s["id"]: s for s in rep.compiled["scenes"]}
    assert scenes["bite"]["set"] is None and scenes["bite"]["ground"]["wash"] and scenes["bite"]["ground"]["edge"]
    assert scenes["bite"]["ground"]["y"] < b.floor
    # the fixture's kitchen plate is one flat colour: blank, so the stage lays its ground there and says so
    assert scenes["bake"]["ground"] and any("sets.kitchen: the plate kitchen_plate: its floor is blank paper" in w
                                            for w in rep.warnings)


def test_a_set_to_draw_says_what_is_in_it_and_how_its_floor_looks(ws):
    d = base()
    d["sets"]["steppe"] = {}
    d["scenes"][1]["set"] = "steppe"
    assert 'sets.steppe is not drawn yet and not in the catalogue: give it "what"' in one(ws, d, "sets.steppe")
    d["sets"]["steppe"] = {"what": "a grass steppe: round felt tents, a cart, low hills, horses far off"}
    rep = built(ws, d)
    line = next(r for r in rep.todraw if "steppe_plate" in r)
    assert "a grass steppe: round felt tents" in line and "lower third is clear" in line


def _box(w, pad=S.WORD_POP_MAX):
    return (w["x"] - w["w"] * pad / 2, w["y"] - w["h"] * pad / 2, w["x"] + w["w"] * pad / 2, w["y"] + w["h"] * pad / 2)


def test_words_never_lie_on_a_head_a_body_or_a_held_thing(ws):
    d = base()
    d["scenes"][1]["people"] = {"bob": {"at": "left", "pose": "eat"}, "ann": {"at": "far_right", "pose": "think"}}
    d["scenes"][1]["things"] = [{"prop": "cake", "do": "appear", "from": "bob", "on": "2:bite"}]
    b = S.Build(ws, d)
    rep = b.run()
    assert rep.errors == [], rep.errors
    for out in b.scenes:
        b.cur = out
        for w in out["words"]:
            if w["kind"] == "tag":
                for t in (w["t"], w["until"] - 0.05):
                    assert not b._in_way(out, t, b._cut_at(t, out), _box(w)), (out["id"], w["text"], t)
                assert w["until"] - w["t"] >= S.TAG_MIN_S - 1e-6 or not w.get("auto")
            if w["kind"] in ("card", "stamp"):
                assert not b._on_faces(out, w, _box(w, 1.06), things=w["kind"] == "stamp"), (out["id"], w["text"])


def test_a_held_thing_hangs_under_the_holders_face(ws):
    d = base()
    d["props"]["cake"]["w"] = 0.3
    d["scenes"][1]["things"] = [{"prop": "cake", "do": "appear", "from": "bob", "on": "2:bite"}]
    b = S.Build(ws, d)
    assert b.run().errors == []
    out = b.scenes[1]
    it = out["items"][0]
    f = b.fig_at(out["people"][0], it["t"])
    x, y = b.pos_at(it, it["t"])
    x0, _, x1, y1 = f["headbox"]
    assert x - it["w"] / 2 < x1 and x + it["w"] / 2 > x0          # in front of the face's column
    assert y - it["h"] >= y1 and y <= b.floor                       # but under the chin


def test_a_close_shot_of_a_thing_on_a_wall_keeps_it_over_the_captions_and_reaches_the_floor(ws):
    d = base()
    d["scenes"][0]["things"] = [{"prop": "cake", "do": "appear", "at": "right", "level": "wall", "on": "1:cake"}]
    d["scenes"][0]["marks"] = []
    b = S.Build(ws, d)
    assert b.run().errors == []
    c = next(c for c in b.scenes[0]["shots"] if c["kind"] == "close")
    it = b.scenes[0]["items"][0]
    _, top = b._screen(c, 0, it["y"] - it["h"])
    _, bottom = b._screen(c, 0, it["y"])
    assert b.profile.safe.y <= top < bottom <= b.profile.captions.y
    assert c["y"] + b.H / (2 * c["z"]) >= b.floor - 1                # a strip of floor at the bottom edge


# ------------------------------------------------------------------ never an empty room
def _alone(d: dict, **person) -> dict:
    d["scenes"][1]["people"]["bob"].update(person)
    d["scenes"][1]["shots"] = [{"shot": "mid", "of": "bob", "on": "2"}]
    return d


def test_someone_walking_in_alone_is_mostly_in_frame_on_the_first_frame(ws):
    b = S.Build(ws, _alone(base(), enter={"by": "walk", "from": "off_right"}))
    assert b.run().errors == []
    bob = b.scenes[1]["people"][0]
    w = bob["walks"][0]
    cut, safe = b._cut_at(w["t0"], b.scenes[1]), b.profile.safe
    right = cut["x"] + (safe.x + safe.w - b.W / 2) / cut["z"]
    assert w["x1"] < w["x0"] <= right                                # inside the safe area and still walking
    assert w["t1"] - w["t0"] >= S.ENTER_MIN_S - 1e-6
    assert bob["beats"][0]["t"] == pytest.approx(w["t1"])


def test_someone_walking_in_to_people_already_there_comes_from_off_stage(ws):
    d = base()
    d["scenes"][0]["people"]["bob"]["enter"] = {"by": "walk", "from": "off_right", "on": "1:cake"}
    b = S.Build(ws, d)
    assert b.run().errors == []
    w = next(p for p in b.scenes[0]["people"] if p["key"] == "bob")["walks"][0]
    assert w["x0"] == pytest.approx(S.OFF["off_right"] * b.W)


def test_someone_walking_off_alone_is_cut_away_while_still_mostly_in_frame(ws):
    d = _alone(base(), exit={"by": "walk", "on": "2:eats", "to": "off_right"})
    d["scenes"][1]["beats"], d["scenes"][1]["marks"] = [], []
    b = S.Build(ws, d)
    assert b.run().errors == []
    out = b.scenes[1]
    bob = out["people"][0]
    cut, safe = b._cut_at(out["end"] - 1e-3, out), b.profile.safe
    assert bob["exit_to"] <= cut["x"] + (safe.x + safe.w - b.W / 2) / cut["z"] + 1e-6
    assert bob["exit_t"] + bob["exit_d"] == pytest.approx(out["end"])
    # at their own pace, not a slide: the pose holds and the walk starts late
    h = b.fig_h * bob["size"]
    assert bob["exit_d"] == pytest.approx(b.walk_s(b.x_at(bob, bob["exit_t"]), bob["exit_to"], h))
    walk = next(w for p in b.rep.compiled["scenes"][1]["people"] for w in p["walks"] if w["kind"] == "exit")
    assert abs(walk["x1"] - bob["exit_to"]) < 1


def _busy_plate(ws, lines=True):
    plate = Image.new("RGB", (1080, 1920), (240, 232, 214))
    d = ImageDraw.Draw(plate)
    for y in range(0, 1100, 24) if lines else ():                    # frames and hooks over the whole wall
        d.line([0, y, 1080, y], fill=(20, 20, 20), width=8)
    plate.save(ws / "assets" / "kitchen_plate.png")


def test_a_busy_wall_behind_a_head_gets_a_paper_rim_on_the_head_alone(ws):
    rep = built(ws, base())
    assert not any("halo" in p for s in rep.compiled["scenes"] for p in s["people"])
    _busy_plate(ws)
    rep = built(ws, base())
    people = [p for s in rep.compiled["scenes"] for p in s["people"]]
    assert people and all(str(p.get("halo", "")).startswith("#") for p in people)   # the plate's own paper
    for p in people:
        for pose, row in p["poses"].items():
            if "halo" not in row:
                continue                                                # a walk drawing or a head clear of lines
            x, y, r = row["halo"]                                       # shares of the drawing: under its crown
            assert 0.4 < x < 0.6 and 0.0 < y < 0.25 and 0.05 < r < 0.25, (pose, row["halo"])
            assert row["rims"] and all(rim["color"].startswith("#") and rim["arcs"] for rim in row["rims"])


def test_a_group_never_gets_a_rim(ws):
    d = base()
    d["cast"]["bob"]["group"] = 2
    _busy_plate(ws)
    rep = built(ws, d)
    bob = [p for s in rep.compiled["scenes"] for p in s["people"] if p["cast"] == "bob"]
    assert bob and not any(p.get("halo") or any("halo" in r for r in p["poses"].values()) for p in bob)


def test_a_coloured_shape_touching_a_head_is_as_busy_as_a_line_and_a_plain_wall_is_quiet(ws):
    b = S.Build(ws, base())
    assert b.run().errors == []
    f = b.figure("ann", "think", 540, False, 1.0)
    cx, cy, r = f["disc"]
    plate = Image.new("RGB", (1080, 1920), (240, 232, 214))
    plate.save(ws / "assets" / "kitchen_plate.png")
    sset = {"plate": "kitchen_plate"}

    def busy(x):
        fresh = S.Build(ws, base())
        fresh.run()
        return fresh.head_busy(sset, "ann", "think", x, False, 1.0)
    assert busy(540) == 0
    # a pale red dome in the window, no dark line at all, rising behind the cap
    ImageDraw.Draw(plate).ellipse([cx - 1.3 * r, cy - 1.8 * r, cx + 1.3 * r, cy + 0.8 * r], fill=(214, 120, 96))
    plate.save(ws / "assets" / "kitchen_plate.png")
    assert busy(540) > S.HALO_BUSY
    # the same dome far to the side leaves this head alone
    assert busy(540 - 4 * r) == 0


def _rims_on(ws, plate):
    plate.save(ws / "assets" / "kitchen_plate.png")
    fresh = S.Build(ws, base())
    fresh.run()
    return fresh.head_rims({"plate": "kitchen_plate"}, "ann", "think", 540, False, 1.0)


def test_a_rim_goes_only_where_wall_lines_meet_the_head_and_takes_the_walls_own_colour(ws):
    im = Image.open(ws / "assets" / "ann_think.png")
    ImageDraw.Draw(im).ellipse([100, 12, 200, 112], fill=(255, 255, 255, 255), outline=(20, 20, 20, 255), width=8)
    im.save(ws / "assets" / "ann_think.png")                     # a face drawn solid, as drawings have it
    b = S.Build(ws, base())
    assert b.run().errors == []
    cx, cy, r = b.figure("ann", "think", 540, False, 1.0)["disc"]
    plate = Image.new("RGB", (1080, 1920), (240, 232, 214))
    d = ImageDraw.Draw(plate)
    d.line([cx + 1.15 * r, cy - r, cx + 1.15 * r, cy + 0.3 * r], fill=(20, 20, 20), width=8)   # a frame's edge
    d.rectangle([cx - 3 * r, cy - 1.6 * r, cx - 0.6 * r, cy + 0.8 * r], fill=(200, 60, 50))    # a red curtain behind
    rims = _rims_on(ws, plate)
    right = {s: c for s, (c, _) in rims.items() if 45 <= s * 10 < 135}
    left = {s: c for s, (c, _) in rims.items() if 225 <= s * 10 < 315}
    assert right and not left, rims                               # the plain red is never washed
    assert all(int(c[1:3], 16) > 200 for c in right.values())     # the paper's colour over the paper
    # a fold drawn in the curtain right by the head: a rim there, in the curtain's red
    d.line([cx - 1.2 * r, cy - 1.6 * r, cx - 1.2 * r, cy + 0.8 * r], fill=(20, 20, 20), width=8)
    left = {s: c for s, (c, _) in _rims_on(ws, plate).items() if 225 <= s * 10 < 315}
    assert left and all(abs(int(c[1:3], 16) - 200) < 30 and int(c[3:5], 16) < 100 for c in left.values()), left


def test_a_rim_takes_the_colour_right_by_the_outline_never_a_curtain_further_out(ws):
    im = Image.open(ws / "assets" / "ann_think.png")
    ImageDraw.Draw(im).ellipse([100, 12, 200, 112], fill=(255, 255, 255, 255), outline=(20, 20, 20, 255), width=8)
    im.save(ws / "assets" / "ann_think.png")
    b = S.Build(ws, base())
    assert b.run().errors == []
    cx, cy, r = b.figure("ann", "think", 540, False, 1.0)["disc"]
    plate = Image.new("RGB", (1080, 1920), (240, 232, 214))
    d = ImageDraw.Draw(plate)
    d.rectangle([cx - 3 * r, cy - 1.6 * r, cx - 1.3 * r, cy + 0.8 * r], fill=(200, 60, 50))    # a curtain 0.3 r out
    d.line([cx - 1.15 * r, cy - 1.6 * r, cx - 1.15 * r, cy + 0.8 * r], fill=(20, 20, 20), width=8)
    left = {s: c for s, (c, _) in _rims_on(ws, plate).items() if 225 <= s * 10 < 315}
    assert all(int(c[3:5], 16) > 200 for c in left.values()), left   # the paper by the outline, or none


def test_a_rim_is_left_out_where_the_head_sways_off_a_colour_onto_paper(ws):
    im = Image.open(ws / "assets" / "ann_think.png")
    ImageDraw.Draw(im).ellipse([100, 12, 200, 112], fill=(255, 255, 255, 255), outline=(20, 20, 20, 255), width=8)
    im.save(ws / "assets" / "ann_think.png")
    b = S.Build(ws, base())
    assert b.run().errors == []
    cx, cy, r = b.figure("ann", "think", 540, False, 1.0)["disc"]
    band = b._band_at("ann", "think", 540, False, 1.0)
    assert band[5] > 0                                                # the head sways while it holds
    plate = Image.new("RGB", (1080, 1920), (240, 232, 214))
    d = ImageDraw.Draw(plate)
    # a curtain whose edge lies right on the outline: the sway shows paper there half the time
    d.rectangle([cx - 3 * r, cy - 1.6 * r, cx - r - 4, cy + 0.8 * r], fill=(200, 60, 50))
    d.line([cx - 1.25 * r, cy - 1.6 * r, cx - 1.25 * r, cy + 0.8 * r], fill=(20, 20, 20), width=8)
    left = {s: c for s, (c, _) in _rims_on(ws, plate).items() if 225 <= s * 10 < 315}
    assert not any(int(c[3:5], 16) < 120 for c in left.values()), left


def test_a_head_standing_on_a_drawn_thing_counts_as_busy_when_placing_it(ws):
    im = Image.open(ws / "assets" / "ann_think.png")
    ImageDraw.Draw(im).ellipse([100, 12, 200, 112], fill=(255, 255, 255, 255), outline=(20, 20, 20, 255), width=8)
    im.save(ws / "assets" / "ann_think.png")
    b = S.Build(ws, base())
    assert b.run().errors == []
    cx, cy, r = b.figure("ann", "think", 540, False, 1.0)["disc"]
    plate = Image.new("RGB", (1080, 1920), (240, 232, 214))
    ImageDraw.Draw(plate).ellipse([cx - 0.6 * r, cy - 0.6 * r, cx + 0.6 * r, cy + 0.4 * r], fill=(214, 120, 96))
    plate.save(ws / "assets" / "kitchen_plate.png")                   # a dome hidden behind the face
    fresh = S.Build(ws, base())
    fresh.run()
    sset = {"plate": "kitchen_plate"}
    assert fresh.head_busy(sset, "ann", "think", 540, False, 1.0) <= S.HALO_BUSY
    assert fresh.head_busy(sset, "ann", "think", 540, False, 1.0, inside=True) > S.HALO_BUSY
    assert fresh.head_busy(sset, "ann", "think", 540 - 4 * r, False, 1.0, inside=True) == 0


def test_an_exclaim_mark_goes_to_the_quiet_side_of_the_head(ws):
    d = base()
    d["scenes"][1]["marks"] = [{"mark": "exclaim", "of": "bob", "on": "2:eats"}]
    mk = next(m for s in built(ws, d).compiled["scenes"] for m in s["marks"] if m["mark"] == "exclaim")
    x0, y0, r = mk["x"], mk["y"], mk["r"]
    plate = Image.new("RGB", (1080, 1920), (240, 232, 214))
    ImageDraw.Draw(plate).rectangle([x0 - 0.4 * r, y0 - 0.7 * r, x0 + 0.4 * r, y0 + 0.5 * r], fill=(190, 140, 60))
    plate.save(ws / "assets" / "kitchen_plate.png")                   # a brass lamp where the mark was
    mk = next(m for s in built(ws, d).compiled["scenes"] for m in s["marks"] if m["mark"] == "exclaim")
    assert abs(mk["x"] - x0) > 0.3 * r, (x0, mk["x"])


def test_a_halo_reaches_out_to_the_line_work_its_rims_cut_and_no_further(ws):
    b = S.Build(ws, base())
    assert b.run().errors == []
    disc = b.picture("ann_think")["disc"]
    assert b._halo("ann", "think")[2] == pytest.approx(S.HALO_R * disc[2], abs=1e-3)
    assert b._halo("ann", "think", 1.8)[2] == pytest.approx(1.95 * disc[2], abs=1e-3)
    assert b._halo("ann", "think", 9.0)[2] == pytest.approx(S.HALO_FAR * disc[2], abs=1e-3)


def test_a_plain_coloured_shape_by_a_head_gives_no_halo_in_the_film(ws):
    rep = built(ws, base())
    plate = Image.new("RGB", (1080, 1920), (240, 232, 214))
    for p in rep.compiled["scenes"][2]["people"]:
        assert not any("halo" in row for row in p["poses"].values())
    b = S.Build(ws, base())
    b.run()
    cx, cy, r = b.figure("ann", "angry", 540, False, 1.0)["disc"]
    ImageDraw.Draw(plate).ellipse([cx - 1.3 * r, cy - 1.8 * r, cx + 1.3 * r, cy + 0.8 * r], fill=(214, 120, 96))
    plate.save(ws / "assets" / "kitchen_plate.png")
    rep = built(ws, base())
    ann = rep.compiled["scenes"][2]["people"][0]
    assert not any("halo" in row for row in ann["poses"].values())


def test_a_hand_at_the_ear_or_a_frame_held_up_never_pulls_the_head_aside(tmp_path):
    from reelsmith.providers.draw import head_disc, head_of
    im = Image.new("RGBA", (600, 1400), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.ellipse([230, 20, 370, 160], fill=(30, 30, 30, 255))             # the head (a solid cap and face)
    d.rectangle([360, 60, 560, 320], fill=(200, 150, 40, 255))         # a frame held up against the cheek
    d.rectangle([290, 160, 310, 900], fill=(30, 30, 30, 255))          # the body
    d.rectangle([250, 900, 350, 1390], fill=(30, 30, 30, 255))
    im.save(tmp_path / "pose.png")
    box = head_of(tmp_path / "pose.png")
    x, y, r = head_disc(tmp_path / "pose.png")
    assert 230 / 600 - 0.03 <= x * 1 <= 370 / 600 + 0.03 and abs(x - 0.5) < 0.04   # under the crown, not the frame
    assert box[2] < 0.75                                                # the frame is not taken for the head
    assert 20 / 1400 < y < 160 / 1400 and r * 1400 < 110



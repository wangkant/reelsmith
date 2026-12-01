"""What the tool does by itself so a picture plan plays like a good film: marks and number cards on cue words, two
people framed close together, a small person not held long, a held shot that pushes in, and empty hands measured."""
from types import SimpleNamespace

from test_direct import stage  # noqa: F401 - the fixture
from test_picplan import direct, plan

from reelsmith import cues as C
from reelsmith import picplan as P
from reelsmith import story as S
from reelsmith import storyboard as B


# ------------------------------------------------------------------ the cue table
def test_a_determined_beat_is_a_resolve_never_a_shock():
    for text in ("米开朗基罗偏偏要了它，搭起架子动了手。", "他这块偏要雕成攥着弹弓的那一下。", "他认定这画该回意大利。",
                 "She insists on carving it."):
        c = C.find(text)
        assert c.kind == "determination" and C.own(c.kind) == "mark:resolve", text
    assert C.find("偏偏那天下了雨。").kind == "a surprise"
    assert "resolve" in S.MARKS and "shock" not in C.FITS["determination"]


def test_numbers_and_spans_become_cards_and_only_marks_and_cards_are_the_tools_own():
    assert [C.find(t).word for t in ("一搁就是二十多年。", "围着这块石头，一凿就是好几年。", "藏在屋里两年多。",
                                     "五百多年前，佛罗伦萨有个雕刻家。")] == ["二十多年", "好几年", "两年多", "五百多年"]
    assert C.card_text("二十多年") == "二十多年" and C.card_text("一千二百三十四万元") is None
    assert C.own("a thought") is None and C.own("a refusal") is None      # only the screenplay can fill them
    assert C.own("a rumour") is None and C.own("a number") == "card"       # a rumour states no doubt


# ------------------------------------------------------------------ marks and cards the tool adds
def _pic(n, k, on, t0, t1, who="ann", mark=None, card=None, other=None, bubble=None):
    p = P.Pic(n, k, on, t0, who, "does something with both hands", None, other, "nods" if other else None, None,
              False, "shop", mark, card, bubble, None)
    p.t1 = t1
    return p


def _stager(pics, texts, cast=None):
    voice = [S.Line(i, t, 3.0 * (i - 1), 3.0 * i - 0.2) for i, t in enumerate(texts, 1)]
    d = SimpleNamespace(script=SimpleNamespace(cast=cast or {"ann": SimpleNamespace(group=0)}), pics=pics,
                        voice=voice)
    return P.Stager(d)


def test_the_tool_adds_a_mark_of_the_cue_s_kind_on_its_word_and_a_card_for_a_number():
    texts = ["她开了一家小店。", "她偏偏要了那块石头。", "一搁就是二十多年。", "原来钥匙在门口。"]
    pics = [_pic(1, 1, None, 0.0, 2.8), _pic(2, 1, None, 3.0, 5.8), _pic(3, 1, None, 6.0, 8.8),
            _pic(4, 1, None, 9.0, 11.8)]
    st = _stager(pics, texts)
    st._devices()
    assert pics[0].auto is None                                     # no cue, and the first second takes none
    assert pics[1].auto[:2] == ("mark", "resolve")                 # a determined beat, not a shock
    assert pics[2].auto[:2] == ("card", "二十多年")
    assert pics[3].auto[:2] == ("mark", "shock")
    assert 0 < pics[1].auto[2] < 3.0                               # on its word, a little into the picture


def test_one_device_a_picture_none_on_a_group_and_a_screenplay_shock_on_a_resolve_is_staged_as_one():
    texts = ["她开了一家小店。", "她偏偏要了那块石头。", "大家居然都来了。"]
    pics = [_pic(1, 1, None, 0.0, 2.8), _pic(2, 1, None, 3.0, 5.8, mark="shock"),
            _pic(3, 1, None, 6.0, 8.8, who="crowd")]
    st = _stager(pics, texts, {"ann": SimpleNamespace(group=0), "crowd": SimpleNamespace(group=3)})
    st._devices()
    assert pics[1].auto is None and st.swap == {id(pics[1]): "resolve"}
    assert pics[2].auto is None


def test_devices_stop_at_the_good_film_s_rate():
    texts = ["没想到！"] * 10
    pics = [_pic(n, 1, None, 3.0 * (n - 1), 3.0 * n - 0.2) for n in range(1, 11)]
    st = _stager(pics, texts)
    st._devices()
    added = [p for p in pics if p.auto]
    assert len(added) == round(P.DEVICE_RATE * 29.8) and pics[0].auto is None


# ------------------------------------------------------------------ the storyboard
def _line(n, *pics, **extra):
    return {"n": n, "pictures": list(pics), **extra}


def _spoken(texts):
    return [S.Line(i, t, 4.0 * (i - 1), 4.0 * i - 0.2) for i, t in enumerate(texts, 1)]


def test_the_inner_life_ask_prescribes_a_resolve_for_a_determined_line():
    data = {"cast": {"ann": {"name": "Ann", "lead": True, "who": "a baker"}},
            "lines": [_line(n, {"where": "shop", "who": "ann", "does": f"does task {n}"}) for n in range(1, 5)]}
    said = _spoken(["她开了一家小店。", "她偏偏要了那块石头。", "她擦着石头。", "她笑了。"])
    assert not [f for f in B.measure(data, said).faults if f.kind == "inner"]     # the director adds it itself
    data["lines"][1]["pictures"][0].update({"with": {"who": "bob", "does": "grips her arm"}, "touch": True})
    data["cast"]["bob"] = {"name": "Bob", "who": "a landlord"}
    inner = [f for f in B.measure(data, said).faults if f.kind == "inner"]
    assert inner and '"mark": "resolve"' in inner[0].text and '"shock"' not in inner[0].text


def test_empty_hands_are_measured_and_named_with_things_already_declared():
    things = {"mallet": {"what": "a wooden mallet"}, "block": {"what": "a huge marble block", "w": 0.5,
                                                               "at": "floor"}}
    cast = {"ann": {"name": "Ann", "lead": True, "who": "a sculptor"}}
    lines = [_line(n, {"where": "yard", "who": "ann", "does": f"does task {n}"},
                   {"on": "b", "who": "ann", "does": f"does another task {n}"}) for n in range(1, 10)]
    for n in (1, 2, 3):
        lines[n - 1]["pictures"][0].update(holds="mallet", does=f"swings the mallet {n}")
    m = B.measure({"cast": cast, "things": things, "lines": lines}, _spoken(["a b"] * 9))
    hands = [f for f in m.faults if f.kind == "hands"]
    assert round(m.empty_hands, 2) == round(15 / 18, 2) and 1 <= len(hands) <= B.EMPTY_NAMES
    assert all('"holds": "mallet"' in f.text and "block" not in f.text.split("after:")[1] for f in hands)
    # three quarters of them holding something is a good film's share: nothing named
    for ln in lines[3:8]:
        ln["pictures"][0].update(holds="mallet")
        ln["pictures"][1].update(holds="mallet")
    m = B.measure({"cast": cast, "things": things, "lines": lines}, _spoken(["a b"] * 9))
    assert m.empty_hands <= B.EMPTY_MAX and not [f for f in m.faults if f.kind == "hands"]


def test_a_bubble_or_stamp_only_the_screenplay_can_fill_is_offered_not_asked():
    data = {"cast": {"ann": {"name": "Ann", "lead": True, "who": "a baker"}},
            "lines": [_line(n, {"where": "shop", "who": "ann", "does": f"does task {n}", "mark": "sweat"})
                      for n in range(1, 4)]}
    m = B.measure(data, _spoken(["她开了一家小店。", "听说城里来了个怪人。", "她笑了。"]))
    assert not [f for f in m.faults if f.kind in ("inner", "hands")] and len(m.suggest) == 1 and '"bubble"' in m.suggest[0] and "听说" in m.suggest[0]


# ------------------------------------------------------------------ staging
def test_two_heads_framed_together_fill_the_safe_width_and_stay_inside_it(stage):  # noqa: F811
    d = direct(stage, plan())
    b = S.Build(stage, d.story)
    b.run()
    heads = [(250.0, 500.0, 400.0, 680.0), (600.0, 500.0, 750.0, 680.0)]
    x, y, z = b._frame_heads(heads, "mid", 3.0)
    cut = {"x": x, "y": y, "z": z}
    safe = b.profile.safe
    xs = [b._screen(cut, h[0], h[1])[0] for h in heads] + [b._screen(cut, h[2], h[3])[0] for h in heads]
    assert safe.x - 1 <= min(xs) and max(xs) <= safe.x + safe.w + 1
    assert z > safe.w / (500 + 2 * 0.35 * 180)                     # closer than with a lone head's margin
    # their feet stand on the captions band's top, never just under or behind it, the heads still in the safe area
    cap = b.profile.captions
    feet = b._screen(cut, 0, b.floor)[1]
    assert not (cap.y < feet < cap.y + cap.h + S.FEET_UNDER * b.H)
    assert min(b._screen(cut, h[0], h[1])[1] for h in heads) >= safe.y - 1


def test_a_held_shot_pushes_in_with_every_head_kept_in_the_safe_area(stage):  # noqa: F811
    d = direct(stage, plan())
    assert d.errors == [] and d.story["look"] == {"drift": True}
    b = S.Build(stage, d.story)
    rep = b.run()
    moved = [(out, c) for out in b.scenes for c in out["shots"] if c.get("move")]
    assert moved and not rep.errors
    safe = b.profile.safe
    for out, c in moved:
        assert c["move"]["t1"] - c["t"] >= S.HOLD_MOVE_S - 1e-6 and c["move"]["z"] <= c["z"] * max(S.PUSH) + 1e-3
        for p in out["people"]:
            if p["on"] <= c["t"] and p["off"] is None:
                hb = b.fig_at(p, c["t"])["headbox"]
                (a, top), (e, _) = b._screen(c["move"], hb[0], hb[1]), b._screen(c["move"], hb[2], hb[3])
                assert safe.x - 1 <= a and e <= safe.x + safe.w + 1 and top >= safe.y - 1
    shots = [s for sc in rep.compiled["scenes"] for s in sc["shots"]]
    # the push ends on a time the timeline resolves to a frame, as every other "*_at" key
    assert any("to" in s and str(s["until_at"]).startswith("line:") for s in shots)
    assert not any("until" in s for s in shots)
    # without drift in the look a shot holds still, as a hand-made story's does
    story = {**d.story, "look": {}}
    b2 = S.Build(stage, story)
    b2.run()
    assert not any(c.get("move") for out in b2.scenes for c in out["shots"])


def test_people_held_small_past_the_limit_get_a_cut_in_but_a_group_or_a_bubble_stays_wide():
    st = _stager([], [])
    run = [_pic(1, 1, None, 0.0, 4.0)]
    st.scene_runs = {"l1": run, "l2": [_pic(2, 1, None, 4.0, 8.0, who="crowd")],
                     "l3": [_pic(3, 1, None, 8.0, 12.0, bubble="a loaf of gold")]}
    st.sc.cast["crowd"] = SimpleNamespace(group=3)
    rows = [{"t": 0.0, "end": 4.0, "scene": "l1", "person": 0.34, "kind": "wide"},
            {"t": 4.0, "end": 8.0, "scene": "l2", "person": 0.3, "kind": "wide"},
            {"t": 8.0, "end": 12.0, "scene": "l3", "person": 0.3, "kind": "wide"}]
    bld = SimpleNamespace(frame_use=lambda: rows)
    assert st.cuts_in(bld) and st.cut_in == {"l1": [P.WIDE_HOLD_S]}
    assert not st.cuts_in(bld)                                      # asked again: nothing new, no loop

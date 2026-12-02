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


def test_one_device_a_picture_a_group_marked_by_its_heads_none_on_a_drawing_of_two_and_a_shock_on_a_resolve():
    texts = ["她开了一家小店。", "她偏偏要了那块石头。", "大家居然都来了。", "竟然他们抱在一起。"]
    pics = [_pic(1, 1, None, 0.0, 2.8), _pic(2, 1, None, 3.0, 5.8, mark="shock"),
            _pic(3, 1, None, 6.0, 8.8, who="crowd"), _pic(4, 1, None, 9.0, 11.8, other="bob")]
    pics[3].figure = "pair1"
    st = _stager(pics, texts, {"ann": SimpleNamespace(group=0), "crowd": SimpleNamespace(group=3),
                               "bob": SimpleNamespace(group=0)})
    st._devices()
    assert pics[1].auto is None and st.swap == {id(pics[1]): "resolve"}
    assert pics[2].auto[:2] == ("mark", "shock") and pics[3].auto is None


def test_devices_stop_at_the_good_film_s_rate(monkeypatch):
    texts = ["没想到！", "她累坏了。", "真了不起。"] * 3 + ["没想到！"]
    pics = [_pic(n, 1, None, 3.0 * (n - 1), 3.0 * n - 0.2) for n in range(1, 11)]
    monkeypatch.setattr(P, "MARK_SHARE", 1.0)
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


def _marked(stage, mark, widen=None, monkeypatch=None):  # noqa: F811
    """The first scene of the plan with one mark of its first person, built; with `widen` every head box of the
    film is that wide (a group, a thing held up by the face)."""
    d = direct(stage, plan())
    sc = d.story["scenes"][0]
    who = next(iter(sc["people"]))
    sc["marks"] = [{"mark": mark, "of": who, "on": sc["start"]}]
    if widen:
        real = S.Build.fig_at

        def fig_at(self, p, t):
            f = dict(real(self, p, t))
            hb, c = f["headbox"], f["x"]
            f["headbox"] = (c - widen * f["h"] / 2, hb[1], c + widen * f["h"] / 2, hb[3])
            return f
        monkeypatch.setattr(S.Build, "fig_at", fig_at)
    b = S.Build(stage, d.story)
    b.run()
    out = b.scenes[0]
    m = next(x for x in out["marks"] if x["mark"] == mark)
    p = next(q for q in out["people"] if q["key"] == who)
    return b, m, b.fig_at(p, m["t"])


def test_a_sweat_drop_stands_wholly_beside_the_head_never_over_the_face(stage):  # noqa: F811
    b, m, f = _marked(stage, "sweat")
    hb, c = f["headbox"], S.MARK_CLEAR * m["r"]
    assert m["x"] >= hb[2] + c - 1 or m["x"] <= hb[0] - c + 1


def test_a_question_over_a_row_of_heads_floats_above_them(stage, monkeypatch):  # noqa: F811
    b, m, f = _marked(stage, "question", widen=0.6, monkeypatch=monkeypatch)
    s = 1.1 * m["r"]
    assert m["y"] + 0.45 * s <= f["headbox"][1] + 1                 # its dot clear of the caps


def test_strain_is_effort_not_a_thing_achieved():
    assert C.find("他就在这上头一点点凿出了大卫。", P.OWN_KINDS) is None
    assert C.find("他凿了一下。", P.OWN_KINDS) is None
    assert C.find("一凿就是好些日子。", ("strain",)).word == "一凿就是"


def test_a_thing_s_picture_in_a_thought_bubble_keeps_its_cloud_on_the_canvas():
    side, up, down = S.frame_reach(200.0, 300.0)
    assert side > 0.4 * 200 and up > 0.3 * 300 and down > up        # the cloud and its trail reach past the box
    b = S.Build.__new__(S.Build)
    b.W, b.H = 1080, 1920
    it = {"x": 1000.0, "y": 900.0, "w": 200.0, "h": 300.0}
    b._fit_frame(it)
    side, up, down = S.frame_reach(it["w"], it["h"])
    assert it["w"] < 200 and (it["x"] + it["w"] / 2 + side <= b.W or it["w"] <= S.FRAME_MIN * 200 + 1e-6)
    it = {"x": 540.0, "y": 900.0, "w": 200.0, "h": 300.0}
    b._fit_frame(it)
    assert it["w"] == 200.0                                         # room enough: left as it is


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


# ------------------------------------------------------------------ marks from the picture's own words, spread out
def test_a_picture_with_no_cue_takes_the_mark_its_own_does_gives_on_whoever_does_it():
    texts = ["她开了一家小店。", "她走进院子。", "他们站在门口。"]
    pics = [_pic(1, 1, None, 0.0, 2.8), _pic(2, 1, None, 3.0, 5.8), _pic(3, 1, None, 6.0, 8.8, other="bob")]
    pics[1].does = "wipes her brow with one sleeve, breathing hard"
    pics[2].odoes = "scratches his beard, frowning"
    st = _stager(pics, texts, {"ann": _person("Ann"), "bob": _person("Bob")})
    st._devices()
    assert pics[1].auto[:2] == ("mark", "sweat") and pics[1].auto[3] == "ann"
    assert pics[2].auto[:2] == ("mark", "question") and pics[2].auto[3] == "bob"
    assert C.in_does("claps a hand over her mouth") is None        # a clap is a cheer only with its hands


def test_devices_are_spread_where_the_film_went_longest_without_one(monkeypatch):
    texts = ["没想到！"] * 10
    pics = [_pic(n, 1, None, 3.0 * (n - 1), 3.0 * n - 0.2) for n in range(1, 11)]
    monkeypatch.setattr(P, "DEVICE_RATE", 3 / 29.8)
    monkeypatch.setattr(P, "MARK_SHARE", 1.0)
    st = _stager(pics, texts)
    st._devices()
    at = sorted(p.t0 + p.auto[2] for p in pics if p.auto)
    assert len(at) == 3 and min(b - a for a, b in zip(at, at[1:])) >= P.SPREAD_S - 1e-6


def test_the_same_mark_never_comes_twice_within_three_seconds(monkeypatch):
    texts = ["她累得直喘，又累又怕。", "她终于成功了。"]
    pics = [_pic(1, 1, None, 0.0, 2.0, mark="sweat"), _pic(1, 2, "又累", 2.0, 4.0), _pic(2, 1, None, 8.0, 10.8)]
    monkeypatch.setattr(P, "DEVICE_RATE", 1.0)
    st = _stager(pics, texts)
    st._span = lambda p, nxt: (texts[p.n - 1][4:] if p.k == 2 else texts[p.n - 1], 4 if p.k == 2 else 0)
    st._devices()
    assert pics[1].auto is None and pics[2].auto[:2] == ("mark", "sparkles")
    pics[1].t0, pics[1].t1 = 3.5, 5.5                               # 1.5 s after the first sweat is gone: still not
    st._devices()
    assert pics[1].auto is None
    pics[1].t0, pics[1].t1 = 5.0, 7.0                               # 3 s after it: taken
    st._devices()
    assert pics[1].auto[:2] == ("mark", "sweat")


def test_a_screenplay_shock_staged_as_a_resolve_counts_as_a_resolve(monkeypatch):
    texts = ["他偏偏要了它，动了手。", "他咬牙接着干。"]
    pics = [_pic(1, 1, None, 0.0, 3.0, mark="shock"), _pic(2, 1, None, 4.0, 6.0)]
    monkeypatch.setattr(P, "DEVICE_RATE", 1.0)
    st = _stager(pics, texts)
    st._devices()
    assert st.swap == {id(pics[0]): "resolve"} and pics[1].auto is None    # 1 s after a resolve: no second one
    pics[1].t0, pics[1].t1 = 6.5, 8.5
    st._devices()
    assert pics[1].auto[:2] == ("mark", "resolve")


def _person(name, aka=(), role=""):
    return SimpleNamespace(name=name, aka=list(aka), role=role, group=0)


def test_a_start_in_a_picture_of_two_lands_on_whoever_the_cue_belongs_to():
    cast = {"mike": _person("米开朗基罗", ["雕刻家"]), "bob": _person("波提切利", role="画家")}
    texts = ["本来要放上教堂，最后定在了门口。", "米开朗基罗竟然笑了。"]
    st = _stager([], texts, cast)
    p = _pic(1, 1, None, 0.0, 2.8, who="mike", other="bob")
    p.does = "points up high, then sweeps his arm down low"
    # nobody named before the word and nothing done to the other: the acting person is surprised
    assert st.feels(p, "shock", "本来") == "mike"
    p.does = "grabs bob by the collar"
    assert st.feels(p, "shock", "本来") == "bob"                    # acted on: the other starts
    assert st.feels(p, "shock", "波提切利竟然") == "bob"            # named before the word: that one
    assert st.feels(p, "resolve", "本来") == "mike"


# ------------------------------------------------------------------ tall things and pairs
def test_a_tall_thing_shown_whole_holds_wide_briefly_then_cuts_in_even_in_a_short_picture():
    st = _stager([], [])
    st.scene_runs = {"l1": [_pic(1, 1, None, 0.0, 2.0)], "l2": [_pic(2, 1, None, 2.0, 4.0)]}
    rows = [{"t": 0.0, "end": 2.0, "scene": "l1", "person": 0.34, "kind": "wide"}]
    st._whole = lambda q: q.n == 1
    assert st.cuts_in(SimpleNamespace(frame_use=lambda: rows)) and st.cut_in == {"l1": [P.WIDE_BRIEF_S]}
    st._whole, st.cut_in = (lambda q: False), {}
    assert not st.cuts_in(SimpleNamespace(frame_use=lambda: rows))   # 2 s of small people alone: no cut


def test_a_tall_thing_introduced_or_named_by_its_line_is_not_cut_in_on_briefly():
    st = _stager([], ["一块石头。", "他终于雕成了大卫。", "城里请了画家。"])
    pics = [_pic(n, 1, None, 3.0 * (n - 1), 3.0 * (n - 1) + 2.0) for n in (1, 2, 3)]
    for p in pics:
        p.by = "statue"
    st.d.pics = pics
    st.d.lines = [SimpleNamespace(n=v.i, text=v.text) for v in st.d.voice]
    st.sc.things = {"statue": SimpleNamespace(aka=["大卫"])}
    st.scene_runs = {f"l{p.n}": [p] for p in pics}
    st._whole = lambda q: True
    rows = [{"t": p.t0, "end": p.t1, "scene": f"l{p.n}", "person": 0.34, "kind": "wide"} for p in pics]
    assert st.cuts_in(SimpleNamespace(frame_use=lambda: rows))
    # its first picture and the line that names it hold whole; the subject seen again cuts in briefly
    assert st.cut_in == {"l3": [6.0 + P.WIDE_BRIEF_S]}
    # a cut on a picture waits for the name; a name said after the picture would leave no cut
    named = st._named_at(pics[1])
    assert len(named) == 1 and 3.0 < named[0] < 5.8


def test_a_mid_shot_beside_a_thing_shown_whole_takes_in_the_thing_s_top():
    fig = {"left": -60.0, "right": 400.0, "headbox": (-40.0, 900.0, 40.0, 980.0), "x": 0.0, "top": 500.0}
    person = SimpleNamespace(beside={"leans": "statue"})
    fake = SimpleNamespace(story=SimpleNamespace(cast={"ann": person}), H=1920, fig_at=lambda p, t: fig,
                           _state=lambda p, t: {"pose": "leans"})
    z, y = 2.0, 1000.0
    half = 1920 / (2 * z)
    y2 = S.Build._thing_top(fake, {"cast": "ann"}, 0.0, fig["headbox"], y, z)
    assert y2 < y and y2 - half <= fig["top"]                       # the statue's head is in the frame
    fig["top"] = -400.0                                             # far too tall: the frame rises only so far
    y3 = S.Build._thing_top(fake, {"cast": "ann"}, 0.0, fig["headbox"], y, z)
    assert abs((fig["headbox"][3] - (y3 - half)) / (2 * half) - S.THING_TOP_HEAD) < 1e-6
    assert S.Build._thing_top(fake, {"cast": "ann", "crop": True}, 0.0, fig["headbox"], y, z) == y


def test_a_mid_shot_of_someone_beside_a_tall_thing_takes_in_its_nearest_part():
    fig = {"left": -60.0, "right": 400.0, "headbox": (-40.0, 300.0, 40.0, 380.0), "x": 0.0}
    person = SimpleNamespace(beside={"leans": "block"})
    fake = SimpleNamespace(story=SimpleNamespace(cast={"ann": person}), W=1080, fig_at=lambda p, t: fig,
                           _state=lambda p, t: {"pose": "leans"})
    z = 2.0
    x = S.Build._toward_thing(fake, {"cast": "ann"}, 0.0, fig["headbox"], 0.0, z)
    half = 1080 / (2 * z)
    assert x > 0 and fig["headbox"][0] >= x - half and x - half > -half     # moved toward the block, head kept in
    fake._state = lambda p, t: {"pose": "waves"}
    assert S.Build._toward_thing(fake, {"cast": "ann"}, 0.0, fig["headbox"], 0.0, z) == 0.0


def _figs(table):
    def figure(cid, pose, x, flip, size):
        f = table[cid]
        k = -1 if flip else 1
        rows = [(r0 * size, r1 * size, min(k * x0, k * x1) * size, max(k * x0, k * x1) * size)
                for r0, r1, x0, x1 in f["rows"]]
        hb = f["headbox"]
        box = (min(k * hb[0], k * hb[2]) * size, hb[1] * size, max(k * hb[0], k * hb[2]) * size, hb[3] * size)
        return {"rows": rows, "headbox": box, "left": min(r[2] for r in rows), "right": max(r[3] for r in rows),
                "h": 500 * size, "w": 100 * size}
    return SimpleNamespace(figure=figure, floor=500.0, fig_h=500.0)


def _paired(heads):
    """A stager whose lead a is seen with b and then alone, b seen with a and then alone."""
    body = [(150.0, 500.0, -50.0, 50.0)]
    pics = [_pic(1, 1, None, 0.0, 2.0, who="a", other="b"), _pic(2, 1, None, 2.0, 4.0, who="b"),
            _pic(3, 1, None, 4.0, 6.0, who="a")]
    for p in pics:
        p.pose, p.opose = "x", "y" if p.other else None
    st = _stager(pics, [], {"a": SimpleNamespace(group=0, lead=True), "b": SimpleNamespace(group=0, lead=False)})
    st.d.b = _figs({k: {"rows": body, "headbox": hb} for k, hb in heads.items()})
    return st


def test_two_people_of_one_picture_are_matched_in_size_when_drawn_far_apart():
    st = _paired({"a": (-30.0, 50.0, 30.0, 150.0), "b": (-45.0, 0.0, 45.0, 145.0)})
    ks = st._match_pair("l1", {"a": ["x"], "b": ["y"]}, 1.0)
    assert ks["a"] == 1.0 and 0.75 < ks["b"] < 0.85                  # the big-headed one stands smaller
    st = _paired({"a": (-30.0, 50.0, 30.0, 150.0), "b": (-32.0, 45.0, 32.0, 150.0)})
    assert st._match_pair("l2", {"a": ["x"], "b": ["y"]}, 1.0) == {"a": 1.0, "b": 1.0}


def test_a_person_matched_to_the_lead_keeps_that_size_in_every_scene_of_the_film():
    st = _paired({"a": (-30.0, 50.0, 30.0, 150.0), "b": (-45.0, 0.0, 45.0, 145.0)})
    k = st.people_k()
    assert set(k) == {"b"} and k["b"] == st._match_pair("l1", {"a": ["x"], "b": ["y"]}, 1.0)["b"]
    st.pair_k = {}
    # one factor for the person, not one a scene: the lead never changes, and b alone stands as b beside a
    assert st._match_pair("l9", {"b": ["y"], "a": ["x"]}, 1.0) == {"b": k["b"], "a": 1.0}
    small = _paired({"a": (-45.0, 0.0, 45.0, 145.0), "b": (-30.0, 50.0, 30.0, 150.0)}).people_k()
    assert 1.0 < small["b"] <= P.PAIR_GROW                         # drawn smaller than the lead: grows, a little


def test_two_with_a_thing_held_out_between_them_stand_by_their_faces_not_their_arm_span():
    rows = [(0.0, 500.0, -50.0, 50.0), (100.0, 130.0, -50.0, 220.0)]       # an arm held out at head height
    st = _stager([], [])
    st.d.b = _figs({"a": {"rows": rows, "headbox": (-40.0, 40.0, 40.0, 140.0)},
                    "b": {"rows": rows, "headbox": (-40.0, 40.0, 40.0, 140.0)}})
    st.d.W = 1080
    heads = st._need("a", ["x"], "b", ["y"], 1.0, heads=True)
    faces = st._need("a", ["x"], "b", ["y"], 1.0, faces=True)
    assert faces < heads and faces >= 220 + 40                      # a hand may cross, never onto a face


def test_a_bubble_of_a_thing_s_id_shows_its_own_picture_in_a_drawn_bubble(stage):  # noqa: F811
    script = plan()
    script["lines"][4]["pictures"][0]["bubble"] = "key"
    d = direct(stage, script)
    assert d.errors == []
    props = {k: v for k, v in d.story["props"].items() if k.startswith("bubble_")}
    assert list(props.values()) == [{"w": P.FRAMED_W, "asset": "key", "what": "a big iron key", "frame": "bubble"}]
    b = S.Build(stage, d.story)
    rep = b.run()
    items = [it for sc in rep.compiled["scenes"] for it in sc["items"] if it["prop"].startswith("bubble_")]
    assert items and all(it.get("frame") == "bubble" for it in items)
    # the trail points at the thinker's head, not their waist
    waist = b.floor - b.stage["levels"]["waist"] * b.H
    assert all(it["y"] + S.frame_reach(it["w"], it["h"])[2] < waist - 0.1 * b.H for it in items)
    assert all(it["aim"][1] < waist and abs(it["aim"][0] - it["x"]) > 0.1 * b.W for it in items)


def test_a_bubble_of_a_person_of_the_cast_shows_them_without_a_new_drawing_when_one_is_made(stage):  # noqa: F811
    script = plan()
    script["lines"][4]["pictures"][0]["bubble"] = "bob"
    d = direct(stage, script)
    assert d.errors == []
    prop = next(v for k, v in d.story["props"].items() if k.startswith("bubble_"))
    assert (prop.get("frame") == "bubble" and prop["asset"].startswith("bob_")) or prop.get("bubble") is True
    assert "landlord" in prop["what"]
    pics, _ = B.pictures(script)
    assert next(p for p in pics if p.get("bubble") == "bob").inner        # a person's id says what it shows


def test_no_one_mark_kind_goes_over_its_share_and_the_least_used_kind_comes_first(monkeypatch):
    # every line strains; some also doubt: past the cap a picture falls to its next cue or stays bare
    texts = ["她累坏了，怎么办？", "她累得直喘。", "她累坏了，怎么办？", "她累得直喘。", "她累坏了，怎么办？",
             "她累得直喘。", "她累坏了，怎么办？", "她累得直喘。", "她累坏了，怎么办？", "她累得直喘。"]
    pics = [_pic(n, 1, None, 3.0 * (n - 1), 3.0 * n - 0.2) for n in range(1, 11)]
    pics[0].mark = "sweat"                                          # the screenplay's own mark counts, and stays
    monkeypatch.setattr(P, "DEVICE_RATE", 0.4)
    st = _stager(pics, texts)
    st._devices()
    kinds = [p.auto[1] for p in pics if p.auto]
    total = len(kinds) + 1
    cap = max(2, int(P.MARK_SHARE * round(P.DEVICE_RATE * 29.8)))
    assert kinds.count("sweat") + 1 <= cap and "question" in kinds and pics[0].mark == "sweat"
    assert total < round(P.DEVICE_RATE * 29.8) + 1                  # lines with only a strain left stay bare
    assert all(p.auto is None for p in pics if p.n % 2 == 0 and p.auto and p.auto[1] != "sweat")


def test_a_thinker_is_never_their_own_bubble_and_a_group_is_no_bubble(stage):  # noqa: F811
    script = plan()
    who = script["lines"][4]["pictures"][0]["who"]
    script["lines"][4]["pictures"][0]["bubble"] = who
    assert any("is the thinker" in e for e in direct(stage, script).errors)
    groups = [c for c, v in script["cast"].items() if v.get("group")]
    if groups:
        script["lines"][4]["pictures"][0]["bubble"] = groups[0]
        assert any("is a group" in e for e in direct(stage, script).errors)
    pic = B.Pic(1, 1, {"bubble": who}, who, None, "shop", 0.0)
    assert not B._company(pic, {who: [], "bob": ["Bob"]})


def test_a_thought_bubble_s_cloud_stays_inside_the_safe_width(stage):  # noqa: F811
    script = plan()
    script["lines"][4]["pictures"][0]["bubble"] = "key"
    b = S.Build(stage, direct(stage, script).story)
    rep = b.run()
    safe = b.profile.safe
    items = [it for sc in rep.compiled["scenes"] for it in sc["items"] if it["prop"].startswith("bubble_")]
    assert items
    for it in items:
        side = S.frame_reach(it["w"], it["h"])[0]
        assert safe.x - 1 <= it["x"] - it["w"] / 2 - side and it["x"] + it["w"] / 2 + side <= safe.x + safe.w + 1


def test_every_mark_by_a_head_keeps_clear_of_it_in_every_framing(stage):  # noqa: F811
    for kind in ("gloom", "question", "idea", "sparkles", "resolve", "dizzy", "hearts", "sweat", "anger"):
        b, m, f = _marked(stage, kind)
        (l, t, r, bt), rise = S.MARK_BODY[kind]
        hb = f["headbox"]
        box = (m["x"] + l * m["r"], m["y"] + t * m["r"] - rise, m["x"] + r * m["r"], m["y"] + bt * m["r"])
        assert box[2] <= hb[0] + 1 or box[0] >= hb[2] - 1 or box[3] <= hb[1] + 1, (kind, box, hb)
        if kind == "gloom" and box[0] < hb[2] and box[2] > hb[0]:
            # over the head its rain stops above it
            assert m["y"] - 0.28 * m["r"] + m["reach"] <= hb[1] + 1


def test_a_mark_with_no_room_clear_of_the_head_is_left_out_with_a_warning(stage, monkeypatch):  # noqa: F811
    # a head as wide as the frame leaves no room beside it, and none over it once the frame is cut at its top
    monkeypatch.setattr(S, "MARK_SHRINK", (1.0,))
    real = S.Build._screen
    monkeypatch.setattr(S.Build, "_screen", lambda self, c, x, y: (real(self, c, x, y)[0], -1.0))
    d = direct(stage, plan())
    sc = d.story["scenes"][0]
    who = next(iter(sc["people"]))
    sc["marks"] = [{"mark": "idea", "of": who, "on": sc["start"]}]
    b = S.Build(stage, d.story)
    b.run()
    assert not [x for x in b.scenes[0]["marks"] if x["mark"] == "idea"]
    assert any("idea mark" in w and "keeps it off the head" in w for w in b.rep.warnings)


def test_a_mark_caught_by_a_cut_in_its_last_moment_ends_at_that_cut():
    b = S.Build.__new__(S.Build)
    b.W, b.H = 1080.0, 1920.0
    b.rep = S.Report()
    seen = []
    b._mark_clear = lambda m, p, t1, cuts: seen.append((t1, [c["t"] for c in cuts])) or True
    p = {"key": "ann", "beats": [{"t": 0.0}, {"t": 2.9}]}
    cuts = [{"t": 0.0, "x": 540.0, "y": 960.0, "z": 1.0}, {"t": 2.95, "x": 540.0, "y": 960.0, "z": 2.0}]
    mark = {"mark": "resolve", "of": "ann", "t": 2.0, "until": 3.0, "x": 700.0, "fx": 540.0, "y": 600.0, "r": 60.0,
            "area": False}
    out = {"id": "s", "shots": cuts, "marks": [dict(mark)], "people": [p]}
    b._marks_seen(out)
    # the new pose at 2.9 s comes first: the mark ends there, so neither it nor the cut after it is weighed
    assert out["marks"][0]["until"] == 2.9 and seen == [(2.9, [0.0])]
    # well inside the mark, a cut is weighed as ever
    seen.clear()
    out = {"id": "s", "shots": [cuts[0], {**cuts[1], "t": 2.5}], "marks": [dict(mark)], "people": [{**p, "beats": []}]}
    b._marks_seen(out)
    assert out["marks"][0]["until"] == 3.0 and seen == [(3.0, [0.0, 2.5])]

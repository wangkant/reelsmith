"""The fourth round's repairs: a push that really moves, marks kept on screen, two people close but off each other's
faces, cue words that say what they mean, empty hands found and answered, and examples never copied as they stand."""
import json
from types import SimpleNamespace

from test_resolve import demo, raw, rclip, write  # noqa: F401 - the fixture

from reelsmith import cues as C
from reelsmith import picplan as P
from reelsmith import refine as F
from reelsmith import resolve as R
from reelsmith import story as S
from reelsmith import storyboard as B


def test_a_push_ends_on_a_frame_the_timeline_resolves(demo):  # noqa: F811
    data = raw(demo)
    data["tracks"].append({"id": "film", "kind": "visual", "clips": [
        {"id": "push", "type": "component", "name": "EvidenceCard", "start": "line:6", "end": "line:7",
         "props": {"shots": [{"at": "line:6", "x": 540, "y": 960, "z": 1.0, "to": {"x": 520, "y": 900, "z": 1.08},
                              "until_at": "line:6+1.0"}]}}]})
    write(demo, data)
    shot = rclip(R.resolve(demo), "push")["content"]["props"]["shots"][0]
    assert isinstance(shot["until_at"], int) and shot["until_at"] - shot["at"] == 30


def test_cue_words_that_only_look_like_cues_are_not_cues():
    for text in ("他第一次见到这块石头", "有一天他走进作坊", "哪怕再难他也要做", "经验慢慢积累起来", "恐怕没人敢接",
                 "它一点点变成了人形", "消息传得飞快", "一年后"):
        assert C.find(text, P.OWN_KINDS) is None, text
    for text, kind in (("他终于成功了！", "success"), ("结果大家都夸他", "success"),
                       ("He finally won, and everyone admired it!", "success"), ("竟然没人要！", "a surprise"),
                       ("结果石头裂了", "a surprise"), ("这块石头放了四十多年", "a number"), ("累得直不起腰", "strain")):
        assert C.find(text, P.OWN_KINDS).kind == kind, text


def _build(shots, marks, w=1080, h=1920):
    b = S.Build.__new__(S.Build)
    b.W, b.H = w, h
    b.rep = SimpleNamespace(errors=[], warnings=[])
    out = {"id": "l1", "shots": shots, "marks": marks}
    return b, out


def test_a_mark_a_close_shot_puts_off_screen_goes_to_the_head_s_other_side_or_is_left_out():
    mark = {"mark": "sweat", "t": 1.0, "until": 2.0, "x": 900.0, "y": 700.0, "area": False, "of": "ann", "fx": 800.0, "r": 100.0}
    close = [{"t": 0.0, "x": 640.0, "y": 760.0, "z": 2.0}]
    b, out = _build(close, [dict(mark)])
    b._marks_seen(out)
    assert out["marks"][0]["x"] == 700.0 and not b.rep.warnings       # 900 lands at 1060, past the edge: mirrored
    b, out = _build([{"t": 0.0, "x": 800.0, "y": 760.0, "z": 9.0}], [dict(mark)])
    b._marks_seen(out)
    assert out["marks"] == [] and "has no room on screen" in b.rep.warnings[0]
    b, out = _build([{"t": 0.0, "x": 540.0, "y": 960.0, "z": 1.0}], [dict(mark)])
    b._marks_seen(out)
    assert out["marks"][0]["x"] == 900.0                               # on screen wide: left where it is


def test_a_screenplay_shock_staged_as_a_resolve_goes_on_the_one_who_acts():
    texts = ["她开了一家小店。", "她偏偏要了那块石头。", "她偏偏要了，没想到石头裂了。", "没想到她偏偏要了。"]
    pics = []
    for n in range(1, 5):
        p = P.Pic(n, 1, None, 3.0 * (n - 1), "ann", "does something with both hands", None, "bob", "nods", None,
                  False, "shop", "shock" if n > 1 else None, None, None, None)
        p.t1 = 3.0 * n - 0.2
        pics.append(p)
    voice = [S.Line(i, t, 3.0 * (i - 1), 3.0 * i - 0.2) for i, t in enumerate(texts, 1)]
    d = SimpleNamespace(script=SimpleNamespace(cast={"ann": SimpleNamespace(group=0), "bob": SimpleNamespace(group=0)}),
                        pics=pics, voice=voice)
    st = P.Stager(d)
    st._devices()
    # a determined beat first is a resolve; a surprise said before it stays a shock
    assert st.swap.get(id(pics[1])) == "resolve" and st.swap.get(id(pics[2])) == "resolve"
    assert id(pics[3]) not in st.swap


def test_no_card_is_added_on_the_opening_screen_but_a_mark_may_be():
    texts = ["她守了二十多年，没想到它裂了。", "又过了二十多年。"]
    pics = []
    for n, (t0, t1) in enumerate(((0.0, 1.4), (1.4, 2.8), (3.0, 5.8)), 1):
        p = P.Pic(1 if n < 3 else 2, n if n < 3 else 1, "没想到" if n == 2 else None, t0, "ann",
                  "does something with both hands", None, None, None, None, False, "shop", None, None, None, None)
        p.t1 = t1
        pics.append(p)
    voice = [S.Line(1, texts[0], 0.0, 2.8), S.Line(2, texts[1], 3.0, 5.8)]
    st = P.Stager(SimpleNamespace(script=SimpleNamespace(cast={"ann": SimpleNamespace(group=0)}), pics=pics,
                                  voice=voice))
    st._devices()
    assert pics[1].auto[:2] == ("mark", "shock") and pics[2].auto[:2] == ("card", "二十多年")
    assert not any(p.auto and p.auto[0] == "card" and p.t0 + p.auto[2] < P.CARD_FROM_S for p in pics)


def test_empty_hands_find_a_thing_when_every_hand_is_empty_and_nobody_holds_it_elsewhere():
    things = {"painting": {"what": "a small portrait in a gold frame", "w": 0.2},
              "glass": {"what": "a pane of glass"}, "notice": {"what": "a notice", "at": "wall"}}
    cast = {"ann": {"name": "Ann", "lead": True, "who": "a workman"}}
    lines = [{"n": n, "pictures": [{"where": "yard", "who": "ann", "does": f"tucks the painting under one arm {n}"},
                                   {"on": "b", "who": "ann", "does": f"looks through a magnifying glass {n}"}]}
             for n in range(1, 10)]
    m = B.measure({"cast": cast, "things": things, "lines": lines},
                  [S.Line(i, "他走了 b", 4.0 * (i - 1), 4.0 * i - 0.2) for i in range(1, 10)])
    hands = [f for f in m.faults if f.kind == "hands"]
    assert m.empty_hands == 1.0 and hands and all('"holds": "painting"' in f.text for f in hands)
    assert not any('"holds": "glass"' in f.text for f in hands)     # "a magnifying glass" is not the pane


def test_a_named_empty_hands_line_whose_pictures_were_filled_is_answered(tmp_path):
    st = {"hands": {"2": [1]}}
    line = {"n": 2, "pictures": [{"who": "ann", "does": "x"}, {"who": "ann", "does": "y"}]}
    fault = B.Fault("hands", [2], "line 2 picture 2: ann's hands are empty.", "", [(2, 2)])
    assert F._still([fault], "2", ["hands"], st, line) == [fault]
    line["pictures"][0]["holds"] = "mallet"
    assert F._still([fault], "2", ["hands"], st, line) == []       # the next picture named counts against the film


def test_an_example_s_placeholder_copied_as_it_stands_is_refused():
    texts = ["他开了一家小店。", "他擦着石头。"]
    voice = [S.Line(i, t, 3.0 * (i - 1), 3.0 * i - 0.2) for i, t in enumerate(texts, 1)]
    pics = [P.Pic(1, 1, None, 0.0, "ann", "<what ann does with the glass: shows it>", None, None, None, None, False,
                  "shop", None, None, "<what ann pictures here, drawn small: a person or a thing>", None),
            P.Pic(2, 1, None, 3.0, "ann", "wipes the stone with a rag", None, None, None, None, False, "shop", None,
                  None, None, None)]
    for p, t1 in zip(pics, (2.8, 5.8)):
        p.t1 = t1
    errs = []
    d = SimpleNamespace(pics=pics, lines=voice, err=errs.append, script=SimpleNamespace(cast={}, things={}),
                        limits={})
    P._placeholders(d)
    assert sum("still holds the example's <...>" in e for e in errs) == 2, json.dumps(errs, ensure_ascii=False)


def test_two_facing_stand_close_but_a_raised_hand_never_crosses_the_other_s_face(monkeypatch):
    def fig(bld, cid, pose, flip, size):
        # a: body 0..100 wide, an arm up at head height reaching 260 right; b: a plain body
        rows = [(0, 100, -50, 50), (100, 400, -50, 50)]
        if cid == "a" and pose == "raise":
            rows.append((10, 90, 50, 260))
        if flip:
            rows = [(r0, r1, -x1, -x0) for r0, r1, x0, x1 in rows]
        return {"rows": rows, "headbox": (-30, 0, 30, 90)}
    monkeypatch.setattr(P, "_figure", fig)
    st = P.Stager.__new__(P.Stager)
    st.d = SimpleNamespace(b=SimpleNamespace(fig_h=400.0), W=1080)
    calm = st._need("a", ["stand"], "b", ["stand"], 1.0)
    up = st._need("a", ["raise"], "b", ["stand"], 1.0)
    assert up > calm and st._need("a", ["raise"], "b", ["stand"], 1.0, heads=True) >= 260 + 30
    # an arm down by the hips may pass the other's body: the head rows alone ask no more than the body
    monkeypatch.setattr(P, "_figure", lambda *a: {**fig(*a), "headbox": (-30, 0, 30, 9)})
    assert st._need("a", ["stand"], "b", ["stand"], 1.0, heads=True) <= calm

"""Shot sizes, name tags and places: people fill the frame as in a good film (mid shots at about 0.6 of the height,
close-ups on reactions, a wide shot only where a picture needs it), a tall thing shrinks only the picture that shows
it whole, every name tag stays up long enough to read, and a plate's wall is full of things beside the heads."""
import importlib
from types import SimpleNamespace

from PIL import Image, ImageDraw
from test_direct import stage  # noqa: F401 - the fixture
from test_measured import fig, fit_build
from test_picplan import direct, one_line, plan

from reelsmith import picplan as P
from reelsmith import story as S

D = importlib.import_module("reelsmith.providers.draw")


# ------------------------------------------------------------------ shot sizes
def _one(size: float) -> dict:
    return {"story": 1, "cast": {"ann": {"name": "Ann", "who": "a baker in her thirties", "poses": ["neutral"]}},
            "sets": {"shop": {}},
            "scenes": [{"start": "1", "set": "shop", "people": {"ann": {"at": "middle", "pose": "neutral",
                                                                        "size": size}},
                        "shots": [{"shot": "mid", "of": "ann", "on": "1+0.5"},
                                  {"shot": "close", "of": "ann", "on": "1+1.4"}]}]}


def test_a_mid_or_close_shot_of_people_standing_small_comes_as_close_as_of_anyone_else(stage):
    one_line(stage)
    shares = {}
    for size in (1.0, 0.7):
        b = S.Build(stage, _one(size))
        rep = b.run()
        assert rep.errors == [], rep.errors
        rows = {r["kind"]: r for r in b.frame_use()}
        shares[size] = (rows["mid"]["person"], rows["close"]["person"])
    # a person standing 0.7 the size is framed closer: on screen they fill the frame as much as a full-size one
    for size in (1.0, 0.7):
        mid, close = shares[size]
        assert abs(mid - S.SHOT_FILL["mid"]) < 0.06 and abs(close - S.SHOT_FILL["close"]) < 0.06, shares


def test_a_thing_that_may_run_off_the_top_no_longer_limits_the_size():
    b = fit_build()
    ann = {"cast": "ann", "beats": [{"t": 0.0, "pose": "by", "flip": False}]}
    # the block drawn with her runs past the top: smaller, unless the scene lets it run off (only the head counts)
    assert b.subject_fit(ann, fig(23.0, 300, 800, 450), 0.0) < 0.9
    assert b.subject_fit({**ann, "crop": True}, fig(23.0, 300, 800, 450), 0.0) == 1.0


def test_long_stretches_of_small_people_are_found():
    b = S.Build.__new__(S.Build)
    rows = [{"t": 0.0, "end": 2.0, "scene": "a", "person": 0.6}, {"t": 2.0, "end": 4.5, "scene": "b", "person": 0.35},
            {"t": 4.5, "end": 8.0, "scene": "c", "person": 0.4}, {"t": 8.0, "end": 9.0, "scene": "c", "person": 0.6},
            {"t": 9.0, "end": 11.0, "scene": "d", "person": 0.3}]
    b.frame_use = lambda: rows
    assert b.small_people() == [{"t0": 2.0, "t1": 8.0, "scenes": ["b", "c"]}]      # 2 s alone is not a stretch


def _pic(n, k, who="ann", t0=0.0, t1=2.0, **kw):
    base = dict(n=n, k=k, who=who, t0=t0, t1=t1, by=None, figure="", other=None, holds=None, mark=None, bubble=None,
                thing=None, where="yard", card=None, stamp=None)
    base.update(kw)
    p = SimpleNamespace(**base)
    p.people = (p.who, p.other) if p.other else (p.who,)
    return p


def _stager(pics, lines, things=None):
    st = P.Stager.__new__(P.Stager)
    st.d = SimpleNamespace(pics=pics, lines=lines,
                           script=SimpleNamespace(things=things or {}, cast={"ann": SimpleNamespace(group=None)}))
    st.sc = st.d.script
    st.broad, st.closer, st.no_intro = set(), set(), set()
    return st


def test_each_picture_gets_the_shot_a_good_film_gives_it():
    block = SimpleNamespace(aka=[], what="a tall block")
    intro = _pic(1, 1, by="block")
    later = _pic(2, 1, by="block")
    react = _pic(3, 1, mark="shock")
    holds = _pic(3, 2, mark="shock", holds="key")
    turn = _pic(4, 1)
    plain = _pic(5, 1)
    lines = [SimpleNamespace(n=n, text="", part=None, link="but" if n == 4 else "so") for n in range(1, 6)]
    st = _stager([intro, later, react, holds, turn, plain], lines, {"block": block})
    kind = lambda p, new=False, tagged=None: st._shot_kind(p, "s", new, tagged or {})  # noqa: E731
    # a tall thing is shown whole the first time, then it may run off the top of a mid shot
    assert (kind(intro), kind(later)) == ("wide", "mid")
    # a reaction comes close, unless the hands hold the line's thing; the first picture of a line that turns too
    assert (kind(react), kind(holds), kind(turn), kind(plain)) == ("close", "mid", "close", "mid")
    # a place seen for the first time opens wide, but a name tag's picture stays mid (room by the head)
    assert kind(plain, new=True) == "wide" and kind(plain, new=True, tagged={id(plain): "ann"}) == "mid"
    # a line that names the thing shows it whole again
    lines[1].text = "the BLOCK again"
    block.aka = ["BLOCK"]
    assert kind(later) == "wide"


def test_a_cut_that_would_end_a_name_tag_too_soon_waits_or_is_left_out():
    run = [_pic(1, 1, t0=0.0, t1=1.2), _pic(1, 2, t0=1.2, t1=4.0, on="b"), _pic(1, 3, t0=4.0, t1=4.6, on="c")]
    shots = [{"shot": "mid", "of": "ann", "on": "1"}, {"shot": "wide", "on": "1:b"}, {"shot": "close", "on": "1:c"}]
    times = [0.0, 1.2, 4.0]
    P.Stager._hold(shots, times, run, 0.3, 2.0)
    # the wide moves to 2.3 s, on its own picture; the close later is untouched
    assert [s["shot"] for s in shots] == ["mid", "wide", "close"] and abs(times[1] - 2.3) < 1e-6
    assert shots[1]["on"].startswith("1:b+")
    shots = [{"shot": "mid", "on": "1"}, {"shot": "wide", "on": "1:b"}, {"shot": "close", "on": "1:c"}]
    times = [0.0, 1.2, 1.9]
    run[2].t0 = 1.9
    P.Stager._hold(shots, times, run, 0.3, 2.0)
    # the wide has no room before the close: left out; the close waits until the tag was read
    assert [s["shot"] for s in shots] == ["mid", "close"] and abs(times[1] - 2.3) < 1e-6


def test_a_name_tag_with_no_room_at_the_name_moves_only_a_little_later():
    named = _pic(2, 1, t0=1.0, t1=1.5)
    near, far = _pic(3, 1, t0=5.0, t1=9.0), _pic(9, 1, t0=20.0, t1=25.0)
    for later, kept in ((near, True), (far, False)):
        st = _stager([named, later], [])
        st._tags_said = lambda aka_only=False: {"ann": (named, "")}
        st.tag_time = lambda pic, word: pic.t0 + 0.15
        st.tag_need = lambda cid: 2.0
        out = st._tags([[named], [later]])
        # far from the name, the tag is dropped and the director says to name them earlier
        assert (out.get("ann") == (later, "")) is kept and ("ann" in st.short_tags) is not kept


def test_one_person_in_one_place_keeps_about_one_size_from_scene_to_scene():
    st = _stager([], [])
    st.head_h = lambda key, pose, size: 100.0 * size

    def sc(where, **people):
        return {"set": where, "people": {k: {"pose": "p", "size": v} for k, v in people.items()}}
    scenes = [sc("yard", ann=0.6), sc("yard", bob=0.9), sc("yard", ann=1.0, bob=1.0), sc("shop", ann=1.0),
              sc("yard", ann=0.4)]
    st._steady(scenes)
    sizes = [{k: v["size"] for k, v in s["people"].items()} for s in scenes]
    # last seen in the yard at 0.6, she comes back at most 1.3 times that, with whoever shares the scene
    assert sizes[2] == {"ann": 0.78, "bob": 0.78} and sizes[1] == {"bob": 0.9}
    # another place, and a new stay in the yard, start over; nobody goes under the smallest size
    assert sizes[3] == {"ann": 1.0} and sizes[4] == {"ann": 0.4}


def test_every_name_tag_is_read_and_the_lead_has_one(stage):
    d = direct(stage, plan())
    assert d.errors == [], d.errors
    b = S.Build(stage, d.story)
    rep = b.run()
    assert rep.errors == [], rep.errors
    tags = {w["of"]: w["until"] - w["t"] for out in b.scenes for w in out["words"] if w["kind"] == "tag"}
    assert "ann" in tags and tags["ann"] >= 2.0 - 1e-6           # the lead: at least 2 s
    assert all(v >= S.TAG_MIN_S - 1e-6 for v in tags.values()), tags
    assert not [w for w in rep.warnings if "the tag is up only" in w]


# ------------------------------------------------------------------ places
def _wall(path, things: bool) -> None:
    """A brick wall on paper over a tinted floor, with things beside the head patch or none."""
    im = Image.new("RGB", (1080, 1920), (248, 242, 230))
    d = ImageDraw.Draw(im)
    for y in range(120, 1180, 70):                       # bricks: the wall's own faint surface
        d.line([0, y, 1080, y], fill=(150, 140, 130), width=2)
    d.rectangle([0, 1229, 1080, 1920], fill=(222, 196, 158))
    # a full place either way: a cornice and tall cupboards at both edges, outside where a mid shot looks
    d.rectangle([0, 40, 1080, 150], fill=(214, 160, 60), outline=(20, 20, 20), width=8)
    for x0 in (0, 950):
        d.rectangle([x0, 150, x0 + 130, 1200], fill=(200, 80, 60), outline=(20, 20, 20), width=8)
    if things:
        for x0 in (150, 690):
            d.rectangle([x0, 260, x0 + 240, 520], fill=(200, 80, 60), outline=(20, 20, 20), width=8)
            d.rectangle([x0 + 20, 600, x0 + 220, 820], fill=(214, 160, 60), outline=(20, 20, 20), width=8)
    im.save(path)


def test_a_wall_bare_beside_the_heads_is_drawn_again_with_things_close_round_them(tmp_path):
    bare, full = tmp_path / "bare.png", tmp_path / "full.png"
    _wall(bare, False)
    _wall(full, True)
    fb, ff = D.plate_fill(bare), D.plate_fill(full)
    assert fb["bare"] > D.PLATE_RULE["bare"] > ff["bare"], (fb["bare"], ff["bare"])
    why = D.plate_problem(fb, D.PLATE_RULE)
    assert "beside the heads is bare" in why and D.plate_fix(why) == D.PLATE_BESIDE
    assert "beside the heads" not in D.plate_problem(ff, D.PLATE_RULE)
    # the fix names where the things go, the accent colours and the plain patch that stays
    assert "shoulder to head height" in D.PLATE_BESIDE and "accent colours" in D.PLATE_BESIDE
    assert "small patch right behind the heads" in D.PLATE_BESIDE


def test_the_place_prompt_asks_for_the_trade_close_round_a_small_plain_patch():
    text = D.plate_heads(0.15, 0.27)
    assert "middle fifth" in text and "from 15% to 27%" in text and "never a blank" in text
    assert "trade and time" in text and "one large thing stands at one side" in text and "accent colours" in text
    # the floor in the middle stays clear: nothing stands where people stand
    assert "clear from the floor up to head height" in D.PLATE_CLEAR

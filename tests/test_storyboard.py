"""The storyboard measured before drawing: the lead alone too long, one picture over and over, too little inner
life, an ending that shows the opening again; each finding names its lines and a before/after from the line."""
import copy
import re

from test_direct import LINES, stage  # noqa: F401 - the fixture
from test_picplan import plan

from reelsmith import refine as F
from reelsmith import storyboard as B
from reelsmith import story as S
from reelsmith import tools as T


def spoken(texts, each=4.0):
    return [S.Line(i, t, i * each - each, i * each - 0.2) for i, t in enumerate(texts, 1)]


def fixture_lines():
    return [S.Line(i, t, t0, t1) for i, (t, t0, t1) in enumerate(LINES, 1)]


ACTS = ["kneads dough", "shapes loaves", "slides a tray into the oven", "wipes flour off her nose",
        "stacks crates", "counts coins", "sweeps crumbs", "ties her apron"]


def line(n, *pics, **extra):
    return {"n": n, "pictures": list(pics), **extra}


def cast():
    return {"ann": {"name": "Ann", "lead": True, "who": "a baker"}, "bob": {"name": "Bob", "who": "a landlord"},
            "crowd": {"group": 3, "who": "neighbours"}}


def test_a_good_plan_has_no_findings():
    m = B.measure(plan(), fixture_lines())
    assert m.faults == [] and m.alone_s < B.ALONE_MAX_S and m.inner_lines == 2


def test_the_lead_alone_too_long_names_a_line_and_brings_someone_in():
    lines = [line(1, {"where": "street", "who": "bob", "does": "sweeps the step"}, part="hook")]
    lines += [line(n, {"where": "shop", "who": "ann", "does": d}) for n, d in enumerate(ACTS, 2)]
    lines += [line(10, {"who": "ann", "does": "waves", "with": {"who": "bob", "does": "waves back"}})]
    m = B.measure({"cast": cast(), "lines": lines}, spoken(["x"] * 10))
    # its 32 s with nothing felt are named too, as their own finding
    assert m.alone_s > 30 and {f.kind for f in m.faults if f.kind != "quiet"} == {"alone"}
    text = m.faults[0].text
    assert "ann is alone in every picture from line 2 to line 9" in text
    assert '"with": {"who": "bob"' in text and "Now: " in text and "-> after" in text
    assert "<" not in text.split("Now: ")[1]                       # a picture to copy, not a form to fill


def test_a_bubble_of_someone_keeps_the_lead_company_and_a_bubble_of_a_thing_does_not():
    lines = [line(1, {"where": "street", "who": "bob", "does": "sweeps the step"}, part="hook")]
    lines += [line(n, {"where": "shop", "who": "ann", "does": d}) for n, d in enumerate(ACTS[:4], 2)]
    data = {"cast": cast(), "things": {"loaf": {"what": "a loaf"}}, "lines": lines}
    texts = ["x"] * 5
    assert B.measure(data, spoken(texts)).alone_s > B.ALONE_MAX_S
    lines[2]["pictures"][0]["bubble"] = "loaf"
    assert B.measure(data, spoken(texts)).alone_s > B.ALONE_MAX_S
    lines[2]["pictures"][0]["bubble"] = "bob"
    m = B.measure(data, spoken(texts))
    assert m.alone_s <= B.ALONE_MAX_S and not [f for f in m.faults if f.kind == "alone"] and m.lone < 0.7


def test_the_one_brought_in_is_named_by_the_line_or_seen_beside_it_and_both_act_on_each_other():
    lines = [line(1, {"where": "street", "who": "crowd", "does": "gawk"}, part="hook")]
    lines += [line(n, {"where": "shop", "who": "ann", "does": d, "holds": "loaf"}) for n, d in enumerate(ACTS[:2], 2)]
    lines += [line(4, {"where": "shop", "who": "bob", "does": "counts the rent"})]
    data = {"cast": cast(), "things": {"loaf": {"what": "a loaf"}}, "lines": lines}
    said = [S.Line(1, "x", 0, 3), S.Line(2, "x", 3, 6), S.Line(3, "x", 6, 20), S.Line(4, "x", 20, 23)]
    m = B.measure(data, said)
    late = [f for f in m.faults if f.kind == "alone"]
    assert late and late[0].lines == [3] and "bob (they are in the pictures beside it)" in late[0].text
    assert "holds the loaf out to bob" in late[0].text and "reaches for the loaf in ann's hands" in late[0].text


def test_a_lead_with_only_a_group_about_gets_a_picture_of_the_group_added():
    lines = [line(1, {"where": "street", "who": "crowd", "does": "gawk at the shop"}, part="hook")]
    lines += [line(n, {"where": "shop", "who": "ann", "does": d}) for n, d in enumerate(ACTS, 2)]
    texts = ["the crowd gawks"] + ["she kneads the dough all day long"] * 9
    m = B.measure({"cast": cast(), "lines": lines}, spoken(texts))
    alone = [f for f in m.faults if f.kind == "alone"]
    assert alone and "Add a picture of crowd" in alone[0].text and '"who": "crowd"' in alone[0].text


def test_one_picture_over_and_over_gives_every_named_picture_its_own_way_out():
    lines = [line(1, {"where": "street", "who": "bob", "does": "sweeps the step", "holds": "broom"}, part="hook")]
    lines += [line(n, {"where": "shop", "who": "ann", "does": f"{ACTS[n]} at the oven", "by": "oven"},
                   {"on": "b", "who": "ann", "does": f"{ACTS[n + 3]} by the oven", "by": "oven"}) for n in (2, 3, 4)]
    texts = ["Bob sweeps."] + ["a b c"] * 3
    m = B.measure({"cast": cast(), "lines": lines}, spoken(texts))
    same = [f for f in m.faults if f.kind == "same"]
    assert m.same_most == 6 and [f.lines for f in same] == [[3], [4]]
    assert "shown 6 times" in same[1].text and "at most 4 times" in same[1].text
    # every line keeps the oven in its first picture; each changed one gets its own way out
    assert all("Change picture 2 " in f.text for f in same)
    afters = [re.findall(r"-> after: (\{.*?\})(?:;|$)", f.text)[0] for f in same]
    assert not any('"by"' in a for a in afters) and afters[0] != afters[1]
    # a line that names the thing keeps it; another line gives up a picture instead
    m = B.measure({"cast": cast(), "things": {"oven": {"aka": ["OVEN"]}}, "lines": lines},
                  spoken(["Bob sweeps.", "a b c", "a b c", "the OVEN again"]))
    assert [f.lines for f in m.faults if f.kind == "same"] == [[2], [3]]


def test_too_little_inner_life_names_lines_by_their_words_and_the_exact_field():
    texts = ["She opens the shop.", "She thinks of her mother.", "She bakes bread.", "Suddenly the oven breaks!",
             "She sells bread.", "It took 20 years.", "She sweeps.", "She smiles."]
    lines = [line(n, {"where": "shop", "who": "ann", "does": f"does task {n}"}) for n in range(1, 9)]
    lines[0]["part"] = "hook"
    lines[-1]["pictures"][0]["with"] = {"who": "bob", "does": "nods"}
    # a surprise and a number on a bare picture of one person: the director marks them itself, nothing is asked
    m = B.measure({"cast": cast(), "lines": lines}, spoken(texts))
    assert m.inner_lines == 0 and not [f for f in m.faults if f.kind == "inner"]
    # on one drawing of two it cannot: the lines are named with the exact field
    for n in (4, 6):
        lines[n - 1]["pictures"][0].update({"with": {"who": "bob", "does": "hugs her"}, "touch": True})
    m = B.measure({"cast": cast(), "lines": lines}, spoken(texts))
    inner = {f.lines[0]: f.text for f in m.faults if f.kind == "inner"}
    assert set(inner) == {2, 4} and m.inner_lines == 0
    assert '"bubble"' in inner[2] and '"mark": "shock"' in inner[4]
    assert "at least 2 here" in next(f.head for f in m.faults if f.kind == "inner")


def test_a_number_in_chinese_narration_becomes_its_card():
    lines = [line(1, {"where": "shop", "who": "ann", "does": "waits"}), line(2, {"who": "ann", "does": "wipes the stone"})]
    said = spoken(["那块石头没人要。", "一搁就是二十多年。"])
    assert not [f for f in B.measure({"cast": cast(), "lines": lines}, said).faults if f.kind == "inner"]
    # the director puts no card on one drawing of two: asked
    lines[1]["pictures"][0].update({"with": {"who": "bob", "does": "hugs her"}, "touch": True})
    inner = [f for f in B.measure({"cast": cast(), "lines": lines}, said).faults if f.kind == "inner"]
    assert '"card": "二十多年"' in inner[0].text


def test_an_ending_that_shows_the_opening_again_needs_its_own_picture():
    script = plan()
    script["lines"][-1]["pictures"] = copy.deepcopy(script["lines"][0]["pictures"])
    m = B.measure(script, fixture_lines())
    assert [f.kind for f in m.faults] == ["ending"] and m.ending_repeats
    assert '"where": "door"' in m.faults[0].text and "picture of its own" in m.faults[0].text
    # one picture of the opening, then one of its own, is a bookend
    script["lines"][-1]["pictures"].append({"on": "bread", "who": "ann", "does": "bites into the bread on the tray",
                                            "holds": "tray"})
    assert B.measure(script, fixture_lines()).faults == []


WEAK_END = [{"where": "street", "who": "ann", "does": "holds the key up high, grinning, kicking one heel back",
             "holds": "key"},
            {"on": "bread", "who": "ann", "does": "waves the key over her head, laughing", "holds": "key"}]


def test_named_lines_must_be_changed_until_measured_well_or_kept_with_what_they_show(stage):
    p = str(stage)
    weak = plan()
    weak["lines"][-1]["pictures"] = WEAK_END
    res = T.story(p, "direct", script=weak)
    text = str(res)
    assert "The ending shows the opening again" in text and "one answer for each of lines 8" in text
    assert "Name 1 more weak line(s) of your own" in text
    res = T.story(p, "direct", script=weak, answers={"2": "keep: the tray of loaves says baker at once",
                                                     "3": "keep: she pleads with clasped hands, he folds his arms"})
    assert not res.ok and "the measures named line(s) 8 (ending)" in str(res)
    still = copy.deepcopy(weak)
    still["lines"][-1]["pictures"][0]["does"] = "holds the key up high, grinning wide"
    res = T.story(p, "direct", script=still, answers={"8": "rewrote: she grins wider",
                                                      "2": "keep: the tray of loaves says baker at once"})
    assert not res.ok and "line 8 changed but is still weak the same way" in str(res)
    res = T.story(p, "direct", script=plan(), answers={"8": "rewrote: she bites the bread in the street",
                                                       "2": "keep: the tray of loaves says baker at once"})
    assert res.ok and "weakest lines are answered" in str(res)
    # answered: the same pictures are not asked again, changed ones are, drawings or not
    assert not F.screenplay_due(stage)
    changed = plan()
    changed["lines"][1]["pictures"][0]["does"] = "kneads dough with both fists, humming"
    res = T.story(p, "direct", script=changed)
    assert "Storyboard (one row per line" in str(res) and F.screenplay_wait(stage)
    # the change that brought the ask back is the rewrite: it is named, and "rewrote" answers it
    assert "Lines 2 changed since the storyboard was last answered" in str(res)
    res = T.story(p, "direct", script=changed, answers={"2": "rewrote: she kneads the dough with both fists",
                                                        "3": "keep: she pleads with clasped hands, he folds his arms"})
    assert res.ok and "weakest lines are answered" in str(res), str(res)


def test_the_storyboard_is_asked_even_when_every_drawing_already_exists(stage):
    from reelsmith import picplan as P
    P._write(stage, P.DRAW_STATE, {"first": ["ann_sheet", "ann_waves"], "done": True})
    assert F.screenplay_due(stage)


def test_a_measured_line_is_not_kept_with_a_sentence_while_it_still_measures_weak(stage):
    p = str(stage)
    weak = plan()
    weak["lines"][-1]["pictures"] = WEAK_END
    T.story(p, "direct", script=weak)
    res = T.story(p, "direct", script=weak, answers={"8": "keep: it is fine", "2": "keep: the tray says baker"})
    assert not res.ok and "say what its pictures show" in str(res)
    # a reason made of ids alone (the lead, the thing) says nothing about the picture
    res = T.story(p, "direct", script=weak, answers={"8": "keep: ann with the key in the street",
                                                     "2": "keep: the tray of loaves says baker at once"})
    assert not res.ok and "line 8: after \"keep:\" say what its pictures show" in str(res)
    res = T.story(p, "direct", script=weak, answers={"8": "keep: the key held high again closes the circle",
                                                     "2": "keep: the tray of loaves says baker at once"})
    assert not res.ok and "still measures weak" in str(res) and "picture of its own" in str(res)


def test_a_lazy_rewrite_that_clears_the_words_but_not_the_picture_is_found():
    hook = {"where": "street", "who": "bob", "does": "sweeps the step", "holds": "broom"}
    stern = {"who": "bob", "does": "points at her with a stern finger, frowning"}
    lines = [line(1, hook, part="hook")]
    lines += [line(n, {"where": "shop", "who": "ann", "does": d, "with": dict(stern)}) for n, d in
              enumerate(["kneads dough", "shapes loaves", "wipes the oven"], 2)]
    m = B.measure({"cast": cast(), "lines": lines}, spoken(["Bob sweeps."] + ["a b c"] * 3))
    same = [f for f in m.faults if f.kind == "same"]
    # one "with" pasted into every line is one picture over and over
    assert [f.lines for f in same] == [[3], [4]] and "has bob do what they do in line 2" in same[0].text
    # the hook's people in the hook's place, the thing dropped and the words changed, is still the opening
    end = {"where": "street", "who": "bob", "does": "turns away chatting, waving goodbye"}
    m = B.measure({"cast": cast(), "lines": [line(1, hook, part="hook"), line(2, {"where": "shop", "who": "ann",
                                                                                   "does": "bakes"}),
                                             line(3, end)]}, spoken(["a", "b", "c"]))
    assert m.ending_repeats
    # something new in the hands makes it an ending of its own
    m = B.measure({"cast": cast(), "lines": [line(1, hook, part="hook"), line(2, {"where": "shop", "who": "ann",
                                                                                   "does": "bakes"}),
                                             line(3, {**end, "holds": "key"})]}, spoken(["a", "b", "c"]))
    assert not m.ending_repeats


def test_a_mark_counts_where_its_cue_falls_and_a_bubble_only_when_it_says_what_it_shows():
    texts = ["She opens the shop.", "She bakes. Suddenly the oven breaks!", "She sells bread.", "She sweeps."]
    lines = [line(n, {"where": "shop", "who": "ann", "does": f"does task {n}"}) for n in range(1, 5)]
    lines[0]["part"] = "hook"
    lines[1]["pictures"].append({"on": "Suddenly", "who": "ann", "does": "jumps back"})
    lines[-1]["pictures"][0]["with"] = {"who": "bob", "does": "nods"}
    said = spoken(texts)

    def inner_of(mark_on: int, mark: str, bubble=None, other=None) -> tuple:
        data = copy.deepcopy({"cast": cast(), "lines": lines})
        data["lines"][1]["pictures"][mark_on]["mark"] = mark
        if other:
            data["lines"][1]["pictures"][1 - mark_on]["mark"] = other
        if bubble:
            data["lines"][2]["pictures"][0]["bubble"] = bubble
        m = B.measure(data, said)
        return m.inner_lines, [f for f in m.faults if f.kind == "inner"]

    assert inner_of(1, "shock")[0] == 1                  # on the surprise, a shock
    n, faults = inner_of(0, "shock")                    # on the calm picture before it: none, the director marks it
    assert n == 0 and not faults
    n, faults = inner_of(0, "shock", other="music")     # the surprise's picture taken: asked where its word falls
    assert n == 0 and "is not where" in faults[0].text and '"mark": "shock"' in faults[0].text
    assert inner_of(1, "music")[0] == 0                  # a mark of another kind does not show a surprise
    assert inner_of(1, "shock", bubble="x")[0] == 1      # a bubble of one letter shows nothing
    assert inner_of(1, "shock", bubble="a loaf of gold")[0] == 2


def test_a_rewrite_that_took_the_thing_out_but_kept_its_hands_on_it_is_refused():
    assert "draws no thing" in F._thing_lost({"pictures": [{"who": "ann", "does": "presses both palms on its face"}]})
    assert F._thing_lost({"pictures": [{"who": "ann", "does": "presses both palms on its face", "by": "oven"}]}) is None
    assert F._keep_words("ann holds the key", {"ann", "key"}) == {"holds"}


def test_a_long_stretch_with_nothing_felt_names_a_bubble_of_a_thing_the_film_already_draws():
    things = {"tray": {"what": "a tray of loaves", "w": 0.2}}
    lines = [line(1, {"where": "shop", "who": "ann", "does": "kneads dough", "holds": "tray"}, part="hook")]
    lines += [line(n, {"where": "shop", "who": "ann", "does": d}) for n, d in enumerate(ACTS[:4], 2)]
    lines += [line(6, {"who": "ann", "does": "slides the tray onto a shelf", "holds": "tray", "mark": "sparkles"})]
    said = ["x", "x", "the tray sits by the oven", "x", "x", "x"]
    m = B.measure({"cast": cast(), "things": things, "lines": lines}, spoken(said))
    quiet = [f for f in m.faults if f.kind == "quiet"]
    assert len(quiet) == 1 and '"bubble": "tray"' in quiet[0].text and "nothing new is" in quiet[0].text
    # a bubble of a thing's id is drawable and counts as inner life
    lines[2]["pictures"][0]["bubble"] = "tray"
    m = B.measure({"cast": cast(), "things": things, "lines": lines}, spoken(said))
    assert not [f for f in m.faults if f.kind == "quiet"] and B.drawable("tray", {"tray"}) and not B.drawable("tray")


def test_a_long_quiet_stretch_offers_a_thing_s_bubble_only_where_its_line_names_the_thing():
    things = {"tray": {"what": "a tray of loaves", "w": 0.2}}
    lines = [line(1, {"where": "shop", "who": "ann", "does": "kneads dough", "holds": "tray"}, part="hook")]
    lines += [line(n, {"where": "shop", "who": "ann", "does": d}) for n, d in enumerate(ACTS[:4], 2)]
    lines += [line(6, {"who": "ann", "does": "slides the tray onto a shelf", "holds": "tray", "mark": "sparkles"})]
    quiet = [f for f in B.measure({"cast": cast(), "things": things, "lines": lines}, spoken(["x"] * 6)).faults
             if f.kind == "quiet"]
    assert len(quiet) == 1 and '"bubble"' not in quiet[0].text and '"mark": "exclaim"' in quiet[0].text


def test_a_stamp_is_offered_in_the_line_s_own_word_and_only_across_a_bubble_or_a_thing_in_the_place():
    things = {"letter": {"what": "a letter", "w": 0.2, "at": "wall"}}
    lines = [line(1, {"where": "shop", "who": "ann", "does": "kneads dough"}, part="hook")]
    lines += [line(n, {"where": "shop", "who": "ann", "does": d}) for n, d in enumerate(ACTS[:4], 2)]
    lines += [line(6, {"who": "ann", "does": "slides the tray onto a shelf", "mark": "sparkles"})]
    lines[2]["pictures"][0]["thing"] = "letter"
    said = ["x", "x", "the bank refused her", "x", "x", "x"]
    data = {"cast": cast(), "things": things, "lines": lines}

    def named():
        return [f.text for f in B.measure(data, spoken(said)).faults if 3 in f.lines and f.kind in ("inner", "quiet")]
    got = named()
    assert len(got) == 1 and '"stamp": "REFUSED"' in got[0] and "<" not in got[0]
    # the example copied as it stands is a real stamp; an example's <...> shows nothing and is still named
    lines[2]["pictures"][0]["stamp"] = "REFUSED"
    assert not named()
    lines[2]["pictures"][0]["stamp"] = "<the verdict, a word or two>"
    assert named()
    # held, not seen in the place: the director takes no stamp there, so none is offered
    del lines[2]["pictures"][0]["stamp"], lines[2]["pictures"][0]["thing"]
    lines[2]["pictures"][0]["holds"] = "letter"
    assert all('"stamp"' not in t for t in named())


def test_a_thing_the_narration_keeps_naming_with_no_aka_is_named_with_the_word_to_add():
    things = {"block": {"what": "a huge marble block", "w": 0.5}}
    lines = [line(1, {"where": "yard", "who": "ann", "does": "points at the sky"}, part="hook")]
    lines += [line(n, {"where": "yard", "who": "ann", "does": f"taps the block {n}", "by": "block"})
              for n in (2, 3, 4)]
    said = ["她来到院子。", "院里躺着一块石头。", "这石头很大。", "她围着石头转。"]
    faults = [f for f in B.measure({"cast": cast(), "things": things, "lines": lines}, spoken(said)).faults
              if f.kind == "aka"]
    assert len(faults) == 1 and 'add "aka": ["石头"] to things.block' in faults[0].text
    # a word the hook says would make the thing the film's subject: not offered
    said[0] = "一块石头改变了她。"
    faults = [f for f in B.measure({"cast": cast(), "things": things, "lines": lines}, spoken(said)).faults
              if f.kind == "aka"]
    assert not faults
    things["block"]["aka"] = ["石头"]
    said[0] = "她来到院子。"
    assert not [f for f in B.measure({"cast": cast(), "things": things, "lines": lines}, spoken(said)).faults
                if f.kind == "aka"]


def test_a_word_only_the_opening_and_the_close_say_is_not_offered_as_a_thing_s_name():
    things = {"statue": {"what": "a marble statue", "w": 0.3}}
    lines = [line(1, {"where": "hall", "who": "crowd", "does": "point up together", "by": "statue"}, part="hook")]
    lines += [line(n, {"where": "yard", "who": "ann", "does": f"carves {n}"}) for n in (2, 3)]
    lines += [line(4, {"where": "hall", "who": "crowd", "does": "clap together", "by": "statue"}, part="close")]
    said = ["这座像原是废石头。", "她来到院子。", "她拿起锤子。", "当年的废石头，如今人人来看。"]
    faults = [f for f in B.measure({"cast": cast(), "things": things, "lines": lines}, spoken(said)).faults
              if f.kind == "aka"]
    assert not faults


def test_a_thing_the_line_says_lies_but_whose_look_stands_it_up_gets_the_words_to_add():
    things = {"stone": {"what": "a tall block of marble", "w": 0.4}, "hammer": {"what": "a hammer"}}
    lines = [line(1, {"where": "yard", "who": "ann", "does": "walks round the block", "by": "stone"}),
             line(2, {"where": "yard", "who": "ann", "does": "lifts the hammer", "holds": "hammer"}),
             line(3, {"where": "yard", "who": "bob", "does": "lies down for a nap"})]
    said = ["院子里，躺着一块大石头。", "她手里的小锤子碎了。", "鲍勃躺在地上。"]
    cast_ = cast() | {"bob": {"name": "鲍勃", "who": "a landlord"}}
    faults = [f for f in B.measure({"cast": cast_, "things": things, "lines": lines}, spoken(said)).faults
              if f.kind == "state"]
    # the stone standing in the yard, not the hammer in her hands, nor a person lying down
    assert [f.lines for f in faults] == [[1]] and '"what": "a tall block of marble, lying on its side"' in faults[0].text
    things["stone"]["what"] += ", lying on its side"
    assert not [f for f in B.measure({"cast": cast_, "things": things, "lines": lines}, spoken(said)).faults
                if f.kind == "state"]


def test_one_gesture_over_and_over_is_named_with_an_act_its_own_line_says():
    lines = [line(n, {"where": "yard", "who": "ann", "does": f"wipes {w}", **({"by": "stone"} if n == 4 else {})})
             for n, w in enumerate(["dust off her apron", "rain from her eyes", "grit off a stool",
                                    "sweat from her brow", "flour off the bench"], 1)]
    lines += [line(6, {"where": "street", "who": "ann", "does": "stands still, arms at her sides"})]
    said = ["她来到院子。", "下雨了。", "风很大。", "围着这块石头，一凿就是好几年。", "天黑了。", "她在等。"]
    data = {"cast": cast(), "things": {"stone": {"what": "a block", "w": 0.4}}, "lines": lines}
    faults = [f for f in B.measure(data, spoken(said)).faults if f.kind == "pose"]
    assert [f.lines for f in faults] == [[4], [6]]
    assert '"wipe" on 5 pictures' in faults[0].text and '"凿"' in faults[0].text
    assert '"does": "chips at the stone with short blows"' in faults[0].text
    assert '"stands still" is no act' in faults[1].text and "taps one foot, waiting" in faults[1].text


def test_a_line_that_says_someone_thinks_of_a_person_offers_that_person_s_bubble():
    lines = [line(1, {"where": "shop", "who": "ann", "does": "kneads dough"}),
             line(2, {"where": "shop", "who": "ann", "does": "stares at the door, chin in hand"})]
    m = B.measure({"cast": cast() | {"bob": {"name": "鲍勃", "who": "a landlord"}}, "lines": lines},
                  spoken(["她开了一家店。", "她心里一直想着鲍勃。"]))
    # asked where the film is short of inner life, offered where it is not
    asked = [f.text for f in m.faults if f.kind == "inner" and f.lines == [2]]
    assert any('"bubble": "bob"' in t for t in asked + m.suggest)
    assert not any("<what" in t for t in asked)


def test_no_one_joins_the_lead_before_the_narration_introduces_them_and_the_example_needs_no_touch():
    from reelsmith import picplan as P
    lines = [line(1, {"where": "street", "who": "ann", "does": "sweeps the step"}, part="hook")]
    lines += [line(n, {"where": "shop", "who": "ann", "does": f"{d} and hums"}) for n, d in enumerate(ACTS[:5], 2)]
    lines += [line(7, {"where": "shop", "who": "bob", "does": "counts the rent"})]
    data = {"cast": cast(), "lines": lines}
    late = ["她开了一家店。", "她揉面。", "她烤面包。", "她擦鼻子。", "她搬箱子。", "她数钱。", "房东Bob来了。"]
    alone = [f for f in B.measure(data, spoken(late)).faults if f.kind == "alone"]
    assert alone == []                                  # bob is named only in line 7: nobody may join before
    early = ["她开了一家店，房东是Bob。", *late[1:]]
    alone = [f for f in B.measure(data, spoken(early)).faults if f.kind == "alone"]
    assert alone and all('"with": {"who": "bob"' in f.text for f in alone)
    for f in alone:
        after = f.text.split("-> after, for example: ")[1]
        assert not (P.GRAB.search(after) or P.GRAB_PART.search(after)) and " and hums" not in after


def test_a_film_of_one_person_is_never_asked_for_company_it_cannot_have():
    lines = [line(n, {"where": "shop", "who": "ann", "does": d}) for n, d in enumerate(ACTS, 1)]
    m = B.measure({"cast": {"ann": cast()["ann"]}, "lines": lines}, spoken(["她揉面。"] * 8))
    assert m.alone_s > B.ALONE_MAX_S and not [f for f in m.faults if f.kind == "alone"]
    assert not any("<another" in f.text for f in m.faults)


def test_an_act_word_is_never_read_inside_a_longer_word_nor_taken_from_someone_else():
    for text in ("拉斐尔也来了。", "无数人", "举世闻名", "推测", "大量的石头", "看起来很旧", "他指出了问题"):
        assert B._act_of(text) is None, text
    assert B._act_of("天黑了，他举起锤子，又推开门。")[0] == "举"           # the line's first act
    assert B._act_of("城里请了几个画家来商量摆哪儿。", ["画家"]) is None
    assert B._act_of("他一凿下去。")[0] == "凿"


def test_the_face_is_no_gesture_and_a_doubled_letter_is_one_word():
    assert B._gestures("rubs his hands together, grinning greedily, eyebrows up") == {"rub"}
    assert B._gestures("jaw set, nodding") == {"nod"}


def test_a_word_said_of_someone_or_of_a_feeling_is_no_state_of_the_thing_on_screen():
    things = {"notice": {"what": "a paper notice", "at": "wall"}}
    lines = [line(1, {"where": "yard", "who": "ann", "does": "pins the notice up", "thing": "notice"})]
    for text in ("这件事给他带来巨大的压力。", "它碎了他的梦。"):
        faults = B.measure({"cast": cast(), "things": things, "lines": lines}, spoken([text])).faults
        assert not [f for f in faults if f.kind == "state"], text


def test_a_pose_example_keeps_the_tool_in_hand_and_never_shows_a_picture_once_too_often():
    things = {"stone": {"what": "a block", "w": 0.4}, "mallet": {"what": "a mallet"}}
    lines = [line(n, {"where": "yard", "who": "ann", "does": f"taps the stone, {d}", "holds": "mallet",
                      "by": "stone"}) for n, d in enumerate(["humming", "frowning", "squinting", "nodding"], 1)]
    lines += [line(n, {"where": "yard", "who": "ann", "does": f"wipes {w}"}) for n, w in
              enumerate(["dust off her apron", "rain from her eyes", "grit off a stool", "sweat from her brow"], 5)]
    lines[-1]["pictures"][0]["thing"] = "stone"
    lines += [line(9, {"where": "street", "who": "bob", "does": "nails a sign over the door", "mark": "sparkles"})]
    said = ["她来了。"] * 7 + ["围着这块石头，一凿就是好几年。", "门开了。"]
    faults = [f for f in B.measure({"cast": cast(), "things": things, "lines": lines}, spoken(said)).faults
              if f.kind == "pose"]
    assert faults and faults[0].lines == [8]
    after = faults[0].text.split("-> after, for example: ")[1]
    # ann with the stone in the yard is shown 4 times already: the example keeps the mallet, not the stone
    assert '"holds": "mallet"' in after and '"by"' not in after and "mallet" in after.split('"does": ')[1]


def test_a_state_said_in_one_line_of_a_thing_other_lines_show_gives_that_line_a_thing_of_its_own():
    things = {"stone": {"what": "a tall block of marble", "w": 0.4}}
    lines = [line(1, {"where": "yard", "who": "ann", "does": "walks round the block", "by": "stone"}),
             line(2, {"where": "yard", "who": "ann", "does": "chips at the block", "by": "stone"})]
    faults = [f for f in B.measure({"cast": cast(), "things": things, "lines": lines},
                                   spoken(["院子里，躺着一块大石头。", "她天天凿。"])).faults if f.kind == "state"]
    assert [f.lines for f in faults] == [[1]]
    text = faults[0].text
    assert '"stone_lying": {"what": "a tall block of marble, lying on its side", "w": 0.4}' in text
    assert '"by": "stone_lying"' in text and "lines 2 show it" in text
    things["stone_lying"] = {"what": "a tall block of marble, lying on its side", "w": 0.4}
    lines[0]["pictures"][0]["by"] = "stone_lying"
    assert not [f for f in B.measure({"cast": cast(), "things": things, "lines": lines},
                                     spoken(["院子里，躺着一块大石头。", "她天天凿。"])).faults if f.kind == "state"]


def test_empty_hands_are_never_filled_so_one_picture_shows_once_too_often():
    things = {"loaf": {"what": "a loaf of bread"}}
    lines = [line(n, {"where": "shop", "who": "ann", "does": f"{ACTS[n % 8]}, loaf {n}", "holds": "loaf"})
             for n in range(1, 5)]
    lines += [line(n, {"where": "shop" if n < 13 else "street", "who": "ann", "does": f"{ACTS[n % 8]} {n}"})
              for n in range(5, 19)]
    faults = [f for f in B.measure({"cast": cast(), "things": things, "lines": lines}, spoken(["她忙着。"] * 18)).faults
              if f.kind == "hands"]
    # ann with the loaf in the shop is shown 4 times already: only pictures in the street are offered it
    assert faults and all(f.lines[0] >= 13 for f in faults)

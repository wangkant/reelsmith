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
    assert m.alone_s > 30 and [f.kind for f in m.faults] == ["alone"]
    text = m.faults[0].text
    assert "ann is alone in every picture from line 2 to line 9" in text
    assert '"with": {"who": "bob"' in text and "Now: " in text and "-> after: " in text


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
    # on a group it cannot: the lines are named with the exact field
    for n in (4, 6):
        lines[n - 1]["pictures"][0]["who"] = "crowd"
    m = B.measure({"cast": cast(), "lines": lines}, spoken(texts))
    inner = {f.lines[0]: f.text for f in m.faults if f.kind == "inner"}
    assert set(inner) == {2, 4} and m.inner_lines == 0
    assert '"bubble"' in inner[2] and '"mark": "shock"' in inner[4]
    assert "at least 2 here" in next(f.head for f in m.faults if f.kind == "inner")


def test_a_number_in_chinese_narration_becomes_its_card():
    lines = [line(1, {"where": "shop", "who": "ann", "does": "waits"}), line(2, {"who": "ann", "does": "wipes the stone"})]
    said = spoken(["那块石头没人要。", "一搁就是二十多年。"])
    assert not [f for f in B.measure({"cast": cast(), "lines": lines}, said).faults if f.kind == "inner"]
    lines[1]["pictures"][0]["who"] = "crowd"                # the director puts no card on a group: asked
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

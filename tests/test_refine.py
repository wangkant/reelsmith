"""Self-refinement: the storyboard's weakest lines before drawing, comparison sheets with narrow questions whose
answers point at ids, the weakest drawings drawn again and picked before/after, and line sheets after a render."""
import json
import time

from PIL import Image, ImageDraw
from test_direct import stage  # noqa: F401 - the fixture
from test_picplan import plan

from reelsmith import direct as R
from reelsmith import picplan as P
from reelsmith import refine as F
from reelsmith import story as S
from reelsmith import tools as T


def person(path, coat=(200, 40, 40, 255)):
    im = Image.new("RGBA", (300, 600), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.ellipse([100, 10, 200, 110], outline=(20, 20, 20, 255), width=8)
    d.rectangle([95, 120, 205, 380], fill=coat, outline=(20, 20, 20, 255), width=6)
    d.line([130, 380, 100, 596], fill=(20, 20, 20, 255), width=10)
    d.line([170, 380, 200, 596], fill=(20, 20, 20, 255), width=10)
    im.save(path)


def register(project, aid, w, h, alpha=True):
    raw = json.loads((project / "project.json").read_text(encoding="utf-8"))
    raw["assets"][aid] = {"path": f"assets/{aid}.png", "kind": "image", "width": w, "height": h,
                          **({"alpha": True, "note": "drawn (feet 0.50)"} if alpha else {})}
    (project / "project.json").write_text(json.dumps(raw), encoding="utf-8")


def draw_one(project, story, aid, coat=(200, 40, 40, 255)):
    path = project / "assets" / f"{aid}.png"
    props = {p.get("asset") or t for t, p in story["props"].items()}
    if aid.endswith("_plate"):
        Image.new("RGB", (1080, 1920), (230, 220, 200)).save(path)
        register(project, aid, 1080, 1920, alpha=False)
    elif aid in props:
        Image.new("RGBA", (120, 60), (200, 160, 40, 255)).save(path)
        register(project, aid, 120, 60)
    else:
        person(path, coat)
        register(project, aid, 300, 600)


def drawn_film(project) -> dict:
    """A picture film whose every drawing is there and whose step 1 was answered."""
    script = plan()
    R.save(project, script)
    d = R.direct(project, script)
    assert d.errors == [], d.errors
    S.save(project, d.story)
    for aid in [*S.build(project, d.story).prompts, "ann_sheet", "bob_sheet"]:
        draw_one(project, d.story, aid)
    state = json.loads((project / P.DRAW_STATE).read_text(encoding="utf-8"))
    (project / P.DRAW_STATE).write_text(json.dumps({**state, "done": True}), encoding="utf-8")
    return d.story


def good_rows(rows: dict) -> dict:
    words = {"ann": "same: baker, white apron", "bob": "same: old landlord, brown coat"}
    out = {}
    for key, row in rows.items():
        if row["kind"] == "person":
            out[key] = words[row["id"]]
        elif row["kind"] == "thing":
            out[key] = f"same: {' '.join(row['words'].split()[-2:])} {row['words'].split()[1]}"
        else:
            # one thing seen on the plate that its words do not name: the words alone are no proof of a look
            out[key] = "same: " + " ".join(w for w in row["words"].split() if len(w) > 3)[:40] + ", a parked bicycle"
    return out


def poses_of(story, cid):
    return [f"{cid}_{p}" for p in story["cast"][cid]["poses"]]


class FakeDraw:
    def __init__(self, project, story):
        self.project, self.story, self.calls = project, story, []

    def __call__(self, items):
        self.calls.append(items)
        time.sleep(0.02)
        for it in items:
            draw_one(self.project, self.story, it["id"], coat=(40, 160, 60, 255))
        return f"Drew {len(items)} pictures."


# ------------------------------------------------------------------ the comparison sheets
def test_comparison_sheets_show_people_things_and_places_with_measured_colours(stage):
    story = drawn_film(stage)
    odd = poses_of(story, "ann")[0]
    draw_one(stage, story, odd, coat=(40, 60, 210, 255))          # a blue coat the red model sheet has not
    assert F.compare_due(stage)
    sheets, rows, flags = F.compare_sheets(stage, story)
    assert sheets and all((stage / s).is_file() and s.endswith("_sheet.png") for s in sheets)
    kinds = {r["kind"] for r in rows.values()}
    assert kinds == {"person", "thing", "place"}
    assert rows["ann"]["ref"] == "ann_sheet" and {x[0] for x in rows["ann"]["ids"]} >= set(poses_of(story, "ann"))
    assert "key" in rows and all(x[3] in ("holds", "beside") for x in rows["key"]["ids"])
    assert odd in flags["ann"] and "blue" in flags["ann"][odd]["what"] and flags["ann"][odd]["cls"] == "sky blue"
    ask = F.compare_ask(stage)
    # a saturated colour the sheet lacks may be a thing nobody named: the tool asks what it is and repaints nothing
    assert "Mended by the tool" not in ask and f'"{odd}: the ' in ask and '"weakest"' in ask and sheets[0] in ask
    assert odd in F._state(stage)["compare"]["flags"]["ann"]
    rows = F.inventory(stage, story)
    text, ok = F.compare_answer(stage, good_rows(rows) | {"weakest": weakest(story, 3)}, FakeDraw(stage, story))
    assert not ok and "the tool measured" in text and odd in text
    answers = good_rows(rows) | {"ann": f"same: baker, white apron; {odd}: the blue is her apron in shadow"}
    text, ok = F.compare_answer(stage, answers | {"weakest": []}, FakeDraw(stage, story))
    assert odd not in text
    # the lead's sheet comes first: the first picture a result sends
    with Image.open(stage / sheets[0]) as im:
        assert im.width == F.SHEET_W


def test_blanket_answers_unknown_ids_and_too_few_weakest_are_refused(stage):
    story = drawn_film(stage)
    F.compare_ask(stage)
    rows = F.inventory(stage, story)
    draw = FakeDraw(stage, story)
    text, ok = F.compare_answer(stage, {k: "same" for k in rows} | {"weakest": []}, draw)
    assert not ok and "every row has the same answer" in text and "two things" in text and not draw.calls
    answers = good_rows(rows)
    text, ok = F.compare_answer(stage, answers | {"weakest": [{"id": "ann_flying", "wrong": "it is far too stiff",
                                                               "fix": "bend the knees and swing the arms"}]}, draw)
    assert not ok and "ann_flying is not a drawing of this film" in text
    one = poses_of(story, "ann")[0]
    text, ok = F.compare_answer(stage, answers | {"weakest": [{"id": one, "wrong": "it is far too stiff",
                                                               "fix": "bend the knees and swing the arms"}]}, draw)
    need = F.weakest_n(len(F.candidates(stage, story)))
    assert not ok and f"name {need} drawings (got 1)" in text
    # a row answered with a difference must point at a drawing of that row
    text, ok = F.compare_answer(stage, answers | {"ann": "the hat is wrong somewhere"}, draw)
    assert not ok and "ann: name the drawing that differs" in text and not draw.calls


def weakest(story, k):
    ids = poses_of(story, "ann") + poses_of(story, "bob")
    return [{"id": a, "wrong": f"the pose {a} reads stiff and flat", "fix": f"draw {a} with a clear lean and bent knees"}
            for a in ids[:k]]


def test_the_weakest_are_drawn_again_and_the_pick_per_pair_is_applied(stage):
    story = drawn_film(stage)
    F.compare_ask(stage)
    rows = F.inventory(stage, story)
    need = F.weakest_n(len(F.candidates(stage, story)))
    draw = FakeDraw(stage, story)
    differs = poses_of(story, "bob")[-1]
    answers = good_rows(rows) | {"bob": f"{differs}: his coat is green, the sheet's is brown",
                                 "weakest": weakest(story, need)}
    old = {w["id"]: (stage / "assets" / f"{w['id']}.png").read_bytes() for w in answers["weakest"]}
    text, ok = F.compare_answer(stage, answers, draw)
    assert ok and "pick_sheet.png" in text and (stage / F.OUT / "pick_sheet.png").is_file(), text
    ids = [it["id"] for call in draw.calls for it in call]
    assert set(ids) == {w["id"] for w in answers["weakest"]} | {differs}
    assert any("differs from its model sheet" in it["fix"] for call in draw.calls for it in call if it["id"] == differs)
    back = answers["weakest"][0]["id"]
    picks = {a: "after: the new pose leans and reads clearly" + " " + a for a in ids}
    picks[back] = "before: the new one lost the apron and the face"
    text, ok = F.compare_answer(stage, picks | {ids[1]: "after"}, draw)
    assert not ok and "say in a sentence" in text
    text, ok = F.compare_answer(stage, picks, draw)
    assert ok and "Round 2 of 2" in text and back in text
    assert (stage / "assets" / f"{back}.png").read_bytes() == old[back]
    # round 2: the one kept old is drawn again or kept with a reason
    text, ok = F.compare_answer(stage, {"weakest": []}, draw)
    assert not ok and "kept the old drawing" in text
    done = []
    text, ok = F.compare_answer(stage, {back: "keep: the old one is the closest to the sheet"}, draw,
                                lambda: done.append(1) or "directed again")
    assert ok and "comparison is done" in text and "directed again" in text and done == [1]
    assert not F.compare_due(stage)


def test_a_short_budget_draws_the_measured_first_and_none_left_takes_a_ranking(stage, monkeypatch):
    story = drawn_film(stage)
    victim = poses_of(story, "bob")[0]
    monkeypatch.setattr(F, "measure_drawings", lambda root, s: ({}, {victim: {"what": "a ghost cap", "fix": "solid"}},
                                                                {}, {}))
    monkeypatch.setattr(F, "TRIES", lambda root: (78, 80))
    F.compare_ask(stage)
    rows = F.inventory(stage, story)
    need = F.weakest_n(len(F.candidates(stage, story)))
    draw = FakeDraw(stage, story)
    text, ok = F.compare_answer(stage, good_rows(rows) | {"weakest": weakest(story, need)}, draw)
    drawn = [it["id"] for call in draw.calls for it in call]
    assert ok and "only 2 drawing tries are left" in text and drawn[0] == victim and len(drawn) == 2, text


def test_no_tries_left_takes_the_weakest_as_a_ranking(stage, monkeypatch):
    story = drawn_film(stage)
    monkeypatch.setattr(F, "TRIES", lambda root: (80, 80))
    F.compare_ask(stage)
    rows = F.inventory(stage, story)
    need = F.weakest_n(len(F.candidates(stage, story)))
    draw = FakeDraw(stage, story)
    ranking = [{"id": w["id"], "wrong": w["wrong"]} for w in weakest(story, need)]
    text, ok = F.compare_answer(stage, good_rows(rows) | {"weakest": ranking}, draw)
    assert ok and "ranking" in text and not draw.calls and not F.compare_due(stage)


# ------------------------------------------------------------------ the whole way, through the tool
def test_an_ordinary_film_passes_in_the_fewest_calls(stage, monkeypatch):
    p = str(stage)
    res = T.story(p, "direct", script=plan())
    assert res.ok and "Storyboard" in str(res) and "weakest line" in str(res)
    first = json.loads((stage / P.DRAW_STATE).read_text(encoding="utf-8"))["first"]
    refused = T.draw_many(p, [{"id": first[0]}])
    assert not refused.ok and "storyboard" in str(refused)
    script = plan()
    script["lines"][4]["pictures"][0]["does"] = "sits on the kerb hugging her knees, shivering under a lamp"
    res = T.story(p, "direct", script=plan(), answers={"5": "rewrote: she shivers under the lamp now"})
    assert not res.ok and "its pictures are the same" in str(res)
    res = T.story(p, "direct", script=script, answers={"5": "rewrote: she shivers under the street lamp now",
                                                        "2": "keep: the bread from the stove says baker at once"})
    assert res.ok and "weakest lines are answered" in str(res), str(res)
    assert P.gate(stage, [first[0]]) is None
    # every drawing made; the render waits for the comparison, which takes two answers
    story = json.loads((stage / S.STORY_FILE).read_text(encoding="utf-8"))
    for aid in [*S.build(stage, story).prompts, "ann_sheet", "bob_sheet"]:
        draw_one(stage, story, aid)
    state = json.loads((stage / P.DRAW_STATE).read_text(encoding="utf-8"))
    (stage / P.DRAW_STATE).write_text(json.dumps({**state, "done": True}), encoding="utf-8")
    wait = P.render_gate(stage)
    assert wait and "compare the drawings" in wait and "compare-01_sheet.png" in wait
    fake = FakeDraw(stage, story)
    monkeypatch.setattr(T, "draw_many", lambda project, items: fake(items))
    rows = F.inventory(stage, story)
    need = F.weakest_n(len(F.candidates(stage, story)))
    res = T.story(p, "looked", answers=good_rows(rows) | {"weakest": weakest(story, need)})
    assert res.ok and "pick_sheet.png" in str(res), str(res)
    ids = [w["id"] for w in weakest(story, need)]
    res = T.story(p, "looked", answers={a: f"after: {a} now leans forward with bent knees" for a in ids})
    assert res.ok and "comparison is done" in str(res)
    assert P.render_gate(stage) is None


# ------------------------------------------------------------------ after a render
def test_line_sheets_ask_for_picture_ids_and_the_weakest_moments(stage, monkeypatch):
    drawn_film(stage)
    (stage / "build" / "refine.json").write_text(json.dumps({"compare": {"status": "done"}}), encoding="utf-8")
    review = stage / "build" / "review"
    review.mkdir(parents=True, exist_ok=True)
    for k in (1, 2):
        Image.new("RGB", (8, 8)).save(review / f"sheet_0{k}.png")
    for t in range(23):
        Image.new("RGB", (270, 480), (30 * (t % 8), 90, 120)).save(review / f"watch_{t:04d}.png")
    monkeypatch.setattr(P, "_spans", lambda root, n: [(0.0, 11.0), (12.0, 22.0)])
    ask = P.after_render(stage)
    assert "Line sheets" in ask and "lines-01_sheet.png" in ask and '"weakest"' in ask
    last = json.loads((stage / P.LOOK_STATE).read_text(encoding="utf-8"))
    one, two = last["ids"]["1"], last["ids"]["2"]
    assert one and two and (stage / last["lines"][0]).is_file()
    text, ok = P.seen(stage, {"1": "nothing: Ann holds up the key in the street",
                              "2": "nothing: the bakery door and the street at the end"})
    assert not ok and "sheet 1: name a picture of it" in text
    say = last["say"]["1"]
    other = next(i for i in one if i != say)
    # "nothing" describes the picture the tool picked, not any id of the sheet
    text, ok = P.seen(stage, {"1": f"nothing: {other} Ann holds up the key in the street",
                              "2": f"{two[0]}: Bob does not hold the key out"})
    assert not ok and f'"nothing: {say} ' in text
    good = {"1": f"nothing: {say} Ann holds up the key in the street",
            "2": f"{two[0]}: Bob does not hold the key out"}
    text, ok = P.seen(stage, good)
    assert not ok and "weakest moments" in text
    text, ok = P.seen(stage, good | {"weakest": {"9.9": "bigger"}})
    assert not ok
    # filler changes name nothing in the picture
    text, ok = P.seen(stage, good | {"weakest": {one[0]: "make it a bit better", one[-1]: "make it a bit clearer"}})
    assert not ok and "say what changes in the picture" in text
    text, ok = P.seen(stage, good | {"weakest": {one[0]: "she holds the key higher, beaming",
                                                 one[-1]: "the kitchen gets its stove in view"}})
    assert ok and "weakest " + one[0] in text, text
    wait = P.render_gate(stage)
    assert "nothing changed on" in wait and f"sheet 1 (weakest {one[0]}" in wait
    # a weakest moment that cannot be fixed is kept by its id, with why; then the gate lets the render through
    text, ok = P.seen(stage, {"1": "keep: these pictures stay as drawn"})
    assert not ok and f'"keep: {one[0]} ' in text
    text, ok = P.seen(stage, {"1": f"keep: {one[0]} the key is already as high as her arm goes"})
    assert ok, text
    assert "sheet 1 (weakest" not in (P.render_gate(stage) or "")
    # asked once: the next render's sheets need no weakest
    P.after_render(stage)
    assert '"weakest"' not in P.after_render(stage)


def test_a_weakest_moment_named_and_kept_with_why_needs_no_change(stage, monkeypatch):
    drawn_film(stage)
    (stage / "build" / "refine.json").write_text(json.dumps({"compare": {"status": "done"}}), encoding="utf-8")
    review = stage / "build" / "review"
    review.mkdir(parents=True, exist_ok=True)
    for k in (1, 2):
        Image.new("RGB", (8, 8)).save(review / f"sheet_0{k}.png")
    for t in range(23):
        Image.new("RGB", (270, 480), (30 * (t % 8), 90, 120)).save(review / f"watch_{t:04d}.png")
    monkeypatch.setattr(P, "_spans", lambda root, n: [(0.0, 11.0), (12.0, 22.0)])
    P.after_render(stage)
    last = json.loads((stage / P.LOOK_STATE).read_text(encoding="utf-8"))
    one, two = last["ids"]["1"], last["ids"]["2"]
    good = {"1": f"nothing: {last['say']['1']} Ann holds up the key in the street",
            "2": f"{two[0]}: Bob does not hold the key out"}
    text, ok = P.seen(stage, good | {"weakest": {one[0]: f"keep: {one[0]} the key is already as high as her arm goes",
                                                 one[-1]: "the kitchen gets its stove in view"}})
    assert ok, text
    wait = P.render_gate(stage) or ""
    assert f"weakest {one[0]}" not in wait and f"weakest {one[-1]}" in wait


# ------------------------------------------------------------------ what a lazy or honest answer gets
def test_ids_or_copied_words_are_no_proof_of_a_look(stage):
    story = drawn_film(stage)
    F.compare_ask(stage)
    rows = F.inventory(stage, story)
    need = F.weakest_n(len(F.candidates(stage, story)))
    lazy = {}
    for key, row in rows.items():
        lazy[key] = ("same: " + " ".join(row["words"].replace(",", " ").split()[1:4]) if row["kind"] == "place"
                     else f"same: {row['ids'][0][0]}")
    draw = FakeDraw(stage, story)
    text, ok = F.compare_answer(stage, lazy | {"weakest": weakest(story, need)}, draw)
    assert not ok and "drawing ids do not count" in text and "its words do not name" in text and not draw.calls


def test_a_but_names_a_difference_and_a_positive_sentence_starts_with_same(stage):
    story = drawn_film(stage)
    F.compare_ask(stage)
    rows = F.inventory(stage, story)
    need = F.weakest_n(len(F.candidates(stage, story)))
    b1, a1 = poses_of(story, "bob")[0], poses_of(story, "ann")[-1]
    place = next(k for k, r in rows.items() if r["kind"] == "place")
    draw = FakeDraw(stage, story)
    text, ok = F.compare_answer(stage, good_rows(rows) | {
        "ann": f"{a1} matches the sheet: white apron, baker",
        place: "looks right: the floor is clear and the awnings are there", "weakest": weakest(story, need)}, draw)
    assert not ok and 'ann: nothing in the answer differs; start with "same:' in text
    assert f"{place}: start with" in text and not draw.calls
    answers = good_rows(rows) | {"bob": f"same: old landlord in a brown coat, but {b1} has a green hat the sheet "
                                        "lacks", "weakest": weakest(story, need)}
    text, ok = F.compare_answer(stage, answers, draw)
    drawn = {it["id"]: it["fix"] for call in draw.calls for it in call}
    assert ok and b1 in drawn and "green hat" in drawn[b1], text


def test_a_measured_fault_is_never_picked_back_and_a_new_one_is_not_taken(stage, monkeypatch):
    story = drawn_film(stage)
    victim = poses_of(story, "bob")[0]
    monkeypatch.setattr(F, "measure_drawings", lambda root, s: ({}, {victim: {"what": "a ghost cap",
                                                                              "fix": "one solid outline"}}, {}, {}))
    F.compare_ask(stage)
    rows = F.inventory(stage, story)
    need = F.weakest_n(len(F.candidates(stage, story)))
    draw = FakeDraw(stage, story)
    text, ok = F.compare_answer(stage, good_rows(rows) | {"weakest": weakest(story, need)}, draw)
    assert ok and victim in F._state(stage)["compare"]["pairs"], text
    pairs = list(F._state(stage)["compare"]["pairs"])
    new_fault = next(a for a in pairs if a != victim)
    monkeypatch.setattr(F, "_measure_now", lambda root, s, ids: {new_fault: "a doubled outline"})
    picks = {a: f"after: {a} now reads clearly with bent knees" for a in pairs}
    picks[victim] = f"before: the new {victim} lost the coat"
    text, ok = F.compare_answer(stage, picks, draw)
    assert not ok and f"{victim}: the old drawing measures a ghost cap" in text
    assert f"{new_fault}: the new drawing measures a doubled outline" in text
    picks[victim] = f"after: the new {victim} has one solid outline"
    picks[new_fault] = f"before: the new {new_fault} came out doubled"
    text, ok = F.compare_answer(stage, picks, draw)
    assert ok and "Round 2 of 2" in text and new_fault in text


def test_a_failed_draw_waits_for_a_retry_or_a_skip(stage):
    story = drawn_film(stage)
    F.compare_ask(stage)
    rows = F.inventory(stage, story)
    need = F.weakest_n(len(F.candidates(stage, story)))
    text, ok = F.compare_answer(stage, good_rows(rows) | {"weakest": weakest(story, need)},
                                lambda items: "Not drawn: the drawing service is busy.")
    assert not ok and '"retry"' in text and F.compare_due(stage) and "compare" in P.render_gate(stage)
    draw = FakeDraw(stage, story)
    text, ok = F.compare_answer(stage, {"retry": "now"}, draw)
    assert ok and "pick_sheet.png" in text and len([i for c in draw.calls for i in c]) == need


def test_a_redraw_that_came_out_empty_says_the_provider_s_reason(stage):
    story = drawn_film(stage)
    F.compare_ask(stage)
    rows = F.inventory(stage, story)
    need = F.weakest_n(len(F.candidates(stage, story)))
    said = "Drew 0 of 1 picture in 3 s (4 at a time).\n1. ann_x: failed: draw 'ann_x': nothing usable (the image was refused)."
    text, ok = F.compare_answer(stage, good_rows(rows) | {"weakest": weakest(story, need)}, lambda items: said)
    assert not ok and "Drew 0 of 1" in text and "the image was refused" in text


def test_a_comparison_with_more_sheets_than_a_result_shows_is_asked_in_parts(stage, monkeypatch):
    story = drawn_film(stage)
    monkeypatch.setattr(F, "SHEETS_AT_ONCE", 1)
    ask = F.compare_ask(stage)
    st = F._state(stage)["compare"]
    assert len(st["batches"]) > 1 and "part 1 of" in ask and '"weakest"' not in ask
    rows = F.inventory(stage, story)
    draw = FakeDraw(stage, story)
    for b in st["batches"][:-1]:
        text, ok = F.compare_answer(stage, {k: v for k, v in good_rows(rows).items() if k in b["rows"]}, draw)
        assert ok and "the next part" in text, text
    need = F.weakest_n(len(F.candidates(stage, story)))
    last = st["batches"][-1]["rows"]
    text, ok = F.compare_answer(stage, {k: v for k, v in good_rows(rows).items() if k in last}
                                | {"weakest": weakest(story, need)}, draw)
    assert ok and "pick_sheet.png" in text


def test_a_thing_row_over_two_sheets_shows_its_own_picture_on_each(stage, monkeypatch):
    story = drawn_film(stage)
    monkeypatch.setattr(F, "PER_SHEET", 3)
    made = {}
    real = F._sheet
    monkeypatch.setattr(F, "_sheet", lambda title, tiles, out: made.setdefault(out.name, [lb for lb, _ in tiles])
                        and real(title, tiles, out))
    _, rows, _ = F.compare_sheets(stage, story)
    key_sheets = rows["key"]["sheets"]
    assert len(key_sheets) > 1
    for s in key_sheets:
        labels = made[s.rsplit("/", 1)[-1]]
        assert any(lb.startswith(rows["key"]["ref"] + " (its own picture)") for lb in labels)


def test_a_refused_direct_after_the_comparison_keeps_the_render_waiting(stage):
    story = drawn_film(stage)
    F.compare_ask(stage)
    rows = F.inventory(stage, story)
    need = F.weakest_n(len(F.candidates(stage, story)))
    draw = FakeDraw(stage, story)
    F.compare_answer(stage, good_rows(rows) | {"weakest": weakest(story, need)}, draw)
    pairs = F._state(stage)["compare"]["pairs"]
    text, ok = F.compare_answer(stage, {a: f"after: {a} now leans in with bent knees" for a in pairs}, draw,
                                lambda: ("screenplay refused (2 problems)", False))
    assert not ok and "rendering waits" in text
    assert "direct again" in P.render_gate(stage)
    F.redirect_done(stage)
    assert P.render_gate(stage) is None


def test_the_storyboard_answer_needs_two_lines_and_reasons_about_their_pictures(stage):
    p = str(stage)
    T.story(p, "direct", script=plan())
    res = T.story(p, "direct", script=plan(), answers={"1": "keep: the key held high hooks at once",
                                                       "line 1": "keep: the grin and the kick read as joy"})
    assert not res.ok and "line 1 is answered twice" in str(res)
    res = T.story(p, "direct", script=plan(), answers={"1": "keep: it is already strong", "2": "keep: it is fine too"})
    assert not res.ok and "say what its pictures show" in str(res)
    script = plan()
    script["lines"][4]["part"] = "turn"
    res = T.story(p, "direct", script=script, answers={"5": "rewrote: the part is a turn now",
                                                        "2": "keep: the bread from the stove says baker at once"})
    assert not res.ok and "its pictures are the same" in str(res)


def test_a_same_answer_short_of_the_row_s_words_is_told_which_words_count():
    row = {"kind": "thing", "id": "mallet", "words": "a wooden mallet", "ids": [("bob_swings_mallet",)], "ref": "x"}
    probs, _ = F._row_answer("mallet", row, "same: a short wooden handle with an orange head", {})
    assert len(probs) == 1 and "Matched so far: wooden; use 1 more of: mallet." in probs[0]
    assert F._row_answer("mallet", row, "same: a wooden mallet, one size in every drawing", {}) == ([], {})


def test_the_pick_sheet_says_why_a_drawing_was_drawn_again_not_that_the_new_one_is_wrong(tmp_path, monkeypatch):
    got = []
    monkeypatch.setattr(F, "_assets", lambda root: {})
    monkeypatch.setattr(F, "_file", lambda root, assets, aid: None)
    monkeypatch.setattr(F, "_tile", lambda path, fit=None: None)
    monkeypatch.setattr(F, "_sheet", lambda title, tiles, path: got.extend(t[0] for t in tiles))
    F._pick_sheet(tmp_path, {"ann_waves": {"before": "b.png", "why": "her arm is stiff"}})
    assert got == ["ann_waves BEFORE", "ann_waves AFTER, drawn again because: her arm is stiff"]

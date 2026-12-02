"""The storyboard measured before any drawing: the lead alone too long, one picture shown over and over, too little
inner life (bubbles, marks, cards, stamps), an ending that shows the opening again, too many empty hands. Each
finding names its lines, the measured number beside a good film's, the field to change and a before/after made from
the line itself."""
from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass, field

from . import cues as C
from . import story as S

# calibrated on a good film's plan (12 lines, 57 s): the lead alone at most 10 s at a stretch (a bubble of someone
# keeps them company), one person with one thing in one place at most 4 times, a mark, bubble, card or stamp on 7 of
# 12 lines, an ending of its own
ALONE_MAX_S = 12.0
QUIET_S = 12.0                  # the longest a good film goes without a bubble, mark, card or stamp
SAME_MAX = 4
WORDS_ALIKE = 0.6
INNER_SHARE = 0.25
# pictures of one person (not a group) with nothing in anyone's hands: the good film's plan 0.41, a weak one's 0.62
EMPTY_MAX = 0.55
EMPTY_TO = 0.45                 # a named finding asks for enough pictures to come down to about this
EMPTY_NAMES = 3                 # at most this many pictures named at once
EMPTY_FROM = 16                 # pictures a plan needs before the share means much (one picture moves it 6 %)
THING_BIG = 0.3                 # a thing this wide (of the canvas) is not handed to anyone
INNER_MARKS = ("shock", "anger", "sweat", "question", "exclaim", "sparkles", "tears", "hearts", "idea", "gloom",
               "dizzy", "zzz", "music", "star", "resolve")
CHARS_S = 4.5                   # a speaking rate for lines not spoken yet
SHOWN = ("on", "where", "who", "does", "holds", "by", "with", "touch", "thing", "mark", "bubble", "card", "stamp")
# the storyboard asks for the kinds a reader feels most first: a thought or rumour, a turn, a doubt, then a number
RANK = ("a thought", "a rumour", "determination", "a surprise", "a doubt", "anger", "strain", "success", "a number",
        "a refusal")
CUES = tuple((c.kind, c.pattern, c.device) for c in sorted(C.TABLE, key=lambda c: RANK.index(c.kind)))
# a mark answers a cue only when it is one of these
MARK_FITS = C.FITS
_STOPWORDS = {"the", "and", "his", "her", "their", "with", "one", "both", "him", "them", "its", "into", "onto", "from",
              "each", "other", "then", "as", "at", "on", "a", "an", "of", "to", "in", "up", "out", "over"}


@dataclass(eq=False)
class Pic:
    n: int
    k: int
    raw: dict
    who: str
    other: str | None
    where: str
    t0: float
    t1: float = 0.0
    at: int = 0                 # where it starts in the line's text
    things: frozenset = frozenset()     # the screenplay's thing ids: a bubble may show one of them

    def get(self, key: str):
        return self.raw.get(key)

    @property
    def thing(self) -> str | None:
        return self.raw.get("by") or self.raw.get("holds")

    @property
    def key(self) -> tuple:
        return self.who, self.other, self.thing, self.where

    @property
    def odoes(self) -> str:
        w = self.raw.get("with")
        return str(w.get("does") or "") if isinstance(w, dict) else ""

    @property
    def inner(self) -> bool:
        # an example's <...> copied as it stands is refused by the director, so it shows nothing
        return bool(drawable(self.get("bubble"), self.things) or _filled(self.get("card"))
                    or _filled(self.get("stamp")) or self.get("mark") in INNER_MARKS)


def _filled(text) -> bool:
    return bool(text) and not re.search(r"[<>]", str(text))


def verdict(word: str) -> str:
    """A stamp's text from the refusal the line says: its own word, short."""
    word = word.strip()
    return word[:4] if re.search(r"[㐀-鿿]", word) else word.upper()[:12]


def drawable(bubble, things=()) -> bool:
    """A bubble that says what it shows: two words or two characters, or a thing of `things` by its id (its own
    picture in the bubble), never a placeholder like "x"."""
    text = str(bubble or "")
    if text and text in things:
        return True
    return len(re.findall(r"[A-Za-z]{3,}", text)) >= 2 or len(re.findall(r"[㐀-鿿]", text)) >= 2


@dataclass
class Fault:
    kind: str                   # alone, same, inner, ending
    lines: list[int]
    text: str
    head: str = ""              # what was measured, said once for every finding of its kind
    pics: list = field(default_factory=list)    # (line, picture) the finding changes


@dataclass
class Measured:
    lead: str | None
    film: float
    pictures: int
    alone_s: float              # the longest stretch of the lead alone
    alone_from: tuple[int, int] = (0, 0)
    lone: float = 0.0           # share of the film the lead is seen alone
    shared: float = 0.0         # pictures with two people, a group, or one acting on another
    same_most: int = 0          # pictures of one person with one thing in one place
    inner_lines: int = 0
    lines: int = 0
    ending_repeats: bool = False
    empty_hands: float = 0.0    # share of one-person pictures with empty hands
    faults: list[Fault] = field(default_factory=list)
    suggest: list[str] = field(default_factory=list)   # bubbles and stamps only the screenplay can fill, not asked

    def numbers(self) -> dict:
        return {"lead_alone_s": round(self.alone_s, 1), "alone_lines": list(self.alone_from), "lone_share": round(self.lone, 2), "film_s": round(self.film,
                1), "pictures": self.pictures, "shared": round(self.shared, 2), "same_most": self.same_most,
                "inner_lines": f"{self.inner_lines}/{self.lines}", "ending_repeats": self.ending_repeats,
                "empty_hands": round(self.empty_hands, 2),
                "faults": {k: sorted({n for f in self.faults if f.kind == k for n in f.lines})
                           for k in dict.fromkeys(f.kind for f in self.faults)}}


def _spoken(data: dict, lines) -> dict[int, S.Line]:
    """Each line's narration with its times; lines not spoken yet get times from their length."""
    out = {ln.i: ln for ln in lines or []}
    t = max((ln.t1 for ln in out.values()), default=0.0)
    for ln in sorted((x for x in data.get("lines") or [] if isinstance(x, dict)), key=lambda x: x.get("n") or 0):
        n = ln.get("n")
        if isinstance(n, int) and n not in out:
            text = str(ln.get("text") or "")
            out[n] = S.Line(n, text, t, t + max(1.5, len(text) / CHARS_S))
            t = out[n].t1 + 0.2
    return out


def pictures(data: dict, lines=None) -> tuple[list[Pic], dict[int, S.Line]]:
    said = _spoken(data, lines)
    pics: list[Pic] = []
    where = None
    # what a bubble may show by its id: a thing, or one person of the cast
    ids = frozenset([*(t for t, v in (data.get("things") or {}).items() if isinstance(v, dict)),
                     *(c for c, v in (data.get("cast") or {}).items() if isinstance(v, dict) and not v.get("group"))])
    for ln in sorted((x for x in data.get("lines") or [] if isinstance(x, dict) and isinstance(x.get("n"), int)),
                     key=lambda x: x["n"]):
        v = said.get(ln["n"])
        for k, p in enumerate(x for x in ln.get("pictures") or [] if isinstance(x, dict)):
            where = p.get("where") or where or ""
            w = p.get("with") if isinstance(p.get("with"), dict) else None
            t0, at = (v.t0 if v else 0.0), 0
            if k and p.get("on") and v:
                word, _, nth = str(p["on"]).partition("#")
                hits = S.occurrences(v.text, word)
                i = int(nth) - 1 if nth.isdigit() else 0
                if 0 <= i < len(hits):
                    at, t0 = hits[i], v.at_char(hits[i])
            pics.append(Pic(ln["n"], k + 1, p, str(p.get("who") or ""), w.get("who") if w else None, where, t0, at=at,
                            things=ids))
    for i, p in enumerate(pics):
        nxt = pics[i + 1] if i + 1 < len(pics) else None
        v = said.get(p.n)
        p.t1 = nxt.t0 if nxt is not None else (v.t1 if v else p.t0 + 2.0)
        p.t1 = max(p.t1, p.t0)
    return pics, said


def _lead(data: dict, pics: list[Pic]) -> str | None:
    cast = data.get("cast") or {}
    for cid, c in cast.items():
        if isinstance(c, dict) and c.get("lead"):
            return cid
    seen: dict[str, int] = {}
    for p in pics:
        for w in (p.who, p.other):
            if w:
                seen[w] = seen.get(w, 0) + 1
    return max(seen, key=seen.get) if seen else None


def _groups(data: dict) -> set[str]:
    return {cid for cid, c in (data.get("cast") or {}).items() if isinstance(c, dict) and c.get("group")}


def _names(data: dict) -> dict[str, list[str]]:
    out = {}
    for cid, c in (data.get("cast") or {}).items():
        if isinstance(c, dict):
            out[cid] = [w for w in [c.get("name"), c.get("role"), *(c.get("aka") or [])] if isinstance(w, str) and w]
    return out


def _words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z]{3,}", str(text or "").lower()) if w not in _STOPWORDS}


def _alike(a: str, b: str) -> float:
    x, y = _words(a), _words(b)
    return len(x & y) / len(x | y) if x and y else 0.0


def _row(raw: dict) -> str:
    return json.dumps({k: raw[k] for k in SHOWN if raw.get(k) not in (None, "", False)}, ensure_ascii=False)


def _pic_of(pics: list[Pic], n: int, at: int) -> Pic | None:
    mine = [p for p in pics if p.n == n]
    best = None
    for p in mine:
        if p.at <= at:
            best = p
    return best or (mine[0] if mine else None)


# ------------------------------------------------------------------ the lead alone
PERSON = re.compile(r"\b(?:man|men|woman|women|boy|girl|king|queen|wife|husband|son|daughter|mother|father|friend|"
                    r"rival|crowd|people|soldiers?|police(?:man)?|officer|thief|painter|priest|teacher|master)\b|"
                    r"[他她]们?|人|母亲|父亲|妈|爸|老师|国王|皇帝", re.I)


def _company(p: Pic, names: dict[str, list[str]]) -> bool:
    """Someone beside the lead: another person, or a bubble that shows a person (a cast id, a name, a person word)."""
    if p.other:
        return True
    b = str(p.get("bubble") or "")
    if b in names:
        return b != p.who
    if not b or b in p.things:
        return False
    return bool(PERSON.search(b)) or any(
        S.occurrences(b, w) for cid, ns in names.items() if cid != p.who for w in ns)


def _runs(pics: list[Pic], lead: str, groups: set[str],
          names: dict[str, list[str]] | None = None) -> list[tuple[int, int, float]]:
    runs, start = [], None
    names = names or {}
    for i, p in enumerate(pics + [None]):
        lone = p is not None and p.who == lead and not _company(p, names) and lead not in groups
        if lone and start is None:
            start = i
        elif not lone and start is not None:
            runs.append((start, i - 1, pics[i - 1].t1 - pics[start].t0))
            start = None
    return runs


def _intro(data: dict, said: dict) -> dict[str, int]:
    """The line whose narration first names each person (by `name` or `aka`, as the director checks it)."""
    out: dict[str, int] = {}
    for n in sorted(said):
        for cid, c in (data.get("cast") or {}).items():
            words = [w for w in [c.get("name"), *(c.get("aka") or [])] if isinstance(w, str) and w.strip()] \
                if isinstance(c, dict) else []
            if cid not in out and any(S.occurrences(said[n].text, w) for w in words):
                out[cid] = n
    return out


def _may_join(data: dict, pics: list[Pic], said: dict, n: int, groups: set[str]) -> set[str]:
    """Who may be on screen in line n, as the director allows it: not someone the narration names only later; a group
    it never names once it was seen (an opening that shows a later moment does not count)."""
    intro = _intro(data, said)
    ahead = {ln.get("n") for ln in data.get("lines") or [] if isinstance(ln, dict) and ln.get("ahead")}
    out = set()
    for c in data.get("cast") or {}:
        if c in intro:
            ok = intro[c] <= n
        else:
            ok = c not in groups or any(c in (p.who, p.other) and p.n <= n and p.n not in ahead for p in pics)
        if ok:
            out.add(c)
    return out


def _other_for(data: dict, pics: list[Pic], said: dict, n: int, lead: str, groups: set[str]) -> str | None:
    """Who comes into line n: someone its narration names, else the person seen nearest in time (a group last);
    only someone the narration has introduced by then, else no one."""
    text = said[n].text if n in said else ""
    names = _names(data)
    may = _may_join(data, pics, said, n, groups) - {lead}
    for cid, ns in names.items():
        if cid in may and cid not in groups and any(S.occurrences(text, w) for w in ns):
            return cid
    # someone of the lines either side, the nearest line first
    for m in sorted({p.n for p in pics if abs(p.n - n) == 1}, key=lambda m: (m > n, m)):
        for p in pics:
            for w in (p.who, p.other):
                if p.n == m and w in may and w not in groups:
                    return w
    t = said[n].t0 if n in said else 0.0
    near: dict[str, tuple] = {}
    for p in pics:
        for w in (p.who, p.other):
            if w in may:
                # someone already seen comes back before someone still to come
                near[w] = min(near.get(w, (True, 1e9)), (p.t0 > t, abs(p.t0 - t)))
    people = sorted((w for w in near if w not in groups), key=near.get) or sorted(near, key=near.get)
    return people[0] if people else None


def _free_word(text: str, after: int) -> str | None:
    """Two characters (or a word) of the line late enough to start a new picture on."""
    rest = text[after:]
    mid = after + len(rest) // 2
    if re.search(r"[㐀-鿿]", text):
        for i in list(range(mid, len(text) - 1)) + list(range(mid - 1, after, -1)):
            if re.fullmatch(r"[㐀-鿿]{2}", text[i:i + 2]):
                return text[i:i + 2]
        return None
    words = [m for m in re.finditer(r"[A-Za-z]{3,}", text) if m.start() >= mid]
    return words[0].group(0) if words else None


def _alone(data, pics, said, lead, groups) -> tuple[list[Fault], tuple]:
    out, longest = [], (0.0, 0, 0)
    for a, b, secs in _runs(pics, lead, groups, _names(data)):
        if secs > longest[0]:
            longest = (secs, pics[a].n, pics[b].n)
        if secs <= ALONE_MAX_S + 1e-6:
            continue
        breaks = max(1, int(secs // ALONE_MAX_S))
        named: list[int] = []
        for j in range(1, breaks + 1):
            t = pics[a].t0 + secs * j / (breaks + 1)
            p = min(pics[a:b + 1], key=lambda q: abs((q.t0 + q.t1) / 2 - t))
            if p.n not in named:
                named.append(p.n)
        for n in named:
            if _other_for(data, pics, said, n, lead, groups) is None:
                continue                # nobody the narration has introduced yet can join
            out.append(Fault("alone", [n], _alone_text(data, pics, said, n, lead, groups, secs, pics[a].n,
                                                       pics[b].n)))
    return out, longest


def _alone_text(data, pics, said, n, lead, groups, secs, first, last) -> str:
    other = _other_for(data, pics, said, n, lead, groups)
    mine = [p for p in pics if p.n == n]
    head = (f'line {n}: {lead} is alone in every picture from line {first} to line {last} ({secs:.1f} s; a good film '
            f"keeps it under {ALONE_MAX_S:.0f} s: someone hands over, stops, watches or answers). ")
    if other in groups:
        last_at = max((p.at + len(str(p.get("on") or "")) for p in mine), default=0)
        word = _free_word(said[n].text if n in said else "", last_at) or "<a word of the line>"
        add = {"on": word, "who": other, "does": f"<what they do as {lead} goes on: gather round, point, whisper>"}
        return head + (f'Add a picture of {other} to line {n}, on a word after its last picture. Line {n} now ends '
                       f"with {_row(mine[-1].raw)}; add after it: {_row(add)}")
    p = next((q for q in mine if not q.get("by") and not q.get("bubble") and q.who == lead), mine[0])
    after = {k: v for k, v in p.raw.items() if k not in ("by", "bubble", "stamp", "touch")}
    held, by = p.get("holds"), p.get("by")
    does = str(p.get("does") or "").rstrip(" .")
    if held:
        # the two act on each other through what is already in the picture
        after["does"] = f"holds the {held} out to {other}, {does}"[:160]
        odoes = f"reaches for the {held} in {lead}'s hands, talking"
    elif by:
        after["does"] = f"turns from the {by} to answer {other}, one hand pointing back at it"
        odoes = f"leans in beside {lead} and points at the {by}, talking"
    else:
        # the line's first act only: two acts joined with a turn to someone clash
        first = re.split(r",\s*|\s+and\s+|\s+then\s+", does, maxsplit=1)[0] or does
        after["does"] = f"{first}, turned to answer {other}"[:160]
        odoes = f"leans in beside {lead}, talking and pointing"
    after["with"] = {"who": other, "does": odoes}
    note = ' ("with" and "by" do not go together, so the "by" goes)' if by else ""
    why = ("its narration names them" if any(S.occurrences(said[n].text if n in said else "", w)
                                             for w in _names(data).get(other, []))
           else "they are in the pictures beside it" if any(abs(q.n - n) == 1 and other in (q.who, q.other)
                                                            for q in pics) else "they are seen nearest in time")
    return head + (f'Put {other} ({why}) in picture {p.k} of line {n} with "with", the two doing something to each '
                   f"other{note}. Now: {_row(p.raw)} -> after, for example: {_row(after)}")


# ------------------------------------------------------------------ one picture over and over
def _same(pics: list[Pic], last_n: int, hook_n: int, lead: str, skip: set, groups: set[str], said: dict,
          names: dict[str, list[str]]) -> tuple[list[Fault], int]:
    kinds: dict[tuple, list[Pic]] = {}
    for p in pics:
        if p.thing and id(p) not in skip:
            kinds.setdefault(p.key, []).append(p)
    most = max((len(v) for v in kinds.values()), default=0)
    extra: dict[int, list[Pic]] = {}
    why: dict[int, str] = {}
    for key, group in kinds.items():
        if len(group) <= SAME_MAX:
            continue
        who, other, thing, where = key
        lines = sorted({p.n for p in group})
        for p in _spread(group, len(group) - SAME_MAX, names.get(thing, []), said):
            extra.setdefault(p.n, []).append(p)
            why[p.n] = (f"{who} with the {thing} at {where} is shown {len(group)} times (lines "
                        f"{', '.join(map(str, lines))}); a good film shows one such picture at most {SAME_MAX} times")
    # the same person doing the same in the same place again, or the same second person doing the same with them
    # (one "with" pasted into many lines); the ending has its own finding
    for i, p in enumerate(pics):
        for q in pics[:i]:
            if (q.who, q.other, q.where) != (p.who, p.other, p.where) or q.n == p.n or (p.n == last_n and
                                                                                       q.n == hook_n):
                continue
            again = _alike(q.get("does"), p.get("does")) >= WORDS_ALIKE
            pasted = bool(p.other) and _alike(q.odoes, p.odoes) >= WORDS_ALIKE
            if again or pasted:
                if p not in extra.get(p.n, []):
                    extra.setdefault(p.n, []).append(p)
                    why.setdefault(p.n, f'picture {p.k} repeats line {q.n} picture {q.k} ("{q.get("does")}")' if again
                                   else f'picture {p.k} has {p.other} do what they do in line {q.n} picture {q.k} '
                                        f'("{q.odoes}")')
                break
    out, i = [], 0
    for n in sorted(extra):
        ps = extra[n]
        steps = []
        for p in ps:
            # each picture shows another way out, so the rewrite does not make one new sameness of them all
            steps.append(f"picture {p.k} now: {_row(p.raw)} -> after: {_row(_unalike(p, pics, lead, groups, i))}")
            i += 1
        out.append(Fault("same", [n], (
            f"line {n}: {why[n]}. Change picture{'s' if len(ps) > 1 else ''} {', '.join(str(q.k) for q in ps)} "
            "(each one: a close look at the face with a mark, another thing in the hands, another person with "
            f"them, or another place). For example, {'; '.join(steps)}"), pics=[(n, q.k) for q in ps]))
    return out, most


def _spread(group: list[Pic], k: int, words: list[str], said: dict) -> list[Pic]:
    """Which k pictures of one thing over and over change: taken from the lines with most of them, so every line
    keeps the thing in one picture while it can, and a line that names the thing keeps it longest."""
    left = {n: [p for p in group if p.n == n] for n in dict.fromkeys(p.n for p in group)}

    def named(n: int) -> bool:
        return n in said and any(S.occurrences(said[n].text, w) for w in words if w)
    out: list[Pic] = []
    for _ in range(k):
        n = max(left, key=lambda m: (len(left[m]) > 1, not named(m), len(left[m]), m))
        if not left[n]:
            break
        # the line's last picture of it changes; its first keeps the thing in view
        out.append(left[n].pop())
    return sorted(out, key=lambda p: (p.n, p.k))


def _unalike(p: Pic, pics: list[Pic], lead: str, groups: set[str], i: int) -> dict:
    after = {k: v for k, v in p.raw.items() if k not in ("by", "holds", "stamp")}
    thing = p.thing
    without = f", without the {thing}" if thing else ""
    held = [q.get("holds") for q in pics if q.who == p.who and q.get("holds") and q.get("holds") != thing]
    people = sorted({w for q in pics for w in (q.who, q.other) if w and w not in (p.who, lead) and w not in groups},
                    key=lambda w: min((q.t0 > p.t0, abs(q.t0 - p.t0)) for q in pics if w in (q.who, q.other)))
    can = {"mark": True, "holds": bool(held),
           "with": bool(people) and not after.get("bubble") and p.who not in groups}
    # the i-th way, or the next one this picture can take, so neighbours do not all get one way out
    way = next(w for j in range(3) for w in [["mark", "holds", "with"][(i + j) % 3]] if can[w])
    if way == "holds":
        after["holds"] = held[0]
        after["does"] = f"<what {p.who} does with the {held[0]}>"
    elif way == "with":
        after["does"] = f"<what {p.who} does facing {people[0]}{without}>"
        after["with"] = {"who": people[0], "does": f"<what {people[0]} does to or with {p.who}>"}
    else:
        after["does"] = f"<what {p.who}'s face and hands do now{without}>"
        after.setdefault("mark", "sweat" if p.who == lead else "question")
    return after


# ------------------------------------------------------------------ inner life
def _cue(text: str) -> tuple[str, str, str, int] | None:
    for kind, pat, fld in CUES:
        m = re.search(pat, text, re.I)
        if m:
            return kind, fld, m.group(0), m.start()
    return None


def _shows_inner(n: int, mine: list[Pic], said: dict) -> bool:
    """A line shows inner life: a card, a stamp or a drawn bubble anywhere in it; a mark where its cue word falls and
    of the cue's kind (a shock on a surprise, a question on a doubt), else anywhere."""
    if any(drawable(p.get("bubble"), p.things) or p.get("card") or p.get("stamp") for p in mine):
        return True
    marked = [p for p in mine if p.get("mark") in INNER_MARKS]
    if not marked:
        return False
    c = _cue(said[n].text) if n in said else None
    if c is None or c[0] not in MARK_FITS:
        return True
    at = _pic_of(mine, n, c[3])
    return any(p is at and p.get("mark") in MARK_FITS[c[0]] for p in marked)


OWN_KINDS = tuple(c.kind for c in C.TABLE if C.own(c.kind))
OPEN_CARD_S = 3.0               # the director adds no card before this (picplan.CARD_FROM_S)


def _tool_adds(n: int, mine: list[Pic], said: dict, groups) -> bool:
    """The director adds a mark or a number card here itself: on a bare picture, a cue of its narration it can show
    or a face the picture's own words give it."""
    return any(_added(p, said) for p in mine)


def _inner(data, pics, said, groups) -> tuple[list[Fault], int, int]:
    lines = sorted({p.n for p in pics})
    have = {n for n in lines if _shows_inner(n, [p for p in pics if p.n == n], said)}
    # a line whose cue the director marks or carries on a card by itself shows it without being asked
    auto = {n for n in lines if n not in have and _tool_adds(n, [p for p in pics if p.n == n], said, groups)}
    need = math.ceil(len(lines) * INNER_SHARE)
    short = need - len(have) - len(auto)
    if short <= 0:
        return [], len(have), len(lines)
    rank = {kind: i for i, (kind, _, _) in enumerate(CUES)}
    found = []
    for n in lines:
        if n in have or n in auto or n not in said:
            continue
        c = _cue(said[n].text)
        if c:
            found.append((rank[c[0]], n, c))
    found.sort()
    chosen: list[tuple] = []
    for _, n, c in found:
        # spread over the film: no two named lines side by side while others are left
        if any(abs(n - m) <= 1 for m, _ in chosen) and len(found) - len(chosen) > short:
            continue
        chosen.append((n, c))
        if len(chosen) >= short:
            break
    out = []
    head = (f"{len(have) + len(auto)} of {len(lines)} lines show what someone thinks or feels with a bubble, mark, "
            f"card or stamp ({len(auto)} of them marked by the director itself); a good film has one on about half "
            f"its lines (at least {need} here)")
    for n, (kind, fld, word, at) in sorted(chosen):
        p = _pic_of(pics, n, at)
        if p is None:
            continue
        if fld == "bubble" and (p.other or p.who in groups or p.get("by")):
            # a bubble stands beside one person with nothing else beside them
            room = [q for q in pics if q.n == n and not (q.other or q.who in groups or q.get("by"))]
            if room:
                p = room[0]
            else:
                fld = "mark:idea" if kind == "a thought" else "mark:question"
        if fld == "stamp" and not (p.get("bubble") or p.get("thing")):
            fld = "mark:gloom"              # a stamp lies across a bubble or a thing; a refusal without one is felt
        after = dict(p.raw)
        elsewhere = [q for q in pics if q.n == n and q is not p and q.get("mark") in INNER_MARKS]
        if fld.startswith("mark") and elsewhere:
            kind += f' (the {elsewhere[0].get("mark")} mark on picture {elsewhere[0].k} is not where "{word}" falls)'
        minded = _minded(data, said[n].text, p.who, groups, _shown_things(data, pics)) if fld == "bubble" else []
        if minded:
            # the person or thing the line names is what is in mind: their own picture, nothing new drawn
            after["bubble"] = minded[0]
            add = f'"bubble": "{minded[0]}" (the {minded[0]} the line names, its own picture in the bubble)'
        elif fld == "bubble":
            after["bubble"] = f"<what {p.who} pictures here, drawn small: a person or a thing>"
            add = '"bubble": "<what is thought or said, drawn: a person or a thing>"'
        elif fld == "card":
            after["card"] = word
            add = f'"card": "{word}"'
        elif fld == "stamp":
            after["stamp"] = verdict(word)
            add = f'"stamp": "{after["stamp"]}"'
        else:
            after["mark"] = fld.split(":")[1]
            add = f'"mark": "{after["mark"]}"'
        out.append(Fault("inner", [n], (
            f'line {n}: "{said[n].text}" has {kind} ("{word}") and nothing shows it. Add {add} to picture '
            f"{p.k}. Now: {_row(p.raw)} -> after: {_row(after)}"), head, [(n, p.k)]))
    return out, len(have), len(lines)


def _one_change(faults: list[Fault]) -> None:
    """A picture two findings change gets one after: the field the inner-life finding adds goes on the other one."""
    changed = {pk for f in faults if f.kind in ("same", "alone", "ending") for pk in f.pics}
    for f in faults:
        if f.kind == "inner" and f.pics and f.pics[0] in changed:
            m = re.search(r"Add (.+?) to picture", f.text)
            f.text = f.text.split(" Now: ")[0] + (f" Picture {f.pics[0][1]} also changes above: add {m.group(1)} to "
                                                  "that after instead.")


# ------------------------------------------------------------------ the ending
def _new_in(p: Pic, h: Pic) -> bool:
    """Someone or something the hook did not show, or a feeling it did not (the reaction to how it ended)."""
    return bool((p.other and p.other != h.other) or (p.thing and p.thing != h.thing)
                or (p.get("mark") in INNER_MARKS and p.get("mark") != h.get("mark")))


def _ending(data, pics, lead) -> tuple[list[Fault], bool, list[Pic]]:
    if not pics:
        return [], False, []
    hook_n = next((ln["n"] for ln in data.get("lines") or [] if isinstance(ln, dict) and ln.get("part") == "hook"),
                  pics[0].n)
    last_n = pics[-1].n
    if last_n == hook_n:
        return [], False, []
    hook = [p for p in pics if p.n == hook_n]
    last = [p for p in pics if p.n == last_n]
    # the hook's people in the hook's place are the hook again, whatever they do, unless someone or something new is
    # in the picture (a result held up, the other side come to see)
    again = [p for p in last if any(p.key == h.key or ((p.who, p.where) == (h.who, h.where) and (
        _alike(p.get("does"), h.get("does")) >= WORDS_ALIKE or not _new_in(p, h))) for h in hook)]
    # one picture of the opening again is a bookend; ending on it, or showing nothing else, is the opening twice
    if not again or (last[-1] not in again and len(again) < len(last)):
        return [], False, again
    before = [p for p in pics if p.n < last_n and p.n != hook_n]
    end_where = next((p.where for p in reversed(before) if p.where != hook[0].where), last[0].where)
    p = last[-1]
    h = hook[0]
    after = {k: v for k, v in p.raw.items() if k == "on"}
    if h.who != lead and p.who == h.who:
        # a frame round the story (people of today at the start and the end): they react, where they stand
        after.update({"where": h.where, "who": h.who, "does": f"<how {h.who} take how it ended: what the faces and "
                                                              "hands do now>", "mark": "sparkles"})
    else:
        after.update({"where": end_where, "who": lead or p.who,
                      "does": f"<how {lead or p.who} takes how it ended: what the face and hands do>"})
        if h.get("by"):
            after["by"] = h.get("by")
    text = (f"line {last_n} (the end) shows the opening again: {h.who} at {h.where}"
            + (f" with the {h.thing}" if h.thing else "") + f" as in line {hook_n}, in {len(again)} of its "
            f"{len(last)} pictures, the last one too. The film needs to end on a picture of its own: the result (what "
            f"is different now) or someone's reaction to how it ended, not the hook's. Change its last picture "
            f"(picture {p.k}). Now: {_row(p.raw)} -> after, for example: {_row(after)}")
    return [Fault("ending", [last_n], text, pics=[(last_n, p.k)])], True, again


# ------------------------------------------------------------------ empty hands
def _empty(p: Pic) -> bool:
    w = p.get("with") if isinstance(p.get("with"), dict) else {}
    return not (p.get("holds") or p.get("touch") or w.get("holds"))


def _handable(data: dict, tid: str) -> bool:
    t = (data.get("things") or {}).get(tid)
    return isinstance(t, dict) and float(t.get("w") or 0.16) < THING_BIG and t.get("at") not in ("floor", "wall")


def _thing_for(data: dict, pics: list[Pic], p: Pic, said: dict) -> str | None:
    """A thing already declared for these hands: one this person holds elsewhere (the nearest first), else one the
    line names."""
    held = sorted((q for q in pics if q.who == p.who and q.get("holds") and q.get("holds") != p.get("by")
                   and _handable(data, q.get("holds"))), key=lambda q: abs(q.t0 - p.t0))
    if held:
        return held[0].get("holds")
    text = said[p.n].text if p.n in said else ""
    things = [(tid, t) for tid, t in (data.get("things") or {}).items()
              if isinstance(t, dict) and tid != p.get("by") and _handable(data, tid)]
    for tid, t in things:
        if any(S.occurrences(text, w) for w in [tid.replace("_", " "), *(t.get("aka") or [])] if w):
            return tid
    # the picture's own words, then a thing its line's other pictures show (the narration may not name it by its id)
    does = str(p.get("does") or "").lower()
    for tid, _ in things:
        # "the glass", not "a magnifying glass": the thing itself, not a word inside another
        if re.search(rf"\b(?:the|his|her|their|its) {re.escape(tid.replace('_', ' ').lower())}\b", does):
            return tid
    for q in pics:
        if q.n == p.n and q is not p:
            for key in ("holds", "by", "thing"):
                tid = q.get(key)
                if isinstance(tid, str) and tid != p.get("by") and _handable(data, tid):
                    return tid
    return None


def _hands(data, pics, said, groups, taken: set) -> tuple[list[Fault], float]:
    solo = [p for p in pics if p.who not in groups]
    empty = [p for p in solo if _empty(p)]
    share = len(empty) / len(solo) if solo else 0.0
    if share <= EMPTY_MAX + 1e-9 or len(solo) < EMPTY_FROM:
        return [], share
    k = min(EMPTY_NAMES, max(1, math.ceil(len(empty) - EMPTY_TO * len(solo))))
    picks: list[tuple[Pic, str]] = []
    for p in sorted(empty, key=lambda q: (bool(q.get("bubble")), (q.n, q.k) in taken, q.n, q.k)):
        thing = _thing_for(data, pics, p, said)
        # never a thing that would then show one person with it in one place once too often
        key = (p.who, p.other, p.get("by") or thing, p.where)
        again = sum(1 for q, t in picks if (q.who, q.other, q.get("by") or t, q.where) == key)
        if thing and not p.get("by") and sum(1 for q in pics if q.key == key) + again + 1 > SAME_MAX:
            continue
        if thing and (p.n, p.k) not in taken and all(abs(p.n - q.n) > 1 for q, _ in picks):
            picks.append((p, thing))
        if len(picks) >= k:
            break
    head = (f"{len(empty)} of {len(solo)} pictures of one person have empty hands ({share:.0%}); a good film keeps "
            f"it under {EMPTY_MAX:.0%}: things change hands, are shown, used and held")
    out = []
    for p, thing in sorted(picks, key=lambda x: (x[0].n, x[0].k)):
        after = {k: v for k, v in p.raw.items() if k != "bubble"}
        after["holds"] = thing
        after["does"] = f"<what {p.who} does with the {thing}: shows it, grips it, turns it over, holds it out>"
        out.append(Fault("hands", [p.n], (f"line {p.n} picture {p.k}: {p.who}'s hands are empty. Put the {thing} "
                                          f"(already in things) in them. Now: {_row(p.raw)} -> after: {_row(after)}"),
                         head, [(p.n, p.k)]))
    return out, share


# ------------------------------------------------------------------ long stretches with nothing felt
def _added(p: Pic, said: dict) -> bool:
    """The director adds a mark or a card on this bare picture itself: a cue of its narration it can show, or a
    face its own words give it."""
    if any(p.get(k) for k in ("mark", "card", "bubble", "stamp")) or (p.other and p.get("touch")) \
            or p.t1 - p.t0 < 0.8 or p.t0 < 1.0:
        return False
    v = said.get(p.n)
    c = C.find(v.text[p.at:_end_at(p, v)], OWN_KINDS) if v else None
    if c is not None:
        return not (C.own(c.kind) == "card" and (not C.card_text(c.word) or p.t0 < OPEN_CARD_S))
    return bool(C.in_does(str(p.get("does") or "")) or C.in_does(p.odoes))


def _end_at(p: Pic, v) -> int:
    """Where a picture's narration ends in its line: the next picture's word, else the line's end."""
    if p.t1 >= v.t1 - 1e-6:
        return len(v.text)
    return next((i for i in range(p.at, len(v.text)) if v.at_char(i) >= p.t1 - 1e-6), len(v.text))


def _shown_things(data: dict, pics: list[Pic]) -> list[str]:
    """Things that have a picture of their own (held, or drawn beside someone in two pictures or more), so a bubble
    of one draws nothing new; the most shown first."""
    uses: dict[str, int] = {}
    held = set()
    for p in pics:
        w = p.get("with") if isinstance(p.get("with"), dict) else {}
        for tid in (p.get("holds"), w.get("holds")):
            if isinstance(tid, str):
                held.add(tid)
                uses[tid] = uses.get(tid, 0) + 1
        for key in ("by", "thing"):
            if isinstance(p.get(key), str):
                uses[p.get(key)] = uses.get(p.get(key), 0) + 1
    things = data.get("things") or {}
    return sorted((t for t in uses if t in things and (t in held or uses[t] >= 2)), key=lambda t: -uses[t])


def _thing_words(data: dict, tid: str) -> list[str]:
    t = (data.get("things") or {}).get(tid) or {}
    return [w for w in [tid.replace("_", " "), *(t.get("aka") or [])] if isinstance(w, str) and w]


def _quiet(data, pics, said, groups) -> list[Fault]:
    """A stretch over QUIET_S with no bubble, mark, card or stamp, the director's own counted: the picture in its
    middle gets one, made from that picture and a thing the film already draws."""
    film = max((p.t1 for p in pics), default=0.0)
    times = sorted({0.0, film} | {p.t0 for p in pics if p.inner or _added(p, said)})
    out = []
    shown = _shown_things(data, pics)
    for a, b in zip(times, times[1:]):
        if b - a <= QUIET_S + 1e-6:
            continue
        inside = [p for p in pics if a < p.t0 < b]
        if not inside:
            continue
        mid = (a + b) / 2
        alone = [p for p in inside if not p.other and p.who not in groups and not p.get("by") and not p.get("thing")]
        # a refusal said over a bubble or a thing in the place takes a stamp there first
        stamps = [p for p in inside if (p.get("thing") or p.get("bubble"))
                  and C.find(said[p.n].text if p.n in said else "", ("a refusal",))]
        p = min(stamps or alone or inside, key=lambda q: abs((q.t0 + q.t1) / 2 - mid))
        text = said[p.n].text if p.n in said else ""
        # a thing in a bubble only where the line names it: any other thing has nothing to do with the line
        named = _minded(data, text, p.who, groups, shown) or \
            [tid for tid in shown if any(S.occurrences(text, w) for w in _thing_words(data, tid))]
        after = dict(p.raw)
        refusal = C.find(text, ("a refusal",))
        if refusal and (p.get("thing") or p.get("bubble")):
            after["stamp"] = verdict(refusal.word)
            add = f'"stamp": "{after["stamp"]}" across the {"bubble" if p.get("bubble") else "thing"}'
        elif p in alone and named:
            tid = named[0]
            after["bubble"] = tid
            add = (f'"bubble": "{tid}" (an id of things or cast in a bubble shows its own picture there, so nothing '
                   f"new is drawn: what {p.who} has in mind)")
        else:
            after["mark"] = "question" if C.find(text, ("a doubt",)) else "exclaim"
            add = f'"mark": "{after["mark"]}"'
        out.append(Fault("quiet", [p.n], (
            f"line {p.n}: nothing shows what anyone thinks or feels from {a:.1f} to {b:.1f} s ({b - a:.0f} s, counting "
            f"the marks the director adds; a good film shows one every 4 s or so and never goes {QUIET_S:.0f} s "
            f"without). Add {add} to picture {p.k}. Now: {_row(p.raw)} -> after: {_row(after)}"), pics=[(p.n, p.k)]))
    return out


# ------------------------------------------------------------------ a thing the narration names with no word for it
HAN_STOP = set("的了在是把给和说就也又都还而被从向对跟与这那个着过得地很才再却便即并一他她它们我你有没不要来去上下里")


def _aka(data, pics, said) -> list[Fault]:
    """A thing with no "aka" whose pictures' lines keep saying one word the other lines rarely do (narration in
    Chinese names it in its own words, never by its id): the word to add, so the director knows when a line says
    it."""
    things = data.get("things") or {}
    texts = {n: v.text for n, v in said.items()}
    if not any(re.search(r"[㐀-鿿]", x) for x in texts.values()):
        return []
    taken = {w for c in (data.get("cast") or {}).values() if isinstance(c, dict)
             for w in [c.get("name"), c.get("role"), *(c.get("aka") or [])] if isinstance(w, str) and w}
    taken |= {w for t in things.values() if isinstance(t, dict) for w in t.get("aka") or [] if isinstance(w, str)}
    grams: dict[str, set[int]] = {}
    for n, x in texts.items():
        for size in (2, 3):
            for i in range(len(x) - size + 1):
                g = x[i:i + size]
                if re.fullmatch(r"[㐀-鿿]+", g) and not set(g) & HAN_STOP and not any(g in w or w in g for w in taken):
                    grams.setdefault(g, set()).add(n)
    out = []
    for tid, t in things.items():
        if not isinstance(t, dict) or t.get("aka"):
            continue
        showing = [p for p in pics if p.thing == tid or p.get("thing") == tid
                   or (isinstance(p.get("with"), dict) and p.get("with").get("holds") == tid)]
        mine = {p.n for p in showing}
        # said while a picture shows it, in two lines or more: a word for the thing, not one near it
        under = [said[p.n].text[p.at:_end_at(p, said[p.n])] for p in showing if p.n in said]
        first, last = min(texts, default=None), max(texts, default=None)
        best = None
        for g, ns in grams.items():
            if first in ns and first not in mine:
                continue            # a word of the hook makes the thing the film's subject, seen at its end
            hit, miss = len(ns & mine), len(ns - mine)
            seen = {p.n for p, u in zip([q for q in showing if q.n in said], under) if g in u}
            # a word only the opening and the close say is the film's frame ("the waste stone"), not a name
            if not seen - {first, last}:
                continue
            if hit >= 2 and hit > miss and len(seen) >= 2 and (best is None or (hit - miss, len(g)) > best[0]):
                best = ((hit - miss, len(g)), g, sorted(ns & mine))
        if best is None:
            continue
        _, word, lines = best
        out.append(Fault("aka", [lines[0]], (
            f'things.{tid} has no "aka", but lines {", ".join(map(str, lines))}, whose pictures show the {tid}, name it '
            f'"{word}": add "aka": ["{word}"] to things.{tid}, so the director knows when a line says it (a tall '
            "thing is shown whole there and a cut waits for the word); no picture needs to change."),
            pics=[]))
    return out


# ------------------------------------------------------------------ a state the narration says, not drawn
# (narration words, words the thing's look must have, the words to add): a thing standing in the place is drawn from
# its look alone, so "lies" in the line and an upright drawing tell two stories
STATES = (
    (r"躺着|躺在|横躺|横在地|平躺|倒在地|\b(?:lying|lies|lay)\b", r"\b(?:lying|lies|lay|on its side|flat|toppled)\b|"
     r"躺", "lying on its side"),
    (r"碎了|摔碎|裂开|裂了|断成|破成|\b(?:broken|cracked|shattered|smashed)\b",
     r"\b(?:broken|cracked|shattered|smashed|split|in pieces)\b", "broken"),
    (r"巨石|巨大|庞大|硕大|\b(?:huge|enormous|giant|massive)\b",
     r"\b(?:huge|enormous|giant|massive|towering|taller than)\b", "huge"),
    (r"小小的|一小(?:块|堆|张|片)|\b(?:tiny)\b", r"\b(?:small|tiny|little)\b", "small"),
    (r"盖着|蒙着|罩着|裹着|\b(?:covered|wrapped)\b", r"\b(?:covered|wrapped|under a)\b", "covered with a cloth"),
)


FIGURATIVE = re.compile(r"[他她它]|压力|梦|心|希望|打击|影响|代价|损失|麻烦|问题|名声|野心|意义|消息|\b(?:he|she|him|her|"
                        r"his|they|them|dream|hope|heart|mind|pressure)\b", re.I)


def _clause(text: str, at: int) -> tuple[int, int]:
    a = max((m.end() for m in re.finditer(r"[，。！？；、,.!?;—]", text[:at])), default=0)
    m = re.search(r"[，。！？；、,.!?;—]", text[at:])
    return a, at + m.start() if m else len(text)


def _states(data, pics, said) -> list[Fault]:
    """A thing standing in the place under a line that says it lies, is broken, huge, small or covered, whose look
    says nothing of it: the words to add to its look."""
    things = data.get("things") or {}
    names = [w for ns in _names(data).values() for w in ns]
    out, seen = [], set()
    for n, v in sorted(said.items()):
        for pat, has, add in STATES:
            for m in re.finditer(pat, v.text, re.I):
                a, b = _clause(v.text, m.start())
                clause = v.text[a:b]
                if any(S.occurrences(clause, w) for w in names):
                    continue            # said of a person
                # the things standing in the place while the clause is said (not held: a held one is drawn in the pose)
                shown = {p.get(k) for p in pics if p.n == n and p.at <= b and (p.t1 > v.at_char(a) or p.k == 1)
                         for k in ("by", "thing") if isinstance(p.get(k), str) and p.get(k) in things}
                named = [t for t in shown if any(S.occurrences(clause, w) for w in _thing_words(data, t))]
                # the only thing on screen, unless the clause is said of someone or of something no one draws
                hit = named or (sorted(shown) if len(shown) == 1 and not FIGURATIVE.search(clause) else [])
                for tid in hit:
                    look = str((things.get(tid) or {}).get("what") or "")
                    if (tid, add) in seen or re.search(has, look, re.I):
                        continue
                    seen.add((tid, add))
                    after = f"{look.rstrip(' .')}, {add}" if look else add
                    elsewhere = sorted({p.n for p in pics if p.n != n and tid in (p.get("by"), p.get("thing"))})
                    if elsewhere:
                        # other lines show it as it is there: this line gets a thing of its own
                        new = f"{tid}_{add.split()[0]}"[:24]
                        entry = {"what": after, **{k: things[tid][k] for k in ("w", "at") if k in things[tid]}}
                        mine = [p for p in pics if p.n == n and tid in (p.get("by"), p.get("thing"))]
                        steps = "; ".join(f"picture {p.k} now: {_row(p.raw)} -> after: "
                                          + _row({k: (new if v == tid and k in ('by', 'thing') else v)
                                                  for k, v in p.raw.items()}) for p in mine)
                        out.append(Fault("state", [n], (
                            f'line {n} says "{m.group(0)}" of the {tid} ("{clause}"), but things.{tid} is drawn from '
                            f'"{look}", which says nothing of it, and lines {", ".join(map(str, elsewhere))} show it '
                            f'as it is there. Give line {n} a thing of its own: add "{new}": '
                            f"{json.dumps(entry, ensure_ascii=False)} to things, and in line {n}: {steps}"),
                            pics=[(p.n, p.k) for p in mine]))
                        continue
                    out.append(Fault("state", [n], (
                        f'line {n} says "{m.group(0)}" of the {tid} ("{clause}"), but things.{tid} is drawn from '
                        f'"{look}", which says nothing of it, so its picture shows something else. Add "{add}" to '
                        f'its look: "what": "{after}"; no picture needs to change.'), pics=[]))
    return out


# ------------------------------------------------------------------ one gesture over and over, or none
# the good film's plan: no one gesture on more than 2 pictures of one person (holding things aside); a weak one wipes
# its brow, dust or rain off on 5 of 28
GESTURE_MAX = 3
POSE_NAMES = 2                  # at most this many pictures named at once
CARRY = {"hold", "grip", "carry", "clutch", "have", "be", "stand", "is", "are", "with", "chin", "head", "eye", "one",
         "both", "his", "her", "their", "the", "a", "an", "then", "lip", "mouth",
         # the face is no gesture
         "eyebrow", "brow", "jaw", "eye", "face", "smile", "grin", "frown", "cheek", "nose"}
IDLE = re.compile(r"\b(?:arms? (?:hanging )?(?:limp )?at (?:his|her|their) sides?|stands? (?:still|there|quietly|"
                  r"idly)|just stands|does nothing|looks on)\b", re.I)
# a narration word and the act it shows, for an example taken from the line itself
ACTS_ZH = (("凿", "chips at it with short blows"), ("扛", "heaves it onto one shoulder"), ("搬", "heaves it up"),
           ("摇头", "shakes his head, waving one hand"), ("商量", "argues, counting points on his fingers"),
           ("指", "points hard, arm straight out"), ("写", "writes fast, bent over the page"),
           ("读", "reads it aloud, one finger on the line"), ("递", "holds it out with both hands"),
           ("抢", "snatches it and hugs it close"), ("扔", "flings it away"), ("推", "shoves it with both hands"),
           ("拉", "hauls on it, leaning back"), ("举", "lifts it high over his head"), ("跑", "runs, arms pumping"),
           ("敲", "knocks on it with one knuckle"), ("数", "counts on his fingers"), ("等", "taps one foot, waiting"),
           ("看", "leans in close to look, hands on his knees"), ("喊", "shouts, hands cupped round his mouth"),
           ("笑", "laughs, head thrown back"), ("哭", "wipes a tear away"), ("量", "measures it with outstretched arms"),
           ("要了", "slaps one hand on it: his now"), ("动了手", "swings the mallet up to strike"),
           ("退", "pushes it back across the table"), ("排队", "shuffles forward in a line"))
_ACTS_EN = re.compile(r"\b(?:carves?|chips?|lifts?|throws?|pushes?|pulls?|points?|writes?|reads?|hands?|grabs?|runs?|"
                      r"knocks?|counts?|shouts?|laughs?|argues?|measures?|climbs?)\b", re.I)


# words in which an act's character is no act: 拉斐尔 is a name, 无数 "countless", 推测 "guess"
NOT_ACTS = ("拉斐尔", "无数", "数百", "数千", "数万", "数十", "多数", "少数", "数字", "数据", "次数", "举世", "举行",
            "举办", "选举", "一举", "推测", "推出", "推荐", "推动", "推翻", "大量", "力量", "数量", "重量", "质量",
            "产量", "尽量", "看起来", "看来", "看似", "好看", "看法", "指出", "指望", "手指", "指定", "退休", "等等",
            "平等", "等级", "相等", "笑话", "读者", "凿子")


def _lemma(w: str) -> str:
    w = w.lower()
    for end, to in (("ies", "y"), ("ing", ""), ("es", ""), ("s", "")):
        if w.endswith(end) and len(w) - len(end) >= 3:
            w = w[:-len(end)] + to
            if end == "ing" and len(w) >= 4 and w[-1] == w[-2] and w[-1] not in "lsfz":
                w = w[:-1]              # grinning -> grin
            break
    return {"wip": "wipe", "shak": "shake", "plac": "place", "rais": "raise", "star": "stare"}.get(w, w)


def _gestures(does: str) -> set[str]:
    """The heads of a picture's clauses: its first word and each word after a comma or "and"."""
    heads = re.findall(r"(?:^|,\s*|\band\s+|\bthen\s+)([a-z]{3,})", str(does or "").lower())
    return {_lemma(w) for w in heads} - CARRY


def _act_of(text: str, others=()) -> tuple[str, str] | None:
    """The line's first act word: never one inside a longer word that is no act, nor one whose clause names
    someone in `others` before it (they do it, not this picture's person)."""
    hits = []
    for word, act in ACTS_ZH:
        for i in S.occurrences(text, word) if re.search(r"[㐀-鿿]", word) else []:
            if any(text[j:j + len(nw)] == nw for nw in NOT_ACTS if word in nw
                   for j in range(max(0, i - len(nw) + 1), i + 1)):
                continue
            hits.append((i, -len(word), word, act))
    m = _ACTS_EN.search(text)
    if m:
        hits.append((m.start(), 0, m.group(0), f"{m.group(0).lower()} it, the whole body in it"))
    for i, _, word, act in sorted(hits):
        a, _ = _clause(text, i)
        if any(S.occurrences(text[a:i], w) for w in others if w):
            continue
        return word, act
    return None


# acts done with a tool: the tool the person holds elsewhere stays in the hand
TOOL_ACTS = {"凿": "swings the {tool}{at} in short, hard blows", "敲": "raps the {tool}{at}, hard",
             "动了手": "swings the {tool} up to strike"}


def _tool_of(data: dict, pics: list[Pic], who: str) -> str | None:
    """The thing this person holds most often, when it fits in the hands."""
    held: dict[str, int] = {}
    for q in pics:
        t = q.get("holds")
        if q.who == who and isinstance(t, str) and _handable(data, t):
            held[t] = held.get(t, 0) + 1
    return max(held, key=held.get) if held else None


def _over_same(pics: list[Pic], p: Pic, after: dict) -> bool:
    """Whether `after` would make one person with one thing in one place more than SAME_MAX pictures."""
    thing = after.get("by") or after.get("holds")
    if not thing:
        return False
    key = (p.who, p.other, thing, p.where)
    return sum(1 for q in pics if q is not p and q.key == key) + 1 > SAME_MAX


def _poses(data, pics, said, groups, taken: set) -> list[Fault]:
    """A person doing one gesture on more than GESTURE_MAX pictures, a picture standing idle, or a picture doing
    what the one before it of the same person did: the later ones, each with an act its own line says."""
    out: list[Fault] = []
    why: dict[int, str] = {}
    for who in dict.fromkeys(p.who for p in pics if p.who not in groups):
        mine = [p for p in pics if p.who == who]
        uses: dict[str, list[Pic]] = {}
        for p in mine:
            for g in _gestures(p.get("does")):
                uses.setdefault(g, []).append(p)
        for g, ps in uses.items():
            if len(ps) > GESTURE_MAX:
                for p in ps[GESTURE_MAX:]:
                    why.setdefault(id(p), f'{who} does "{g}" on {len(ps)} pictures (lines '
                                          f'{", ".join(str(q.n) for q in ps)}); a good film keeps one gesture to '
                                          f"{GESTURE_MAX - 1} or so")
        for q, p in zip(mine, mine[1:]):
            if not p.other and pics.index(p) == pics.index(q) + 1 and _alike(q.get("does"), p.get("does")) >= 0.5:
                why.setdefault(id(p), f'it does what the picture before it does ("{q.get("does")}")')
        for p in mine:
            if IDLE.search(str(p.get("does") or "")) and not (p.get("holds") or p.other):
                why.setdefault(id(p), f'"{IDLE.search(p.get("does")).group(0)}" is no act')
    head = "pictures that repeat a gesture or stand idle; a good film gives each picture its own act"
    for p in pics:
        if id(p) not in why or (p.n, p.k) in taken or len(out) >= POSE_NAMES:
            continue
        v = said.get(p.n)
        others = [w for cid, ns in _names(data).items() if cid != p.who for w in ns]
        got = _act_of(v.text, others) if v else None
        if got is None:
            continue
        word, act = got
        after = dict(p.raw)
        tool = _tool_of(data, pics, p.who)
        if re.search(r"\bit\b", act):
            # "it" is a thing of the picture or its line, held for a hand's act, else drawn beside
            hand = re.match(r"(?:heaves|holds|lifts|flings|snatches|shoves)\b", act)
            tid = p.get("holds") if hand else p.get("by") or p.get("thing")
            near = [q.get(k) for q in pics if q.n == p.n for k in (("holds",) if hand else ("by", "thing"))]
            tid = tid or next((t for t in near if isinstance(t, str)), None)
            if not tid or (hand and not _handable(data, tid)) or (not hand and (p.get("holds") == tid or p.other)):
                continue
            after["holds" if hand else "by"] = tid
            if word in TOOL_ACTS and tool and not hand:
                # a hand's work keeps its tool in the hand
                after.setdefault("holds", tool)
                act = TOOL_ACTS[word].format(tool=tool.replace("_", " "), at=f" at the {tid.replace('_', ' ')}")
            if _over_same(pics, p, after):
                # the thing added would show this picture once too often: the tool alone, or no example
                after = {k: v2 for k, v2 in p.raw.items() if k not in ("by", "holds")}
                if not (word in TOOL_ACTS and tool):
                    continue
                after["holds"] = tool
                act = TOOL_ACTS[word].format(tool=tool.replace("_", " "), at="")
                if _over_same(pics, p, after):
                    continue
            act = re.sub(r"\bit\b", f"the {tid.replace('_', ' ')}", act)
        named = [t for t in (data.get("things") or {}) if re.search(rf"\b{re.escape(t.replace('_', ' '))}\b", act)
                 and t not in (after.get("holds"), after.get("by"))]
        if named:
            # an act naming a thing draws it in the hands, or gives no example
            if after.get("holds") or not _handable(data, named[0]):
                continue
            after["holds"] = named[0]
            if _over_same(pics, p, after):
                continue
        c = (data.get("cast") or {}).get(p.who) or {}
        her = re.search(r"\b(?:woman|girl|lady|she|her|mother|wife|queen)\b", str(c.get("who") or ""), re.I)
        after["does"] = act.replace("his", "her") if her else act
        out.append(Fault("pose", [p.n], (
            f'line {p.n} picture {p.k}: {why[id(p)]}. The line says "{word}" ("{v.text}"): show that. Now: '
            f"{_row(p.raw)} -> after, for example: {_row(after)}"), head, [(p.n, p.k)]))
    return out


# ------------------------------------------------------------------ what only the screenplay can fill
SUGGEST_KINDS = ("a thought", "a rumour", "a refusal")
# a line that says what someone thinks, fears, wants, hears or says
MIND = re.compile(r"想|觉得|以为|心里|梦|怕|担心|盼|听说|听到|据说|说|\b(?:thinks?|thought|fears?|wants?|hears?|heard|"
                  r"says?|said|dreams?|hopes?|wonders?)\b", re.I)


def _minded(data: dict, text: str, who: str, groups: set[str], shown=()) -> list[str]:
    """Who or what a line that says someone thinks, fears, wants, hears or says names: people of the cast other
    than the thinker, then things with a picture of their own."""
    m = MIND.search(text)
    if not m:
        return []
    text = text[m.end():]               # what is thought or said comes after the word for it
    people = [cid for cid, ns in _names(data).items() if cid != who and cid not in groups
              and any(S.occurrences(text, w) for w in ns)]
    return people + [tid for tid in shown if any(S.occurrences(text, w) for w in _thing_words(data, tid))]


def _suggest(data, pics, said, groups, named: set[int]) -> list[str]:
    """A bubble or a stamp where a line thinks, hears or refuses and shows none: what is in it only the screenplay
    can say, so it is offered, not asked; the tool draws marks and number cards itself."""
    out = []
    shown = _shown_things(data, pics)
    for n in sorted({p.n for p in pics}):
        mine = [p for p in pics if p.n == n]
        if n in named or n not in said or any(p.get("bubble") or p.get("stamp") for p in mine):
            continue
        room = [q for q in mine if not (q.other or q.who in groups or q.get("by"))]
        m = MIND.search(said[n].text)
        ids = [i for q in room for i in _minded(data, said[n].text, q.who, groups, shown)]
        if m and ids:
            p = _pic_of(room, n, m.start()) or room[0]
            tid = next(i for i in _minded(data, said[n].text, p.who, groups, shown) or ids)
            out.append(f'line {n} picture {p.k} ("{m.group(0)}"): may take "bubble": "{tid}" (the {tid} the line '
                       f"names, in {p.who}'s mind: its own picture in the bubble, nothing new drawn)")
            continue
        c = C.find(said[n].text, SUGGEST_KINDS)
        if c is None:
            continue
        p = _pic_of(pics, n, c.at)
        if p is None:
            continue
        # a stamp lies across the picture's bubble or a thing seen in the place, never across one in the hands
        if c.device == "stamp" and (p.get("thing") or p.get("bubble")):
            add = f'"stamp": "{verdict(c.word)}"'
        else:
            room = [q for q in mine if not (q.other or q.who in groups or q.get("by"))]
            p = p if p in room else (room[0] if room else None)
            if p is None:
                continue
            add = f'"bubble": "<what {p.who} pictures here, drawn small: a person or a thing>"'
        out.append(f'line {n} picture {p.k} ("{c.word}", {c.kind}): may take {add}')
    return out


def measure(data: dict, lines=None) -> Measured:
    pics, said = pictures(data, lines)
    lead = _lead(data, pics)
    groups = _groups(data)
    film = max((p.t1 for p in pics), default=0.0)
    m = Measured(lead, film, len(pics), 0.0)
    if not pics or not lead:
        return m
    shared = [p for p in pics if p.other or p.who in groups or p.get("touch")]
    m.shared = len(shared) / len(pics)
    alone, longest = _alone(data, pics, said, lead, groups)
    names = _names(data)
    m.lone = sum(p.t1 - p.t0 for p in pics if p.who == lead and lead not in groups
                 and not _company(p, names)) / film if film else 0.0
    m.alone_s, m.alone_from = longest[0], (longest[1], longest[2])
    ending, m.ending_repeats, again = _ending(data, pics, lead)
    hook_n = next((ln["n"] for ln in data.get("lines") or [] if isinstance(ln, dict) and ln.get("part") == "hook"),
                  pics[0].n)
    things = {tid: [tid.replace("_", " "), *(t.get("aka") or [])] for tid, t in (data.get("things") or {}).items()
              if isinstance(t, dict)}
    same, m.same_most = _same(pics, pics[-1].n, hook_n, lead, {id(p) for p in again}, groups, said, things)
    inner, m.inner_lines, m.lines = _inner(data, pics, said, groups)
    taken = {pk for f in alone + same + inner + ending for pk in f.pics}
    hands, m.empty_hands = _hands(data, pics, said, groups, taken)
    taken |= {pk for f in hands for pk in f.pics}
    quiet = [f for f in _quiet(data, pics, said, groups) if f.pics[0] not in taken]
    taken |= {pk for f in quiet for pk in f.pics}
    poses = _poses(data, pics, said, groups, taken)
    m.faults = (alone + same + inner + ending + hands + quiet + poses + _aka(data, pics, said)
                + _states(data, pics, said))
    m.suggest = _suggest(data, pics, said, groups, {n for f in inner for n in f.lines})
    _one_change(m.faults)
    return m


def flagged(faults: list[Fault]) -> dict[str, list[str]]:
    """The lines the findings name, each with its kinds."""
    out: dict[str, list[str]] = {}
    for f in faults:
        for n in f.lines:
            out.setdefault(str(n), [])
            if f.kind not in out[str(n)]:
                out[str(n)].append(f.kind)
    return out

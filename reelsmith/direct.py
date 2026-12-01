"""The screenplay (screenplay.json) and the automatic director. The agent writes, per narration line, who is there,
where, what each person visibly does (an act of the table, or any action in plain words) and how the line follows the
one before; this module checks that the plot holds together, then stages it as a complete story.json: scenes,
positions, a pose drawn for every acted moment (a thing in use drawn in the hands), cuts, entrances and exits, marks
and sounds, fixing what the story rules would refuse by itself.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal, Optional, Union

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from . import document as D
from . import picplan as P
from . import story as S
from .workspace import rules_for

SCRIPT_FILE = "screenplay.json"
PARTS = ("hook", "who", "want", "obstacle", "turn", "outcome", "close")
PART_SAYS = {"hook": "the opening line that makes the viewer stay", "who": "the line that says who the lead is",
             "want": "what the lead wants or sets out to do", "obstacle": "what stands in the way",
             "turn": "the moment things change", "outcome": "how it ends", "close": "the last line: what it meant"}
LINKS = ("so", "but", "then", "because", "meanwhile", "back")
STAGE_MAX = 3                   # people on stage at once
CUT_MIN_S = 1.2                 # no two cuts closer than this
SAME_FRAME_S = 4.0              # no framing held longer than this
SAY_MAX_S = 4.2                 # a line's card stays at most this long
REACT_S = 1.8                   # a new drawn moment at least this often
ACT_EVERY_S = 4.0               # a line this long needs another act
FREE_MAX = 80                   # characters of an act in plain words
HAND_S = 0.9                    # from holding a thing out to the other person holding it
DRAW_SPARE = 15                 # drawing tries a picture plan leaves for redraws (at most a quarter of those left)
REACT_NEW_LEAD, REACT_NEW = 5, 3    # undrawn reaction drawings a film may ask for, per person
WHEN = re.compile(r"\d|\b(?:earlier|before|ago|years?|months?|days?|once|back then|when|until|since)\b|"
                  r"年|月|那时|当年|当初|之前|以前|起初|原来|早在|那天|那年|回到|前", re.I)
# words that take the story back in time (a bare year or "two years" does not)
BACK_WORDS = re.compile(r"\b(?:ago|earlier|back then|years? before|months? before|before that|at first|"
                        r"long before)\b|年前|月前|天前|当年|那时|那年|当初|早在|起初|此前|之前|以前|回到", re.I)
OPPOSE = {"stop", "grab", "push", "argue", "take", "turn_away"}     # acts that stand in someone's way
OPPOSE_LEAD = {"argue", "push", "stop", "grab"}                     # the lead fighting someone


@dataclass(frozen=True)
class Act:
    poses: tuple[str, ...]          # catalogue poses, best first; () keeps the pose the person has
    shows: str
    to: str = ""                    # what "to" may name: person, thing, place, any
    reply: tuple[str, ...] = ()     # the pose a person acted on answers with
    move: str = ""                  # walk, leave
    thing: bool = False             # the named thing is in the actor's hand
    close: str = ""                 # thing or actor: the picture cuts closer
    sound: str = ""
    mark: str = ""


ACTS: dict[str, Act] = {
    "stand": Act(("neutral", "hands_hips"), "stands at ease"),
    "talk": Act(("explain", "point_up", "count"), "talks, an open hand out", "person", ("think",)),
    "point": Act(("point_side", "point_up"), "points at someone or something", "any", ("surprised",)),
    "walk": Act((), "walks to someone or to a side; walks in when not on stage yet", "place", move="walk"),
    "run": Act((), "runs to someone, or off when no one is named", "place", move="run", sound="whoosh"),
    "enter": Act((), "walks in", "place", move="walk"),
    "leave": Act((), "walks out", "place", move="leave"),
    "give": Act(("give", "carry"), "holds the thing out; it goes to the hand of the one named", "person", ("take",),
                thing=True, close="thing", sound="pop"),
    "take": Act(("take", "carry"), "takes the thing from someone or from the floor", "any", ("give",), thing=True,
                close="thing", sound="pop"),
    "hold_up": Act(("hold_up", "cradle", "carry"), "holds the thing up to show it", thing=True, close="thing",
                   sound="ding"),
    "read": Act(("read", "peer"), "reads the thing in the hands", thing=True, close="thing"),
    "write": Act(("write",), "writes on the thing", thing=True, close="thing", sound="tick"),
    "bow": Act(("bow", "clasp"), "bows to someone", "person", ("smug",)),
    "kneel": Act(("kneel", "crouch"), "kneels before someone", "person", ("smug",)),
    "sit": Act(("sit",), "sits on the ground"),
    "look_far": Act(("shield_eyes", "look_up"), "looks far off"),
    "turn_away": Act(("back", "turn"), "turns the back on someone", "person", ("sad",)),
    "stop": Act(("stop", "cross_x"), "holds a palm out: stop; blocks the way", "person", ("recoil", "surprised"),
                close="actor", sound="thump"),
    "grab": Act(("grab", "push"), "seizes someone or something", "any", ("scared", "recoil"), sound="whoosh"),
    "push": Act(("push",), "pushes someone away", "person", ("recoil",), sound="thump"),
    "argue": Act(("argue", "angry", "nope"), "argues, jabbing a finger", "person", ("worried", "recoil")),
    "cheer": Act(("celebrate", "excited"), "cheers, arms up", sound="chime"),
    "laugh": Act(("laugh", "big_smile"), "laughs"),
    "cry": Act(("cry", "sad"), "cries"),
    "think": Act(("think", "confused"), "thinks, hand on chin", mark="question"),
    "shock": Act(("shock", "recoil"), "jumps in shock", close="actor", mark="exclaim"),
    "wait": Act(("worried", "bored"), "waits"),
}
HIDDEN = {"use", "toward", "do"}                                    # staging of free acts only
ACTS.update({
    "use": Act((), "uses the thing in the hands", "any", thing=True, close="thing"),
    "toward": Act((), "does something to someone", "any"),
    "do": Act((), "does something"),
})
TABLE = tuple(k for k in ACTS if k not in HIDDEN)
# how a pose drawn for a person using a thing shows it; {thing} names it (the prompt describes it once)
DRAW = {"give": "turned to the right and leaning forward, holding {thing} out at arm's length in both hands toward "
                "someone at the right",
        "hold": "standing turned a little to the right, holding {thing} close against the chest in both hands",
        "hold_up": "holding {thing} up in both hands at face height for everyone to see, chin up",
        "read": "holding {thing} open in both hands at chest height, the head bent reading it",
        "write": "holding {thing} at chest height in one hand and writing on it with a pen in the other, head bent",
        "take": "standing turned a little to the right, holding {thing} close against the chest in both hands",
        "grab": "standing turned a little to the right, holding {thing} close against the chest in both hands"}
MOVE_S = 0.9                    # a moving act in plain words shows its drawing this long before it moves
# a free act is staged like the first table act whose words it uses
LIKE = [("leave", r"\b(?:leaves?|exits?|(?:walks?|goes|storms?|hurr(?:y|ies)|rush(?:es)?|steps?) (?:out|off|away))\b|"
                  r"离开|走出|出门|离去"),
        ("enter", r"\b(?:enters?|comes? in|walks? in|arrives?)\b|进来|走进|来到|赶到|进门"),
        ("run", r"\b(?:runs?|flees?|rush(?:es)?|dash(?:es)?)\b|跑|逃|冲"),
        ("give", r"\b(?:gives?|hands? over|pass(?:es)?|offers?)\b|交给|递给|交出|递"),
        ("grab", r"\b(?:grabs?|seizes?|snatch(?:es)?|arrests?|catch(?:es)?|handcuffs?)\b|抓|抢|逮"),
        ("take", r"\b(?:takes?|receives?|picks? up)\b|拿走|接过|带走|拿起"),
        ("push", r"\b(?:push(?:es)?|shoves?)\b|推"),
        ("stop", r"\b(?:stops?|blocks?)\b|拦|阻止|挡住"),
        ("argue", r"\b(?:argues?|shouts?|yells?|scolds?)\b|争|吵|骂|喊"),
        ("write", r"\bwrites?\b|写"),
        ("read", r"\breads?\b|读|念"),
        ("hold_up", r"\b(?:shows?|holds? up|raises?|lifts?)\b|举起|展示|亮出"),
        ("bow", r"\bbows?\b|鞠躬"),
        ("kneel", r"\bkneels?\b|跪"),
        ("sit", r"\b(?:sits?|lies|lie down|sleeps?)\b|坐|躺|睡"),
        ("walk", r"\b(?:walks?|goes|steps?)\b|走向|走到"),
        ("cheer", r"\b(?:cheers?|celebrates?)\b|欢呼"),
        ("laugh", r"\blaughs?\b|大笑"),
        ("cry", r"\b(?:cries|cry|weeps?|sobs?)\b|哭"),
        ("shock", r"\b(?:startles?|jumps? back)\b|吓|惊")]
PUT_AWAY = re.compile(r"\b(?:hides?|puts?|places?|drops?|stuffs?|slips?|tucks?|throws?|buries|bury|lays?|"
                      r"sets? down|stashes?|locks?|lowers?)\b|藏|放|塞|扔|丢|埋|锁", re.I)
STOP_WORDS = {"the", "a", "an", "his", "her", "their", "its", "of", "to", "in", "on", "at", "into", "with", "and",
              "him", "them", "it", "up", "from", "under", "inside", "for", "by"}
ALIASES = {"block": "stop", "say": "talk", "tell": "talk", "ask": "talk", "show": "hold_up", "hand": "give",
           "receive": "take", "seize": "grab", "arrest": "grab", "flee": "run", "go": "walk", "come": "enter",
           "exit": "leave", "celebrate": "cheer", "weep": "cry", "look": "look_far"}
FEELS: dict[str, tuple[tuple[str, ...], str]] = {
    "shock": (("shock", "surprised", "recoil"), "exclaim"), "surprised": (("surprised", "shock"), "exclaim"),
    "happy": (("big_smile", "laugh"), "sparkles"), "proud": (("smug", "hands_hips"), ""),
    "sad": (("sad", "cry"), "gloom"), "angry": (("angry", "argue"), "anger"), "scared": (("scared", "recoil"), "sweat"),
    "worried": (("worried", "clasp"), "sweat"), "think": (("think", "confused"), "question"),
    "confused": (("confused", "think"), "question"), "doubt": (("doubt", "think"), "question"),
    "relieved": (("relieved",), ""), "determined": (("determined", "hands_hips"), "resolve"),
    "love": (("clasp", "big_smile"), "hearts"), "idea": (("point_up",), "idea"), "tired": (("sleepy", "sad"), "sweat"),
}
FILL = ("neutral", "hands_hips", "think", "explain")      # what a person does while the others act
ACT_FEEL = {"cry": "sad", "laugh": "happy", "cheer": "happy", "shock": "shock", "argue": "angry", "think": "think",
            "wait": "worried", "push": "angry", "stop": "determined", "grab": "angry", "kneel": "sad"}
CALM = {"neutral", "hands_hips", "think", "explain", "doubt", "smug", "clasp", "look_up"}   # may also fill
SIDES = {"left": 0.3, "right": 0.7, "far_left": 0.2, "far_right": 0.8, "middle": 0.5, "off": None, "out": None,
         "off_left": None, "off_right": None}


# ------------------------------------------------------------------ the screenplay
class _M(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, populate_by_name=True)


class CastIn(_M):
    name: str = Field(max_length=24)
    role: str = Field("", max_length=24)
    who: str = Field(min_length=8, max_length=400)
    aka: list[str] = Field(default_factory=list, max_length=8)
    lead: bool = False
    group: Optional[int] = Field(None, ge=2, le=6, description="a group seen as one (a crowd, a family): how many "
                                                                "people; drawn as one picture of different people")


class SetIn(_M):
    what: Optional[str] = Field(None, max_length=300)


class ThingIn(_M):
    what: Optional[str] = Field(None, max_length=200)
    w: Optional[float] = Field(None, gt=0.02, le=1)
    at: Optional[Literal["floor", "wall", "table"]] = Field(None, description="where it is seen when nobody holds it")
    aka: list[str] = Field(default_factory=list, max_length=8,
                           description="the words the narration names it by, such as the title of a work the film "
                                       "is about")


class DoIn(_M):
    who: str = Field(description="a person of cast")
    act: str = Field(description="an act of the table, or what the person does in a few plain words "
                                 "(\"hides the painting under the bed\"); each act gets a drawing of its own")
    to: Optional[str] = Field(None, description="the person or thing it is done to, or a side: left, right, off")
    whom: Optional[str] = None
    what: Optional[str] = Field(None, description="the thing of things it uses: drawn in the hands")
    on: Optional[str] = Field(None, description="a word of the line it lands on")
    like: Optional[str] = Field(None, description="for an act in plain words: the table act it moves like (walk, "
                                                  "leave, give, take, grab, stop...), when its words do not say it")


class HoldIn(_M):
    id: str
    with_: Optional[str] = Field(None, alias="with")


class LineIn(_M):
    n: int
    part: Optional[str] = None
    link: Optional[str] = None
    set: Optional[str] = None
    does: list[DoIn] = Field(default_factory=list, max_length=4)
    feel: dict[str, str] = Field(default_factory=dict)
    thing: Optional[Union[HoldIn, list[HoldIn], str]] = None
    show: Optional[Union[str, list[str]]] = None
    say: Optional[str] = Field(None, max_length=40)
    ahead: bool = False
    elsewhere: list[str] = Field(default_factory=list, max_length=4)
    pictures: list[P.PicIn] = Field(default_factory=list, max_length=8,
                                    description="what the viewer sees, one picture every 1.5-2 s; this specific: "
                                                + json.dumps(P.EXAMPLE, ensure_ascii=False))


class Script(_M):
    screenplay: Literal[1] = 1
    cast: dict[str, CastIn] = Field(min_length=1)
    sets: dict[str, SetIn] = Field(min_length=1)
    things: dict[str, ThingIn] = Field(default_factory=dict)
    lines: list[LineIn] = Field(min_length=1)


def schema() -> dict:
    return Script.model_json_schema(by_alias=True)


def _schema_errors(exc: ValidationError, data) -> list[str]:
    rows = []
    for err in exc.errors():
        loc = [p for p in err.get("loc") or () if not (isinstance(p, str) and ("[" in p or p.startswith("function")))]
        place = []
        i = 0
        while i < len(loc):
            p = loc[i]
            if p == "lines" and i + 1 < len(loc) and isinstance(loc[i + 1], int):
                try:
                    n = data["lines"][loc[i + 1]].get("n")
                except (KeyError, IndexError, TypeError, AttributeError):
                    n = None
                place.append(f"line {n}" if isinstance(n, int) else f"lines entry {loc[i + 1] + 1}")
                i += 2
            elif p in ("does", "pictures") and i + 1 < len(loc) and isinstance(loc[i + 1], int):
                # counted from 1, as every other message counts pictures
                place.append(f"{'picture' if p == 'pictures' else p} {loc[i + 1] + 1}")
                i += 2
            elif p in ("cast", "sets", "things") and i + 1 < len(loc):
                place.append(f"{p}.{loc[i + 1]}")
                i += 2
            else:
                place.append(f'"{p}"' if isinstance(p, str) else str(p))
                i += 1
        where = " ".join(place) or "screenplay"
        kind = err.get("type", "")
        if kind == "extra_forbidden":
            rows.append(f"{where}: unknown key; see the screenplay example in the manual for the keys")
        elif kind == "missing":
            rows.append(f"{where} is missing; it is required")
        else:
            rows.append(f"{where}: {err.get('msg', 'invalid')} (got "
                        f"{json.dumps(err.get('input'), ensure_ascii=False, default=str)[:60]})")
    return list(dict.fromkeys(rows))


# ------------------------------------------------------------------ results
@dataclass
class Directed:
    errors: list[str] = field(default_factory=list)      # the screenplay is refused: what to change
    warnings: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)       # what the director changed, or could not stage
    story: dict | None = None
    drawings: str = ""                                    # how many drawings the film needs, before drawing


@dataclass
class Do:
    who: str
    act: str
    to: str | None
    kind: str | None            # person, thing, side
    what: str | None            # a thing
    on: str | None
    t: float = 0.0
    k: int = 0
    free: str | None = None     # the act in the screenplay's own words; act is then how it is staged
    at: str | None = None       # a thing the act is done in, on or at: drawn into its picture, not held


@dataclass
class Ln:
    n: int
    t0: float
    t1: float
    text: str
    set: str
    part: str | None
    link: str | None
    does: list[Do]
    feel: dict[str, str]
    hold: dict[str, str | None]  # thing -> holder (None: on the floor)
    show: list[str] | None
    say: str | None
    ahead: bool
    elsewhere: set = field(default_factory=set)
    present: list[str] = field(default_factory=list)
    doing: set = field(default_factory=set)


def _cid(x) -> str:
    return str(x or "").strip()


# ------------------------------------------------------------------ the director
class Director:
    def __init__(self, root: Path, data: dict):
        self.root = Path(root)
        self.data = data
        self.out = Directed()
        rules = rules_for(self.root)
        st = rules.get("story") if isinstance(rules.get("story"), dict) else {}
        self.limits = {**S.LIMITS, **st}
        parts = st.get("parts")
        self.script_facing = "right"
        self._need = self._order = None
        self.parts = tuple(parts) if isinstance(parts, list) and all(isinstance(p, str) for p in parts) else PARTS

    def err(self, text: str) -> None:
        if text not in self.out.errors:
            self.out.errors.append(text)

    def warn(self, text: str) -> None:
        if text not in self.out.warnings:
            self.out.warnings.append(text)

    # ---------------------------------------------------------- reading
    def run(self, stage: bool = True) -> Directed:
        try:
            self.script = Script.model_validate(self.data)
        except ValidationError as exc:
            self.out.errors += _schema_errors(exc, self.data)
            return self.out
        doc = D.read_raw(self.root)
        self.voice, why = S.voice_lines(self.root, doc)
        if why:
            self.err(why)
            return self.out
        self.pics: list[P.Pic] = []
        self.broken: set[int] = set()       # lines with a picture refused, so the plot cannot judge them
        self.picmode = any(ln.pictures for ln in self.script.lines)
        if not self.picmode and P.required(self):
            self.err('the screenplay has no "pictures": every line needs its picture plan, one picture every 1.5-2 s '
                     '(who is seen, doing exactly what, holding what, where). Example: "lines": [{"n": 1, "part": '
                     '"hook", "pictures": [{"where": "louvre", "who": "perugia", "does": "tiptoes in, the painting '
                     'under one arm, looking back", "holds": "painting"}, {"on": "不是神偷", "who": "perugia", "does": '
                     '"hugs the painting to his chest, a guilty grin", "holds": "painting"}]}]; see the manual.')
            return self.out
        self._resolve()
        if self.out.errors:
            if self.picmode and len(getattr(self, "lines", [])) == len(self.voice):
                P.check(self)           # every kind of problem at once: a fix never uncovers a hidden one
                self._plot_too()
            return self.out
        self._presence()
        self._plot()
        if self.picmode:
            P.check(self)
        if self.out.errors or not stage:
            return self.out
        if self.picmode:
            P.stage(self)
        else:
            self._stage_all()
        return self.out

    def _plot_too(self) -> None:
        """The plot checks beside the picture problems, so they come in the same refusal; a plot problem of a line
        whose picture was refused is left out, since that picture is not read yet."""
        before = list(self.out.errors)
        try:
            self._presence()
            self._plot()
        except Exception:  # noqa: BLE001 - half a plan may not read; its plot is checked once it does
            self.out.errors = before
            return
        def about(e: str) -> bool:
            return any(int(n) in self.broken for n in re.findall(r"\blines? (\d+)", e))
        self.out.errors = before + [e for e in self.out.errors[len(before):] if not about(e)]

    def like_of(self, text: str, kind: str | None, what: str | None) -> str:
        """How a free act is staged: the first table act its words name, else a use of its thing, an act on
        someone, a walk to a side, or a still act."""
        for act, words in LIKE:
            a = ACTS[act]
            if not re.search(words, text, re.I):
                continue
            if (a.thing and what is None) or (act == "give" and kind != "person") \
                    or (kind == "side" and a.to != "place"):
                continue
            return act
        if kind == "side":
            return "walk"
        if what is not None:
            return "use"
        return "toward" if kind == "person" else "do"

    def names_of(self, cid: str) -> list[str]:
        c = self.script.cast[cid]
        return [x for x in [c.name, *c.aka] if x and x.strip()]

    def named_in(self, text: str) -> list[str]:
        return [cid for cid in self.script.cast if any(S.occurrences(text, nm) for nm in self.names_of(cid))]

    def _resolve(self) -> None:
        sc = self.script
        cast, sets, things = sc.cast, sc.sets, sc.things
        for kind, ids in (("cast", cast), ("sets", sets), ("things", things)):
            for k in ids:
                if not re.match(S.ID if kind == "cast" else r"^[a-z][a-z0-9_]{0,23}$", k):
                    self.err(f'{kind} "{k}": an id is lowercase letters and digits, starting with a letter.')
        leads = [k for k, c in cast.items() if c.lead]
        if len(leads) > 1:
            self.err(f'cast: {", ".join(leads)} all say "lead": true; one person is the lead.')
        self.lead = leads[0] if leads else next(iter(cast))
        by_n = {}
        for ln in sc.lines:
            if ln.n in by_n:
                self.err(f'line {ln.n} is in "lines" twice: give each narration line one entry.')
            by_n[ln.n] = ln
        total = len(self.voice)
        for n in sorted(by_n):
            if not 1 <= n <= total:
                self.err(f'line {n}: the narration has lines 1-{total}; remove this entry or speak the line first.')
        miss = [n for n in range(1, total + 1) if n not in by_n]
        if miss:
            self.err(f'line {miss[0]} is missing from "lines"' + (f" (and {len(miss) - 1} more)" if len(miss) > 1 else "")
                     + ': every narration line needs one entry, with "n" its number.')
        if self.out.errors:
            return
        self.lines: list[Ln] = []
        cur_set = None
        for v in self.voice:
            src = by_n[v.i]
            place = f"line {v.i}"
            if self.picmode:
                if src.set is not None and src.set not in sets:
                    self.err(f'{place} "set": "{src.set}" is not in sets ({", ".join(sets)}).')
                extra = [k for k in ("does", "feel", "thing", "show", "say") if getattr(src, k)]
                if extra:
                    self.err(f'{place}: with "pictures", what is seen goes in the pictures only; take '
                             f'{", ".join(extra)} out.')
                pics, cur_set = P.read_line(self, v, src, src.set if src.set in sets else cur_set)
                self.pics += pics
                self.lines.append(Ln(v.i, v.t0, v.t1, v.text, pics[0].where if pics else (cur_set or next(iter(sets))),
                                     src.part.strip().lower() if src.part else None,
                                     src.link.strip().lower() if src.link else None, P.does_of(self, pics), {}, {},
                                     None, None, src.ahead, set(src.elsewhere) & set(cast)))
                for key, val, allowed in (("part", src.part, self.parts), ("link", src.link, LINKS)):
                    if val is not None and val.strip().lower() not in allowed:
                        self.err(f'{place} "{key}": "{val}" is not a {key}; {key}s: {", ".join(allowed)}.')
                for c in src.elsewhere:
                    if c not in cast:
                        self.err(f'{place} "elsewhere": "{c}" is not in cast ({", ".join(cast)}).')
                continue
            if src.set is not None:
                if src.set not in sets:
                    self.err(f'{place} "set": "{src.set}" is not in sets ({", ".join(sets)}).')
                cur_set = src.set
            if cur_set is None:
                self.err(f'line {v.i} needs "set": where it happens (one of {", ".join(sets)}); later lines keep it '
                         "until one names another.")
                cur_set = next(iter(sets))
            does = []
            for k, d in enumerate(src.does, 1):
                where = f'{place} does {k}'
                raw = " ".join(d.act.split())
                act = ALIASES.get(raw.lower(), raw.lower())
                free = None
                if act in FEELS and act not in ACTS:
                    self.err(f'{where} "act": "{d.act}" is a feeling, not an act: write "feel": {{"{d.who}": "{act}"}} '
                             f'on line {v.i}, and give {d.who} an act only if they also do something.')
                    continue
                if act not in ACTS or act in HIDDEN:
                    if not 2 <= len(raw) <= FREE_MAX:
                        self.err(f'{where} "act": say what {d.who} does in 2-{FREE_MAX} characters, or use an act '
                                 f'of the table ({", ".join(TABLE)}).')
                        continue
                    free = raw
                    act = None
                    if d.like is not None:
                        act = ALIASES.get(d.like.strip().lower(), d.like.strip().lower())
                        if act not in TABLE:
                            self.err(f'{where} "like": "{d.like}" is not an act of the table; acts: '
                                     f'{", ".join(TABLE)}.')
                            continue
                elif d.like is not None:
                    self.err(f'{where} "like" goes with an act in plain words; "{d.act}" is an act of the table '
                             'already: leave "like" out.')
                    continue
                if d.who not in cast:
                    self.err(f'{where} "who": "{d.who}" is not in cast ({", ".join(cast)}).')
                    continue
                to = d.to if d.to is not None else d.whom
                kind = None
                if to is not None:
                    if to in cast:
                        kind = "person"
                    elif to in things:
                        kind = "thing"
                    elif to in SIDES:
                        kind = "side"
                    else:
                        self.err(f'{where} "to": "{to}" is not a person of cast, a thing of things, or a side '
                                 f'({", ".join(k for k in SIDES)}).')
                        continue
                    if to == d.who:
                        self.err(f'{where} "to": {d.who} cannot act on itself; name the other person.')
                        continue
                at = None
                if free is not None and act is None:
                    act = self.like_of(free, kind, d.what)
                    if d.what is None and kind == "thing":
                        # a thing the words pick up, read or show is held; one sat in or looked at is in the picture
                        held = self.like_of(free, kind, to)
                        if held != "use" and ACTS[held].thing:
                            act = held
                        else:
                            at = to
                elif free is not None and d.what is None and kind == "thing" and not ACTS[act].thing:
                    at = to
                if free is not None and d.what is not None and kind == "thing" and to != d.what:
                    at = to             # "hides the painting in the trunk": the trunk is in the picture too
                if to is not None:
                    want = ACTS[act].to
                    if kind == "side" and want not in ("place",):
                        self.err(f'{where}: "{act}" acts on a person or a thing, not on a side; for going somewhere '
                                 'use "walk", "run" or "leave".')
                        continue
                what = d.what if d.what is not None else (to if kind == "thing" and at is None else None)
                if what is not None and what not in things:
                    self.err(f'{where} "what": "{what}" is not in things ({", ".join(things) or "none yet"}): add '
                             "it to things.")
                    continue
                if ACTS[act].thing and what is None:
                    have = f'one of things ({", ".join(things)}), or ' if things else ""
                    self.err(f'{where}: "{act}" needs the thing it uses in "what": {have}the thing the line is about, '
                             'added to things first (for a letter: "things": {"letter": {"what": "a folded letter"}}).')
                    continue
                if act == "give" and kind != "person":
                    self.err(f'{where}: "give" needs "to": the person who gets {what}.')
                    continue
                if d.on is not None and not S.occurrences(v.text, d.on):
                    self.err(f'{where} "on": "{d.on}" is not in line {v.i}: "{v.text}". Quote a word of the line '
                             'exactly, or leave "on" out.')
                    continue
                does.append(Do(d.who, act, to, kind, what, d.on, k=k, free=free, at=at))
            feel = {}
            for who, f in src.feel.items():
                f2 = f.strip().lower()
                if who not in cast:
                    self.err(f'{place} "feel": "{who}" is not in cast ({", ".join(cast)}).')
                elif f2 not in FEELS:
                    self.err(f'{place} "feel" {who}: "{f}" is not a feeling; feelings: {", ".join(FEELS)}.')
                else:
                    feel[who] = f2
            hold = {}
            raw = src.thing
            for h in ([raw] if isinstance(raw, (HoldIn, str)) else raw or []):
                h = HoldIn(id=h) if isinstance(h, str) else h
                if h.id not in things:
                    self.err(f'{place} "thing": "{h.id}" is not in things ({", ".join(things) or "none yet"}).')
                elif h.with_ is not None and h.with_ not in cast:
                    self.err(f'{place} "thing" {h.id} "with": "{h.with_}" is not in cast ({", ".join(cast)}).')
                else:
                    hold[h.id] = h.with_
            show = None
            if src.show is not None:
                raw = [src.show] if isinstance(src.show, str) else list(src.show)
                show = []
                for s in raw:
                    s = re.sub(r"^(face|close|thing|of):", "", str(s).strip())
                    if s == "wide" or s in cast or s in things:
                        show.append(s)
                    else:
                        self.err(f'{place} "show": "{s}" is not "wide", a person of cast or a thing of things.')
            part = src.part.strip().lower() if src.part else None
            if part is not None and part not in self.parts:
                self.err(f'{place} "part": "{src.part}" is not a part; parts: {", ".join(self.parts)}.')
            link = src.link.strip().lower() if src.link else None
            if link is not None and link not in LINKS:
                self.err(f'{place} "link": "{src.link}" is not a link; links: {", ".join(LINKS)}.')
            for c in src.elsewhere:
                if c not in cast:
                    self.err(f'{place} "elsewhere": "{c}" is not in cast ({", ".join(cast)}).')
            self.lines.append(Ln(v.i, v.t0, v.t1, v.text, cur_set, part, link, does, feel, hold, show, src.say,
                                 src.ahead, set(src.elsewhere) & set(cast)))

    # ---------------------------------------------------------- who is on screen
    def _presence(self) -> None:
        """Who is on screen in each line: everyone the line names in does, feel, thing and show, and those who
        stayed from the line before in the same set (one line with nothing to do, or while a line names them)."""
        idle: dict[str, int] = {}
        prev: Ln | None = None
        for ln in self.lines:
            doing = set()
            for d in ln.does:
                doing.add(d.who)
                if d.kind == "person":
                    doing.add(d.to)
            doing |= set(ln.feel) | {h for h in ln.hold.values() if h}
            for s in ln.show or []:
                if s in self.script.cast:
                    doing.add(s)
            ln.doing = doing
        if self.picmode:
            # a picture shows only the people it names
            for ln in self.lines:
                ln.present = list(dict.fromkeys(c for p in self.pics if p.n == ln.n for c in p.people))
            return
        for i, ln in enumerate(self.lines):
            doing = ln.doing
            named = set(self.named_in(ln.text))
            # the lines still to come in this set, until the set changes
            run_on = []
            for nxt in self.lines[i + 1:]:
                if nxt.set != ln.set or nxt.link in ("meanwhile", "back"):
                    break
                run_on.append(nxt)
            stay = []
            if prev is not None and prev.set == ln.set and ln.link not in ("meanwhile", "back"):
                # whoever left, ran off, or carried a thing away or handed it over has finished here
                left = {d.who for d in prev.does if d.act == "leave" or (d.act == "run" and d.kind != "person")}
                done = {d.who for d in prev.does if d.act in ("take", "give") and d.who != self.lead}
                for c in prev.present:
                    # one who handed a thing over has finished here, unless this line still names them
                    if c in doing or c in left or (c in done and c not in named):
                        continue
                    soon = any(c in nxt.doing for nxt in run_on[:2])
                    lead_back = c == self.lead and any(c in nxt.doing for nxt in run_on)
                    if idle.get(c, 0) < 1 or c in named or soon or lead_back:
                        stay.append(c)
            here = [c for c in self.script.cast if c in doing] + [c for c in stay if c not in doing]
            if len(here) > STAGE_MAX:
                keep = [c for c in here if c in doing]
                if len(keep) > STAGE_MAX:
                    self.err(f"line {ln.n} puts {len(keep)} people on screen ({', '.join(keep)}); the stage holds "
                             f"{STAGE_MAX}: take someone out of its does, feel or thing.")
                rest = sorted((c for c in here if c not in doing), key=lambda c: (c not in named, -idle.get(c, 0)))
                here = keep + rest[:max(0, STAGE_MAX - len(keep))]
            for c in self.script.cast:
                idle[c] = (idle.get(c, 0) + 1) if c in here and c not in doing else 0
            ln.present = here
            prev = ln

    # ---------------------------------------------------------- the plot
    def _plot(self) -> None:
        lines, cast, lead = self.lines, self.script.cast, self.lead
        last = lines[-1].n
        span = self.limits.get("lines")
        if isinstance(span, list) and len(span) == 2 and not span[0] <= len(lines) <= span[1]:
            self.err(f"the narration has {len(lines)} lines; films here have {span[0]}-{span[1]} (rules.json "
                     f"story.lines): rewrite the narration to {span[0]}-{span[1]} lines, speak them all, then direct.")
        span, said = self.limits.get("length_s"), lines[-1].t1
        if isinstance(span, list) and len(span) == 2 and not span[0] <= said <= span[1]:
            how = "cut lines that do not move the story" if said > span[1] else "add a line where the story jumps"
            self.err(f"the narration lasts {said:.0f} s; films here last {span[0]:g}-{span[1]:g} s (rules.json "
                     f"story.length_s): {how}, speak them all, then direct.")
        # parts
        eff, cur = [], None
        for ln in lines:
            cur = ln.part or cur
            eff.append(cur)
        first = {}
        for ln in lines:
            if ln.part and ln.part not in first:
                first[ln.part] = ln.n
        if "hook" in self.parts and lines[0].part != "hook":
            self.err('line 1 "part": the film opens on its hook; write "part": "hook" on line 1.')
        for p in self.parts:
            if p not in first and not (p == "hook" and lines[0].part is None):
                self.err(f'no line is part "{p}" ({PART_SAYS.get(p, p)}): write "part": "{p}" on that line.')
        order = [p for p in self.parts if p in first]
        for a, b in zip(order, order[1:]):
            if first[b] < first[a]:
                self.err(f'line {first[b]} is part "{b}" before any line is part "{a}" (first at line {first[a]}): '
                         f'parts come in the order {", ".join(self.parts)}; move one "part".')
        if "close" in self.parts and eff[-1] != "close":
            self.err(f'line {last} is the last line, so it is part "close": write "part": "close" on it.')
        for ln in lines:
            if ln.part == "close" and ln.n != last and any(x.part and x.part != "close" for x in lines if x.n > ln.n):
                self.err(f'line {ln.n} is part "close" but later lines start other parts: "close" is the end.')
            elif ln.part == "close" and ln.n != last and len(lines) > 3:
                self.err(f'line {ln.n} is part "close", but "close" is the last line only (line {last}): give lines '
                         f'{ln.n}-{last - 1} the parts that happen there and write "close" on line {last} alone.')
        # the parts spread over the film: none takes over, and the story is still going in its second half
        if len(lines) >= 6:
            cap = max(2, math.ceil(0.4 * len(lines)))
            spans: dict[str, list[int]] = {}
            for ln, p in zip(lines, eff):
                if p in ("who", "want", "obstacle", "turn", "outcome"):
                    spans.setdefault(p, []).append(ln.n)
            for p, ns in spans.items():
                if len(ns) > cap:
                    self.err(f'part "{p}" covers lines {ns[0]}-{ns[-1]} ({len(ns)} of {len(lines)} lines; at most '
                             f'{cap}): the story moves on there; write the part that happens on a later line of it.')
            out_n = first.get("outcome")
            if out_n is not None and out_n <= len(lines) / 2:
                self.err(f'line {out_n} is part "outcome", in the first half of {len(lines)} lines: how it ends comes '
                         f'late; put "outcome" in the second half (line {len(lines) // 2 + 1} or later) and the '
                         "obstacle and the turn before it.")
        # links
        for ln in lines[1:]:
            if ln.link is None:
                self.err(f'line {ln.n} has no "link": say how it follows line {ln.n - 1}: {", ".join(LINKS)}.')
        ahead = self._hook(lines, first)
        if not self.picmode:
            self._continuity(lines, ahead)
        self._obstacle(lines, first)
        # people named are on screen
        intro: dict[str, int] = {}
        for ln in lines:
            for c in self.named_in(ln.text):
                intro.setdefault(c, ln.n)
        shown = {c for ln in lines for c in ln.present}
        for ln in lines:
            for c in sorted(ln.elsewhere):
                if c in ln.present:
                    self.err(f'line {ln.n} "elsewhere" lists {c}, but {c} is on screen in it: take {c} out of '
                             '"elsewhere".')
                elif c not in shown:
                    self.err(f'line {ln.n} "elsewhere" lists {c}, but {c} is never on screen: the people the story '
                             f'talks about act in it; put {c} in the ' + ('pictures' if self.picmode else '"does"')
                             + ' of the line where they do it.')
            for c in self.named_in(ln.text):
                if c not in ln.present and c not in ln.elsewhere:
                    nm = cast[c].name or c
                    said = next((w for w in self.names_of(c) if S.occurrences(ln.text, w)), nm)
                    add = (f'a picture of {c} ({{"on": "{said}", "who": "{c}", "does": ...}}) to line {ln.n} '
                           '"pictures"') if self.picmode else f'{{"who": "{c}", "act": ...}} to line {ln.n} "does"'
                    self.err(f'line {ln.n} names {said} ({c}) but {c} is not on screen: add '
                             f'{add}, doing what the line says (when the '
                             f'line only talks about {c}, who is not there, write "elsewhere": ["{c}"] on line '
                             f"{ln.n}).")
        for c in cast:
            seen = [ln.n for ln in lines if c in ln.present]
            if not seen:
                named = [ln.n for ln in lines if c in self.named_in(ln.text)]
                if not named:
                    self.warn(f"cast.{c} is never on screen: remove it from cast, or give it a part to act.")
                continue
            if c == lead:
                continue
            if c not in intro:
                if getattr(cast[c], "group", None):
                    continue            # a crowd is seen as a crowd: it needs no name to be followed
                self.warn(f'cast.{c} ({cast[c].name or "no name"}) is never named in the narration, so viewers will '
                          f'not know who it is: put the word the lines use for it in cast.{c}.aka.')
                continue
            early = [n for n in seen if n < intro[c]]
            if early:
                # every early line at once, so one fix clears them all
                which = f"line {early[0]}" if len(early) == 1 else f"lines {', '.join(map(str, early))}"
                self.err(f'{which}: {cast[c].name or c} ({c}) is on screen before the narration introduces '
                         f'them (first named in line {intro[c]}): take {c} out of {which}, or name them '
                         f'earlier (cast.{c}.aka lists the words that name them).')
        who_line = next((ln.n for ln in lines if ln.part == "who"), None)
        hook_lines = {1} | ({2} if ahead and len(lines) > 1 and lines[1].link == "back" and False else set())
        acts = [ln.n for ln in lines if ln.n not in hook_lines and any(d.who == lead for d in ln.does)]
        if who_line is not None and acts and acts[0] < who_line:
            self.err(f'line {acts[0]}: {cast[lead].name or lead}, the lead, acts before the line that says who they '
                     f'are (line {who_line}, part "who"): put "part": "who" on line {acts[0]} or earlier.')
        # people do things
        run = []
        for ln in lines + [None]:
            if ln is not None and not ln.does:
                run.append(ln.n)
                continue
            if len(run) > 2:
                self.err(f'lines {run[0]}-{run[-1]} have no "does": people must do something on screen; give line '
                         f'{run[len(run) // 2]} a "does".')
            run = []
        # nothing new at the end
        seen_c, seen_s, seen_t = set(), set(), set()
        for ln in lines:
            news = []
            news += [f"person {c}" for c in ln.present if c not in seen_c]
            here = {p.where for p in self.pics if p.n == ln.n} if self.picmode else {ln.set}
            news += [f"set {s}" for s in sorted(here) if s not in seen_s]
            ts = set(ln.hold) | {d.what for d in ln.does if d.what}
            if self.picmode:
                # what someone already seen carries in (a policeman's handcuffs) is theirs, not new to the story
                ts = {t for t in ts if not any(d.what == t and d.who in seen_c for d in ln.does)}
            news += [f"thing {t}" for t in ts if t not in seen_t]
            if ln.n > last - 2 and news and ln.n > 2:
                self.err(f"line {ln.n} brings in a new {', a new '.join(news)} in the last two lines: an ending uses "
                         "what the film has shown; bring it in earlier or leave it out.")
            seen_c |= set(ln.present)
            seen_s |= here
            seen_t |= ts
        # a long line needs more than one act: each is a new drawing of the moment
        for ln in lines:
            dur = ln.t1 - ln.t0
            need = math.ceil(dur / ACT_EVERY_S)
            if dur > ACT_EVERY_S + 0.5 and len(ln.does) < need and not self.picmode:
                who = ln.does[-1].who if ln.does else lead
                word = self.later_word(ln)
                on = f', "on": "{word}"' if word else ""
                self.warn(f'line {ln.n} lasts {dur:.1f} s and shows {len(ln.does)} act(s); it needs {need}: add '
                          f'{{"who": "{who}", "act": "<what {who} does next, in a few plain words>"{on}}} to line '
                          f'{ln.n} "does".')
        # the lead carries the film
        on = sum(1 for ln in lines if lead in ln.present)
        if on * 3 < 2 * len(lines):
            off = [ln.n for ln in lines if lead not in ln.present]
            self.err(f"{cast[lead].name or lead}, the lead, is on screen in {on} of {len(lines)} lines; the lead needs "
                     f"two thirds: put {lead} in lines {', '.join(map(str, off[:4]))}.")
        # someone standing about
        idle: dict[str, list[int]] = {}
        for ln in lines:
            for c in self.script.cast:
                if c in ln.present and c not in ln.doing:
                    idle.setdefault(c, []).append(ln.n)
                    if len(idle[c]) >= 3 and idle[c][-3:] == list(range(ln.n - 2, ln.n + 1)):
                        self.warn(f"{c} stands with nothing to do in lines {ln.n - 2}-{ln.n}: give {c} an act or a "
                                  "feel there.")
                else:
                    idle[c] = []

    def later_word(self, ln: Ln) -> str | None:
        """A word in the second half of the line, after the acts' own words: where a further act can land."""
        text = ln.text
        taken = [S.occurrences(text, d.on)[0] + len(d.on) for d in ln.does if d.on and S.occurrences(text, d.on)]
        start = max([len(text) // 2] + taken)
        for pos in range(start, len(text) - 1):
            m = re.match(r"[^\s,.;:!?，。；：！？、—–\"“”'‘’]+", text[pos:])
            if not m or (pos > 0 and re.match(r"[A-Za-z]", text[pos - 1]) and re.match(r"[A-Za-z]", text[pos])):
                continue
            word = m.group(0)
            word = word[:4] if re.match(r"[\u3400-\u9fff]", word) else word
            if len(word) >= 2 and len(S.occurrences(text, word)) == 1:
                return word
        return None

    def _hook(self, lines: list[Ln], first: dict) -> bool:
        """Whether line 1 shows a later moment; then it says so ("ahead") and line 2 goes back ("back") and says when.
        A hook whose set or people come back only after the want line, or a line 2 whose words go back in time,
        shows a later moment."""
        hook = lines[0]
        if len(lines) < 2:
            return hook.ahead
        two = lines[1]
        want_n = first.get("want") or max(2, len(lines) // 3)
        early = [ln for ln in lines[1:] if ln.n <= want_n]
        later = [ln for ln in lines if ln.n > want_n]
        why = []
        if hook.set not in {ln.set for ln in early}:
            back = next((ln.n for ln in later if ln.set == hook.set), None)
            if back is not None:
                why.append(f"its set {hook.set} comes back only in line {back}, after the want line ({want_n})")
        for c in hook.present:
            if c != self.lead and not any(c in ln.present for ln in early):
                back = next((ln.n for ln in later if c in ln.present), None)
                if back is not None:
                    why.append(f"{c} is seen again only in line {back}, after the want line ({want_n})")
        said = BACK_WORDS.search(two.text)
        if said:
            why.append(f'line 2 says "{said.group(0)}"')
        if not (hook.ahead or why or two.link == "back"):
            pairs = {(d.who, d.act) for d in hook.does}
            again = next((ln.n for ln in lines[2:] if ln.set == hook.set and
                          pairs & {(d.who, d.act) for d in ln.does}), None)
            if again is not None:
                self.warn(f"line 1 (the hook) shows the same person doing the same act in the same set as line "
                          f'{again}: if line 1 is that later moment, write "ahead": true on it and "link": "back" on '
                          "line 2.")
            return False
        fix = []
        if not hook.ahead:
            fix.append('"ahead": true on line 1')
        if two.link != "back":
            fix.append('"link": "back" on line 2, with words that say when (a year, "earlier", "back then")')
        if fix:
            reason = "; ".join(why) if why else 'line 2 goes back ("link": "back")'
            self.err(f"line 1 (the hook) shows a later moment ({reason}): write {' and '.join(fix)}. If line 1 "
                     "really is where the story starts, tell it in order instead: let line 2 follow on in the place "
                     "and with the people of line 1.")
        elif not WHEN.search(two.text):
            self.warn(f'line 2 goes back, but its words do not say when: "{two.text}". Name the time or the place '
                      "it goes back to.")
        return True

    def _continuity(self, lines: list[Ln], ahead: bool) -> None:
        """A thing is used by whoever has it: it changes hands by give and take on screen, or by "thing" with
        someone new while the one who had it is not there."""
        held: dict[str, tuple[str | None, int]] = {}
        for ln in lines:
            if ln.n == 1 and ahead:
                continue            # a later moment: the things are where they will be then
            here = set(ln.present)
            for tid, w in ln.hold.items():
                last = held.get(tid)
                if last and last[0] and last[0] != w and last[0] in here:
                    self.err(f'line {ln.n} "thing": {tid} is with {last[0]} (since line {last[1]}), who is on screen '
                             f'in line {ln.n}: show it change hands with "give" or "take" in line {ln.n} instead.')
                held[tid] = (w, ln.n)
            for d in ln.does:
                tid = d.what
                if not tid or not (d.act in ("give", "take") or ACTS[d.act].thing):
                    continue
                last = held.get(tid)
                has, since = (last[0], last[1]) if last else (None, None)
                where = f"with {has}" if has else "on the floor"
                off = (f'or, if it changed hands off screen, write "thing": {{"id": "{tid}", "with": "{d.who}"}} on '
                       f"line {ln.n}")
                if d.act == "give":
                    if last and has != d.who:
                        first = (f'show {has} give it to {d.who} first ({{"who": "{has}", "act": "give", "what": '
                                 f'"{tid}", "to": "{d.who}"}}), ' if has else f"let {d.who} take it first, ")
                        self.err(f"line {ln.n}: {d.who} gives {tid}, but {tid} is {where} since line {since}: "
                                 f"{first}{off}.")
                    held[tid] = (d.to, ln.n)
                elif d.act == "take":
                    src = d.to if d.kind == "person" else None
                    if src and last and has != src:
                        self.err(f'line {ln.n}: {d.who} takes {tid} from {src}, but {tid} is {where} since line '
                                 f"{since}: " + (f'write "to": "{has}"' if has else 'leave "to" out (from the floor)')
                                 + ".")
                    elif not src and has and has != d.who and has in here:
                        self.err(f"line {ln.n}: {d.who} takes {tid}, but {tid} is in {has}'s hand (since line "
                                 f'{since}): write "to": "{has}".')
                    held[tid] = (d.who, ln.n)
                else:
                    if has and has != d.who:
                        self.err(f'line {ln.n}: {d.who} uses {tid} ("{d.act}"), but {tid} is with {has} since line '
                                 f'{since}: add a give first ({{"who": "{has}", "act": "give", "what": "{tid}", "to": '
                                 f'"{d.who}"}} on line {ln.n} or before), {off}.')
                    # a thing hidden or put down is in nobody's hands afterwards
                    held[tid] = (None if d.free and PUT_AWAY.search(d.free) else d.who, ln.n)

    def _obstacle(self, lines: list[Ln], first: dict) -> None:
        """What stands in the lead's way is someone on screen: from the obstacle to the turn, a person acts against
        the lead, or the lead fights a person."""
        if "obstacle" not in self.parts or "obstacle" not in first:
            return
        start, lead = first["obstacle"], self.lead
        stop = first.get("outcome") or lines[-1].n + 1
        sec = [ln for ln in lines if start <= ln.n < max(stop, start + 1)]
        for ln in sec:
            for d in ln.does:
                if d.kind != "person":
                    continue
                if d.who != lead and d.to == lead and d.act in OPPOSE:
                    return
                if d.who == lead and d.act in OPPOSE_LEAD:
                    return
        span = f"line {start}" if len(sec) == 1 else f"lines {start}-{sec[-1].n}"
        acts = ", ".join(sorted(OPPOSE))
        if self.picmode:
            self.err(f"{span} (from the obstacle to the turn): nobody on screen stands in the way of "
                     f"{self.script.cast[lead].name or lead} ({lead}). Who stops them? Put that person in cast and in a "
                     f'picture of line {start} with {lead}: {{"who": "<them>", "does": "grabs {lead} by the arm" (or '
                     f'stops, blocks, pushes, argues with, takes from), "with": {{"who": "{lead}", "does": "..."}}}}; '
                     "a crowd, an army or the police is one person of cast who plays them.")
            return
        self.err(f"{span} (from the obstacle to the turn): nobody on screen stands in the way of "
                 f"{self.script.cast[lead].name or lead} ({lead}). Who stops them? Put that person in cast and in the "
                 f'"does" of line {start}, acting on {lead}: {{"who": "<them>", "act": "stop", "to": "{lead}"}} '
                 f"({acts}); a crowd, an army or the police is one person of cast who plays them.")

    # ---------------------------------------------------------- staging
    def _stage_all(self) -> None:
        self.fix = {"shrink": {}, "nowalk": set(), "hold": 1.0, "nocard": set(), "spent": {}, "namecard": set(),
                    "shortname": set(), "noname": set(), "noshot": set(), "norole": set()}
        story, rep = None, None
        for _ in range(7):
            story = self._stage()
            rep = S.build(self.root, story)
            soft = self._untagged(rep) if not rep.errors else set()
            if soft:
                self.fix["namecard"] |= soft
                continue
            if not rep.errors or not self._repair(rep.errors):
                break
        self.out.story = story
        self._count(story)
        for c in sorted(self.fix["noname"]):
            self.out.notes.append(f"line {self.name_n.get(c)}: {self.script.cast[c].name} ({c}) gets no name on "
                                  "screen: no place for a tag or a card left the face clear; give that line fewer "
                                  'people or a wide "show" if the name must be seen.')
        for c in sorted(self.fix["norole"]):
            self.warn(f'cast.{c}.role "{self.script.cast[c].role}" is too wide for a name tag, so the tag shows the '
                      f"name alone: cut cast.{c}.role to a word or two.")
        for e in (rep.errors if rep else []):
            self.out.notes.append(self._for_model(e))
        self._turners(story)

    def _drawn(self, aid: str) -> bool:
        """Drawn, and for a person drawn from their "who" as it is now."""
        return self.b.has(aid) and not self.b.stale(aid)

    def _count(self, story: dict) -> None:
        """How many drawings the film needs before any is drawn, and whether the project's tries cover them."""
        from .providers.draw import tries_left
        need = []
        for cid, c in story["cast"].items():
            need += [f"{cid}_{p}" for p in c["poses"]]
            # a drawing of two is made from the two people's own sheets
            if not c.get("pair") and any(not self._drawn(f"{cid}_{p}") for p in c["poses"]):
                need.append(f"{cid}_sheet")
        need += [s.get("plate") or f"{sid}_plate" for sid, s in story["sets"].items()]
        drawn = P.drawn_props(story)
        need += [p.get("asset") or tid for tid, p in story["props"].items() if tid in drawn]
        need = list(dict.fromkeys(need))
        todo = [a for a in need if not self._drawn(a)]
        mine = {f"{c}_{p}" for c, ps in self.drawn_for.items() for p in ps}
        acts = [a for a in todo if a in mine]
        faces = [a for a in todo if a not in mine and not a.endswith(("_sheet", "_plate")) and a.split("_", 1)[0]
                 in story["cast"]]
        text = (f"the film needs {len(need)} drawings: {len(need) - len(todo)} drawn, {len(todo)} to draw ({len(acts)} "
                f"acts drawn for this film, {len(faces)} reactions and walks, {len(todo) - len(acts) - len(faces)} "
                "sets, things and model sheets)")
        self._prompts(story)
        left = tries_left(self.root)
        if left is not None:
            free = max(0, left[1] - left[0])
            text += f"; this project has {free} drawing tries left"
            if self.picmode:
                # redraws after looking at the sheets need tries too: a plan that uses them all cannot be fixed
                spare = min(DRAW_SPARE, free // 4)
                if len(todo) > free - spare:
                    poses = [a for a in acts if not a.endswith(("_sheet", "_plate"))]
                    self.err(f"the film needs {len(todo)} new drawings and the project has {free} tries left, "
                             f"{spare} of them kept for drawing again what comes out wrong: at most {free - spare} new "
                             f"drawings. Draw {len(todo) - free + spare} fewer: the same person with exactly the same "
                             '"does" (and "holds", "wears") is one drawing, so repeat a "does" word for word where '
                             "the moment allows; fewer people, places or things also save drawings. Drawings of this "
                             f"film: {', '.join(poses[:16])}.")
            elif len(todo) > free:
                self.warn(f"the film needs {len(todo)} new drawings and the project has {free} tries left: give fewer "
                          "different acts in plain words (the same person doing the same act again reuses its "
                          f"drawing), or use acts of the table; drawn for this film: {', '.join(acts[:12])}.")
        self.out.drawings = text

    def _prompts(self, story: dict) -> None:
        """Every drawing made for this film fits the draw tool's prompt; else which words to shorten."""
        from . import stock
        look, _ = S._look_of(self.root)
        if not look:
            return
        for cid, c in story["cast"].items():
            for pid, text in (c.get("draw") or {}).items():
                if self.b.has(f"{cid}_{pid}"):
                    continue
                tid, near = (c.get("holds") or {}).get(pid), (c.get("beside") or {}).get(pid)
                entry = {"id": pid, "view": "front", "pose": text,
                         **({"hold": self.thing_of(tid)} if tid else {}),
                         **({"beside": self.thing_of(near)} if near else {})}
                # a group's prompt names its people and their rows: measured as it will be drawn
                cast = {"id": cid, "who": c["who"], "group": c.get("group")}
                n = len(stock.pictures_for("pose", entry, look, True, cast)[0]["prompt"])
                if n > stock.PROMPT_MAX:
                    words = [f"things.{t}.what" for t in (tid, near) if t] + ["the act's words"]
                    self.warn(f"the drawing {cid}_{pid} needs a {n}-character prompt and drawings take "
                              f"{stock.PROMPT_MAX}: shorten {' or '.join(words)} by {n - stock.PROMPT_MAX} characters.")

    def _turners(self, story: dict) -> None:
        """People who between acts can only turn round (one calm drawing): a note that names what to draw."""
        for cid in self.script.cast:
            flips = 0
            for sc in story.get("scenes") or []:
                p = sc["people"].get(cid)
                if p is None:
                    continue
                seq = [(p["pose"], bool(p.get("mirror")))] + [(b["pose"], bool(b.get("mirror"))) for b in sc["beats"]
                                                              if b.get("who") == cid and "pose" in b and "walk" not in b]
                flips += sum(1 for a, b in zip(seq, seq[1:]) if a[0] == b[0] and a[1] != b[1])
            calm = [q for q in FILL if self.drawn(cid, q)]
            if flips >= 3 and len(calm) <= 1 and any(self.drawn(cid, q) for q in self.catalogue):
                more = [q for q in FILL if not self.drawn(cid, q)][:2]
                self.out.notes.append(
                    f"{self.script.cast[cid].name or cid} ({cid}) only turns round {flips} times between acts: "
                    f"{', '.join(calm) or 'no calm pose'} is their one calm drawing. Draw "
                    f"{' and '.join(more)} for {cid} so they change pose instead, then direct again.")

    def _measure(self) -> None:
        """A Build over the cast: picture sizes, the stage, anchors."""
        # figure() reads a pose's picture by its asset id, so one listed pose is enough to measure all of them
        cast = {cid: {"name": c.name, "role": c.role, "who": c.who, "poses": ["neutral"],
                      **({"group": c.group} if c.group else {})} for cid, c in self.script.cast.items()}
        b = S.Build(self.root, {"story": 1, "cast": cast, "scenes": [{"start": "1", "bare": True}]})
        b.run()
        self.b = b
        self.catalogue = set(S._catalogue()["pose"])
        self.W, self.H = b.W, b.H
        safe = b.profile.safe
        self.safe_x = (float(safe.x), float(safe.x + safe.w))
        self.hold_max = float(b.limits["hold_max_s"])
        self.reuse_max = int(b.limits["pose_reuse_max"])

    def drawn(self, cid: str, pose: str) -> bool:
        return self.b.has(f"{cid}_{pose}")

    BIN = 16

    def _env(self, cid: str, size: float, flips: tuple = (False, True)) -> tuple[dict, dict, float]:
        """A person's outline over every pose they may take in the scene, turned the ways given: per height bin the
        furthest drawn point left and right of the feet's anchor, and the feet's half width."""
        key = (cid, round(size, 3), tuple(sorted(self.likely.get(cid) or ())), flips)
        if key not in self._ext:
            left, right, fw = {}, {}, 0.0
            likely = self.likely.get(cid) or {"neutral"}
            # an undrawn pose has no outline yet: the drawn ones decide until it is drawn and directed again
            for p in [q for q in likely if self.drawn(cid, q)] or likely:
                for flip in flips:
                    f = self.b.figure(cid, p, 0.0, flip, size)
                    for r0, r1, a, b in f["rows"]:
                        for k in range(int(r0 // self.BIN), int(r1 // self.BIN) + 1):
                            left[k] = min(left.get(k, 0.0), a)
                            right[k] = max(right.get(k, 0.0), b)
                    fw = max(fw, -f["foot"][0], f["foot"][1])
            self._ext[key] = (left, right, fw)
        return self._ext[key]

    def ext(self, cid: str, size: float) -> tuple[float, float]:
        """(half width of the drawn body, half width of the feet) at x 0."""
        left, right, fw = self._env(cid, size)
        return max([0.0, *(-v for v in left.values()), *right.values()]), fw

    def sep(self, a: str, b: str, size: float, a_first: bool = False, b_last: bool = False) -> float:
        """How far right of a's feet b's feet must stand for no height to have the two bodies meet (the story rule
        lets the narrower foot be covered 15 %). The one standing first on the left always faces right, the last
        one on the right faces left: only that way round counts for them."""
        if self._need and (a, b) in self._need:
            return self._need[(a, b)] * size + 0.015 * self.W
        _, ra, fa = self._env(a, size, (False,) if a_first else (False, True))
        lb, _, fb = self._env(b, size, (True,) if b_last else (False, True))
        need = max([0.0, *(ra[k] - lb[k] for k in ra if k in lb)])
        # the rule lets bodies meet a little; a viewer reads two drawings that touch as one, so keep a gap
        return need + 0.015 * self.W

    def _likely(self, lines: list) -> None:
        """The poses each person will take in a scene, as pick chooses them (a drawn option first)."""
        def first(cid, options):
            drawn = [p for p in options if self.drawn(cid, p)]
            return drawn or list(options[:1])
        out: dict[str, set] = {}
        for ln in lines:
            for c in ln.present:
                out.setdefault(c, set()).update(self.fill_options(c))
            for d in ln.does:
                out.setdefault(d.who, set()).update(first(d.who, self.act_options(d)))
                if d.what and d.act in ("give", "take") and d.kind == "person":
                    # a handover: the giver holds it out, the other reaches, then holds it
                    giver, getter = (d.who, d.to) if d.act == "give" else (d.to, d.who)
                    out.setdefault(giver, set()).add(self.thing_pose(giver, "give", d.what))
                    out.setdefault(getter, set()).update({"take", self.thing_pose(getter, "hold", d.what)})
                elif d.kind == "person" and ACTS[d.act].reply and d.to not in ln.feel:
                    out.setdefault(d.to, set()).update(first(d.to, ACTS[d.act].reply))
            for c, f in ln.feel.items():
                out.setdefault(c, set()).update(first(c, FEELS[f][0]))
        self.likely = out

    def anc(self, t: float) -> str:
        """An anchor that resolves to second t."""
        ln = self.voice[0]
        for v in self.voice:
            if v.t0 <= t + 1e-9:
                ln = v
        rel = t - ln.t0
        if rel <= S.MAX_OFFSET_S:
            return f"{ln.i}+{max(0.0, rel):.2f}"
        if 0 <= ln.t1 - t <= S.MAX_OFFSET_S:
            return f"{ln.i}.end-{ln.t1 - t:.2f}"
        word = self.b.word_near(t)
        m = re.match(r"^(\d+):(.*?)(?:#(\d+))?$", word)
        if not m:
            return f"{ln.i}+{min(rel, S.MAX_OFFSET_S):.2f}"
        hits = S.occurrences(ln.text, m.group(2))
        nth = int(m.group(3) or 1)
        tw = ln.at_char(hits[nth - 1]) if len(hits) >= nth else ln.t0
        off = t - tw
        return f"{word}{'+' if off >= 0 else '-'}{abs(off):.2f}"

    def word_t(self, ln: Ln, word: str) -> float:
        v = self.voice[ln.n - 1]
        return v.at_char(S.occurrences(v.text, word)[0])

    def _stage(self) -> dict:
        self.out.notes = []
        self._measure()
        self._ext: dict = {}
        self.count: dict[tuple, int] = {}
        self.used: dict[str, set] = {c: set() for c in self.script.cast}
        self.drawn_for: dict[str, dict[str, str]] = {}
        self.held_in: dict[str, dict[str, str]] = {}
        self.beside_in: dict[str, dict[str, str]] = {}
        self.fresh: dict[str, set] = {c: set() for c in self.script.cast}
        self._prechoose()
        self._name_lines()
        scenes, self.memory, self.first_seen, self.named = [], {}, set(), set()
        groups = self._scene_groups()
        for k, group in enumerate(groups):
            end = self.lines[groups[k + 1][0] - 1].t0 - 0.07 if k + 1 < len(groups) else math.inf
            scenes.append(self._scene(k, group, end))
        # only the drawings the scenes show: a pose replaced later (a thing came into the hands) is not drawn
        self.used = {c: set() for c in self.script.cast}
        for sc in scenes:
            for key, p in sc["people"].items():
                self.used[key.split("#")[0]].add(p["pose"])
            for b in sc["beats"]:
                if b.get("pose"):
                    self.used[b["who"].split("#")[0]].add(b["pose"])
        cast = {}
        for cid, c in self.script.cast.items():
            poses = sorted(self.used[cid]) or ["neutral"]
            walk = self.walk_of(cid)
            entry = {"name": c.name, "role": c.role, "who": c.who, "poses": sorted(set(poses) | set(walk))}
            if walk:
                entry["walk"] = walk
            if c.group:
                entry["group"] = c.group
            mine = {p: t for p, t in self.drawn_for.get(cid, {}).items() if p in entry["poses"]}
            if mine:
                entry["draw"] = dict(sorted(mine.items()))
            held = {p: t for p, t in self.held_in.get(cid, {}).items() if p in entry["poses"]}
            if held:
                entry["holds"] = dict(sorted(held.items()))
            beside = {p: t for p, t in self.beside_in.get(cid, {}).items() if p in entry["poses"]}
            if beside:
                entry["beside"] = dict(sorted(beside.items()))
            if cid in self.fix["norole"]:
                entry["role"] = ""
            cast[cid] = entry
        sets = {}
        for sid, s in self.script.sets.items():
            if any(ln.set == sid for ln in self.lines):
                sets[sid] = {"what": s.what} if s.what else {}
        props = {}
        for tid, t in self.script.things.items():
            if not any(tid in ln.hold or any(tid in (d.what, d.at) for d in ln.does) for ln in self.lines):
                continue
            asset = tid if self.b.has(tid) else f"prop_{tid}" if self.b.has(f"prop_{tid}") else tid
            props[tid] = {"w": t.w or 0.16, **({"asset": asset} if asset != tid else {}),
                          **({"what": t.what} if t.what else {})}
        return {"story": 1, "cast": cast, "sets": sets, "props": props, "scenes": scenes}

    def _name_lines(self) -> None:
        """The line on which each named person is named on screen: the first line that says their name while they
        are there, else one that says a word for them, else their first line."""
        self.name_n = {}
        for c, who in self.script.cast.items():
            on = [ln for ln in self.lines if c in ln.present]
            if not on or not who.name:
                continue
            said = next((ln for ln in on if S.occurrences(ln.text, who.name)), None) or \
                next((ln for ln in on if any(S.occurrences(ln.text, w) for w in self.names_of(c))), None)
            self.name_n[c] = (said or on[0]).n

    def walk_of(self, cid: str) -> list[str]:
        if not self.walkers.get(cid):
            return []
        have = [p for p in ("walk", "walk_pass") if self.drawn(cid, p)]
        return have or ["walk", "walk_pass"]

    # ---------------------------------------------------------- poses drawn for a moment
    def thing_of(self, tid: str) -> str:
        t = self.script.things.get(tid)
        return ((t.what if t and t.what else tid.replace("_", " "))).rstrip(".")

    @staticmethod
    def short(tid: str) -> str:
        return "the " + tid.replace("_", " ")

    def _moment(self, cid: str, pid: str, text: str, tid: str | None, at: str | None = None) -> str:
        """Register a pose drawn for this film: what the drawing shows, the thing in its hands and the thing it is
        drawn in, on or at."""
        self.drawn_for.setdefault(cid, {})[pid] = text
        if tid:
            self.held_in.setdefault(cid, {})[pid] = tid
        if at:
            self.beside_in.setdefault(cid, {})[pid] = at
        return pid

    def thing_pose(self, cid: str, kind: str, tid: str) -> str:
        """The drawing of cid doing kind (give, hold, read...) with the thing tid in the hands."""
        return self._moment(cid, f"{kind}_{tid}"[:32], DRAW[kind].format(thing=self.short(tid)), tid)

    def free_pose(self, d: Do) -> str:
        """The drawing of an act written in plain words: one per person and act, reused when it comes again."""
        words = [w for w in re.findall(r"[a-z]+", d.free.lower()) if w not in STOP_WORDS]
        slug = ""
        for w in words[:4]:
            if len(slug) + len(w) + 1 > 24:
                break
            slug = f"{slug}_{w}" if slug else w
        if not slug:
            slug = "act_" + hashlib.sha1(d.free.encode("utf-8")).hexdigest()[:6]
        if slug in self.catalogue:
            slug = f"do_{slug}"
        if d.what and d.what not in slug:
            slug = f"{slug}_{d.what}"
        if d.at and d.at not in slug:
            slug = f"{slug}_{d.at}"
        text = d.free
        if d.kind == "person":
            # drawings face right; the film turns them toward whoever is acted on
            text += ", turned to the right toward someone there"
        if d.what:
            text += f", {self.short(d.what)} in the hands"
        return self._moment(d.who, slug[:32].rstrip("_"), text, d.what, d.at)

    def act_options(self, d: Do) -> tuple[str, ...]:
        """The poses an act may show: its own drawing for an act in plain words or one that uses a thing, else the
        table's."""
        a = ACTS[d.act]
        if d.free and (not a.move or self.shows_more(d)):
            return (self.free_pose(d),)
        if d.what and d.act in DRAW and (a.thing or d.act == "grab"):
            return (self.thing_pose(d.who, "hold" if d.act == "take" else d.act, d.what),)
        return a.poses

    MOVING = re.compile(r"\b(?:walks?|runs?|goes|go|comes?|enters?|leaves?|exits?|steps?|storms?|hurr(?:y|ies)|"
                        r"rush(?:es)?|dash(?:es)?|flees?|out|off|away|in|back|over|across|toward|towards|"
                        r"left|right|door|room|hall)\b", re.I)

    def go_t(self, d: Do) -> float:
        """When a moving act starts to move: after its own drawing, when it has one."""
        return d.t + (MOVE_S if d.free and self.shows_more(d) else 0.0)

    def shows_more(self, d: Do) -> bool:
        """A moving act in plain words that says more than where it goes ("runs off waving his arms") gets a drawing
        of its own before it moves."""
        rest = [w for w in re.findall(r"[a-z]+", self.MOVING.sub(" ", d.free or "").lower()) if w not in STOP_WORDS]
        rest += re.findall(r"[㐀-鿿]", re.sub(LIKE[0][1] + "|" + "|".join(w for _, w in LIKE), "",
                                                      d.free or ""))
        return len(rest) >= 2

    def pose_thing(self, cid: str, pose: str) -> str | None:
        return self.held_in.get(cid, {}).get(pose)

    # ---------------------------------------------------------- poses
    def _prechoose(self) -> None:
        """Which people walk (their walk drawings are needed)."""
        self.walkers = {}
        for ln in self.lines:
            for d in ln.does:
                if ACTS[d.act].move:
                    self.walkers[d.who] = True

    def pick(self, cid: str, options: tuple[str, ...], cur: tuple[str, bool] | None, flip: bool,
             fill: bool = False, avoid: str | None = None) -> tuple[str, bool]:
        """The pose for an act: a drawn one first, never the one held now, within the reuse limit; mirrored when
        every option is used up."""
        spent = self.fix["spent"]
        fresh = self.fresh.setdefault(cid, set())
        cap = REACT_NEW_LEAD if cid == self.lead else REACT_NEW

        def score(p: str, fl: bool) -> tuple:
            n = self.count.get((cid, p, fl), 0)
            limit = self.reuse_max - spent.get((cid, p, fl), 0)
            # the same drawing turned round reads as a twitch: another drawing first
            same = cur is not None and cur[0] == p
            # reactions keep to a few new drawings per person, so the film stays within the drawing budget
            new = fill and not self.drawn(cid, p) and p not in fresh and p not in self.drawn_for.get(cid, {}) \
                and len(fresh) >= cap
            return (cur == (p, fl), n >= limit, new, same, p == avoid, not self.drawn(cid, p) and not fill,
                    fl != flip, options.index(p), n)
        cands = [(p, flip) for p in options] + [(p, not flip) for p in options]
        p, fl = min(cands, key=lambda c: score(*c))
        if score(p, fl)[1]:
            # every option is shown as often as the rule allows: any other calm drawing, else one more to draw
            more = [q for q in self.catalogue if q in CALM and q not in options and self.drawn(cid, q)]
            more += [q for q in FILL if q not in options and q not in more]
            options = tuple(options) + tuple(more)
            cands = [(q, f) for q in more for f in (flip, not flip)]
            if cands:
                best = min(cands, key=lambda c: score(*c))
                if not score(*best)[1]:
                    p, fl = best
        self.count[(cid, p, fl)] = self.count.get((cid, p, fl), 0) + 1
        self.used[cid].add(p)
        if fill and not self.drawn(cid, p) and p not in self.drawn_for.get(cid, {}):
            fresh.add(p)
        return p, fl

    def fill_options(self, cid: str, ln: Ln | None = None, t: float | None = None) -> tuple[str, ...]:
        """How a person reacts between acts: the face of the line's feeling first (once what causes it has
        happened), then calm drawings (three, so nobody only turns round), then the person's other calm drawings."""
        react = []
        feel = ln.feel.get(cid) if ln is not None else None
        if feel and t is not None and t < getattr(self, "feel_t", {}).get((cid, ln.n), -1.0) - 0.1:
            feel = None
        if ln is not None and feel is None:
            # no feeling written: the one the person's own act of the line shows
            feel = next((ACT_FEEL[d.act] for d in ln.does if d.who == cid and d.act in ACT_FEEL
                         and (t is None or d.t <= t + 0.1)), None)
        if feel:
            # the drawing the person's own act shows is not shown again as the reaction
            mine = {next((p for p in ACTS[d.act].poses if self.drawn(cid, p)), ACTS[d.act].poses[0])
                    for d in ln.does if d.who == cid and ACTS[d.act].poses} if ln is not None else set()
            opts = tuple(p for p in FEELS[feel][0] if p not in mine)
            react = [p for p in opts if self.drawn(cid, p)] or list(opts[:1])
        calm = [p for p in FILL if self.drawn(cid, p)]
        calm += [p for p in FILL if p not in calm][:max(0, 3 - len(calm))]
        mine = [p for p in self.catalogue if self.drawn(cid, p) and p not in calm and p in CALM]
        # the narrowest drawings: a fill never pushes the neighbours apart
        mine.sort(key=lambda p: self.b.figure(cid, p, 0.0, False, 1.0)["w"])
        return tuple(dict.fromkeys(react + calm + mine[:2]))

    # ---------------------------------------------------------- scenes
    def _scene_groups(self) -> list[list[int]]:
        """Lines per scene: a new scene on a set change, when someone who left comes back, or when someone who stayed
        is let go."""
        groups: list[list[int]] = []
        for ln in self.lines:
            if not groups:
                groups.append([ln.n])
                continue
            prev = self.lines[groups[-1][-1] - 1]
            had = set().union(*(set(self.lines[n - 1].present) for n in groups[-1]))
            dropped = set(prev.present) - set(ln.present) - {d.who for d in prev.does if d.act in ("leave", "run")}
            back = (set(ln.present) & had) - set(prev.present)
            if ln.set != prev.set or dropped or back:
                groups.append([ln.n])
            else:
                groups[-1].append(ln.n)
        return groups

    def _layout(self, people: list[str], sid: str, size: float) -> dict[str, float]:
        """Positions across the width: remembered ones kept in order, spread so no two bodies meet and every foot
        stays on the canvas."""
        mem = self.memory.get(sid, {})
        enters = getattr(self, "_enters", {})

        def cost(order: tuple) -> float:
            # people who act on each other stand side by side; remembered places keep their order; the lead leads
            at = {c: i for i, c in enumerate(order)}
            c = sum(k * (abs(at[a] - at[b]) - 1) for (a, b), k in self.pairs.items() if a in at and b in at) * 4
            known = [x for x in order if x in mem]
            c += sum(1 for x, y in zip(known, known[1:]) if mem[x] > mem[y]) * 3
            # someone who walks in comes from the nearer side without passing anyone already standing
            for x, te in enters.items():
                if x in at:
                    there = [at[o] for o in order if o != x and enters.get(o, -1.0) < te]
                    c += min(sum(1 for i in there if i < at[x]), sum(1 for i in there if i > at[x])) * 6
            # the narrowest row first: the people who reach far stand at the ends, facing in
            width = sum(self.sep(a, b, size, i == 0, i + 2 == len(order))
                        for i, (a, b) in enumerate(zip(order, order[1:])))
            return c + (at[self.lead] if self.lead in at else 0) * 0.5 + 3 * width / self.W

        from itertools import permutations
        start = sorted(people, key=lambda c: (c != self.lead, mem.get(c, math.inf), people.index(c)))
        if self._order and set(self._order) == set(people):
            order = list(self._order)       # staged once already: the same order, so everyone faces the same way
        else:
            order = list(min(permutations(start), key=cost)) if len(start) <= 5 else start
        n = len(order)
        base = {1: [0.5], 2: [0.3, 0.7], 3: [0.2, 0.5, 0.8]}.get(n) or [(i + 0.5) / n for i in range(n)]
        xs = [b * self.W for b in base]
        if n == 1 and order[0] in mem:
            xs = [mem[order[0]]]
        ext = [self.ext(c, size) for c in order]
        for _ in range(40):
            moved = False
            for i in range(n - 1):
                need = self.sep(order[i], order[i + 1], size, i == 0, i + 1 == n - 1)
                gap = xs[i + 1] - xs[i]
                if gap < need:
                    d = (need - gap) / 2
                    xs[i] -= d
                    xs[i + 1] += d
                    moved = True
            for i in range(n):
                # the body stays inside the platform's safe area (an arm flung out may reach past it)
                core = self.core(order[i], size)
                lo, hi = self.safe_x[0] + core, self.safe_x[1] - core
                x = min(max(xs[i], lo), hi)
                moved = moved or abs(x - xs[i]) > 0.5
                xs[i] = x
            if not moved:
                break
        return dict(zip(order, xs))

    def fits(self, xs: dict[str, float], size: float) -> bool:
        order = sorted(xs, key=xs.get)
        for a, b in zip(order, order[1:]):
            if xs[b] - xs[a] < self.sep(a, b, size, a == order[0], b == order[-1]) - 1:
                return False
        return all(self.safe_x[0] + self.core(c, size) - 3 <= x <= self.safe_x[1] - self.core(c, size) + 3
                   for c, x in xs.items())

    def core(self, cid: str, size: float) -> float:
        """Half the width of the person standing at ease: what must stay inside the safe area."""
        pose = next((p for p in FILL if self.drawn(cid, p)), "neutral")
        f = self.b.figure(cid, pose, 0.0, False, size)
        # the drawn body, not the picture's empty margins
        reach = [max(-a, b) for _, _, a, b in f["rows"]] + [-f["foot"][0], f["foot"][1]]
        return max(reach) if f["rows"] else (f["right"] - f["left"]) / 2

    def _scene(self, k: int, group: list[int], end: float) -> dict:
        """Stage a scene; when its people were made smaller to fit every pose they might take, stage it again
        spaced for the poses they really show side by side at the same moments."""
        import copy
        keep = copy.deepcopy((self.count, self.fresh, self.used, self.memory, self.first_seen, self.named,
                              self.out.notes, self.out.warnings, self.drawn_for, self.held_in, self.beside_in))
        self._need, self._order = None, None
        scene = self._scene_once(k, group, end)
        need, order, size = self._seen_need, self._seen_order, self._seen_size
        if size < self.fix["shrink"].get(f"l{group[0]}", 1.0) - 1e-3 and need:
            (self.count, self.fresh, self.used, self.memory, self.first_seen, self.named, self.out.notes,
             self.out.warnings, self.drawn_for, self.held_in, self.beside_in) = keep
            self._need, self._order = need, order
            scene = self._scene_once(k, group, end)
            self._need, self._order = None, None
        return scene

    def _pair_need(self, beats, on_t, off_t, order) -> dict:
        """At size 1, how far apart each two neighbours' feet must stand for the drawings they show at the same
        moments never to meet."""
        need = {}
        for a, b in zip(order, order[1:]):
            ts = sorted({x["t"] for c in (a, b) for x in beats[c]})
            worst = 0.0
            for t in ts:
                if not (on_t[a] <= t < off_t[a] and on_t[b] <= t < off_t[b]):
                    continue
                pa, pb = self._pose_at(beats[a], t), self._pose_at(beats[b], t)
                if not (pa["pose"] and pb["pose"]):
                    continue
                fa = self.b.figure(a, pa["pose"], 0.0, pa["flip"], 1.0)
                fb = self.b.figure(b, pb["pose"], 0.0, pb["flip"], 1.0)
                ra, lb = {}, {}
                for r0, r1, x0, x1 in fa["rows"]:
                    for k in range(int(r0 // self.BIN), int(r1 // self.BIN) + 1):
                        ra[k] = max(ra.get(k, 0.0), x1)
                for r0, r1, x0, x1 in fb["rows"]:
                    for k in range(int(r0 // self.BIN), int(r1 // self.BIN) + 1):
                        lb[k] = min(lb.get(k, 0.0), x0)
                worst = max([worst, *(ra[k] - lb[k] for k in ra if k in lb)])
            need[(a, b)] = worst
        return need

    def _scene_once(self, k: int, group: list[int], end: float) -> dict:
        lines = [self.lines[n - 1] for n in group]
        sid = lines[0].set
        scene_id = f"l{group[0]}"
        everyone = list(dict.fromkeys(c for ln in lines for c in ln.present))
        # the poses each person takes decide how wide they stand: choose first, place after
        size = self.fix["shrink"].get(scene_id, 1.0)
        beats: dict[str, list[dict]] = {c: [] for c in everyone}
        state: dict[str, tuple[str, bool] | None] = {c: None for c in everyone}
        t_start = lines[0].t0 - 0.07 if k else 0.0
        t_end = min(end, lines[-1].t1 + S.TAIL_S) if math.isinf(end) else end
        if math.isinf(end):
            t_end = max(ln.t1 for ln in self.voice) + S.TAIL_S
        on_t: dict[str, float] = {}
        off_t: dict[str, float] = {}
        enters, exits, walks = {}, {}, []
        marks, sounds, words, shots = [], [], [], []
        holds: list[dict] = []     # thing intervals: {"id","holder","t0","t1","hand": [(t, to)]}
        acts_t: list[tuple[float, Do, Ln]] = []
        for ln in lines:
            lo, hi = ln.t0 + 0.02, min(ln.t1, t_end - 0.12)
            fixed = [(d, self.word_t(ln, d.on) - 0.13) for d in ln.does if d.on]
            free = [d for d in ln.does if not d.on]
            for j, d in enumerate(free):
                d.t = lo + (hi - lo) * 0.7 * j / max(1, len(free))
            for d, t in fixed:
                # a handover needs time in the line for the other hand to hold it
                late = HAND_S + 0.4 if d.what and d.act in ("give", "take") and d.kind == "person" else 0.3
                d.t = min(max(t, lo), hi - late)
            for d in ln.does:
                acts_t.append((d.t, d, ln))
        acts_t.sort(key=lambda r: r[0])
        # when each line's feeling shows: after what the person does or has done to them
        self.feel_t = getattr(self, "feel_t", {})
        for ln in lines:
            for c in ln.feel:
                mine = [d.t for d in ln.does if d.who == c or d.to == c]
                t = (max(mine) + 0.55) if mine else ln.t0 + 0.4 * (ln.t1 - ln.t0)
                self.feel_t[(c, ln.n)] = min(t, ln.t1 - 0.4)
        # who comes and goes
        for c in everyone:
            first = next(ln for ln in lines if c in ln.present)
            lastl = [ln for ln in lines if c in ln.present][-1]
            mine = [r for r in acts_t if r[1].who == c]
            cue = [d.t for _, d, ln in mine if ln is first and d.on and d.act != "enter"]
            # a newcomer whose first act comes late in the scene's first line comes on just before it
            late = bool(k and first is lines[0] and cue and c != self.lead and min(cue) - t_start > 2.2)
            walk_in = [d.t for _, d, ln in mine if ln is first and d.act == "enter"]
            if first is not lines[0] or late or walk_in:
                if walk_in:
                    t = max(t_start + 0.05, walk_in[0]) if first is lines[0] else max(first.t0 + 0.02, walk_in[0])
                elif cue:
                    # shortly before the word of their first act, not at the line's start
                    t = max(first.t0 + 0.02, min(cue) - 1.3)
                else:
                    t = first.t0 + 0.02
                enters[c] = t
            on_t[c] = enters.get(c, t_start)
            leave = next((r for r in mine if r[1].act == "leave" or (r[1].act == "run" and r[1].kind != "person")),
                         None)
            if leave is not None:
                go = self.go_t(leave[1])
                # what the person does after leaving in the same line is shown first, then they go
                later = [r for r in mine if r[0] > leave[0] and r[2] is leave[2] and r[1] is not leave[1]]
                if later:
                    go = max(go, max(r[0] for r in later) + MOVE_S)
                    self.warn(f'line {leave[2].n}: {c} goes off ("{leave[1].free or leave[1].act}") before '
                              f'"{later[0][1].free or later[0][1].act}" in the same line, so {c} does that first and '
                              f'then goes: put the act that leaves last in line {leave[2].n} "does".')
                exits[c] = max(go, on_t[c] + 0.6)
            elif lastl is not lines[-1]:
                exits[c] = max(self.lines[lastl.n].t0 + 0.02, on_t[c] + 0.6)
            off_t[c] = exits.get(c, t_end)
        # places: wide enough apart for every pose each person will take
        self._enters = enters
        self._likely(lines)
        self.pairs = {}
        for ln in lines:
            for d in ln.does:
                if d.kind == "person":
                    key = tuple(sorted((d.who, d.to)))
                    self.pairs[key] = self.pairs.get(key, 0) + 1
        place_size = size
        xs = self._layout(everyone, sid, place_size)
        tries = 0
        while not self.fits(xs, place_size) and place_size > 0.6 and tries < 6:
            place_size *= 0.9
            xs = self._layout(everyone, sid, place_size)
            tries += 1
        size = place_size
        self._seen_size = size
        if not self.fits(xs, size):
            self.out.notes.append(f"line {group[0]}: {len(everyone)} people do not fit side by side even made "
                                  "smaller; fewer people on screen at once would read better.")
        x_now = dict(xs)

        def face(c: str, target_x: float | None, t: float) -> bool:
            facing = self.script_facing
            others = [x_now[o] for o in everyone if o != c and on_t[o] <= t + 1e-6 < off_t[o]] if target_x is None \
                else [target_x]
            goal = sum(others) / len(others) if others else self.W / 2
            right = goal >= x_now[c]
            return right != (facing == "right")

        def beat(c: str, t: float, options, target_x=None, kind="act") -> None:
            if not (on_t[c] - 1e-6 <= t < off_t[c] - 0.15):
                return
            near = [b for b in beats[c] if abs(b["t"] - t) < 0.45]
            before = [b for b in beats[c] if b["t"] < t - 0.45]
            cur = (before[-1]["pose"], before[-1]["flip"]) if before else None
            flip = face(c, target_x, t)
            p, fl = self.pick(c, tuple(options), cur, flip)
            if near:
                # two changes this close read as a flicker: the later act takes the moment
                for b in near:
                    key = (c, b["pose"], b["flip"])
                    self.count[key] = max(0, self.count.get(key, 1) - 1)
                near[0].update(pose=p, flip=fl, kind=near[0]["kind"] if near[0]["kind"] == "start" else kind,
                               opts=tuple(options))
                for b in near[1:]:
                    beats[c].remove(b)
            else:
                beats[c].append({"t": t, "pose": p, "flip": fl, "kind": kind, "opts": tuple(options)})
                beats[c].sort(key=lambda b: b["t"])
            state[c] = (p, fl)

        # starting poses
        for c in everyone:
            t = on_t[c]
            flip = face(c, None, t)
            p, fl = self.pick(c, self.fill_options(c, self.ln_at(t), t), None, flip, fill=True)
            beats[c].append({"t": t, "pose": p, "flip": fl, "kind": "start"})
            state[c] = (p, fl)
        # the acts
        exit_side: dict[str, str | None] = {}
        for t, d, ln in acts_t:
            a = ACTS[d.act]
            c = d.who
            target_x = x_now.get(d.to) if d.kind == "person" else None
            opts = self.act_options(d)
            if a.move and opts:
                # a moving act in plain words: its own drawing first, then the move
                beat(c, max(t, on_t[c] + 0.3) if c in enters else t, opts, target_x)
                opts = ()
            if a.move and scene_id not in self.fix["nowalk"]:
                tm = self.go_t(d)
                if d.act == "leave" or (d.act == "run" and d.kind != "person"):
                    side = d.to if d.to in ("left", "right") else None
                    exits[c] = exits.get(c, max(tm, on_t[c] + 0.6))
                    off_t[c] = exits[c]
                    exit_side[c] = side
                elif c in enters and abs(enters[c] - t) < 0.6:
                    pass                    # the walk in is the act
                else:
                    goal = self._goal(c, d, x_now, everyone, size, on_t, off_t, tm)
                    if goal is not None and abs(goal - x_now[c]) > 0.05 * self.W:
                        walks.append({"who": c, "t": tm, "to": goal})
                        x_now[c] = goal
            if d.what and d.act in ("give", "take") and d.kind == "person" and d.to in beats:
                # a handover: one holds it out, the other reaches, then holds it; nothing slides between hands
                if d.act == "give":
                    beat(c, t, opts, target_x)
                    beat(d.to, t + 0.35, ("take",), x_now[c], "reply")
                    beat(d.to, t + HAND_S, (self.thing_pose(d.to, "hold", d.what),), x_now[c], "act")
                else:
                    beat(d.to, t - 0.45, (self.thing_pose(d.to, "give", d.what),), x_now[c], "reply")
                    beat(c, t, ("take",), target_x)
                    beat(c, t + HAND_S, opts, target_x)
            else:
                if opts:
                    beat(c, t, opts, target_x)
                # the one acted on answers, unless the line says how they feel
                if d.kind == "person" and a.reply and d.to in beats and d.to not in ln.feel:
                    beat(d.to, t + 0.35, a.reply, x_now[c], "reply")
            if a.mark:
                marks.append({"mark": a.mark, "of": c, "t": t + 0.1, "end": ln.t1})
            if a.sound:
                sounds.append({"sound": f"sfx_{a.sound}", "t": t, "line": ln.n})
        for ln in lines:
            for c, f in ln.feel.items():
                if c not in beats:
                    continue
                mine = [d.t for d in ln.does if d.who == c or d.to == c]
                t = (max(mine) + 0.55) if mine else ln.t0 + 0.4 * (ln.t1 - ln.t0)
                t = min(t, ln.t1 - 0.4)
                opts, mk = FEELS[f]
                # an act drawn for this moment keeps it: the feeling shows as its mark
                if not any(abs(b["t"] - t) < 0.6 and b["kind"] == "act" and b["pose"] in self.drawn_for.get(c, {})
                           for b in beats[c]):
                    beat(c, t, opts, None, "feel")
                if mk:
                    marks.append({"mark": mk, "of": c, "t": t + 0.1, "end": ln.t1})
        for c in beats:
            beats[c].sort(key=lambda b: b["t"])
        self._fill(beats, state, on_t, off_t, walks, lines, everyone, face, scene_id)
        # a thing is in a hand only in drawings made with it, and only while the screenplay has it there
        hands = self._holding(lines, on_t, off_t)
        self._hands(beats, hands, off_t, everyone)
        self._unrepeat(beats, hands)
        self._one_holder(beats, off_t)
        self._seen_order = sorted(xs, key=xs.get)
        self._seen_need = None if walks else self._pair_need(beats, on_t, off_t, self._seen_order)
        # things not in a hand: on the floor
        items = self._things(lines, hands, xs, size)
        self.held_lines = hands
        # a name is shown on the line where the narration says it
        name_ev = {}
        for c in everyone:
            n = self.name_n.get(c)
            if n is None or n not in group or c in self.named:
                continue
            ln = self.lines[n - 1]
            hit = S.occurrences(ln.text, self.script.cast[c].name)
            t = self.word_t(ln, self.script.cast[c].name) if hit else ln.t0 + 0.1
            # a name said late in its line is tagged early enough to be read before the line ends
            t = max(ln.t0 + 0.1, min(t, ln.t1 - 2.0))
            t = max(t, on_t[c] + (0.6 if c in enters else 0.1), beats[c][0]["t"] + 0.1)
            if t < min(off_t[c], t_end) - 1.0:
                name_ev[c] = t
                self.named.add(c)
        self.name_ev = name_ev
        # the camera
        shots = self._shots(lines, k, beats, on_t, off_t, items, everyone, t_start, scene_id)
        # write the scene
        people = {}
        for c in everyone:
            first = beats[c][0]
            entry = {"at": round(xs[c] / self.W, 3), "pose": first["pose"]}
            if first["flip"]:
                entry["mirror"] = True
            if c in name_ev or (c in self.name_n and self.name_n[c] > group[-1]):
                entry["tag"] = False         # named on the line that says the name, not before
            if abs(size - 1.0) > 1e-3:
                entry["size"] = round(size, 3)
            if c in enters:
                entry["enter"] = {"by": "walk", "on": self.anc(enters[c])}
                # from the side where nobody already standing is in the way
                there = [x_now[o] for o in everyone if o != c and on_t[o] < enters[c] < off_t[o]]
                left = sum(1 for x in there if x < xs[c])
                right = len(there) - left
                if left != right:
                    entry["enter"]["from"] = "off_left" if left < right else "off_right"
            if c in exits:
                side = exit_side.get(c)
                gone = {"by": "walk", "on": self.anc(exits[c])}
                if side:
                    gone["to"] = f"off_{side}"
                entry["exit"] = gone
            people[c] = entry
            self.memory.setdefault(sid, {})[c] = x_now[c]
        out_beats = []
        for c in everyone:
            for b in beats[c][1:]:
                row = {"who": c, "pose": b["pose"], "on": self.anc(b["t"])}
                row["mirror"] = b["flip"]
                out_beats.append(row)
            for w in walks:
                if w["who"] == c:
                    cur = self._pose_at(beats[c], w["t"])
                    out_beats.append({"who": c, "walk": round(w["to"] / self.W, 3), "pose": cur["pose"],
                                      "mirror": cur["flip"], "on": self.anc(w["t"])})
        scene = {"id": scene_id, "start": "1" if k == 0 else str(group[0]), "set": sid, "people": people,
                 "beats": out_beats, "things": items, "shots": shots,
                 "marks": [self._mark(m) for m in marks
                           if m["of"] in beats and on_t[m["of"]] <= m["t"] < off_t[m["of"]] - 0.2]}
        snd, said = [], set()
        for s in sounds:
            if s["line"] in said:
                continue
            said.add(s["line"])
            snd.append({"sound": s["sound"], "on": self.anc(s["t"])})
        if snd:
            scene["sounds"] = snd
        for ln in lines:
            if ln.say and ln.n not in self.fix["nocard"]:
                # a card belongs to its line, and an opening card is gone before the story gets going
                end = min(ln.t1, ln.t0 + SAY_MAX_S, t_end - 0.1)
                row = {"text": ln.say, "on": self.anc(ln.t0 + 0.15)}
                if end > ln.t0 + 1.2:
                    row["until"] = self.anc(end)
                words.append(row)
        for c, t in name_ev.items():
            who = self.script.cast[c]
            role = "" if c in self.fix["norole"] else who.role
            if c in self.fix["namecard"]:
                # no room for a tag by the head: the name goes on a card, over a close shot of this person alone
                if c in self.fix["noname"]:
                    continue
                last = S.TAG_MIN_S if c in self.fix["shortname"] else 2.0
                words.append({"text": who.name + (f" · {role}" if role else ""), "on": self.anc(t),
                              "until": self.anc(min(t + last, off_t[c] - 0.1, t_end - 0.1))})
            else:
                words.append({"kind": "tag", "of": c, "on": self.anc(t),
                              "until": self.anc(min(t + 2.2, off_t[c] - 0.1, t_end - 0.1))})
        if words:
            scene["words"] = words
        self._nods(scene, beats, walks, on_t, off_t, t_start, t_end, everyone)
        return scene

    def _mark(self, m: dict) -> dict:
        """A mark belongs to its line: it is gone when the next line starts."""
        row = {"mark": m["mark"], "of": m["of"], "on": self.anc(m["t"])}
        row["until"] = self.anc(max(m["t"] + 0.4, min(m["t"] + 1.6, m["end"] + 0.05)))
        return row

    def _nods(self, scene, beats, walks, on_t, off_t, t_start, t_end, everyone) -> None:
        """Something lands every two seconds: a nod in each longer stretch where nothing else does."""
        quiet = float(self.limits["quiet_max_s"]) - 0.25
        ev = [t_start] + [b["t"] for c in everyone for b in beats[c]] + [w["t"] for w in walks]
        ev += list(on_t.values()) + [t for t in off_t.values() if t < t_end]
        for key in ("things", "shots", "marks"):
            ev += [self._t_of(r) for r in scene.get(key, [])]
        voice_end = max(v.t1 for v in self.voice)
        end = min(t_end, voice_end)
        ev = sorted(t for t in ev if t_start - 1e-6 <= t < end) + [end]
        for a, b in zip(ev, ev[1:]):
            k = 1
            while (b - a) / k > quiet:
                k += 1
            for j in range(1, k):
                t = a + (b - a) * j / k
                who = next((c for c in everyone if on_t[c] + 0.3 <= t < off_t[c] - 0.3
                            and not any(w["who"] == c and w["t"] <= t < w["t"] + 1.0 for w in walks)), None)
                if who is not None:
                    scene["beats"].append({"who": who, "nod": self.anc(t)})

    def _untagged(self, rep) -> set:
        """Named people the film does not name on screen in the line where they first appear."""
        out = set()
        if not rep.compiled:
            return out
        words = [w for sc in rep.compiled["scenes"] for w in sc["words"]]
        for c in self.name_n:
            if c in self.fix["namecard"]:
                continue
            name = self.script.cast[c].name
            if not any((w["kind"] == "tag" and str(w.get("of") or "").split("#")[0] == c)
                       or (w["kind"] == "card" and name in (w.get("text") or "")) for w in words):
                out.add(c)
        return out

    def _pose_at(self, bl: list[dict], t: float) -> dict:
        cur = bl[0]
        for b in bl:
            if b["t"] <= t + 1e-9:
                cur = b
        return cur

    def _goal(self, c, d: Do, x_now, everyone, size, on_t, off_t, t) -> float | None:
        """Where a walk ends: beside the person walked to, on the slot named, never through someone."""
        if d.kind == "person" and d.to in x_now:
            tx = x_now[d.to]
            goal = tx - self.sep(c, d.to, size) - 8 if x_now[c] < tx else tx + self.sep(d.to, c, size) + 8
        elif d.kind == "side" and SIDES.get(d.to) is not None:
            goal = SIDES[d.to] * self.W
        else:
            return None
        lo, hi = sorted((x_now[c], goal))
        for o in everyone:
            if o == c or not (on_t[o] <= t < off_t[o]):
                continue
            near = self.sep(c, o, size) if goal < x_now[o] else self.sep(o, c, size)
            if lo - 1 <= x_now[o] <= hi + 1 or abs(x_now[o] - goal) < near:
                return None
        bw = self.core(c, size)
        return min(max(goal, self.safe_x[0] + bw), self.safe_x[1] - bw)

    def _fill(self, beats, state, on_t, off_t, walks, lines, everyone, face, scene_id) -> None:
        """No pose held over the limit and every line with a pose change: whoever holds too long takes another pose."""
        # a new drawn moment every REACT_S: an act, its next drawing, or a reaction
        limit = max(1.2, min(REACT_S, min(self.hold_max, 3.0) * self.fix["hold"] - 0.45))
        for c in everyone:
            bl = beats[c]
            k = 0
            while k < len(bl):
                t0 = bl[k]["t"]
                t1 = bl[k + 1]["t"] if k + 1 < len(bl) else off_t[c]
                walking = sum(max(0.0, min(w["t"] + 0.8, t1) - max(w["t"], t0)) for w in walks if w["who"] == c)
                if t1 - t0 - walking > limit:
                    t = t0 + min(limit, (t1 - t0) / 2)
                    nxt = bl[k + 1]["pose"] if k + 1 < len(bl) else None
                    cur = (bl[k]["pose"], bl[k]["flip"])
                    opts = bl[k].get("opts") if bl[k]["kind"] in ("act", "feel", "reply", "more") else None
                    # the act goes on in another drawn drawing of it; else the person reacts (never the same
                    # drawing turned round)
                    more = tuple(q for q in opts or () if self.drawn(c, q) and q != cur[0])
                    if more and self._line_of(t0) is self._line_of(t):
                        p, fl = self.pick(c, more, cur, bl[k]["flip"], avoid=nxt)
                        bl.insert(k + 1, {"t": t, "pose": p, "flip": fl, "kind": "more", "opts": opts})
                    else:
                        p, fl = self.pick(c, self.fill_options(c, self.ln_at(t), t), cur, bl[k]["flip"], fill=True,
                                          avoid=nxt)
                        bl.insert(k + 1, {"t": t, "pose": p, "flip": fl, "kind": "fill"})
                k += 1
        for ln in lines:
            if any(ln.t0 - 0.3 <= b["t"] < ln.t1 for c in everyone for b in beats[c]) or \
                    any(ln.t0 - 0.3 <= w["t"] < ln.t1 for w in walks):
                continue
            who = next((c for c in ln.present if c in beats and on_t[c] <= ln.t0 + 0.5 < off_t[c] - 0.3), None)
            if who is None:
                continue
            t = (ln.t0 + ln.t1) / 2
            cur = self._pose_at(beats[who], t)
            nxt = next((b["pose"] for b in beats[who] if b["t"] > t), None)
            p, fl = self.pick(who, self.fill_options(who, ln, t), (cur["pose"], cur["flip"]), cur["flip"], fill=True,
                              avoid=nxt)
            beats[who].append({"t": t, "pose": p, "flip": fl, "kind": "fill"})
            beats[who].sort(key=lambda b: b["t"])

    def _line_of(self, t: float):
        return next((v for v in reversed(self.voice) if v.t0 <= t + 1e-6), self.voice[0])

    def _unrepeat(self, beats, hands=()) -> None:
        """A beat that shows what the person already shows is no change: another drawing, else turned round (a
        person holding a thing turns round with it)."""
        for c, bl in beats.items():
            for k in range(1, len(bl)):
                a, b = bl[k - 1], bl[k]
                if (a["pose"], a["flip"]) != (b["pose"], b["flip"]):
                    continue
                if self.pose_thing(c, b["pose"]):
                    b["flip"] = not b["flip"]
                    continue
                nxt = bl[k + 1]["pose"] if k + 1 < len(bl) else None
                self.count[(c, b["pose"], b["flip"])] = max(0, self.count.get((c, b["pose"], b["flip"]), 1) - 1)
                p, fl = self.pick(c, self.fill_options(c, self.ln_at(b["t"]), b["t"]), (a["pose"], a["flip"]), a["flip"],
                                  fill=True, avoid=nxt)
                b.update(pose=p, flip=fl)

    def _one_holder(self, beats, off_t) -> None:
        """One thing is in one pair of hands at a time: whoever gets it holds it once the other has let go."""
        def spans(c):
            bl = beats[c]
            for k, b in enumerate(bl):
                tid = self.pose_thing(c, b["pose"]) if b["pose"] else None
                if tid:
                    yield tid, b, bl[k + 1]["t"] if k + 1 < len(bl) else off_t[c]
        for _ in range(3):
            moved = False
            rows = [(c, tid, b, end) for c in beats for tid, b, end in spans(c)]
            for c, tid, b, end in rows:
                for o, t2, b2, end2 in rows:
                    if o == c or t2 != tid or not (b2["t"] < b["t"] < end2):
                        continue
                    # c takes it while o still shows it: c's drawing waits until o's ends
                    if end2 + 0.02 < end - 0.2:
                        b["t"] = end2 + 0.02
                        moved = True
            if not moved:
                break
        for c in beats:
            beats[c].sort(key=lambda b: b["t"])

    # ---------------------------------------------------------- things
    def _holding(self, lines, on_t, off_t) -> list[list]:
        """[person, thing, from, to, moment]: who has a thing in the hands when. Only on a line whose does uses it or
        whose "thing" gives it to someone, until that person does something else; a handover moves it at HAND_S after
        the act; an act in plain words holds it for its own drawing only (moment)."""
        ivs = []
        ends: dict[tuple, float] = {}
        for ln in lines:
            cur: dict[str, list] = {}

            def close(tid, t):
                c, t0, moment = cur.pop(tid)
                if t > t0 + 0.05:
                    ivs.append([c, tid, t0, t, moment])
                    ends[(c, tid)] = t

            def since(c, tid, t):
                # still in the hands from the line before: no putting down in between
                return ln.t0 if abs(ends.get((c, tid), -9) - ln.t0) < 0.6 else t
            for tid, w in ln.hold.items():
                if w and w in on_t:
                    cur[tid] = [w, ln.t0, False]
            for d in sorted(ln.does, key=lambda d: d.t):
                tid, a = d.what, ACTS[d.act]
                for other in [x for x, v in cur.items() if v[0] == d.who and x != tid and ln.hold.get(x) != d.who]:
                    close(other, d.t)
                if not tid:
                    continue
                if d.act in ("give", "take") and d.kind == "person":
                    src, dst = (d.who, d.to) if d.act == "give" else (d.to, d.who)
                    start = d.t - (0.45 if d.act == "take" else 0.0)
                    if tid in cur and cur[tid][0] != src:
                        close(tid, start)
                    if tid not in cur:
                        cur[tid] = [src, since(src, tid, start), False]
                    cur[tid][2] = "give"
                    close(tid, d.t + HAND_S)
                    cur[tid] = [dst, d.t + HAND_S, False]
                elif a.thing or d.free or (d.act == "grab" and d.kind != "person"):
                    if tid in cur and cur[tid][0] == d.who and not cur[tid][2]:
                        continue
                    if tid in cur:
                        close(tid, d.t)
                    # a thing put away is gone after that drawing; one in use stays in the hands to the line's end
                    moment = bool(d.free and PUT_AWAY.search(d.free)) and ln.hold.get(tid) != d.who
                    cur[tid] = [d.who, d.t if moment else since(d.who, tid, d.t), moment]
            for tid in list(cur):
                close(tid, ln.t1)
        out: list[list] = []
        for c, tid, a, b, moment in sorted(ivs, key=lambda r: (r[0], r[1], r[2])):
            if c not in on_t:
                continue
            a, b = max(a, on_t[c]), min(b, off_t[c])
            if b <= a + 0.05:
                continue
            if out and out[-1][:2] == [c, tid] and a - out[-1][3] < 0.5 and moment is not True \
                    and out[-1][4] is not True:
                out[-1][3] = max(out[-1][3], b)
                out[-1][4] = moment or out[-1][4]
            else:
                out.append([c, tid, a, b, moment])
        return out

    @staticmethod
    def held_at(hands: list[list], c: str, t: float) -> str | None:
        return next((h[1] for h in hands if h[0] == c and h[2] - 1e-6 <= t < h[3] - 1e-6), None)

    def _hands(self, beats, hands, off_t, everyone) -> None:
        """Every drawing shows the hands as they are: while a thing is held, the act's own drawing with it or the
        person holding it, by turns; an empty-handed reaction otherwise; a change where the thing comes and goes."""
        own: dict[int, str] = {}
        for k, h in enumerate(hands):
            c, tid = h[0], h[1]
            bl = beats.get(c)
            if not bl:
                continue
            # the act's own drawing starts the holding, even when it landed a moment earlier
            mine = [x for x in bl if x["pose"] and self.pose_thing(c, x["pose"]) == tid
                    and h[2] - 0.6 <= x["t"] < h[3]]
            if mine:
                h[2] = min(h[2], mine[0]["t"])
                own[k] = mine[0]["pose"]
            if h[4] == "give":
                # holding it out until the other hand has it: no other drawing in between
                out = next((x["t"] for x in bl if x["pose"] and x["pose"].startswith("give_")
                            and self.pose_thing(c, x["pose"]) == tid and h[2] - 0.1 <= x["t"] < h[3]), None)
                if out is not None:
                    bl[:] = [x for x in bl if not (out < x["t"] < h[3] and x["kind"] in ("fill", "more", "feel"))]
            elif h[4]:
                # an act in plain words: the thing is in the hands for that one drawing
                nxt = [x["t"] for x in bl if x["t"] > h[2] + 0.3]
                h[3] = min(h[3], nxt[0]) if nxt else h[3]
            a, b = h[2], h[3]
            if not any(a - 0.05 <= x["t"] <= a + 0.3 for x in bl):
                bl.append({"t": a, "pose": None, "flip": self._pose_at(bl, a)["flip"], "kind": "hold"})
            if b < off_t[c] - 0.4 and not any(b - 0.05 <= x["t"] <= b + 0.4 for x in bl):
                bl.append({"t": b + 0.02, "pose": None, "flip": self._pose_at(bl, b)["flip"], "kind": "fill"})
            bl.sort(key=lambda x: x["t"])
        for c in everyone:
            prev = None
            last: dict[str, str] = {}
            for x in beats[c]:
                k = next((k for k, h in enumerate(hands)
                          if h[0] == c and h[2] - 1e-6 <= x["t"] + 1e-3 < h[3] - 1e-6), None)
                h = hands[k][1] if k is not None else None
                th = self.pose_thing(c, x["pose"]) if x["pose"] else None
                if h and th == h and x["kind"] in ("act", "reply", "start") and not x["pose"].startswith("hold_"):
                    last[h] = x["pose"]
                if h and th != h:
                    # by turns: the latest act's own drawing and the person holding it
                    act = last.get(h) or own.get(k)
                    hold = self.thing_pose(c, "hold", h)
                    x["pose"] = act if act and prev is not None and prev["pose"] != act else hold
                    self.used[c].add(x["pose"])
                elif not h and (th or x["pose"] is None):
                    cur = (prev["pose"], prev["flip"]) if prev and prev["pose"] else None
                    x["pose"], x["flip"] = self.pick(c, self.fill_options(c, self.ln_at(x["t"]), x["t"]), cur, x["flip"],
                                                     fill=True)
                    x["kind"] = "fill"
                prev = x

    def ln_at(self, t: float) -> Ln:
        return self.lines[self._line_of(t).i - 1]

    def _things(self, lines, hands, xs, size) -> list[dict]:
        """A thing that is not in a hand is a picture of its own: it lies on the floor on the lines that put it there
        or point at it, and goes when someone picks it up (into a drawing of them holding it) or the line ends."""
        floor_x = self._floor_spots(xs, size)
        ivs: dict[str, list[list[float]]] = {}
        for k, ln in enumerate(lines):
            lo = ln.t0 + 0.02
            hi = lines[k + 1].t0 + 0.02 if k + 1 < len(lines) else math.inf
            picked = {d.what: d.t for d in ln.does if d.what and d.act in ("take", "grab") and d.kind != "person"}
            lying = {tid for tid, w in ln.hold.items() if w is None}
            lying |= {d.what for d in ln.does if d.what and d.kind == "thing" and not ACTS[d.act].thing
                      and not d.free and d.act not in ("take", "grab")}
            lying |= set(picked)
            for tid in lying:
                ivs.setdefault(tid, []).append([lo, picked[tid] + 0.05 if tid in picked else hi])
        # a thing put down and used again later in the scene lies there in between: things have weight
        by_thing: dict[str, list] = {}
        for h in hands:
            by_thing.setdefault(h[1], []).append(h)
        for tid, hs in by_thing.items():
            hs.sort(key=lambda h: h[2])
            for a, b in zip(hs, hs[1:]):
                if b[2] - a[3] > 0.3 and a[4] is not True:
                    ivs.setdefault(tid, []).append([a[3], b[2]])
        out = []
        for tid in sorted(ivs):
            held = sorted((h[2], h[3]) for h in hands if h[1] == tid)
            spans = []
            for a, b in sorted(ivs[tid]):
                # never on the floor while in a hand
                for ha, hb in held:
                    if ha < b and hb > a:
                        if ha > a + 0.3:
                            spans.append([a, ha])
                        a = max(a, hb)
                if b > a + 0.3:
                    spans.append([a, b])
            merged: list[list[float]] = []
            for a, b in sorted(spans):
                if merged and a <= merged[-1][1] + 0.05:
                    merged[-1][1] = max(merged[-1][1], b)
                else:
                    merged.append([a, b])
            for a, b in merged:
                out.append(self._floor(tid, a, floor_x))
                if not math.isinf(b):
                    picked_up = any(abs(ha - b) < 0.1 for ha, _ in held) or any(
                        d.what == tid and d.act in ("take", "grab") and abs(d.t + 0.05 - b) < 0.1
                        for ln in lines for d in ln.does)
                    out.append({"prop": tid, "do": "leave", "on": self.anc(b), "by": "cut" if picked_up else "poof"})
        return sorted(out, key=lambda r: self._t_of(r))

    def _t_of(self, row: dict) -> float:
        b = self.b
        return b.anchor(row["on"], "word", "director") or 0.0

    def _floor_spots(self, xs: dict, size: float) -> list[tuple[float, float]]:
        """Places on the floor clear of everyone's feet, best first: (x, room to the nearest feet)."""
        taken = [(x - self.ext(c, size)[1], x + self.ext(c, size)[1]) for c, x in xs.items()]
        spots = []
        for k in range(41):
            x = self.safe_x[0] + (self.safe_x[1] - self.safe_x[0]) * k / 40
            room = min([abs(x - (a + b) / 2) - (b - a) / 2 for a, b in taken] or [self.W])
            spots.append((x, room))
        # the middle first when it is free, else the place furthest from the feet
        return sorted(spots, key=lambda s: (s[1] < 0.1 * self.W, -min(s[1], 0.1 * self.W),
                                            abs(s[0] - self.W / 2)))

    def _floor(self, tid: str, t: float, spots: list[tuple[float, float]]) -> dict:
        """A thing on the floor, wholly inside the safe area."""
        w = (self.script.things[tid].w or 0.16) * self.W
        lo, hi = self.safe_x[0] + w / 2 + 4, self.safe_x[1] - w / 2 - 4
        inside = [s for s in spots if lo <= s[0] <= hi]
        clear = [s for s in inside if s[1] >= w / 2 + 0.02 * self.W]
        if clear:
            x = min(clear, key=lambda s: abs(s[0] - self.W / 2))[0]
        else:
            x = max(inside, key=lambda s: s[1])[0] if inside else min(max(self.W / 2, lo), hi)
        return {"prop": tid, "do": "appear", "at": round(x / self.W, 3), "level": "floor", "on": self.anc(t),
                "by": "drop"}

    # ---------------------------------------------------------- the camera
    def _shots(self, lines, k, beats, on_t, off_t, items, everyone, t_start, scene_id) -> list[dict]:
        """Wide on a new set; close on a feeling, on the thing acted on and on a named person's first appearance;
        a cut at every line or two and never one framing for more than about four seconds."""
        cuts: list[dict] = [{"t": t_start, "kind": "wide", "of": None, "pri": 9}]
        things_on = []
        for row in items:
            if row["do"] == "appear":
                things_on.append([row["prop"], self._t_of(row), math.inf])
            elif row["do"] == "leave":
                for k in things_on:
                    if k[0] == row["prop"] and k[2] == math.inf:
                        k[2] = self._t_of(row)

        def up(c, t):
            return c in on_t and on_t[c] + 0.05 <= t < off_t[c] - 0.3

        def thing_up(tid, t):
            # on stage from a moment before the shot to after it
            return any(p == tid and a <= t + 0.1 and b > t + 1.0 for p, a, b in things_on)

        for ln in lines:
            want = []
            main = next((d.who for d in ln.does if up(d.who, ln.t0 + 0.3)), None) or \
                next((c for c in ln.present if up(c, ln.t0 + 0.3)), None)
            if ln.show:
                ppl = [s for s in ln.show if s in self.script.cast and up(s, ln.t0 + 0.1)]
                th = [s for s in ln.show if s in self.script.things]
                if "wide" in ln.show:
                    want.append({"t": ln.t0, "kind": "wide", "of": None, "pri": 8})
                elif ppl:
                    want.append({"t": ln.t0, "kind": "close" if len(ppl) == 1 else "mid",
                                 "of": ppl[0] if len(ppl) == 1 else ppl, "pri": 8})
                elif th and thing_up(th[0], ln.t0 + 0.4):
                    want.append({"t": ln.t0 + 0.4, "kind": "close", "of": th[0], "pri": 8})
                elif th:
                    who = next((h[0] for h in self.held_lines if h[1] == th[0] and h[2] < ln.t1 and h[3] > ln.t0
                                and up(h[0], max(ln.t0, h[2]) + 0.1)), None)
                    if who:
                        t = max(ln.t0, next(h[2] for h in self.held_lines if h[0] == who and h[1] == th[0]
                                            and h[2] < ln.t1 and h[3] > ln.t0))
                        want.append({"t": t + 0.1, "kind": "mid", "of": who, "pri": 8})
            elif ln is not lines[0]:
                last = cuts[-1]
                if last["kind"] == "wide" and main:
                    want.append({"t": ln.t0, "kind": "mid", "of": main, "pri": 1})
                else:
                    want.append({"t": ln.t0, "kind": "wide", "of": None, "pri": 1})
            for c in ln.present:
                if c in self.first_seen or not self.script.cast[c].name or c not in on_t:
                    continue
                self.first_seen.add(c)
                t = max(ln.t0, on_t[c]) + (1.0 if on_t[c] > ln.t0 - 0.1 and c in [x for x in on_t if on_t[x] > t_start]
                                           else 0.1)
                if ln is lines[0] and k == 0 and t < 1.6:
                    continue
                if up(c, t + 0.2):
                    want.append({"t": t, "kind": "mid", "of": c, "pri": 7})
            for d in ln.does:
                a = ACTS[d.act]
                if d.act in ("give", "take") and d.kind == "person" and up(d.who, d.t) and up(d.to, d.t):
                    # a handover is seen in both hands
                    want.append({"t": d.t - 0.3, "kind": "mid", "of": [d.who, d.to], "pri": 7})
                elif a.close == "thing" and d.what and thing_up(d.what, d.t + 0.5):
                    want.append({"t": d.t + 0.6, "kind": "close", "of": d.what, "pri": 5})
                elif (a.close == "thing" or d.free) and d.what and up(d.who, d.t):
                    # the thing is in the drawing of the hands: the shot takes in the person down to the hands
                    want.append({"t": d.t + 0.1, "kind": "mid", "of": d.who, "pri": 5})
                elif a.close == "actor" and up(d.who, d.t):
                    want.append({"t": d.t, "kind": "close", "of": d.who, "pri": 5})
            for c, t in self.name_ev.items():
                if ln.t0 <= t < ln.t1 and up(c, t):
                    # the one named fills the picture: a card then names nobody else
                    card = c in self.fix["namecard"]
                    want.append({"t": t - 0.1, "kind": "close" if card else "mid", "of": c, "pri": 9 if card else 7})
            for c in ln.feel:
                fb = [b for b in beats.get(c, []) if b["kind"] == "feel" and ln.t0 - 0.2 <= b["t"] < ln.t1]
                if fb and up(c, fb[0]["t"]):
                    want.append({"t": fb[0]["t"], "kind": "close", "of": c, "pri": 6})
            want.sort(key=lambda w: w["t"])
            for w in want:
                w["t"] = min(max(w["t"], ln.t0 - 0.05), ln.t1 - 0.5)
                who = [w["of"]] if isinstance(w["of"], str) else list(w["of"] or [])
                who = [c for c in who if c in self.script.cast]
                if who:
                    # a shot of someone starts once they are on stage, and is dropped when they are not there then
                    w["t"] = max([w["t"]] + [on_t[c] + 0.1 for c in who if c in on_t])
                    if not all(up(c, w["t"] + 0.05) for c in who) or w["t"] > ln.t1 - 0.3:
                        continue
                if any(sid == scene_id and abs(w["t"] - t) < 0.12 for sid, t in self.fix["noshot"]):
                    continue
                prev = cuts[-1]
                if w["t"] - prev["t"] < CUT_MIN_S:
                    if w["pri"] > prev["pri"] and not prev.get("start") and prev["t"] > t_start + 0.01 and \
                            (len(cuts) < 2 or w["t"] - cuts[-2]["t"] >= CUT_MIN_S):
                        cuts[-1] = w
                    continue
                if prev["kind"] == w["kind"] and prev["of"] == w["of"]:
                    continue
                cuts.append(w)
            # never one framing for long
            end = ln.t1
            j = 0
            while j < len(cuts):
                a = cuts[j]
                b = cuts[j + 1]["t"] if j + 1 < len(cuts) else end
                if a["t"] >= ln.t0 - 1.0 and b - a["t"] > SAME_FRAME_S and b - a["t"] > 2 * CUT_MIN_S:
                    t = a["t"] + (b - a["t"]) / 2
                    who = next((c for c in ln.present if up(c, t)), None)
                    alt = {"t": t, "kind": "wide", "of": None, "pri": 0} if a["kind"] != "wide" or not who else \
                        {"t": t, "kind": "mid", "of": who, "pri": 0}
                    cuts.insert(j + 1, alt)
                j += 1
        rows = []
        for c in cuts[1:]:
            row = {"shot": c["kind"], "on": self.anc(c["t"])}
            if c["of"] is not None:
                row["of"] = c["of"]
            rows.append(row)
        return rows

    # ---------------------------------------------------------- what the story rules still say
    def _repair(self, errors: list[str]) -> bool:
        """Change the staging for what the story rules refused; False when nothing more can be changed."""
        changed = False
        for e in errors:
            m = re.search(r"scene (l\d+)", e)
            sc = m.group(1) if m else None
            if ("overlap" in e or "edge of the canvas" in e) and sc:
                if sc not in self.fix["nowalk"]:
                    self.fix["nowalk"].add(sc)
                else:
                    self.fix["shrink"][sc] = max(0.6, self.fix["shrink"].get(sc, 1.0) * 0.88)
                changed = True
            elif "is not on stage" in e and " shot " in e and sc:
                m2 = re.search(r"is at ([0-9.]+) s", e)
                if m2 and (sc, float(m2.group(1))) not in self.fix["noshot"]:
                    self.fix["noshot"].add((sc, float(m2.group(1))))
                    changed = True
            elif " holds " in e:
                if self.fix["hold"] > 0.6:
                    self.fix["hold"] *= 0.85
                    changed = True
            elif "is shown" in e and "times" in e:
                m2 = re.match(r'(\S+) "([^"]+)" is shown (\d+) times (mirrored|the same way round).*the limit is '
                              r'(\d+)', e)
                if m2:
                    key = (m2.group(1), m2.group(2), m2.group(4) == "mirrored")
                    over = int(m2.group(3)) - int(m2.group(5))
                    self.fix["spent"][key] = self.fix["spent"].get(key, 0) + max(1, over)
                    changed = True
            elif "px wide at the smallest size" in e and any(
                    w.name and w.role and f'"{w.name} · {w.role}"' in e for w in self.script.cast.values()):
                for c, who in self.script.cast.items():
                    if who.role and f'"{who.name} · {who.role}"' in e and c not in self.fix["norole"]:
                        self.fix["norole"].add(c)
                        changed = True
            elif re.search(r'the role "[^"]*" is about', e):
                for c, who in self.script.cast.items():
                    if who.role and f'the role "{who.role}"' in e and c not in self.fix["norole"]:
                        self.fix["norole"].add(c)
                        changed = True
            elif "has no room over or beside the head" in e:
                m2 = re.search(r"the tag of (\S+?) has no room", e)
                c = m2.group(1).split("#")[0] if m2 else None
                if c in self.script.cast and c not in self.fix["namecard"]:
                    self.fix["namecard"].add(c)
                    changed = True
            elif "lies on a face" in e and "card" in e:
                for ln in self.lines:
                    if ln.say and ln.say in e:
                        self.fix["nocard"].add(ln.n)
                        changed = True
                for c in sorted(self.fix["namecard"] - self.fix["noname"]):
                    if self.script.cast[c].name and f'"{self.script.cast[c].name}' in e:
                        # a shorter name card first, then none (the narration names them)
                        self.fix["noname" if c in self.fix["shortname"] else "shortname"].add(c)
                        changed = True
        return changed

    def _for_model(self, e: str) -> str:
        m = re.search(r"scene l(\d+)", e)
        ln = int(m.group(1)) if m else None
        lm = re.search(r"\bline (\d+)", e)
        ln = int(lm.group(1)) if lm else ln
        where = f"line {ln}" if ln else "the film"
        thing = next((t for t in self.script.things if f"and {t} (" in e or f"{t} reaches" in e), None)
        if thing and ("overlap" in e or "edge" in e):
            fix = f"make things.{thing}.w smaller, or put it on a line with fewer people"
        elif ("overlap" in e or "edge of the canvas" in e or "do not fit" in e) and \
                any(f"{p} at" in e or f"{p}'s" in e or f" {p} " in e for p in self.script.cast):
            fix = f"put fewer people on screen at once around {where}"
        elif "edge of the canvas" in e or "overlap" in e:
            fix = f'take the thing out of {where}\'s "thing" (it lies on the floor), or give the line fewer people'
        elif " holds " in e:
            fix = f"give {where} a second act or a feel on a later word"
        elif "is not on stage" in e:
            fix = f'give {where} a "show" of someone who is there from its start'
        elif "lies on a face" in e:
            fix = f'leave out the "say" card of {where}, or give it a wide "show"'
        elif "role" in e or "name tag" in e or "tag of" in e:
            fix = "make cast.<person>.name and cast.<person>.role shorter (a word or two each)"
        else:
            fix = f"change what {where} shows (its does, show or say)"
        return f"{where}: the director could not stage this: {e} The screenplay is fine; to get round it, {fix}."


def for_screenplay(text: str) -> str:
    """A compile warning about a directed film, said as what to change in the screenplay."""
    m = re.match(r'nothing new lands from (.*?) \(scene \S+\): add a mark, a nod or a word on "(\d+)(?::([^"#]+))?',
                 text)
    if m:
        on = f' with "on": "{m.group(3)}"' if m.group(3) else ""
        return (f"nothing new lands from {m.group(1)}: give line {m.group(2)} one more act{on} in the screenplay "
                '"does" (or a "feel").')
    return text


# ------------------------------------------------------------------ the file
def script_path(root: Path) -> Path:
    return Path(root) / SCRIPT_FILE


def read(root: Path) -> tuple[dict | None, str]:
    path = script_path(root)
    if not path.is_file():
        return None, f'no {SCRIPT_FILE} yet: write one with story(p, "direct", script={{...}})'
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        return None, f"{SCRIPT_FILE} is not valid JSON ({exc}): write it again"
    return (data, "") if isinstance(data, dict) else (None, f"{SCRIPT_FILE} must hold one JSON object")


def save(root: Path, data: dict) -> None:
    D.write_json(script_path(root), data)


def direct(root: Path, data: dict) -> Directed:
    return Director(Path(root), data).run()


def check(root: Path, data: dict | None = None) -> Directed:
    """The screenplay's own checks and the plot checks, without staging (data None: the saved screenplay)."""
    if data is None:
        data, why = read(root)
        if data is None:
            return Directed(errors=[why])
    return Director(Path(root), data).run(stage=False)


STAMP = Path("build") / "directed.json"


def _digest(data) -> str:
    return hashlib.sha1(json.dumps(data, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()


def stamp(root: Path, data: dict | None, story: dict | None = None) -> None:
    """Record that story.json (story) was directed from this screenplay (data None: story.json was replaced by hand
    or did not compile)."""
    path = Path(root) / STAMP
    if data is None:
        path.unlink(missing_ok=True)
        return
    D.write_json(path, {"screenplay": _digest(data), "story": _digest(story)})


def restamp(root: Path, before: dict, after: dict) -> None:
    """story.json was patched from a directed version: the stamp follows it."""
    path = Path(root) / STAMP
    try:
        done = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    if isinstance(done, dict) and done.get("story") == _digest(before):
        D.write_json(path, {**done, "story": _digest(after)})


def verdict(root: Path) -> tuple[bool, list[str]]:
    """(ok, problems): story.json is the one directed from the saved screenplay (or a patch of it), and that
    screenplay passes its checks."""
    data, why = read(root)
    if data is None:
        return False, [why]
    try:
        done = json.loads((Path(root) / STAMP).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        done = None
    if not isinstance(done, dict) or done.get("screenplay") != _digest(data):
        return False, [f'story.json was not directed from the saved {SCRIPT_FILE}: call story(p, "direct") and fix '
                       "what it names"]
    try:
        story = json.loads(S.story_path(root).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        story = None
    if done.get("story") != _digest(story):
        return False, [f'story.json was changed after story(p, "direct") wrote it (by hand, not by "patch"): call '
                       'story(p, "direct") again']
    d = check(root, data)
    return not d.errors, d.errors

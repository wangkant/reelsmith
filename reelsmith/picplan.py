"""The picture plan: per narration line, what the viewer sees every 1.5-2 s (who, doing exactly what, holding what,
where). The director refuses a plan that is generic, thin or stuck in one place, then stages it picture by picture:
only the people a picture names, big, two of them facing each other, one drawing per moment with the thing drawn in
the hands. Drawing goes in two steps (places, sheets and three key moments first, looked at before the rest), and a
render is followed by one sentence per review sheet before the next render."""
from __future__ import annotations

import difflib
import hashlib
import json
import math
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field

from . import cues as C
from . import document as D
from . import story as S
from .storyboard import drawable
from .stock import ARMS_UP
from .timeexpr import TAIL_S

DOES_MAX = 140                  # characters of what a person does in one picture
STRETCH_MAX = 3.0               # a picture held longer than this needs the next one
PIC_MIN = S.SCENE_MIN_S         # a picture shorter than this cannot be seen
GENERIC_SHARE = 0.1             # pictures that say nothing visible a film may have
PLACE_SHARE = 0.4               # of the film's time, one place at most
CARD_MAX_HAN, CARD_MAX_WORDS = 6, 3
KEY_MOMENTS = 3                 # moments drawn with the places and sheets, before the rest
SIZE_ONE, SIZE_TWO, SIZE_ASIDE = 1.0, 0.9, 1.15
CAP_MIN = 0.7                   # the smallest a place with a tall thing drawn in stands its people (~30 % of the frame)
FIT_MIN = 0.7                   # a scene keeps its heads and subject in the safe area down to this share of its size
SUBJECT_FIT = r"scene (l\d+[a-j]?): \w+'s drawing runs past the safe area.*needs size x(\d+(?:\.\d+)?)"
BACK = (1.0, 0.92, 0.85)        # how much smaller a person may stand to keep a head off a busy wall
ALT_W = 0.04                    # a thing on a person's left instead of their right must be this much quieter
NEAR_W = 0.5                    # a scene this much less busy per share of width moves away from its neighbours' place
THING_GAP = 0.32                # a thing beside one person stands this far right of their feet (0.36 on a wall)
THING_ROOM = 0.26               # and never nearer than this (a narrow thing a little nearer), kept inside the safe area
BUBBLE_W = 0.44                 # a thought bubble's width, of the canvas
FRAMED_W = 0.3                  # a thing's own picture in a bubble: its longer side; the drawn outline runs round it
TAG_LATE_S = 6.0                # a name tag moved off its name lands at most this long after it
# the good film shows a mark, card, bubble or stamp 15 times in 57 s; the tool adds marks and number cards on cue
# words up to that rate, one a picture at most, none in the first second and at least DEVICE_GAP_S apart
DEVICE_RATE = 0.26
SMALL_HOLD_S = 2.5             # people standing small may be held this long, then the shot cuts in on them
WIDE_HOLD_S = 1.6              # how long a wide shot of people standing small holds before it cuts in
WIDE_BRIEF_S = 1.1             # a tall thing shown whole holds wide this long, then the person and its near part
TWO_NEAR = 0.85                # of the gap that keeps two bodies apart at every height: two facing stand this close
HELD_NEAR = 0.6                 # and two with a thing held out between them, its hands free to cross
PAIR_TOL = 1.15                 # two people of one picture drawn further apart than this in head or height are matched
PAIR_GROW = 1.15                # someone drawn smaller than the lead grows at most this much to match
DEVICE_FROM_S = 1.0
CARD_FROM_S = 3.0               # an added card never comes up in the opening seconds, a mark may
PLACEHOLDER = re.compile(r"<[^<>]*>|[<>]")
DEVICE_GAP_S = 1.2
SPREAD_S = 4.0                  # devices further apart than this are spread enough: the stronger cue goes first
SAME_MARK_S = 3.0               # one kind of mark again within this long reads as one mark stuck on
# the good film's most used mark is 3 of its 17 devices: one kind on more than a quarter reads as one face throughout
MARK_SHARE = 0.25
DEVICE_PIC_S = 0.8              # a picture shorter than this takes none
OWN_KINDS = tuple(c.kind for c in C.TABLE if C.own(c.kind))
INNER = {"shock", "anger", "sweat", "question", "exclaim", "sparkles", "tears", "hearts", "idea", "gloom", "dizzy",
         "resolve", "star"}
SIZE_MIN = 0.5                  # the smallest size story.json takes
SIZE_STEP = 1.3                 # one person in one place changes size at most this much from scene to scene
GROUP_ASPECT = 1.0              # a group is drawn square (stock.GROUP_SIZE): undrawn, staged as wide as that
GROUP_FILL = 0.95               # of the safe area's width: as wide as a group stands
BY_FILL = 0.92                  # of the canvas width: a group drawn with a thing beside it
_CROWD = r"(?:crowd|group|throng|mob|gang|band|bunch|audience|onlookers|bystanders|spectators)"
_PEOPLE = (r"(?:men|women|people|onlookers|children|kids|boys|girls|guards|soldiers|friends|workers|tourists|visitors|"
           r"ladies|gentlemen|policemen|officers|detectives|neighbours|neighbors|villagers|nuns|monks|sisters|brothers)")
# a "who" that is several people: a crowd word or a count of people as its subject, not one person who meets some
GROUP_WORDS = re.compile(rf"^\s*(?:(?:a|an|the|some)\s+)?(?:[\w-]+\s+){{0,2}}?{_CROWD}\b|"
                         rf"^\s*(?:the\s+)?(?:two|three|four|five|six|several|many|some|a few|a pair of|a couple of)\s+"
                         rf"(?:[\w-]+\s+){{0,2}}?{_PEOPLE}\b", re.I)
GROUP_NAMED = re.compile(rf"\b{_CROWD}\b", re.I)
GROUP_SAME = re.compile(r"\b(?:identical|same|matching|alike|uniform(?:ed|s)?|look-?alikes?|twins?)\b", re.I)
GROUP_EXAMPLE = ('"crowd": {"name": "", "who": "a gawking crowd: a tall thin man in a top hat, a short plump woman in a '
                 'bonnet, a boy in a flat cap, an old man with white whiskers", "group": 4}')
DRAW_STATE = Path("build") / "drawing.json"
LOOK_STATE = Path("build") / "looks.json"
# words that show nothing on their own: a picture made only of them is a person standing there
GENERIC = {
    "stand", "stands", "standing", "talk", "talks", "talking", "look", "looks", "looking", "neutral", "idle", "wait",
    "waits", "waiting", "say", "says", "saying", "speak", "speaks", "speaking", "explain", "explains", "explaining",
    "smile", "smiles", "smiling", "nod", "nods", "nodding", "think", "thinks", "thinking", "happy", "sad", "angry",
    "proud", "proudly", "worried", "shocked", "surprised", "scared", "is", "are", "there", "ease", "still", "calm",
    "calmly", "listen", "listens", "listening", "feel", "feels", "react", "reacts", "watch", "watches", "pose",
    "poses", "normal", "be", "being", "seems", "appears", "here", "front", "camera", "viewer", "us", "straight",
    "ahead", "quietly", "silently", "just", "only", "happily", "sadly", "angrily", "something", "someone", "things",
    "very", "while", "tells", "story", "about", "present", "presents", "shown", "seen", "himself", "herself",
}
STOP = {"the", "a", "an", "his", "her", "their", "its", "of", "to", "in", "on", "at", "into", "with", "and", "him",
        "them", "it", "up", "from", "for", "by", "as", "he", "she", "they", "who", "that", "this", "out", "one"}
TOUCH_WORDS = re.compile(r"\b(?:hand(?:s|ing)? (?:over|it|the)|gives?|takes?|reach(?:es|ing)?|offers?|grabs?|"
                         r"seizes?|shakes? hands|hugs?|handcuffs?|cuffs?|pulls?|pushes?|receives?|"
                         r"holds? (?:\w+ ){0,3}out)\b", re.I)
TOWARD = re.compile(r"\b(?:toward|towards|to the right|to the left|walks?|runs?|tiptoes?|strides?|steps?|"
                    r"leans?|bends?|reach(?:es)?|points?|sits?|writes?|kneels?)\b", re.I)
# a hold on another person: two people in one drawing ("touch": true)
GRAB = re.compile(r"\b(?:grab(?:s|bing)?|grip(?:s|ping)?|seiz(?:es|ing|e)|hug(?:s|ging)?|embrac(?:es|ing|e)|"
                  r"shak(?:es|ing) hands|drag(?:s|ging)?|arrest(?:s|ing)?|collar(?:s|ing))\b", re.I)
GRAB_PART = re.compile(r"(?:\bby the|'s) (?:arm|collar|hand|wrist|shoulder|ear|sleeve|neck)\b", re.I)
WALK_IN = re.compile(r"\b(?:walks?|strides?|bursts?|runs?|hurries|hurry|marches|march|storms?|rushes|rush|comes?|"
                     r"steps?|tiptoes?) (?:in|into|up)\b", re.I)
WALK_OFF = re.compile(r"\b(?:walks?|strides?|runs?|hurries|marches|storms?|rushes|steps?) (?:off|out|away)\b", re.I)
# words that move nothing on their own: a picture of only these is a stock gesture, not a moment
GESTURE = {
    "raise", "raises", "raising", "raised", "hand", "hands", "arm", "arms", "finger", "fingers", "point", "points",
    "pointing", "hold", "holds", "holding", "wave", "waves", "waving", "both", "down", "high", "lift", "lifts",
    "lifting", "move", "moves", "moving", "gesture", "gestures", "gesturing", "forward", "back", "away", "over",
    "left", "right", "side", "other", "open", "air", "front", "jump", "jumps", "jumping", "walk", "walks", "walking",
    "run", "runs", "running", "turn", "turns", "turning", "show", "shows", "showing",
}
# what an article may name besides a thing of things: the body, the face, clothes, the room itself
NOT_THINGS = set("""
hand hands arm arms finger fingers thumb thumbs fist fists palm palms wrist wrists elbow elbows shoulder shoulders head
face forehead ear ears eye eyes eyebrow eyebrows brow brows nose mouth lips lip teeth tongue chin cheek cheeks neck
chest back belly stomach waist hip hips leg legs knee knees foot feet toe toes heel heels hair beard moustache
mustache body side breath grin smile frown scowl look glance expression gaze sigh laugh tear tears sweat step steps
stride pose way moment time while bit little lot hat cap jacket coat cape sleeve sleeves collar pocket pockets apron
robe shirt dress waistcoat boots shoes belt trousers glasses spectacles gloves scarf kepi bowler towel floor ground
wall walls room door doorway window corner sky distance edge middle viewer camera other others one someone everyone
crowd fear joy shock relief surprise outrage pride anger disgust horror rage delight panic triumph cry shout yell
whistle wink nod shrug bow salute victory sign thumbs-up dance hop skip kick tiptoe lap tiptoes heart mind idea
air dark light rain sun wind cold heat smell noise sound news word words name thought dream
flick twist jerk snap tug swing wave flourish gesture motion movement grip grasp reach punch slap clap leap jump spin
turn pace stance balance weight posture shadow reflection voice seat spot place best
knuckle knuckles fingertip fingertips nail nails ankle ankles calf calves thigh thighs shin shins temple temples jaw
cheekbones lashes eyelid eyelids bone bones rib ribs skin throat nape spine bottom torso limb limbs nostrils whiskers
bun ponytail braid braids curls fringe wig hem lapel lapels tie necktie cravat vest jumper sweater cloak shawl veil
turban hood gown skirt pants shorts jersey uniform overalls sandals slippers socks mittens
""".split())
_PHRASE_STOP = {"in", "on", "at", "to", "into", "with", "and", "or", "under", "over", "behind", "beside", "from", "by",
                "for", "while", "as", "through", "toward", "towards", "across", "near", "against", "up", "down", "off",
                "out", "but", "then", "like", "until", "onto", "inside", "around", "between", "above", "below",
                "before", "after", "past", "along", "beneath", "outside", "upon", "among", "beyond", "within"}
# how the hands move, not a thing: "snaps the handcuffs open", "throws the coin forward"
PARTICLES = {"open", "shut", "closed", "forward", "forwards", "backward", "backwards", "back", "away", "apart",
             "together", "hard", "high", "low", "held", "both", "again", "aloft", "overhead", "wide", "tight", "loose",
             "free", "still", "once", "twice", "all", "each", "now", "there", "here", "too", "so", "very", "upright",
             "sideways", "aside", "loudly", "home", "first", "last", "own", "same", "whole", "half"}
DETERMINERS = ("a", "an", "the", "his", "her", "their")
COLOURS = ("red", "orange", "yellow", "green", "blue", "purple", "violet", "pink", "teal", "cyan", "turquoise",
           "magenta", "lilac", "lavender", "indigo", "navy", "gold", "golden", "silver", "brown", "grey", "gray",
           "black", "white", "cream", "ochre", "crimson", "scarlet", "maroon", "beige")
PLACE_PARTS = 4                 # things a place's "what" names, so its plate is drawn full
SET_ALIKE = 0.45                # two places sharing this much of their words are one place twice
SFX = {"card": "sfx_ding", "thing": "sfx_pop", "shock": "sfx_thump", "exclaim": "sfx_thump", "anger": "sfx_thump",
       "question": "sfx_pop", "idea": "sfx_ding", "sparkles": "sfx_ding", "tears": "sfx_tick", "sweat": "sfx_tick",
       "resolve": "sfx_ding"}
# the benchmark's plan, shortened to the fields a picture has: how specific a row must be
EXAMPLE = [
    {"n": 1, "pictures": [
        {"where": "louvre", "who": "perugia", "does": "tiptoes in on bent legs, the painting tucked under one arm, "
                                                      "looking back over his shoulder", "holds": "painting"},
        {"on": "不是神偷", "who": "perugia", "does": "faces us hugging the painting to his chest, a guilty grin",
         "holds": "painting", "mark": "sweat"}]},
    {"n": 2, "pictures": [
        {"who": "perugia", "does": "holds a big pane of glass upright in both hands, a proud workman's smile",
         "holds": "glass"},
        {"on": "把画", "where": "attic", "who": "perugia",
         "does": "bends over and lowers the painting into the open trunk with both hands", "holds": "painting",
         "by": "trunk"},
        {"on": "两年多", "who": "perugia", "does": "sits on the shut trunk, legs crossed, whistling innocently",
         "by": "trunk", "card": "两年多"}]},
    {"n": 6, "pictures": [
        {"who": "perugia", "does": "cups one hand behind his ear, leaning in to listen"},
        {"on": "拿破仑", "who": "perugia", "does": "points up in outrage, the other fist clenched",
         "bubble": "Napoleon in a bicorne hat running off with a small framed portrait"}]},
    {"n": 10, "pictures": [
        {"who": "perugia", "does": "holds the painting out at arm's length, a trusting smile", "holds": "painting",
         "with": {"who": "poggi", "does": "reaches out with both open hands to take it"}},
        {"on": "就把画", "who": "poggi", "does": "walks off with the painting tucked under his arm",
         "holds": "painting"}]},
    {"n": 11, "pictures": [
        {"where": "hotel", "who": "perugia", "does": "rubs his hands together, grinning greedily"},
        {"on": "警察", "who": "cop", "does": "strides in holding up a pair of handcuffs", "mark": "exclaim",
         "with": {"who": "perugia", "does": "throws both hands up, knees knocking"}}]},
]


# ------------------------------------------------------------------ the screenplay's pictures
class _M(BaseModel):
    # unknown keys are read and refused by the director, so they come in one refusal with every other problem
    model_config = ConfigDict(extra="allow", allow_inf_nan=False, populate_by_name=True)


class WithIn(_M):
    who: str = Field(description="the second person in the picture, facing the first")
    does: str = Field(min_length=2, max_length=DOES_MAX, description="what they visibly do, body and hands")
    holds: Optional[str] = Field(None, description="the thing of things in their hands; leave out for empty hands")
    wears: Optional[str] = Field(None, max_length=80, description="clothes other than their model sheet's, for "
                                                                  'this picture only: "wrapped in a white towel"')


class PicIn(_M):
    on: Optional[str] = Field(None, description="the word of the line it starts on; the first picture of a line "
                                                 "starts with the line")
    who: str = Field(description="the one person seen (a second goes in with)")
    does: str = Field(min_length=2, max_length=DOES_MAX,
                      description='exactly what the body and hands do, in plain words: "rubs his hands together, '
                                  'grinning", never "stands" or "talks"')
    holds: Optional[str] = Field(None, description="the thing of things in the hands; leave out for empty hands")
    with_: Optional[WithIn] = Field(None, alias="with", description="a second person, facing the first")
    touch: bool = Field(False, description="the two touch (handcuffs, a hug, a handshake): one drawing of both")
    where: Optional[str] = Field(None, description="the place (a set); later pictures keep it")
    mark: Optional[str] = Field(None, description="a drawn mark by the head: " + ", ".join(S.MARKS))
    card: Optional[str] = Field(None, max_length=80, description="one key word or number on a card, never the "
                                                                  "narration's own words")
    bubble: Optional[str] = Field(None, max_length=160, description="a thought bubble beside the person: what it shows")
    stamp: Optional[str] = Field(None, max_length=12, description='a red stamp across the bubble or the thing: "假", '
                                                                   '"FAKE"')
    thing: Optional[str] = Field(None, description="a thing of things seen in the place, not in a hand")
    by: Optional[str] = Field(None, description="a thing of things drawn with the person, not held: what they sit "
                                                 "on, write on, stand in (a trunk, a bathtub, a desk)")
    wears: Optional[str] = Field(None, max_length=80, description="clothes other than the model sheet's, for this "
                                                                  'picture only: "wrapped in a white towel"')


@dataclass(eq=False)
class Pic:
    n: int                      # its line
    k: int                      # 1-based within the line
    on: str | None
    t0: float
    who: str
    does: str
    holds: str | None
    other: str | None
    odoes: str | None
    oholds: str | None
    touch: bool
    where: str
    mark: str | None
    card: str | None
    bubble: str | None
    thing: str | None
    by: str | None = None       # a thing drawn with the person, not held
    wears: str | None = None
    owears: str | None = None
    stamp: str | None = None
    said_where: bool = False    # the screenplay names its place (else it keeps the one before)
    t1: float = 0.0
    last: bool = False          # the last picture of its line
    anchor: str = ""
    pose: str = ""
    opose: str = ""
    figure: str = ""            # the cast id on stage for one drawing of both
    auto: tuple | None = None   # a device the tool adds: ("mark", kind, seconds in) or ("card", text, seconds in)

    @property
    def place(self) -> str:
        return f"line {self.n} picture {self.k}"

    @property
    def people(self) -> tuple[str, ...]:
        return (self.who, self.other) if self.other else (self.who,)


def required(director) -> bool:
    """Whether the screenplay must carry pictures: always, unless the workspace's rules say "pictures": false."""
    return director.limits.get("pictures", True) is not False


def _words_of(text: str, names: set[str]) -> list[str]:
    words = [w for w in re.findall(r"[a-z]+", text.lower()) if w not in STOP and w not in names]
    han = re.findall(r"[㐀-鿿]", text)
    return words + ["".join(han[i:i + 2]) for i in range(0, len(han), 2)]


def generic(text: str, names: set[str]) -> bool:
    """A picture whose words name nothing the viewer can see: fewer than two words beyond standing, talking,
    looking, bare feelings and stock gestures (raising a hand, pointing, holding the thing)."""
    return len([w for w in _words_of(text, names) if w not in GENERIC and w not in GESTURE and w != "s"]) < 2


def _bare(w: str) -> str:
    w = w.split("'")[0]
    return w[:-2] if w.endswith("es") and w[:-2] in NOT_THINGS else w[:-1] if w.endswith("s") else w


def _not_noun(w: str) -> bool:
    return w in _PHRASE_STOP or w in STOP or w in PARTICLES or w.endswith("ly")


def _forms(w: str) -> set[str]:
    """A word and its singular and plural, so "curtain" finds "curtains" and back."""
    return {w, _bare(w), w + "s", w + "es"}


def objects(text: str, allowed: set[str], ids: frozenset[str] = frozenset()) -> list[str]:
    """Things an article or a possessive names in `text` that are none of `allowed` (things, clothes, the place;
    `ids` the things' own names) nor the body, the face or a feeling: drawn from words alone, they differ in every
    drawing."""
    toks = re.findall(r"[a-z][a-z'-]*|[,.;:]", text.lower())
    out = []
    for i, t in enumerate(toks):
        if t not in DETERMINERS or (i and toks[i - 1] in ("like", "if", "as")):
            continue
        phrase = []
        for w in toks[i + 1:i + 5]:
            # the noun phrase ends at a preposition, a pronoun, an adverb or a verb form after its first word
            if not w[0].isalpha() or (not phrase and _not_noun(w)) or (phrase and w != "of" and (
                    _not_noun(w) or re.search(r"(?:ing|ed)$", w))):
                break
            phrase.append(w)
            if len(phrase) == 3 and w != "of":
                break
        while phrase and phrase[-1] == "of":
            phrase.pop()
        words = [w for w in phrase if w != "of"]
        # its last word names it: "a wooden bathtub" is a bathtub, whatever else is wooden
        if words and not (_forms(words[-1]) & allowed or any(
                _forms(w) & (NOT_THINGS | ids) for w in words)):
            out.append(" ".join(phrase))
    return out


def _content(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z]{4,}", (text or "").lower()) if w not in STOP}


def read_line(d, v, src, where: str | None) -> tuple[list[Pic], str | None]:
    """The pictures of one line, checked against the cast, things and sets; errors go to the director."""
    sc, out, place_now = d.script, [], where
    for k, p in enumerate(src.pictures, 1):
        at = f"line {v.i} picture {k}"
        bad = False
        for row, name, model in ((p, "", PicIn), (p.with_, ' "with"', WithIn)):
            for key in (row.model_extra or {}) if row is not None else {}:
                keys = [f.alias or n for n, f in model.model_fields.items()]
                d.err(f'{at}{name} "{key}": unknown key; a picture{name} has {", ".join(keys)}.')
        if p.where is not None:
            if p.where not in sc.sets:
                d.err(f'{at} "where": "{p.where}" is not in sets ({", ".join(sc.sets)}).')
                bad = True
            else:
                place_now = p.where
        if place_now is None:
            d.err(f'{at} needs "where": the place it happens (one of {", ".join(sc.sets)}); later pictures keep it.')
            place_now = next(iter(sc.sets))
        for who in [p.who] + ([p.with_.who] if p.with_ else []):
            if who not in sc.cast:
                many = f' Several people seen as one are one cast entry with "group": {GROUP_EXAMPLE}, and "who": ' \
                       '"crowd" here.' if GROUP_WORDS.search(who.replace("_", " ")) else ""
                d.err(f'{at} "who": "{who}" is not in cast ({", ".join(sc.cast)}).{many}')
                bad = True
        if p.with_ and p.with_.who == p.who:
            d.err(f'{at} "with" names {p.who} again: "with" is the second person in the picture.')
            bad = True
        for who in [p.who] + ([p.with_.who] if p.with_ else []):
            group = who in sc.cast and sc.cast[who].group
            if group and p.with_:
                # a group is one wide drawing that fills the frame: another person beside it stands off the edge
                other = p.with_.who if who == p.who else p.who
                d.err(f'{at}: {who} is a group, one wide drawing that fills its picture, so it takes no "with". Make '
                      f"it two pictures: one of {who} doing it together, then one of {other} reacting.")
                bad = True
            elif group and (WALK_IN.search(p.does or "") or WALK_OFF.search(p.does or "")):
                d.err(f'{at}: {who} is a group, one drawing of them standing together, so it cannot walk in or off: '
                      'write what they do where they stand, like "gawk and point at the empty wall".')
                bad = True
        for tid in (p.holds, p.with_.holds if p.with_ else None, p.thing, p.by):
            if tid is not None and tid not in sc.things:
                d.err(f'{at}: "{tid}" is not in things ({", ".join(sc.things) or "none yet"}): add it to things with '
                      '"what", one sentence of how it looks.')
                bad = True
        if p.holds and p.with_ and p.with_.holds == p.holds:
            d.err(f'{at}: the {p.holds} is in both people\'s hands; one holds it, the other reaches for it (leave the '
                  'other "holds" out).')
            bad = True
        if p.mark is not None and p.mark not in S.MARKS:
            d.err(f'{at} "mark": "{p.mark}" is not a mark; marks: {", ".join(S.MARKS)}.')
            bad = True
        if p.touch and not p.with_:
            d.err(f'{at} "touch" goes with "with": the two people who touch.')
            bad = True
        if p.bubble and p.with_:
            d.err(f'{at}: a thought bubble needs room beside one person; leave "with" out of this picture.')
            bad = True
        if p.bubble and p.bubble == p.who:
            d.err(f'{at} "bubble": "{p.bubble}" is the thinker: a bubble shows someone else or a thing ({p.who} '
                  'pictures it), or leave it out and give the face a "mark".')
            bad = True
        elif p.bubble in sc.cast and sc.cast[p.bubble].group:
            d.err(f'{at} "bubble": "{p.bubble}" is a group: a bubble shows one person of cast by their id, or what '
                  'the group does in a few words.')
            bad = True
        elif p.bubble and not drawable(p.bubble, {*sc.things, *(c for c, v in sc.cast.items() if not v.group)}):
            d.err(f'{at} "bubble": "{p.bubble}" is too short to draw: say what it shows in a few words, a person or a '
                  'thing ("her mother at the stove", "一袋金币"), or a thing of things or a person of cast by its id, '
                  'shown in the bubble as their own picture.')
            bad = True
        if p.bubble and p.who in sc.cast and sc.cast[p.who].group:
            # a group fills the frame's width: a bubble beside it lands on the heads
            d.err(f'{at}: {p.who} is a group, one drawing as wide as the frame, so no bubble fits beside it. Put the '
                  "bubble on a picture of one person (the one who thinks it), or show the thought with a mark.")
            bad = True
        if p.stamp and not (p.bubble or p.thing):
            d.err(f'{at} "stamp" goes across a "bubble" or a "thing" of the same picture; add one or leave it out.')
            bad = True
        if p.by and (p.with_ and not p.touch):
            d.err(f'{at} "by" draws a thing with one person; leave "with" out of this picture or the "by" out.')
            bad = True
        _what_is_drawn(d, at, p, place_now)
        t0, on = v.t0, None
        if k > 1 and not p.on:
            d.err(f'{at} needs "on": the word of line {v.i} it starts on ("{v.text}").')
            bad = True
        elif p.on:
            word, _, nth = p.on.partition("#")
            hits = S.occurrences(v.text, word)
            n = int(nth) if nth.isdigit() else 1
            if len(hits) < n:
                d.err(f'{at} "on": "{p.on}" is not in line {v.i}: "{v.text}". Copy a word of the line exactly.')
                bad = True
            elif k > 1:
                on, t0 = p.on, v.at_char(hits[n - 1])
        if bad:
            d.broken.add(v.i)
            continue
        pic = Pic(v.i, k, on, t0, p.who, " ".join(p.does.split()), p.holds,
                  p.with_.who if p.with_ else None, " ".join(p.with_.does.split()) if p.with_ else None,
                  p.with_.holds if p.with_ else None, p.touch, place_now, p.mark, p.card, p.bubble, p.thing,
                  by=p.by, wears=_clean(p.wears), owears=_clean(p.with_.wears) if p.with_ else None, stamp=p.stamp,
                  said_where=p.where is not None)
        if out and pic.t0 <= out[-1].t0:
            d.err(f'{at} "on": "{p.on}" comes before or with picture {k - 1}\'s word; pictures go in the order the '
                  "line says them.")
            d.broken.add(v.i)
            continue
        if out and pic.t0 - out[-1].t0 < PIC_MIN:
            # a picture cut off this soon is a flash nobody sees, and its scene too short to build
            later = next((i for i in range(len(v.text)) if v.at_char(i) >= out[-1].t0 + PIC_MIN
                          and re.match(r"[\w㐀-鿿]", v.text[i])), None)
            word = f'"{v.text[later:later + 2]}" or a word after it' if later is not None else "a later word"
            d.err(f'{at} "on": "{p.on}" leaves picture {k - 1} on screen {pic.t0 - out[-1].t0:.2f} s, under '
                  f"{PIC_MIN} s: start picture {k} on {word}, or leave it out.")
            d.broken.add(v.i)
            continue
        out.append(pic)
    if out:
        out[-1].last = True
    return out, place_now


def _clean(text: str | None) -> str | None:
    return " ".join(text.split()).rstrip(".") if text and text.strip() else None


def _who_names(d) -> dict[str, list[str]]:
    """Each person's id and the names the screenplay gives them."""
    return {cid: [cid, *(w for w in [c.name, *c.aka] if w)] for cid, c in d.script.cast.items()}


def _same_thing(things: dict, obj: str, head: str) -> str | None:
    """The thing of things an object in words is: its last word ends a part of the thing's id ("cup" of "goldcup",
    never "pen" of "pennant") or is a word of its description, and its other words are there too ("a paper cup" is
    not "a golden trophy cup")."""
    b = _bare(head)
    if len(b) < 3:
        return None
    mods = [_bare(w) for w in obj.split() if w != "of" and w not in STOP][:-1]
    for tid, x in things.items():
        parts = tid.split("_")
        words = {_bare(w) for w in re.findall(r"[a-z]+", (x.what or "").lower())}
        if (any(k.endswith(b) for k in parts) or b in words) and \
                all(w in words or any(w in k for k in parts) for w in mods):
            return tid
    return None


def _what_is_drawn(d, at: str, p, place: str | None) -> None:
    """A picture's words draw only the person, the things of things it names and the place: an object named only in
    words, a thing of things not given in "holds" or "by", or a hold on someone drawn alone is refused with the fix."""
    sc = d.script
    allowed = set(sc.things)
    for tid, t in sc.things.items():
        allowed |= set(re.findall(r"[a-z]+", tid)) | _content(t.what)
    for c in sc.cast.values():
        allowed |= _content(c.who)
    if place in sc.sets:
        allowed |= _content(sc.sets[place].what)
    names = _who_names(d)
    for cid, ns in names.items():
        allowed |= {n.lower() for n in ns}
    rows = [(p.who, p.does, p.holds)] + ([(p.with_.who, p.with_.does, p.with_.holds)] if p.with_ else [])
    used = {p.holds, p.by, p.thing, p.with_.holds if p.with_ else None} - {None}
    used_what = " ".join((sc.things[t].what or "") for t in used if t in sc.things).lower()
    for t in used & set(sc.things):
        # "the cup" of a held "goldcup" ("a golden trophy cup"): short words of the held thing name it too
        allowed |= set(re.findall(r"[a-z]{3,}", (sc.things[t].what or "").lower())) - STOP
    for who, text, _ in rows:
        for obj in objects(text, allowed, frozenset(w for t in sc.things for w in t.split("_"))):
            head = [w for w in obj.split() if w != "of"][-1]
            tid = re.sub(r"[^a-z0-9]+", "_", head)[:20].strip("_") or "thing"
            same = _same_thing(sc.things, obj, head)
            if same:
                d.err(f'{at} "does" names "{obj}": that is the thing "{same}" of things, which this picture does not '
                      f'draw. Write "holds": "{same}" (in the hands) or "by": "{same}" (drawn with the person), or '
                      f'write "does" without it.')
                continue
            d.err(f'{at} "does" names "{obj}", which is not in things: everything drawn besides the people is a '
                  'thing of things, so it looks the same in every drawing. Either write "does" without it (the body '
                  f'and hands, and only the things of things), or, if the picture needs it, add "{tid}": {{"what": '
                  f'"<how it looks, one sentence>"}} to things and write "{tid}" in "holds" (in the hands) or "by" '
                  '(drawn with the person: sits on it, writes on it, stands in it); a new thing is one more drawing.')
        for tid in sc.things:
            if tid in used or tid in used_what:
                continue
            if re.search(rf"\b{re.escape(tid.replace('_', ' '))}s?\b", text, re.I):
                d.err(f'{at} "does" names the {tid} but the picture does not draw it: write "holds": "{tid}" (in the '
                      f'hands) or "by": "{tid}" (drawn with the person, not held).')
        other = [cid for cid, ns in names.items() if cid != who and any(
            S.occurrences(text, n) for n in ns if n)]
        if GRAB.search(text) and (other or GRAB_PART.search(text)) or (GRAB_PART.search(text) and other):
            if not p.with_:
                o = other[0] if other else "<the other person>"
                d.err(f'{at} "does" ("{text[:50]}") holds on to another person: draw both in one picture: '
                      f'"with": {{"who": "{o}", "does": "<what they do>"}}, "touch": true.')
            elif not p.touch:
                d.err(f'{at}: {who} holds on to {p.with_.who if who == p.who else p.who}: write "touch": true, so the two '
                      "are one drawing whose hands really meet.")


def does_of(d, pics: list[Pic]) -> list:
    """The acts the plot checks read, one per person per picture."""
    from .direct import Do
    out = []
    for p in pics:
        for who, text, held, to in ((p.who, p.does, p.holds, p.other), (p.other, p.odoes, p.oholds, p.who)):
            if who is None:
                continue
            kind = "person" if to else None
            act = d.like_of(text, kind, held)
            out.append(Do(who, act, to, kind, held, p.on, k=p.k, free=text[:80]))
    return out


# ------------------------------------------------------------------ what the plan must hold
def _shown(held: float) -> str:
    """Seconds as the message shows them: rounded up, so a refused 3.04 s never reads as the allowed 3.0 s."""
    return f"{math.ceil(held * 10 - 1e-6) / 10:.1f}"


def _placeholders(d) -> None:
    """An example's "<...>" copied as it stands would be drawn as words."""
    for p in d.pics:
        for key, val in (("does", p.does), ("with.does", p.odoes), ("bubble", p.bubble), ("card", p.card),
                         ("stamp", p.stamp), ("wears", p.wears)):
            if val and PLACEHOLDER.search(val):
                d.err(f'{p.place} "{key}": "{val[:80]}" still holds the example\'s <...>: write there, in your own '
                      "words, what this picture shows.")


def check(d) -> None:
    """The plan covers every line, says what is seen, moves between places and keeps the narration off cards."""
    pics: list[Pic] = d.pics
    if not pics:
        return
    lines = {ln.n: ln for ln in d.lines}
    for ln in d.lines:
        if not any(p.n == ln.n for p in pics):
            d.err(f'line {ln.n} has no pictures: write "pictures" for it, one every 1.5-2 s ("{ln.text}").')
    _places(d)
    ends = []
    for i, p in enumerate(pics):
        nxt = pics[i + 1] if i + 1 < len(pics) else None
        ends.append(nxt.t0 if nxt is not None and nxt.n == p.n else lines[p.n].t1 if p.n in lines else p.t0)
        p.t1 = nxt.t0 if nxt is not None else lines[p.n].t1 + TAIL_S     # the last one holds to the film's end
    # places change with the story
    film = d.lines[-1].t1
    share: dict[str, float] = {}
    for p, end in zip(pics, ends):
        share[p.where] = share.get(p.where, 0.0) + (end - p.t0)
    top = max(share, key=share.get)
    if film >= 15 and share[top] > PLACE_SHARE * film + 1e-6:
        d.err(_split(d, top, share[top], film, ends))
    # cards are key words, not the narration again
    names = _who_names(d)
    for p in pics:
        if not p.card:
            continue
        text = S.plain(p.card)
        han = len(re.findall(r"[㐀-鿿]", text))
        words = len(re.findall(r"[A-Za-z0-9]+", text))
        said = lines[p.n].text if p.n in lines else ""
        number = re.search(r"[0-9零一二两三四五六七八九十百千万亿年岁%]", text)
        name = any(text.strip() == n for ns in names.values() for n in ns)
        if han > CARD_MAX_HAN or words > CARD_MAX_WORDS or (S.occurrences(said, text) and not number and not name):
            d.err(f'{p.place} "card": "{p.card}" repeats the narration, which the captions already show: a card is a '
                  f"number, a date or a sum (at most {CARD_MAX_HAN} characters or {CARD_MAX_WORDS} words) the line "
                  "says; show anything else in the picture: a mark, a stamp on a bubble, what the hands do. Or leave "
                  "it out.")
    _placeholders(d)
    # a person the line names is seen in it
    for ln in d.lines:
        mine = [p for p in pics if p.n == ln.n]
        for cid, c in d.script.cast.items():
            if c.name and S.occurrences(ln.text, c.name) and mine and not any(cid in p.people for p in mine) \
                    and cid not in ln.elsewhere:
                w = c.name
                d.err(f'line {ln.n} says {w} ({cid}) but no picture of it shows {cid}: add a picture with "on": '
                      f'"{w}" where {cid} is seen doing what the line says, or put {cid} in a picture as "with".')
    # coverage: a new picture every 1.5-2 s, and a new picture is a new drawing
    # a drawing lands a little before its word, so it is held that much longer than its picture
    most = min(STRETCH_MAX, float(d.limits.get("hold_max_s") or STRETCH_MAX) - 0.15)
    for i, (p, end) in enumerate(zip(pics, ends)):
        held = p.t1 - p.t0          # on screen until the next picture, the pause after its line too
        prev = pics[i - 1] if i else None
        if prev is not None and (prev.who, prev.does, prev.other, prev.odoes, prev.where) == \
                (p.who, p.does, p.other, p.odoes, p.where):
            d.err(f'{p.place} is the same as the picture before it ("{p.does[:50]}"): the viewer sees one drawing '
                  f"for {_shown(prev.t1 - prev.t0 + held)} s. Say what changes (another action, another person, a "
                  "close look at the thing), or leave this picture out.")
            continue
        if held > most + 1e-6:
            need = max(1, math.ceil(held / 2.0) - 1)
            words = []
            for j in range(1, need + 1):
                at = p.t0 + held * j / (need + 1)
                w = _word_near(d, p.n, at, at - 0.6, min(at + 0.6, end - 0.6), words)
                if w:
                    words.append(w)
            if not words:
                # held on past its line's end (a pause): the latest word of the line that leaves it PIC_MIN
                w = _word_near(d, p.n, end, p.t0 + PIC_MIN, end)
                words += [w] if w else []
            on = " and ".join(f'"on": "{w}"' for w in words)
            many = "a picture" if need == 1 else f"{need} pictures"
            d.err(f'{p.place} ("{p.does[:50]}") is on screen {_shown(held)} s ({p.t0:.1f}-{p.t1:.1f} s): a picture '
                  f"lasts 1.5-2 s; add {many}" + (f" ({on})" if on else "") + " saying what the viewer sees next "
                  "(who, doing exactly what, holding what).")
        elif p.k > 1 and held < PIC_MIN:
            d.err(f'{p.place} ("{p.does[:50]}") is on screen {held:.1f} s, too short to see: start it on an earlier '
                  "word or leave it out.")
    # say what is seen
    flat = set()
    for cid, ns in names.items():
        flat |= {n.lower() for n in ns} | set(d.script.things)
    vague = [(p, text) for p in pics for text in (p.does, p.odoes) if text and generic(text, flat)]
    allow = max(1, int(GENERIC_SHARE * len(pics)))
    if len(vague) > allow:
        for p, text in vague:
            d.err(f'{p.place} "does": "{text}" shows nothing the viewer can see: say what the hands and body do to '
                  'something, and why, like "rubs his hands together, grinning greedily" or "holds the letter up to '
                  'the lamp, squinting"; a raised hand, a pointing finger or holding the thing is not a moment.')
    _looks(d)
    _groups(d)
    _subject(d)
    _looked_at(d)
    _trades(d)


def _thing_names(d, tid: str) -> list[str]:
    t = d.script.things[tid]
    return [tid.replace("_", " "), *(w for w in t.aka if w and w.strip())]


def _shows(p: Pic, tid: str) -> bool:
    return tid in (p.holds, p.oholds, p.thing, p.by)


def _subject(d) -> None:
    """What the hook names is what the film is about: a work's title there that is no person or thing of the
    screenplay is refused, and a thing it names is seen when it comes to be (from the outcome on), and in the hook
    itself when that is the later moment."""
    sc, lines = d.script, d.lines
    hook = lines[0]
    # a thing the hook names by its aka or a title, not one it only mentions by its id word, is the subject
    named = {tid for tid in sc.things if any(S.occurrences(hook.text, w) for w in _thing_names(d, tid)[1:])}
    people = {n for c in sc.cast.values() for n in [c.name, *c.aka] if n}
    for m in TITLE.finditer(hook.text):
        title = m.group(1)
        if any(S.occurrences(title, n) or S.occurrences(n, title) for n in people):
            continue
        hit = [tid for tid in sc.things if any(w == title or S.occurrences(title, w) for w in _thing_names(d, tid))]
        if hit:
            named |= set(hit)
            continue
        if UNSEEN.match(hook.text[m.end():]) or UNSEEN_BEFORE.search(hook.text[:m.start()]):
            continue                            # a song, a law, a show: nothing to draw
        d.err(f'line 1 names 《{title}》, what the film is about, but it is in neither cast nor things: add it to things, '
              f'"<id>": {{"what": "<how it looks, one sentence>", "aka": ["{title}"]}}, and show it ("by": "<id>" or '
              '"thing": "<id>") where it comes to be, at the outcome or later, and wherever people look at it. Never '
              "leave a work one can see out to be safe: a statue, a painting, a building or a book is drawn in the "
              "film's look as a plain outline. A title nobody sees (a song, a law, a show) is named as one right "
              "after it in line 1, as 《...》这首歌.")
    out_n = next((ln.n for ln in lines if ln.part == "outcome"), lines[-1].n)
    for tid in sorted(named):
        seen = sorted({p.n for p in d.pics if _shows(p, tid)})
        if not any(n >= out_n for n in seen):
            first = next((p for p in d.pics if p.n == out_n), None)
            at = f"line {out_n}" + (f' ({first.who} "{first.does[:40]}")' if first else "")
            d.err(f'line 1 names the {tid}, what the film is about, but no picture from the outcome (line {out_n}) on '
                  f'shows it: write "by": "{tid}" (or "thing": "{tid}") on a picture of {at} or later, where it is '
                  "finished, found or seen; the viewer waits the whole film to see it.")
        if hook.ahead and 1 not in seen:
            d.err(f'line 1 is the later moment ("ahead") and names the {tid}, what the film is about, but none of its '
                  f'pictures shows it: write "by": "{tid}" on the first picture of line 1, so the film opens on it.')


TITLE = re.compile(r"《([^》]{1,20})》")
# a title of something nobody sees, said as such next to it: 《X》这首歌, 那部《X》法
UNSEEN = re.compile(r"\s*(?:这|那)?(?:首|部|档|条|集|季)?(?:歌|曲|法|条例|剧|节目|综艺|专辑|广播|演讲|游戏|电视剧)")
UNSEEN_BEFORE = re.compile(r"(?:歌曲|歌|曲子|法律|节目|综艺|专辑|电视剧|游戏)\s*$")
# looking up at something big: what is looked at must be in the picture; a stare at someone or into space need not
LOOK_UP = re.compile(r"\b(?:(?:look|gaz|star|peer|gap)\w* up|gawk\w*|cran(?:e|es|ing)(?: \w+)? necks?|"
                     r"cran(?:e|es|ing)(?= to| up| at|$)|point\w* up|(?:tip|tilt)\w* (?:\w+ )?heads? back|"
                     r"heads? (?:tipped|tilted|thrown) back|shad(?:e|es|ing) (?:their|his|her) eyes)\b", re.I)
# looked at: a drawn thing or someone ("at the dome", "at him"), or nothing on purpose ("into space", "at the sky")
TARGET = re.compile(r"\b(?:at|toward|towards|into|through|over) (?!it\b|nothing\b)\w+", re.I)


def _looked_at(d) -> None:
    """People in the hook or the close who look up at something look at a thing drawn in the picture."""
    ends = {d.lines[0].n} | {ln.n for ln in d.lines if ln.part == "close"}
    things = [tid for tid in d.script.things if any(S.occurrences(d.lines[0].text, w) for w in _thing_names(d, tid)[1:])]
    for p in d.pics:
        if p.n not in ends or any((p.holds, p.oholds, p.thing, p.by, p.other)):
            continue
        if LOOK_UP.search(p.does) and not TARGET.search(p.does):
            fix = (f'Give the picture "by": "{things[0]}", the thing they look at, drawn with them.' if things else
                   'Add what they look at to things and give the picture "by": "<its id>", or have them look at '
                   "someone or something named in the picture.")
            d.err(f'{p.place} ("{p.does[:50]}"): they look up at nothing; the viewer sees people staring at an empty '
                  f"room. {fix}")


# what tells a person's trade or time at a glance in a drawn look: headwear, an apron, a beard, a long garment
SIGNATURE = re.compile(r"\b(?:hat|cap|beret|helmet|hood|turban|crown|wig|bonnet|veil|headscarf|coif|mitre|tiara|"
                       r"apron|smock|beard|moustache|mustache|whiskers|robe|gown|cloak|cassock|habit|toga|armou?r|"
                       r"uniform|spectacles|glasses|monocle|sash|tool belt|collar|ruff)s?\b", re.I)
# the garment of no time or trade: a who that names only this (and hair) draws nobody in particular; a suit, a dress,
# overalls or a t-shirt say their time themselves
PLAIN_WEAR = re.compile(r"\b(?:tunic|shift|kirtle)s?\b", re.I)


def _trades(d) -> None:
    """The lead and anyone with a role read as what they are: a "who" whose clothes are only a plain tunic names one
    thing more that says their trade or time."""
    for cid, c in d.script.cast.items():
        if c.group or not (c.lead or c.role) or not PLAIN_WEAR.search(c.who) or SIGNATURE.search(c.who):
            continue
        what = f" ({c.role})" if c.role else ""
        d.err(f'cast.{cid}{what} "who" ("{c.who[:70]}") names only hair and a plain tunic, so every drawing of them '
              "reads as nobody in particular. In a drawn look a person is hair or a hat, a beard and one garment: "
              'name the one that says their trade and time, e.g. a sculptor of 1500 "a dusty cloth cap and a leather '
              'apron over a short belted tunic", a nurse "a white cap and apron".')


def _groups(d) -> None:
    """Several people seen together are one cast entry with "group", drawn as one picture of different people: a
    "who" naming a crowd without it, or one person split into numbered entries, is refused with the fix."""
    sc = d.script
    for cid, c in sc.cast.items():
        if not c.group and GROUP_WORDS.search(c.who):
            d.err(f'cast.{cid} "who" ("{c.who[:60]}") is several people, but its model sheet would draw one person and '
                  f'the film would show copies of him. Write "group": <how many, 2-6> and say in "who" how each one '
                  f'looks different (height, hat, clothes), e.g. {GROUP_EXAMPLE}; the group is one drawing, staged as '
                  "one wide figure.")
        elif not c.group and GROUP_NAMED.search(c.who):
            d.warn(f'cast.{cid} "who" ("{c.who[:60]}") names a group. If {cid} is one person, this is fine; if {cid} '
                   f'is several people seen together, write "group": <how many> and how each one differs, e.g. '
                   f"{GROUP_EXAMPLE}.")
        elif c.group and GROUP_SAME.search(c.who):
            d.err(f'cast.{cid} is a group of {c.group} but "who" ("{c.who[:60]}") makes them alike '
                  f'("{GROUP_SAME.search(c.who).group(0)}"), so the drawing shows copies: give each one their own '
                  f"height, hat and clothes, e.g. {GROUP_EXAMPLE}.")
        elif c.group and _described(c.who) < min(c.group, 4):
            d.err(f'cast.{cid} is a group of {c.group} but "who" ("{c.who[:60]}") describes {_described(c.who)} of '
                  f"them: name at least {min(c.group, 4)}, each by height, hat and clothes, separated by commas, e.g. "
                  f"{GROUP_EXAMPLE}.")
    stems: dict[str, list[str]] = {}
    for cid in sc.cast:
        m = re.fullmatch(r"([a-z_]+?)_?\d+", cid)
        if m:
            stems.setdefault(m.group(1), []).append(cid)
    for stem, ids in stems.items():
        whos = [sc.cast[i].who for i in ids]
        # numbered people told apart (louis14 and louis16, two kings) are not one group
        alike = all(difflib.SequenceMatcher(None, whos[0].lower(), w.lower()).ratio() > 0.8 for w in whos[1:])
        if len(ids) >= 2 and (alike or any(GROUP_WORDS.search(w) or GROUP_NAMED.search(w) for w in whos)):
            d.err(f"cast {', '.join(ids)} are one group split into entries: a picture shows at most two people, so "
                  f'they never stand together. Write one entry "{stem}" with "group": {len(ids)} and each one '
                  f'described in its "who", e.g. {GROUP_EXAMPLE}, and "who": "{stem}" in the pictures.')


def _described(who: str) -> int:
    """How many people a group's "who" describes: its pieces after a colon, split at commas, semicolons and "and"."""
    tail = who.split(":", 1)[1] if ":" in who else who
    return len([x for x in re.split(r",|;|\band\b", tail) if len(x.strip()) > 3])


def _places(d) -> None:
    """Every place is described well enough to draw, and two places look different."""
    sc, used = d.script, {p.where for p in d.pics}
    from .story import _catalogue
    known = _catalogue()["set"]
    for sid in [s for s in sc.sets if s in used]:
        what = sc.sets[sid].what
        parts = [x for x in re.split(r"[,;:]|\band\b|\bwith\b", what or "") if x.strip()]
        if what is None and sid in known:
            continue
        if len(parts) < PLACE_PARTS:
            d.err(f'sets.{sid} "what" ("{what or ""}") is too thin to draw: name the place and {PLACE_PARTS} or more '
                  'things in it, by the walls, never on the floor where people stand, e.g. "a Paris attic room: a '
                  'sloping roof beam, a small window with a red curtain, a wall shelf with books, a plank floor".')
    ids = [s for s in sc.sets if s in used]
    for i, a in enumerate(ids):
        for b in ids[i + 1:]:
            wa, wb = _content(sc.sets[a].what), _content(sc.sets[b].what)
            if wa and wb and len(wa & wb) / len(wa | wb) >= SET_ALIKE:
                d.err(f'sets.{a} and sets.{b} describe the same place (the same things in their "what"): a second '
                      "place must look different (other walls, other things, another room or the street outside), "
                      f"or use {a} for both.")


def _split(d, top: str, held: float, film: float, ends: list[float]) -> str:
    """The exact fix for one place holding too much of the film: the fewest lines, from the end of its stay, that
    another place takes."""
    pics = d.pics
    per: dict[int, float] = {}
    for p, end in zip(pics, ends):
        if p.where == top:
            per[p.n] = per.get(p.n, 0.0) + (end - p.t0)
    ns = sorted(per)
    cap = PLACE_SHARE * film
    # from the end of its stay, a block of lines per new place, each block itself under the cap
    blocks, cur, cur_t, moved = [], [], 0.0, 0.0
    for n in reversed(ns):
        if held - moved <= cap + 1e-6:
            break
        if cur and cur_t + per[n] > cap:
            blocks.append(cur)
            cur, cur_t = [], 0.0
        cur.insert(0, n)
        cur_t += per[n]
        moved += per[n]
    if cur:
        blocks.append(cur)
    left = (held - moved) / film
    names = [f"{top}{k}" for k in range(2, 12) if f"{top}{k}" not in d.script.sets]
    rows = []
    for take, new in zip(reversed(blocks), names):
        first = next(p for p in pics if p.n == take[0] and p.where == top)
        marks = [first] + [p for p in pics if p.n in take and p.where == top and p.said_where and p is not first]
        rows.append(f'lines {_runs(take)} in another place ("{new}": {{"what": "<another room, the street outside, a '
                    f'shop: {PLACE_PARTS} or more things in it, unlike {top}>"}} in sets; write "where": "{new}" on '
                    + ", ".join(p.place for p in marks) + ")")
    return (f'"{top}" is the place of {over_share(held / film, PLACE_SHARE)} of the film ({held:.0f} s, lines '
            f"{_runs(ns)}); one place holds "
            f"at most {PLACE_SHARE:.0%}. Show " + "; and ".join(rows) + f". That leaves {top} at {left:.0%}.")


def over_share(x: float, cap: float) -> str:
    """A share over `cap`, never printed as `cap` itself ("40.4%", not "40%" against at most 40%)."""
    return f"{x:.0%}" if round(100 * x) > round(100 * cap) else f"{math.ceil(1000 * x) / 10:.1f}%"


def _looks(d) -> None:
    """A thing held is not also worn, and people keep to the look's colours."""
    sc = d.script
    held: dict[str, set[str]] = {}
    for p in d.pics:
        for who, tid in ((p.who, p.holds), (p.other, p.oholds)):
            if who and tid:
                held.setdefault(who, set()).add(tid)
    for cid, tids in held.items():
        who = sc.cast[cid].who.lower()
        for tid in sorted(tids):
            word = tid.replace("_", " ")
            if re.search(rf"\b{re.escape(word)}s?\b", who):
                d.err(f'cast.{cid} "who" has a {word} and things.{tid} is in their hands: every drawing would show '
                      f'two. Take the {word} out of "who" (it is the thing they hold), or hold another thing.')
    try:
        look = S._look_of(d.root)[0] or {}
    except Exception:  # noqa: BLE001 - no look, no colours to keep to
        look = {}
    style = str(look.get("character") or "").lower()
    named = {c for c in COLOURS if re.search(rf"\b{c}\b", style)} - {"black", "white"}
    if not named:
        return                  # a look that names no colours keeps to none
    allowed = named | {"black", "white", "grey", "gray"}
    for cid, c in sc.cast.items():
        bad = [x for x in COLOURS if x not in allowed and re.search(rf"\b{x}\b", c.who.lower())]
        if bad:
            d.err(f'cast.{cid} "who" says {", ".join(bad)}, but the look draws only in '
                  f'{", ".join(sorted(allowed - {"gray"}))}: name their clothes in those colours ("a dull red robe").')


KINDS = (    # (kind, words that mark it): the plan's shape first, then pictures, then details
    ("place", ("is the place of", "describe the same place", "too thin to draw", "has no pictures")),
    ("story", ("but no picture of it shows", "repeats the narration", '"who" has a', '"who" says')),
    ("drawn", ("which is not in things", "does not draw it", "this picture does not draw", "holds on to")),
    ("vague", ("shows nothing the viewer can see",)),
    ("hold", ("is on screen", "same as the picture before")),
)
SHOW_MAX = 60                   # errors one refusal shows: all of them, so a fix never uncovers a hidden one


def order(errors: list[str], cap: int = SHOW_MAX) -> list[str]:
    """The errors to show, the film's shape before its details: every one, at most `cap` rows."""
    def kind(e: str) -> int:
        return next((i for i, (_, words) in enumerate(KINDS) if any(w in e for w in words)), 1.5)
    out = sorted(errors, key=kind)
    if len(out) > cap:
        out = out[:cap] + [f"(and {len(out) - cap} more)"]
    return out


def _runs(ns: list[int]) -> str:
    out, start = [], None
    for i, n in enumerate(ns):
        start = n if start is None else start
        if i + 1 == len(ns) or ns[i + 1] != n + 1:
            out.append(f"{start}" if start == n else f"{start}-{n}")
            start = None
    return ", ".join(out)


FUNCTION_HAN = set("的了在是把给和说就也又都还而被从向对跟与这那个着过得地很才再却便即并")


def _word_near(d, n: int, t: float, lo: float, hi: float, taken: list[str] | None = None) -> str | None:
    """A word of line n said near second t (between lo and hi), unique in the line: in Chinese a name the cast
    gives, or two characters that start after punctuation or a small word, never inside a name."""
    v = d.voice[n - 1]
    text = v.text
    best = None
    names = [w for ns in _who_names(d).values() for w in ns if re.search(r"[㐀-鿿]", w)] \
        if getattr(d, "script", None) else []
    inside = set()
    for w in names:
        for k in S.occurrences(text, w):
            inside |= set(range(k + 1, k + len(w)))
    for j in range(len(text)):
        tj = v.at_char(j)
        if not lo <= tj <= hi or j in inside:
            continue
        if re.match(r"[㐀-鿿]", text[j]):
            word = next((w for w in names if text.startswith(w, j)), None)
            if word is None:
                if text[j] in FUNCTION_HAN or (j and re.match(r"[㐀-鿿]", text[j - 1])
                                               and text[j - 1] not in FUNCTION_HAN):
                    continue
                word = text[j:j + 2]
                if not re.fullmatch(r"[㐀-鿿]{2}", word) or j + 1 in inside:
                    continue
        else:
            m = re.match(r"[A-Za-z']{3,}", text[j:])
            if not m or (j > 0 and text[j - 1].isalpha()):
                continue
            word = m.group(0)
        if len(S.occurrences(text, word)) != 1 or (taken and word in taken):
            continue
        if best is None or abs(tj - t) < abs(best[0] - t):
            best = (tj, word)
    return best[1] if best else None


# ------------------------------------------------------------------ staging
def _slug(text: str, used: set[str]) -> str:
    words = [w for w in re.findall(r"[a-z]+", text.lower()) if w not in STOP]
    slug = ""
    for w in words[:4]:
        if len(slug) + len(w) + 1 > 22:
            break
        slug = f"{slug}_{w}" if slug else w
    slug = slug or "act_" + hashlib.sha1(text.encode("utf-8")).hexdigest()[:6]
    base, k = slug, 2
    while slug in used:
        slug, k = f"{base}_{k}", k + 1
    return slug


def _anchor(p: Pic, by: float = 0.0) -> str:
    """An anchor `by` seconds into picture p."""
    base = str(p.n) if p.k == 1 else f"{p.n}:{p.on}"
    by = max(0.0, min(by, S.MAX_OFFSET_S))
    return base if by <= 0 else f"{base}+{by:.2f}"


def _end(p: Pic) -> str:
    """An anchor at the end of picture p."""
    return f"{p.n}.end" if p.last else _anchor(p, p.t1 - p.t0 - 0.05)


class Stager:
    """story.json from the pictures: a scene per run of pictures in one place with the same people."""

    def __init__(self, d):
        self.d = d
        self.sc = d.script
        self.poses: dict[str, dict[tuple, str]] = {}
        self.drawn: dict[str, dict[str, str]] = {}
        self.held: dict[str, dict[str, str]] = {}
        self.views: dict[str, dict[str, str]] = {}
        self.pairs: dict[tuple, str] = {}
        self.shrink: dict[str, float] = {}
        self.wider: dict[str, float] = {}
        self.broad: set[str] = set()
        self.grow: dict[str, float] = {}            # scenes of one wide drawing, framed a little wider
        self.untagged: set[str] = set()
        self.roomy: set[str] = set()            # scenes whose one person stands aside to make room for a tag
        self.beside: dict[str, dict[str, str]] = {}
        self.wears: dict[str, dict[str, str]] = {}
        self.sides: dict[frozenset, str] = {}   # two people seen together keep their sides: who stood left
        self.back: dict[str, float] = {}        # scenes whose people stand a little smaller, their heads off a busy wall
        self.last: tuple | None = None          # the last scene's place, people, shift and size
        self.near: dict[str, list[float]] = {}  # where the scenes before and after in the same place stand them
        self.placed: list[dict[str, float]] = []
        self.turned: set[str] = set()           # one-person scenes mirrored to face a thing on their left
        self.was: dict[str, dict[str, str]] | None = None   # what stood beside each drawn pose when last directed
        self.caps: dict[int, float] = {}        # scenes showing a tall thing whole: how big anyone there stands
        self.fit: dict[str, float] = {}         # scenes made smaller so heads and the subject stay in the safe area
        self.places: set[str] = set()           # places the film has shown so far, while staging
        self.short_tags: dict[str, Pic] = {}    # people named too late in their last scene for a tag to be read
        self.closer: set[str] = set()           # scenes of a long stretch of small people: no wide shot unless needed
        self.no_intro: set[int] = set()         # pictures that would show a thing whole only as its first picture
        self.scene_runs: dict[str, list[Pic]] = {}
        self.no_auto: set[str] = set()          # scenes whose added marks or cards found no room: left out
        self.unseen: set[int] = set()           # pictures whose added mark fell off screen: none there
        self.swap: dict[int, str] = {}          # screenplay marks staged as another kind (a shock on a resolve)
        self.cut_in: dict[str, list[float]] = {}    # scenes cut closer on their person after a long small hold
        self.pair_k: dict[str, dict[str, float]] = {}   # two-person scenes: each person's size against the scene's
        self.person_k: dict[str, float] | None = None   # each person's one size factor for the whole film

    # ---------------------------------------------------------- devices on cue words
    def _span(self, p: Pic, nxt: Pic | None) -> tuple[str, int]:
        """The narration a picture plays under, and where it starts in its line."""
        v = self.d.voice[p.n - 1]

        def at(q: Pic) -> int:
            if q.k == 1 or not q.on:
                return 0
            word, _, nth = q.on.partition("#")
            hits = S.occurrences(v.text, word)
            i = int(nth) - 1 if nth.isdigit() else 0
            return hits[i] if 0 <= i < len(hits) else 0
        a = at(p)
        b = at(nxt) if nxt is not None and nxt.n == p.n else len(v.text)
        return v.text[a:max(a, b)], a

    def _said_to_cue(self, p: Pic) -> str:
        """The line's narration up to the cue word of a picture's span (its end when it has none)."""
        if not getattr(self.d, "voice", None):
            return ""
        i = self.d.pics.index(p)
        text, a = self._span(p, self.d.pics[i + 1] if i + 1 < len(self.d.pics) else None)
        c = C.find(text)
        return self.d.voice[p.n - 1].text[:a + (c.at if c else len(text))]

    def feels(self, p: Pic, mark: str, said: str) -> str:
        """Who of a picture of two shows a mark of the narration: the one the line names last before the cue word
        (`said`); else a start (shock, exclaim, sweat) shows on the other when the acting person does something to
        them, and on the acting person when they do not; any other mark on the acting person."""
        if not p.other:
            return p.who
        names = _who_names(self.d)
        best, who = -1, None
        for cid in (p.who, p.other):
            c = self.sc.cast.get(cid)
            for w in [*names.get(cid, []), *((c.role,) if c is not None and c.role else ())]:
                hits = S.occurrences(said, w) if w else []
                if hits and hits[-1] > best:
                    best, who = hits[-1], cid
        if who is not None:
            return who
        if mark not in ("shock", "exclaim", "sweat"):
            return p.who
        other = "|".join(re.escape(w) for w in {p.other, *names.get(p.other, [])} if re.fullmatch(r"[\w .-]+", w))
        acts = p.touch or GRAB.search(p.does) or TOUCH_WORDS.search(p.does) or \
            (other and re.search(rf"\b(?:{other})\b", p.does, re.I))
        return p.other if acts else p.who

    def _devices(self) -> None:
        """Marks and number cards the screenplay left out, on the cue words of the narration (a doubt, a surprise,
        anger, strain, a success, a determined beat, a number), up to the good film's rate."""
        d, pics = self.d, self.d.pics
        for p in pics:
            p.auto = None
        if not pics or not getattr(d, "voice", None):
            return
        film = max(v.t1 for v in d.voice)
        have = [p for p in pics if p.mark in INNER or p.card or p.bubble or p.stamp]
        want = round(DEVICE_RATE * film) - len(have)
        starts = [p.t0 for p in have]
        found = []
        rank = {c.kind: i for i, c in enumerate(C.TABLE)}
        self.swap = {}
        for i, p in enumerate(pics):
            text, a = self._span(p, pics[i + 1] if i + 1 < len(pics) else None)
            det, sur = C.find(text, ("determination",)), C.find(text, ("a surprise",))
            if p.mark == "shock" and det and (sur is None or det.at <= sur.at):
                self.swap[id(p)] = "resolve"     # a determined beat first is not a start of surprise
            # a drawing of two has no one head to mark; a group is marked by its heads
            if p.mark or p.card or p.bubble or p.stamp or p.figure or p.t0 < DEVICE_FROM_S \
                    or p.t1 - p.t0 < DEVICE_PIC_S:
                continue
            v = d.voice[p.n - 1]
            # on its word, with time left to see it before the picture's end (its line's end for the last one)
            end = min(p.t1, v.t1) if p.last else p.t1
            if end - p.t0 < DEVICE_PIC_S:
                continue
            opts = []
            for c in C.find_all(text, OWN_KINDS):
                late = max(0.0, min(v.at_char(a + c.at) - p.t0, end - p.t0 - DEVICE_PIC_S, S.MAX_OFFSET_S))
                dev = C.own(c.kind)
                if dev == "card":
                    card = C.card_text(c.word)
                    # the opening screen keeps to the picture, its name tag and the captions
                    if card and p.t0 + late >= CARD_FROM_S:
                        opts.append((rank[c.kind], ("card", card, late)))
                elif dev and id(p) not in self.unseen:
                    mark = dev.split(":")[1]
                    opts.append((rank[c.kind], ("mark", mark, late, self.feels(p, mark, v.text[:a + c.at]))))
            if not opts and not C.find(text, OWN_KINDS):
                # no cue in the narration: the face the picture's own words give it, a moment into the picture
                got, whom = C.in_does(p.does), p.who
                if got is None and p.other:
                    got, whom = C.in_does(p.odoes or ""), p.other
                if got is not None and id(p) not in self.unseen:
                    late = min(0.3, end - p.t0 - DEVICE_PIC_S)
                    opts.append((len(rank), ("mark", got.device.split(":")[1], max(0.0, late), whom)))
            if opts:
                found.append((p.t0, p, opts))
        # each mark as it is staged (a shock on a determined beat is a resolve) and while it is up
        kinds = [(p.t0, p.t1, self.swap.get(id(p), p.mark) or ("card" if p.card else "")) for p in have]
        # no one kind of mark over a share of the film's devices: the screenplay's own count and stay
        used = Counter(k for _, _, k in kinds if k and k != "card")
        cap = max(2, math.floor(MARK_SHARE * max(len(have) + want, len(have)) + 1e-9))

        def choice(x) -> tuple | None:
            """The picture's strongest cue whose kind is under the cap, else none."""
            return next((o for o in x[2] if o[1][0] == "card" or used[o[1][1]] < cap), None)

        def gap(x, o) -> float:
            t = x[1].t0 + o[1][2]
            return min((abs(t - s) for s in starts), default=film)

        def fresh(x, o) -> bool:
            a, b = x[1].t0 + o[1][2], x[1].t1
            return not any(k == o[1][1] and max(a, t0) - min(b, t1) < SAME_MARK_S for t0, t1, k in kinds)
        # spread over the film: each pick goes where the film has gone longest without one, a narration cue before a
        # face the picture's words give, so the budget never runs out on the opening lines; the kind used least first
        while want > 0 and found:
            free = [(x, o) for x in found for o in [choice(x)] if o and gap(x, o) >= DEVICE_GAP_S and fresh(x, o)]
            if not free:
                break
            x, o = max(free, key=lambda xo: (min(gap(*xo), SPREAD_S), xo[1][0] < len(rank),
                                             -used[xo[1][1][1]] if xo[1][1][0] == "mark" else 0, -xo[1][0],
                                             -xo[0][0]))
            found = [y for y in found if y[1] is not x[1]]
            x[1].auto = o[1]
            starts.append(x[1].t0 + o[1][2])
            kinds.append((x[1].t0 + o[1][2], x[1].t1, o[1][1]))
            if o[1][0] == "mark":
                used[o[1][1]] += 1
            want -= 1

    # ---------------------------------------------------------- small people held long
    def cuts_in(self, bld) -> bool:
        """A shot that holds people under SMALL_SHARE of the frame longer than SMALL_HOLD_S (a tall thing shown whole,
        a place seen first) cuts in on them after WIDE_HOLD_S, the thing cropped; a tall thing shown whole cuts in
        after WIDE_BRIEF_S however short the hold; a group and a thought bubble stay wide. Whether a cut was added."""
        added, start, last = False, None, None
        for r in sorted(bld.frame_use(), key=lambda r: r["t"]):
            run = self.scene_runs.get(r["scene"]) or []
            small = r["person"] is not None and r["person"] < S.SMALL_SHARE and run and \
                not any(self._group(q.who) or q.bubble for q in run)
            if not small or r["end"] - r["t"] < 1e-6:
                start = None if r["end"] - r["t"] >= 1e-6 else start
                continue
            # small rows that follow each other are one stretch, across cuts and scenes
            start = r["t"] if start is None or r["t"] - last > 0.05 else start
            last = r["end"]
            # a tall thing shown whole is seen whole briefly, then the person with its nearest part; where it is
            # introduced or its line names it, it is what the picture is for and holds as any small shot does
            pic = next((q for q in run if q.t0 - 0.05 <= r["t"] < q.t1), run[0])
            brief = any(self._whole(q) and not q.figure for q in run) and not self._for_itself(pic)
            if r["kind"] != "wide" or (not brief and r["end"] - start <= SMALL_HOLD_S + 1e-6):
                continue
            t = r["t"] + WIDE_BRIEF_S if brief else max(r["t"] + 0.6, start + WIDE_HOLD_S)
            if t > r["end"] - 0.8 or any(abs(t - u) < 0.5 for u in self.cut_in.get(r["scene"], [])):
                continue
            self.cut_in.setdefault(r["scene"], []).append(round(t, 2))
            added = True
        return added

    # ---------------------------------------------------------- drawings
    def artist(self, text: str, who: str) -> str:
        """The words the drawing model gets: another person of the cast is named by what they are, not by an id."""
        for cid, ns in _who_names(self.d).items():
            if cid == who:
                continue
            what = self.sc.cast[cid].who.split(",")[0].strip().rstrip(".")
            for n in sorted(ns, key=len, reverse=True):
                if re.fullmatch(r"[A-Za-z][\w-]*", n):
                    text = re.sub(rf"\b{re.escape(n)}(?:'s)?\b", lambda m: f"the {_noun(what)}'s"
                                  if m.group(0).endswith("'s") else f"the {_noun(what)}", text, flags=re.I)
        return text

    def pose(self, cid: str, text: str, holds: str | None, facing: bool, by: str | None = None,
             wears: str | None = None) -> str:
        key = (text, holds, facing, by, wears)
        mine = self.poses.setdefault(cid, {})
        if key not in mine:
            pid = _slug(text, set(mine.values()) | set(self.d.catalogue))
            if holds and holds not in pid:
                pid = f"{pid}_{holds}"[:32]
            pid = self._fresh(cid, pid, by, set(mine.values()))
            mine[key] = pid
            view = "three-quarter" if facing or by or TOWARD.search(text) else "front"
            draw = self.artist(text, cid) + (", turned toward the right, facing someone there" if facing else "")
            self.drawn.setdefault(cid, {})[pid] = draw
            self.views.setdefault(cid, {})[pid] = view
            if holds:
                self.held.setdefault(cid, {})[pid] = holds
            if by:
                self.beside.setdefault(cid, {})[pid] = by
            if wears:
                self.wears.setdefault(cid, {})[pid] = wears
        return mine[key]

    def _fresh(self, cid: str, pid: str, by: str | None, taken: set[str]) -> str:
        """A pose id that never reuses a drawing made with another thing beside the person (or none): the story
        directed before says what each drawn pose had beside it."""
        if getattr(self.d, "b", None) is None:
            return pid                          # reading the pictures only, nothing measured or drawn
        if self.was is None:
            old, _ = S.read(self.d.root)
            self.was = {c: dict((v or {}).get("beside") or {}) for c, v in ((old or {}).get("cast") or {}).items()
                        if isinstance(v, dict)}
        if not self.d.b.has(f"{cid}_{pid}") or self.was.get(cid, {}).get(pid) == by:
            return pid
        base = f"{pid}_{by}"[:32] if by and by not in pid else pid
        out, k = base, 2
        while out in taken or (self.d.b.has(f"{cid}_{out}") and self.was.get(cid, {}).get(out) != by):
            out, k = f"{base}_{k}"[:32], k + 1
        return out

    def _match_heads(self) -> None:
        """The measuring build sizes every pose as the film will: matched to the median head of the poses the film
        lists, a pose holding a thing by the face kept whole."""
        bld = self.d.b
        for cid, mine in self.poses.items():
            person = bld.story.cast.get(cid)
            if person is not None and mine:
                person.poses = sorted(set(mine.values()))
                person.holds = dict(self.held.get(cid, {}))
                person.beside = dict(self.beside.get(cid, {}))
        for cache in ("_head_refs", "_bands"):
            bld.__dict__.pop(cache, None)

    def pair(self, a: str, b: str) -> str:
        if (a, b) not in self.pairs:
            self.pairs[(a, b)] = f"pair{len(self.pairs) + 1}"
        return self.pairs[(a, b)]

    def pair_pose(self, fid: str, p: Pic) -> str:
        key = (f"{p.does}; {p.odoes}", p.holds or p.oholds, False, p.wears, p.owears, p.by)
        mine = self.poses.setdefault(fid, {})
        if key not in mine:
            pid = _slug(p.does, set(mine.values()) | set(self.d.catalogue))
            mine[key] = pid
            # other clothes for this picture override the sheet's, so they are named on each person
            wa = f", wearing {p.wears}," if p.wears else ""
            wb = f", wearing {p.owears}," if p.owears else ""
            self.drawn.setdefault(fid, {})[pid] = (f"on the left, the first character{wa} "
                                                   f"{self.artist(p.does, p.who)}; on the right, facing them, the "
                                                   f"second character{wb} {self.artist(p.odoes, p.other)}")
            self.views.setdefault(fid, {})[pid] = "three-quarter"
            tid = p.holds or p.oholds
            if tid:
                self.held.setdefault(fid, {})[pid] = tid
            if p.by:
                self.beside.setdefault(fid, {})[pid] = p.by
        return mine[key]

    def assign(self) -> None:
        """Each picture's drawings: one per person, or one of both when they touch."""
        for p in self.d.pics:
            p.anchor = _anchor(p)
            if p.other and p.touch:
                p.figure = self.pair(p.who, p.other)
                p.pose = self.pair_pose(p.figure, p)
            elif p.other:
                p.pose = self.pose(p.who, p.does, p.holds, True, wears=p.wears)
                p.opose = self.pose(p.other, p.odoes, p.oholds, True, wears=p.owears)
            else:
                p.pose = self.pose(p.who, p.does, p.holds, False, p.by, p.wears)

    # ---------------------------------------------------------- the story
    def run(self) -> dict:
        d, pics = self.d, self.d.pics
        self.sides, self.last, self.near = {}, None, {}
        self.assign()
        self._devices()
        self._match_heads()
        self.caps = {}
        runs: list[list[Pic]] = []
        for p in pics:
            # a picture with a bubble or a thing beside the person stands them aside: a scene of its own
            # a picture that shows a tall thing whole is a scene of its own: only it stands smaller for the thing
            if runs and runs[-1][-1].where == p.where and self._cast(runs[-1][-1]) == self._cast(p) \
                    and self._aside(runs[-1][-1]) == self._aside(p) and self._whole(runs[-1][-1]) == self._whole(p):
                runs[-1].append(p)
            else:
                runs.append([p])
        tags = self._tags(runs)
        # where each scene's people would stand on their own, so a scene can stay near the next one in that place
        alone = [self._xs(run, *self._size(run)[::-1]) for run in runs]
        self.sides, self.last, self.placed, self.places, self.scene_runs = {}, None, [], set(), {}
        scenes, prev_where = [], None
        for i, run in enumerate(runs):
            self.near = {}
            for j, xs in ((i - 1, self.placed[-1] if self.placed else {}), (i + 1, alone[i + 1] if i + 1 < len(runs)
                                                                         else {})):
                if 0 <= j < len(runs) and runs[j][0].where == run[0].where and set(xs) == set(alone[i]):
                    for key, x in xs.items():
                        self.near.setdefault(key, []).append(x)
            scenes.append(self._scene(run, prev_where, tags))
            if self.last and self.last[2] != scenes[-1]["id"]:
                self.last = None            # a scene placed another way (a group, a wide drawing) breaks the chain
            self.placed.append({k: v["at"] for k, v in scenes[-1]["people"].items()})
            prev_where = run[0].where
        self._steady(scenes)
        last = pics[-1]
        # the last picture ends close on its person, unless they walk off in it (a close shot after they left)
        leaves = "exit" in scenes[-1]["people"].get(last.who, {})
        if not last.figure and not last.other and len(scenes[-1]["shots"]) and last.t1 - last.t0 > 1.6 and not leaves \
                and scenes[-1]["shots"][-1]["shot"] != "close":
            scenes[-1]["shots"].append({"shot": "close", "of": last.who, "on": _anchor(last, 0.8)})
        cast = {}
        for cid, c in self.sc.cast.items():
            mine = sorted(set(self.poses.get(cid, {}).values()))
            if not mine:
                continue
            entry = {"name": c.name, "role": c.role, "who": c.who, "poses": mine,
                     "draw": dict(sorted(self.drawn[cid].items())), "views": dict(sorted(self.views[cid].items()))}
            if c.group:
                entry["group"] = c.group
            if self.held.get(cid):
                entry["holds"] = dict(sorted(self.held[cid].items()))
            if self.beside.get(cid):
                entry["beside"] = dict(sorted(self.beside[cid].items()))
            if self.wears.get(cid):
                entry["wears"] = dict(sorted(self.wears[cid].items()))
            cast[cid] = entry
        for (a, b), fid in self.pairs.items():
            ca, cb = self.sc.cast[a], self.sc.cast[b]
            entry = {"name": "", "who": f"{ca.who.rstrip('.')}; and {cb.who.rstrip('.')}",
                     "poses": sorted(set(self.poses[fid].values())), "draw": dict(sorted(self.drawn[fid].items())),
                     "views": dict(sorted(self.views[fid].items())), "pair": [a, b]}
            if a in cast:
                entry["scale_as"] = a
            if self.held.get(fid):
                entry["holds"] = dict(sorted(self.held[fid].items()))
            if self.beside.get(fid):
                entry["beside"] = dict(sorted(self.beside[fid].items()))
            cast[fid] = entry
        sets = {sid: ({"what": s.what} if s.what else {}) for sid, s in self.sc.sets.items()
                if any(p.where == sid for p in pics)}
        props = {}
        for tid, t in self.sc.things.items():
            if any(tid in (p.holds, p.oholds, p.thing, p.by) for p in pics):
                asset = tid if d.b.has(tid) else f"prop_{tid}" if d.b.has(f"prop_{tid}") else tid
                props[tid] = {"w": t.w or 0.16, **({"asset": asset} if asset != tid else {}),
                              **({"what": t.what} if t.what else {})}
        for p in pics:
            if p.bubble in self.sc.things:
                # a thing of the screenplay thought of: its own picture in a drawn bubble, nothing new to draw
                t = self.sc.things[p.bubble]
                asset = p.bubble if d.b.has(p.bubble) else f"prop_{p.bubble}" if d.b.has(f"prop_{p.bubble}") \
                    else p.bubble
                props[self._bubble(p)] = {"w": round(self._framed_w(asset), 3), "asset": asset,
                                          **({"what": t.what} if t.what else {}), "frame": "bubble"}
            elif p.bubble in self.sc.cast:
                # someone of the cast thought of: one of their drawings already made, else drawn from their look
                c = self.sc.cast[p.bubble]
                # a drawing of them from this picture or before, hands free and nothing beside: never one that
                # gives a later moment away
                made = [f"{p.bubble}_{q.pose}" for q in pics[:pics.index(p) + 1]
                        if q.who == p.bubble and not q.other and q.pose and d.b.has(f"{p.bubble}_{q.pose}")
                        and q.pose not in self.held.get(p.bubble, {}) and q.pose not in self.beside.get(p.bubble, {})]
                props[self._bubble(p)] = ({"w": round(self._framed_w(made[0]), 3), "asset": made[0],
                                           "what": c.who[:200], "frame": "bubble"} if made else
                                          {"w": BUBBLE_W, "what": c.who[:200], "bubble": True})
            elif p.bubble:
                props[self._bubble(p)] = {"w": BUBBLE_W, "what": p.bubble, "bubble": True}
        d.drawn_for = self.drawn
        # a shot held long pushes in slowly, so no picture stands frozen
        return {"story": 1, "look": {"drift": True}, "music": {"sound": "bed_room", "volume": 0.16}, "cast": cast,
                "sets": sets, "props": props, "scenes": scenes}

    def head_h(self, key: str, pose: str, size: float) -> float:
        box = _figure(self.d.b, key, pose, False, size)["headbox"]
        return max(1.0, box[3] - box[1])

    def _steady(self, scenes: list[dict]) -> None:
        """One person in one place keeps about one size from scene to scene: a scene that would show them much bigger
        or smaller than where they were last seen in that stay stands them nearer that size (smaller only, so nothing
        leaves the frame), and a closer look comes from the camera, which zooms the place with them."""
        pairs = []
        for i, b in enumerate(scenes):
            for key in b["people"]:
                for a in reversed(scenes[:i]):
                    if a["set"] != b["set"]:
                        break           # a stay in a place ends where the film leaves it
                    if key in a["people"]:
                        pairs.append((a, b, key))
                        break
        for _ in range(len(scenes)):
            changed = False
            for a, b, key in pairs:
                if self._group(key):
                    continue
                pa, pb = a["people"][key], b["people"][key]
                ha, hb = self.head_h(key, pa["pose"], pa["size"]), self.head_h(key, pb["pose"], pb["size"])
                big, small = (b, ha) if hb > ha else (a, hb)
                k = SIZE_STEP * small / max(ha, hb)
                # never under the smallest size a person may stand
                k = max(k, *(SIZE_MIN / v["size"] for v in big["people"].values()))
                if k < 1.0 - 1e-3:
                    for v in big["people"].values():
                        v["size"] = round(v["size"] * k, 3)
                    changed = True
            if not changed:
                break

    def _framed_w(self, asset: str) -> float:
        """How wide a thing's own picture stands in a bubble: its longer side FRAMED_W of the canvas width."""
        from .resolve import image_size
        entry = self.d.b.assets.get(asset) if isinstance(getattr(self.d.b, "assets", None), dict) else None
        size = None
        if isinstance(entry, dict):
            size = (entry.get("width"), entry.get("height"))
            if not all(isinstance(v, int) and v > 0 for v in size):
                path = self.d.root / str(entry.get("path") or "")
                size = image_size(path) if path.is_file() else None
        k = size[0] / size[1] if size else 1.0
        return FRAMED_W * min(1.0, k)

    @staticmethod
    def _bubble(p: Pic) -> str:
        return "bubble_" + _slug(p.bubble or "", set())[:20].rstrip("_")

    @staticmethod
    def _aside(p: Pic) -> bool:
        return bool(p.bubble or p.thing) and not p.other

    @staticmethod
    def _cast(p: Pic) -> tuple:
        return (p.figure,) if p.figure else tuple(p.people)

    def tag_need(self, cid: str) -> float:
        """How long a name tag stays up: the lead's a little longer, everyone's long enough to read."""
        c = self.sc.cast.get(cid)
        return float(self.d.b.stage.get("tag_for") or 2.0) if c is not None and c.lead else S.TAG_MIN_S

    def tag_time(self, pic: Pic, word: str) -> float:
        if not word:
            return pic.t0 + 0.15
        n, w = word.split(":", 1)
        v = self.d.voice[int(n) - 1]
        return v.at_char(S.occurrences(v.text, w)[0])

    def _tags(self, runs: list[list[Pic]] | None = None) -> dict[str, tuple[Pic, str]]:
        """Where each named person's tag goes: the first picture of them in or after the line that says their name
        (else a word for them), on that word when the picture holds it, and in a scene that lasts long enough to read
        it (else the next picture of them that does)."""
        out = self._tags_said()
        ends = {id(p): run[-1].t1 for run in runs or [] for p in run}
        self.short_tags = {}
        aka = None
        for cid, (pic, word) in list(out.items()):
            need = self.tag_need(cid)
            if not ends or ends.get(id(pic), math.inf) - self.tag_time(pic, word) >= need - 1e-6:
                continue
            # a tag long after the name is a name nobody connects to the face: a later picture only while it is near
            fits = [q for q in self.d.pics if pic.t0 < q.t0 <= self.tag_time(pic, word) + TAG_LATE_S
                    and cid in q.people and not q.figure and ends.get(id(q), 0) - (q.t0 + 0.15) >= need - 1e-6]
            later = next((q for q in fits if not q.other), None) or next(iter(fits), None)
            if aka is None:
                aka = self._tags_said(aka_only=True)
            # no room after the name: where a word for them (their role) was said, if a tag can be read there
            alt = aka.get(cid)
            if later is not None:
                out[cid] = (later, "")
            elif alt is not None and alt[0] is not pic and \
                    ends.get(id(alt[0]), 0) - self.tag_time(*alt) >= need - 1e-6:
                out[cid] = alt
            else:
                # a tag up for less than it takes to read is no tag: the director says where room would come from
                self.short_tags[cid] = pic
                del out[cid]
        return out

    def _tags_said(self, aka_only: bool = False) -> dict[str, tuple[Pic, str]]:
        d, out = self.d, {}
        for cid, c in self.sc.cast.items():
            mine = [p for p in d.pics if cid in p.people and not p.figure]
            if not c.name or not mine:
                continue
            said = None
            for words in ((c.aka,) if aka_only else ([c.name], c.aka)):
                for ln in d.lines:
                    w = next((w for w in words if w and S.occurrences(ln.text, w)), None)
                    if w:
                        said = (ln.n, w)
                        break
                if said:
                    break
            if said is None:
                if not aka_only:
                    out[cid] = (mine[0], "")
                continue
            n, w = said
            v = d.voice[n - 1]
            tw = v.at_char(S.occurrences(v.text, w)[0])
            # alone in the picture the name is said in (else the next one), with time left to read it
            pic = next((p for p in mine if p.n == n and p.t0 <= tw < p.t1 and not p.other), None)
            if pic is not None:
                out[cid] = (pic, f"{n}:{w}" if tw < pic.t1 - S.TAG_MIN_S else "")
                continue
            pic = next((p for p in mine if p.t0 >= tw - 1e-6 and not p.other), None) or \
                next((p for p in mine if p.t1 > tw), None) or mine[-1]
            out[cid] = (pic, "")
        return out

    def _level(self, tid: str) -> str:
        t = self.sc.things.get(tid)
        return t.at if t is not None and t.at else "floor"

    def _xs(self, run: list[Pic], size: float, sid: str = "") -> dict[str, float]:
        p = run[0]
        if p.figure or not p.other:
            side = any(q.bubble or q.thing for q in run)
            cid = self._cast(p)[0]
            group = self._group(cid)
            if side and not group:
                # the thing stands on whichever side keeps the head off a busy wall (its usual right in a near tie),
                # moving with the person inside the safe area
                xs, far, turn = self._beside(run, cid, 1)
                return self._quiet(run, sid, xs, size, far, turn, alt=self._beside(run, cid, -1))
            if sid in self.roomy and not group:
                return self._quiet(run, sid, {cid: 0.4}, size, (0.0, -0.04, 0.04))
            fig = _figure(self.d.b, cid, p.pose, False, size)
            if group and not self.d.b.picture(f"{cid}_{p.pose}"):
                # not drawn yet: staged as wide as its drawing will be, so drawing it moves nobody
                fig = {**fig, "w": GROUP_ASPECT * fig["h"], "left": -GROUP_ASPECT * fig["h"] / 2,
                       "right": GROUP_ASPECT * fig["h"] / 2}
            if group:
                # a group fills the safe area's width (seen wide, it would otherwise stand small beside the people of
                # the mid shots), its heads kept under the platform's UI
                bld = self.d.b
                safe = bld.profile.safe
                tall = (bld.floor - safe.y) / max(1.0, fig["h"])
                # drawn with a thing beside it (a statue), the thing's side may run past the safe width to the canvas
                wide = max(GROUP_FILL * safe.w, BY_FILL * self.d.W) if any(q.by for q in run) else GROUP_FILL * safe.w
                k = self.grow.setdefault(sid, max(0.5, min(1.35, tall, wide / max(1.0, fig["w"]))))
                self.broad.add(sid)
                return {cid: round(0.5 - k * (fig["left"] + fig["right"]) / 2 / self.d.W, 3)}
            if p.figure or fig.get("w", 0) > 0.7 * fig.get("h", 1):
                # a wide drawing (two people) stands with its middle in the middle, not its feet, and as big as the
                # frame's width allows, since it is seen wide
                self.broad.add(sid)
                bld = self.d.b
                # grown only while its drawings (a tall thing drawn in it) stay under the platform's top, never in a
                # place sized for a tall thing, so nobody jumps in size there
                figs = [_figure(bld, cid, q.pose, False, size) for q in run if q.pose]
                room = bld.floor - bld.profile.safe.y
                tall = room / max(1.0, *(bld.floor - f.get("top", bld.floor - f["h"]) for f in figs or [fig]))
                heads = room / max(1.0, *(bld.floor - f["headbox"][1] for f in figs or [fig]))
                # past the safe top, but never off the canvas
                heads = min(heads, 0.98 * bld.floor / max(1.0, *(bld.floor - f.get("top", bld.floor - f["h"])
                                                                  for f in figs or [fig])))
                wide = max(f["w"] for f in figs or [fig])
                grow = min(1.35, 0.8 * self.d.W / max(1.0, wide), self._cap(run) / max(1e-6, size))
                # a thing drawn taller than the place was sized for runs up past the safe top; only heads shrink it
                k = self.grow.setdefault(sid, min(heads, max(1.0, min(tall, grow))))
                fig = _figure(self.d.b, cid, p.pose, False, size * k)
                return {cid: round(0.5 - (fig["left"] + fig["right"]) / 2 / self.d.W, 3)}
            return self._quiet(run, sid, {cid: 0.5}, size, (0.0, -0.06, 0.06, -0.1, 0.1, -0.14, 0.14))
        left, right = self._order(p)
        poses = {k: [self._poses_of(q)[k] for q in run] for k in (left, right)}
        ks = self._match_pair(sid, poses, size)
        sizes = (size * ks[left], size * ks[right])
        need = self._need(left, poses[left], right, poses[right], sizes)
        if any(TOUCH_WORDS.search(f"{q.does} {q.odoes}") for q in run):
            need *= 0.75                    # hands meet over a thing handed over
        elif any(q.holds or q.oholds for q in run):
            # a thing held out between them may pass in front of the other's body, never a face: framed on the heads
            # and the thing, not the full arm span
            need = max(need * HELD_NEAR, self._need(left, poses[left], right, poses[right], sizes, faces=True))
        else:
            # two facing each other stand close, a reaching hand may pass the other's body but never their face
            need = max(need * TWO_NEAR, self._need(left, poses[left], right, poses[right], sizes, heads=True))
        need *= self.wider.get(sid, 1.0)
        half = min(0.34, need / self.d.W / 2)
        self.sides[frozenset((left, right))] = left
        return self._quiet(run, sid, {left: 0.5 - half, right: 0.5 + half}, size, (0.0, -0.03, 0.03, -0.06, 0.06))

    def _thing_w(self, tid: str) -> float:
        t = self.sc.things.get(tid)
        return t.w if t is not None and t.w else 0.16

    def _edge(self, w: float, side: int) -> float:
        """The furthest a thing w wide stands to one side (1 right, -1 left), its middle inside the safe area."""
        safe = self.d.b.profile.safe
        return (safe.x + safe.w) / self.d.W - w / 2 - 0.01 if side > 0 else safe.x / self.d.W + w / 2 + 0.01

    def _thing_max(self, tid: str, side: int = 1) -> float:
        return self._edge(self._thing_w(tid), side)

    def _bubble_max(self, tid: str, side: int = 1) -> float:
        """The furthest a bubble's middle stands to one side: inside the safe area, or where it stands beside a person
        in their usual place when it is wider than that leaves."""
        usual = 0.5 + side * (THING_GAP + 0.04 - 0.2)
        return max(usual, self._edge(BUBBLE_W, side)) if side > 0 else min(usual, self._edge(BUBBLE_W, side))

    def _room(self, tid: str) -> float:
        """How near a thing beside one person may stand: a narrow thing nearer, never nearer than a body and half it."""
        return max(0.2, min(THING_ROOM, self._thing_w(tid) / 2 + 0.12))

    def _thing_x(self, tid: str, x: float, wall: bool, side: int = 1) -> float:
        """Where a thing beside one person standing at x stands: to their right (side 1) or left, inside the safe
        area."""
        at = x + side * (THING_GAP + (0.04 if wall else 0.0))
        return min(at, self._thing_max(tid, 1)) if side > 0 else max(at, self._thing_max(tid, -1))

    def _thing_at(self, tid: str, x: float, side: int) -> float:
        """Where a thing or a bubble beside one person standing at x is put."""
        if tid.startswith("bubble_"):
            at = x + side * (THING_GAP + 0.04)
            return min(at, self._bubble_max(tid, 1)) if side > 0 else max(at, self._bubble_max(tid, -1))
        near = x + side * self._room(tid)
        at = self._thing_x(tid, x, self._level(tid) != "floor", side)
        if side > 0:
            return min(max(near, at), self._thing_max(tid, 1))
        return max(min(near, at), self._thing_max(tid, -1))

    def _beside(self, run: list[Pic], cid: str, side: int) -> tuple[dict[str, float], tuple[float, ...], bool]:
        """One person beside a thing or a bubble on one side: where they stand, how far they may shift with it kept
        in the safe area and its gap kept, and whether they are mirrored to face it."""
        x0 = 0.5 - side * 0.2
        if any(q.bubble for q in run):
            bubbles = [self._bubble(q) for q in run if q.bubble]
            far = tuple(side * dx for dx in (0.0, -0.04, 0.04, -0.08, 0.08)
                        if all(side * (x0 + side * (dx + THING_GAP + 0.04) - self._bubble_max(t, side)) <= 1e-9
                               for t in bubbles))
        else:
            things = [(q.thing, self._level(q.thing) != "floor") for q in run if q.thing]
            far = tuple(side * dx for dx in (0.0, -0.04, 0.04, -0.08, 0.08, 0.1, 0.12, 0.14, 0.16, 0.18, 0.2)
                        if all(side * (self._thing_x(t, x0 + side * dx, wall, side) - x0 - side * dx)
                               >= self._room(t) - 1e-9 for t, wall in things))
        return {cid: x0}, far or (0.0,), side < 0

    def _group(self, cid: str) -> int:
        c = self.sc.cast.get(cid)
        return int(c.group or 0) if c is not None else 0

    def _quiet(self, run: list[Pic], sid: str, xs: dict[str, float], size: float, shifts: tuple[float, ...],
               mirror: bool = False, alt: tuple | None = None) -> dict[str, float]:
        """Where the people of a scene stand: as laid out, or moved together a little aside and a little further back
        when the place's wall is busy round a head or its hat in any pose of the scene (a lamp, a frame, a window), as
        the film measures it for a rim. One place for the whole scene, and the place of the scene before when it
        shows the same people in the same place, so nobody jumps between pictures."""
        bld, W, where = self.d.b, self.d.W, run[0].where
        poses: dict[str, set] = {}
        for q in run:
            for key, pose in self._poses_of(q).items():
                poses.setdefault(key, set()).add(pose)
        two = len(xs) > 1
        kind = "bubble" if any(q.bubble for q in run) else "thing" if any(q.thing for q in run) else ""
        plate = {"plate": f"{where}_plate"}
        # a scene smaller already stands no further back than BACK allows in all
        ks = [k for k in BACK if k * self.shrink.get(sid, 1.0) >= BACK[-1] - 1e-9] or [1.0]
        # the layout as given, and the mirrored one (a thing on the person's other side) when there is one
        layouts = [(xs, shifts, mirror, 0.0)] + ([(*alt, ALT_W)] if alt else [])

        def key_of(lay: dict) -> tuple:
            return where, kind, tuple(sorted((key, round(x, 3)) for key, x in lay.items()))

        def worst_at(lay: dict, flip: bool, dx: float, k: float) -> float:
            worst = 0.0
            for key, x in lay.items():
                if not 0.15 <= x + dx <= 0.85:
                    return math.inf
                for pose in sorted(poses.get(key, ())):
                    # a head standing on a drawn thing (a dome behind the face) counts as busy as one beside it
                    worst = max(worst, bld.head_busy(plate, key, pose, (x + dx) * W, flip or (two and x > 0.5),
                                                     size * k * (self.pair_k.get(sid) or {}).get(key, 1.0),
                                                     inside=True))
            return worst
        got = None
        try:
            for lay, sh, flip, _ in layouts:
                if got is None and self.last and self.last[0] == key_of(lay):
                    # the scene before kept, when it is allowed here and quiet for this scene's own poses too
                    dx, k = self.last[1]
                    if any(abs(dx - v) < 1e-9 for v in sh) and k in ks and worst_at(lay, flip, dx, k) <= S.HALO_BUSY:
                        got = (lay, flip, dx, k)
            if got is None:
                best = None
                for lay, sh, flip, extra in layouts:
                    for k in ks:
                        for dx in sh:
                            # the place as laid out, its usual side, the full size and where the scenes before and
                            # after stand win a near tie
                            score = worst_at(lay, flip, dx, k) + extra + 0.02 * abs(dx) / 0.06 + \
                                0.05 * (1 - k) / 0.075 + NEAR_W * max(
                                    [min(abs(x + dx - t) for t in self.near[key]) for key, x in lay.items()
                                     if self.near.get(key)], default=0.0)
                            if best is None or score < best[0] - 1e-9:
                                best = (score, lay, flip, dx, k)
                got = best[1:]
        except KeyError:
            return xs
        lay, flip, dx, k = got
        self.last = (key_of(lay), (dx, k), sid)
        if k != 1.0:
            self.back[sid] = k
        else:
            self.back.pop(sid, None)
        if flip and not two:
            self.turned.add(sid)
        else:
            self.turned.discard(sid)
        return {key: round(x + dx, 3) for key, x in lay.items()}

    def _order(self, p: Pic) -> tuple[str, str]:
        """Left and right of two people: the sides they had when last seen together, so a cut never swaps them."""
        was = self.sides.get(frozenset((p.who, p.other)))
        return (p.other, p.who) if was == p.other else (p.who, p.other)

    def _need(self, a: str, la: list[str], b: str, rb: list[str], size, heads: bool = False,
              faces: bool = False) -> float:
        """How far right of a's feet b's feet stand so no height has the two bodies meet; with `heads`, only the
        heights of either head (a hand there would lie across a face); with `faces`, only a body against the other's
        face (two hands or a held thing may cross). `size` is one size or (a's, b's)."""
        bld = self.d.b
        sa, sb = size if isinstance(size, tuple) else (size, size)
        left, right = {}, {}
        band: set[int] = set()
        face: list[dict[int, float]] = [{}, {}]
        for i, (cid, poses, flip, store, pick, sz) in enumerate(((a, la, False, right, max, sa),
                                                                 (b, rb, True, left, min, sb))):
            for pose in poses:
                fig = _figure(bld, cid, pose, flip, sz)
                hb = fig["headbox"]
                band.update(range(int(hb[1] // 16), int(hb[3] // 16) + 1))
                for k in range(int(hb[1] // 16), int(hb[3] // 16) + 1):
                    v = hb[2] if i == 0 else hb[0]
                    face[i][k] = max(face[i].get(k, v), v) if i == 0 else min(face[i].get(k, v), v)
                for r0, r1, x0, x1 in fig["rows"]:
                    for k in range(int(r0 // 16), int(r1 // 16) + 1):
                        v = x1 if pick is max else x0
                        store[k] = pick(store.get(k, v), v)
        if faces:
            gaps = [right[k] - face[1][k] for k in right if k in face[1]]
            gaps += [face[0][k] - left[k] for k in left if k in face[0]]
        else:
            gaps = [right[k] - left[k] for k in right if k in left and (not heads or k in band)]
        return max([0.2 * bld.fig_h, *gaps]) + 0.03 * self.d.W

    def _match_pair(self, sid: str, poses: dict[str, list[str]], size: float) -> dict[str, float]:
        """Two people of one picture look one size: where their drawings differ by more than PAIR_TOL in head or in
        height (a stout man drawn with a big head), the bigger stands smaller, to the middle of the two measures."""
        if sid in self.pair_k:
            return self.pair_k[sid]
        ks = {cid: round(max(SIZE_MIN / size, self.people_k().get(cid, 1.0)), 3) for cid in poses}
        self.pair_k[sid] = ks
        return ks

    def _measures(self, cid: str, poses: list[str], size: float = 1.0) -> tuple[float, float]:
        """A person's head and head-to-feet height, the middle of their drawings."""
        bld = self.d.b
        figs = [_figure(bld, cid, pose, False, size) for pose in dict.fromkeys(poses)]
        head = sorted(f["headbox"][3] - f["headbox"][1] for f in figs)[(len(figs) - 1) // 2]
        tall = sorted(bld.floor - f["headbox"][1] for f in figs)[(len(figs) - 1) // 2]
        return max(1.0, head), max(1.0, tall)

    def people_k(self) -> dict[str, float]:
        """One size factor a person keeps in every picture of the film: someone seen beside another and drawn more
        than PAIR_TOL off the lead (else the middle person of the pairs) in head or height, measured in the pictures
        they share with the lead where there are any, stands nearer the lead's measure, to the geometric middle of
        the two ratios, so a pair looks one size and nobody jumps between scenes."""
        if self.person_k is not None:
            return self.person_k
        self.person_k = {}
        poses: dict[str, list[str]] = {}
        paired: set[str] = set()
        for q in self.d.pics:
            if q.figure or not q.pose:
                continue
            for key, pose in self._poses_of(q).items():
                if pose and not self._group(key):
                    poses.setdefault(key, []).append(pose)
            if q.other and not self._group(q.who) and not self._group(q.other):
                paired |= {q.who, q.other}
        paired &= set(poses)
        if len(paired) < 2:
            return self.person_k
        got = {cid: self._measures(cid, poses[cid]) for cid in paired | {c for c in poses if self._lead(c)}}
        ref = next((c for c in got if self._lead(c)), None)
        if ref is None:
            ref = sorted(paired, key=lambda c: got[c][0] * got[c][1])[(len(paired) - 1) // 2]
        hr, tr = got[ref]
        # beside the reference itself: as the two are drawn in those pictures, their geometric mean
        beside: dict[str, list[tuple[float, float]]] = {}
        for q in self.d.pics:
            if q.other and not q.figure and ref in (q.who, q.other) and q.pose and q.opose:
                ps = self._poses_of(q)
                cid = q.other if q.who == ref else q.who
                if cid in paired:
                    (h, t), (h0, t0) = self._measures(cid, [ps[cid]]), self._measures(ref, [ps[ref]])
                    beside.setdefault(cid, []).append((h / h0, t / t0))
        for cid in paired - {ref}:
            if beside.get(cid):
                rs = beside[cid]
                h, t = (math.exp(sum(math.log(x[i]) for x in rs) / len(rs)) for i in (0, 1))
            else:
                h, t = got[cid][0] / hr, got[cid][1] / tr
            r = math.sqrt(h * t)
            if max(h, 1 / h, t, 1 / t) > PAIR_TOL + 1e-9 and abs(math.log(r)) > 1e-3:
                self.person_k[cid] = round(min(PAIR_GROW, 1 / r), 3)
        return self.person_k

    def _lead(self, cid: str) -> bool:
        c = self.sc.cast.get(cid)
        return bool(getattr(c, "lead", False))

    def _size(self, run: list[Pic]) -> tuple[str, float]:
        """A scene's id and how big its people stand."""
        first = run[0]
        sid = f"l{first.n}" + ("" if first.k == 1 else "abcdefghij"[min(first.k - 2, 9)])
        two = bool(first.other) and not first.figure
        aside = not two and any(q.bubble or q.thing for q in run)
        # one person beside a thought or a thing is seen wide, so stands bigger
        size = (SIZE_TWO if two else SIZE_ASIDE if aside else SIZE_ONE) * self.shrink.get(sid, 1.0)
        # a tall thing drawn with someone (a block, a statue) stays whole under the platform's top where the scene
        # shows it whole; after that cap, a scene whose drawing still runs past the safe area stands smaller on its own
        return sid, min(size, self._cap(run)) * self.fit.get(sid, 1.0)

    def _cap(self, run: list[Pic]) -> float:
        """The biggest a person may stand in a scene that shows a tall thing drawn with them whole: its top under the
        platform's top (a group is fitted to the frame where it is placed). A scene whose thing may run off the top is
        not made smaller for it."""
        key = id(run[0])
        if key not in self.caps:
            bld = self.d.b
            room = bld.floor - bld.profile.safe.y
            tall = [bld.floor - _figure(bld, q.figure or q.who, q.pose, False, 1.0).get("top", bld.floor)
                    for q in run if q.pose and self._whole(q) and not self._group(q.who)]
            # sized by the thing as most drawings show it, so one drawing of it too tall does not shrink the scene; a
            # very tall thing runs up past the safe top rather than standing people under CAP_MIN
            fits = sorted(room / h for h in tall if h > 0)
            self.caps[key] = max(CAP_MIN, fits[(len(fits) - 1) // 2] if fits else 9.0)
        return self.caps[key]

    def _whole(self, p: Pic) -> bool:
        """Whether a picture shows the thing drawn with its person whole: the first picture of that thing, the film's
        subject where it comes to be (from the outcome on, and in line 1), a line that names it, or a drawing of
        several people. Elsewhere the thing may run off the top of a closer shot."""
        if not p.by:
            return False
        if p.figure or self._group(p.who):
            return True
        if next(q for q in self.d.pics if q.by == p.by) is p and id(p) not in self.no_intro:
            return True
        ln = next((x for x in self.d.lines if x.n == p.n), None)
        names = _thing_names(self.d, p.by)[1:]
        if ln is not None and any(S.occurrences(ln.text, w) for w in names if w):
            return True
        hook = self.d.lines[0].text
        out_n = next((x.n for x in self.d.lines if x.part == "outcome"), self.d.lines[-1].n)
        subject = any(S.occurrences(hook, w) for w in names if w)
        return subject and (p.n == self.d.lines[0].n or p.n >= out_n)

    def _for_itself(self, p: Pic) -> bool:
        """Whether a picture shows its thing for the thing's own sake: its first picture, or a line that names it."""
        if not p.by or p.figure:
            return False
        if next(q for q in self.d.pics if q.by == p.by) is p and id(p) not in self.no_intro:
            return True
        ln = next((x for x in self.d.lines if x.n == p.n), None)
        return ln is not None and any(S.occurrences(ln.text, w) for w in _thing_names(self.d, p.by)[1:] if w)

    def _named_at(self, p: Pic) -> list[float]:
        """When the line of a picture names its thing, from the picture's start on (later pictures' words too)."""
        if not p.by or p.by not in self.sc.things or not getattr(self.d, "voice", None):
            return []
        v = self.d.voice[p.n - 1]
        _, a = self._span(p, None)
        return [v.at_char(j + len(w)) for w in _thing_names(self.d, p.by) for j in S.occurrences(v.text, w) if j >= a]

    def small_why(self, sid: str) -> str:
        """Why a scene is seen wide with its people small, in words the screenplay can act on."""
        run = self.scene_runs.get(sid) or []
        if not run:
            return ""
        p = run[0]
        if p.figure or self._group(p.who):
            return f"line {p.n} shows {p.figure or p.who} as one drawing of several people, seen wide"
        if any(q.bubble or q.thing for q in run):
            return f"line {p.n} shows {p.who} beside a bubble or a thing, seen wide"
        if any(self._whole(q) for q in run):
            return f"line {p.n} shows the {p.by} whole with {p.who}, who stands small beside it"
        if p.other:
            return f"line {p.n} shows {p.who} and {p.other} apart in one frame"
        return ""

    def _scene(self, run: list[Pic], prev_where: str | None, tags: dict) -> dict:
        first = run[0]
        sid, size = self._size(run)
        self.scene_runs[sid] = run
        two = bool(first.other) and not first.figure
        if not two and not first.figure and first.who in self.people_k():
            self.pair_k.setdefault(sid, {first.who: self.people_k()[first.who]})
        xs = self._xs(run, size, sid)
        people = {}
        for key, x in xs.items():
            pose = first.opose if two and key == first.other else first.pose
            k = (self.pair_k.get(sid) or {}).get(key, 1.0) if not first.figure else 1.0
            people[key] = {"at": round(x, 3), "pose": pose,
                           "size": round(max(SIZE_MIN, size * k * self.grow.get(sid, 1.0) * self.back.get(sid, 1.0)),
                                         3),
                           "tag": False,
                           **({"mirror": True} if (two and x > 0.5) or sid in self.turned else {})}
        scene = {"id": sid, "start": first.anchor, "set": first.where, "people": people, "beats": [],
                 "shots": [], "words": [], "marks": [], "things": [], "sounds": []}
        if two:
            scene["touch"] = [[first.who, first.other]]
        # someone who walks in comes from the near side; someone who walks off leaves by it
        for key, text in ((first.who, first.does), (first.other, first.odoes)):
            # a group has no step drawings: it is there when the picture opens
            if key in people and text and WALK_IN.search(text) and not first.figure and (first.n, first.k) != (1, 1) \
                    and not self._group(key):
                side = "off_left" if people[key]["at"] <= 0.5 else "off_right"
                people[key]["enter"] = {"by": "walk", "from": side}
        for p in run:
            for key, text in ((p.who, p.does), (p.other, p.odoes)):
                if key in people and text and WALK_OFF.search(text) and not p.figure and p is run[-1] \
                        and not self._group(key):
                    side = "off_right" if people[key]["at"] >= 0.5 else "off_left"
                    people[key]["exit"] = {"by": "walk", "on": _anchor(p, min(0.5, (p.t1 - p.t0) / 3)), "to": side}
        if any(p.by for p in run) and not any(self._whole(p) for p in run):
            for key in people:
                people[key]["crop"] = True      # the thing drawn with them may run off the top of a closer shot
        heads = list(xs)
        shown: set[str] = set()
        mine = [(pic, word, cid) for cid, (pic, word) in tags.items()
                if pic in run and cid in people and cid not in self.untagged]
        tagged = {id(pic): cid for pic, _, cid in mine}
        shot_t: list[float] = []
        for i, p in enumerate(run):
            if i:
                before = self._poses_of(run[i - 1])
                for key, pose in self._poses_of(p).items():
                    if pose != before[key]:
                        scene["beats"].append({"who": key, "pose": pose, "on": p.anchor})
            if p.t1 - p.t0 > 2.0 and not any(k in people and "exit" in people[k] for k in p.people):
                # a longer picture gets a nod halfway, so something lands every two seconds
                scene["beats"].append({"who": p.figure or p.who, "nod": _anchor(p, (p.t1 - p.t0) / 2)})
            kind = self._shot_kind(p, sid, i == 0 and first.where not in self.places, tagged)
            if kind == "wide":
                scene["shots"].append({"shot": "wide", "on": p.anchor})
            else:
                scene["shots"].append({"shot": kind, "of": heads if len(heads) > 1 else heads[0], "on": p.anchor})
            shot_t.append(p.t0)
            snd: list[dict] = []
            if p.mark:
                mark = self.swap.get(id(p), p.mark)
                # whoever the narration's cue belongs to (a resolve the one who acts, a start the one acted on)
                of = p.figure or self.feels(p, mark, self._said_to_cue(p))
                # someone walking in gets their mark once they are there
                late = 0.7 if of in people and "enter" in people[of] and p is first else 0.0
                scene["marks"].append({"mark": mark, "of": of, "on": _anchor(p, late), "until": _end(p)})
                if mark in SFX:
                    snd.append({"sound": SFX[mark], "on": p.anchor})
            if p.card:
                scene["words"].append({"kind": "card", "text": p.card, "on": p.anchor, "until": _end(p)})
                snd.append({"sound": SFX["card"], "on": p.anchor})
            if p.auto and sid not in self.no_auto:
                kind, what, late = p.auto[:3]
                on = _anchor(p, late)
                if kind == "card":
                    scene["words"].append({"kind": "card", "text": what, "on": on, "until": _end(p)})
                    snd.append({"sound": SFX["card"], "on": on})
                elif p.who in people:
                    of = p.auto[3] if len(p.auto) > 3 and p.auto[3] in people else p.who
                    scene["marks"].append({"mark": what, "of": of, "on": on, "until": _end(p)})
                    if what in SFX:
                        snd.append({"sound": SFX[what], "on": on})
            things = [t for t in (p.thing, self._bubble(p) if p.bubble else None) if t]
            for tid in [t for t in shown if t not in things]:
                scene["things"].append({"prop": tid, "do": "leave", "on": p.anchor, "by": "shrink"})
                shown.discard(tid)
            for tid in things:
                if tid in shown:
                    continue
                shown.add(tid)
                bubble = tid.startswith("bubble_")
                lvl = "head" if bubble else self._level(tid)     # a bubble's trail points at the thinker's head
                at = self._thing_at(tid, xs.get(first.who, 0.3), -1 if sid in self.turned else 1)
                scene["things"].append({"prop": tid, "do": "appear" if bubble or lvl == "wall" else "drop",
                                        "at": round(at, 3), "level": lvl,
                                        "on": p.anchor, **({"by": "pop"} if bubble else {})})
                snd.append({"sound": SFX["thing"], "on": p.anchor})
            if p.stamp and things:
                scene["words"].append({"kind": "stamp", "text": p.stamp, "of": things[-1],
                                       "on": _anchor(p, min(0.6, (p.t1 - p.t0) / 3)), "until": _end(p)})
                snd.insert(0, {"sound": "sfx_thump", "on": _anchor(p, min(0.6, (p.t1 - p.t0) / 3))})
            # one sound a picture: two at once overlap on the sound track
            scene["sounds"] += snd[:1]
        for pic, word, cid in mine:
            c = self.sc.cast[cid]
            scene["words"].append({"kind": "tag", "text": c.name, "sub": c.role, "of": cid,
                                   "on": word or _anchor(pic, 0.15)})
            self._hold(scene["shots"], shot_t, run, self.tag_time(pic, word), self.tag_need(cid))
        tags_up = [(self.tag_time(pic, word), self.tag_need(cid)) for pic, word, cid in mine]
        for tc in self.cut_in.get(sid, []):
            p = next((q for q in run if q.t0 <= tc < q.t1), None)
            if p is not None and p.by:
                # the thing stays whole until the line has named it; named too late to cut after: no cut at all
                tc = max([tc, *(s + 0.2 for s in self._named_at(p))])
            # never right before the next picture's own cut, nor while a name tag is read
            if p is None or tc > p.t1 - 0.8 or any(a - 0.05 <= tc < a + need for a, need in tags_up):
                continue
            scene["shots"].append({"shot": "mid", "of": heads if len(heads) > 1 else heads[0],
                                   "on": _anchor(p, tc - p.t0)})
        self.places.add(first.where)
        for key in ("beats", "words", "marks", "things", "sounds"):
            if not scene[key]:
                scene.pop(key)
        return scene

    def _shot_kind(self, p: Pic, sid: str, new_place: bool, tagged: dict) -> str:
        """Wide where the picture needs it (several people in one drawing, a bubble or a thing beside the person, a
        tall thing shown whole) and on the first picture of a place; close on a reaction (a mark, the first picture
        of a line that turns) with the hands empty; mid on everything else, so people fill the frame as in a good
        film."""
        if (sid in self.broad and (p.figure or self._group(p.who))) or p.bubble or p.thing or self._whole(p):
            return "wide"
        if new_place and sid not in self.closer and id(p) not in tagged:
            return "wide"
        ln = next((x for x in self.d.lines if x.n == p.n), None)
        turn = p.k == 1 and ln is not None and (ln.link == "but" or ln.part == "turn")
        if (p.mark or turn) and not p.holds and not p.other and id(p) not in tagged:
            return "close"
        return "mid"

    @staticmethod
    def _hold(shots: list[dict], times: list[float], run: list[Pic], t: float, need: float) -> None:
        """A name tag ends at the next cut: a cut that would come before it was read moves to just after (onto the
        same picture), or is left out when no room is left before the next one."""
        end = run[-1].t1
        for j in range(len(shots)):
            if not t + 1e-6 < times[j] < t + need:
                continue
            go = t + need
            nxt = next((u for u in times[j + 1:] if u > times[j] + 1e-6), end)
            pic = next((q for q in run if q.t0 <= times[j] + 1e-6 < q.t1), None)
            if pic is not None and go < min(nxt, end) - 0.5 and go - pic.t0 <= S.MAX_OFFSET_S:
                shots[j]["on"], times[j] = _anchor(pic, go - pic.t0 + 0.02), go
            else:
                times[j] = -1.0                 # left out
        keep = [k for k in range(len(shots)) if times[k] >= 0]
        shots[:] = [shots[k] for k in keep]
        times[:] = [times[k] for k in keep]

    @staticmethod
    def _poses_of(p: Pic) -> dict[str, str]:
        if p.figure:
            return {p.figure: p.pose}
        return {p.who: p.pose, **({p.other: p.opose} if p.other else {})}


def _noun(what: str) -> str:
    """"a slim Italian workman with a moustache" -> "slim Italian workman"."""
    what = re.split(r"\b(?:with|in|wearing|who)\b", what)[0].strip()
    return re.sub(r"^(?:a|an|the)\s+", "", what, flags=re.I) or "other person"


def _figure(bld, cid: str, pose: str, flip: bool, size: float) -> dict:
    """A person's outline in a pose at x 0; a person the measuring build lacks stands as a standing figure."""
    try:
        return bld.figure(cid, pose, 0.0, flip, size)
    except KeyError:
        h = bld.fig_h * size
        return {"rows": [(bld.floor - h, bld.floor, -0.25 * h, 0.25 * h)], "left": -0.25 * h, "right": 0.25 * h,
                "w": 0.5 * h, "h": h,
                "headbox": (-0.1 * h, bld.floor - h, 0.1 * h, bld.floor - 0.8 * h)}


def stage(d) -> None:
    """Stage the pictures as story.json and compile it, shrinking a scene whose people do not fit; what still fails
    is said as a director note."""
    d._measure()
    st = Stager(d)
    story, rep = None, None
    small: list[dict] = []
    for _ in range(6):
        story = st.run()
        bld = S.Build(d.root, story)
        rep = bld.run()
        rep.two_steps = picture_mode(d.root)
        changed = False
        small = bld.small_people() if not rep.errors else []
        for s in small:
            for sid in s["scenes"]:
                # a long stretch of people standing small: no wide shot only to show the place, and a tall thing
                # shown whole only where a line names it or the film is about it
                intro = [id(p) for p in st.scene_runs.get(sid, []) if p.by and id(p) not in st.no_intro]
                if sid not in st.closer or intro:
                    st.closer.add(sid)
                    st.no_intro.update(intro)
                    changed = True
        if not rep.errors and st.cuts_in(bld):
            changed = True
        for w in rep.warnings:
            off = re.search(r"scene (l\d+[a-j]?): the \w+ mark of \w+ at ([\d.]+) s lies off screen", w)
            pic = next((q for q in st.scene_runs.get(off.group(1), []) if q.auto and q.auto[0] == "mark"
                        and id(q) not in st.unseen and q.t0 - 0.05 <= float(off.group(2)) < q.t1 + 0.05), None) \
                if off else None
            if pic is not None:
                st.unseen.add(id(pic))          # a mark nobody sees gives its place in the rate to another picture
                changed = True
            m = re.search(r"scene (l\d+[a-j]?): \w+'s head sits under the platform's UI", w)
            if m and st.shrink.get(m.group(1), 1.0) > 0.8:
                st.shrink[m.group(1)] = st.shrink.get(m.group(1), 1.0) * 0.92      # a tall drawing: a little smaller
                changed = True
            m = re.search(SUBJECT_FIT, w)
            if m and st.fit.get(m.group(1), 1.0) > FIT_MIN + 1e-3:
                # just small enough, never under FIT_MIN of the place's size
                st.fit[m.group(1)] = max(FIT_MIN, st.fit.get(m.group(1), 1.0) * float(m.group(2)) * 0.99)
                changed = True
        for e in rep.errors:
            m = re.search(r"scene (l\d+[a-j]?)\b", e)
            if m and m.group(1) not in st.no_auto and any(q.auto for q in st.scene_runs.get(m.group(1), [])) \
                    and re.search(r"\b(?:card|mark|words?|cover)\b", e):
                st.no_auto.add(m.group(1))         # a mark or card the tool added found no room: it goes
                changed = True
                continue
            tag = re.search(r"the tag of (\w+) has no room", e)
            at = next((sc["id"] for sc in story["scenes"] if tag and len(sc.get("people") or {}) == 1
                       and any(w.get("kind") == "tag" and w.get("of") == tag.group(1) for w in sc.get("words") or [])),
                      None)
            if tag and at and at not in st.roomy:
                st.roomy.add(at)                    # one person alone steps aside: room for the tag by the head
                changed = True
            elif tag and tag.group(1) not in st.untagged:
                st.untagged.add(tag.group(1))       # the narration names them; a tag with no room is left out
                who = tag.group(1)
                pic = st._tags_said().get(who, (None, ""))[0]
                at = f" in line {pic.n}" if pic is not None else ""
                d.out.notes.append(f"{who} gets no name tag: no room beside the head where the name is said{at}. "
                                   f"Give that line a picture of {who} alone (no group, no second person, nothing "
                                   "beside them) on the name: the tag stands beside the head there.")
                changed = True
            elif m and "overlap" in e and st.wider.get(m.group(1), 1.0) < 1.3:
                st.wider[m.group(1)] = st.wider.get(m.group(1), 1.0) * 1.1     # two too close: further apart
                changed = True
            elif m and ("overlap" in e or "edge" in e or "safe area" in e) and st.shrink.get(m.group(1), 1.0) > 0.72:
                st.shrink[m.group(1)] = st.shrink.get(m.group(1), 1.0) * 0.9
                changed = True
        if not changed:
            break
    for cid, pic in st.short_tags.items():
        d.out.notes.append(f"{cid} gets no name tag: line {pic.n} names them too near the end of their last scene "
                           f"for a tag to be read ({st.tag_need(cid):.1f} s): say the name earlier in line {pic.n}, or "
                           f"show {cid} in a picture of line {pic.n + 1} too.")
    for s in small:
        why = sorted({st.small_why(sid) for sid in s["scenes"]} - {""})
        d.out.notes.append(f"people stand under {S.SMALL_SHARE:.0%} of the frame from {s['t0']:.1f} to {s['t1']:.1f} s "
                           f"(scenes {', '.join(s['scenes'])}): {'; '.join(why) or 'every picture there is seen wide'}. "
                           "Give that stretch a picture of one person alone doing the line's act (with a mark when "
                           "they react): the director frames it close.")
    d.out.story = story
    d._count(story)
    if " 0 to draw" not in d.out.drawings:
        d.out.drawings += ('; draw them in two steps: story(p, "plan") lists step 1 (places, model sheets, things and '
                           f"{KEY_MOMENTS} key moments); step 2 waits until you answered for every step 1 picture")
    for e in rep.errors if rep else []:
        d.out.notes.append(d._for_model(e).replace("its does, show or say", "its pictures"))
    if not d.out.errors:            # a refused plan keeps the drawing steps of the last one
        first_batch(d.root, story, d.pics)


# ------------------------------------------------------------------ drawing in two steps
def _read(root: Path, rel: Path) -> dict:
    try:
        data = json.loads((Path(root) / rel).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _write(root: Path, rel: Path, data: dict) -> None:
    D.write_json(Path(root) / rel, data)


def _hard(p: Pic) -> int:
    """How likely a moment is to come out wrong: two people in one drawing, a thing drawn with the person, other
    clothes, arms over the head, the opening picture, a thing in the hands."""
    return (4 * bool(p.figure) + 3 * bool(p.by or p.wears or p.owears) + 2 * bool(ARMS_UP.search(p.does))
            + 2 * (p.n == 1 and p.k == 1) + bool(p.holds or p.oholds))


def first_batch(root: Path, story: dict, pics: list[Pic]) -> list[str]:
    """The drawings that come first: every place, model sheet and thing's picture, and three key moments (one per
    person, things in hands first). Saved so draw holds back the rest until these were looked at."""
    cast = story.get("cast") or {}
    props = story.get("props") or {}
    old = _read(root, DRAW_STATE)
    skipped = set(old.get("skipped") or [])
    ids = [s.get("plate") or f"{sid}_plate" for sid, s in (story.get("sets") or {}).items()]
    ids += [f"{cid}_sheet" for cid, c in cast.items() if not c.get("pair")]
    ids += [p.get("asset") or tid for tid, p in props.items() if not p.get("bubble") and tid in drawn_props(story)]
    poses = {f"{cid}_{p}" for cid, c in cast.items() for p in c.get("poses") or []}
    # the key moments are picked once: directing again keeps them, so a finished step 1 is not reopened
    moments = [m for m in old.get("moments") or [] if m in poses and m not in skipped]
    if not moments and not old.get("done"):
        moments, seen = [], set()
        for p in sorted(pics, key=lambda p: (-_hard(p), p.n, p.k)):
            cid = p.figure or p.who
            aid = f"{cid}_{p.pose}"
            if cid in seen or not p.pose or aid in skipped:
                continue
            seen.add(cid)
            moments.append(aid)
            if len(moments) == KEY_MOMENTS:
                break
    ids = [a for a in dict.fromkeys(ids + moments) if a not in skipped]
    rest = sorted(poses) + [p.get("asset") or tid for tid, p in props.items() if p.get("bubble")]
    rest = [a for a in dict.fromkeys(rest + sorted(skipped)) if a not in ids]
    answers = {k: v for k, v in (old.get("answers") or {}).items() if k in ids}
    _write(root, DRAW_STATE, {"first": ids, "rest": rest, "answers": answers, "moments": moments,
                              "skipped": sorted(skipped), "done": bool(old.get("done"))})
    return ids


def drawn_props(story: dict) -> set[str]:
    """Things with a picture of their own: held, set down in a scene, or drawn beside a person in two poses or more
    (one drawn into a single pose needs none)."""
    cast = (story.get("cast") or {}).values()
    held = {t for c in cast for t in (c.get("holds") or {}).values()}
    floor = {it.get("prop") for sc in story.get("scenes") or [] for it in sc.get("things") or []}
    uses = [t for c in cast for t in (c.get("beside") or {}).values()]
    return {t for t in story.get("props") or {} if t in held or t in floor or uses.count(t) != 1}


def _mtime(root: Path, aid: str) -> float | None:
    entry = (D.read_raw(Path(root)).get("assets") or {}).get(aid)
    if not isinstance(entry, dict):
        return None
    try:
        return (Path(root) / str(entry.get("path") or "")).stat().st_mtime
    except OSError:
        return None


OK_HEAD = re.compile(r"^(okay|ok|good|fine|nothing|none|no problem|keep|好的|好|没问题|没毛病|可以|保留)"
                     r"(?:\s*[:：,，;；\-–—]\s*|\s+|$)(.*)$", re.I)
# only a contrast right after the "ok" turns it into a problem: words inside the description never do
BUT_HEAD = re.compile(r"^(?:but|however|though|except|但是|但|可是|不过|只是|除了)", re.I)
KEEP = re.compile(r"^(?:keep|保留)\b", re.I)
SKIP_HEAD = re.compile(r"^(?:skip|跳过)\s*[:：,，]?\s*(.*)$", re.I)
SAID_MIN = 3                    # words (or four characters) of what the picture shows, with an "ok"
# a change that names a size, a position or a body part is concrete even without the plan's own words
CONCRETE = re.compile(r"\b(?:bigger|smaller|larger|closer|nearer|further|farther|wider|tighter|left|right|higher|"
                      r"lower|centre|center|middle|front|behind|above|below|size|turns?|faces?|facing|hands?|arms?|"
                      r"head|eyes|face|holds?|holding|sits?|stands?|kneels?|points?|view|shot|frame|background|"
                      r"foreground)\b|大|小|近|远|左|右|前|后|手|脸",
                      re.I)
PLAIN_WORDS = {"the", "and", "with", "her", "his", "its", "make", "more", "better", "clearer", "bit", "this", "that"}


def _said(text) -> tuple[bool, str]:
    """(fine, what the picture shows) of an answer: "ok: a man in a cap holds a gold-framed painting". The head
    decides: ok, nothing, keep (a sheet left as it is, with why) are fine; anything else names a problem."""
    t = " ".join(str(text or "").split())
    m = OK_HEAD.match(t)
    if m and not BUT_HEAD.match(m.group(2)):
        return True, m.group(2).strip()
    return False, t


def is_ok(text) -> bool:
    return _said(text)[0]


def _enough(desc: str) -> bool:
    return len(re.findall(r"[A-Za-z]+", desc)) >= SAID_MIN or len(re.findall(r"[㐀-鿿]", desc)) >= 4


def pending(root: Path) -> list[str]:
    """First-step drawings not drawn yet, or not answered "ok" since they were last drawn."""
    state = _read(root, DRAW_STATE)
    out = []
    for aid in state.get("first") or []:
        m = _mtime(root, aid)
        got = (state.get("answers") or {}).get(aid)
        if m is None or not got or got[1] < m - 1e-6 or not is_ok(got[0]):
            out.append(aid)
    return out


TWIN = re.compile(r"_(?:shut|half|blink|blink_open)$")


def gate(root: Path, ids: list[str]) -> str | None:
    """Why these drawings must wait (a refusal), or None: until every step 1 picture was drawn and answered, only
    step 1 pictures (and their twins) are drawn, whatever id the call gives."""
    first = _read(root, DRAW_STATE).get("first") or []
    if not first:
        return None
    from .refine import screenplay_wait
    wait = screenplay_wait(root)
    if wait:
        return wait
    if _read(root, DRAW_STATE).get("done"):
        return None             # a step 1 picture drawn again later (a fix) does not hold step 2 back
    later =[a for a in ids if a not in first and TWIN.sub("", a) not in first]
    if not later:
        return None
    wait = pending(root)
    if not wait:
        return None
    names = ", ".join(later[:4]) + (" ..." if len(later) > 4 else "")
    undrawn = [a for a in wait if _mtime(root, a) is None]
    if undrawn:
        return (f"{names} is not step 1 of the drawing; step 1 comes first ({', '.join(undrawn[:6])} not drawn yet): "
                'run the step 1 calls of story(p, "plan"), look at the sheet, then answer per picture with '
                f'story(p, "looked", answers={{...}}); {SIMPLER}.')
    return (f'{names} is not step 1 of the drawing: first answer for every step 1 picture with story(p, "looked", '
            f'answers={{"{wait[0]}": "ok: <what you see in it>", ...}}) for {", ".join(wait[:8])}: "ok: " and what '
            f"the picture shows, or what is wrong in one sentence (that one is drawn again); {SIMPLER}.")


SIMPLER = ('if a step 1 picture will not come out right, make it simpler in the screenplay (one person instead of '
           '"with" and "touch", no "by" or "wears") and direct again, or answer it "skip: <why>" and it is drawn with '
           'step 2')


def looked(root: Path, answers: dict, prompts: dict[str, dict] | None = None) -> tuple[str, bool]:
    """Record the answers for step 1; a picture answered with a problem gets its draw call back, with the fix. An
    "ok" says what the picture shows, in words of its own for each picture; "skip: why" moves one to step 2."""
    state = _read(root, DRAW_STATE)
    first = state.get("first") or []
    if not first:
        return 'no drawing steps here: direct a screenplay with pictures first (story(p, "direct")).', False
    problems, redraw, rows = [], [], []
    got = dict(state.get("answers") or {})
    skipped = list(state.get("skipped") or [])
    descs: dict[str, list[str]] = {}
    for aid, text in answers.items():
        fine, desc = _said(text)
        if fine and desc:
            descs.setdefault(desc.lower(), []).append(aid)
    same = {a for ids in descs.values() if len(ids) > 1 for a in ids}
    for aid, text in answers.items():
        if aid not in first:
            problems.append(f'{aid} is not a step 1 picture (step 1: {", ".join(first)}).')
            continue
        text = " ".join(str(text or "").split())
        skip = SKIP_HEAD.match(text)
        if skip:
            # a picture that keeps coming out wrong waits for step 2 instead of holding every other drawing back
            if len(skip.group(1)) < 4:
                problems.append(f'{aid}: say why after "skip:" ("skip: the two people keep coming out merged").')
                continue
            first = [a for a in first if a != aid]
            skipped.append(aid)
            got.pop(aid, None)
            rows.append(f"{aid} is drawn with step 2.")
            continue
        m = _mtime(root, aid)
        if m is None:
            problems.append(f'{aid} is not drawn yet: draw it first, then answer (or answer "skip: <why>" when it '
                            "cannot be drawn).")
            continue
        fine, desc = _said(text)
        if not text:
            problems.append(f'{aid}: answer "ok: <what it shows>", or what is wrong in one sentence.')
            continue
        if fine and not _enough(desc):
            problems.append(f'{aid}: say what you see after "ok" ("ok: a man in a flat cap hugging a gold-framed '
                            'painting"), so the answer shows the picture was looked at.')
            continue
        if fine and aid in same:
            problems.append(f"{aid}: the same words as another picture; say what this picture shows.")
            continue
        got[aid] = [text, m]
        if not fine:
            if prompts is None or aid in prompts:
                redraw.append({"id": aid, "fix": text.rstrip(".")})
            else:
                rows.append(f"{aid}: draw it again with the fix in the prompt.")
    state.update(first=first, answers=got, skipped=list(dict.fromkeys(skipped)))
    state["rest"] = [a for a in dict.fromkeys((state.get("rest") or []) + skipped) if a not in first]
    _write(root, DRAW_STATE, state)
    for k in range(0, len(redraw), 8):
        rows.append(f"draw again: draw_many(p, {json.dumps(redraw[k:k + 8], ensure_ascii=False)})")
    if redraw:
        rows.append(f"then look at the new sheet and answer for those pictures again; {SIMPLER}.")
    left = pending(root)
    if not left:
        state["done"] = True
        _write(root, DRAW_STATE, state)
        rows.append('step 1 is done: story(p, "plan") now lists step 2, the rest of the drawings.')
    elif not redraw:
        rows.append(f"still to answer: {', '.join(left)}.")
    return "\n".join(problems + rows), not problems


def _calls(rows: list[dict]) -> list[str]:
    """draw_many calls by id: draw_many fills each prompt from the plan, so no long prompt is copied by hand."""
    ids = [{"id": r["id"]} for r in rows]
    return [f"draw_many(p, {json.dumps(ids[k:k + 8], ensure_ascii=False)})" for k in range(0, len(ids), 8)]


def fill(pictures: list, prompts: dict[str, dict]) -> list:
    """draw_many items given by id get the plan's row for that id; "fix" adds what was wrong with the last drawing."""
    out = []
    for item in pictures:
        if not isinstance(item, dict) or str(item.get("prompt") or "").strip() \
                or str(item.get("id") or "") not in prompts:
            out.append(item)
            continue
        row = prompts[str(item["id"])]
        fix = str(item.get("fix") or "").strip().rstrip(".")
        merged = {**row, **{k: v for k, v in item.items() if k != "fix" and v not in (None, "")}}
        if fix:
            merged["prompt"] = f"{row['prompt']} The last drawing of it was wrong; do not repeat this: {fix}."
        out.append(merged)
    return out


def plan_steps(root: Path, rep) -> list[str] | None:
    """The plan's drawing calls in two steps, or None when the story was not directed from pictures."""
    first = _read(root, DRAW_STATE).get("first")
    if not first:
        return None
    missing = set(rep.missing) | set(getattr(rep, "stale", ()))
    step1 = [r for r in rep.draw_rows if r["id"] in first and r["id"] in missing]
    step2 = [r for r in rep.draw_rows if r["id"] not in first and r["id"] in missing]
    others = [c for c in rep.todraw if c.startswith("sound(")]
    takes = [c for c in rep.todraw if c.startswith("take(")]
    out = []
    if step1 or takes:
        out.append(f"Step 1 of 2: places, model sheets, things and {KEY_MOMENTS} key moments ({len(step1)} drawings; "
                   "give the ids as written, draw_many fills each prompt from the plan):")
        out += takes
        out += _calls(step1)
    # once step 1 was answered, a later drawing never waits on it again (the gate lets it through too)
    wait = [] if _read(root, DRAW_STATE).get("done") else pending(root)
    if wait:
        out.append('After step 1: look at every picture on the sheet and answer for each with story(p, "looked", '
                   f'answers={{"{wait[0]}": "ok: <what it shows>", ...}}): "ok: " and what you see, or what is wrong '
                   f"in one sentence (it is drawn again with that fix). Step 2 ({len(step2)} drawings) is refused "
                   f"until then; {SIMPLER}.")
    elif step2:
        out.append(f"Step 2 of 2: the other {len(step2)} drawings:")
        out += _calls(step2)
    if step1 or step2:
        out.append('After drawing, direct again (story(p, "direct")) so the film is staged with the drawings.')
    return out + others


# ------------------------------------------------------------------ fix from pictures
def picture_mode(root: Path) -> bool:
    return bool(_read(root, DRAW_STATE).get("first"))


def fingerprint(root: Path) -> str:
    """What a fix changes: the screenplay, story.json, the voice or any asset (a drawing, a sound)."""
    root = Path(root)
    h = hashlib.sha1()
    for name in ("screenplay.json", S.STORY_FILE, "project.json"):      # project.json: the compiled film
        try:
            h.update((root / name).read_bytes())
        except OSError:
            pass
    # the same inputs delivery compares with the film, so "done" never refuses a render delivery asks for
    for sub in ("voice", "assets"):
        for f in sorted((root / sub).rglob("*")) if (root / sub).is_dir() else []:
            try:
                st = f.stat()
            except OSError:
                continue
            if f.is_file():
                h.update(f"{f.relative_to(root).as_posix()}:{st.st_size}:{st.st_mtime_ns}".encode())
    return h.hexdigest()


def _film_outdated(root: Path) -> bool:
    """Whether delivery would call the film older than its inputs (voice, assets, components, project.json)."""
    from .runner import changed_since
    film = Path(root) / "out" / "film.mp4"
    try:
        return film.is_file() and changed_since(Path(root), film.stat().st_mtime) is not None
    except Exception:  # noqa: BLE001 - no verdict, no refusal
        return True


ROW_KEYS = ("who", "does", "holds", "other", "odoes", "oholds", "where", "by", "wears", "owears", "mark", "card",
            "bubble", "thing", "stamp", "touch")


def _pictures(root: Path) -> list[Pic]:
    """The screenplay's pictures with their times, as the director reads them (none when it cannot)."""
    from . import direct as R
    data, _ = R.read(root)
    if data is None:
        return []
    try:
        d = R.Director(root, data)
        d.run(stage=False)
        d.catalogue = set(S._catalogue()["pose"])
        Stager(d).assign()
        return list(getattr(d, "pics", []) or [])
    except Exception:  # noqa: BLE001 - no pictures, no per-sheet record
        return []


def _spans(root: Path, n: int) -> list[tuple[float, float]]:
    """The film seconds each of n review sheets shows, as review lays its frames out."""
    from . import media
    from .render import WATCH_EVERY_S, WATCH_MAX_FRAMES
    from .workspace import project_paths
    length = media.duration(project_paths(Path(root)).film) or 0.0
    every = max(WATCH_EVERY_S, length / WATCH_MAX_FRAMES, 0.2)
    frames = len(list((Path(root) / "build" / "review").glob("watch_*.png"))) or max(1, int(length / every))
    per = -(-frames // max(1, n))
    return [(k * per * every, min(length, (k + 1) * per * every)) for k in range(n)]


def _every(root: Path) -> float:
    """The seconds between two review frames, as review takes them."""
    from . import media
    from .render import WATCH_EVERY_S, WATCH_MAX_FRAMES
    from .workspace import project_paths
    length = media.duration(project_paths(Path(root)).film) or 0.0
    return max(WATCH_EVERY_S, length / WATCH_MAX_FRAMES, 0.2)


def _sheet_sigs(root: Path, spans: list[tuple[float, float]], pics: list[Pic]) -> list[dict]:
    """Per sheet: the words of the picture rows on it and the drawings and places it shows (with their file times),
    so a fix is known by what changed on the sheet it fixes."""
    story = _read(root, Path(S.STORY_FILE))
    assets = D.read_raw(Path(root)).get("assets") or {}
    compiled = (S.compiled_of(Path(root)) or {}).get("scenes") or []
    out = []
    for a, b in spans:
        mine = [p for p in pics if p.t0 < b and (p.t1 or p.t0 + 2) > a]
        rows = sorted(" ".join(sorted(set(re.findall(r"[a-z0-9]+|[㐀-鿿]", json.dumps(
            [getattr(p, k) for k in ROW_KEYS], ensure_ascii=False).lower())))) for p in mine)
        ids = set()
        cast = story.get("cast") or {}
        for p in mine:
            for key, pose in ((p.figure or p.who, p.pose), (p.other, p.opose)):
                if key and pose:
                    ids.add(f"{key}_{pose}")
            sets = story.get("sets") or {}
            ids.add((sets.get(p.where) or {}).get("plate") or f"{p.where}_plate")
            for tid in (p.holds, p.oholds, p.thing, p.by, Stager._bubble(p) if p.bubble else None):
                if tid:
                    ids.add(((story.get("props") or {}).get(tid) or {}).get("asset") or tid)
        files = {}
        for aid in sorted(ids):
            entry = assets.get(aid)
            if isinstance(entry, dict):
                try:
                    files[aid] = (Path(root) / str(entry.get("path") or "")).stat().st_mtime_ns
                except OSError:
                    pass
        # how the tool stages the sheet's lines (where people stand, rims, walks): a better stage is a fix too
        lines = {p.n for p in mine}
        staged = [sc for sc in compiled if isinstance(sc, dict)
                  and (m := re.fullmatch(r"l(\d+)[a-j]?", str(sc.get("id")))) and int(m.group(1)) in lines]
        stage = hashlib.sha1(json.dumps(staged, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:16]
        out.append({"from_s": round(a, 2), "to_s": round(b, 2), "rows": rows, "files": files, "stage": stage,
                    "long": [f"{p.place} {p.t0:.1f}-{p.t1:.1f} s" for p in mine if p.t1 - p.t0 > 2.4
                             and not cast.get(p.figure or p.who, {}).get("pair")]})
    return out


def render_gate(root: Path) -> str | None:
    """Why a render is refused: the last render's sheets are not answered, or none of the sheets answered with a
    problem changed (a row on it, a drawing or a place it shows, or how the tool stages its lines)."""
    if not picture_mode(root):
        return None
    from .refine import compare_wait
    wait = compare_wait(root)
    if wait:
        return "Not rendered: compare the drawings first.\n" + wait
    last = _read(root, LOOK_STATE)
    if not last.get("sheets"):
        return None
    n = len(last["sheets"])
    if last.get("answers") is None:
        return (f'answer for the {n} review sheets of the last render first: story(p, "seen", answers={{"1": '
                f'"nothing: <what the sheet shows>", "2": "<what is wrong, one sentence>", ...}}) for sheets 1-{n}'
                + (' and name the weakest moments ("weakest")' if last.get("ask_weak") else "") + ".")
    wrong = {k: v for k, v in last["answers"].items() if not is_ok(v)}
    for k, v in (last.get("weak") or {}).items():
        wrong.setdefault(k, v)
    if not wrong:
        if fingerprint(root) == last.get("fingerprint") and not _film_outdated(root):
            return "the last render was looked at and every sheet was fine: the film is done; nothing to render."
        return None
    sigs = last.get("sigs")
    if not sigs:
        if fingerprint(root) == last.get("fingerprint"):
            return ("nothing changed since the last render, so it would come out the same. Fix what you saw: draw the "
                    "drawing again, change the place, or change the picture row and direct again; then render.")
        return None
    now = _sheet_sigs(root, [(s["from_s"], s["to_s"]) for s in sigs], _pictures(root))
    def unchanged(k: int) -> bool:
        was, new = sigs[k - 1], now[k - 1]
        same_rows = (new["rows"], new["files"]) == (was["rows"], was["files"])
        return same_rows and ("stage" not in was or new["stage"] == was["stage"])
    same = [k for k in wrong if 1 <= int(k) <= len(sigs) and unchanged(int(k))]
    if same:
        return ("nothing changed on " + "; ".join(f"sheet {k} ({wrong[k]})" for k in same[:4]) + ": a render is "
                "taken as a fix only when a picture row of that sheet, a drawing or a place it shows, or how its "
                "lines are staged changed. Draw the "
                'drawing again (draw_many(p, [{"id": "<its id>", "fix": "<what was wrong>"}])), or change the picture '
                'row and direct again; or, if it cannot be fixed, answer that sheet again with story(p, "seen") as '
                '"keep: <why it stays as it is>" (a weakest moment kept by its id: "keep: 3.2 <why>").')
    return None


def after_render(root: Path) -> str:
    """Record the render's review sheets; the line that asks for one sentence per sheet."""
    if not picture_mode(root):
        return ""
    sheets = sorted(p.name for p in (Path(root) / "build" / "review").glob("sheet_*.png"))
    if not sheets:
        return ""
    from . import refine as F
    pics = _pictures(root)
    try:
        spans = _spans(root, len(sheets))
        sigs = _sheet_sigs(root, spans, pics)
    except Exception:  # noqa: BLE001 - without spans every fix is judged by the whole project
        spans, sigs = [], []
    try:
        lines, ids = F.line_sheets(root, spans, pics, _every(root))
    except Exception:  # noqa: BLE001 - the review sheets are still there to answer for
        lines, ids = [], {}
    ask_weak = bool(ids) and not F.seen_once_done(root)
    need = F.moments_n(sum(len(v) for v in ids.values()))
    words = {f"{p.n}.{p.k}": F.plan_words(p) for p in pics}
    # the picture a "nothing" answer describes is the tool's pick (the busiest plan of the sheet), not the first one
    say = {k: max(v, key=lambda i: (len(words.get(i, "")), i)) for k, v in ids.items() if v}
    _write(root, LOOK_STATE, {"sheets": sheets, "answers": None, "fingerprint": fingerprint(root), "sigs": sigs,
                              "lines": lines, "ids": ids, "ask_weak": ask_weak, "weak_n": need, "say": say,
                              "words": {i: words.get(i, "") for v in ids.values() for i in v}})
    held = [f"sheet {k}: " + ", ".join(s["long"]) for k, s in enumerate(sigs, 1) if s["long"]]
    if lines:
        weak = (f' and "weakest": {{"<id>": "<what changes: the person, thing, place, size or position>", ...}} for '
                f"the {need} weakest moments of the film, not all from one line (each is changed before the next "
                "render: its drawing, its place or its picture row)") if ask_weak else ""
        return (f"Line sheets, one per review sheet ({', '.join(lines)}): each picture of the plan, named line.picture "
                "(3.2), as the frame from its middle beside its narration line and the plan's words. Per sheet, which "
                'picture does not show what its line and plan say? Answer story(p, "seen", answers={"1": "<id>: <what '
                'is wrong>", "2": "nothing: <the picture the tool names for that sheet> <what it shows>", ...}' + weak
                + f") for sheets 1-{len(sheets)}. A \"nothing\" answer describes this picture of its sheet: "
                + ", ".join(f"sheet {k} {i}" for k, i in say.items()) + ". The next render is taken only "
                "if a row, a drawing or a place of a sheet you named changed; a sheet that cannot be fixed is answered "
                '"keep: <why it stays>". The review sheets below show the film frame by frame.'
                + (" Pictures held longer than 2.4 s, look whether anything moves in them: " + "; ".join(held) + "."
                   if held else ""))
    return (f'Look at every review sheet at full size, then answer for each before rendering again: story(p, "seen", '
            f'answers={{"1": "nothing: <what the sheet shows>", "2": "<what is wrong, one sentence>"}}) for sheets '
            f"1-{len(sheets)}. The next render is taken only if a row, a drawing or a place of a sheet you named "
            'changed; a sheet that cannot be fixed is answered "keep: <why it stays>".' + (" Pictures held longer than 2.4 s, look whether anything moves in them: "
                          + "; ".join(held) + "." if held else ""))


def seen(root: Path, answers: dict) -> tuple[str, bool]:
    """Record one sentence per review sheet of the last render; "nothing" says what the sheet shows."""
    last = _read(root, LOOK_STATE)
    sheets = last.get("sheets") or []
    if not sheets:
        return "no render to answer for yet: render first.", False
    want = [str(k) for k in range(1, len(sheets) + 1)]
    answers = dict(answers)
    weakest = answers.pop("weakest", None)
    # answering one sheet again keeps the other sheets' answers
    norm = dict(last.get("answers") or {})
    given = []
    for k, v in answers.items():
        key = re.sub(r"\D", "", str(k)).lstrip("0") or "0"
        norm[key] = " ".join(str(v or "").split())
        given.append(key)
    miss = [k for k in want if not norm.get(k)]
    if miss:
        return (f'answer for every sheet: sheet(s) {", ".join(miss)} have no answer ("nothing: <what it shows>", or '
                "what is wrong in one sentence)."), False
    thin = [k for k in want if is_ok(norm[k]) and not _enough(_said(norm[k])[1])]
    descs: dict[str, list[str]] = {}
    for k in want:
        fine, desc = _said(norm[k])
        if fine:
            descs.setdefault(desc.lower(), []).append(k)
    twice = sorted({k for ks in descs.values() if len(ks) > 1 for k in ks}, key=int)
    if thin or twice:
        rows = []
        if thin:
            rows.append(f'sheet(s) {", ".join(thin)}: say what the sheet shows after "nothing" ("nothing: the '
                        'policeman searches the floor with a magnifier, then shrugs under the notice").')
        if twice:
            rows.append(f'sheets {", ".join(twice)} have the same words: say what each one shows.')
        return " ".join(rows), False
    from . import refine as F
    ids = last.get("ids") or {}
    probs = []
    for k in want:
        mine = ids.get(k) or []
        if not mine or KEEP.match(norm[k]):
            continue
        named = F.pic_ids(norm[k])
        say = (last.get("say") or {}).get(k)
        if not any(i in mine for i in named):
            probs.append(f'sheet {k}: name a picture of it ({", ".join(mine)}): "<id>: <what is wrong>" or "nothing: '
                         f'{say or "<id>"} <what it shows>".')
        elif say and is_ok(norm[k]) and say not in named:
            probs.append(f'sheet {k}: "nothing" describes the picture the tool picked for that sheet: "nothing: {say} '
                         '<what it shows>".')
    # a weakest moment that cannot be fixed is kept by name, with why, in a later answer
    cleared = []
    for k in given:
        if last.get("ask_weak") or k not in (last.get("weak") or {}) or not KEEP.match(norm.get(k, "")):
            continue
        wids = F.pic_ids(last["weak"][k])
        if wids and not set(wids) & set(F.pic_ids(norm[k])):
            probs.append(f'sheet {k}: a kept weakest moment is named: "keep: {wids[0]} <why it stays as it is>".')
        else:
            cleared.append(k)
    weak = {}
    if last.get("ask_weak"):
        every = [i for v in ids.values() for i in v]
        need = int(last.get("weak_n") or 2)
        words = last.get("words") or {}
        if isinstance(weakest, list):
            weakest = {str(w.get("id") or w.get("at") or ""): w.get("change") or w.get("fix") or ""
                       for w in weakest if isinstance(w, dict)}
        if not isinstance(weakest, dict) or len(weakest) < need:
            probs.append(f'name the {need} weakest moments of the film with "weakest": {{"<id>": "<what changes>", '
                         "...}: the pictures that would most improve the film, each changed before the next render.")
        else:
            got = []
            for pid, change in weakest.items():
                pid, change = (F.pic_ids(pid) or [str(pid)])[0], " ".join(str(change or "").split())
                k = next((s for s, v in ids.items() if pid in v), None)
                if k is None:
                    probs.append(f'"weakest" {pid} is not a picture on the line sheets ({", ".join(every[:30])}).')
                elif KEEP.match(change) and _enough(KEEP.sub("", change)):
                    got.append(pid)             # named and kept with why, as the manual allows: nothing to change
                elif not _enough(change):
                    probs.append(f'"weakest" {pid}: say in a sentence what changes.')
                elif not (CONCRETE.search(change) or set(F._words(change)) & set(F._words(words.get(pid, ""))) - PLAIN_WORDS):
                    probs.append(f'"weakest" {pid}: say what changes in the picture: the person, the thing, the place, '
                                 'a size or a position ("he holds the key up to his face, closer").')
                else:
                    got.append(pid)
                    weak[k] = (weak[k] + "; " if k in weak else "") + f"weakest {pid}: {change}"
            lines_named = {i.split(".")[0] for i in got}
            if len(got) >= 2 and len(lines_named) == 1 and len({i.split(".")[0] for i in every}) > 1:
                probs.append(f'"weakest": all {len(got)} moments are pictures of line {lines_named.pop()}; name the '
                             "weakest moments of the whole film.")
    if probs:
        return " ".join(probs), False
    for k in cleared:
        last["weak"].pop(k, None)
    last["answers"] = {k: norm[k] for k in want}
    if last.get("ask_weak"):
        last["weak"], last["ask_weak"] = weak, False
        F.seen_mark(root, weak)
    _write(root, LOOK_STATE, last)
    wrong = [f"sheet {k}: {norm[k]}" for k in want if not is_ok(norm[k])]
    wrong += [f"sheet {k}: {v}" for k, v in (last.get("weak") or {}).items()]
    if not wrong:
        return "every sheet is fine: the film is done.", True
    return ('noted. Fix each from its picture: a drawing (draw_many(p, [{"id": "<its id>", "fix": "<what was '
            'wrong>"}])), a place, or a picture row (then story(p, "direct")); then render again. A sheet that cannot '
            'be fixed: answer it again as "keep: <why it stays>". ' + "; ".join(wrong)), True

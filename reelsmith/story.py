"""story.json: a drawn story film written as data. The agent names who stands where, which pose they take on which
word, what objects do, when the picture cuts; this module checks every rule at once, says what to write instead, and
compiles the story into the project's tracks (story, story_extra, story_title, story_sfx, story_music,
story_captions), played by the StoryFilm component.

Every time in a story is an anchor on the narration ("4", "4.end", "4:word", "4:word#2", each +/- seconds). The
compiled props carry Times as "line:N+s" strings under `at` / `*_at` keys, so resolve turns them into frames.
"""
from __future__ import annotations

import copy
import hashlib
import json
import math
import random
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal, Optional, Union

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from . import document as D
from .issues import Issue
from .profiles import REFERENCE_SIDE
from .timeexpr import TAIL_S
from .workspace import profile_for, rules_for

STORY_FILE = "story.json"
PREFIX = "story"
COMPONENT = "StoryFilm"
FILM_CLIP = "story_film"
MAX_ROWS = 30
MAX_OFFSET_S = 3.0
EVERY_S = (0.02, 10.0)
SCENE_MIN_S = 0.8
EARLY_S = 0.25                  # an anchor this much before its scene starts is moved onto the start
NOD_HOLD_S = 1.2
WORD_POP_MAX = 1.04             # StoryFilm's words never pop wider than this
LIMITS = {"hold_max_s": 3.0, "pose_reuse_max": 4, "cut_every_lines": 2, "quiet_max_s": 2.0}
OFF = {"off_left": -0.18, "off_right": 1.18}
HALO_EDGE, HALO_BUSY = 48, 0.02  # a plate edge this strong, on this share of the band round a head, merges with it
HALO_FILL = 48                  # so does a colour this far off the plate's paper
HALO_NEAR, HALO_R = 0.4, 1.3    # the band measured round the head and hat outline, and the halo, in head radii
HALO_FAR = 2.4                  # a halo reaches at most this far, in head radii, to a hat held above the head
HALO_SECTORS = 36               # the rim is drawn or left out per sector of the head's band
HALO_INK = 100                  # a plate pixel with every channel under this, or grey and this far under the paper, is a line
HALO_INSIDE = 0.25              # placing a head: drawn things behind the head and hat count at this share
HALO_RIM = 0.004                # drawn.tsx HALO_RIM: each of the rim's two passes, of the drawing's height
SWAY_DEG = 0.6                  # drawn.tsx idle sway: the head moves this far round the feet while it holds
ENTER_MIN_S, ENTER_LONG_S = 0.6, 0.9  # someone who walks in alone walks at least this long (a picture of 2 s or more)
LEVEL_NAMES = ("floor", "waist", "head", "wall", "table", *(f"shelf{n}" for n in range(1, 7)), "hand")
FRONT_LEVELS = ("waist", "head", "hand")   # things at these levels are drawn in front of people
TAG_MIN_S = 1.5                 # a name and a role need this long on screen to be read
WORD_MIN = {"card": 56, "stamp": 64, "tag": 46, "sub": 30, "note": 34, "label": 36}   # px at a 1080 short side
BUBBLE_FRAME = ("Drawn large, the people filling most of a wobbly hand-drawn thought-bubble outline filled with the "
                "paper colour, whole, alone, nothing outside the bubble.")
PAIR_FRAME = ("Seen from three-quarter view, both whole figures from head to feet, the two close together, "
              "nothing else in the picture, no ground. The mouths are closed; the hands stay below the tops of "
              "the heads.")
STATUE_WORDS = re.compile(r"\b(?:statue|sculpture|bust|idol|monument|carving|effigy|figurine)s?\b", re.I)
STATUE = ("The statue is one solid stone figure drawn as simply as the film's people, in the same line style: a "
          "round plain head, smooth plain limbs and body as one outline filled stone-white so it reads as carved "
          "stone, with no body detail at all (no muscle, rib or navel lines), on its plinth, as big against the "
          "people as its description says (a giant statue towers over them); never realistic, never anatomical. "
          "A nude figure is not dressed: it is drawn plain, and a small playful sticker covers the spot, a plump "
          "little cartoon bird in the accent colours (or a small mosaic patch), clearly a joke and family-safe. A "
          "rule of the look against a face, arms or legs on a thing does not apply to the statue: it is a figure.")
NUDE_WORDS = re.compile(r"\b(?:nude|naked|unclothed)\b[^,;.]*", re.I)
STATUE_STICKER = "a small cartoon bird sticker over its hips"
STATUE_NEAR = (", drawn just as its own picture shows it (a simple stone-white figure, any playful sticker kept on "
               "it), standing close beside the people")
ACCENT_MIN = 0.03              # a thing with less of its picture in accent colours has no colour to keep
LOOK_KEEP = (0.4, 3.0)         # a thing drawn with someone keeps this share of its own accent colour
THING_STEP = 1.6               # a thing's size against the head, off its other drawings by more than this
SCALE_STEP = 1.6               # a person's drawn size between pictures in one place
SCREEN_STEP = 3.0              # and on screen, a wide-to-close cut included
WIDE_FILL = 0.46              # of the frame height: a wide shot of people standing smaller comes this close
WIDE_MAX_Z, WIDE_MIN_Z = 1.6, 1.04
# head to feet as a share of the frame: a mid or close shot of people standing small comes this close (a good film's
# mid shots show people at 0.55-0.65 of the height, its close-ups at about 0.8)
SHOT_FILL = {"mid": 0.6, "close": 0.8}
SHOT_MAX_Z = 2.6
TOWARD_THING = 0.2              # of the frame: how far a mid shot moves off a head toward the thing drawn with it
THING_TOP_HEAD = 0.6            # of the frame's height: how low a head may sit so a thing's top shows above it
FRAME_MIN = 0.7                 # a thing's picture in a thought bubble shrinks at most to this to keep the cloud on
HOLD_MOVE_S = 2.2              # a shot held this long pushes in slowly (with "drift" in the look)
PUSH = (1.08, 1.05, 1.03)      # how far it pushes in over the hold, the most that keeps heads in the safe area
TWO_SHOT_AIR = 0.08           # of a head's height, beside two heads framed together (a good film's: none to spare)
FEET_UNDER = 0.03              # of the height: feet this near under the captions band still read as cut by it
MARK_EDGE = 0.05              # of the width: a mark's centre nearer the frame's edge than this is cut in half
MARK_HALF = 0.35              # of a mark's radius: about half the width of a drawn "?" or drop
MARK_CLEAR = 0.24             # of a mark's radius: a drop's or vein's half width and line, kept off the head box
BESIDE_MARKS = ("sweat", "anger")   # marks drawn beside a head, never over the face
# what a mark draws round its (x, y), in its radius r, as the renderer draws it: (left, top, right, bottom) and the px
# it rises (hearts, notes, Zs float up); the rest (tears from the eyes, a ring of shock lines, a flash) is not here
MARK_BODY = {"gloom": ((-0.84, -1.0, 0.84, -0.12), 0), "question": ((-0.27, -0.66, 0.27, 0.55), 0),
             "exclaim": ((-0.18, -0.64, 0.18, 0.5), 0), "idea": ((-0.64, -0.78, 0.64, 0.45), 0),
             "sparkles": ((-1.15, -1.15, 1.15, 1.15), 0), "resolve": ((-0.55, -0.55, 0.55, 0.55), 0),
             "dizzy": ((-1.05, -0.5, 1.05, 0.5), 0), "star": ((-0.4, -0.4, 0.4, 0.4), 0),
             "anger": ((-0.36, -0.36, 0.36, 0.36), 0), "sweat": ((-0.22, -0.4, 0.22, 0.62), 0),
             "hearts": ((-0.6, -0.3, 0.6, 0.25), 240), "music": ((-0.6, -0.3, 0.6, 0.3), 260),
             "zzz": ((-0.2, -0.2, 0.8, 0.2), 200)}
MARK_SHRINK = (1.0, 0.8, 0.65, 0.5)  # how small a mark may get to stay clear of the head before it is left out
SMALL_SHARE, SMALL_RUN_S = 0.45, 5.0   # people under this share of the frame this long read as a film of wide shots
K_BESIDE = 2.2                 # the same, for a drawing that also holds a tall thing
K_RANGE = (0.5, 1.6)        # a pose scaled further than this to match heads has its head misread
HOLD_FIT = 1.25             # a thing held up that leaves the person this much smaller than their head says: drawn again
HELD_OVER = 0.12            # of a holding drawing's height: a head starting this far down has its thing held up over it
MARK_LATE = 0.3             # s: a mark that a cut or a new pose would catch this near its end ends there instead
# the words a drawing of a person was made from, as its note keeps them (stock CAST_SHEET, CAST_WHO, GROUP_*)
DESIGN = re.compile(r"(?:one original character: |reference model sheet \(|reference group sheet \(|"
                    r"always seen together: )(.+)", re.S)
LYING_RATIO = 1.4              # a pose wider than this many times its height is lying, sized by its length
MARKS = ("shock", "anger", "sweat", "question", "exclaim", "sparkles", "tears", "hearts", "idea", "gloom", "dizzy",
         "zzz", "music", "burst", "star", "dust", "splash", "speed", "poof", "steam", "cracks", "flash", "focus",
         "resolve")
AREA_MARKS = ("confetti", "rain", "snow", "petals", "bubbles")
MOVE_S = {"toss": 0.5, "drop": 0.35, "hand": 0.45, "tip": 0.3, "leave": 0.3, "enter": 0.35}
STAGE: dict = {
    "floor": 0.64, "figure": 0.44,
    "slots": {"far_left": 0.2, "left": 0.3, "middle": 0.5, "right": 0.7, "far_right": 0.8},
    "levels": {"waist": 0.24, "head": 0.42, "wall": 0.36, "table": 0.11, "shelf_gap": 0.12},
    "shots": {"wide": 1.0, "mid": 1.35, "close": 1.8},
    "lead": {"pose": 0.13, "shot": 0.07, "scene": 0.07, "word": 0, "mark": -0.1},
    "line": {"color": "ink", "weight": 8}, "boil": {"amount": 3, "every": 2},
    "paper": "paper", "accents": ["accent", "gold"],
    "words": {"zone": [0.13, 0.25], "font": "display", "size": 84, "min": 64, "frame": 5, "tilt": 3},
    "tag": {"size": 76, "sub": 48, "fill": "accent"}, "stamp": {"size": 120, "color": "accent"},
    "note": {"size": 40}, "title": {"size": 110},
    "name_tags": True, "tag_for": 2.0, "nods": True, "mouths": "shut", "drift": False,
}
_NO_SPACE = re.compile(r"[\u0e00-\u0eff\u1000-\u109f\u1780-\u17ff\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff"
                       r"\uf900-\ufaff\uff66-\uff9f]")
_NS = _NO_SPACE.pattern
# a word edge: not a letter or digit, though a Han character next to a Latin word is one
_WB, _WE = rf"(?:(?<!\w)|(?<={_NS}))", rf"(?:(?!\w)|(?={_NS}))"
_LATIN_RUN = re.compile(rf"(?:(?!{_NS})[^\W_])+")
_ANCHOR = re.compile(r"^\s*(\d+)\s*(?:(\.end)|:(.+?))?\s*(?:([+-])\s*(\d+(?:\.\d+)?|\.\d+))?\s*$", re.S)
_CLAUSE = set(",，:：;；、—–")
_HAN_GLUE = set("的了是在把就说给和也都着个这那被从让得地过又还很")
_EDGE = "\"'“”‘’.,!?;:，。！？；：、()（）[]【】「」『』《》〈〉«»…—-"


def _fold(text: str) -> str:
    """Full-width ASCII as ASCII, one character for one, so positions stay."""
    return "".join(chr(ord(c) - 0xFEE0) if "！" <= c <= "～" else " " if c == "　" else c for c in str(text))
_FEET = re.compile(r"\(feet (\d(?:\.\d+)?)\)")
ID = r"^[a-z][a-z0-9]{0,15}$"
GRAMMAR = 'write "4", "4.end", "4:words", "4:words#2", each optionally +/- seconds'


# ------------------------------------------------------------------ the document
class _M(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, populate_by_name=True)


Anchor = Union[str, float, int]
Place = Union[str, float]


class Person(_M):
    name: Optional[str] = None
    role: str = ""
    who: str = Field(min_length=8, max_length=400)
    poses: list[str] = Field(min_length=1, max_length=40)
    walk: list[str] = Field(default_factory=list, max_length=2)
    size: float = Field(1.0, ge=0.6, le=1.4)
    facing: Literal["right", "left"] = "right"
    hands: dict[str, list[float]] = Field(default_factory=dict)
    draw: dict[str, str] = Field(default_factory=dict)      # pose -> how it is drawn, for poses drawn for this film
    holds: dict[str, str] = Field(default_factory=dict)     # pose -> the prop drawn in its hands
    beside: dict[str, str] = Field(default_factory=dict)    # pose -> a prop drawn in its picture, not held
    wears: dict[str, str] = Field(default_factory=dict)     # pose -> clothes other than the model sheet's
    scale_as: Optional[str] = None                         # a cast id whose head size this figure's heads match
    views: dict[str, str] = Field(default_factory=dict)     # pose -> the view it is drawn from (front, three-quarter)
    pair: list[str] = Field(default_factory=list, max_length=2)   # one drawing of these two people together
    group: Optional[int] = Field(None, ge=2, le=6)          # a group seen as one: one drawing of this many people


class Furniture(_M):
    kind: Literal["table", "shelf", "counter", "board"]
    from_: Place = Field(alias="from")
    to: Place
    rows: int = Field(1, ge=1, le=6)
    top: Optional[float] = Field(None, ge=0, le=1)


class StorySet(_M):
    what: Optional[str] = Field(None, max_length=300)
    plate: Optional[str] = None
    front: list[str] = Field(default_factory=list)
    flip: bool = False
    furniture: list[Furniture] = Field(default_factory=list)


class Prop(_M):
    asset: Optional[str] = None
    w: float = Field(0.2, gt=0.02, le=1)
    what: Optional[str] = Field(None, max_length=200)
    bubble: bool = False                                    # a thought bubble: drawn people inside an outline
    frame: Optional[Literal["bubble"]] = None               # its own picture shown inside a drawn thought bubble


class Title(_M):
    text: str = Field(min_length=1, max_length=80)
    until: Anchor


class Music(_M):
    sound: str
    volume: float = Field(0.2, ge=0, le=1)


class Enter(_M):
    by: Literal["walk", "drop", "pop"] = "walk"
    on: Optional[Anchor] = None
    from_: Optional[Literal["off_left", "off_right"]] = Field(None, alias="from")


class Exit(_M):
    by: Literal["walk", "pop", "poof", "cut"] = "walk"
    on: Anchor
    to: Optional[Literal["off_left", "off_right"]] = None


class OnStage(_M):
    at: Place
    pose: str
    mirror: bool = False
    size: float = Field(1.0, ge=0.5, le=2)
    idle: Literal["breathe", "still", "sway", "bob", "shiver"] = "breathe"
    enter: Optional[Enter] = None
    exit: Optional[Exit] = None
    tag: Optional[bool] = None
    crop: bool = False          # the thing drawn with them may run past the top: only the head limits the frame


class Beat(_M):
    who: str
    pose: Optional[str] = None
    on: Optional[Anchor] = None
    mirror: Optional[bool] = None
    nod: Optional[Anchor] = None
    walk: Optional[Place] = None

    @model_validator(mode="after")
    def _one_action(self):
        if self.nod is not None and (self.on is not None or self.pose or self.walk is not None):
            raise ValueError('a nod beat is {"who", "nod": "<anchor>"} alone; a pose change is another beat')
        if self.nod is None and self.on is None:
            raise ValueError('needs "on": the anchor of the change (or "nod": "<anchor>" for a nod)')
        if self.nod is None and not self.pose and self.walk is None and self.mirror is None:
            raise ValueError('says nothing to do: give "pose", "walk" or "mirror"')
        return self


class Thing(_M):
    prop: str
    do: Literal["appear", "toss", "hand", "drop", "pile", "leave", "tip"]
    on: Anchor
    at: Optional[Place] = None
    level: Optional[str] = None
    by: Optional[str] = None
    to: Optional[Place] = None
    from_: Optional[str] = Field(None, alias="from")
    n: int = Field(1, ge=1, le=60)
    arrange: Literal["stack", "row", "shelves", "scatter", "grid"] = "stack"
    every: Optional[float] = None
    y: Optional[float] = Field(None, ge=0, le=1)      # where its middle sits, a share of the height (overrides level)


class Shot(_M):
    shot: Literal["wide", "mid", "close"]
    on: Anchor
    of: Optional[Union[str, list[str]]] = None
    at: Optional[Place] = None
    zoom: Optional[float] = Field(None, ge=1, le=4)


class Words(_M):
    kind: Literal["card", "stamp", "tag", "label", "note", "strike"] = "card"
    text: Optional[str] = Field(None, max_length=120)
    on: Anchor
    until: Optional[Anchor] = None
    of: Optional[str] = None
    side: Literal["left", "right", "top", "on"] = "top"
    style: Literal["plain", "accent"] = "plain"
    font: Optional[str] = None
    size: Optional[float] = Field(None, gt=8, le=400)
    id: Optional[str] = None
    sub: Optional[str] = None


class Mark(_M):
    mark: str
    on: Anchor
    until: Optional[Anchor] = None
    of: Optional[str] = None
    at: Optional[Place] = None
    level: Optional[str] = None
    every: Optional[float] = None


class Sound(_M):
    sound: str
    on: Anchor
    volume: float = Field(0.45, ge=0, le=2)


class Extra(_M):
    component: str = Field(min_length=1)
    on: Optional[Anchor] = None
    until: Optional[Anchor] = None
    props: dict[str, Any] = Field(default_factory=dict)


class Scene(_M):
    id: Optional[str] = Field(None, pattern=r"^[A-Za-z0-9_]{1,24}$")
    start: Anchor
    set: Optional[str] = None
    component: Optional[str] = None
    props: dict[str, Any] = Field(default_factory=dict)
    people: dict[str, OnStage] = Field(default_factory=dict)
    beats: list[Beat] = Field(default_factory=list)
    things: list[Thing] = Field(default_factory=list)
    shots: list[Shot] = Field(default_factory=list)
    words: list[Words] = Field(default_factory=list)
    marks: list[Mark] = Field(default_factory=list)
    sounds: list[Sound] = Field(default_factory=list)
    extra: list[Extra] = Field(default_factory=list)
    nods: bool = True
    bare: bool = False
    touch: list[list[str]] = Field(default_factory=list)   # pairs of people whose drawings may meet (a hand-over)

    @model_validator(mode="after")
    def _set_or_component(self):
        if self.set is not None and self.component is not None:
            raise ValueError('give "set" (where it happens) or "component" (a library component plays it), not both')
        if self.component and (self.people or self.beats or self.things):
            raise ValueError("a component scene has no people, beats or things: the component draws it")
        return self


class Story(_M):
    story: Literal[1] = 1
    look: dict[str, Any] = Field(default_factory=dict)
    cast: dict[str, Person] = Field(default_factory=dict)
    sets: dict[str, StorySet] = Field(default_factory=dict)
    props: dict[str, Prop] = Field(default_factory=dict)
    title: Optional[Title] = None
    music: Optional[Music] = None
    scenes: list[Scene] = Field(min_length=1)


def schema() -> dict:
    return Story.model_json_schema(by_alias=True)


# ------------------------------------------------------------------ schema errors as sentences
_PLURAL = {"beats": "beat", "things": "thing", "shots": "shot", "words": "words", "marks": "mark", "sounds": "sound",
           "extra": "extra", "furniture": "furniture", "scenes": "scene"}


def _scene_name(data, n: int) -> str:
    try:
        sid = data["scenes"][n].get("id")
    except (KeyError, IndexError, TypeError, AttributeError):
        sid = None
    return f"scene {sid}" if isinstance(sid, str) and sid else f"scene s{n + 1}"


def _loc_text(data, loc: tuple) -> tuple[str, str]:
    """(place, field) of a pydantic error location."""
    parts, key, i = [], "", 0
    while i < len(loc):
        part = loc[i]
        if part == "scenes" and i + 1 < len(loc) and isinstance(loc[i + 1], int):
            parts.append(_scene_name(data, loc[i + 1]))
            i += 2
            continue
        if isinstance(part, str) and part in _PLURAL and i + 1 < len(loc) and isinstance(loc[i + 1], int):
            parts.append(f"{_PLURAL[part]} {loc[i + 1] + 1}")
            i += 2
            continue
        if isinstance(part, str) and part in ("cast", "sets", "props", "people") and i + 1 < len(loc):
            parts.append(f"{part}.{loc[i + 1]}")
            i += 2
            continue
        key = str(part)
        i += 1
        if i < len(loc) and not isinstance(loc[i], int):
            parts.append(key)
            key = ""
    return " ".join(parts) or "story", key


def _model_at(loc: tuple):
    model = Story
    fields = {"cast": Person, "sets": StorySet, "props": Prop, "title": Title, "music": Music, "scenes": Scene,
              "people": OnStage, "beats": Beat, "things": Thing, "shots": Shot, "words": Words, "marks": Mark,
              "sounds": Sound, "extra": Extra, "furniture": Furniture, "enter": Enter, "exit": Exit}
    for part in loc[:-1]:
        if isinstance(part, str) and part in fields:
            model = fields[part]
    return model


def _allowed(model) -> str:
    return ", ".join(f.alias or k for k, f in model.model_fields.items())


def schema_errors(exc: ValidationError, data) -> list[str]:
    rows = []
    for err in exc.errors():
        loc = tuple(err.get("loc") or ())
        loc = tuple(p for p in loc if not (isinstance(p, str) and ("[" in p or p.startswith("function-"))))
        place, key = _loc_text(data, loc)
        kind = err.get("type", "")
        if kind == "extra_forbidden":
            rows.append(f'{place}: unknown key "{loc[-1]}"; allowed: {_allowed(_model_at(loc))}')
        elif kind == "missing":
            rows.append(f'{place}: "{loc[-1]}" is missing; it is required')
        elif kind == "literal_error":
            rows.append(f'{place} "{key}": {json.dumps(err.get("input"), ensure_ascii=False)} is not allowed; '
                        f'{err.get("msg", "").replace("Input should be ", "write ")}')
        elif kind == "value_error":
            rows.append(f"{place}: {err.get('msg', '').removeprefix('Value error, ')}")
        else:
            what = f' "{key}"' if key else ""
            rows.append(f"{place}{what}: {err.get('msg', 'invalid')} (got "
                        f"{json.dumps(err.get('input'), ensure_ascii=False, default=str)[:60]})")
    return list(dict.fromkeys(rows))


# ------------------------------------------------------------------ narration
@dataclass
class Line:
    i: int
    text: str           # markup stripped, as the kit's cues read it
    t0: float
    t1: float

    @property
    def n(self) -> int:
        return max(1, len(self.text))

    def at_char(self, idx: int) -> float:
        return self.t0 + (self.t1 - self.t0) * idx / self.n


def plain(text: str) -> str:
    return "".join(part for part, _ in D.markup_runs(str(text or "")))


def occurrences(text: str, words: str) -> list[int]:
    """Where `words` starts in `text`: a substring in scripts without spaces, else whole words, case-insensitive,
    punctuation ignored at the edges."""
    text, words = _fold(text), _fold(words).strip()
    if not words:
        return []
    if _NO_SPACE.search(words):
        words = words.strip(_EDGE + " ")
        return [m.start() for m in re.finditer(re.escape(words), text, re.I)] if words else []
    parts = [p.strip(_EDGE) for p in words.split()]
    parts = [p for p in parts if p]
    if not parts:
        return []
    pattern = _WB + r"[\W_]+".join(map(re.escape, parts)) + _WE
    return [m.start() for m in re.finditer(pattern, text, re.I)]


def _times_word(n: int) -> str:
    return {1: "once", 2: "twice"}.get(n, f"{n} times")


def voice_lines(root: Path, doc: dict) -> tuple[list[Line], str]:
    ref = doc.get("voice") if isinstance(doc.get("voice"), str) else None
    if not ref:
        return [], "the project has no narration yet: speak the lines first (speak(p, lines))"
    voice, issues = D.load_voice(root, ref)
    if voice is None:
        return [], "; ".join(i.msg for i in issues) or "the narration cannot be read: speak again"
    return [Line(ln.i, plain(ln.text), ln.t0, ln.t1) for ln in voice.lines], ""


def voice_stamp(lines: list[Line]) -> list[str]:
    return [hashlib.sha1(ln.text.encode("utf-8")).hexdigest()[:10] for ln in lines]


# ------------------------------------------------------------------ results
@dataclass
class Report:
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    todraw: list[str] = field(default_factory=list)         # R7's lines, grouped into calls
    missing: list[str] = field(default_factory=list)        # asset ids not there yet
    stale: list[str] = field(default_factory=list)          # drawn from a person's earlier design: drawn again
    compiled: dict | None = None
    tracks: list[dict] = field(default_factory=list)
    plan: list[str] = field(default_factory=list)
    summary: str = ""
    draw_rows: list[dict] = field(default_factory=list)     # the draw_many items of todraw, in order
    prompts: dict[str, dict] = field(default_factory=dict)  # every drawing's draw_many item, drawn or not
    two_steps: bool = False                                  # directed from pictures: drawing goes in two steps
    head_off: dict[str, float] = field(default_factory=dict)  # pose drawings sized by height: {id: head scale}
    held: set[str] = field(default_factory=set)               # of those, shrunk so a thing held up stays on screen

    def rows(self) -> list[str]:
        r7 = ([self.r7()] if self.missing else [f"warning: {self.r7()}"]) if self.todraw else []
        out = [f"error: {e}" for e in self.errors] + r7 + [f"warning: {w}" for w in self.warnings]
        if len(out) > MAX_ROWS:
            out = out[:MAX_ROWS] + [f"... and {len(out) - MAX_ROWS} more"]
        return out

    def r7(self) -> str:
        if not self.missing:
            # drawings from an earlier design still play: drawing them again never blocks check or render
            return (f"{len(self.stale)} drawing(s) from an earlier design to draw again; the old ones play until then"
                    + ('. story(p, "plan") lists the calls.' if self.two_steps else
                       ":\n" + "\n".join(f"  {r}" for r in self.todraw)))
        if self.two_steps:
            # one list of every drawing would be refused by step 1's gate
            return (f"Not drawn yet: {len(self.missing)} picture(s) or sound(s) (placeholders play; check and render "
                    'refuse until they exist). story(p, "plan") lists the drawing calls in two steps: step 1 first, '
                    'answered with story(p, "looked"), then step 2.')
        return ("Not drawn yet (placeholders play; check and render refuse until they exist). One call per group:\n"
                + "\n".join(f"  {r}" for r in self.todraw))


def _r(x: float, nd: int = 1) -> float:
    return round(float(x), nd)


def frame_reach(w: float, h: float) -> tuple[float, float, float]:
    """How far the drawn cloud round a picture w x h reaches past its box: to each side, above, below (its trail);
    the renderer's ThoughtFrame."""
    big = max(w, h)
    rx, ry = 0.5 * w + 0.22 * big, 0.5 * h + 0.2 * big
    bump = 0.36 * min(rx, ry)
    stroke = max(3.0, 0.012 * big)
    return (rx + bump + stroke - w / 2, ry + bump + stroke - h / 2,
            max(ry + bump, 1.42 * ry + 0.09 * min(rx, ry)) + stroke - h / 2)


def _s(t: float) -> str:
    return f"{t:.1f}"


# ------------------------------------------------------------------ the build
class Build:
    """One pass over a story: anchors, positions, rules, the compiled props and the tracks."""

    def __init__(self, root: Path, data: dict, doc: dict | None = None):
        self.root = Path(root)
        self.data = data
        self.doc = doc if doc is not None else D.read_raw(self.root)
        self.rep = Report()
        self.profile = profile_for(self.root)
        p = self.profile
        self.W, self.H, self.fps = p.width, p.height, p.fps
        self.u = min(p.width, p.height) / REFERENCE_SIDE
        self.assets = self.doc.get("assets") if isinstance(self.doc.get("assets"), dict) else {}
        self.lines, self.voice_problem = voice_lines(self.root, self.doc)
        rules = rules_for(self.root)
        self.limits = {**LIMITS, **(rules.get("story") if isinstance(rules.get("story"), dict) else {})}
        self.stock_look = _stock_look(self.root)
        self.used_assets: set[str] = set()

    # ---------------------------------------------------------- reporting
    def err(self, text: str) -> None:
        if text not in self.rep.errors:
            self.rep.errors.append(text)

    def warn(self, text: str) -> None:
        if text not in self.rep.warnings:
            self.rep.warnings.append(text)

    # ---------------------------------------------------------- anchors
    def anchor(self, value, kind: str, place: str) -> float | None:
        """Seconds of an anchor (the look's lead for `kind` when no offset is written); None and an error if it is
        wrong."""
        if isinstance(value, bool) or not isinstance(value, str):
            self.err(f'{place} {json.dumps(value, ensure_ascii=False)}: not an anchor; anchors are strings: {GRAMMAR}.')
            return None
        m = _ANCHOR.match(_fold(value))
        if not m:
            hint = " (no \"line:\": just the number)" if value.strip().lower().startswith("line:") else ""
            self.err(f'{place} "{value}" is not an anchor{hint}: {GRAMMAR}.')
            return None
        n, end, words, sign, off = m.groups()
        n = int(n)
        if not self.lines:
            return None
        if not 1 <= n <= len(self.lines):
            self.err(f"{place}: line {n} does not exist; the narration has lines 1-{len(self.lines)}. Write \"N\", "
                     f"\"N.end\" or \"N:words\" with N from 1 to {len(self.lines)}.")
            return None
        if words is not None and sign:
            # "covid-19" is a word of the line, not "covid" 19 s early
            tail = _fold(value).split(":", 1)[1].strip()
            if occurrences(self.lines[n - 1].text, re.sub(r"#\d+$", "", tail)):
                words, sign, off = tail, None, None
        offset = float(off) * (-1 if sign == "-" else 1) if off else None
        if offset is not None and abs(offset) > MAX_OFFSET_S:
            self.err(f'{place} "{value}": an offset of {abs(offset):g} s is more than {MAX_OFFSET_S:g} s; offsets are '
                     f"seconds, not frames ({abs(offset):g} frames is {abs(offset) / self.fps:.2f}). Anchor on a nearer "
                     "word instead.")
            return None
        line = self.lines[n - 1]
        if end:
            t = line.t1
        elif words is not None:
            nth = 1
            hm = re.match(r"^(.*?)#(\d+)$", words.strip(), re.S)
            if hm:
                words, nth = hm.group(1), int(hm.group(2))
            words = words.strip()
            found = occurrences(line.text, words)
            if not found:
                msg = (f'{place} "{value}": "{words}" is not in line {n}: "{line.text}". Quote the words exactly as '
                       "written there.")
                elsewhere = [ln.i for ln in self.lines if ln.i != n and occurrences(ln.text, words)]
                if elsewhere:
                    msg += f' It is in line {elsewhere[0]}: write "{elsewhere[0]}:{words}".'
                self.err(msg)
                return None
            if nth < 1 or nth > len(found):
                self.err(f'{place} "{value}": line {n} says "{words}" {_times_word(len(found))}. Remove "#{nth}", or '
                         "anchor on a word after it.")
                return None
            t = line.at_char(found[nth - 1])
        else:
            t = line.t0
        lead = float((self.stage.get("lead") or {}).get(kind, 0) or 0) if offset is None else 0.0
        return max(0.0, t + (offset or 0.0) - lead)

    def seconds(self, value, place: str, what: str = "every") -> float | None:
        if value is None:
            return None
        lo, hi = EVERY_S
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            self.err(f'{place} "{what}": {json.dumps(value)} is not seconds; give a number of seconds ({lo:g}-{hi:g}).')
            return None
        if value > hi:
            self.err(f'{place} "{what}": {value:g} looks like frames; give seconds ({lo:g}-{hi:g}), e.g. '
                     f"{value / self.fps:.2f}.")
            return None
        if value < lo:
            self.err(f'{place} "{what}": {value:g} s is too short; give seconds ({lo:g}-{hi:g}).')
            return None
        return float(value)

    def tstr(self, t: float) -> str:
        """A film second as "line:N+s" on the last line that starts at or before it."""
        t = max(0.0, t)
        line = self.lines[0]
        for ln in self.lines:
            if ln.t0 <= t + 1e-9:
                line = ln
        rel = round(t - line.t0, 3)
        if rel == 0:
            return f"line:{line.i}"
        return f"line:{line.i}{'+' if rel > 0 else '-'}{abs(rel):g}"

    def line_at(self, t: float) -> Line:
        best = self.lines[0]
        for ln in self.lines:
            if ln.t0 <= t + 1e-9:
                best = ln
        return best

    def word_near(self, t: float) -> str:
        """An anchor a person can write for about second `t`."""
        ln = self.line_at(t)
        text = ln.text
        if not text:
            return str(ln.i)
        idx = int(round((min(max(t, ln.t0), ln.t1) - ln.t0) / max(1e-6, ln.t1 - ln.t0) * ln.n))
        if not _NO_SPACE.search(text):
            toks = [m for m in re.finditer(r"\w[\w'’]*", text) if len(m.group()) >= 3] or \
                list(re.finditer(r"\w+", text))
            if not toks:
                return str(ln.i)
            tok = min(toks, key=lambda m: abs(m.start() - idx))
            word, at = tok.group(), tok.start()
        else:
            # a Latin word or a number is one token; Han characters go in pairs
            spots = [(m.start(), m.group(), True) for m in _LATIN_RUN.finditer(text)]
            spots += [(j, text[j:j + 2], False) for j in range(len(text) - 1)
                      if _NO_SPACE.match(text[j]) and _NO_SPACE.match(text[j + 1])]
            spots = [s for s in spots if s[0] in occurrences(text, s[1])]
            if not spots:
                return str(ln.i)

            # with no word breaks, prefer a pair that starts and ends where a word likely does
            def edge(j: int) -> bool:
                return j < 0 or j >= len(text) or not text[j].isalnum() or text[j] in _HAN_GLUE

            def score(s: tuple) -> float:
                j, w, whole = s
                if whole:
                    return abs(j - idx) / 3 - 2
                glued = w[0] in _HAN_GLUE or w[1] in _HAN_GLUE
                return abs(j - idx) / 3 - edge(j - 1) - edge(j + 2) + 2 * glued
            at, word, _ = min(spots, key=score)
        hits = occurrences(text, word)
        nth = hits.index(at) + 1 if at in hits else 1
        return f"{ln.i}:{word}" + (f"#{nth}" if nth > 1 else "")

    # ---------------------------------------------------------- places
    def slot_x(self, value, place: str, offstage: bool = False) -> float | None:
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            if not 0 <= value <= 1:
                self.err(f'{place}: "at" {value:g} is a share of the width, 0-1 (0.5 is the middle).')
                return None
            return float(value) * self.W
        slots = self.stage["slots"]
        if offstage and value in OFF:
            return OFF[value] * self.W
        if isinstance(value, str) and value in slots:
            return float(slots[value]) * self.W
        names = list(slots) + (list(OFF) if offstage else [])
        self.err(f'{place}: "{value}" is not a slot; slots: {", ".join(names)} (or a number 0-1).')
        return None

    def slot_name(self, x: float) -> str:
        slots = self.stage["slots"]
        return min(slots, key=lambda k: abs(slots[k] * self.W - x))

    def furniture_of(self, scene) -> list[dict]:
        return (self._sets.get(scene.set) or {}).get("furniture") or [] if scene.set else []

    def level_y(self, level: str | None, x: float, scene, place: str, holder: dict | None = None) -> float | None:
        lv = self.stage["levels"]
        level = level or "floor"
        if level == "floor":
            return self.floor
        if level in ("waist", "head", "wall"):
            return self.floor - float(lv[level]) * self.H
        if level == "hand":
            if holder is None:
                self.err(f'{place}: level "hand" needs a person ("from") whose hand holds it.')
                return None
            return holder["hand"][1]
        if level in ("table",) or re.fullmatch(r"shelf[1-6]", level or ""):
            pieces = [f for f in self.furniture_of(scene) if f["x0"] - 1 <= x <= f["x1"] + 1]
            if level == "table":
                for f in pieces:
                    if f["kind"] in ("table", "counter"):
                        return f["y"]
                fallback = self.floor - float(lv["table"]) * self.H
            else:
                k = int(level[5:])
                for f in pieces:
                    if f["kind"] == "shelf" and k <= len(f["rows_y"]):
                        return f["rows_y"][k - 1]
                fallback = self.floor - k * float(lv["shelf_gap"]) * self.H
            if scene.extra or scene.set is None:
                return fallback             # a component may draw what it stands on
            self.err(self._no_furniture(level, x, scene, place))
            return None
        self.err(f'{place}: "{level}" is not a level; levels: {", ".join(LEVEL_NAMES)}.')
        return None

    def _no_furniture(self, level: str, x: float, scene, place: str) -> str:
        kinds = ("table", "counter") if level == "table" else ("shelf",)
        have = [f for f in self.furniture_of(scene) if f["kind"] in kinds]
        pad = 0.06 * self.W
        spans = ", ".join(f'{f["kind"]} {self.slot_name(f["x0"] + pad)}-{self.slot_name(f["x1"] - pad)}'
                          + (f' ({f["rows"]} rows)' if f["kind"] == "shelf" else "") for f in have)
        slot = self.slot_name(x)
        where = slot if abs(self.stage["slots"][slot] * self.W - x) < 2 else f"{x / self.W:.2f}"
        what = "a table or counter" if level == "table" else f"a shelf with {level[5:]} rows or more"
        return (f'{place}: level "{level}" needs {what} under {where} in set {scene.set} '
                f'({spans or "it has no " + " or ".join(kinds)}): add furniture to sets.{scene.set}, move the thing '
                'over it, or use floor, waist or head.')

    # ---------------------------------------------------------- pictures
    def picture(self, aid: str) -> dict | None:
        entry = self.assets.get(aid)
        if not isinstance(entry, dict) or entry.get("kind") != "image":
            return None
        from .resolve import image_inset, image_size
        path = self.root / str(entry.get("path") or "")
        size = (entry.get("width"), entry.get("height"))
        if not all(isinstance(v, int) and v > 0 for v in size):
            size = image_size(path) if path.is_file() else None
        if not size:
            return None
        inset = image_inset(path) if path.is_file() else None
        m = _FEET.search(str(entry.get("note") or ""))
        # unnoted feet are measured: a mirror turns the drawing about them, so a guess moves the person
        feet = float(m.group(1)) if m else (measured_feet(path) if path.is_file() else None)
        from .providers.draw import head_disc, head_of, thing_in
        # a drawing with a thing beside the person (a statue has a head too) looks for the head outside it
        avoid = thing_in(path) if path.is_file() and self._with_thing(aid) else None
        avoid = avoid if avoid and avoid[3] - avoid[1] >= 0.35 else None      # only a tall thing has a head's height
        return {"w": size[0], "h": size[1], "feet": 0.5 if feet is None else feet, "inset": inset,
                "bands": image_bands(path) if path.is_file() else None,
                "headbox": head_of(path, avoid) if path.is_file() else None,
                "disc": head_disc(path, avoid) if path.is_file() else None}

    def _with_thing(self, aid: str) -> bool:
        story = getattr(self, "story", None)
        for cid, person in (story.cast.items() if story is not None else ()):
            if aid.startswith(f"{cid}_") and aid[len(cid) + 1:] in person.beside and not person.group:
                return True
        return False

    def has(self, aid: str, kind: str = "image") -> bool:
        entry = self.assets.get(aid)
        return isinstance(entry, dict) and entry.get("kind") == kind

    def _drawn_as(self, cid: str, aid: str) -> bool:
        """Drawn, for a group drawn as one (its prompt named the different people), not as one person, and from the
        person's "who" as it is now."""
        if not self.has(aid) or self.stale(aid):
            return False
        person = self.story.cast.get(cid)
        return not (person and person.group) or "different people" in str(self.assets[aid].get("note") or "")

    def stale(self, aid: str) -> bool:
        """A person's sheet or pose drawn from an earlier "who" than theirs now (its note keeps the words it was drawn
        from): their design changed since, so it is drawn again. A drawing of two people is stale once either one's
        model sheet was drawn after it."""
        cid = next((c for c in sorted(self.story.cast, key=len, reverse=True) if aid.startswith(f"{c}_")), None)
        person = self.story.cast.get(cid) if cid else None
        if person is None or not self.has(aid):
            return False
        if person.pair:
            return any(self._drawn_after(f"{c}_sheet", aid) for c in person.pair)
        m = DESIGN.search(str(self.assets[aid].get("note") or ""))
        if not m:
            return False
        was = " ".join(re.sub(r"\s*\(feet [\d.]+\)\s*$", "", m.group(1)).split())
        now = " ".join(person.who.rstrip(".").split())
        return not (was.startswith(now) or now.startswith(was))

    def _drawn_after(self, a: str, b: str) -> bool:
        """Whether drawing a's file is newer than drawing b's."""
        try:
            pa, pb = (self.root / str(self.assets[k].get("path") or "") for k in (a, b))
            return self.has(a) and pa.stat().st_mtime > pb.stat().st_mtime + 1
        except (KeyError, OSError):
            return False

    def figure(self, cast: str, pose: str, x: float, flip: bool, size: float) -> dict:
        """Where a person stands in a pose: footprint, head and hand, canvas px."""
        person = self.story.cast[cast]
        h = self.fig_h * person.size * size
        # an undrawn pose stands as wide as a standing figure is drawn
        pic = self.picture(f"{cast}_{pose}") or {"w": 1, "h": 2, "feet": 0.5, "inset": None}
        # sized by the head, so a bent, sitting or lying drawing keeps the person's size
        s = h / pic["h"] * self.pose_k(cast, pose)
        w, hh = pic["w"] * s, pic["h"] * s
        feet = 1 - pic["feet"] if flip else pic["feet"]
        left = x - feet * w
        top_pad, bottom_pad = pic["inset"] if pic["inset"] else (0.02 * max(pic["w"], pic["h"]), 0)
        top = self.floor - (pic["h"] - bottom_pad) * s
        hb = pic.get("headbox")
        if hb:
            # the head itself, not the top of whatever the drawing holds up (a staff, a sign, a raised hand)
            a, b = (1 - hb[2], 1 - hb[0]) if flip else (hb[0], hb[2])
            headbox = (left + a * w, top + hb[1] * hh, left + b * w, top + hb[3] * hh)
        else:
            y0 = top + top_pad * s
            headbox = (x - 0.1 * h, y0, x + 0.1 * h, y0 + 0.2 * h)
        dc = pic.get("disc")
        # the head as a disc under its crown: what a halo covers and what the wall around it is measured on
        disc = (left + (1 - dc[0] if flip else dc[0]) * w, top + dc[1] * hh, dc[2] * hh) if dc else \
            ((headbox[0] + headbox[2]) / 2, (headbox[1] + headbox[3]) / 2, (headbox[3] - headbox[1]) / 2)
        head = headbox[1]
        bands = pic.get("bands")
        hx, hy = (person.hands.get(pose) or hand_point(bands, person.facing))[:2]
        if flip:
            hx = 1 - hx
        mid = left + w / 2
        foot = (mid - 0.4 * w, mid + 0.4 * w)
        if bands:
            band_h = hh / len(bands)
            rows = [(top + i * band_h, top + (i + 1) * band_h,
                     left + (1 - b[1] if flip else b[0]) * w, left + (1 - b[0] if flip else b[1]) * w)
                    for i, b in enumerate(bands) if b is not None]
        else:
            rows = [(head, self.floor, *foot)]
        return {"w": w, "h": hh, "left": left, "right": left + w, "foot": foot, "rows": rows,
                "head": head, "headbox": headbox, "disc": disc, "top": top, "hand": (left + hx * w, top + hy * hh), "x": x}

    def head_share(self, pic: dict | None) -> float | None:
        """A picture's head size (the root of its box area) as a share of the picture height."""
        hb = (pic or {}).get("headbox")
        if not hb or not pic.get("h"):
            return None
        hw, hh = (hb[2] - hb[0]) * pic["w"], (hb[3] - hb[1]) * pic["h"]
        if hw <= 0 or hh <= 0 or not 0.6 <= hw / hh <= 1.6:
            return None                         # not a round head: a band of the picture's top
        return math.sqrt(hw * hh) / pic["h"]

    def head_ref(self, cast: str) -> float | None:
        """The head share of a person's upright drawings (their median), the size every pose is matched to."""
        cache = self.__dict__.setdefault("_head_refs", {})
        if cast not in cache:
            person = self.story.cast.get(cast)
            plain, all_ = [], []
            for p in (person.poses if person else []):
                pic = self.picture(f"{cast}_{p}")
                hs = self.head_share(pic)
                if hs and 1.3 <= pic["h"] / pic["w"] <= 4.5:
                    all_.append(hs)
                    # a drawing with a thing in it is sized by the person alone, never by what stands beside them
                    if p not in person.beside and p not in person.holds:
                        plain.append(hs)
            shares = sorted(plain if len(plain) >= 2 else all_)
            cache[cast] = shares[len(shares) // 2] if len(shares) >= 2 else None
        if cache[cast] is None and not cache.get("_lending"):
            # drawn only with things beside them: heads in one look are one size, so another person's lends theirs
            person = self.story.cast.get(cast)
            if person is not None and not person.group and not person.pair:
                cache["_lending"] = True
                try:
                    others = sorted(r for c, q in self.story.cast.items() if c != cast and not q.group and not q.pair
                                    for r in [self.head_ref(c)] if r)
                finally:
                    cache.pop("_lending", None)
                return others[len(others) // 2] if others else None
        return cache[cast]

    def held_over(self, cast: str, pose: str | None) -> bool:
        """Whether a pose holds its thing up over the head: its head starts well down its drawing."""
        person = self.story.cast.get(cast)
        if person is None or pose not in person.holds or pose in person.beside:
            return False
        hb = (self.picture(f"{cast}_{pose}") or {}).get("headbox")
        return bool(hb and hb[1] >= HELD_OVER)

    def pose_k(self, cast: str, pose: str) -> float:
        """How much more than its height says a pose picture is scaled, so its head is the person's head size; a
        lying picture without a head found is sized by its long side."""
        pic = self.picture(f"{cast}_{pose}")
        if pic is None:
            return 1.0
        if pic["w"] > LYING_RATIO * pic["h"]:
            return pose_scale(pic)              # lying: sized by its length
        person = self.story.cast.get(cast)
        ref = self.head_ref(person.scale_as if person and person.scale_as else cast)
        own = self.head_share(pic)
        if ref and own:
            k = ref / own
            if k < 0.85 and person and pose in person.holds:
                return 1.0                      # a thing held by the face reads as part of the head
            over = self.held_over(cast, pose)
            # a person drawn beside a tall thing, or holding one up, is a small part of the drawing, so may need more
            top = K_BESIDE if person and (pose in person.beside or over) else K_RANGE[1]
            if not K_RANGE[0] <= k <= top:
                # a head this far off the person's own: sized by height, and drawn again once (head_size_due)
                self.rep.head_off[f"{cast}_{pose}"] = round(k, 2)
                return pose_scale(pic)
            if over and getattr(self, "floor", None):
                # the thing held up stays on screen: the drawing's own top no higher than the safe top
                bottom = pic["inset"][1] if pic["inset"] else 0
                fit = max(1.0, (self.floor - self.profile.safe.y) * pic["h"]
                          / ((pic["h"] - bottom) * self.fig_h * person.size))
                if k > fit * HOLD_FIT:
                    self.rep.head_off[f"{cast}_{pose}"] = round(k, 2)
                    self.rep.held.add(f"{cast}_{pose}")
                k = min(k, fit)
            return 1.0 if abs(k - 1) < 0.08 else k
        return pose_scale(pic)

    # ---------------------------------------------------------- the whole pass
    def run(self) -> Report:
        rep = self.rep
        try:
            self.story = Story.model_validate(self.data)
        except ValidationError as exc:
            rep.errors += schema_errors(exc, self.data)
            return rep
        if self.voice_problem:
            self.err(self.voice_problem)
            return rep
        self.stage = _stage(self.root, self.story.look)
        st = self.stage
        cap = self.profile.captions
        self.floor = min(float(st["floor"]) * self.H, cap.y - 0.015 * self.H)
        self.fig_h = float(st["figure"]) * self.H
        self.film_end = max(ln.t1 for ln in self.lines) + TAIL_S
        self._check_ids()
        self._sets = {sid: self._set(sid, s) for sid, s in self.story.sets.items()}
        spans = self._scenes()
        if spans is None:
            return rep
        self.spans = spans
        scenes = [self._scene(n, sc) for n, sc in enumerate(self.story.scenes)]
        self.scenes = scenes
        self.title_t = None
        if self.story.title:
            self.title_t = self.anchor(self.story.title.until, "word", "title until")
        self._auto_tags()
        self._words_room()
        self._words_clear()
        if st.get("drift"):
            for out in self.scenes:
                self._moves(out)
        for out in self.scenes:
            self._marks_seen(out)
        self._rules()
        self._to_draw()
        self._drawn_things()
        self._scale_steps()
        if not rep.errors:
            self._compile()
        self._plan()
        for aid, k in head_size_due(self.root, rep.head_off, self.assets).items():
            self.warn(head_size_ask(aid, k, aid in rep.held))
        return rep

    # ---------------------------------------------------------- ids (R6) and the parts
    def _check_ids(self) -> None:
        s = self.story
        for cid, person in s.cast.items():
            if not re.match(ID, cid):
                self.err(f'cast "{cid}": a cast id is 1-16 lowercase letters or digits, starting with a letter.')
            for p in person.poses:
                if not re.match(r"^[a-z0-9][a-z0-9_]{0,31}$", p):
                    self.err(f'cast.{cid} pose "{p}": a pose id is lowercase letters, digits and _.')
            for p in person.walk:
                if p not in person.poses:
                    self.err(f'cast.{cid} walk "{p}" is not in cast.{cid}.poses ({", ".join(person.poses)}): add it '
                             "there, then draw it.")
            for p, pt in person.hands.items():
                if p not in person.poses or len(pt) != 2 or not all(0 <= v <= 1 for v in pt):
                    self.err(f'cast.{cid} hands "{p}": give a pose of cast.{cid}.poses and [x, y], shares 0-1 of '
                             "the pose picture.")
            for p, text in person.draw.items():
                if p not in person.poses or not 3 <= len(text) <= 300:
                    self.err(f'cast.{cid} draw "{p}": give a pose of cast.{cid}.poses and 3-300 characters saying '
                             "what the drawing shows.")
            for key, rows in (("holds", person.holds), ("beside", person.beside)):
                for p, prop in rows.items():
                    if p not in person.poses or prop not in s.props:
                        self.err(f'cast.{cid} {key} "{p}": give a pose of cast.{cid}.poses and a prop of props '
                                 f'({", ".join(s.props) or "none yet"}).')
            if person.name is None and self.stage.get("name_tags"):
                self.err(f'cast.{cid} has no "name": this look shows a name tag when someone first appears. Give '
                         '"name" (and "role"), or "name": "" for someone the film never names.')
        for pid, prop in s.props.items():
            if not re.match(r"^[a-z0-9][a-z0-9_]{0,31}$", pid):
                self.err(f'props "{pid}": a prop id is lowercase letters, digits and _.')

    def _set(self, sid: str, s: StorySet) -> dict:
        plate = s.plate or f"{sid}_plate"
        furniture = []
        for n, f in enumerate(s.furniture, 1):
            place = f"sets.{sid} furniture {n}"
            a, b = self.slot_x(f.from_, place), self.slot_x(f.to, place)
            if a is None or b is None:
                continue
            x0, x1 = min(a, b) - 0.06 * self.W, max(a, b) + 0.06 * self.W
            lv = self.stage["levels"]
            if f.kind == "shelf":
                top = f.top * self.H if f.top is not None else self.floor - f.rows * float(lv["shelf_gap"]) * self.H
                rows_y = [self.floor - (r + 1) * (self.floor - top) / f.rows for r in range(f.rows)]
                y = top
            else:
                high = {"table": lv["table"], "counter": lv["waist"] * 0.8, "board": lv["wall"]}[f.kind]
                y = f.top * self.H if f.top is not None else self.floor - float(high) * self.H
                rows_y = []
            furniture.append({"kind": f.kind, "x0": _r(x0), "x1": _r(x1), "y": _r(y), "rows": f.rows,
                              "rows_y": [_r(v) for v in rows_y]})
        return {"plate": plate, "front": list(s.front), "flip": s.flip, "furniture": furniture,
                "fill": self._plate_fill(sid, plate)}

    def _plate_fill(self, sid: str, plate: str) -> dict | None:
        """How full a drawn plate is (draw's plate_fill at this stage's floor line) and its drawn height; a warning
        when it is blank."""
        from .providers.draw import plate_fill, plate_problem, plate_rule
        entry = self.assets.get(plate)
        pic = self.picture(plate)
        rule = plate_rule(self.root)
        if not isinstance(entry, dict) or pic is None or rule is None:
            return None
        fill = plate_fill(self.root / str(entry.get("path") or ""), self.floor / self.H)
        if fill is None:
            return None
        problem = plate_problem(fill, rule)
        if problem and "painted over" in problem:
            self.warn(f"sets.{sid}: the plate {plate}: {problem}. Its scenes will look heavier than the rest and the "
                      f"figures lose contrast on it: draw {plate} again keeping the paper showing, a pale sand floor "
                      "and the accent colours on small things only.")
        elif problem and "blank patch" in problem:
            self.warn(f"sets.{sid}: the plate {plate}: {problem}. Draw {plate} again with the wall's own surface "
                      "(bricks, stone courses, planks, plaster lines) unbroken behind the heads, only a little lighter "
                      "there, and nothing hung where the heads are.")
        elif problem and "middle" in problem and "blank" not in problem and "empty" not in problem:
            self.warn(f"sets.{sid}: the plate {plate}: {problem}. Draw {plate} again with the furniture only near the "
                      "left and right edges, the middle clear up to head height and the wall behind it only its own surface, "
                      "light (no door, window or ornament there).")
        elif problem and "beside the heads is bare" in problem and "blank" not in problem \
                and "nearly empty" not in problem and "around where people stand" not in problem:
            self.warn(f"sets.{sid}: the plate {plate}: {problem}. Draw {plate} again with the things of the place's "
                      "trade and time close around the heads (from a quarter to two fifths and from three fifths to "
                      "three quarters of the width, shoulder to head height), several in the accent colours, and one "
                      "large thing at one side; only a small patch right behind the heads plain: "
                      f'draw_many(p, [{{"id": "{plate}", "fix": "things close beside the heads, in the accent '
                      'colours"}]).')
        elif problem and "is bare" in problem and "blank" not in problem and "nearly empty" not in problem:
            self.warn(f"sets.{sid}: the plate {plate}: {problem}. Draw {plate} again with the place's things on the "
                      "wall around the people (shelves, wares, pictures at both sides from chest height up and above "
                      "the heads), only a small patch right behind the heads plain.")
        elif problem:
            self.warn(f"sets.{sid}: the plate {plate}: {problem}. The film lays a plain ground under it, but a full "
                      f"plate looks finished: draw {plate} again with more things in the place and a tinted, textured "
                      "floor down to the bottom edge.")
        return {**fill, "plate_h": self.W * pic["h"] / pic["w"], "rule": rule}

    def head_band(self) -> tuple[float, float]:
        """Where standing heads and hats are on a plate drawn at the canvas's shape: (top, bottom) shares of its
        height."""
        return (round((self.floor - 1.05 * self.fig_h) / self.H, 2), round((self.floor - 0.78 * self.fig_h) / self.H, 2))

    def _plate_rgb(self, plate: str, flip: bool = False):
        """The plate at a quarter of the canvas scale and its paper colour; None when it is not drawn."""
        cache = self.__dict__.setdefault("_rgb", {})
        if (plate, flip) in cache:
            return cache[(plate, flip)]
        entry, pic, out = self.assets.get(plate), self.picture(plate), None
        if isinstance(entry, dict) and pic:
            try:
                from PIL import Image, ImageOps
                with Image.open(self.root / str(entry.get("path") or "")) as im:
                    rgb = im.convert("RGB").resize((self.W // 4, max(1, round(self.W * pic["h"] / pic["w"]) // 4)))
                from .providers.draw import plate_fill
                paper = (plate_fill(self.root / str(entry.get("path") or "")) or {}).get("paper") or "#ffffff"
                out = (ImageOps.mirror(rgb) if flip else rgb, paper)
            except (OSError, ValueError):
                out = None
        cache[(plate, flip)] = out
        return out

    def _plate_edges(self, plate: str, flip: bool = False):
        """Where the plate draws something a head could merge with: its edges (the strongest of its colour channels) and
        whatever is coloured well off its paper, at a quarter of the canvas scale; None when it is not drawn."""
        cache = self.__dict__.setdefault("_edges", {})
        if (plate, flip) in cache:
            return cache[(plate, flip)]
        got, out = self._plate_rgb(plate, flip), None
        if got is not None:
            from PIL import Image, ImageChops, ImageFilter
            rgb, paper = got
            bands = [c.filter(ImageFilter.FIND_EDGES) for c in rgb.split()]
            out = ImageChops.lighter(ImageChops.lighter(bands[0], bands[1]), bands[2])
            # a coloured mass behind a head (a dome, a curtain) merges with a dark hat as much as a line does
            off = ImageChops.difference(rgb, Image.new("RGB", rgb.size, paper)).split()
            far = ImageChops.lighter(ImageChops.lighter(off[0], off[1]), off[2])
            out = ImageChops.lighter(out, far.point(lambda v: 255 if v > HALO_FILL else 0))
        cache[(plate, flip)] = out
        return out

    def _head_band(self, cast: str, pose: str, flip: bool, size: float) -> tuple | None:
        """The band just outside the outline of a head, its hat and whatever touches them, at a quarter of the canvas
        scale: (points as (dx, dy) from the drawing's top left, the disc's middle dx, dy and radius); None when
        undrawn."""
        key = (cast, pose, flip, round(size, 4))
        cache = self.__dict__.setdefault("_bands", {})
        if key in cache:
            return cache[key]
        cache[key] = None
        entry = self.assets.get(f"{cast}_{pose}")
        if not isinstance(entry, dict) or not self.picture(f"{cast}_{pose}"):
            return None
        f = self.figure(cast, pose, 0.0, flip, size)
        try:
            from PIL import Image, ImageFilter, ImageOps
            with Image.open(self.root / str(entry.get("path") or "")) as im:
                if not ("A" in im.getbands() or "transparency" in im.info):
                    return None
                alpha = im.convert("RGBA").getchannel("A")
        except (OSError, ValueError):
            return None
        w4, h4 = max(1, round(f["w"] / 4)), max(1, round(f["h"] / 4))
        alpha = alpha.resize((w4, h4))
        if flip:
            alpha = ImageOps.mirror(alpha)
        cx, cy, r = (f["disc"][0] - f["left"]) / 4, (f["disc"][1] - f["top"]) / 4, f["disc"][2] / 4
        k = max(1, round(HALO_NEAR * r))
        pad = k + 1
        solid = Image.new("L", (w4 + 2 * pad, h4 + 2 * pad), 0)
        solid.paste(alpha.point(lambda v: 255 if v >= 128 else 0), (pad, pad))
        s = solid.load()
        # the head and hat only: across a little more than the head, down to the cheeks
        i0, i1 = max(0, int(cx - 1.8 * r) + pad), min(solid.width, int(cx + 1.8 * r) + pad + 1)
        j1 = min(solid.height, int(cy + 0.5 * r) + pad + 1)
        # each band point with its distance from the outline, in quarter px (grown one pixel at a time)
        dist: dict[tuple, int] = {}
        grown = solid
        for m in range(1, k + 1):
            grown = grown.filter(ImageFilter.MaxFilter(3))
            g = grown.load()
            for j in range(j1):
                for i in range(i0, i1):
                    if g[i, j] and not s[i, j] and (i, j) not in dist:
                        dist[(i, j)] = m
        pts = [(i - pad, j - pad, m) for (i, j), m in dist.items()]
        inner = [(i - pad, j - pad) for j in range(j1) for i in range(i0, i1) if s[i, j]]
        # how far the rim the film draws reaches out from the outline (drawn.tsx HALO_RIM, two passes)
        reach = max(1, round(2 * HALO_RIM * f["h"] / 4))
        sway = math.sin(math.radians(SWAY_DEG)) * max(0.0, self.floor - f["disc"][1])
        cache[key] = (pts, cx, cy, r, inner, reach, sway)
        return cache[key]

    def _band_at(self, cast: str, pose: str, x: float, flip: bool, size: float):
        """The head's band placed on the canvas: (points as (i, j, px from the outline) in quarter-canvas px, the disc's
        middle, its radius, the points inside the head and hat, the rim's reach, the head's sway in canvas px); None
        when undrawn."""
        band = self._head_band(cast, pose, flip, size)
        if band is None:
            return None
        f = self.figure(cast, pose, x, flip, size)
        ox, oy = f["left"] / 4, f["top"] / 4
        return ([(int(ox + dx), int(oy + dy), m) for dx, dy, m in band[0]], (ox + band[1], oy + band[2]), band[3],
                [(int(ox + dx), int(oy + dy)) for dx, dy in band[4]], band[5], band[6])

    def head_busy(self, sset: dict | None, cast: str, pose: str, x: float, flip: bool, size: float,
                  inside: bool = False) -> float:
        """How busy the wall is right around a head (and its hat): the share of a band just outside their outline where
        the plate draws an edge. A line or a coloured shape there merges with the outline; behind the head it is
        hidden. With inside, a head standing on a drawn thing (a dome, a lamp behind the face) counts as busy too."""
        edges = self._plate_edges(sset["plate"], bool(sset.get("flip"))) if sset else None
        placed = self._band_at(cast, pose, x, flip, size) if edges is not None else None
        if placed is None:
            return 0.0
        px, W, H = edges.load(), edges.width, edges.height

        def share(pts) -> float:
            hit = n = 0
            for i, j, *_ in pts:
                if 0 <= i < W and 0 <= j < H:
                    n += 1
                    hit += px[i, j] >= HALO_EDGE
            return hit / n if n else 0.0
        band = share(placed[0])
        return max(band, HALO_INSIDE * share(placed[3])) if inside else band

    def _wall_busy(self, sset: dict | None, x0: float, y0: float, x1: float, y1: float) -> float:
        """The share of a canvas box where the plate draws an edge or a coloured shape."""
        edges = self._plate_edges(sset["plate"], bool(sset.get("flip"))) if sset and sset.get("plate") else None
        if edges is None:
            return 0.0
        box = [max(0, int(x0 / 4)), max(0, int(y0 / 4)), min(edges.width, int(x1 / 4) + 1),
               min(edges.height, int(y1 / 4) + 1)]
        if box[2] <= box[0] or box[3] <= box[1]:
            return 0.0
        hist = edges.crop(box).histogram()
        return sum(hist[HALO_EDGE:]) / max(1, sum(hist))

    def _sectors(self, placed, rgb, paper: str) -> dict[int, tuple[bool, float, str | None]]:
        """Per sector of a placed band: whether line work meets the outline there, how far out it reaches (head radii)
        and the one plain colour right by the outline, within the rim's reach (None when mixed)."""
        pr, pg, pb = (int(paper[i:i + 2], 16) for i in (1, 3, 5))
        lum0 = 0.3 * pr + 0.59 * pg + 0.11 * pb
        px, W, H = rgb.load(), rgb.width, rgb.height
        (cx, cy), r, step, rim = placed[1], placed[2], 360 / HALO_SECTORS, placed[4]
        seen: dict[int, list] = {}
        for i, j, m in placed[0]:
            if not (0 <= i < W and 0 <= j < H):
                continue
            a = math.degrees(math.atan2(i + 0.5 - cx, cy - j - 0.5)) % 360
            seen.setdefault(int(a // step) % HALO_SECTORS, []).append(
                (px[i, j], math.hypot(i + 0.5 - cx, j + 0.5 - cy) / max(r, 1e-6), m))
        out = {}
        for sec, cols in seen.items():
            ink, rest, reach = 0, [], 0.0
            for c, d, m in cols:
                lum, chroma = 0.3 * c[0] + 0.59 * c[1] + 0.11 * c[2], max(c) - min(c)
                if max(c) < HALO_INK or (chroma < 40 and lum < lum0 - HALO_INK):
                    ink += 1
                    reach = max(reach, d)
                else:
                    rest.append((c, m))
            lines = ink >= max(2, 0.04 * len(cols))
            # the colour the rim lies on: only what is within its reach of the outline (or the nearest there is)
            near = min((m for _, m in rest), default=None)
            cs = [c for c, m in rest if near is not None and m <= max(rim, near)]
            col = None
            if cs:
                plain = [c for c in cs if max(abs(c[0] - pr), abs(c[1] - pg), abs(c[2] - pb)) <= HALO_FILL
                         or _shade_of(c, (pr, pg, pb))]
                if len(plain) >= 0.85 * len(cs):
                    col = paper.lower()
                else:
                    mid = tuple(sorted(c[k] for c in cs)[len(cs) // 2] for k in range(3))
                    if sum(max(abs(c[k] - mid[k]) for k in range(3)) <= 40 or _shade_of(c, mid)
                           for c in cs) >= 0.85 * len(cs):
                        col = "#%02x%02x%02x" % mid
            out[sec] = (lines, reach, col)
        return out

    def head_rims(self, sset: dict | None, cast: str, pose: str, x: float, flip: bool,
                  size: float) -> dict[int, tuple[str, float]]:
        """Where a rim helps a head: the sectors of its band (0 at the top, clockwise, on the unmirrored drawing) where
        the plate's line work meets the outline, with the one plain colour right by the outline as the head sways and
        how far out (in head radii) the line work reaches. A sector without lines, or whose colour by the outline is
        mixed or changes as the head sways, gets none: a rim there would only wash the wall."""
        got = self._plate_rgb(sset["plate"], bool(sset.get("flip"))) if sset else None
        placed = self._band_at(cast, pose, x, flip, size) if got is not None else None
        if placed is None:
            return {}
        rgb, paper = got
        sway = placed[5]
        seen = [self._sectors(placed if dx == 0 else self._band_at(cast, pose, x + dx, flip, size), rgb, paper)
                for dx in (0.0, -sway, sway)]
        out = {}
        for sec, (lines, reach, col) in seen[0].items():
            if col is None or not any(s.get(sec, (False,))[0] for s in seen):
                continue
            if all(s.get(sec, (0, 0, None))[2] is not None and _near_col(s[sec][2], col) for s in seen[1:]):
                out[(HALO_SECTORS - 1 - sec) if flip else sec] = (col, max(s.get(sec, (0, 0.0))[1] for s in seen))
        return out

    def _rims(self, sset: dict | None, p: dict, pose: str) -> tuple[list[dict], float]:
        """A pose's rims over every beat it holds: one per colour, its arcs in degrees on the unmirrored drawing (a
        sector two beats see in different colours gets none), and how far out the line work they cut reaches, in head
        radii."""
        secs: dict[int, str | None] = {}
        reach = 0.0
        for b in p["beats"]:
            if b["pose"] != pose:
                continue
            x = self.x_at(p, b["t"] + 1e-6)
            for sec, (col, d) in self.head_rims(sset, p["cast"], pose, x, b["flip"], p["size"]).items():
                secs[sec] = col if secs.get(sec, col) == col else None
                reach = max(reach, d)
        groups: dict[str, list] = {}
        for sec in sorted(s for s, c in secs.items() if c):
            col = next((g for g in groups if max(abs(int(g[k:k + 2], 16) - int(secs[sec][k:k + 2], 16))
                                                 for k in (1, 3, 5)) <= 24), secs[sec])
            groups.setdefault(col, []).append(sec)
        step, out = 360 / HALO_SECTORS, []
        for col, ss in groups.items():
            arcs: list[list[float]] = []
            for sec in ss:
                if arcs and abs(arcs[-1][1] - sec * step) < 1e-6:
                    arcs[-1][1] = (sec + 1) * step
                else:
                    arcs.append([sec * step, (sec + 1) * step])
            if len(arcs) > 1 and arcs[0][0] == 0 and arcs[-1][1] == 360:
                arcs[0][0] = arcs.pop()[0] - 360
            out.append({"color": col, "arcs": [[_r(a, 1), _r(b, 1)] for a, b in arcs]})
        return out, reach

    def _busy_poses(self, sset: dict | None, p: dict) -> set[str]:
        """The poses whose head stands over a busy wall at any of their beats (a walk never gets a halo)."""
        out = set()
        for b in p["beats"]:
            if b["pose"] in out or not self.picture(f"{p['cast']}_{b['pose']}"):
                continue
            x = self.x_at(p, b["t"] + 1e-6)
            if self.head_busy(sset, p["cast"], b["pose"], x, b["flip"], p["size"]) > HALO_BUSY:
                out.add(b["pose"])
        return out

    def _halo(self, cast: str, pose: str, reach: float = 0.0) -> list[float] | None:
        """A head's halo on its own drawing, unmirrored: [x, y, r] as shares of the picture (r of its height), out to
        the line work its rims cut (a hat held up above the head)."""
        pic = self.picture(f"{cast}_{pose}")
        disc = (pic or {}).get("disc")
        if not disc:
            return None
        return [disc[0], disc[1], round(min(HALO_FAR, max(HALO_R, reach + 0.15)) * disc[2], 4)]

    def _ground(self, sset: dict | None, bare: bool) -> dict | None:
        """Where the stage lays its own ground (a tint from y to the bottom edge) and whether it washes the backdrop:
        a scene without a set, a plate whose floor or upper half came back blank, or one that ends above the bottom."""
        edge = self.floor - 0.06 * self.H
        if sset is None:
            return {"y": _r(edge), "wash": True, "edge": True} if bare else None
        fill = sset.get("fill")
        if not fill:
            return None
        rule, y, line = fill["rule"], None, False
        if fill["floor"] < rule["floor"]:
            # the plate's own floor line when it has one, else a drawn edge a little above the feet
            seen = fill["horizon"] * fill["plate_h"] if fill["horizon"] is not None else None
            y, line = (seen, False) if seen is not None and seen < self.floor else (edge, True)
        if fill["plate_h"] < self.H - 1 and (y is None or fill["plate_h"] < y):
            y, line = fill["plate_h"], True
        wash = fill["back"] < rule["back"]
        if y is None and not wash:
            return None
        return {"y": _r(y if y is not None else self.H), "wash": wash, "edge": line}

    # ---------------------------------------------------------- scenes (R4)
    def _scenes(self) -> list[tuple[float, float]] | None:
        starts = []
        for n, sc in enumerate(self.story.scenes):
            name = _scene_name(self.data, n)
            sc.id = sc.id or f"s{n + 1}"
            t = self.anchor(sc.start, "scene", f"{name} start")
            starts.append(t)
        ids = [sc.id for sc in self.story.scenes]
        for sid in {i for i in ids if ids.count(i) > 1}:
            self.err(f'two scenes are called "{sid}": give each scene its own id.')
        if any(t is None for t in starts):
            return None
        first = self.story.scenes[0]
        m = _ANCHOR.match(_fold(first.start)) if isinstance(first.start, str) else None
        if not (m and m.group(1) == "1" and not m.group(2) and m.group(3) is None and not m.group(5)):
            self.err(f'scene {first.id} must start at "1" (it starts at "{first.start}").')
        starts[0] = 0.0
        ok = True
        for n in range(1, len(starts)):
            a, b = self.story.scenes[n - 1], self.story.scenes[n]
            if starts[n] < starts[n - 1]:
                self.err(f'scene {b.id} (starts {_s(starts[n])} s at "{b.start}") starts before scene {a.id} '
                         f'({_s(starts[n - 1])} s at "{a.start}"): scenes play in order; move one start.')
                ok = False
        if not ok:
            return None
        spans = [(starts[n], starts[n + 1] if n + 1 < len(starts) else self.film_end) for n in range(len(starts))]
        for sc, (a, b) in zip(self.story.scenes, spans):
            if b - a < SCENE_MIN_S:
                self.err(f"scene {sc.id} is {b - a:.1f} s long; a scene needs {SCENE_MIN_S:g} s: merge it or move a "
                         "start.")
        return spans

    def inside(self, t: float | None, n: int, place: str, value, until: bool = False) -> float | None:
        """t held to scene n (R5)."""
        if t is None:
            return None
        a, b = self.spans[n]
        sc = self.story.scenes[n]
        if t < a - EARLY_S:
            self.err(f'{place} "{value}" is at {_s(t)} s, before scene {sc.id} starts ({_s(a)} s at "{sc.start}"): '
                     f"move it to the scene that holds it, or move {sc.id}'s start.")
            return None
        if (t > b + EARLY_S) if until else (t >= b):
            nxt = self.story.scenes[n + 1] if n + 1 < len(self.story.scenes) else None
            where = f', where {nxt.id} starts at "{nxt.start}"' if nxt else ""
            line = self.line_at(t).i
            fix = f"move it to the scene that holds line {line}, or move {nxt.id}'s start" if nxt else \
                "move it earlier"
            self.err(f'{place} "{value}" is at {_s(t)} s, after scene {sc.id} ends ({_s(b)} s{where}): {fix}.')
            return None
        return min(max(t, a), b)

    # ---------------------------------------------------------- one scene
    def _scene(self, n: int, sc: Scene) -> dict:
        a, b = self.spans[n]
        name = f"scene {sc.id}"
        out = {"id": sc.id, "at": a, "end": b, "set": None, "component": sc.component, "props": sc.props,
               "people": [], "items": [], "shots": [], "words": [], "marks": [], "sounds": [], "extra": [],
               "nods": sc.nods}
        if sc.set is not None:
            if sc.set not in self._sets:
                self.err(f'{name}: "{sc.set}" is not in sets ({", ".join(self.story.sets) or "none yet"}). Add it to '
                         "sets or use one of these.")
            else:
                out["set"] = self._sets[sc.set]
        elif sc.component is None and not sc.bare:
            have = ", ".join(self.story.sets) or "none yet"
            self.err(f'{name} has no "set": every scene happens somewhere, or the film shows empty paper. Give it '
                     f'"set": one of the sets ({have}), or add a place to sets with "what" (a sentence naming the '
                     'things in it). Only a scene meant to be bare writes "bare": true.')
        out["ground"] = self._ground(out["set"], sc.component is None and out["set"] is None)
        self.cur = out
        people = {}
        for key, on in sc.people.items():
            person = self._person(n, sc, key, on)
            if person:
                people[key] = person
        out["people"] = list(people.values())
        self._beats(n, sc, people)
        self._things(n, sc, people)
        self._shots(n, sc, people)
        self._never_empty(n, people)
        self._words(n, sc, people)
        self._marks(n, sc, people)
        for k, snd in enumerate(sc.sounds, 1):
            t = self.inside(self.anchor(snd.on, "word", f"{name} sound {k}"), n, f"{name} sound {k}", snd.on)
            if t is not None:
                out["sounds"].append({"sound": snd.sound, "t": t, "volume": snd.volume})
        for k, ex in enumerate(sc.extra, 1):
            place = f"{name} extra {k}"
            t0 = self.inside(self.anchor(ex.on, "word", place), n, place, ex.on) if ex.on is not None else a
            t1 = self.inside(self.anchor(ex.until, "word", place), n, place, ex.until, until=True) \
                if ex.until is not None else b
            props = self._component_props(ex.props, place)
            if t0 is not None and t1 is not None and props is not None:
                out["extra"].append({"component": ex.component, "t0": t0, "t1": max(t1, t0 + 1 / self.fps),
                                     "props": props, "place": place})
        if sc.component:
            out["props"] = self._component_props(sc.props, name) or {}
        return out

    def _component_props(self, props: dict, place: str) -> dict | None:
        """A component's props as the timeline reads them: "at" / "*_at" keys are anchors, "asset" / "*_asset" keys
        asset ids."""
        out, ok = dict(props), True
        for k, v in props.items():
            if k == "at" or k.endswith("_at"):
                if not isinstance(v, str) or not _ANCHOR.match(_fold(v)):
                    self.err(f'{place} props "{k}": {json.dumps(v, ensure_ascii=False)} is read as a time, because a '
                             f'key named "at" or ending in "_at" holds one: {GRAMMAR}; for a place, name the key '
                             f'otherwise, e.g. "slot".')
                    ok = False
                    continue
                t = self.anchor(v, "word", f"{place} props {k}")
                if t is None:
                    ok = False
                else:
                    out[k] = self.tstr(t)
            elif (k == "asset" or k.endswith("_asset")) and not (isinstance(v, str) and v in self.assets):
                self.err(f'{place} props "{k}": {json.dumps(v, ensure_ascii=False)} is read as an asset id, because a '
                         f'key named "asset" or ending in "_asset" holds one, and the project has no such picture; '
                         f'name the key otherwise or give an asset id.')
                ok = False
        return out if ok else None

    def _person(self, n: int, sc: Scene, key: str, on: OnStage) -> dict | None:
        name = f"scene {sc.id}"
        cast = key.split("#", 1)[0]
        if cast not in self.story.cast:
            self.err(f'{name}: "{cast}" is not in cast ({", ".join(self.story.cast) or "none yet"}). Add it to cast '
                     "or use one of these.")
            return None
        if "#" in key and not re.fullmatch(r"\d{1,2}", key.split("#", 1)[1]):
            self.err(f'{name} people "{key}": a second instance is written "{cast}#2".')
            return None
        person = self.story.cast[cast]
        x = self.slot_x(on.at, f"{name} {key}")
        if x is None:
            return None
        self.pose_ok(cast, on.pose, f"{name} {key}")
        a, b = self.spans[n]
        p = {"key": key, "cast": cast, "x": x, "size": on.size, "mirror": on.mirror, "idle": on.idle,
             "beats": [], "nods": [], "walks": [], "on": a, "off": None, "enter": None, "exit": None,
             "tag": on.tag, "crop": on.crop, "slot": on.at, "enter_on": on.enter.on if on.enter else None,
             "exit_on": on.exit.on if on.exit else None}
        flip = on.mirror
        if on.enter:
            place = f"{name} {key} enter"
            t = a if on.enter.on is None else self.inside(self.anchor(on.enter.on, "pose", place), n, place, on.enter.on)
            if t is not None:
                p["on"], p["enter"] = t, on.enter.by
                if on.enter.by == "walk":
                    side = on.enter.from_ or ("off_left" if x < self.W / 2 else "off_right")
                    x0 = OFF[side] * self.W
                    d = self.walk_s(x0, x, self.fig_h * person.size * on.size)
                    p["walks"].append({"kind": "enter", "t0": t, "t1": t + d, "x0": x0, "x1": x})
                    landed = t + d
                else:
                    landed = t + (MOVE_S["enter"] if on.enter.by == "drop" else 0)
                p["beats"].append({"t": landed, "pose": on.pose, "flip": flip, "start": True})
        else:
            p["beats"].append({"t": a, "pose": on.pose, "flip": flip, "start": True})
        if on.exit:
            place = f"{name} {key} exit"
            t = self.inside(self.anchor(on.exit.on, "pose", place), n, place, on.exit.on)
            if t is not None and t <= p["on"] + 1e-6:
                came = f'enters at {_s(p["on"])} s on "{on.enter.on}"' if on.enter and on.enter.on is not None else \
                    f"is on stage from the scene's start ({_s(p['on'])} s)"
                self.err(f'{place} "{on.exit.on}" is at {_s(t)} s, but {key} {came}: anchor the exit on a later word, '
                         "or the enter on an earlier one.")
                t = None
            if t is not None:
                p["exit"] = on.exit.by
                if on.exit.by == "walk":
                    side = on.exit.to or ("off_left" if x < self.W / 2 else "off_right")
                    p["exit_t"], p["exit_to"] = t, OFF[side] * self.W
                else:
                    p["off"] = t
        return p

    def on_stage(self, p: dict, t: float, place: str) -> bool:
        """Whether person p is on stage at t; an error naming their enter and exit words when not."""
        off = p["off"] if p["off"] is not None else p.get("exit_t", math.inf)
        if p["on"] - 1e-6 <= t < off:
            return True
        enter = f'enters on "{p["enter_on"]}" ({_s(p["on"])} s)' if p["enter_on"] is not None else \
            f"is there from {_s(p['on'])} s"
        leave = f', leaves on "{p["exit_on"]}" ({_s(off)} s)' if p["exit_on"] is not None and off < math.inf else ""
        self.err(f'{place} is at {_s(t)} s, when {p["key"]} is not on stage ({p["key"]} {enter}{leave}): anchor it '
                 f"while {p['key']} is there, or move the enter or exit.")
        return False

    def pose_ok(self, cast: str, pose: str | None, place: str) -> bool:
        if pose is None:
            return True
        poses = self.story.cast[cast].poses
        if pose not in poses:
            shown = ", ".join(poses[:8]) + (", ..." if len(poses) > 8 else "")
            self.err(f'{place}: {cast} pose "{pose}" is not in cast.{cast}.poses ({shown}): add it there, then draw it.')
            return False
        return True

    def walk_s(self, x0: float, x1: float, h: float) -> float:
        stride, step = 0.28 * h, 6
        frames = max(step, math.ceil(abs(x1 - x0) / max(1.0, stride)) * step)
        return frames / self.fps

    def _body_w(self, p: dict) -> float:
        """How wide a person is while walking: their step drawing, else a standing figure."""
        person = self.story.cast[p["cast"]]
        h = self.fig_h * person.size * p["size"]
        walk = [w for w in self.walk_drawings(p["cast"]) if self.picture(f"{p['cast']}_{w}")]
        return self.figure(p["cast"], walk[0], 0.0, False, p["size"])["w"] if walk else 0.35 * h

    def _others_seen(self, people: dict, p: dict, t: float, cut: dict) -> bool:
        """Whether someone besides p stands inside the frame of cut at t."""
        half = self.W / (2 * cut["z"])
        for q in people.values():
            if q is p or not (q["on"] <= t + 1e-6 and (q["off"] is None or q["off"] > t)
                              and t < q.get("exit_t", math.inf)):
                continue
            if abs(self.x_at(q, t) - cut["x"]) < half:
                return True
        return False

    def _never_empty(self, n: int, people: dict) -> None:
        """A picture never shows an empty room: someone who walks in alone is already partly inside the safe area on
        the first frame (mostly, in a short picture) and walks the rest of the way, and someone who walks out alone
        holds the pose, then walks at their own pace so the cut comes as they reach the safe area's edge."""
        a, b = self.spans[n]
        safe = self.profile.safe
        for p in people.values():
            bw = self._body_w(p)
            h = self.fig_h * self.story.cast[p["cast"]].size * p["size"]
            for w in p["walks"]:
                if w["kind"] != "enter":
                    continue
                cut = self._cut_at(w["t0"])
                if self._others_seen(people, p, w["t0"], cut):
                    continue
                long = b - w["t0"] >= 2.0
                # a longer picture has time for a real entrance: from half in, else from three quarters in
                inset = 0.0 if long else 0.25 * bw
                lo = cut["x"] + (safe.x - self.W / 2) / cut["z"] + inset
                hi = cut["x"] + (safe.x + safe.w - self.W / 2) / cut["z"] - inset
                x0 = max(w["x0"], lo) if w["x0"] < w["x1"] else min(w["x0"], hi)
                if (x0 - w["x1"]) * (w["x0"] - w["x1"]) <= 0:
                    continue                    # the mark itself is at the frame's edge: walking in stays as written
                # a shorter way in is still walked for a moment, not one hop
                d = max(self.walk_s(x0, w["x1"], h), min(ENTER_LONG_S if long else ENTER_MIN_S, (b - w["t0"]) / 2))
                start = next((bt for bt in p["beats"] if bt.get("start") and abs(bt["t"] - w["t1"]) < 1e-6), None)
                w["x0"], w["t1"] = x0, w["t0"] + d
                if start is not None:
                    start["t"] = w["t1"]
            if "exit_t" not in p:
                continue
            t = p["exit_t"]
            cut = self._cut_at(b - 1e-3)
            if self._others_seen(people, p, max(t, b - 1e-3), cut):
                continue
            x, to = self.x_at(p, t), p["exit_to"]
            # mostly in: the centre a quarter body short of the safe area's edge it walks to
            edge = safe.x + safe.w if to > x else safe.x
            limit = cut["x"] + (edge - self.W / 2) / cut["z"] - math.copysign(0.25 * bw, to - x)
            if (limit - x) * (to - x) <= 0:
                continue
            # at their own pace, never stretched into a slide: the pose holds until the walk ends on the cut
            d = self.walk_s(x, limit, h)
            if t + d < b - 1e-6:
                p["exit_t"], p["exit_to"], p["exit_d"] = b - d, limit, d

    def _beats(self, n: int, sc: Scene, people: dict) -> None:
        name = f"scene {sc.id}"
        for k, bt in enumerate(sc.beats, 1):
            place = f"{name} beat {k}"
            if bt.who not in sc.people:
                self.err(f'{place}: "{bt.who}" is not in this scene\'s people ({", ".join(sc.people) or "none"}): add '
                         "it to people or use one of these.")
                continue
            p = people.get(bt.who)
            if p is None:
                continue
            if bt.nod is not None:
                t = self.inside(self.anchor(bt.nod, "pose", place), n, place, bt.nod)
                if t is not None and self.on_stage(p, t, f'{place} "{bt.nod}"'):
                    p["nods"].append({"t": t, "auto": False})
                continue
            if not self.pose_ok(p["cast"], bt.pose, place):
                continue
            t = self.inside(self.anchor(bt.on, "pose", place), n, place, bt.on)
            if t is None or not self.on_stage(p, t, f'{place} "{bt.on}"'):
                continue
            last = self._state(p, t)
            flip = bt.mirror if bt.mirror is not None else last["flip"]
            pose = bt.pose or last["pose"]
            if bt.walk is not None:
                x1 = self.slot_x(bt.walk, place)
                if x1 is None:
                    continue
                x0 = self.x_at(p, t)
                h = self.fig_h * self.story.cast[p["cast"]].size * p["size"]
                d = self.walk_s(x0, x1, h)
                p["walks"].append({"kind": "walk", "t0": t, "t1": t + d, "x0": x0, "x1": x1, "place": place,
                                   "target": bt.walk})
                p["beats"].append({"t": t + d, "pose": pose, "flip": flip, "walk": True})
            else:
                p["beats"].append({"t": t, "pose": pose, "flip": flip})
            p["beats"].sort(key=lambda b: b["t"])

    def _state(self, p: dict, t: float) -> dict:
        cur = p["beats"][0] if p["beats"] else {"pose": "", "flip": False}
        for b in p["beats"]:
            if b["t"] <= t + 1e-9:
                cur = b
        return cur

    def x_at(self, p: dict, t: float) -> float:
        x = p["x"]
        for w in sorted(p["walks"], key=lambda w: w["t0"]):
            if w["kind"] == "enter":
                x = w["x1"] if t >= w["t0"] else w["x0"]
            elif t >= w["t1"]:
                x = w["x1"]
            elif t >= w["t0"]:
                k = (t - w["t0"]) / max(1e-6, w["t1"] - w["t0"])
                return w["x0"] + (w["x1"] - w["x0"]) * k
        return x

    def fig_at(self, p: dict, t: float) -> dict:
        b = self._state(p, t)
        return self.figure(p["cast"], b["pose"], self.x_at(p, t), b["flip"], p["size"])

    def _over_head(self, people: dict, x: float, t: float, w: float, h: float,
                   framed: bool) -> tuple[float, tuple[float, float] | None]:
        """A thought bubble's bottom, its trail ending by the head of the nearest person on stage, the cloud kept
        inside the safe area; and that head's middle, which the trail points at."""
        near = [p for p in people.values()
                if p["on"] - 1e-6 <= t < (p["off"] if p["off"] is not None else p.get("exit_t", math.inf))]
        if not near:
            return self.floor - float(self.stage["levels"]["waist"]) * self.H, None
        box = self.fig_at(min(near, key=lambda p: abs(self.x_at(p, t) - x)), t)["headbox"]
        _, above, below = frame_reach(w, h) if framed else (0.0, 0.0, 0.0)
        mid = ((box[0] + box[2]) / 2, (box[1] + box[3]) / 2)
        return max(mid[1] - below, self.profile.safe.y + h + above), mid

    # ---------------------------------------------------------- things
    def _things(self, n: int, sc: Scene, people: dict) -> None:
        name = f"scene {sc.id}"
        items: list[dict] = self.cur["items"]
        for k, th in enumerate(sc.things, 1):
            place = f"{name} thing {k}"
            if th.prop not in self.story.props:
                self.err(f'{place}: "{th.prop}" is not in props ({", ".join(self.story.props) or "none yet"}). Add it '
                         "to props or use one of these.")
                continue
            t = self.inside(self.anchor(th.on, "word", place), n, place, th.on)
            if t is None:
                continue
            every = self.seconds(th.every, place) if th.every is not None else None
            if th.every is not None and every is None:
                continue
            prop = self.story.props[th.prop]
            aid = prop.asset or th.prop
            pic = self.picture(aid)
            w = prop.w * self.W
            aspect = pic["h"] / pic["w"] if pic else 1.0
            shelves = [f for f in self.furniture_of(sc) if f["kind"] == "shelf" and f["rows_y"]]
            if th.do == "pile" and th.arrange == "shelves" and shelves:
                # n copies are shrunk to fit the shelves: per row across, and under the board above
                per = math.ceil(th.n / sum(len(f["rows_y"]) for f in shelves))
                across = min((f["x1"] - f["x0"]) / (per * 1.05) for f in shelves)
                gaps = [abs(b - a) for f in shelves for a, b in zip(f["rows_y"], f["rows_y"][1:])]
                tall = 0.9 * (min(gaps) if gaps else float(self.stage["levels"]["shelf_gap"]) * self.H)
                w = min(w, across, tall / aspect)
            h = w * aspect
            live = [it for it in items if it["prop"] == th.prop and (it["leave"] is None or it["leave"] > t)
                    and it["t"] <= t + 1e-9]
            holder = None
            if th.from_ is not None:
                if th.from_ not in people:
                    self.err(f'{place}: "from" "{th.from_}" is not in this scene\'s people '
                             f'({", ".join(people) or "none"}).')
                    continue
                if not self.on_stage(people[th.from_], t, f'{place} "from" {th.from_} on "{th.on}"'):
                    continue
                holder = self.fig_at(people[th.from_], t)
            byset = {"appear": ("pop", "drop", "grow", "none"), "drop": ("drop",), "pile": ("pop", "drop", "grow"),
                     "leave": ("poof", "shrink", "cut", "off_left", "off_right")}
            if th.by is not None and th.do in byset and th.by not in byset[th.do]:
                self.err(f'{place} "by": "{th.by}" is not allowed for {th.do}; write one of '
                         f'{", ".join(byset[th.do])}.')
                continue
            if th.do in ("appear", "drop", "pile"):
                x = self.slot_x(th.at if th.at is not None else "middle", place)
                if x is None:
                    continue
                aim = None
                if th.y is not None:
                    y = th.y * self.H + h / 2       # a spot of the plate: its middle at that height
                elif th.level == "head" and (prop.frame == "bubble" or prop.bubble) and people:
                    y, aim = self._over_head(people, x, t, w, h, prop.frame == "bubble")
                    # the cloud round the picture stays inside the safe width, as its top does
                    side = frame_reach(w, h)[0] if prop.frame == "bubble" else 0.0
                    safe = self.profile.safe
                    lo, hi = safe.x + w / 2 + side, safe.x + safe.w - w / 2 - side
                    if lo <= hi:
                        x = min(max(x, lo), hi)
                elif holder is not None and th.level is None:
                    x, y = self._held(holder, w, h)
                else:
                    y = self.level_y(th.level, x, sc, place, holder)
                if y is None:
                    continue
                by = th.by or ("drop" if th.do == "drop" else "pop")
                spots = self._spots(th, x, y, w, h, sc, items, t) if th.do == "pile" else \
                    [self._on_stack(items, th.prop, x, y, h, t)]
                step = every if every is not None else (0.12 if th.do == "pile" else 0)
                end = self.spans[n][1]
                last = t + (len(spots) - 1) * step
                if len(spots) > 1 and last >= end - 1e-6:
                    fits = (end - t) / (len(spots) - 1) * 0.95
                    many = int((end - t) / step - 1e-9) + 1 if step > 0 else len(spots)
                    fix = f'"every" at most {math.floor(fits * 100) / 100:g}' if fits >= EVERY_S[0] else ""
                    fix += (" or " if fix else "") + f'"n" at most {many}' if many >= 1 else ""
                    self.err(f'{place}: the last of {len(spots)} copies lands at {_s(last)} s, after scene {sc.id} '
                             f"ends ({_s(end)} s), so it never shows: give {fix}, or start the pile on an earlier "
                             "word.")
                    continue
                level = "shelf" if th.do == "pile" and th.arrange == "shelves" else \
                    th.level or ("hand" if holder is not None else "floor")
                for j, (sx, sy) in enumerate(spots):
                    it = self._item(th.prop, aid, w, h, sx, sy, t + j * step, by, level, len(items))
                    it["aim"] = aim
                    it["pile"] = th.arrange if th.do == "pile" else None
                    it["place"] = place
                    it["holder"] = th.from_ if holder is not None and th.level is None else None
                    items.append(it)
            elif th.do in ("toss", "hand"):
                if th.do == "hand":
                    if th.to is None or th.to not in people or (th.from_ is None and not live):
                        self.err(f'{place}: "hand" goes to a person: give "to" (one of this scene\'s people: '
                                 f'{", ".join(people) or "none"}) and "from" when the prop is not on stage yet.')
                        continue
                    if not self.on_stage(people[th.to], t + MOVE_S["hand"], f'{place} "to" {th.to} on "{th.on}"'):
                        continue
                    end = self._held(self.fig_at(people[th.to], t + MOVE_S["hand"]), w, h)
                    level = "hand"
                else:
                    tx = self.slot_x(th.to if th.to is not None else "middle", place)
                    if tx is None:
                        continue
                    ty = self.level_y(th.level, tx, sc, place)
                    if ty is None:
                        continue
                    end = self._on_stack(items, th.prop, tx, ty, h, t)
                    level = th.level or "floor"
                if live:
                    it = live[-1]
                    start = self.pos_at(it, t)
                elif holder is not None:
                    start = self._held(holder, w, h)
                    it = self._item(th.prop, aid, w, h, start[0], start[1], t, "none", "hand", len(items))
                    it["holder"] = th.from_
                    items.append(it)
                else:
                    self.err(f'{place}: "{th.prop}" is not on stage yet: "appear" it first, or {th.do} it "from" a '
                             "person.")
                    continue
                it.setdefault("place", place)
                # a thing that stays in the same hand follows it flat; only a handover arcs
                same = th.do == "hand" and it.get("holder") == th.to
                it["moves"].append({"do": th.do, "t0": t, "t1": t + MOVE_S[th.do], "from": list(start),
                                    "to": list(end), "place": place, "lift": 0.0 if same else None})
                it["holder"] = th.to if th.do == "hand" else None
                it["level"] = level
                # one layer for the item's life: a thing ever held stays in front, or the handover hides behind bodies
                it["front"] = it["front"] or level in FRONT_LEVELS
            elif th.do in ("leave", "tip"):
                if not live:
                    self.err(f'{place}: no "{th.prop}" is on stage at {_s(t)} s to {th.do}: "appear" it first.')
                    continue
                if th.do == "tip":
                    it = live[-1]
                    p0 = self.pos_at(it, t)
                    it["moves"].append({"do": "tip", "t0": t, "t1": t + MOVE_S["tip"], "from": list(p0),
                                        "to": list(p0)})
                else:
                    by = th.by or "poof"
                    for j, it in enumerate(reversed(live)):
                        it["leave"] = t + (j * every if every else 0)
                        it["leave_by"] = by
        for it in items:
            it["moves"].sort(key=lambda m: m["t0"])

    def _held(self, fig: dict, w: float, h: float) -> tuple[float, float]:
        """Where a held thing stands (its bottom centre): at the hand, but never over the holder's face: a thing that
        would reach the head hangs from the chin down instead."""
        x, y = fig["hand"]
        x0, y0, x1, y1 = fig["headbox"]
        if x - w / 2 < x1 and x + w / 2 > x0 and y - h < y1:
            y = min(self.floor, y1 + 0.06 * (y1 - y0) + h)
        return x, y

    def _item(self, prop, aid, w, h, x, y, t, by, level, k) -> dict:
        return {"id": f"{prop}_{k + 1}", "prop": prop, "asset": aid, "w": w, "h": h, "x": x, "y": y, "t": t,
                "by": by, "level": level, "front": level in FRONT_LEVELS, "moves": [], "leave": None,
                "leave_by": None, "pile": None}

    def pos_at(self, it: dict, t: float) -> tuple[float, float]:
        pos = (it["x"], it["y"])
        for m in it["moves"]:
            if t >= m["t1"]:
                pos = tuple(m["to"])
        return pos

    def _on_stack(self, items, prop, x, y, h, t) -> tuple[float, float]:
        below = [it for it in items if it["prop"] == prop and abs(self.pos_at(it, t)[0] - x) < 2
                 and (it["leave"] is None or it["leave"] > t)]
        return x, y - 0.92 * h * len(below)

    def _spots(self, th: Thing, x, y, w, h, sc, items, t) -> list[tuple[float, float]]:
        n = th.n
        if th.arrange == "stack":
            x0, y0 = self._on_stack(items, th.prop, x, y, h, t)
            return [(x0, y0 - 0.92 * h * j) for j in range(n)]
        if th.arrange == "row":
            gap = 1.05 * w
            return [(x + (j - (n - 1) / 2) * gap, y) for j in range(n)]
        if th.arrange == "scatter":
            rng = random.Random(f"{sc.id}:{th.prop}:{n}")
            return [(x + rng.uniform(-1.6, 1.6) * w, y - rng.uniform(0, 0.25) * h) for _ in range(n)]
        shelves = [f for f in self.furniture_of(sc) if f["kind"] == "shelf"]
        if th.arrange == "shelves" and shelves:
            out = []
            for f in shelves:
                per = max(1, int((f["x1"] - f["x0"]) // (1.05 * w)))
                for ry in f["rows_y"]:
                    for c in range(per):
                        if len(out) < n:
                            out.append((f["x0"] + (c + 0.5) * (f["x1"] - f["x0"]) / per, ry))
            while len(out) < n:
                out.append(out[-1] if out else (x, y))
            return out
        cols = max(1, math.ceil(math.sqrt(n)))
        return [(x + ((j % cols) - (cols - 1) / 2) * 1.05 * w, y - (j // cols) * 0.95 * h) for j in range(n)]

    # ---------------------------------------------------------- shots
    def _shots(self, n: int, sc: Scene, people: dict) -> None:
        name = f"scene {sc.id}"
        a, end = self.spans[n]
        wx, wy, wz = self._wide(people, a, end)
        cuts = [{"t": a, "x": wx, "y": wy, "z": wz, "kind": "wide", "start": True, "fill": True}]
        z_of = self.stage["shots"]
        for k, sh in enumerate(sc.shots, 1):
            place = f"{name} shot {k}"
            t = self.inside(self.anchor(sh.on, "shot", place), n, place, sh.on)
            if t is None:
                continue
            z = float(sh.zoom or z_of.get(sh.shot, 1.0))
            x, y = self.W / 2, self.H / 2
            thing = None
            if sh.shot != "wide" or sh.zoom:
                whom = sh.of if isinstance(sh.of, list) else [sh.of] if sh.of in people else None
                if whom is not None:
                    bad = [k for k in whom if k not in people]
                    if bad or not whom:
                        self.err(f'{place}: "of" {json.dumps(sh.of, ensure_ascii=False)} names people of this scene '
                                 f'({", ".join(people) or "none"}); '
                                 f'{", ".join(bad) or "the list is empty"} is not one.')
                        continue
                    if not all(self.on_stage(people[k], t, f"{place} of {k}") for k in whom):
                        continue
                    if not sh.zoom and sh.shot in SHOT_FILL:
                        # people standing small (a place sized for a tall thing) are framed as close as anyone else
                        tall = max(self.floor - self.fig_at(people[k], t)["head"] for k in whom)
                        z = max(z, min(SHOT_MAX_Z, SHOT_FILL[sh.shot] * self.H / max(1.0, tall)))
                    # two or more: each head wherever its poses take it while the shot lasts
                    boxes = [self.head_over(people[k], t) if len(whom) > 1 else self.fig_at(people[k], t)["headbox"]
                             for k in whom]
                    x, y, z = self._frame_heads(boxes, sh.shot, z)
                    # a head near the canvas edge: the frame cannot centre it, so it pulls back until it is whole
                    while z > 1.0:
                        fx, _ = self._fit(x, y, z)
                        half = self.W / (2 * z)
                        if all(fx - half + 4 <= b[0] and b[2] <= fx + half - 4 for b in boxes):
                            break
                        x, y, z = self._frame_heads(boxes, sh.shot, max(1.0, z * 0.92))
                    if len(whom) == 1 and sh.shot == "mid":
                        x = self._toward_thing(people[whom[0]], t, boxes[0], x, z)
                        y = self._thing_top(people[whom[0]], t, boxes[0], y, z)
                    if len(whom) == 1:
                        y, z = self._held_top(people[whom[0]], t, boxes[0], y, z)
                    x, y, z = self._clear_of(people, whom, boxes, sh.shot, t, x, y, z)
                elif sh.of is not None:
                    got = self._point_of(sh.of, t, people, place, shot=sh.shot)
                    if got is None:
                        continue
                    x, y = got
                    thing = self._thing_at(sh.of, t)
                    if thing is not None:
                        x, y, z = self._frame_thing(thing, t, z)
                elif sh.at is not None:
                    sx = self.slot_x(sh.at, place)
                    if sx is None:
                        continue
                    # a shot at a place frames the heads of the people standing in it
                    reach = 0.9 * self.W / z
                    heads = [f["headbox"] for f in (self.fig_at(p, t) for p in people.values()
                                                    if p["on"] <= t + 1e-6 and (p["off"] is None or p["off"] > t)
                                                    and t < p.get("exit_t", math.inf))
                             if abs((f["headbox"][0] + f["headbox"][2]) / 2 - sx) < reach]
                    if heads:
                        x, y, z = self._frame_heads(heads, sh.shot, z)
                    else:
                        x, y = sx, self.floor - 0.5 * self.fig_h
                else:
                    self.err(f'{place}: a {sh.shot} shot needs "of" (a person or a prop of the scene) or "at" (a slot).')
                    continue
            if sh.shot == "wide" and not sh.zoom:
                x, y, z = wx, wy, wz
            else:
                if z < 1.15 and thing is not None:
                    self.warn(f"{place}: {sh.of} stands too high or too tall to cut close on with a strip of floor "
                              "under it, so the shot plays almost wide: put it lower (a table or the floor), or make "
                              "it smaller.")
                elif z < 1.15:
                    self.warn(f"{place}: the heads it frames stand too far apart for a {sh.shot} shot, so it plays "
                              "almost wide: put the people on neighbouring slots, or cut close on one of them.")
                if not sh.zoom and z < wz:
                    # never wider than the scene's own wide frame
                    x, y, z = wx, wy, wz
            x, y = self._fit(x, y, z)
            cuts.append({"t": t, "x": x, "y": y, "z": z, "kind": sh.shot, "of": sh.of,
                         **({"fill": True} if sh.shot == "wide" and not sh.zoom else {})})
            if z > 1.0:
                cap = self.profile.captions
                for it in self.cur["items"]:
                    if it is thing or not (it["t"] <= t + 1e-6 and (it["leave"] is None or it["leave"] > t)):
                        continue
                    px, py = self.pos_at(it, t)
                    (a, top), (b, bot) = self._screen(cuts[-1], px - it["w"] / 2, py - it["h"]),                         self._screen(cuts[-1], px + it["w"] / 2, py)
                    if a < self.W and b > 0 and top < cap.y + cap.h and bot > cap.y + 0.25 * cap.h:
                        self.warn(f"{place}: the {sh.shot} shot lays the captions across {it['prop']}: stand it "
                                  "higher (a table or a wall) or further aside, or cut close on it instead.")
                        break
        cuts.sort(key=lambda c: c["t"])
        for i, c in enumerate(cuts):
            if c.pop("fill", False):
                # each wide shot comes as close as what it shows until the next cut
                nxt = next((d["t"] for d in cuts[i + 1:] if d["t"] > c["t"] + 1e-6), end)
                c["x"], c["y"], c["z"] = self._wide(people, c["t"], nxt)
        self.cur["shots"] = cuts

    def _moves(self, out: dict) -> None:
        """A shot held HOLD_MOVE_S or longer with no word up pushes in slowly toward the heads it shows: every head
        stays inside the safe area and every thing on stage on the canvas, or it does not move."""
        safe, cap, W, H = self.profile.safe, self.profile.captions, self.W, self.H
        cuts = sorted(out["shots"], key=lambda c: c["t"])
        for i, c in enumerate(cuts):
            u = next((d["t"] for d in cuts[i + 1:] if d["t"] > c["t"] + 1e-6), out["end"])
            if u - c["t"] < HOLD_MOVE_S - 1e-6 or c.get("move"):
                continue
            # words sit on the screen, not on the picture: a tag or label up would slide off its head or thing, and a
            # card or stamp up must stay clear of every head as the picture moves under it
            up = [w for w in out["words"] if w["t"] < u and (w.get("until") or out["end"]) > c["t"]
                  and not w.get("drop")]
            if any(w["kind"] not in ("card", "stamp", "note") or w.get("x") is None or w.get("y") is None
                   or not w.get("w") for w in up):
                continue
            times = [c["t"] + k * (u - c["t"]) / 4 for k in range(5)]
            heads = [self.fig_at(p, t)["headbox"] for p in out["people"] for t in times
                     if p["on"] <= t + 1e-6 and (p["off"] is None or p["off"] > t) and t < p.get("exit_t", math.inf)
                     and not any(w["t0"] - 1e-6 <= t < w["t1"] for w in p["walks"])]
            if not heads or len(heads) < len(times) * len({p["key"] for p in out["people"]
                                                            if p["on"] <= c["t"] + 1e-6}):
                continue                # someone comes or goes while it holds: their walk is the change
            items = []
            for it in out["items"]:
                for t in times:
                    if it["t"] <= t and (it["leave"] is None or it["leave"] > t):
                        px, py = self.pos_at(it, t)
                        items.append((px - it["w"] / 2, py - it["h"], px + it["w"] / 2, py))
            # a thing held up over a head is a thing shown too
            items += [(f["headbox"][0], f["top"], f["headbox"][2], f["headbox"][3]) for p in out["people"]
                      for t in times if p["on"] <= t + 1e-6 and (p["off"] is None or p["off"] > t)
                      and self.held_over(p["cast"], self._state(p, t).get("pose")) for f in [self.fig_at(p, t)]]
            hx = (min(h[0] for h in heads) + max(h[2] for h in heads)) / 2
            hy = (min(h[1] for h in heads) + max(h[3] for h in heads)) / 2
            for k in PUSH:
                z1 = min(SHOT_MAX_Z, c["z"] * k)
                x1, y1 = self._fit(c["x"] + (hx - c["x"]) * 0.25, c["y"] + (hy - c["y"]) * 0.25, z1)
                end = {"x": x1, "y": y1, "z": z1}
                ok = all(safe.x <= self._screen(end, h[0], h[1])[0] and self._screen(end, h[2], h[3])[0]
                         <= safe.x + safe.w and safe.y <= self._screen(end, h[0], h[1])[1]
                         and self._screen(end, h[2], h[3])[1] <= cap.y for h in heads)
                ok = ok and not any(self._screen(end, h[0], h[1])[0] < w["x"] + w["w"] / 2
                                    and w["x"] - w["w"] / 2 < self._screen(end, h[2], h[3])[0]
                                    and self._screen(end, h[0], h[1])[1] < w["y"] + w["h"] / 2
                                    and w["y"] - w["h"] / 2 < self._screen(end, h[2], h[3])[1]
                                    for w in up for h in heads)
                # a thing shown at the start stays whole on screen
                ok = ok and all(0 <= self._screen(end, b[0], b[1])[0] and self._screen(end, b[2], b[3])[0] <= W
                                and 0 <= self._screen(end, b[0], b[1])[1] for b in items
                                if 0 <= self._screen(c, b[0], b[1])[0] and self._screen(c, b[2], b[3])[0] <= W)
                if ok and (z1 > c["z"] + 1e-3 or abs(x1 - c["x"]) + abs(y1 - c["y"]) > 0.01 * W):
                    c["move"] = {"t1": u, "x": round(x1, 1), "y": round(y1, 1), "z": round(z1, 3)}
                    break

    def _marks_seen(self, out: dict) -> None:
        """A mark by a head that a closer shot would put past the frame's edge goes to the head's other side; when
        neither side is on screen it is left out with a warning, so it never counts as seen."""
        cuts = sorted(out["shots"], key=lambda c: c["t"])
        edge = MARK_EDGE * self.W
        keep = []
        for m in out["marks"]:
            if m["area"] or m.get("fx") is None:
                keep.append(m)
                continue
            t1 = m["until"] if m["until"] is not None else m["t"] + 1.0
            p = next((q for q in out.get("people", []) if q["key"] == m["of"]), None)
            # a cut or a new pose in its last moment: it ends there, so that moment's head and frame never drop it
            late = [u for u in [c["t"] for c in cuts] + [b["t"] for b in (p or {}).get("beats", [])]
                    if max(m["t"] + MARK_LATE, t1 - MARK_LATE) < u < t1 - 1e-6]
            if late:
                t1 = m["until"] = min(late)
            # every framing on screen while it is up: the cut in force, later cuts, and where a push ends
            seen = [self._cut_at(m["t"], out)] + [c for c in cuts if m["t"] < c["t"] < t1]
            seen += [c["move"] for c in seen if c.get("move")]

            def on(x: float) -> bool:
                # the mark's own half width as the shot scales it, not only its centre
                return all(max(edge, MARK_HALF * m["r"] * c["z"]) <= self._screen(c, x, m["y"])[0]
                           <= self.W - max(edge, MARK_HALF * m["r"] * c["z"]) for c in seen)
            # its own side, the other side, then a little nearer the head on either (a close shot)
            d = m["x"] - m["fx"]
            # a drop or a vein never comes nearer: it would lie on the face
            ks = (1, -1) if m["mark"] in BESIDE_MARKS else (1, -1, 0.85, -0.85, 0.7, -0.7)
            x = next((m["fx"] + k * d for k in ks if on(m["fx"] + k * d)), None)
            if x is not None:
                m["x"] = x
            if x is not None and (p is None or self._mark_clear(m, p, t1, seen)):
                keep.append(m)
            else:
                self.warn(f'scene {out["id"]}: the {m["mark"]} mark of {m["of"]} at {_s(m["t"])} s has no room on '
                          "screen in the shot then that keeps it off the head, so it is left out.")
        out["marks"] = keep

    def _mark_clear(self, m: dict, p: dict, t1: float, seen: list[dict]) -> bool:
        """A mark by a head keeps clear of it (and the hair above it) while it is up, in every framing: lifted over
        it, else moved beside it, else drawn smaller; False when none of these fits on screen."""
        kind = MARK_BODY.get(m["mark"])
        if kind is None:
            return True
        (l, t, r_, b), rise = kind
        hb = self.head_over(p, m["t"], max(0.1, t1 - m["t"]))
        hh = hb[3] - hb[1]
        head = (hb[0] - 0.04 * hh, hb[1] - 0.12 * hh, hb[2] + 0.04 * hh, hb[3])
        edge = MARK_EDGE * self.W

        def box(x: float, y: float, r: float) -> tuple:
            return x + l * r, y + t * r - rise, x + r_ * r, y + b * r

        def clear(bx: tuple) -> bool:
            return bx[2] <= head[0] or bx[0] >= head[2] or bx[3] <= head[1] or bx[1] >= head[3]

        def shown(bx: tuple) -> bool:
            return all(edge <= self._screen(c, bx[0], bx[1])[0] and self._screen(c, bx[2], bx[3])[0] <= self.W - edge
                       and self._screen(c, 0, bx[1])[1] >= 0.01 * self.H for c in seen)
        def rain(bx: tuple, y: float, r: float) -> None:
            if m["mark"] == "gloom" and bx[0] < head[2] and bx[2] > head[0]:
                # its rain stops over the head, not across the face
                m["reach"] = max(0.1 * r, head[1] - (y - 0.28 * r))
        if clear(box(m["x"], m["y"], m["r"])):
            rain(box(m["x"], m["y"], m["r"]), m["y"], m["r"])
            return True
        gap = 0.04 * hh
        facing = 1 if m["x"] >= m["fx"] else -1
        for k in MARK_SHRINK:
            r = m["r"] * k
            # over the head, then beside it on its own side, then the other; a drop or a vein only beside it
            over = [(m["fx"], head[1] - gap - b * r)] if m["mark"] not in BESIDE_MARKS + ("resolve",) else []
            side = [(head[2] + gap - l * r if s > 0 else head[0] - gap - r_ * r, m["y"]) for s in (facing, -facing)]
            for x, y in over + side:
                bx = box(x, y, r)
                if clear(bx) and shown(bx):
                    m.update(x=x, y=y, r=r)
                    rain(bx, y, r)
                    return True
        return False

    def _wide(self, people: dict, a: float, b: float) -> tuple[float, float, float]:
        """A wide frame for the span a..b of a scene: the whole canvas, or closer when its people stand small (a place
        sized for a tall thing): feet stay on the floor line over the captions, every top under the safe top, heads
        inside the safe width and bodies on the canvas through the span."""
        W, H, safe = self.W, self.H, self.profile.safe
        whole = (W / 2, H / 2, 1.0)
        # a pose that leads the next cut by a moment belongs to that cut
        b = max(a, b - 0.12)
        times = sorted({a, *(a + k * 0.5 for k in range(int((b - a) / 0.5) + 1)),
                        *(bt["t"] for p in people.values() for bt in p["beats"] if a <= bt["t"] < b)})
        tall, top, x0, x1, hx0, hx1 = 0.0, math.inf, math.inf, -math.inf, math.inf, -math.inf
        for t in times:
            for p in people.values():
                if not (p["on"] <= t + 1e-6 and (p["off"] is None or p["off"] > t) and t < p.get("exit_t", math.inf)
                        and not any(w["t0"] - 1e-6 <= t < w["t1"] for w in p["walks"])):
                    continue
                f = self.fig_at(p, t)
                tall = max(tall, self.floor - f["head"])         # as seen: head top to feet
                hb = f["headbox"]
                if p.get("crop"):
                    # the thing drawn with them may run off: the frame holds the head and the body under it
                    reach = hb[2] - hb[0]
                    top, x0, x1 = min(top, f["head"]), min(x0, hb[0] - reach), max(x1, hb[2] + reach)
                else:
                    top, x0, x1 = min(top, f["top"], f["head"]), min(x0, f["left"]), max(x1, f["right"])
                hx0, hx1 = min(hx0, hb[0]), max(hx1, hb[2])
            for it in self.cur["items"]:
                if it["t"] <= t + 1e-6 and (it["leave"] is None or it["leave"] > t):
                    px, py = self.pos_at(it, t)
                    top, x0, x1 = min(top, py - it["h"]), min(x0, px - it["w"] / 2), max(x1, px + it["w"] / 2)
        if tall <= 0 or tall >= WIDE_FILL * H or top >= self.floor:
            return whole
        m = 0.01 * H
        z = min(WIDE_MAX_Z, WIDE_FILL * H / tall, (self.floor - safe.y - m) / (self.floor - top),
                W / max(1.0, x1 - x0), safe.w / max(1.0, hx1 - hx0))
        while z >= WIDE_MIN_Z:
            # the floor line keeps its place on screen, so feet never come down onto the captions
            x, y = self._fit((x0 + x1) / 2, self.floor - (self.floor - H / 2) / z, z)
            half = W / (2 * z)
            if x - half <= x0 + 1 and x1 - 1 <= x + half and \
                    safe.x <= (hx0 - x) * z + W / 2 and (hx1 - x) * z + W / 2 <= safe.x + safe.w:
                return x, y, round(z, 3)
            z *= 0.96
        return whole

    def _toward_thing(self, p: dict, t: float, hb: tuple, x: float, z: float) -> float:
        """A mid shot of one person drawn with a thing beside them (a block, a statue) takes in the thing's nearest
        part: the head moves off the middle, away from the thing, and keeps half its width inside the frame."""
        person = self.story.cast.get(p["cast"])
        if person is None or self._state(p, t).get("pose") not in person.beside:
            return x
        f = self.fig_at(p, t)
        hx, hw = (hb[0] + hb[2]) / 2, hb[2] - hb[0]
        side = 1 if f["right"] - hx > hx - f["left"] else -1
        half = self.W / (2 * z)
        return hx + side * min(TOWARD_THING * 2 * half, max(0.0, half - hw))

    def _thing_top(self, p: dict, t: float, hb: tuple, y: float, z: float) -> float:
        """A mid shot of one person beside a thing shown whole frames the thing's top (a statue's head), not its
        base: the frame rises until the top is in, as long as the head stays in its upper THING_TOP_HEAD."""
        person = self.story.cast.get(p["cast"])
        if p.get("crop") or person is None or self._state(p, t).get("pose") not in person.beside:
            return y
        top = self.fig_at(p, t)["top"]
        half = self.H / (2 * z)
        if top >= y - half:
            return y
        return min(y, max(top - 0.02 * self.H / z + half, hb[3] - (2 * THING_TOP_HEAD - 1) * half))

    def _held_top(self, p: dict, t: float, hb: tuple, y: float, z: float) -> tuple[float, float]:
        """A shot of one person holding a thing up over the head shows the thing whole, under the safe top: the frame
        rises to it while the head stays in its upper THING_TOP_HEAD, else it pulls back until both fit."""
        if not self.held_over(p["cast"], self._state(p, t).get("pose")):
            return y, z
        top = self.fig_at(p, t)["top"]
        while True:
            half = self.H / (2 * z)
            y2 = min(y, top - max(self.profile.safe.y, 0.02 * self.H) / z + half)
            if z <= 1.0 or hb[3] <= y2 - half + 2 * half * THING_TOP_HEAD:
                return y2, z
            z = max(1.0, z * 0.92)

    def head_over(self, p: dict, t: float, span: float = 2.5) -> tuple:
        """Where a head is through the poses it takes while a shot lasts: the box around all of them."""
        times = [t] + [b["t"] for b in p["beats"] if t < b["t"] < t + span]
        off = p["off"] if p["off"] is not None else p.get("exit_t", math.inf)
        boxes = [self.fig_at(p, u)["headbox"] for u in times if p["on"] - 1e-6 <= u < off]
        boxes = boxes or [self.fig_at(p, t)["headbox"]]
        return (min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes))

    def _clear_of(self, people, whom, boxes, shot, t, x, y, z) -> tuple[float, float, float]:
        """A shot of some people never cuts through the head of another: the frame slides past that head, else
        takes it in whole."""
        others = [self.head_over(p, t) for k, p in people.items() if k not in whom
                  and p["on"] <= t + 1e-6 and (p["off"] is None or p["off"] > t) and t < p.get("exit_t", math.inf)]
        for _ in range(8):
            fx, _ = self._fit(x, y, z)
            half = self.W / (2 * z)
            cut = [b for b in others if b[0] < fx - half < b[2] or b[0] < fx + half < b[2]]
            if not cut or z <= 1.0:
                break
            b = cut[0]
            nx = b[2] + half + 4 if (b[0] + b[2]) / 2 < fx else b[0] - half - 4
            if all(nx - half + 4 <= h[0] and h[2] <= nx + half - 4 for h in boxes) and \
                    abs(self._fit(nx, y, z)[0] - nx) < 1:
                x = nx
                continue
            boxes = boxes + [b]
            x, y, z = self._frame_heads(boxes, shot, z)
            if z < 1.2:
                # taking everyone in leaves no real close-up: the wide picture shows them all whole
                return self.W / 2, self.H / 2, 1.0
        return x, y, z

    def _frame_heads(self, heads: list[tuple], shot: str, z: float) -> tuple[float, float, float]:
        """A shot of people: every head whole inside the frame with a margin, the heads centred across and in the
        upper third (close) or upper quarter (mid); the zoom drops until they fit."""
        x0, y0 = min(h[0] for h in heads), min(h[1] for h in heads)
        x1, y1 = max(h[2] for h in heads), max(h[3] for h in heads)
        hh = max(h[3] - h[1] for h in heads)
        m = 0.35 * hh
        # two heads side by side fill the safe width, as a good film's two-shot does; one head keeps air round it
        mx = TWO_SHOT_AIR * hh if len(heads) > 1 else m
        third = 1 / 3 if shot == "close" else 0.25
        safe = self.profile.safe
        # the heads fit inside the safe area's width, not only the canvas
        fit_w = safe.w / (x1 - x0 + 2 * mx)
        fit_h = self.H * third / ((y1 - y0) / 2 + m)
        z = max(1.0, min(z, fit_w, fit_h))
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        cy += self.H / z * (0.5 - third)
        if len(heads) > 1:
            # centred on the safe area, which need not sit in the middle of the canvas
            cx += (self.W / 2 - (safe.x + safe.w / 2)) / z
            # feet just under or behind the captions read as cut off by them: they stand on the band's top instead,
            # while the heads keep inside the safe top
            cap, H = self.profile.captions, self.H
            feet, top = H / 2 + (self.floor - cy) * z, H / 2 + (y0 - cy) * z
            lift = feet - (cap.y - 0.01 * H)
            if 0 < lift and feet < cap.y + cap.h + FEET_UNDER * H and top - lift >= safe.y:
                cy += lift / z
        return cx, cy, z

    def _thing_at(self, of: str, t: float) -> dict | None:
        items = [it for it in self.cur["items"] if it["prop"] == of and it["t"] <= t + 0.6
                 and (it["leave"] is None or it["leave"] > t)]
        return items[-1] if items else None

    def _frame_thing(self, it: dict, t: float, z: float) -> tuple[float, float, float]:
        """A shot of a thing: its bottom stands just over the captions band, as feet do in a wide shot, and the
        frame reaches down to the floor; a thing high on a wall goes to the top of the frame, the zoom dropping until
        the frame holds the thing and a strip of floor."""
        safe, H = self.profile.safe, self.H
        px, bottom = self.pos_at(it, t)
        top = bottom - it["h"]
        m = 0.03 * H
        line = self.profile.captions.y - 0.02 * H
        floor = self.floor + 0.02 * H
        z = max(1.0, min(z, (line - safe.y - m) / max(1.0, it["h"])))
        y = bottom - (line - H / 2) / z
        if y + H / (2 * z) < floor:
            z = max(1.0, min(z, (H - safe.y - m) / max(1.0, floor - top)))
            y = floor - H / (2 * z)
        return px, y, z

    def _fit(self, x: float, y: float, z: float) -> tuple[float, float]:
        hw, hh = self.W / (2 * z), self.H / (2 * z)
        return min(max(x, hw), self.W - hw), min(max(y, hh), self.H - hh)

    def _point_of(self, of: str, t: float, people: dict, place: str, shot: str = "") -> tuple[float, float] | None:
        if of in people:
            if not self.on_stage(people[of], t, f'{place} of {of}'):
                return None
            f = self.fig_at(people[of], t)
            down = 0.12 if shot == "close" else 0.32
            return f["x"], f["head"] + down * f["h"]
        items = [it for it in self.cur["items"] if it["prop"] == of and it["t"] <= t + 0.6
                 and (it["leave"] is None or it["leave"] > t)]
        if items:
            it = items[-1]
            px, py = self.pos_at(it, t)
            return px, py - it["h"] / 2
        names = list(people) + sorted({it["prop"] for it in self.cur["items"]})
        self.err(f'{place}: "{of}" is not a person of this scene nor a prop on stage then '
                 f'({", ".join(names) or "nothing on stage"}).')
        return None

    # ---------------------------------------------------------- words
    def _words(self, n: int, sc: Scene, people: dict) -> None:
        name = f"scene {sc.id}"
        a, b = self.spans[n]
        st = self.stage
        out = self.cur["words"]
        for k, wd in enumerate(sc.words, 1):
            place = f"{name} {wd.kind} {k}"
            t = self.inside(self.anchor(wd.on, "word", place), n, place, wd.on)
            if t is None:
                continue
            until = None
            if wd.until is not None:
                until = self.inside(self.anchor(wd.until, "word", place), n, place, wd.until, until=True)
                if until is None:
                    continue
                if until <= t:
                    self.err(f'{place}: "until" "{wd.until}" ({_s(until)} s) is not after "on" ({_s(t)} s).')
                    continue
            text, sub = wd.text, wd.sub
            if wd.kind in ("tag", "label") and wd.of is None:
                self.err(f'{place}: a {wd.kind} needs "of": the person or prop it names.')
                continue
            if wd.kind == "tag":
                if wd.of not in people:
                    self.err(f'{place}: tag "of" "{wd.of}" is not in this scene\'s people ({", ".join(people)}).')
                    continue
                person = self.story.cast[people[wd.of]["cast"]]
                text = text if text is not None else (person.name or "")
                sub = sub if sub is not None else person.role
            if wd.kind == "strike":
                if not wd.of:
                    self.err(f'{place}: a strike needs "of": the "id" of the card it crosses out.')
                    continue
                text = text or ""
            elif not text:
                self.err(f'{place}: give "text": the words to show.')
                continue
            row = {"kind": wd.kind, "text": text, "sub": sub or "", "t": t, "until": until, "of": wd.of,
                   "side": wd.side, "style": wd.style, "font": wd.font or st["words"]["font"], "id": wd.id,
                   "place": place, "size": wd.size}
            out.append(row)
        for row in sorted(out, key=lambda r: r["kind"] == "strike"):
            self._place_word(row, a, b, people, out)
            if row["kind"] == "label" and "x" in row:
                self._label_in_shot(row, b)
        out.sort(key=lambda r: r["t"])

    def _label_in_shot(self, row: dict, end: float) -> None:
        """A label follows its thing through the cuts: it ends at the first cut that pushes it out of the safe area,
        and one that starts out of it is refused."""
        safe = self.profile.safe
        cuts = sorted(self.cur["shots"], key=lambda c: c["t"])
        until = row["until"] if row["until"] is not None else end
        for j, c in enumerate(cuts):
            c_end = cuts[j + 1]["t"] if j + 1 < len(cuts) else end
            if c_end <= row["t"] or c["t"] >= until:
                continue
            z = c["z"]
            x, y = self.W / 2 + (row["x"] - c["x"]) * z, self.H / 2 + (row["y"] - c["y"]) * z
            hw, hh = row["w"] * z / 2, row["h"] * z / 2
            if x - hw >= safe.x - 1 and x + hw <= safe.x + safe.w + 1 and y - hh >= safe.y - 1 \
                    and y + hh <= safe.y + safe.h + 1:
                continue
            if c["t"] <= row["t"] + 1e-6:
                self.err(f'{row["place"]} "{row["text"]}": the shot at {_s(c["t"])} s puts it outside the safe area: '
                         f'give it another "side", or put it after that shot.')
            else:
                row["until"] = c["t"]
            return

    def _place_word(self, row: dict, a: float, b: float, people: dict, rows: list) -> None:
        st, u = self.stage, self.u
        safe = self.profile.safe
        kind = row["kind"]
        if row["until"] is None:
            if kind == "tag":
                row["until"] = min(b, row["t"] + float(st["tag_for"]))
            elif kind in ("card", "stamp"):
                later = [r["t"] for r in rows if r["kind"] == kind and r["t"] > row["t"]]
                row["until"] = min(later) if later else b
            elif kind == "strike":
                card = next((r for r in rows if r["kind"] == "card" and r["id"] == row["of"]), None)
                row["until"] = card["until"] if card and card["until"] else b
            else:
                row["until"] = b
        base = {"card": st["words"]["size"], "stamp": st["stamp"]["size"], "tag": st["tag"]["size"],
                "label": st["words"]["min"] * 0.75, "note": st["note"]["size"], "strike": st["words"]["size"]}[kind]
        # never smaller than a phone can read, whatever the look or the row asks
        size = max(float(row["size"] or base), WORD_MIN.get(kind, 0)) * u
        lo = max(float(st["words"]["min"]), WORD_MIN["card"]) * u if kind == "card" else size * 0.8
        frame = float(st["words"]["frame"]) * u
        room = safe.w / WORD_POP_MAX - (0.12 * size if kind == "card" else 0)   # the pop and the tilt
        width = text_width(row["text"], size) + (2 * frame + 0.8 * size if kind in ("card", "tag") else
                                                 0.6 * size if kind == "note" else 0)
        if kind == "card" and width > room and not row["size"]:
            while size > lo and width > room:
                size = max(lo, size - 2 * u)
                width = text_width(row["text"], size) + 2 * frame + 0.8 * size
        sub = max(float(st["tag"]["sub"]), WORD_MIN["sub"]) * u if kind == "tag" and row["sub"] else 0.0
        row["sub_size"] = _r(sub)
        # StoryFilm's tag: the name, the role under it at the look's sub size, padding and frame
        sub_w = text_width(row["sub"], sub) + 2 * frame + 0.8 * size if sub else 0.0
        if sub_w > room:
            pad = 2 * frame + 0.8 * size
            keep = max(1, int(len(row["sub"]) * (room - pad) / max(1.0, sub_w - pad)))
            self.err(f'{row["place"]} "{row["text"]}": the role "{row["sub"]}" is about {sub_w:,.0f} px wide; a tag has '
                     f'{room:,.0f} px across the safe area. Cut the role (cast "role" or the tag\'s "sub") to {keep} '
                     "characters.")
        elif kind != "strike" and width > room:
            smallest = text_width(row["text"], lo) + (2 * frame + 0.8 * lo if kind in ("card", "tag") else 0)
            longest = max(row["text"].split("\n"), key=len)
            keep = max(1, int(len(longest) * room / max(1.0, smallest)))
            self.err(f'{row["place"]} "{row["text"]}": about {smallest:,.0f} px wide at the smallest size '
                     f"({lo:.0f} px); words have {room:,.0f} px across the safe area. Cut it to {keep} characters or split it "
                     'with "\\n".')
        lines = row["text"].count("\n") + 1
        height = size * 1.15 * lines + 2 * frame
        if kind == "tag":
            width = max(width, sub_w)
            height += 1.15 * sub + 0.12 * size
        row["size"], row["w"] = _r(size), _r(width)
        row["h"] = _r(height)
        cx = safe.x + safe.w / 2
        if kind == "card":
            row["x"], row["y"] = cx, None           # the zone row is set by _words_room
        elif kind == "stamp":
            z0, z1 = st["words"]["zone"]
            row["x"], row["y"] = cx, (z1 * self.H + self.floor - self.fig_h * 0.6) / 2
            if row["of"] and row["of"] in self.story.props:
                # a verdict stamped across a thing on stage sits on it
                got = self._point_of(row["of"], row["t"], people, row["place"])
                if got is None:
                    return
                row["x"], row["y"] = self._screen(self._cut_at(row["t"]), *got)
                row["pinned"] = True
        elif kind == "note":
            # a source sits in one place: left in the safe area just over the captions band
            row["x"], row["y"] = safe.x + row["w"] / 2, self.profile.captions.y - row["h"] / 2 - 8 * u
        elif kind == "tag":
            if not self.on_stage(people[row["of"]], row["t"], f'{row["place"]} of {row["of"]}'):
                return
            self._tag_place(row, people[row["of"]], b)
        elif kind == "label":
            got = self._label_point(row, people)
            if got is None:
                return
            row["x"], row["y"] = got
        elif kind == "strike":
            card = next((r for r in rows if r["kind"] == "card" and r["id"] == row["of"]), None)
            if card is None:
                ids = [r["id"] for r in rows if r["kind"] == "card" and r["id"]]
                self.err(f'{row["place"]}: no card of this scene has "id": "{row["of"]}" (cards with an id: '
                         f'{", ".join(ids) or "none"}).')
                return
            row["card"] = card

    def _cut_at(self, t: float, out: dict | None = None) -> dict:
        cur = {"x": self.W / 2, "y": self.H / 2, "z": 1.0, "t": 0.0}
        for c in sorted((out or self.cur)["shots"], key=lambda c: c["t"]):
            if c["t"] <= t + 1e-6:
                cur = c
        return cur

    def _screen(self, cut: dict, x: float, y: float) -> tuple[float, float]:
        return self.W / 2 + (x - cut["x"]) * cut["z"], self.H / 2 + (y - cut["y"]) * cut["z"]

    def _tag_place(self, row: dict, p: dict, end: float) -> None:
        """A name tag is laid on the picture as one shot frames it and ends at the next cut. It takes the first spot
        clear of every head, body and thing while it is up; an automatic tag that would last under TAG_MIN_S in the
        shot in force waits for a later shot of the scene, and one with no clear spot anywhere is dropped."""
        tag_for = float(self.stage["tag_for"])
        auto = bool(row.get("auto"))
        starts = [row["t"]] + ([c["t"] + 0.07 for c in sorted(self.cur["shots"], key=lambda c: c["t"])
                                if c["t"] > row["t"] + 1e-6] if auto else [])
        short, placed = None, False
        # the look's size first, then smaller down to the smallest a phone can read, before the next shot
        u, frame = self.u, float(self.stage["words"]["frame"]) * self.u
        size0, sub0 = float(row["size"]), float(row["sub_size"])
        floor_k = max(WORD_MIN["tag"] * u / size0, (WORD_MIN["sub"] * u / sub0) if sub0 else 0)
        dims = []
        for k in sorted({1.0, max(floor_k, 0.84), max(floor_k, 0.7), min(1.0, floor_k)}, reverse=True):
            size, sub = size0 * k, sub0 * k
            w = text_width(row["text"], size) + 2 * frame + 0.8 * size
            if sub:
                w = max(w, text_width(row["sub"], sub) + 2 * frame + 0.8 * size)
            h = size * 1.15 * (row["text"].count("\n") + 1) + 2 * frame + (1.15 * sub + 0.12 * size if sub else 0)
            dims.append((_r(size), _r(sub), _r(w), _r(h)))
        for t in starts:
            if t >= end - 0.3 or not self._up(p, t):
                continue
            later = [c["t"] for c in self.cur["shots"] if c["t"] > t + 1e-6]
            until = min([row["until"] if not auto or t == row["t"] else min(end, t + tag_for)] + later)
            cut = self._cut_at(t)
            avoid = self._words_near(row, t, until)
            for size, sub, w, h in dims:
                row["size"], row["sub_size"], row["w"], row["h"] = size, sub, w, h
                spots = self._tag_spots(row, self.fig_at(p, t), cut, [t, max(t, until - 0.05)], avoid)
                if spots:
                    break
            if not spots:
                spots = self._tag_room(row, p, t, until, avoid, dims)
            if not spots:
                continue
            if until - t >= min(tag_for, TAG_MIN_S) - 1e-6:
                row["t"], row["until"], row["x"], row["y"], row["spots"] = t, until, *spots[0], spots
                placed = True
                break
            short = short or (t, until, spots, (size, sub, w, h))
        if not placed:
            if short is None or auto:
                if auto:
                    row["drop"] = True          # _auto_tags tries the person's next scene, never a flash of a tag
                else:
                    self.err(f'{row["place"]} "{row["text"]}": the tag of {row["of"]} has no room over or beside the '
                             f'head clear of the other people and things: give {row["of"]} another slot, a wider shot '
                             "at that moment, or a shorter name and role.")
                return
            t, until, spots, (row["size"], row["sub_size"], row["w"], row["h"]) = short
            row["t"], row["until"], row["x"], row["y"], row["spots"] = t, until, *spots[0], spots
            self.warn(f'{row["place"]} "{row["text"]}": the tag is up only {until - t:.1f} s before the next cut, too '
                      f'short to read a name and a role: put the cut later, or the tag on an earlier word.')

    def _tag_room(self, row: dict, p: dict, t: float, until: float, avoid: list, dims: list) -> list:
        """A closer shot with no room for a name tag makes it: the frame moves (never past the canvas) so the head
        sits lower or to one side, every head on stage kept whole in the safe area; the tag takes that room."""
        cut = self._cut_at(t)
        if cut["z"] < 1.05 or not any(c is cut for c in self.cur["shots"]):
            return []
        safe, cap, z = self.profile.safe, self.profile.captions, cut["z"]
        low = min(safe.y + safe.h, cap.y)
        times = [t, max(t, until - 0.05)]
        heads = [self.fig_at(q, u)["headbox"] for q in self.cur["people"] for u in times if self._up(q, u)]
        f = self.fig_at(p, t)
        _, _, w0, h0 = dims[0]
        # the head moves down by up to two tags' height, or aside by up to one tag's width, the smallest move first
        moves = sorted({(sx * kx * w0, ky * h0) for kx in (0, 0.5, 1.0) for ky in (0, 0.5, 1.0, 1.5, 2.0)
                        for sx in (1, -1)} - {(0, 0)}, key=lambda m: math.hypot(*m))
        for mx, my in moves:
            nx, ny = self._fit(cut["x"] - mx / z, cut["y"] - my / z, z)
            trial = {**cut, "x": nx, "y": ny}
            ok = True
            for hb in heads:
                (a, b), (c, d) = self._screen(trial, hb[0], hb[1]), self._screen(trial, hb[2], hb[3])
                if a < safe.x or c > safe.x + safe.w or b < safe.y or d > low:
                    ok = False
                    break
            if not ok:
                continue
            for size, sub, w, h in dims:
                row["size"], row["sub_size"], row["w"], row["h"] = size, sub, w, h
                spots = self._tag_spots(row, f, trial, times, avoid)
                if spots:
                    cut["x"], cut["y"] = nx, ny
                    return spots
        return []

    def _up(self, p: dict, t: float) -> bool:
        return p["on"] <= t + 1e-6 and (p["off"] is None or p["off"] > t) and t < p.get("exit_t", math.inf)

    def _in_way(self, out: dict, t: float, cut: dict, box: tuple, bodies: bool = True, things: bool = True) -> bool:
        """Whether a screen box meets a head (with a margin), a body (`bodies`) or a thing on stage (`things`) at t as
        `cut` frames the stage."""
        boxes = []
        for p in out["people"]:
            if not self._up(p, t):
                continue
            f = self.fig_at(p, t)
            x0, y0, x1, y1 = f["headbox"]
            m = 0.1 * (y1 - y0)
            boxes.append((x0 - m, y0 - m, x1 + m, y1 + m))
            if bodies:
                boxes += [(a, r0, c, r1) for r0, r1, a, c in f["rows"]]
        if things:
            for it in out["items"]:
                if it["t"] <= t + 1e-6 and (it["leave"] is None or it["leave"] > t):
                    px, py = self.pos_at(it, t)
                    boxes.append((px - it["w"] / 2, py - it["h"], px + it["w"] / 2, py))
        for x0, y0, x1, y1 in boxes:
            (a, c), (b, d) = self._screen(cut, x0, y0), self._screen(cut, x1, y1)
            if a < box[2] and b > box[0] and c < box[3] and d > box[1]:
                return True
        return False

    def _words_near(self, row: dict, t: float, until: float) -> list[tuple]:
        """Screen boxes the other words of the scene may take while a tag is up: a note where it sits and where it
        moves off a person, a stamp where it sits, and the cards' zone."""
        safe, u = self.profile.safe, self.u
        z0, z1 = self.stage["words"]["zone"]
        out = []
        for r in self.cur["words"]:
            if r is row or "x" not in r or not (r["t"] < until and t < (r["until"] or math.inf)):
                continue
            hw, hh = r["w"] * 0.53, r["h"] * 0.53
            if r["kind"] == "note":
                out += [(r["x"] - hw, y - hh, r["x"] + hw, y + hh) for y in (r["y"], safe.y + r["h"] / 2 + 6 * u)]
            elif r["kind"] == "stamp" and r.get("y") is not None:
                out.append((r["x"] - hw, r["y"] - hh, r["x"] + hw, r["y"] + hh))
            elif r["kind"] == "card":
                out.append((safe.x, z0 * self.H, safe.x + safe.w, z1 * self.H))
        return out

    def _tag_spots(self, row: dict, f: dict, cut: dict, times: list[float],
                   avoid: list[tuple] = ()) -> list[tuple[float, float]]:
        """Where a name tag may sit, best first, in screen px as `cut` frames the person: right over the head, then
        beside it; each inside the safe area above the captions band and clear of every head, body and thing on stage
        at `times`."""
        safe = self.profile.safe
        pop, half = row["h"] * WORD_POP_MAX / 2, row["w"] * WORD_POP_MAX / 2
        hx0, hy0 = self._screen(cut, f["headbox"][0], f["headbox"][1])
        hx1, hy1 = self._screen(cut, f["headbox"][2], f["headbox"][3])
        gap = 0.25 * row["size"] + 0.1 * (hy1 - hy0)          # past _in_way's margin round a head
        cy = (hy0 + hy1) / 2
        low = min(safe.y + safe.h, self.profile.captions.y)
        out = []
        cx = (hx0 + hx1) / 2
        # beside the head means beside whatever the person draws at that height too (a shoulder, a raised arm)
        reach = [self._screen(cut, x, 0)[0] for r0, r1, x0, x1 in f["rows"]
                 if self._screen(cut, 0, r0)[1] < cy + pop and self._screen(cut, 0, r1)[1] > cy - pop for x in (x0, x1)]
        rx1, rx0 = max([hx1, *reach]), min([hx0, *reach])
        # over the head means over the hair or hat drawn above the head box too
        top = min([hy0, *(self._screen(cut, 0, r0)[1] for r0, *_ in f["rows"])])
        for x, y in ((cx, top - gap - pop), (rx1 + gap + half, cy), (rx0 - gap - half, cy)):
            x = min(max(x, safe.x + half), safe.x + safe.w - half)
            y = max(y, safe.y + pop)
            box = (x - half, y - pop, x + half, y + pop)
            if y + pop > low or any(a[0] < box[2] and a[2] > box[0] and a[1] < box[3] and a[3] > box[1]
                                    for a in avoid) or any(self._in_way(self.cur, t, cut, box) for t in times):
                continue
            out.append((x, y))
        return out

    def _label_point(self, row: dict, people: dict) -> tuple[float, float] | None:
        of, t = row["of"], row["t"]
        if of in people:
            if not self.on_stage(people[of], t, f'{row["place"]} of {of}'):
                return None
            f = self.fig_at(people[of], t)
            box = (f["left"], f["top"], f["right"], self.floor)
        else:
            items = [it for it in self.cur["items"] if it["prop"] == of and it["t"] <= t + 0.6
                     and (it["leave"] is None or it["leave"] > t)]
            if not items:
                self.err(f'{row["place"]}: "{of}" is not a person of this scene nor a prop on stage then.')
                return None
            it = items[-1]
            px, py = self.pos_at(it, t)
            box = (px - it["w"] / 2, py - it["h"], px + it["w"] / 2, py)
        gap = row["size"] * 0.4
        if row["side"] == "on":
            return (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
        if row["side"] == "left":
            return box[0] - gap - row["w"] / 2, (box[1] + box[3]) / 2
        if row["side"] == "right":
            return box[2] + gap + row["w"] / 2, (box[1] + box[3]) / 2
        return (box[0] + box[2]) / 2, box[1] - gap - row["h"] / 2

    def _auto_tags(self) -> None:
        if not self.stage.get("name_tags"):
            return
        seen, missed = set(), {}
        for sc, out in zip(self.story.scenes, self.scenes):
            for p in out["people"]:
                cast = p["cast"]
                if cast in seen:
                    continue
                person = self.story.cast[cast]
                own = any(w["kind"] == "tag" and w["of"] and w["of"].split("#")[0] == cast for w in out["words"])
                if not person.name or own:
                    seen.add(cast)
                    continue
                if p["tag"] is False:
                    continue                        # named in a later scene
                t = p["on"] + 0.07
                title_t = getattr(self, "title_t", None) if self.story.title else None
                if title_t is not None and t < title_t < out["end"] - 1.0:
                    t = title_t                     # the title holds the words zone until then
                if p["enter"] and p["beats"]:
                    t = max(t, p["beats"][0]["t"] + 0.07)      # named once they stand, not while walking in
                row = {"kind": "tag", "text": person.name, "sub": person.role, "t": t, "until": None, "of": p["key"],
                       "side": "top", "style": "plain", "font": self.stage["words"]["font"], "id": None,
                       "place": f"scene {sc.id} name tag of {cast}", "size": None, "auto": True}
                if t >= out["end"] - 0.3:
                    continue
                if any(w["kind"] == "card" and person.name in w["text"] and w["t"] <= t < (w["until"] or out["end"])
                       for w in out["words"]):
                    seen.add(cast)
                    continue                        # a card up then already names the person
                self.cur = out
                self._place_word(row, out["at"], out["end"], {x["key"]: x for x in out["people"]}, out["words"])
                if row.get("drop"):
                    missed.setdefault(cast, sc.id)
                    continue
                seen.add(cast)
                out["words"].append(row)
            out["words"].sort(key=lambda r: r["t"])
        for cast, sid in missed.items():
            if cast not in seen:
                self.warn(f"no scene of {cast} leaves room for an automatic name tag clear of heads, bodies and things "
                          f"(first tried in scene {sid}), so {cast} is never named: give a wide shot while the person "
                          "stands with room beside the head, another slot, a shorter role, or a card with the name.")

    def _words_clear(self) -> None:
        """Words never cover each other or a person: a source note under a person moves to the top of the safe area,
        a name tag that meets another word moves beside the head; what still meets is an error that says the fix."""
        safe = self.profile.safe
        for out in self.scenes:
            rows = [r for r in out["words"] if r.get("y") is not None and "x" in r and r["kind"] != "strike"]

            def box(r: dict) -> tuple[float, float, float, float]:
                pad = 1.06 if r["kind"] in ("card", "stamp") else WORD_POP_MAX
                return (r["x"] - r["w"] * pad / 2, r["y"] - r["h"] * pad / 2, r["x"] + r["w"] * pad / 2,
                        r["y"] + r["h"] * pad / 2)

            def meet(a, b) -> bool:
                return a[0] < b[2] and a[2] > b[0] and a[1] < b[3] and a[3] > b[1]

            def together(a: dict, b: dict) -> bool:
                return a["t"] < (b["until"] or out["end"]) and b["t"] < (a["until"] or out["end"])
            for note in (r for r in rows if r["kind"] == "note"):
                if self._covers_people(out, note, box(note)):
                    note["y"] = safe.y + note["h"] / 2 + 6 * self.u
            low = self.profile.captions.y - 8 * self.u
            for r in (r for r in rows if r["kind"] in ("card", "stamp") and not r.get("pinned")):
                # a card or a stamp never lies on a face (a stamp neither on a thing): it slides aside, rises to the
                # top of the safe area or drops to just over the captions band, else the story is refused with the fix
                stamp = r["kind"] == "stamp"
                half = r["w"] * 0.53 + 0.06 * r["size"]          # the pop and the tilt
                xs = [r["x"], safe.x + half, safe.x + safe.w - half]
                ys = [r["y"], safe.y + r["h"] * 0.53 + 6 * self.u, low - r["h"] * 0.53]
                spots = list(dict.fromkeys((x, y) for y in ys for x in xs))
                for x, y in spots:
                    r["x"], r["y"] = x, y
                    if not self._on_faces(out, r, box(r), things=stamp) and not any(
                            o is not r and o["kind"] in ("card", "stamp", "note") and together(o, r)
                            and meet(box(o), box(r)) for o in rows):
                        break
                else:
                    r["x"], r["y"] = spots[0]
                    self.err(f'the {r["kind"]} "{r["text"]}" (scene {out["id"]}, {_s(r["t"])} s) lies on a face'
                             f'{" or a thing" if stamp else ""} wherever it goes: anchor it while the shot is wide '
                             "and the people stand aside, give it an \"until\" before the person comes close, or make "
                             "it a label.")
            for tag in (r for r in rows if r["kind"] == "tag"):
                card = next((c for c in rows if c["kind"] == "card" and together(c, tag) and tag["text"]
                             and tag["text"] in c["text"]), None)
                if card is not None and not tag.get("auto"):
                    self.warn(f'{tag["place"]}: the card "{card["text"]}" is up at the same time and already says '
                              f'"{tag["text"]}": drop one of them.')
            for tag in [r for r in rows if r["kind"] == "tag"]:
                others = [r for r in rows if r is not tag and r["kind"] != "label" and together(r, tag)]
                for x, y in tag.get("spots") or [(tag["x"], tag["y"])]:
                    tag["x"], tag["y"] = x, y
                    if not any(meet(box(tag), box(o)) for o in others):
                        break
                else:
                    o = next(o for o in others if meet(box(tag), box(o)))
                    if tag.get("auto"):
                        # the story never asked for this tag: it gives way to the words that were asked for
                        out["words"].remove(tag)
                        rows.remove(tag)
                        self.warn(f'{tag["place"]}: the automatic tag "{tag["text"]}" would cover the {o["kind"]} '
                                  f'"{o["text"]}", so it is left out: anchor the {o["kind"]} on a later word, or give '
                                  f'{tag["of"]} a tag of its own at another moment.')
                        continue
                    self.err(f'{tag["place"]} "{tag["text"]}" and the {o["kind"]} "{o["text"]}" are up together at '
                             f'{_s(max(tag["t"], o["t"]))} s and cover each other, over the head and beside it: '
                             f'anchor the {o["kind"]} on a later word, or move {tag["of"]} to another slot.')
            fixed = [r for r in rows if r["kind"] in ("card", "stamp", "note")]
            for i, a in enumerate(fixed):
                for b in fixed[i + 1:]:
                    if a["kind"] == b["kind"] == "card":
                        continue                        # the words zone gives cards their rows
                    if together(a, b) and meet(box(a), box(b)):
                        self.err(f'the {a["kind"]} "{a["text"]}" and the {b["kind"]} "{b["text"]}" cover each other '
                                 f'at {_s(max(a["t"], b["t"]))} s (scene {out["id"]}): anchor one on a later word.')

    def _on_faces(self, out: dict, row: dict, b: tuple, things: bool) -> bool:
        """Whether a fixed word box lies on a head (or a thing on stage) at its start, each cut and every half
        second while it is up."""
        until = row["until"] or out["end"]
        times = sorted({row["t"], *(c["t"] for c in out["shots"] if row["t"] < c["t"] < until),
                        *(row["t"] + 0.5 * k for k in range(1, int((until - row["t"]) / 0.5)))})
        return any(self._in_way(out, t, self._cut_at(t, out), b, bodies=False, things=things) for t in times)

    def _covers_people(self, out: dict, row: dict, b: tuple) -> bool:
        """Whether a word box (screen px) lies on a person in any framing while it is up."""
        until = row["until"] or out["end"]
        times = [row["t"]] + [c["t"] for c in out["shots"] if row["t"] < c["t"] < until]
        for t in times:
            cut = self._cut_at(t, out)
            for p in out["people"]:
                if not (p["on"] <= t + 1e-6 and (p["off"] is None or p["off"] > t)):
                    continue
                f = self.fig_at(p, t)
                for r0, r1, x0, x1 in f["rows"]:
                    (sx0, sy0), (sx1, sy1) = self._screen(cut, x0, r0), self._screen(cut, x1, r1)
                    if sx0 < b[2] and sx1 > b[0] and sy0 < b[3] and sy1 > b[1]:
                        return True
        return False

    def _words_room(self) -> None:
        """R16: cards take the lowest free row of the words zone."""
        st = self.stage
        z0, z1 = st["words"]["zone"]
        for out in self.scenes:
            cards = [r for r in out["words"] if r["kind"] == "card"]
            for s in (r for r in out["words"] if r["kind"] == "stamp" and not r.get("pinned")):
                # a stamp takes the words zone while no card is up, else it waits under it
                s_end = s["until"] or out["end"]
                if not any(c["t"] < s_end and s["t"] < (c["until"] or out["end"]) for c in cards):
                    s["y"] = max(self.profile.safe.y, z0 * self.H) + s["h"] / 2
            if not cards:
                continue
            row_h = max(r["h"] for r in cards) + 8 * self.u
            rows = max(1, int((z1 - z0) * self.H // row_h))
            taken: list[tuple[float, float, int]] = []
            for c in sorted(cards, key=lambda r: r["t"]):
                busy = {r for (a, b, r) in taken if a <= c["t"] < b}
                free = [r for r in range(rows) if r not in busy]
                if not free:
                    up = [x for x in cards if x["t"] <= c["t"] < (x["until"] or out["end"])]
                    count = {2: "two", 3: "three", 4: "four"}.get(len(up), str(len(up)))
                    holds = {1: "one", 2: "two", 3: "three"}.get(rows, str(rows))
                    self.err(f'{count} cards are up at {_s(c["t"])} s in the words zone, which holds {holds}: give '
                             f'"{up[0]["text"]}" an "until", or make one a label.')
                    c["row"], c["y"] = rows - 1, z0 * self.H + (rows - 0.5) * row_h
                    continue
                r = free[0]
                taken.append((c["t"], c["until"] or out["end"], r))
                c["row"], c["y"] = r, z0 * self.H + (r + 0.5) * row_h

    # ---------------------------------------------------------- marks
    def _marks(self, n: int, sc: Scene, people: dict) -> None:
        name = f"scene {sc.id}"
        out = self.cur["marks"]
        for k, mk in enumerate(sc.marks, 1):
            place = f"{name} mark {k}"
            if mk.mark not in MARKS + AREA_MARKS:
                self.err(f'{place}: "{mk.mark}" is not a mark; marks: {", ".join(MARKS + AREA_MARKS)}.')
                continue
            t = self.inside(self.anchor(mk.on, "mark", place), n, place, mk.on)
            if t is None:
                continue
            until = None
            if mk.until is not None:
                until = self.inside(self.anchor(mk.until, "word", place), n, place, mk.until, until=True)
                if until is None:
                    continue
            every = self.seconds(mk.every, place) if mk.every is not None else None
            if mk.every is not None and every is None:
                continue
            if every is not None and until is None:
                until = self.spans[n][1]
            area = mk.mark in AREA_MARKS
            x, y = self.W / 2, self.H / 2
            if not area:
                if mk.of is not None:
                    if mk.of in people:
                        if not self.on_stage(people[mk.of], t, f'{place} of {mk.of}'):
                            continue
                        f = self.fig_at(people[mk.of], t)
                        b = self._state(people[mk.of], t)
                        facing = (self.story.cast[people[mk.of]["cast"]].facing == "right") != b["flip"]
                        hb = f["headbox"]
                        # by the head, not the drawing's middle (a leaning pose, a thing held out)
                        mid = (hb[0] + hb[2]) / 2 if hb[2] - hb[0] < 0.3 * f["h"] else f["x"]
                        x, y = mid + (0.12 if facing else -0.12) * f["h"], f["head"] + 0.04 * f["h"]
                        if mk.mark in BESIDE_MARKS:
                            # the whole drop or vein beside the head box, never over the face
                            c = MARK_CLEAR * 0.18 * self.fig_h
                            if hb[0] - c < x < hb[2] + c:
                                x = hb[2] + c if facing else hb[0] - c
                        if mk.mark == "resolve":
                            # a glint by the eye, out past the head box so it never reads as part of a hat
                            half = min((hb[2] - hb[0]) / 2, 0.15 * f["h"])
                            x = mid + (1 if facing else -1) * (half + 0.1 * f["h"])
                            y = hb[1] + 0.55 * (hb[3] - hb[1])
                        if mk.mark in ("question", "exclaim"):
                            # beside the head and clear of a hat brim, never on it
                            hb = f["headbox"]
                            # a head box wider than a head (a hat, a thing held up) is not trusted for the middle
                            wide = hb[2] - hb[0] >= 0.3 * f["h"] or bool(
                                getattr(self.story.cast.get(people[mk.of]["cast"]), "group", None))
                            mid = f["x"] if wide else (hb[0] + hb[2]) / 2
                            s = 1.1 * 0.18 * self.fig_h
                            # over a row of heads (a group) the mark floats above them all, its dot clear of the caps
                            y = hb[1] - 0.45 * s if wide else max(hb[1], f["head"]) + 0.01 * f["h"]
                            sides = [mid + (0.19 if fc else -0.19) * f["h"] for fc in (facing, not facing)]
                            # the side the face looks to, unless a lamp or a frame on the wall there is under the mark
                            busy = [self._wall_busy(self.cur["set"], sx - 0.15 * s, y - 0.55 * s, sx + 0.15 * s,
                                                    y + 0.45 * s) for sx in sides]
                            x = sides[1] if busy[0] > HALO_BUSY and busy[1] + 0.02 < busy[0] and \
                                0.04 * self.W < sides[1] < 0.96 * self.W else sides[0]
                    else:
                        got = self._point_of(mk.of, t, people, place)
                        if got is None:
                            continue
                        items = [it for it in self.cur["items"] if it["prop"] == mk.of]
                        x, y = got[0], got[1] - (items[-1]["h"] * 0.6 if items else 0)
                elif mk.at is not None:
                    x = self.slot_x(mk.at, place)
                    if x is None:
                        continue
                    y = self.level_y(mk.level, x, sc, place)
                    if y is None:
                        continue
                    if mk.level in (None, "floor"):
                        y -= 0.06 * self.H
                else:
                    self.err(f'{place}: "{mk.mark}" needs "of" (a person or prop) or "at" (a slot, with "level").')
                    continue
            out.append({"mark": mk.mark, "t": t, "until": until, "every": every, "x": x, "y": y, "area": area,
                        "r": 0.18 * self.fig_h, "of": None if area or mk.of not in people else mk.of,
                        # the head's middle, the axis a mark is mirrored about
                        "fx": None if area or mk.of not in people else
                        (f["headbox"][0] + f["headbox"][2]) / 2 if f["headbox"][2] - f["headbox"][0] < 0.3 * f["h"]
                        else f["x"]})

    # ---------------------------------------------------------- the rules over the whole film
    def _rules(self) -> None:
        self._r8_r9_r10()
        self._r11()
        self._r13_r14()
        self._things_edges()
        self._r17()
        self._w1()

    def _changes(self, p: dict) -> list[dict]:
        out, last = [], None
        for b in p["beats"]:
            key = (b["pose"], b["flip"])
            if key != last:
                out.append(b)
            last = key
        return out

    def _r8_r9_r10(self) -> None:
        limit = float(self.limits["hold_max_s"])
        reuse_max = int(self.limits["pose_reuse_max"])
        events: list[float] = []
        shown: dict[tuple, list[str]] = {}
        self.holds: list[dict] = []
        for sc, out in zip(self.story.scenes, self.scenes):
            for p in out["people"]:
                changes = self._changes(p)
                events += [b["t"] for b in changes] + [w["t0"] for w in p["walks"]]
                for b in changes:
                    shown.setdefault((p["cast"], b["pose"], b["flip"]), []).append(out["id"])
                end = p["off"] if p["off"] is not None else p.get("exit_t", out["end"])
                for j, b in enumerate(changes):
                    t1 = changes[j + 1]["t"] if j + 1 < len(changes) else end
                    walking = sum(max(0.0, min(w["t1"], t1) - max(w["t0"], b["t"])) for w in p["walks"])
                    held = t1 - b["t"] - walking
                    self.holds.append({"who": p["key"], "pose": b["pose"], "t0": b["t"], "t1": t1, "s": held,
                                       "scene": out["id"]})
                    if held > limit + 1e-6:
                        lines = sorted({ln.i for ln in self.lines if ln.t0 < t1 and ln.t1 > b["t"]})
                        span = f"line {lines[0]}" if len(lines) == 1 else f"lines {lines[0]}-{lines[-1]}" \
                            if lines else "no line"
                        one, two = (self.word_near(b["t"] + (t1 - b["t"]) * f) for f in (1 / 3, 2 / 3))
                        sug = f'"{one}"' + (f' or "{two}"' if two != one else "")
                        shown_s = f"{held:.1f}" if round(held, 1) > limit else f"{held:.2f}"
                        self.err(f'{p["key"]} holds "{b["pose"]}" {shown_s} s ({_s(b["t"])}-{_s(t1)} s, {span}, '
                                 f"scene {out['id']}); the limit is {limit:g} s (rules.json story.hold_max_s). Add a "
                                 f"pose change in between, e.g. on {sug}; the same pose mirrored counts.")
                for nod in self._auto_nods(sc, out, p, changes, end):
                    p["nods"].append({"t": nod, "auto": True})
                p["nods"].sort(key=lambda x: x["t"])
        for (cast, pose, flip), scenes in shown.items():
            if len(scenes) > reuse_max:
                names = list(dict.fromkeys(scenes))
                listed = ", ".join(names[:3]) + (", ..." if len(names) > 3 else "")
                counts = {p: sum(len(v) for (c, q, _), v in shown.items() if c == cast and q == p)
                          for p in self.story.cast[cast].poses if p != pose and p not in self.walk_drawings(cast)}
                others = sorted(counts, key=lambda p: counts[p])[:2]
                way = "mirrored" if flip else "the same way round"
                turn = 'Show some of them unmirrored ("mirror": false)' if flip else \
                    'Mirror some of them ("mirror": true)'
                self.err(f'{cast} "{pose}" is shown {len(scenes)} times {way} (scenes {listed}); the limit is '
                         f'{reuse_max}. {turn} or use another pose'
                         + (f": {', '.join(others)}." if others else "."))
        self.pose_events = sorted(events)
        for ln in self.lines:
            if self._component_covers(ln):
                continue
            if not any(ln.t0 - 0.3 <= t < ln.t1 for t in events):
                self.err(f'line {ln.i} has no pose change: "{ln.text}". Give someone a new pose on one of its words, '
                         f'e.g. "{self.word_near((ln.t0 + ln.t1) / 2)}".')

    def _component_covers(self, ln: Line) -> bool:
        return any(out["component"] and out["at"] <= ln.t0 and ln.t1 <= out["end"] + 1e-6 for out in self.scenes)

    def _auto_nods(self, sc: Scene, out: dict, p: dict, changes: list[dict], end: float) -> list[float]:
        if not (sc.nods and self.stage.get("nods")):
            return []
        nods = []
        for ln in self.lines:
            for j, ch in enumerate(ln.text[:-1]):
                if ch not in _CLAUSE and not (ch == "-" and ln.text[j - 1:j] == " "):
                    continue
                t = ln.at_char(j + 1)
                if not out["at"] <= t < end:
                    continue
                for k, b in enumerate(changes):
                    t1 = changes[k + 1]["t"] if k + 1 < len(changes) else end
                    if b["t"] <= t < t1 and t1 - b["t"] > NOD_HOLD_S and t - b["t"] > 0.3 and t1 - t > 0.3 \
                            and not any(w["t0"] <= t < w["t1"] for w in p["walks"]):
                        nods.append(t)
        return nods

    def _r11(self) -> None:
        limit = int(self.limits["cut_every_lines"])
        cuts = [out["at"] for out in self.scenes] + \
            [c["t"] for out in self.scenes for c in out["shots"] if not c.get("start")]
        run: list[Line] = []
        runs = []
        for ln in self.lines:
            if any(ln.t0 - 0.15 <= t < ln.t1 for t in cuts) or self._component_covers(ln):
                if len(run) > limit:
                    runs.append(run)
                run = []
            else:
                run.append(ln)
        if len(run) > limit:
            runs.append(run)
        for run in runs:
            mid = run[len(run) // 2]
            t = (mid.t0 + mid.t1) / 2
            out = next((o for o in self.scenes if o["at"] <= t < o["end"]), self.scenes[-1])
            props = [it["prop"] for it in out["items"] if it["t"] <= t]
            of = props[-1] if props else (out["people"][0]["key"] if out["people"] else None)
            sug = {"shot": "close", **({"of": of} if of else {"at": "middle"}), "on": self.word_near(t)}
            first, last = run[0], run[-1]
            span = len(run)
            self.err(f"lines {first.i}-{last.i} ({_s(first.t0)}-{_s(last.t1)} s) pass with no cut: no new scene or "
                     f"shot over {span} lines; the limit is {limit}. Add a shot in line {mid.i}, e.g. "
                     f"{json.dumps(sug, ensure_ascii=False)}.")

    def _r13_r14(self) -> None:
        safe = self.profile.safe
        for sc, out in zip(self.story.scenes, self.scenes):
            people = out["people"]
            if not people:
                continue
            touch = [set(pair) for pair in sc.touch if len(pair) == 2]
            times = sorted({out["at"]} | {b["t"] for p in people for b in p["beats"]}
                           | {w["t1"] for p in people for w in p["walks"]})
            said = set()
            for t in times:
                if t >= out["end"]:
                    continue
                up = [p for p in people if p["on"] <= t + 1e-6 and (p["off"] is None or p["off"] > t)
                      and not any(w["t0"] <= t < w["t1"] for w in p["walks"])
                      and t < p.get("exit_t", math.inf)]
                figs = {p["key"]: self.fig_at(p, t) for p in up}
                for p in up:
                    f = figs[p["key"]]
                    over = max(0.0, -f["foot"][0]), max(0.0, f["foot"][1] - self.W)
                    if (over[0] > 1 or over[1] > 1) and (p["key"], "edge") not in said:
                        said.add((p["key"], "edge"))
                        side = "left" if over[0] > over[1] else "right"
                        fix = self._fitting(p, f, t)
                        walked = [w for w in p["walks"] if w["kind"] == "walk" and w["t1"] <= t + 1e-6]
                        if walked:
                            w = walked[-1]
                            to = fix.replace('"at"', '"walk"')
                            self.err(f'{w["place"]} "walk": {json.dumps(w["target"])} takes {p["key"]} '
                                     f"{max(over):.0f} px past the {side} edge of the canvas: walk to {to} instead.")
                        else:
                            slot = p["slot"] if isinstance(p["slot"], str) else f"{p['slot']:g}"
                            self.err(f"scene {out['id']}: {p['key']} at {slot} reaches {max(over):.0f} px past the "
                                     f"{side} edge of the canvas while standing: use {fix}.")
                    if f["head"] < safe.y and self.profile.ui and (p["key"], "head") not in said:
                        said.add((p["key"], "head"))
                        self.warn(f"scene {out['id']}: {p['key']}'s head sits under the platform's UI above the safe "
                                  f"area ({safe.y - f['head']:.0f} px): give it a smaller \"size\".")
                    k = self.subject_fit(p, f, t)
                    if k < 1 and self.profile.ui and (p["key"], "subject") not in said:
                        said.add((p["key"], "subject"))
                        self.warn(f"scene {out['id']}: {p['key']}'s drawing runs past the safe area (a head or the "
                                  f"thing drawn with them under the platform's UI): needs size x{k:.2f}.")
                floor_items = []
                for it in out["items"]:
                    if it["level"] in ("floor", "waist") and it["t"] <= t and (it["leave"] is None or it["leave"] > t) \
                            and not it["moves"] and it["pile"] in (None, "stack", "row", "scatter"):
                        x, y = self.pos_at(it, t)
                        floor_items.append((it["prop"], (x - 0.4 * it["w"], x + 0.4 * it["w"]), (y - it["h"], y)))
                spots = [(p["key"], figs[p["key"]]["foot"], p, figs[p["key"]]) for p in up] + \
                    [(k, s, None, ys) for k, s, ys in floor_items]
                for i in range(len(spots)):
                    for j in range(i + 1, len(spots)):
                        (ka, sa, pa, ga), (kb, sb, pb, gb) = spots[i], spots[j]
                        if pa is None and pb is None:
                            continue
                        share = _overlap(sa, ga, sb, gb)
                        if pa is not None and pb is not None and ({ka, kb} in touch) and share < 0.5:
                            continue            # a hand-over: the hands are meant to meet
                        if share > 0.15 and (ka, kb) not in said:
                            said.add((ka, kb))
                            mk, ms, mp = (kb, sb, pb) if pb is not None else (ka, sa, pa)
                            free = [n for n in self._free_slots([s for k, s, _, _ in spots if k != mk], ms[1] - ms[0])
                                    if n != mp["slot"]]
                            self.err(f"scene {out['id']} at {_s(t)} s: {ka} ({self._where(pa['slot'] if pa else None, sa)}"
                                     f", {sa[0] / self.W:.2f}-{sa[1] / self.W:.2f} of the width) and {kb} "
                                     f"({self._where(pb['slot'] if pb else None, sb)}, {sb[0] / self.W:.2f}-"
                                     f"{sb[1] / self.W:.2f}) overlap by {share * 100:.0f} %: move {mk} to a free slot: "
                                     f"{', '.join(free) or 'none (use a smaller size or fewer people)'}.")

    def frame_use(self) -> list[dict]:
        """Per cut of the built film: how much of the height between the safe top and the captions its people and
        things fill on screen ("used"), and the share of the frame left under the lowest of them ("under")."""
        safe, cap, H = self.profile.safe, self.profile.captions, self.H
        rows = []
        for out in getattr(self, "scenes", []):
            shots = sorted(out.get("shots") or [], key=lambda c: c["t"])
            for i, c in enumerate(shots):
                t = c["t"] + 0.3
                tops, bots, tall = [], [], []
                for p in out["people"]:
                    if p["on"] <= t and (p["off"] is None or p["off"] > t):
                        f = self.fig_at(p, t)
                        tops.append(self._screen(c, f["left"], f["top"])[1])
                        bots.append(self._screen(c, f["left"], self.floor)[1])
                        tall.append((self.floor - f["head"]) * c["z"] / H)
                for it in out["items"]:
                    if it["t"] <= t and (it["leave"] is None or it["leave"] > t):
                        px, py = self.pos_at(it, t)
                        tops.append(self._screen(c, px, py - it["h"])[1])
                        bots.append(self._screen(c, px, py)[1])
                if not tops:
                    continue
                lo, hi = max(min(tops), safe.y), min(max(bots), cap.y)
                end = shots[i + 1]["t"] if i + 1 < len(shots) else out.get("end", c["t"])
                rows.append({"t": round(c["t"], 2), "end": round(end, 2), "scene": out["id"], "kind": c["kind"],
                             "z": c["z"], "used": round(max(0.0, hi - lo) / (cap.y - safe.y), 3),
                             "under": round((H - max(bots)) / H, 3),
                             # the tallest person on screen, head to feet, as a share of the frame
                             "person": round(max(tall), 3) if tall else None})
        return rows

    def small_people(self) -> list[dict]:
        """Stretches of the film, SMALL_RUN_S or longer, in which every person on screen stands under SMALL_SHARE of
        the frame: {"t0", "t1", "scenes"}."""
        out, run = [], None
        for r in sorted(self.frame_use(), key=lambda r: r["t"]):
            if r["end"] - r["t"] < 1e-6:
                continue
            small = r["person"] is not None and r["person"] < SMALL_SHARE
            if small and run is not None and r["t"] - run["t1"] < 0.05:
                run["t1"] = r["end"]
                run["scenes"] += [r["scene"]] if r["scene"] not in run["scenes"] else []
            elif small:
                run = {"t0": r["t"], "t1": r["end"], "scenes": [r["scene"]]}
                out.append(run)
            elif r["person"] is not None:
                run = None
        return [s for s in out if s["t1"] - s["t0"] >= SMALL_RUN_S - 1e-6]

    def subject_fit(self, p: dict, f: dict, t: float) -> float:
        """How much smaller a person must stand (about their feet) so what matters in their drawing stays in the safe
        area: every head, and the whole drawing when a thing is drawn with them or it is several people; 1 when it
        fits."""
        safe, m = self.profile.safe, 0.01 * self.H
        person = self.story.cast.get(p["cast"])
        pose = self._state(p, t).get("pose")
        whole = person is not None and (person.group or person.pair or (pose in person.beside and not p.get("crop")))
        top = f["top"] if whole else f["headbox"][1]
        x0, x1 = (f["left"], f["right"]) if whole else (f["headbox"][0], f["headbox"][2])
        x = f["x"]
        ks = [1.0]
        if top < safe.y - 1 and self.floor - top > 0:
            ks.append((self.floor - safe.y - m) / (self.floor - top))
        if x0 < safe.x - 1 and safe.x < x and x - x0 > 0:
            ks.append((x - safe.x) / (x - x0))
        if x1 > safe.x + safe.w + 1 and x < safe.x + safe.w and x1 - x > 0:
            ks.append((safe.x + safe.w - x) / (x1 - x))
        return min(ks)

    def _fit_frame(self, it: dict) -> None:
        """A thought bubble drawn round a thing's picture keeps its cloud on the canvas: the picture inside shrinks
        (to FRAME_MIN at most), its bottom kept."""
        w0, x, y = it["w"], it["x"], it["y"]
        while it["w"] > FRAME_MIN * w0:
            side, up, down = frame_reach(it["w"], it["h"])
            if x - it["w"] / 2 - side >= 0 and x + it["w"] / 2 + side <= self.W and y - it["h"] - up >= 0 \
                    and y + down <= self.H:
                break
            it["w"], it["h"] = it["w"] * 0.95, it["h"] * 0.95

    def _things_edges(self) -> None:
        """Every thing stays on the canvas: where it appears and where each move lands."""
        for out in self.scenes:
            worst: dict[str, tuple] = {}
            for it in out["items"]:
                framed = getattr(self.story.props.get(it["prop"]), "frame", None) == "bubble"
                if framed:
                    self._fit_frame(it)
                reach, up, down = frame_reach(it["w"], it["h"]) if framed else (0.0, 0.0, 0.0)
                spots = [(it.get("place"), it["x"], it["y"], it)] + \
                    [(m.get("place"), m["to"][0], m["to"][1], None) for m in it["moves"]]
                for place, x, y, made in spots:
                    over = {"left": reach - (x - it["w"] / 2), "right": x + it["w"] / 2 + reach - self.W,
                            "top": up - (y - it["h"]), "bottom": y + down - self.H}
                    side = max(over, key=over.get)
                    if place and over[side] > 2 and over[side] > worst.get(place, (0,))[0]:
                        worst[place] = (over[side], side, it, made is None)
            for place, (px, side, it, moved) in worst.items():
                th = [x for x in out["items"] if x.get("place") == place]
                prop, n, pile = it["prop"], len(th), it["pile"]
                if moved:
                    fix = 'send it "to" a slot nearer the middle'
                elif pile == "stack" and n > 1:
                    fits = max(1, int(max(0.0, th[0]["y"]) / (0.92 * it["h"])))
                    fix = f'use at most {fits} copies or a smaller "w" in props.{prop}'
                elif pile in ("row", "grid", "scatter") and n > 1:
                    fits = max(1, int(self.W / (1.05 * it["w"])))
                    fix = (f'use fewer copies ({fits} fit across{" in a row" if pile == "row" else ""}), a smaller '
                           f'"w" in props.{prop}, or put it at middle')
                else:
                    lo = it["w"] / 2 / self.W
                    x = min(max(it["x"] / self.W, lo), 1 - lo)
                    names = [k for k, v in self.stage["slots"].items() if lo <= v <= 1 - lo]
                    near = min(names, key=lambda k: abs(self.stage["slots"][k] - x)) if names else None
                    fix = (f'put it at {near} or "at": {math.floor(x * 100) / 100:g}' if near else
                           f'give props.{prop} a smaller "w"')
                what = f"{n} copies of {prop} reach" if n > 1 and not moved else f"{prop} reaches"
                self.err(f"{place}: {what} {px:.0f} px past the {side} edge of the canvas: {fix}.")

    def _where(self, slot, span=None) -> str:
        if isinstance(slot, str):
            return slot
        if isinstance(slot, (int, float)):
            return f"at {slot:g}"
        return self.slot_name((span[0] + span[1]) / 2) if span else "?"

    def _free_slots(self, taken: list[tuple[float, float]], width: float) -> list[str]:
        out = []
        for name, v in self.stage["slots"].items():
            x = v * self.W
            a, b = x - width / 2, x + width / 2
            if a >= 0 and b <= self.W and all(min(b, s[1]) - max(a, s[0]) <= 0.15 * width for s in taken):
                out.append(name)
        return out

    def _fitting(self, p: dict, f: dict, t: float) -> str:
        half = (f["foot"][1] - f["foot"][0]) / 2
        shift = f["x"] - (f["foot"][0] + half)
        lo, hi = (half + shift) / self.W, (self.W - half + shift) / self.W
        names = [n for n, v in self.stage["slots"].items() if lo <= v <= hi]
        x = min(max(f["x"] / self.W, lo), hi)
        near = min(names, key=lambda n: abs(self.stage["slots"][n] - x)) if names else None
        return (f'{near} or "at": {math.floor(x * 100) / 100:g}' if near else
                f'"at": {math.floor(x * 100) / 100:g} or a smaller "size"')

    def _r17(self) -> None:
        from . import library
        try:
            comps = library.components(self.root)
        except Exception:  # noqa: BLE001 - no library: only presets count
            comps = {}
        for out in self.scenes:
            names = ([(out["component"], f"scene {out['id']}")] if out["component"] else []) + \
                [(e["component"], f"scene {out['id']} extra") for e in out["extra"]]
            for nm, place in names:
                if nm not in comps:
                    self.err(f'{place}: component "{nm}" is in neither library/components nor the presets. Write '
                             f"library/components/{nm}.tsx first, or drop the entry.")

    def _w1(self) -> None:
        quiet = float(self.limits["quiet_max_s"])
        ev = list(self.pose_events) + [out["at"] for out in self.scenes]
        for out in self.scenes:
            own = []
            if out["component"]:
                own += [out["at"] + k * 0.5 for k in range(int((out["end"] - out["at"]) / 0.5) + 1)]
            own += [c["t"] for c in out["shots"]] + [w["t"] for w in out["words"]] + [m["t"] for m in out["marks"]]
            own += [n["t"] for p in out["people"] for n in p["nods"] if not n["auto"]]
            for it in out["items"]:
                own += [it["t"]] + [m["t0"] for m in it["moves"]] + ([it["leave"]] if it["leave"] else [])
            for m in out["marks"]:
                if m["every"] and m["until"]:
                    k = m["t"] + m["every"]
                    while k < m["until"]:
                        own.append(k)
                        k += m["every"]
            # what lands after the scene's cut is never seen
            ev += [e for e in own if e is not None and out["at"] <= e < out["end"]]
        voice_end = max(ln.t1 for ln in self.lines)
        ev = sorted(e for e in ev if e is not None and e < voice_end)
        for a, b in zip(ev, ev[1:] + [voice_end]):
            if b - a > quiet + 1e-6:
                out = next((o for o in self.scenes if o["at"] <= a < o["end"]), self.scenes[-1])
                self.warn(f'nothing new lands from {_s(a)} to {_s(b)} s (scene {out["id"]}): add a mark, a nod or a '
                          f'word on "{self.word_near((a + b) / 2)}".')

    # ---------------------------------------------------------- R7, W2: what is drawn
    def _to_draw(self) -> None:
        rep = self.rep
        used_poses: dict[str, list[str]] = {}
        for out in self.scenes:
            for p in out["people"]:
                for b in p["beats"]:
                    used_poses.setdefault(p["cast"], []).append(b["pose"])
                if p["walks"]:
                    used_poses.setdefault(p["cast"], []).extend(self.walk_drawings(p["cast"]))
        look, _ = _look_of(self.root)
        catalogue = _catalogue()
        missing: list[str] = []
        pose_calls: list[str] = []
        pose_rows: list[dict] = []
        from . import stock
        for cid, person in self.story.cast.items():
            want = list(dict.fromkeys(person.poses))
            # a group's drawings made before it was one (a sheet of one person) are drawn again
            absent = [p for p in want if not self._drawn_as(cid, f"{cid}_{p}")]
            who = person.who.rstrip(".")
            sheet = f"{cid}_sheet"
            old = [a for a in [sheet, *(f"{cid}_{p}" for p in want)] if self.stale(a)]
            if old:
                self.warn(f'cast.{cid}: {len(old)} drawing{"s" if len(old) > 1 else ""} ({", ".join(old[:6])}'
                          f'{", ..." if len(old) > 6 else ""}) were drawn from an earlier "who", so the person would '
                          "change look between pictures: they are drawn again, the sheet first.")
            for p in want:
                if p in person.draw:
                    for row in self._pose_rows(cid, person, p, look):
                        rep.prompts[row["id"]] = row
            if (look or person.group) and person.views and not person.pair:
                # a group's sheet is its own drawing even without a look: a catalogue pose would draw one person
                rep.prompts[sheet] = stock.sheet_picture({"id": cid, "who": who, "group": person.group},
                                                         look or {"character": ""}, self.has("look_sheet"))
                rep.prompts[sheet]["prompt"] = rep.prompts[sheet]["prompt"].strip()
            if not absent:
                continue
            # a drawing from an earlier design is planned again but still plays and renders until it is
            for a in [f"{cid}_{p}" for p in absent]:
                (rep.stale if self.stale(a) else missing).append(a)
            known = [p for p in absent if p in catalogue["pose"] and p not in person.draw]
            other = [p for p in absent if p not in known]
            if known:
                pose_calls.append(f'take(p, {json.dumps(["pose:" + p for p in known])}, cast="{cid}", '
                                  f"who={json.dumps(who, ensure_ascii=False)})")
            if other:
                rows = []
                if sheet in rep.prompts and not self._drawn_as(cid, sheet):
                    rows.append(rep.prompts[sheet])
                    (rep.stale if self.stale(sheet) else missing).append(sheet)
                for p in other:
                    rows += self._pose_rows(cid, person, p, look)
                pose_rows += rows
                for k in range(0, len(rows), 8):
                    pose_calls.append(f"draw_many(p, {json.dumps(rows[k:k + 8], ensure_ascii=False)})")
                if not self.has(sheet) and not known and not person.pair and sheet not in rep.prompts:
                    pose_calls.append(f'    {sheet} comes first: take(p, ["pose:neutral"], cast="{cid}", '
                                      f"who={json.dumps(who, ensure_ascii=False)}) draws it, or draw it yourself")
        take_sets, draw_sets = [], []
        for sid, s in self._sets.items():
            for aid in [s["plate"], *s["front"]]:
                base = aid.rsplit("_", 1)[0] if "_" in aid else aid
                what = self.story.sets[sid].what if aid == s["plate"] else None
                row = None
                if (base not in catalogue["set"] or what) and (what or aid != s["plate"]):
                    from .stock import PLATE_FLOOR
                    floor = str((look or {}).get("floor") or "").strip() or PLATE_FLOOR
                    desc = what.rstrip(".") if what else f"{sid.replace('_', ' ')}, {aid}"
                    from .providers.draw import PLATE_CLEAR, PLATE_EMPTY_FLOOR, plate_heads
                    heads = plate_heads(*self.head_band())
                    row = {"id": aid, "prompt": f"{desc}. {PLATE_EMPTY_FLOOR} {floor} {PLATE_CLEAR} {heads}"
                                                + (f" {look['set']}" if look else "")}
                    rep.prompts[aid] = row
                if self.has(aid):
                    continue
                missing.append(aid)
                if base in catalogue["set"] and not what and f"set:{base}" not in take_sets:
                    take_sets.append(f"set:{base}")
                elif base not in catalogue["set"] or what:
                    if row is None:
                        self.err(f'sets.{sid} is not drawn yet and not in the catalogue: give it "what", one sentence '
                                 "naming the place and four or more things in it (walls, furniture, buildings, "
                                 'landscape), e.g. "a grass steppe: round felt tents, a cart, low hills, horses '
                                 'grazing far off", so its plate comes back full instead of a few lines on empty '
                                 'paper.')
                        continue
                    draw_sets.append(row)
        if take_sets:
            rep.todraw.append(f"take(p, {json.dumps(take_sets)})")
        if draw_sets:
            rep.todraw.append(f"draw_many(p, {json.dumps(draw_sets, ensure_ascii=False)})")
        take_props, draw_props = [], []
        on_stage = {it["prop"] for out in self.scenes for it in out["items"]}
        held = {pid for person in self.story.cast.values() for pid in person.holds.values()}
        uses = [pid for person in self.story.cast.values() for pid in person.beside.values()]
        # a thing drawn into one pose needs no picture of its own; drawn into several, its picture keeps it alike
        near = {pid for pid in uses if uses.count(pid) < 2}
        for pid, prop in self.story.props.items():
            aid = prop.asset or pid
            desc = (prop.what or "").rstrip(".") or re.sub(r"^prop_", "", aid).replace("_", " ")
            if prop.bubble:
                row = {"id": aid, "cutout": True, "size": "1:1", "prompt": f"{desc}. {BUBBLE_FRAME}"
                       + (f" {look['character']}" if look else ""),
                       **({"style_ref_asset": "look_sheet"} if self.has("look_sheet") else {})}
            else:
                statue = f". {STATUE.rstrip('.')}" if STATUE_WORDS.search(desc) else ""
                row = {"id": aid, "prompt": f"{desc}, seen straight on from the front, whole, alone{statue}"
                       + (f". {look['prop']}" if look else ""), "cutout": True}
            if aid not in catalogue["prop"]:
                rep.prompts[aid] = row
            if self.has(aid) or (pid in near and pid not in on_stage and pid not in held):
                continue          # a thing only drawn into poses needs no picture of its own
            missing.append(aid)
            if aid in catalogue["prop"]:
                take_props.append(f"prop:{aid}")
            else:
                draw_props.append(row)
        if take_props:
            rep.todraw.append(f"take(p, {json.dumps(take_props)})")
        if draw_props:
            rep.todraw.append(f"draw_many(p, {json.dumps(draw_props, ensure_ascii=False)})")
        rep.draw_rows = draw_sets + draw_props + pose_rows
        # people after the things: a pose drawn holding a thing is shown that thing's picture
        rep.todraw += pose_calls
        sounds = [(s["sound"], False) for out in self.scenes for s in out["sounds"]]
        if self.story.music:
            sounds.append((self.story.music.sound, True))
        from .sound import KINDS as SOUND_KINDS
        for sid, bed in dict.fromkeys(sounds):
            entry = self.assets.get(sid)
            if isinstance(entry, dict):
                if entry.get("kind") != "audio":
                    self.err(f'sound "{sid}" is a {entry.get("kind")} asset, not a sound: name an audio asset.')
                continue
            if sid in missing:
                continue
            missing.append(sid)
            kind = re.sub(r"^(sfx|bed|snd|sound)_", "", sid)
            kind = kind if kind in SOUND_KINDS else ("room" if bed else "pop")
            secs = 30 if SOUND_KINDS[kind].bed else 0.8
            rep.todraw.append(f'sound(p, "{sid}", "{kind}", {secs:g})')
        for out in self.scenes:
            for it in out["items"]:
                self.used_assets.add(it["asset"])
        rep.missing = missing
        self.used_poses = used_poses
        unused = []
        for cid, person in self.story.cast.items():
            seen = set(used_poses.get(cid, []))
            unused += [f"{cid}_{p}" for p in person.poses if p not in seen and self.has(f"{cid}_{p}")]
        # a prop drawn into a pose's hands is shown by that drawing
        shown = {pid for person in self.story.cast.values() for pid in [*person.holds.values(),
                                                                         *person.beside.values()]}
        unused += [prop.asset or pid for pid, prop in self.story.props.items()
                   if (prop.asset or pid) not in self.used_assets and self.has(prop.asset or pid) and pid not in shown]
        if unused:
            self.warn(f"drawn but never on screen: {', '.join(unused)}.")

    def _pose_rows(self, cid: str, person: Person, p: str, look: dict | None) -> list[dict]:
        """The draw_many items of one pose drawn for this film: the person's model sheet, the moment, the thing in
        the hands (its own picture beside the sheet), or both people of a pair from their two sheets."""
        from . import stock
        who = person.who.rstrip(".")
        if person.pair:
            a, b = person.pair
            ca, cb = self.story.cast.get(a), self.story.cast.get(b)
            whoa, whob = (ca.who if ca else a).rstrip("."), (cb.who if cb else b).rstrip(".")
            text = person.draw.get(p) or p.replace("_", " ")
            style = look["character"] if look else ""
            prompt = (f"Two characters together: the first is the one of the first model sheet ({whoa}), the second "
                      f"the one of the second model sheet ({whob}), each in the clothes of their sheet unless named "
                      f"below; {text}. "
                      f"{PAIR_FRAME} {style}").strip()
            if len(prompt) > stock.PROMPT_MAX:
                prompt = (f"Two characters together, each exactly as on their model sheet (first and second); {text}. "
                          f"{PAIR_FRAME} {style}").strip()
            row = {"id": f"{cid}_{p}", "cutout": True, "size": "1:1", "style_ref_asset": f"{a}_sheet",
                   "hold_asset": f"{b}_sheet", "prompt": prompt}
            near = self.story.props.get(person.beside.get(p, ""))
            if near is not None:
                # the thing they are with is drawn from its own picture, as in every other drawing of it
                pid = person.beside[p]
                row["prompt"] = f"{prompt} With them: {(near.what or pid.replace('_', ' ')).rstrip('.')}."
                if self.has(near.asset or pid) or self._near_drawn(pid):
                    row["near_asset"] = near.asset or pid
            return [row]
        entry = {"id": p, "view": person.views.get(p, "front"), "pose": person.draw.get(p) or p.replace("_", " ")}
        prop = self.story.props.get(person.holds.get(p, ""))
        if prop is not None:
            pid = person.holds[p]
            entry["hold"] = (prop.what or pid.replace("_", " ")).rstrip(".")
            # the thing's own picture shows the drawing what to put in the hands
            entry["hold_asset"] = prop.asset or pid
        near = self.story.props.get(person.beside.get(p, ""))
        if near is not None:
            pid = person.beside[p]
            entry["beside"] = (near.what or pid.replace("_", " ")).rstrip(".")
            if STATUE_WORDS.search(entry["beside"]):
                # beside people, a word for nudity gets the drawing refused: the sticker says it instead
                entry["beside"] = NUDE_WORDS.sub(STATUE_STICKER, entry["beside"]) + STATUE_NEAR
            # held or not, a thing with a picture of its own is shown it, so it keeps one look in every drawing
            if self.has(near.asset or pid) or self._near_drawn(pid):
                entry["near_asset"] = near.asset or pid
        if person.wears.get(p):
            entry["wears"] = person.wears[p]
        if look:
            return stock.pictures_for("pose", entry, look, True, {"id": cid, "who": who, "group": person.group})
        held = f", holding only {entry['hold']}" if entry.get("hold") else ""
        beside = f", with {entry['beside']}" if entry.get("beside") else ", alone"
        if entry.get("wears"):
            who = stock.CAST_WEARS.format(who=who, wears=entry["wears"])
        if person.group:
            who = stock.GROUP_WHO.format(n=person.group, who=who)
            beside = beside.replace("alone", "bunched close together in two staggered rows as one group")
        return [{"id": f"{cid}_{p}", "prompt": f"{who}, {entry['pose']}{held}, the whole figure from head to "
                 f"feet{beside}", "style_ref_asset": f"{cid}_sheet", "cutout": True,
                 **({"size": stock.GROUP_SIZE} if person.group else {}),
                 **({"hold_asset": entry["hold_asset"]} if "hold_asset" in entry else {}),
                 **({"near_asset": entry["near_asset"]} if "near_asset" in entry else {})}]

    def _drawn_things(self) -> None:
        """A thing keeps one look: drawn with a person, it carries its own picture's colour and its size against the
        head as in the other drawings of it; a thing in the hand is joined to the person, not floating beside them."""
        from .providers.draw import loose_part, thing_in
        for cid, person in self.story.cast.items():
            if person.group:
                continue
            for pose in person.poses:
                aid = f"{cid}_{pose}"
                entry = self.assets.get(aid)
                if not self.has(aid) or not isinstance(entry, dict):
                    continue
                path = self.root / str(entry.get("path") or "")
                pid = person.beside.get(pose)
                if pid and pid in self.story.props:
                    box = thing_in(path)
                    own = self._prop_path(pid)
                    if box is None or own is None:
                        continue
                    want, got = _accent(own, thing_in(own)), _accent(path, box)
                    if want >= ACCENT_MIN and not want * LOOK_KEEP[0] <= got <= want * LOOK_KEEP[1]:
                        self.warn(f"{aid}: the {pid} in it does not look like its own picture ({got:.0%} of it in the "
                                  f"accent colours, its picture {want:.0%}): a blank or other stand-in. Draw {aid} "
                                  f'again (draw_many(p, [{{"id": "{aid}", "fix": "the {pid} exactly as its picture"}}])).')
                elif person.holds.get(pose) and not person.pair:
                    loose = loose_part(path)
                    if loose is not None:
                        tid = person.holds[pose]
                        self.warn(f"{aid}: the {tid} floats apart from the person (a piece at x {loose[0]:.2f}-"
                                  f"{loose[2]:.2f} not joined to the hands): draw {aid} again with the hand closed "
                                  f'round it (draw_many(p, [{{"id": "{aid}", "fix": "the {tid} in the hand"}}])).')
        for aid, pid, k in self.odd_sizes():
            self.warn(f"{aid}: the {pid} is drawn {k:.1f}x the size it has against the head in its other "
                      f"drawings, so it jumps in size between pictures: draw {aid} again "
                      f'(draw_many(p, [{{"id": "{aid}", "fix": "the {pid} as big as in its other pictures"}}])).')

    def odd_sizes(self) -> list[tuple[str, str, float]]:
        """(drawing, thing, how many times its usual size) for each drawing where a thing beside people stands at
        another size against the head than in its other drawings; a drawing of two or several people is held to the
        drawings of one (its head is the topmost one there)."""
        from .providers.draw import head_of, thing_in
        sizes: dict[str, list[tuple[str, float, bool]]] = {}
        for cid, person in self.story.cast.items():
            for pose in person.poses:
                aid, pid = f"{cid}_{pose}", person.beside.get(pose)
                entry = self.assets.get(aid)
                if not pid or pid not in self.story.props or not self.has(aid) or not isinstance(entry, dict):
                    continue
                path = self.root / str(entry.get("path") or "")
                box = thing_in(path) if path.is_file() else None
                if box is None:
                    continue
                many = bool(person.group or person.pair)
                head = head_of(path) if many else (self.picture(aid) or {}).get("headbox")
                if head and head[3] > head[1]:
                    sizes.setdefault(pid, []).append((aid, (box[3] - box[1]) / (head[3] - head[1]), many))
        out = []
        for pid, rows in sizes.items():
            ones = sorted(r for _, r, many in rows if not many)
            ref = ones if len(ones) >= 2 else sorted(r for _, r, _ in rows)
            if len(rows) < 3 or not ref:
                continue
            mid = ref[len(ref) // 2]
            out += [(aid, pid, r / mid) for aid, r, _ in rows if not 1 / THING_STEP <= r / mid <= THING_STEP]
        return out

    def _prop_path(self, pid: str) -> Path | None:
        prop = self.story.props.get(pid)
        entry = self.assets.get((prop.asset if prop else None) or pid)
        if not isinstance(entry, dict) or not self.has((prop.asset if prop else None) or pid):
            return None
        path = self.root / str(entry.get("path") or "")
        return path if path.is_file() else None

    def _scale_steps(self) -> None:
        """One scale per place: a person seen again in the same place stays their size, and never grows or shrinks
        on screen by more than a cut between a wide and a close shot does."""
        last: dict[str, tuple] = {}
        for out in self.scenes:
            sid = (out.get("set") or {}).get("plate")
            for p in out["people"]:
                times = [p["on"]] + [b["t"] for b in p["beats"] if b["t"] > p["on"]]
                for t in times:
                    try:
                        hb = self.fig_at(p, t)["headbox"]
                    except (KeyError, IndexError, ValueError):
                        continue
                    h = hb[3] - hb[1]
                    z = self._cut_at(t, out)["z"]
                    prev = last.get(p["cast"])
                    last[p["cast"]] = (sid, h, h * z, t, out["id"])
                    if prev is None or prev[0] != sid or h <= 0 or prev[1] <= 0:
                        continue
                    world, screen = max(h, prev[1]) / min(h, prev[1]), max(h * z, prev[2]) / min(h * z, prev[2])
                    if world > SCALE_STEP or screen > SCREEN_STEP:
                        self.warn(f"{p['cast']} changes size between {_s(prev[3])} s (scene {prev[4]}) and {_s(t)} s "
                                  f"(scene {out['id']}) in the same place: {world:.1f}x as drawn, {screen:.1f}x on "
                                  "screen. A drawing whose head was misread or whose thing is drawn at another size "
                                  "is the usual cause: look at both pictures and draw the odd one again.")

    def _near_drawn(self, pid: str) -> bool:
        """Whether a thing beside people gets a picture of its own: drawn into two poses or more."""
        return sum(list(c.beside.values()).count(pid) for c in self.story.cast.values()) > 1

    def walk_drawings(self, cid: str) -> list[str]:
        person = self.story.cast[cid]
        if person.walk:
            return list(person.walk)
        return ["walk", "walk_pass"] if {"walk", "walk_pass"} <= set(person.poses) else []

    # ---------------------------------------------------------- compile
    def _compile(self) -> None:
        pics: dict[str, str] = {}

        def pic(aid: str | None) -> str | None:
            if aid and self.has(aid):
                pics[f"{aid}_asset"] = aid
            return aid

        st = self.stage
        T = self.tstr
        scenes = []
        for out in self.scenes:
            people = []
            for p in out["people"]:
                person = self.story.cast[p["cast"]]
                poses = {}
                for pose in dict.fromkeys([b["pose"] for b in p["beats"]] + self.walk_drawings(p["cast"])):
                    aid = f"{p['cast']}_{pose}"
                    info = self.picture(aid)
                    twins = {k: pic(f"{aid}_{k}") for k in ("shut", "half", "blink", "blink_open")
                             if self.has(f"{aid}_{k}")}
                    scale = self.pose_k(p["cast"], pose) if info else 1.0
                    poses[pose] = {"pic": pic(aid), **twins, "feet": _r(info["feet"], 3) if info else 0.5,
                                   **({"scale": round(scale, 4)} if scale != 1 else {}), "drawn": self.has(aid)}
                # a thin rim of the wall's own colour where its lines meet a head keeps the hat from merging with
                # them; a group is many heads, so it never gets one
                busy = set() if person.group else self._busy_poses(out["set"], p)
                for pose in busy - set(self.walk_drawings(p["cast"])):
                    rims, reach = self._rims(out["set"], p, pose)
                    halo = self._halo(p["cast"], pose, reach) if rims else None
                    if halo:
                        poses[pose]["halo"], poses[pose]["rims"] = halo, rims
                halo_paper = (((out["set"] or {}).get("fill") or {}).get("paper") or "#fbf7ee") \
                    if any("halo" in row for row in poses.values()) else None
                def glide(t: float) -> dict:
                    # someone holding a thing moves in that drawing: walk drawings have empty hands
                    return {"glide": True} if self._state(p, t + 1e-6)["pose"] in person.holds else {}
                walks = [{"kind": w["kind"], "at": T(w["t0"]), "end_at": T(w["t1"]), "x0": _r(w["x0"]),
                          "x1": _r(w["x1"]), **glide(w["t1"] if w["kind"] == "enter" else w["t0"])}
                         for w in p["walks"]]
                if "exit_t" in p:
                    d = p.get("exit_d") or self.walk_s(self.x_at(p, p["exit_t"]), p["exit_to"],
                                                       self.fig_h * person.size * p["size"])
                    walks.append({"kind": "exit", "at": T(p["exit_t"]), "end_at": T(p["exit_t"] + d),
                                  "x0": _r(self.x_at(p, p["exit_t"])), "x1": _r(p["exit_to"]), **glide(p["exit_t"])})
                people.append({
                    "key": p["key"], "cast": p["cast"], "name": person.name or "", "role": person.role,
                    "x": _r(p["x"]), "y": _r(self.floor), "h": _r(self.fig_h * person.size * p["size"]),
                    "facing": person.facing, "idle": p["idle"], "poses": poses,
                    "walk": self.walk_drawings(p["cast"]),
                    "beats": [{"at": T(b["t"]), "pose": b["pose"], "flip": bool(b["flip"]),
                               "dir": (1 if (person.facing == "right") != bool(b["flip"]) else -1)}
                              for b in p["beats"]],
                    "nods": [{"at": T(n["t"])} for n in p["nods"]], "walks": walks,
                    "on_at": T(p["on"]), "enter": p["enter"] or "none",
                    "off_at": T(p["off"]) if p["off"] is not None else None, "exit": p["exit"] or "none",
                    **({"halo": halo_paper} if halo_paper else {}),
                })
            items = [{"id": it["id"], "prop": it["prop"], "pic": pic(it["asset"]), "drawn": self.has(it["asset"]),
                      "w": _r(it["w"]), "h": _r(it["h"]), "x": _r(it["x"]), "y": _r(it["y"]), "at": T(it["t"]),
                      "by": it["by"], "front": it["front"], "pile": it["pile"],
                      "moves": [{"do": m["do"], "at": T(m["t0"]), "end_at": T(m["t1"]),
                                 "from": [_r(v) for v in m["from"]], "to": [_r(v) for v in m["to"]],
                                 **({"lift": m["lift"]} if m.get("lift") is not None else {})}
                                for m in it["moves"]],
                      "leave_at": T(it["leave"]) if it["leave"] is not None else None,
                      "leave_by": it["leave_by"] or "none",
                      **({"frame": "bubble"} if getattr(self.story.props.get(it["prop"]), "frame", None) else {}),
                      **({"aim": [_r(v) for v in it["aim"]]} if it.get("aim") else {})}
                     for it in out["items"]]
            words = []
            for w in out["words"]:
                if "x" not in w:
                    continue
                row = {"kind": w["kind"], "text": w["text"], "sub": w["sub"], "at": T(w["t"]),
                       "until_at": T(w["until"]), "x": _r(w["x"]), "y": _r(w["y"]), "w": w["w"], "h": w["h"],
                       "size": w["size"], "font": w["font"], "style": w["style"], "row": w.get("row"),
                       **({"sub_size": w["sub_size"]} if w.get("sub_size") else {}),
                       "id": w["id"], "of": w["of"], "side": w["side"]}
                if w["kind"] == "strike" and w.get("card"):
                    c = w["card"]
                    row.update(x=_r(c["x"]), y=_r(c["y"]), w=c["w"], h=c["h"])
                words.append(row)
            sset = out["set"]
            scene = {
                "id": out["id"], "at": T(out["at"]), "end_at": T(out["end"]),
                "component": out["component"],
                "set": None if sset is None else {
                    "plate": pic(sset["plate"]), "plate_drawn": self.has(sset["plate"]),
                    "front": [pic(a) for a in sset["front"]], "flip": sset["flip"],
                    "furniture": [{k: f[k] for k in ("kind", "x0", "x1", "y", "rows", "rows_y")}
                                  for f in sset["furniture"]]},
                "people": people, "items": items,
                "shots": [{"at": T(c["t"]), "x": _r(c["x"]), "y": _r(c["y"]), "z": round(c["z"], 3),
                           **({"to": {"x": _r(c["move"]["x"]), "y": _r(c["move"]["y"]), "z": c["move"]["z"]},
                               "until_at": T(c["move"]["t1"])} if c.get("move") else {})}
                          for c in out["shots"]],
                "ground": out.get("ground"),
                "words": words,
                "marks": [{"mark": m["mark"], "at": T(m["t"]), "until_at": T(m["until"]) if m["until"] else None,
                           "every_s": m["every"], "x": _r(m["x"]), "y": _r(m["y"]), "r": _r(m["r"]),
                           **({"reach": _r(m["reach"])} if m.get("reach") else {}),
                           "area": m["area"]} for m in out["marks"]],
            }
            scenes.append(scene)
        look = {"paper": st["paper"], "line": st["line"], "boil": st["boil"], "accents": st["accents"],
                "words": {k: st["words"][k] for k in ("font", "frame", "tilt")},
                "tag": st["tag"], "stamp": st["stamp"], "mouths": st["mouths"],
                "floor": _r(self.floor), "figure": _r(self.fig_h)}
        self.rep.compiled = {"v": 1, "canvas": [self.W, self.H], "look": look, "scenes": scenes,
                             "undrawn": list(self.rep.missing), "voice": voice_stamp(self.lines)}
        self.rep.tracks = self._tracks(pics, scenes)
        beats = sum(len(p["beats"]) for s in scenes for p in s["people"])
        self.rep.summary = (f"{len(scenes)} scenes, {beats} beats, 0.0-{self.film_end:.1f} s")

    def _tracks(self, pics: dict, scenes: list[dict]) -> list[dict]:
        film = {"id": FILM_CLIP, "type": "component", "name": COMPONENT, "start": 0, "end": "end", "box": "full",
                "props": {"pics": dict(sorted(pics.items())), "story": self.rep.compiled}}
        tracks = [{"id": PREFIX, "kind": "visual", "clips": [film]}]
        extra = []
        for out, sc in zip(self.scenes, scenes):
            rows = ([{"component": out["component"], "t0": out["at"], "t1": out["end"], "props": out["props"]}]
                    if out["component"] else []) + out["extra"]
            for e in rows:
                props = copy.deepcopy(e["props"])
                cuts = sorted(out["shots"], key=lambda c: c["t"])
                was = [c for c in cuts if c["t"] <= e["t0"]][-1:]
                props["story_shot"] = [{"at": self.tstr(max(c["t"], e["t0"])), "x": _r(c["x"]), "y": _r(c["y"]),
                                        "z": round(c["z"], 3)} for c in was + [c for c in cuts if c["t"] > e["t0"]]]
                props["story_places"] = self._places(out, e["t0"])
                extra.append({"id": f"story_x{len(extra) + 1}", "type": "component", "name": e["component"],
                              "start": self.tstr(e["t0"]), "end": self.tstr(e["t1"]), "box": "full", "props": props})
        if extra:
            tracks.append({"id": f"{PREFIX}_extra", "kind": "visual", "clips": extra})
        st = self.stage
        if self.story.title:
            until = self.title_t
            if until is not None and until > 0:
                z0, z1 = st["words"]["zone"]
                safe = self.profile.safe
                tracks.append({"id": f"{PREFIX}_title", "kind": "visual", "clips": [{
                    "id": "story_title_1", "type": "text", "text": self.story.title.text, "start": 0,
                    "end": self.tstr(until), "box": {"x": safe.x, "y": round(max(safe.y, z0 * self.H)), "w": safe.w,
                                                      "h": round((z1 - z0) * self.H * 1.15)},
                    "style": {"font": st["words"]["font"], "size": "fit",
                              "max_size": round(float(st["title"]["size"]) * self.u),
                              "align": "center", "valign": "middle", "color": "ink", "accent": st["accents"][0],
                              "bg": {"color": st["paper"], "radius": round(24 * self.u), "pad": round(20 * self.u)}},
                    "exit": {"preset": "fade", "dur": 0.3}}]})
        sfx = []
        for out in self.scenes:
            for s in out["sounds"]:
                if not self.has(s["sound"], "audio"):
                    continue
                sfx.append({"id": f"story_sfx_{len(sfx) + 1}", "type": "audio", "asset": s["sound"],
                            "start": self.tstr(s["t"]), "dur": self._sound_s(s["sound"]), "volume": s["volume"]})
        if sfx:
            tracks.append({"id": f"{PREFIX}_sfx", "kind": "audio", "clips": sfx})
        m = self.story.music
        if m and self.has(m.sound, "audio"):
            tracks.append({"id": f"{PREFIX}_music", "kind": "audio", "clips": [{
                "id": "story_music_1", "type": "audio", "asset": m.sound, "start": 0, "end": "end",
                "volume": m.volume, "loop": True, "duck": {"under": "voice", "to": 0.5}}]})
        own = [t for t in self.doc.get("tracks") or [] if isinstance(t, dict)
               and not is_story_track(t.get("id"))]
        if not any(t.get("kind") == "captions" for t in own):
            tracks.append({"id": f"{PREFIX}_captions", "kind": "captions", "source": "voice"})
        return tracks

    def _sound_s(self, aid: str) -> float:
        entry = self.assets.get(aid) or {}
        m = re.search(r", (\d+(?:\.\d+)?) s\b", str(entry.get("note") or ""))
        if m:
            return float(m.group(1))
        from .resolve import media_duration
        d = media_duration(self.root / str(entry.get("path") or ""))
        return round(d, 3) if d else 1.0

    def _places(self, out: dict, t: float) -> dict:
        slots = {k: _r(v * self.W) for k, v in self.stage["slots"].items()}
        levels = {"floor": _r(self.floor), **{k: _r(self.floor - float(self.stage["levels"][k]) * self.H)
                                              for k in ("waist", "head", "wall", "table")}}
        props = {}
        for it in out["items"]:
            if it["t"] <= t + 1e-6 or not props.get(it["prop"]):
                x, y = self.pos_at(it, t)
                props.setdefault(it["prop"], []).append({"id": it["id"], "x": _r(x), "y": _r(y), "w": _r(it["w"]),
                                                         "h": _r(it["h"])})
        return {"slots": slots, "levels": levels, "props": props}

    # ---------------------------------------------------------- the plan table
    def _plan(self) -> None:
        if not getattr(self, "scenes", None):
            return
        limit = float(self.limits["hold_max_s"])
        cast_order = list(dict.fromkeys(p["key"] for out in self.scenes for p in out["people"]))[:4]
        head = ["line", "time", "scene", "shot", *cast_order, "also"]
        rows = [head]
        holds = {(h["who"], round(h["t0"], 3)): h for h in getattr(self, "holds", [])}
        for ln in self.lines:
            here = [o for o in self.scenes if o["at"] < ln.t1 and o["end"] > ln.t0 - 1e-6]
            shots = [c["kind"] for o in here for c in o["shots"] if ln.t0 - 0.15 <= c["t"] < ln.t1]
            cells = []
            for key in cast_order:
                bits = []
                for o in here:
                    for p in o["people"]:
                        if p["key"] != key:
                            continue
                        for b in self._changes(p):
                            if ln.t0 - 0.15 <= b["t"] < ln.t1:
                                h = holds.get((key, round(b["t"], 3)))
                                flag = f" ({h['s']:.1f}{' HOLD' if h['s'] > limit else ''})" if h else ""
                                bits.append(f"{b['pose']}{'~' if b['flip'] else ''} {b['t']:.1f}{flag}")
                cells.append(" ".join(bits) or "-")
            also = []
            for o in here:
                also += [f"{it['prop']} {it['by'] if it['by'] != 'none' else 'in hand'}" for it in o["items"]
                         if ln.t0 <= it["t"] < ln.t1][:3]
                also += [f'{w["kind"]} "{" / ".join(w["text"].splitlines())[:12]}"' if w["text"]
                         else f'{w["kind"]} {w.get("of") or ""}'.rstrip() for w in o["words"] if ln.t0 <= w["t"] < ln.t1][:3]
                also += [m["mark"] for m in o["marks"] if ln.t0 <= m["t"] < ln.t1][:3]
            rows.append([str(ln.i), f"{ln.t0:.1f}-{ln.t1:.1f}", ",".join(o["id"] for o in here),
                         ", ".join(dict.fromkeys(shots)) or "-", *cells, ", ".join(also) or "-"])
        widths = [max(len(r[c]) for r in rows) for c in range(len(head))]
        self.rep.plan = ["  ".join(cell.ljust(widths[c]) for c, cell in enumerate(r)).rstrip() for r in rows]


_BANDS: dict = {}
BANDS = 24


def _near_col(a: str, b: str, tol: int = 24) -> bool:
    """Whether two #rrggbb colours read as one."""
    return max(abs(int(a[k:k + 2], 16) - int(b[k:k + 2], 16)) for k in (1, 3, 5)) <= tol


def _shade_of(c: tuple, base: tuple) -> bool:
    """Whether colour c is base darkened toward the ink (a line's soft edge on it)."""
    t = sum(a * b for a, b in zip(c, base)) / max(1, sum(b * b for b in base))
    return 0.15 <= t <= 1.0 and max(abs(a - t * b) for a, b in zip(c, base)) <= 25


def image_bands(path: Path) -> list | None:
    """A see-through picture's opaque columns in BANDS horizontal bands, top first, as (left, right) shares of its
    width (None for an empty band); None for a picture without alpha."""
    try:
        st = path.stat()
    except OSError:
        return None
    key = (str(path), st.st_size, st.st_mtime_ns)
    if key not in _BANDS:
        _BANDS[key] = None
        try:
            from PIL import Image
            with Image.open(path) as im:
                if "A" in im.getbands() or "transparency" in im.info:
                    alpha = im.convert("RGBA").getchannel("A").point(lambda v: 255 if v >= 128 else 0)
                    w, h = alpha.size
                    out = []
                    for i in range(BANDS):
                        y0 = h * i // BANDS
                        box = alpha.crop((0, y0, w, max(y0 + 1, h * (i + 1) // BANDS))).getbbox()
                        out.append((box[0] / w, box[2] / w) if box else None)
                    _BANDS[key] = out
        except (OSError, ValueError):
            pass
    return _BANDS[key]


def _accent(path: Path, box: tuple | None) -> float:
    """The share of a cut-out's opaque pixels inside `box` (shares of its size) in a strong colour."""
    from PIL import Image
    try:
        with Image.open(path) as im:
            img = im.convert("RGBA")
    except (OSError, ValueError):
        return 0.0
    if box:
        img = img.crop((int(box[0] * img.width), int(box[1] * img.height), max(int(box[0] * img.width) + 1,
                        int(box[2] * img.width)), max(int(box[1] * img.height) + 1, int(box[3] * img.height))))
    img.thumbnail((200, 200))
    raw = img.tobytes()
    px = [raw[i:i + 4] for i in range(0, len(raw), 4) if raw[i + 3] > 128]
    return sum(1 for c in px if max(c[:3]) - min(c[:3]) > 60) / max(1, len(px))


def pose_scale(pic: dict) -> float:
    """Pose.scale of a picture: height / width for one lying (much wider than tall), else 1."""
    # near-square poses (arms out, a stride, sitting) keep height sizing, so the head does not jump
    w, h = pic.get("w"), pic.get("h")
    return h / w if w and h and w > LYING_RATIO * h else 1.0


def hand_point(bands: list | None, facing: str) -> list[float]:
    """Where a pose holds a thing without cast hands, as shares of its picture: the front-most drawn point between
    the shoulders and the hips."""
    fwd = facing != "left"
    if bands:
        n = len(bands)
        rows = [(i, b) for i, b in enumerate(bands) if b is not None and 0.28 * n <= i < 0.6 * n]
        if rows:
            i, b = max(rows, key=lambda r: r[1][1] if fwd else -r[1][0])
            x = b[1] - 0.03 if fwd else b[0] + 0.03
            return [min(max(x, 0.0), 1.0), (i + 0.5) / n]
    return [0.72 if fwd else 0.28, 0.45]


_FEET_CACHE: dict = {}


def measured_feet(path: Path) -> float | None:
    try:
        st = path.stat()
    except OSError:
        return None
    key = (str(path), st.st_size, st.st_mtime_ns)
    if key not in _FEET_CACHE:
        from PIL import Image

        from .providers.draw import feet_of
        try:
            with Image.open(path) as im:
                alpha = "A" in im.getbands() or "transparency" in im.info
            _FEET_CACHE[key] = feet_of(path) if alpha else None
        except (OSError, ValueError):
            _FEET_CACHE[key] = None
    return _FEET_CACHE[key]


def _extent(rows: list, y0: float, y1: float) -> tuple[float, float] | None:
    xs = [(a, b) for r0, r1, a, b in rows if r1 > y0 and r0 < y1]
    return (min(a for a, _ in xs), max(b for _, b in xs)) if xs else None


def _overlap(sa: tuple, ga, sb: tuple, gb) -> float:
    """How much of the narrower footprint two things cover at the same height: a person is a figure (its drawn rows),
    a thing a (top, bottom) span; a thing on the floor under a raised arm does not count."""
    narrow = min(sa[1] - sa[0], sb[1] - sb[0])
    if narrow <= 0:
        return 0.0
    if isinstance(ga, tuple):
        (sa, ga), (sb, gb) = (sb, gb), (sa, ga)
    if isinstance(gb, tuple):
        e = _extent(ga["rows"], *gb)
        return max(0.0, min(e[1], sb[1]) - max(e[0], sb[0])) / narrow if e else 0.0
    best = 0.0
    for r0, r1, a, b in ga["rows"]:
        e = _extent(gb["rows"], r0, r1)
        if e:
            best = max(best, min(b, e[1]) - max(a, e[0]))
    return best / narrow


# ------------------------------------------------------------------ text widths, looks
def text_width(text: str, size: float) -> float:
    def one(line: str) -> float:
        w = 0.0
        for ch in line:
            if ch == " ":
                w += 0.3
            elif ch.isdigit():
                w += 0.6
            elif _NO_SPACE.search(ch) or "　" <= ch <= "〿" or "＀" <= ch <= "￯" or \
                    "가" <= ch <= "힯":
                w += 1.0
            else:
                w += 0.56
        return w * size
    return max((one(x) for x in str(text).split("\n")), default=0.0)


def _deep(base: dict, over: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in (over or {}).items():
        out[k] = _deep(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else copy.deepcopy(v)
    return out


def _look_of(root: Path) -> tuple[dict | None, str]:
    try:
        from . import stock
        return stock.read_look(stock.stock_of(root))
    except Exception as exc:  # noqa: BLE001 - outside a workspace there is no look
        return None, str(exc)


def _stock_look(root: Path) -> dict:
    look, _ = _look_of(root)
    if look is None:
        try:
            from . import stock
            path = stock.stock_of(root) / stock.LOOK_FILE
            look = json.loads(path.read_text(encoding="utf-8-sig")) if path.is_file() else {}
        except Exception:  # noqa: BLE001
            look = {}
    return look if isinstance(look, dict) else {}


def _stage(root: Path, over: dict) -> dict:
    look = _stock_look(root)
    st = _deep(STAGE, look.get("stage") if isinstance(look.get("stage"), dict) else {})
    if not (isinstance(look.get("stage"), dict) and "mouths" in look["stage"]) and look.get("mouth") in ("shut",
                                                                                                         "voice"):
        st["mouths"] = look["mouth"]
    elif not (isinstance(look.get("stage"), dict) and "mouths" in look["stage"]) and look.get("mouth"):
        st["mouths"] = "voice"
    return _deep(st, over or {})


def _catalogue() -> dict:
    from . import stock
    return stock.catalogue()


# ------------------------------------------------------------------ the file and the project
def story_path(root: Path) -> Path:
    return Path(root) / STORY_FILE


# ------------------------------------------------------------------ a pose whose head is off the person's size
HEAD_STATE = "build/head_size.json"
HEAD_ASK_END = "Render refuses until one is done."
KEEP_WORD = re.compile(r"\s*keep\b", re.I)


def _head_sig(root: Path, assets: dict, aid: str) -> str | None:
    """What tells a drawing drawn again from the same one mended (clothes repainted, a see-through face filled): its
    size and where its head is, which a mend leaves as they were."""
    entry = assets.get(aid)
    path = Path(root) / str(entry.get("path") or "") if isinstance(entry, dict) else None
    if path is None or not path.is_file():
        return None
    from .providers.draw import head_of
    from .resolve import image_size
    try:
        got = [image_size(path), head_of(path)]
    except (OSError, ValueError):
        return None
    return json.dumps(got) if any(got) else None


def head_size_state(root: Path) -> dict:
    try:
        got = json.loads((Path(root) / HEAD_STATE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return got if isinstance(got, dict) else {}


def _head_state_save(root: Path, state: dict) -> None:
    path = Path(root) / HEAD_STATE
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
    except OSError:
        pass


def head_size_due(root: Path, off: dict[str, float], assets: dict) -> dict[str, float]:
    """The off-size pose drawings still owed a redraw: not kept ("keep: <why>") and not drawn again since first
    found. One redraw is all: a redrawn one still off is sized by its height without a word."""
    if not off:
        return {}
    state = head_size_state(root)
    due, changed = {}, False
    for aid, k in off.items():
        sig = _head_sig(root, assets, aid)
        e = state.get(aid) if isinstance(state.get(aid), dict) else None
        if e is None:
            state[aid] = {"sig": sig, "k": k}
            changed = True
        elif not (e.get("keep") or e.get("redrawn")) and sig and e.get("sig") and sig != e["sig"]:
            e["redrawn"] = True
            changed = True
        e = state[aid]
        if not (e.get("keep") or e.get("redrawn")):
            due[aid] = k
    if changed:
        _head_state_save(root, state)
    return due


def head_size_ask(aid: str, k: float, held: bool = False) -> str:
    small = k > 1
    fix = ("arms raised over the head leave the head the same size as on the model sheet: draw the head and body at "
           "the sheet's size, and anything the hands hold up no bigger than the head, just over it" if small else
           "the whole person from head to feet, the head the same size as on the model sheet")
    size = f"{max(k, 1 / k):.1f}x {'smaller' if small else 'bigger'}"
    until = ("it is drawn smaller until then, so what the hands hold up stays on screen" if held else
             "it is sized by its height until then")
    return (f"{aid}: its head reads {size} than in the other drawings of this person, so the person would show "
            f"{'too small' if small else 'too big'} beside them ({until}). Draw it again "
            f'once: draw_many(p, [{{"id": "{aid}", "fix": "{fix}"}}]); or, if it is right as it is, story(p, "looked", '
            f'answers={{"{aid}": "keep: <why>"}}). ' + HEAD_ASK_END)


def head_size_wait(root: Path) -> str | None:
    """Why a render waits on off-size pose drawings: each one's redraw call or keep answer."""
    data, _ = read(root)
    if data is None:
        return None
    rep = build(root, data)
    asks = [w for w in rep.warnings if w.endswith(HEAD_ASK_END)]
    head = "Not rendered: these drawings would show a person at the wrong size."
    return "\n".join([head, *asks]) if asks else None


def head_size_keep(root: Path, answers: dict) -> tuple[list[str], list[str], dict]:
    """Take "keep: <why>" answers for off-size pose drawings: (kept ids, problems, the answers left for the rest)."""
    state = head_size_state(root)
    kept, probs, rest = [], [], {}
    for aid, text in answers.items():
        e = state.get(aid)
        # only a keep is taken here: "ok: ..." or what is wrong goes on to the drawing's own answer
        if not isinstance(e, dict) or e.get("keep") or e.get("redrawn") or not KEEP_WORD.match(str(text or "")):
            rest[aid] = text
            continue
        m = re.match(r"\s*keep\s*:\s*(.{8,})", str(text or ""), re.S | re.I)
        if not m:
            probs.append(f'{aid}: answer "keep: <why it is right as it is>", or draw it again: draw_many(p, '
                         f'[{{"id": "{aid}", "fix": "<what to change>"}}]).')
            continue
        e["keep"] = m.group(1).strip()
        kept.append(aid)
    if kept:
        _head_state_save(root, state)
    return kept, probs, rest


def read(root: Path) -> tuple[dict | None, str]:
    path = story_path(root)
    if not path.is_file():
        return None, (f"no {STORY_FILE} yet: direct a screenplay with story(p, \"direct\", script={{...}}), which "
                      f"writes it")
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        return None, f"{STORY_FILE} is not valid JSON ({exc}): write it again"
    if not isinstance(data, dict):
        return None, f"{STORY_FILE} must hold one JSON object"
    return data, ""


def save(root: Path, data: dict) -> None:
    D.write_json(story_path(root), data)


def build(root: Path, data: dict) -> Report:
    from .picplan import picture_mode
    rep = Build(Path(root), data).run()
    rep.two_steps = picture_mode(Path(root))
    return rep


STORY_TRACKS = frozenset({PREFIX, *(f"{PREFIX}_{k}" for k in ("extra", "title", "sfx", "music", "captions"))})


def is_story_track(tid) -> bool:
    return isinstance(tid, str) and tid in STORY_TRACKS


def apply_tracks(root: Path, tracks: list[dict]) -> tuple[bool, str]:
    """Replace the story tracks of project.json with `tracks` in one undoable batch."""
    from . import ops
    raw = D.read_raw(root)
    old = [t.get("id") for t in raw.get("tracks") or [] if isinstance(t, dict) and is_story_track(t.get("id"))]
    own = [t for t in raw.get("tracks") or [] if not (isinstance(t, dict) and is_story_track(t.get("id")))]
    # the picture goes under the project's own captions, which paint later
    cap = next((i for i, t in enumerate(own) if isinstance(t, dict) and t.get("kind") == "captions"), None)
    adds = []
    for t in tracks:
        if cap is not None and t.get("kind") == "visual":
            adds.append({"op": "add_track", "track": t, "index": cap})
            cap += 1
        else:
            adds.append({"op": "add_track", "track": t})
    batch = [{"op": "remove_track", "id": tid} for tid in old] + adds
    ok, issues, summary = ops.apply(root, batch)
    if ok:
        return True, ""
    return False, "; ".join(str(i) for i in issues[:6]) + (f" ({summary})" if summary else "")


def compiled_of(root: Path) -> dict | None:
    """The story props the timeline plays, or None."""
    try:
        raw = D.read_raw(root)
    except Exception:  # noqa: BLE001
        return None
    for t in raw.get("tracks") or []:
        if isinstance(t, dict) and t.get("id") == PREFIX:
            for c in t.get("clips") or []:
                if isinstance(c, dict) and c.get("id") == FILM_CLIP:
                    story = (c.get("props") or {}).get("story")
                    return story if isinstance(story, dict) else None
    return None


def compile_project(root: Path, data: dict | None = None) -> tuple[Report, str]:
    """Validate story.json and, without errors, write its tracks. (report, what happened to the timeline)."""
    root = Path(root)
    if data is None:
        data, why = read(root)
        if data is None:
            rep = Report(errors=[why])
            return rep, "nothing compiled"
    rep = build(root, data)
    if rep.errors or rep.compiled is None:
        last = "the timeline still plays the last good compile" if compiled_of(root) else "nothing is compiled yet"
        return rep, f"not compiled ({len(rep.errors)} error(s)): {last}"
    ok, why = apply_tracks(root, rep.tracks)
    if not ok:
        rep.errors.append(f"the timeline could not take the compile: {why}")
        return rep, "not compiled: the timeline refused it"
    return rep, f"compiled: {rep.summary}"


def stale_lines(root: Path) -> list[int]:
    """Lines whose words changed since the timeline was compiled (R18)."""
    comp = compiled_of(root)
    if not comp or not isinstance(comp.get("voice"), list):
        return []
    lines, _ = voice_lines(root, D.read_raw(root))
    now = voice_stamp(lines)
    was = comp["voice"]
    return [i + 1 for i in range(max(len(now), len(was))) if i >= len(now) or i >= len(was) or now[i] != was[i]]


def plays(root: Path, rep: Report) -> bool:
    """Whether the project's story tracks are the ones this build compiles."""
    raw = D.read_raw(root)
    have = {t.get("id"): t for t in raw.get("tracks") or [] if isinstance(t, dict) and is_story_track(t.get("id"))}
    want = {t["id"]: t for t in json.loads(json.dumps(rep.tracks))}
    return have == want


def check_issues(root: Path) -> list[Issue]:
    """What check and render say about a story project: R18, the story's errors and R7."""
    root = Path(root)
    if not story_path(root).is_file():
        return []
    out = []
    stale = stale_lines(root)
    if stale:
        which = f"line {stale[0]}" if len(stale) == 1 else f"lines {', '.join(map(str, stale[:6]))}"
        out.append(Issue("error", STORY_FILE, f"story.json was compiled from an older voice ({which} changed): run "
                                              'story(p, "write") again.'))
    data, why = read(root)
    if data is None:
        return out + [Issue("error", STORY_FILE, why)]
    rep = build(root, data)
    if not stale and not rep.errors and rep.compiled is not None and not plays(root, rep):
        out.append(Issue("error", STORY_FILE, "the timeline does not play story.json as it is now (an undo or redo, a "
                                              "hand edit, or pictures drawn since the last write): run "
                                              'story(p, "write") again.'))
    out += [Issue("error", STORY_FILE, e) for e in rep.errors[:MAX_ROWS]]
    if rep.todraw:
        out.append(Issue("error" if rep.missing else "warning", STORY_FILE, rep.r7()))
    out += [Issue("warning", STORY_FILE, w) for w in rep.warnings[:10]]
    return out


def preview_times(root: Path) -> list[float]:
    """One still per scene (its start + 0.6 s) and per shot, in film seconds."""
    comp = compiled_of(root)
    data, _ = read(root)
    if not comp or data is None:
        return []
    b = Build(Path(root), data)
    rep = b.run()
    if rep.errors or not getattr(b, "scenes", None):
        return []
    scenes = [round(min(out["at"] + 0.6, (out["at"] + out["end"]) / 2), 2) for out in b.scenes]
    shots = [round(c["t"] + 0.3, 2) for out in b.scenes for c in out["shots"]
             if not c.get("start") and c["t"] + 0.3 < out["end"]]
    return preview_pick(scenes, shots)


def preview_pick(scenes: list[float], shots: list[float], cap: int = 24) -> list[float]:
    """Over the cap, every scene keeps its still and the shots share what is left, spread over the film."""
    picked = list(dict.fromkeys(scenes))[:cap]
    rest = [t for t in dict.fromkeys(shots) if t not in picked]
    room = cap - len(picked)
    if room > 0 and rest:
        step = max(1, math.ceil(len(rest) / room))
        picked += rest[::step][:room]
    return sorted(picked)


def touched_story_tracks(raw: dict, ops: list) -> str:
    """The story track an edit batch would change, or ''."""
    tracks = [t for t in raw.get("tracks") or [] if isinstance(t, dict)]
    story_tracks = {t.get("id") for t in tracks if is_story_track(t.get("id"))}
    if not story_tracks:
        return ""
    clip_track = {c.get("id"): t.get("id") for t in tracks for c in t.get("clips") or [] if isinstance(c, dict)}
    for op in ops:
        if not isinstance(op, dict):
            continue
        name = op.get("op")
        tid = None
        if name in ("update_track", "remove_track"):
            tid = op.get("id")
        elif name == "add_track":
            tid = (op.get("track") or {}).get("id") if isinstance(op.get("track"), dict) else None
        elif name == "add_clip":
            tid = op.get("track")
        elif name in ("update_clip", "remove_clip", "move_clip", "split_clip", "set_keyframes", "trim_clip"):
            tid = clip_track.get(op.get("id"))
            if name == "move_clip" and is_story_track(op.get("track")):
                tid = op.get("track")
        elif name in ("ripple_delete", "insert_gap"):
            chosen = op.get("tracks")
            hit = story_tracks if chosen in (None, "all") else {t for t in chosen or [] if t in story_tracks}
            tid = next(iter(sorted(hit)), None)
        elif name == "set":
            m = re.match(r"^tracks\.(\d+)", str(op.get("path") or ""))
            if m and int(m.group(1)) < len(tracks):
                tid = tracks[int(m.group(1))].get("id")
            elif str(op.get("path") or "") == "tracks":
                tid = sorted(story_tracks)[0]
        if is_story_track(tid):
            return str(tid)
    return ""

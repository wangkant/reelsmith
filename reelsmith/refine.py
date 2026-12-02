"""Self-refinement a model cannot wave through. The tool lays the film's drawings side by side (a row per person, per
thing, the places), and after a render each film picture beside its line and its plan; it asks narrow questions whose
answers must point at ids, makes the model name its weakest pictures, draws those again and keeps the better of each
before/after pair. Before any drawing, the screenplay's two weakest lines are rewritten or kept with a reason."""
from __future__ import annotations

import colorsys
import hashlib
import json
import re
import shutil
from pathlib import Path

from . import document as D
from . import story as S

STATE = Path("build") / "refine.json"
OUT = Path("build") / "refine"
TILE_H = 340                    # a standing person's height on a comparison sheet
SHEET_W = 1800
PER_SHEET = 13                  # tiles on one comparison sheet
PAPER = (246, 242, 233)
CLEAR_BG = (170, 205, 240)
NEW_HUE = 0.15                  # share of a drawing's colour in a hue neither its model sheet nor its things have
LOST_HUE = 0.25                 # a hue this much of the model sheet's colour that a drawing has none of
WORDS_MIN = 3
FONTS = ("C:/Windows/Fonts/msyh.ttc", "C:/Windows/Fonts/simhei.ttf", "/System/Library/Fonts/PingFang.ttc",
         "/System/Library/Fonts/STHeiti Light.ttc", "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
         "/usr/share/fonts/noto-cjk/NotoSansCJK-Regular.ttc", "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
         "/usr/share/fonts/google-noto-cjk/NotoSansCJK-Regular.ttc")
HUES = ("red", "orange", "yellow", "yellow-green", "green", "teal", "cyan", "sky blue", "blue", "violet", "magenta",
        "pink")
SAME_HEAD = re.compile(r"^(?:same|ok|okay|fine|nothing|none|no difference|一样|相同|没问题)\s*[:：,，;；\-–—]?\s*(.*)$",
                       re.I)
KEEP_HEAD = re.compile(r"^(?:keep|保留)\s*[:：,，;；\-–—]?\s*(.*)$", re.I)
PICK_HEAD = re.compile(r"^(before|after|old|new)\s*[:：,，;；\-–—]?\s*(.*)$", re.I)
TRIES = None                    # tests replace it: (used, cap) of the project's drawing tries


def tries(root: Path) -> tuple[int, int] | None:
    if TRIES is not None:
        return TRIES(root)
    from .providers.draw import tries_left
    return tries_left(root)


def _state(root: Path) -> dict:
    try:
        data = json.loads((Path(root) / STATE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _save(root: Path, data: dict) -> None:
    D.write_json(Path(root) / STATE, data)


def weakest_n(drawings: int) -> int:
    """How many weakest pictures a film names: three from twelve drawings, fewer for a small film."""
    return 3 if drawings >= 12 else 2 if drawings >= 6 else 1


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z]{3,}|[㐀-鿿]", str(text or "").lower())


def _enough(text: str) -> bool:
    return len(re.findall(r"[A-Za-z]+", text)) >= WORDS_MIN or len(re.findall(r"[㐀-鿿]", text)) >= 4


def _flat(text) -> str:
    return " ".join(str(text or "").split())


# ------------------------------------------------------------------ pictures
def _font(size: int):
    from PIL import ImageFont
    for f in FONTS:
        if Path(f).is_file():
            try:
                return ImageFont.truetype(f, size), True
            except OSError:
                continue
    try:
        return ImageFont.load_default(size=size), False
    except TypeError:                   # Pillow before 10.1
        return ImageFont.load_default(), False


def _wrap(draw, text: str, font, width: int, cjk: bool) -> list[str]:
    if not cjk:
        text = re.sub(r"[^\x20-\x7e]+", "~", text)    # a bitmap font draws no CJK; the result's text has it
    out, cur = [], ""
    # ids break after an underscore; anything still too wide breaks between characters
    for tok in re.findall(r"[㐀-鿿]|[^\s_㐀-鿿]+_?\s*|_\s*|\s+", text):
        parts = [tok] if draw.textlength(tok, font=font) <= width else list(tok)
        for ch in parts:
            if cur and draw.textlength(cur + ch, font=font) > width:
                out.append(cur.rstrip())
                cur = ch.lstrip()
            else:
                cur += ch
    return out + ([cur.rstrip()] if cur.strip() else [])


def _flatten(img, bg=PAPER):
    from PIL import Image
    flat = Image.new("RGBA", img.size, bg + (255,))
    flat.alpha_composite(img.convert("RGBA"))
    return flat.convert("RGB")


def _tile(path: Path, scale: float | None = None, box: tuple | None = None, fit: tuple[int, int] | None = None,
          bg: tuple = PAPER):
    """A drawing on paper: cut to `box` (shares), scaled by `scale` or to fit `fit`, never larger than a sheet row."""
    from PIL import Image
    with Image.open(path) as im:
        img = im.convert("RGBA")
    if box:
        w, h = img.size
        img = img.crop((round(box[0] * w), round(box[1] * h), max(round(box[0] * w) + 1, round(box[2] * w)),
                        max(round(box[1] * h) + 1, round(box[3] * h))))
    if fit:
        scale = min(fit[0] / img.width, fit[1] / img.height)
    scale = scale or 1.0
    w, h = max(1, round(img.width * scale)), max(1, round(img.height * scale))
    k = min(1.0, 1.5 * TILE_H / h, (SHEET_W - 40) / w)
    return _flatten(img.resize((max(1, round(w * k)), max(1, round(h * k))), Image.Resampling.LANCZOS), bg)


def _sheet(title: str, tiles: list[tuple[str, object]], out: Path) -> Path:
    """Labelled tiles in rows on paper under a title; each label is the id an answer names."""
    from PIL import Image, ImageDraw
    font, cjk = _font(20)
    big, _ = _font(26)
    probe = ImageDraw.Draw(Image.new("RGB", (8, 8)))
    gap = 24
    rows, row, x = [], [], gap
    for label, img in tiles:
        w = max(img.width, 150)
        if row and x + w + gap > SHEET_W:
            rows.append(row)
            row, x = [], gap
        row.append((label, img, w))
        x += w + gap
    if row:
        rows.append(row)
    heads = _wrap(probe, title, big, SHEET_W - 2 * gap, cjk)
    top = gap + 34 * len(heads) + 10
    laid, y = [], top
    for r in rows:
        labels = [_wrap(probe, lb, font, w, cjk)[:5] for lb, _, w in r]
        h = max(img.height for _, img, _ in r) + 8 + 24 * max(len(lb) for lb in labels)
        laid.append((r, labels, y, h))
        y += h + gap
    sheet = Image.new("RGB", (SHEET_W, y), (255, 255, 255))
    draw = ImageDraw.Draw(sheet)
    for i, line in enumerate(heads):
        draw.text((gap, gap + 34 * i), line, fill=(20, 20, 20), font=big)
    for r, labels, y0, h in laid:
        x = gap
        img_h = max(img.height for _, img, _ in r)
        for (label, img, w), lines in zip(r, labels):
            sheet.paste(img, (x + (w - img.width) // 2, y0 + img_h - img.height))
            for k, line in enumerate(lines):
                draw.text((x, y0 + img_h + 6 + 24 * k), line, fill=(150, 30, 30), font=font)
            x += w + gap
    out.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out, "PNG")
    return out


def _hues(path: Path) -> list[float] | None:
    """How a drawing's filled areas split over the hues and grey: shares of its coloured pixels (paper, white, lines
    and the thin grey edges of lines are left out, so a sheet on paper and a cut-out compare)."""
    from PIL import Image, ImageFilter
    try:
        with Image.open(path) as im:
            img = im.convert("RGBA")
    except OSError:
        return None
    img.thumbnail((240, 240))
    raw = img.filter(ImageFilter.ModeFilter(5)).tobytes()
    bins = [0] * (len(HUES) + 1)
    for i in range(0, len(raw), 4):
        if raw[i + 3] < 128:
            continue
        h, s, v = colorsys.rgb_to_hsv(raw[i] / 255, raw[i + 1] / 255, raw[i + 2] / 255)
        if s >= 0.25 and v >= 0.3:
            bins[int(h * len(HUES)) % len(HUES)] += 1
        elif s < 0.12 and 0.45 <= v <= 0.88:
            bins[-1] += 1
    total = sum(bins)
    return [x / total for x in bins] if total >= 30 else None


def _near(shares: list[float], i: int) -> float:
    """A hue's share with its two neighbours (a red that leans pink is still red); grey alone."""
    n = len(HUES)
    return shares[i] if i == n else shares[(i - 1) % n] + shares[i] + shares[(i + 1) % n]


COLOUR_WORDS = {"red": 0, "crimson": 0, "scarlet": 0, "maroon": 0, "orange": 1, "ochre": 1, "yellow": 2, "gold": 2,
                "golden": 2, "green": 4, "teal": 5, "turquoise": 5, "cyan": 6, "blue": 8, "navy": 8, "azure": 7,
                "purple": 9, "violet": 9, "indigo": 9, "lilac": 9, "lavender": 9, "magenta": 10, "pink": 11,
                "grey": 12, "gray": 12, "silver": 12}


def _words_flag(words: str, sheet: list[float] | None) -> dict | None:
    """A colour the description names that its model sheet shows none of."""
    if not sheet:
        return None
    for w in re.findall(r"[a-z]+", str(words or "").lower()):
        i = COLOUR_WORDS.get(w)
        if i is not None and _near(sheet, i) < 0.01:
            return {"what": f'no {w} though its words say "{w}"', "cls": (*HUES, "grey")[i]}
    return None


def _colour_flag(pose: list[float] | None, sheet: list[float] | None, things: list[list[float]]) -> dict | None:
    """What a drawing's colours say against its model sheet: a colour of its own, or one of the sheet's missing."""
    if not pose or not sheet:
        return None
    names = (*HUES, "grey")
    new = [(p, i) for i, p in enumerate(pose) if p >= NEW_HUE and _near(sheet, i) < 0.02
           and all(_near(t, i) < 0.02 for t in things)]
    if new:
        p, i = max(new)
        return {"what": f"{names[i]} over {round(100 * p)}% of its colour that the model sheet does not have",
                "cls": names[i]}
    lost = [(s, i) for i, s in enumerate(sheet) if s >= LOST_HUE and _near(pose, i) < 0.02]
    if lost:
        return {"what": f"none of the model sheet's {names[max(lost)[1]]}", "cls": names[max(lost)[1]]}
    return None


def _says_colour(text: str, cls: str) -> bool:
    """Whether an answer names the measured colour (or a neighbouring one: gold for orange, cream for white)."""
    from . import measure as M
    said = M.colours_said(text)
    return any(M.near(s, cls) or {s, cls} <= {"white", "grey"} for s in said)


# ------------------------------------------------------------------ what the film has drawn
def _assets(root: Path) -> dict:
    try:
        return D.read_raw(root).get("assets") or {}
    except (OSError, ValueError):
        return {}


def _file(root: Path, assets: dict, aid: str) -> Path | None:
    entry = assets.get(aid)
    if not isinstance(entry, dict) or entry.get("kind") != "image":
        return None
    path = Path(root) / str(entry.get("path") or "")
    return path if path.is_file() else None


def _builder(root: Path, story: dict):
    try:
        b = S.Build(root, story)
        b.story = S.Story.model_validate(story)
        b.stage = S._stage(root, b.story.look)
        b.fig_h = float(b.stage["figure"]) * b.H
        return b
    except Exception:  # noqa: BLE001 - without a scale, tiles are fitted to one height
        return None


def inventory(root: Path, story: dict) -> dict:
    """The rows to compare: per person their model sheet then every drawing of them, per thing its own picture then
    every drawing it is in, per place its plate; with the keys an answer uses."""
    cast, props, sets = story.get("cast") or {}, story.get("props") or {}, story.get("sets") or {}
    assets = _assets(root)
    rows, used = {}, set()

    def key(name: str, kind: str) -> str:
        k = name if name not in used else f"{name}_{kind}"
        used.add(k)
        return k

    for cid, c in cast.items():
        if c.get("pair"):
            continue
        ids = [(f"{cid}_{p}", cid, p) for p in c.get("poses") or []]
        ids += [(f"{pid}_{p}", pid, p) for pid, q in cast.items() if cid in (q.get("pair") or [])
                for p in q.get("poses") or []]
        ids = [x for x in ids if _file(root, assets, x[0])]
        # without a model sheet (a stock person), the first drawing is the one the others are held to
        ref = f"{cid}_sheet" if _file(root, assets, f"{cid}_sheet") else ids[0][0] if ids else ""
        if ids and (ref != ids[0][0] or len(ids) > 1):
            ids = [x for x in ids if x[0] != ref]
            rows[key(cid, "person")] = {"kind": "person", "id": cid, "ref": ref, "ids": ids,
                                        "words": c.get("who") or "", "lead": bool(c.get("lead"))}
    for tid, pr in props.items():
        own = pr.get("asset") or tid
        if pr.get("bubble") or not _file(root, assets, own):
            continue
        ids = [(f"{cid}_{p}", cid, p, how) for cid, c in cast.items() for how in ("holds", "beside")
               for p, t in (c.get(how) or {}).items() if t == tid and _file(root, assets, f"{cid}_{p}")]
        if ids:
            rows[key(tid, "thing")] = {"kind": "thing", "id": tid, "ref": own, "ids": ids,
                                       "words": pr.get("what") or "", "w": float(pr.get("w") or 0.2)}
    for sid, s in sets.items():
        plate = s.get("plate") or f"{sid}_plate"
        if _file(root, assets, plate):
            rows[key(sid, "place")] = {"kind": "place", "id": sid, "ref": plate, "ids": [], "words": s.get("what") or ""}
    return rows


def candidates(root: Path, story: dict) -> list[str]:
    """Drawings a model may name as weakest: every pose, thing and plate (a model sheet is the reference)."""
    out = []
    for row in inventory(root, story).values():
        out += [x[0] for x in row["ids"]]
        if row["kind"] != "person":
            out.append(row["ref"])
    return list(dict.fromkeys(out))


def _things_of(story: dict, cid: str, pose: str) -> list[str]:
    cast, props = story.get("cast") or {}, story.get("props") or {}
    c = cast.get(cid) or {}
    tids = [t for t in ((c.get("holds") or {}).get(pose), (c.get("beside") or {}).get(pose)) if t]
    return [(props.get(t) or {}).get("asset") or t for t in tids]


def compare_sheets(root: Path, story: dict) -> tuple[list[str], dict, dict]:
    """(sheet paths in order of importance, rows, measured flags {row key: {id: what}}): people, things, places."""
    root = Path(root)
    rows = inventory(root, story)
    assets = _assets(root)
    b = _builder(root, story)
    out_dir = root / OUT
    for old in out_dir.glob("compare-*.png") if out_dir.is_dir() else ():
        old.unlink(missing_ok=True)
    flags: dict[str, dict[str, str]] = {}
    hue_cache: dict[str, list[float] | None] = {}

    def hues(aid: str) -> list[float] | None:
        if aid not in hue_cache:
            f = _file(root, assets, aid)
            hue_cache[aid] = _hues(f) if f else None
        return hue_cache[aid]

    def pose_scale(cid: str, pose: str, f: Path) -> float:
        from PIL import Image
        with Image.open(f) as im:
            h = im.height
        k = b.pose_k(cid, pose) if b is not None else 1.0
        return TILE_H / h * k

    people = [k for k, r in rows.items() if r["kind"] == "person"]
    people.sort(key=lambda k: (not rows[k]["lead"], -len(rows[k]["ids"])))
    sheets: list[str] = []
    n = 0
    pending: list[tuple[str, object]] = []
    titles: list[str] = []
    keys: list[str] = []

    def flush(force: bool = False):
        nonlocal n, pending, titles, keys
        if pending and (force or len(pending) >= PER_SHEET):
            n += 1
            path = out_dir / f"compare-{n:02d}_sheet.png"
            _sheet("; ".join(titles), pending, path)
            sheets.append(path.relative_to(root).as_posix())
            for k in dict.fromkeys(keys):
                rows[k].setdefault("sheets", []).append(sheets[-1])
            pending, titles, keys = [], [], []

    cast = story.get("cast") or {}
    for key in people:
        row = rows[key]
        ref = _file(root, assets, row["ref"])
        sheet_hues = hues(row["ref"])
        flag = _words_flag(row["words"], sheet_hues) if row["ref"].endswith("_sheet") else None
        if flag:
            flags.setdefault(key, {})[row["ref"]] = flag
        tiles = []
        for aid, cid, pose in row["ids"]:
            f = _file(root, assets, aid)
            tiles.append((aid, _tile(f, pose_scale(cid, pose, f))))
            if pose in ((cast.get(cid) or {}).get("wears") or {}) or (cast.get(cid) or {}).get("pair"):
                continue
            flag = _colour_flag(hues(aid), sheet_hues, [h for t in _things_of(story, cid, pose) if (h := hues(t))])
            if flag:
                flags.setdefault(key, {})[aid] = flag
        for k in range(0, len(tiles), PER_SHEET - 1):
            part = tiles[k:k + PER_SHEET - 1]
            if len(pending) + len(part) + 1 > PER_SHEET:
                flush(True)
            what = "MODEL SHEET" if row["ref"].endswith("_sheet") else "REFERENCE"
            pending += [(f"{row['ref']} ({what} of {key})", _tile(ref, fit=(TILE_H * 2, TILE_H)))] + part
            titles.append(f"{key}: model sheet, then every drawing of {key} at one scale")
            keys.append(key)
        if row["lead"]:
            flush(True)         # the lead's drawings on sheets of their own, first
    flush(True)
    for key, row in rows.items():
        if row["kind"] != "thing":
            continue
        own = _file(root, assets, row["ref"])
        from PIL import Image
        with Image.open(own) as im:
            ow = im.width
        scale = (TILE_H / b.fig_h * row["w"] * b.W / ow) if b is not None else None
        own_tile = (f"{row['ref']} (its own picture)", _tile(own, scale) if scale else _tile(own, fit=(TILE_H, TILE_H)))
        tiles = []
        for aid, cid, pose, how in row["ids"]:
            f = _file(root, assets, aid)
            box = _thing_box(f, how)
            tiles.append((f"{aid} ({how})", _tile(f, pose_scale(cid, pose, f), box)))
        # every part of a long row starts with the thing's own picture, as a person's starts with the model sheet
        for k in range(0, len(tiles), PER_SHEET - 1):
            part = [own_tile] + tiles[k:k + PER_SHEET - 1]
            if len(pending) + len(part) > PER_SHEET:
                flush(True)
            pending += part
            titles.append(f"thing {key}: its own picture, then every drawing it is in, cut to it, at one scale")
            keys.append(key)
    flush(True)
    place_keys = [k for k, r in rows.items() if r["kind"] == "place"]
    for k in range(0, len(place_keys), 8):
        pending = [(f"{rows[p]['ref']} (place {p})", _tile(_file(root, assets, rows[p]["ref"]), fit=(420, 760)))
                   for p in place_keys[k:k + 8]]
        titles = ["the places: is the floor clear where people stand, and the wall full of the place's things?"]
        keys = place_keys[k:k + 8]
        flush(True)
    return sheets, rows, flags


MENDED = OUT / "mended"


def _odd(root: Path, story: dict, only: set[str] | None = None) -> dict[str, dict]:
    """Drawings whose thing stands at another size against the people than in its other drawings."""
    b = _builder(root, story)
    try:
        odd = b.odd_sizes() if b is not None else []
    except Exception:  # noqa: BLE001
        odd = []
    out: dict[str, dict] = {}
    for aid, pid, k in odd:
        if only is None or aid in only:
            out[aid] = {"what": f"the {pid} {k:.1f}x the size it has against the head in its other drawings",
                        "fix": f"the {pid} as big against the people as in its other drawings "
                               f"({'smaller' if k > 1 else 'bigger'}: {1 / k:.1f}x of now)"}
    return out


def _head_kept(before: Path, after: Path) -> bool:
    """The head reads about as tall after a mend as before it (people are sized by their heads)."""
    from .providers.draw import head_of
    a, b = head_of(before), head_of(after)
    if not a:
        return True
    if not b:
        return False
    k = (b[3] - b[1]) / max(1e-6, a[3] - a[1])
    return 0.75 <= k <= 1.33


def measure_drawings(root: Path, story: dict) -> tuple[dict[str, str], dict[str, dict], dict[str, dict], dict]:
    """What code finds in the film's drawings: ({id: what the tool mended in the file, its original kept in
    build/refine/mended}, {id: {"what", "fix"}} to draw again, {id: {"who", "what", "cls"}} colours eyes must name,
    {id: what the words and the drawings disagree on})."""
    from . import measure as M
    root = Path(root)
    assets = _assets(root)
    mended, measured, asks, notes = {}, {}, {}, {}
    try:
        found = M.findings(story, lambda aid: _file(root, assets, aid))
    except Exception:  # noqa: BLE001 - a drawing the measure cannot read is left to the eyes
        found = {}
    for aid, f in found.items():
        path = _file(root, assets, aid)
        if f.get("note"):
            notes[aid] = f"{f['what']}: {f['fix']}"
            continue
        if f.get("ask"):
            asks[aid] = {"who": f["who"], "what": f["what"], "cls": f["ask"]}
        if f.get("mend") and path is not None:
            keep = root / MENDED / f"{aid}{path.suffix}"
            keep.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, keep)
            if M.mend(path, f["mend"], f.get("pair"), f.get("avoid")) and _head_kept(keep, path):
                mended[aid] = f["what"]
            elif path.read_bytes() != keep.read_bytes():
                # a mend that loses the head would size the person wrong: the drawing is drawn again instead
                shutil.copy2(keep, path)
                keep.unlink(missing_ok=True)
                measured[aid] = {"what": f["what"], "fix": f["fix"]}
            else:
                keep.unlink(missing_ok=True)
        elif not f.get("ask"):
            measured[aid] = {"what": f["what"], "fix": f["fix"]}
    for aid, m in _odd(root, story).items():
        if aid in measured:
            measured[aid] = {k: f"{measured[aid][k]}; {m[k]}" for k in ("what", "fix")}
        else:
            measured[aid] = m
    return mended, measured, asks, notes


def _mended_sheet(root: Path, mended: dict) -> str | None:
    """Each mend as its original beside the mended file, so a wrong mend is seen and undone."""
    assets = _assets(root)
    tiles = []
    for aid in mended:
        new = _file(root, assets, aid)
        old = next((p for p in (root / MENDED).glob(f"{aid}.*")), None) if (root / MENDED).is_dir() else None
        if new is None or old is None:
            continue
        # on blue, so what was left clear shows
        tiles += [(f"{aid} ORIGINAL", _tile(old, fit=(TILE_H, TILE_H * 1.2), bg=CLEAR_BG)),
                  (f"{aid} MENDED: {mended[aid][:60]}", _tile(new, fit=(TILE_H, TILE_H * 1.2), bg=CLEAR_BG))]
    if not tiles:
        return None
    path = root / OUT / "mended_sheet.png"
    _sheet("Mended by the tool: each original beside its mend (undo a wrong one)", tiles, path)
    return path.relative_to(root).as_posix()


def _undo(root: Path, raw, mended: dict) -> tuple[list[str], list[str]]:
    """Put the originals of mends named in "undo" back; (undone ids, problems)."""
    if not raw:
        return [], []
    items = raw if isinstance(raw, dict) else {str(a): "" for a in raw} if isinstance(raw, list) else {str(raw): ""}
    done, probs = [], []
    assets = _assets(root)
    for aid in items:
        old = next((p for p in (root / MENDED).glob(f"{aid}.*")), None) if (root / MENDED).is_dir() else None
        cur = _file(root, assets, aid)
        if aid not in mended or old is None or cur is None:
            probs.append(f'"undo" {aid}: not a drawing the tool mended ({", ".join(mended) or "none"}).')
            continue
        shutil.copy2(old, cur)
        done.append(aid)
    return done, probs


def _thing_box(f: Path, how: str) -> tuple | None:
    """Where the thing is in a drawing, as shares: beside, its solid mass; held, everything above the knees (a found
    hand point misses a thing held up or in the other hand too often to cut tighter)."""
    if how == "beside":
        from .providers.draw import thing_in
        box = thing_in(f)
        if box:
            return (max(0.0, box[0] - 0.05), max(0.0, box[1] - 0.05), min(1.0, box[2] + 0.05), min(1.0, box[3] + 0.05))
        return None
    return (0.0, 0.0, 1.0, 0.8)


# ------------------------------------------------------------------ the screenplay, before any drawing
PICTURE_KEYS = ("who", "does", "holds", "by", "with", "where", "thing", "mark", "bubble", "card", "stamp")


def _line_pictures(line: dict) -> list[dict]:
    return [{k: p.get(k) for k in PICTURE_KEYS} for p in line.get("pictures") or [] if isinstance(p, dict)]


def _line_digest(line: dict) -> str:
    """What the line's pictures show: a new part, link or comma is no rewrite."""
    return hashlib.sha1(json.dumps(_line_pictures(line), ensure_ascii=False, sort_keys=True).encode("utf-8")
                        ).hexdigest()[:16]


def _line_words(line: dict, ids: set[str] = frozenset()) -> set[str]:
    vals = [json.dumps(v, ensure_ascii=False) for p in _line_pictures(line) for v in p.values() if v]
    return _keep_words(re.sub(r'"(?:who|does)"', " ", " ".join(vals)), ids)


def _keep_words(text: str, ids: set[str] = frozenset()) -> set[str]:
    """Words a reason shares with a picture: no cast or thing ids (in nearly every line) and no single characters."""
    low = str(text or "").lower()
    cjk = {a + b for a, b in zip(low, low[1:]) if re.fullmatch(r"[㐀-鿿]{2}", a + b)}
    words = {w for w in re.findall(r"[a-z]{3,}", low)} | cjk
    return words - {"the", "and", "her", "his", "with"} - {i.lower() for i in ids} - {
        p for i in ids for p in i.lower().split("_")}


IT = re.compile(r"\b(?:it|its)\b", re.I)


def _thing_lost(line: dict) -> str | None:
    """A rewrite that took a thing out of a picture but still has the hands on "it": nothing is drawn to touch."""
    for k, p in enumerate(line.get("pictures") or [], 1):
        if isinstance(p, dict) and not (p.get("by") or p.get("holds") or p.get("thing")) and IT.search(
                str(p.get("does") or "")):
            return (f'picture {k} says "{IT.search(str(p["does"])).group(0)}" ("{p["does"]}") but draws no thing: '
                    'name what the hands are on, or give the picture that thing with "holds".')
    return None


def storyboard(root: Path, data: dict) -> list[str]:
    """One compact row per line: its number, part and link, the narration, then each picture's who/does/holds/by."""
    try:
        lines, _ = S.voice_lines(Path(root), D.read_raw(Path(root)))
    except Exception:  # noqa: BLE001 - the table reads without the narration
        lines = []
    said = {ln.i: ln.text for ln in lines}
    rows = []
    for ln in data.get("lines") or []:
        if not isinstance(ln, dict):
            continue
        n = ln.get("n")
        head = "/".join(x for x in (ln.get("part"), ln.get("link")) if x)
        pics = []
        for p in ln.get("pictures") or []:
            if not isinstance(p, dict):
                continue
            bits = [f"{p.get('who')} {p.get('does')}"]
            bits += [f"holds {p['holds']}"] if p.get("holds") else []
            bits += [f"by {p['by']}"] if p.get("by") else []
            w = p.get("with") if isinstance(p.get("with"), dict) else None
            bits += [f"with {w.get('who')} {w.get('does')}"] if w else []
            bits += [f"{k} {p[k]}" for k in ("mark", "bubble", "card", "stamp") if p.get(k)]
            pics.append(("@" + str(p["where"]) + " " if p.get("where") else "") + ", ".join(bits))
        rows.append(f"{n} {head}: \"{said.get(n, '')}\" | " + " / ".join(pics))
    return rows


def _pictures_digest(data: dict) -> str:
    return hashlib.sha1(json.dumps({str(ln.get("n")): _line_digest(ln) for ln in data.get("lines") or []
                                    if isinstance(ln, dict)}, sort_keys=True).encode("utf-8")).hexdigest()[:16]


def screenplay_due(root: Path) -> bool:
    """The storyboard is asked once the pictures are planned, and again whenever they changed since it was answered
    (drawings already made do not skip it)."""
    from . import picplan as P
    st = _state(root).get("screenplay") or {}
    if st.get("asked") and not st.get("done"):
        return False
    if not P._read(root, P.DRAW_STATE).get("first"):
        return False
    if not st.get("done"):
        return True
    from .direct import read
    data, _ = read(root)
    return bool(st.get("digest")) and st["digest"] != _pictures_digest(data or {})


def _need_lines(data: dict) -> int:
    return 2 if len(data.get("lines") or []) >= 4 else 1


KIND_TITLE = {"alone": "The lead alone too long", "same": "One picture over and over",
              "inner": "Too little inner life", "ending": "The ending shows the opening again",
              "hands": "Empty hands", "quiet": "Too long with nothing felt",
              "aka": "A thing the narration names with no word for it",
              "state": "A thing the narration describes otherwise than its look",
              "pose": "Idle poses"}


def measured(root: Path, data: dict):
    """The storyboard's measured weak spots, timed by the narration when it is spoken."""
    from . import storyboard as B
    try:
        lines, _ = S.voice_lines(Path(root), D.read_raw(Path(root)))
    except Exception:  # noqa: BLE001 - lines not spoken yet are timed by their length
        lines = []
    return B.measure(data, lines)


def _findings(faults: list, only: dict) -> list[str]:
    rows, said = [], set()
    for f in faults:
        if not any(f.kind in only.get(str(n), []) for n in f.lines):
            continue
        if f.kind not in said:
            said.add(f.kind)
            rows.append(KIND_TITLE[f.kind] + (f": {f.head}." if f.head else ":"))
        rows.append(f"- {f.text}")
    return rows


def screenplay_ask(root: Path, data: dict, fresh: bool = True) -> str:
    """The storyboard and the ask for its weakest lines; drawing waits for the answer. Lines the measures name must
    be changed as shown or kept with what they show instead. Asked again, the lines keep the words they had when
    first asked, so a rewrite in between still counts."""
    from . import storyboard as B
    k = _need_lines(data)
    got = measured(root, data)
    faults = got.faults
    offer = (["Only you can say what a bubble or a stamp shows (the tool adds marks and number cards by itself); "
              "these pictures may take one, optional and not asked:", *(f"- {s}" for s in got.suggest)]
             if got.suggest else [])
    before = _state(root).get("screenplay") or {}
    # asked again after a change: the lines changed since the last answer count as rewritten
    base = before.get("answered") if before.get("done") else None
    now = {str(ln.get("n")): _line_digest(ln) for ln in data.get("lines") or [] if isinstance(ln, dict)}
    changed = sorted((n for n in now if base and base.get(n) not in (None, now[n])), key=int)
    if fresh:
        flagged = B.flagged(faults)
        hands = {}
        for f in faults:
            if f.kind == "hands":
                for n, kk in f.pics:
                    hands.setdefault(str(n), []).append(kk)
        _save(root, {**_state(root), "screenplay": {"asked": True, "done": False, "need": k, "flagged": flagged,
                                                    "hands": hands,
                                                    "lines": {n: (base or now).get(n, d) for n, d in now.items()},
                                                    **({"answered": base} if base else {})}})
    else:
        flagged = (_state(root).get("screenplay") or {}).get("flagged") or {}
    head = ["Storyboard (one row per line: part/link, the narration, each picture's who and does):",
            *storyboard(root, data), *offer]
    if not flagged:
        return "\n".join([*head,
                          f"Before any drawing, name the {k} weakest line(s) of this storyboard: where a picture shows "
                          "least of what its line says, or the plot jumps. Rewrite them in the screenplay and direct "
                          'again with the answer: story(p, "direct", script={...}, answers={"4": "rewrote: <what the '
                          'pictures show now>", "9": "keep: <what its pictures show that makes it strong>"}). '
                          "\"rewrote\" needs that line's pictures (who, does, holds, by, with, mark, bubble, card) changed; "
                          '"keep" needs a reason about its pictures ("keep: the key held high says what she wants"), '
                          "each line once. Drawing is refused until then."
                          + (f" Lines {', '.join(changed)} changed since the storyboard was last answered: "
                             '"rewrote: <what changed>" answers them.' if changed else "")])
    named = sorted(flagged, key=int)
    more = k - len(named)
    return "\n".join([*head,
                      "Measured against a good film, the storyboard is weak at these lines. Change each named line "
                      "in the screenplay as its example shows (Now -> after: copy the after and put your own words "
                      "where it has <...>); the tool measures the lines again.",
                      *_findings(faults, flagged),
                      f"Then direct again with the changed screenplay and one answer for each of lines "
                      f"{', '.join(named)}: story(p, "
                      f'"direct", script={{...}}, answers={{"{named[0]}": "rewrote: <what its pictures show now>"'
                      + "".join(f', "{n}": "rewrote: ..."' for n in named[1:3]) + "}). A named line is measured "
                      'again: "keep" answers it only once the measures no longer name it (a change to another '
                      "line fixed it)."
                      + (f" Name {more} more weak line(s) of your own too, rewrote or keep." if more > 0 else "")
                      + " Drawing is refused until then."])


def _filled(line: dict, ks: list[int]) -> bool:
    """Every picture named for empty hands now has something in someone's hands."""
    pics = [p for p in line.get("pictures") or [] if isinstance(p, dict)]
    for kk in ks:
        p = pics[kk - 1] if 0 < kk <= len(pics) else {}
        w = p.get("with") if isinstance(p.get("with"), dict) else {}
        if not (p.get("holds") or p.get("touch") or w.get("holds")):
            return False
    return True


def _still(faults: list, n: str, kinds: list[str], st: dict, line: dict) -> list:
    """The findings still naming a line for the kinds it was named for. Empty hands is a share of the whole film:
    a line whose named pictures were filled has done its part, even while the share counts the next pictures."""
    ks = (st.get("hands") or {}).get(n)
    return [f for f in faults if n in map(str, f.lines) and f.kind in kinds
            and not (f.kind == "hands" and ks and _filled(line, ks))]


def screenplay_answer(root: Path, data: dict, answers: dict) -> str | None:
    """None when the answer names the weakest lines and each was rewritten or kept with a reason, every line the
    measures named among them and no rewritten one still weak the same way; else the fix."""
    st = _state(root).get("screenplay") or {}
    if not st.get("asked") or st.get("done"):
        return None
    flagged = st.get("flagged") or {}
    k = max(int(st.get("need") or 2), len(flagged))
    lines = {str(ln.get("n")): ln for ln in data.get("lines") or [] if isinstance(ln, dict)}
    now = {n: _line_digest(ln) for n, ln in lines.items()}
    probs, good, seen = [], 0, set()
    still = None
    for n, text in (answers or {}).items():
        n = re.sub(r"\D", "", str(n))
        text = _flat(text)
        if n not in now:
            probs.append(f'line "{n}" is not a line of the screenplay (lines {", ".join(now)}).')
            continue
        if n in seen:
            probs.append(f"line {n} is answered twice: name {k} different lines.")
            continue
        seen.add(n)
        keep = KEEP_HEAD.match(text)
        rew = re.match(r"^(?:rewrote|rewritten|changed|rewrite|改写|改了)\s*[:：,，]?\s*(.*)$", text, re.I)
        if keep:
            if not _enough(keep.group(1)):
                probs.append(f'line {n}: say why it stays after "keep:" in a sentence of its own.')
                continue
            # a reason is about what the line's pictures show, not a verdict ("it is already strong")
            ids = set(data.get("cast") or {}) | set(data.get("things") or {}) | set(data.get("sets") or {})
            if not _keep_words(keep.group(1), ids) & _line_words(lines[n], ids):
                probs.append(f'line {n}: after "keep:" say what its pictures show that makes it strong (who, what '
                             "they do or hold), not only that it is fine.")
                continue
            if n in flagged:
                # a measured weakness is answered by a number, not a sentence: kept only once it measures well
                if still is None:
                    still = measured(root, data).faults
                left = _still(still, n, flagged[n], st, lines[n])
                if left:
                    probs.append(f'line {n} was named by the measures and still measures weak, so "keep" does not '
                                 "answer it: change it as shown, then answer \"rewrote\". " + " ".join(f.text
                                                                                             for f in left))
                    continue
        elif rew:
            # a thing's missing words are added in things, not in the line's pictures
            if (st.get("lines") or {}).get(n) == now[n] and not set(flagged.get(n) or ["?"]) <= {"aka", "state"}:
                probs.append(f'line {n} is answered "rewrote" but its pictures are the same as when it was asked: '
                             "change its pictures in the screenplay, or answer \"keep: <why>\".")
                continue
            if n in flagged:
                # a named line is measured again: changed but weak the same way is no rewrite
                if still is None:
                    still = measured(root, data).faults
                left = _still(still, n, flagged[n], st, lines[n])
                if left:
                    probs.append(f"line {n} changed but is still weak the same way: " + " ".join(f.text for f in left))
                    continue
                lost = _thing_lost(lines[n])
                if lost:
                    probs.append(f"line {n}: {lost}")
                    continue
        else:
            probs.append(f'line {n}: start the answer with "rewrote: " (the line changed) or "keep: " and why.')
            continue
        good += 1
    missing = [n for n in sorted(flagged, key=int) if n not in seen]
    if missing:
        probs.append("the measures named line(s) " + ", ".join(f"{n} ({', '.join(flagged[n])})" for n in missing)
                     + ': answer each: "rewrote: ..." after changing it as its example shows.')
    if not probs and good < k:
        probs.append(f"name {k} lines (got {good}): the weakest of the storyboard, each rewrote or keep.")
    if probs:
        return " ".join(probs)
    _save(root, {**_state(root), "screenplay": {**st, "done": True, "answers": answers,
                                                "digest": _pictures_digest(data), "answered": now}})
    return None


def screenplay_wait(root: Path) -> str | None:
    st = _state(root).get("screenplay") or {}
    if st.get("asked") and not st.get("done"):
        return ('before any drawing, answer for the storyboard\'s weakest lines: story(p, "direct", script={...}, '
                'answers={"<line>": "rewrote: <what changed>" or "keep: <what its pictures show>"}) (story(p, '
                '"direct") shows the '
                "storyboard again).")
    return None


# ------------------------------------------------------------------ the drawings, once all are drawn
SHEETS_AT_ONCE = 6              # the pictures one MCP result shows: a longer comparison is asked in parts
CONTRAST = re.compile(r"\b(?:but|however|though|although|except)\b|但|不过|可是", re.I)
FAULT = re.compile(r"\b(?:no|not|none|never|without|wrong|missing|lacks?|lost|differs?|different|instead|too|extra|"
                   r"broken|blocked|cluttered|empty|bare|but|however|except|should|needs?)\b|n't|缺|错|不|没有|多了", re.I)
POSITIVE = re.compile(r"\b(?:same|match(?:es|ing)?|fine|ok|okay|good|correct|consistent|right|identical|as (?:on|in) "
                      r"the)\b|一样|相同|没问题|一致", re.I)
PLAIN = {"the", "and", "with", "its", "are", "has", "have", "there", "this", "that", "plate", "place", "see", "seen",
         "shows", "show", "floor", "wall", "walls", "clear", "full", "both", "two", "things", "thing", "all", "one",
         "for", "from", "where", "people", "stand", "back", "behind", "front", "same"}


def compare_due(root: Path, rep=None) -> bool:
    """Every drawing of a picture film is there and its comparison is not finished."""
    from . import picplan as P
    st = _state(root).get("compare") or {}
    if st.get("status") == "done":
        return False
    draw = P._read(root, P.DRAW_STATE)
    if not draw.get("first") or not draw.get("done"):
        return False
    if rep is not None:
        return not any(m in rep.prompts for m in rep.missing)
    # the two steps list every drawing the film plans: a file per id is enough, no build (minutes on a long film)
    assets = _assets(root)
    return all(_file(root, assets, a) for a in [*draw["first"], *(draw.get("rest") or [])])


def redirect_done(root: Path) -> None:
    """A direct went through: the film is staged with the drawings the comparison changed."""
    st = _state(root).get("compare") or {}
    if st.get("redirect"):
        _save(root, {**_state(root), "compare": {**st, "redirect": False}})


def _story(root: Path) -> dict:
    data, _ = S.read(root)
    return data or {}


def _batches(sheets: list[str], rows: dict, first: str | None = None) -> list[dict]:
    """The comparison in parts of at most SHEETS_AT_ONCE pictures; a row is asked with the part showing its last
    sheet, and a part with no row of its own goes with the next."""
    order = ([first] if first else []) + sheets
    parts = [order[k:k + SHEETS_AT_ONCE] for k in range(0, len(order), SHEETS_AT_ONCE)] or [[]]
    out = [{"sheets": p, "rows": []} for p in parts]
    for key, row in rows.items():
        last = (row.get("sheets") or [None])[-1]
        i = next((i for i, p in enumerate(parts) if last in p), len(parts) - 1)
        out[i]["rows"].append(key)
    merged, carry = [], []
    for i, b in enumerate(out):
        b["sheets"] = carry + b["sheets"]
        carry = []
        if not b["rows"] and i < len(out) - 1:
            carry = b["sheets"]
            continue
        merged.append(b)
    return merged


def compare_ask(root: Path) -> str:
    """The comparison sheets and their questions (a part at a time), or the before/after pick when redrawings wait."""
    root = Path(root)
    st = _state(root).get("compare") or {}
    if st.get("status") == "pick":
        return pick_ask(root)
    if st.get("status") == "ask2":
        return _ask2(st)
    if st.get("status") == "retry":
        return _retry_ask(st)
    story = _story(root)
    if "measured" not in st:
        # measured once a comparison, before the sheets: what the tool mends is shown mended, beside its original
        mended, measured, asks, notes = measure_drawings(root, story)
        st = {**st, "mended": mended, "measured": measured, "asks": asks, "notes": notes,
              "mended_sheet": _mended_sheet(root, mended) if mended else None}
    sheets, rows, flags = compare_sheets(root, story)
    for aid, a in (st.get("asks") or {}).items():
        key = next((k for k, r in rows.items() if any(x[0] == aid for x in r["ids"])), None)
        if key:
            flags.setdefault(key, {})[aid] = {"what": a["what"], "cls": a["cls"]}
    first = st.get("mended_sheet") if st.get("mended") and st.get("mended_sheet") and \
        (root / st["mended_sheet"]).is_file() else None
    batches = _batches(sheets, rows, first)
    b = min(int(st.get("batch") or 0), len(batches) - 1)
    k = weakest_n(len(candidates(root, story)))
    _save(root, {**_state(root), "compare": {**st, "status": st.get("status") or "ask", "round": st.get("round") or 1,
                                            "flags": flags, "need": k, "batches": batches, "batch": b}})
    part, last = batches[b], b == len(batches) - 1
    out = ["Every drawing is there. Compare them before rendering (no drawing is spent on the sheets)"
           + (f", part {b + 1} of {len(batches)}" if len(batches) > 1 else "") + ": " + ", ".join(part["sheets"]) + "."]
    if b == 0 and st.get("mended"):
        out.append("Mended by the tool (measured, no drawing spent; " + (f"{first} shows each original beside its "
                   "mend" if first else "the originals are in build/refine/mended") + "): " + "; ".join(
            f"{a}: {w}" for a, w in st["mended"].items()) + '. A mend that broke the drawing is undone with "undo": '
            '{"<id>": "<what the mend broke>"} in the answer.')
    if b == 0 and st.get("measured"):
        out.append("Measured and drawn again with the tool's fix whatever you answer (you pick before or after "
                   "next): " + "; ".join(f"{a}: {m['what']}" for a, m in st["measured"].items()) + ".")
    if b == 0 and st.get("notes"):
        out.append("The words and the drawings disagree (nothing is drawn for it): " + "; ".join(st["notes"].values())
                   + ".")
    out.append('Answer with story(p, "looked", answers={...}), one entry per row key below'
               + (', and "weakest":' if last else ":"))
    for key in part["rows"]:
        row = rows[key]
        if row["kind"] == "place":
            out.append(f'- {key} (place, {row["ref"]}): "same: <two things you see on its plate, at least one its '
                       f'words do not name>" (its words: "{_flat(row["words"])[:160]}"), or what is wrong with the '
                       'plate (it is drawn again).')
            continue
        ids = ", ".join(x[0] for x in row["ids"])
        what = "clothes, hat, hair or colour than its model sheet" if row["kind"] == "person" else \
            "look, size or colour than its own picture"
        out.append(f'- {key} ({row["kind"]}; {ids}): which drawing has other {what}? "<drawing id>: <what differs>" '
                   f'(drawn again with that), or "same: <two things you checked, in its own words>" (its words: '
                   f'"{_flat(row["words"])[:120]}"); a difference in one drawing goes after "but": "same: <...>, but '
                   '<drawing id> <what differs>".')
        for aid, flag in (flags.get(key) or {}).items():
            out.append(f'    measured: {aid} has {flag["what"]}; in this row\'s answer name {aid} with that colour: "'
                       f'{aid}: the {flag["cls"]} is <what it is, or where it is missing>" (a held thing, a sash, a '
                       "shadow), or what differs (drawn again).")
    if last:
        out.append(f'- "weakest": the {k} weakest drawings of the film, each [{{"id": "<drawing id>", "wrong": "<what '
                   'is wrong>", "fix": "<how it should be drawn>"}]. The tool draws them again (within the tries '
                   "left) and shows each before and after, side by side, for you to pick.")
    else:
        out.append(f"Part {b + 2} of {len(batches)} comes with the result of this answer.")
    return "\n".join(out)


def _ids_in(text: str, ids: list) -> list[str]:
    """The drawing ids an answer names, by id or by its pose name alone."""
    low = text.lower()
    got = []
    for aid, *rest in ids:
        pose = rest[1] if len(rest) > 1 else None
        if re.search(rf"(?<![a-z0-9_]){re.escape(aid.lower())}(?![a-z0-9_])", low) or \
                (pose and re.search(rf"(?<![a-z0-9_]){re.escape(pose.lower())}(?![a-z0-9_])", low)):
            got.append(aid)
    return got


def _strip_ids(text: str, ids: list) -> str:
    """The answer without its drawing ids and pose names: an id is no proof of a look."""
    low = text.lower()
    for aid, *rest in ids:
        for name in (aid, rest[1] if len(rest) > 1 else None):
            if name:
                low = re.sub(rf"(?<![a-z0-9_]){re.escape(name.lower())}(?![a-z0-9_])", " ", low)
    return low


def _segment(text: str, aid: str, ids: list) -> str:
    """What an answer says about one drawing: from its id to the next id named."""
    low = text.lower()
    at = low.find(aid.lower())
    if at < 0:
        return ""
    rest = low[at + len(aid):]
    ends = [m.start() for a, *_ in ids if a != aid for m in [re.search(re.escape(a.lower()), rest)] if m]
    return rest[:min(ends)] if ends else rest


def _row_answer(key: str, row: dict, text: str, flags: dict) -> tuple[list[str], dict[str, str]]:
    """(problems, {drawing id: why it is drawn again}) of one row's answer."""
    probs: list[str] = []
    redraw: dict[str, str] = {}
    if not text:
        return [f'{key}: no answer; "same: <two things you checked>" or "<drawing id>: <what differs>".'], {}
    same = SAME_HEAD.match(text)
    if row["kind"] == "place":
        if same:
            said = {w for w in _words(same.group(1)) if w not in PLAIN}
            if len(said) < 2 or not said - set(_words(row["words"])):
                probs.append(f'{key}: after "same:" name two things you see on the plate {row["ref"]}, at least one '
                             "its words do not name (its words alone are no proof of a look).")
        elif FAULT.search(text) or not POSITIVE.search(text):
            redraw[row["ref"]] = f"the plate was wrong: {text}"
        else:
            probs.append(f'{key}: start with "same: <two things you see on the plate>" when it is right, or say what '
                         "is wrong with it (it is drawn again).")
        return probs, redraw
    ids = row["ids"]
    listed = ", ".join(x[0] for x in ids)
    what = "its model sheet" if row["kind"] == "person" else f"its own picture of the {row['id']}"
    if same:
        body = same.group(1)
        cut = CONTRAST.search(body)
        head = body[:cut.start()] if cut else body
        if cut:
            differs = _ids_in(body[cut.start():], ids)
            if not differs:
                probs.append(f'{key}: after "{cut.group(0)}" name the drawing that differs ({listed}).')
            for aid in differs:
                redraw[aid] = f"it differs from {what}: {body[cut.start():]}"
        got = set(_words(_strip_ids(head, ids))) & set(_words(row["words"]))
        if len(got) < 2:
            # the words that count, so the answer can be fixed without guessing at what was matched
            own = [w for w in dict.fromkeys(_words(row["words"])) if w not in got][:10]
            probs.append(f'{key}: after "same:" name two things you checked, in the row\'s own words '
                         f'("{_flat(row["words"])[:80]}"); drawing ids do not count. Matched so far: '
                         f'{", ".join(sorted(got)) or "none"}; use {2 - len(got)} more of: {", ".join(own)}.')
    else:
        named = _ids_in(text, ids)
        if not named:
            probs.append(f'{key}: name the drawing that differs ({listed}): "<drawing id>: <what differs>", or '
                         '"same: <two things you checked>".')
        elif POSITIVE.search(_strip_ids(text, ids)) and not FAULT.search(_strip_ids(text, ids)):
            probs.append(f'{key}: nothing in the answer differs; start with "same: <two things you checked>", or say '
                         "what differs in the drawing named.")
        else:
            for aid in named:
                if aid in flags and _says_colour(_segment(text, aid, ids), flags[aid]["cls"]) and \
                        not FAULT.search(_strip_ids(_segment(text, aid, ids), ids)):
                    continue    # the measured colour explained, not a difference
                redraw[aid] = f"it differs from {what}: {text}"
    for aid, flag in flags.items():
        if aid in redraw:
            continue
        seg = _segment(text, aid, ids)
        if not seg:
            probs.append(f'{key}: the tool measured {aid} ({flag["what"]}); write "{aid}: the {flag["cls"]} is <what '
                         'it is>", or what differs.')
        elif not _says_colour(seg, flag["cls"]):
            probs.append(f'{key}: say what the {flag["cls"]} in {aid} is: "{aid}: the {flag["cls"]} is <what it is>".')
    return probs, redraw


def _weakest(raw, allowed: list[str], fix_needed: bool) -> tuple[list[dict], list[str]]:
    if isinstance(raw, dict):
        raw = [{"id": k, **v} if isinstance(v, dict) else {"id": k, "wrong": v} for k, v in raw.items()]
    if not isinstance(raw, list):
        return [], ['"weakest" is a list: [{"id": "<drawing id>", "wrong": "<what is wrong>", "fix": "<how it should '
                    'be drawn>"}, ...].']
    out, probs, seen = [], [], set()
    for item in raw:
        if not isinstance(item, dict):
            probs.append('each "weakest" entry is {"id", "wrong", "fix"}.')
            continue
        aid = str(item.get("id") or "").strip()
        wrong, fix = _flat(item.get("wrong") or item.get("why")), _flat(item.get("fix") or item.get("change"))
        if aid not in allowed:
            probs.append(f'"weakest" {aid or "(no id)"} is not a drawing of this film to draw again (a pose, a thing '
                         f"or a plate; model sheets are the reference): {', '.join(allowed[:24])}.")
            continue
        if aid in seen:
            probs.append(f'"weakest" names {aid} twice.')
            continue
        if not _enough(wrong) or (fix_needed and not _enough(fix)):
            probs.append(f'"weakest" {aid}: say in a sentence what is wrong' + (' and, in "fix", how it should be '
                                                                                 "drawn." if fix_needed else "."))
            continue
        seen.add(aid)
        out.append({"id": aid, "wrong": wrong, "fix": fix})
    texts = [(w["wrong"] + w["fix"]).lower() for w in out]
    if len(texts) != len(set(texts)):
        probs.append('"weakest": each picture has its own words for what is wrong with it.')
    return out, probs


def _free(root: Path) -> int | None:
    left = tries(root)
    return None if left is None else max(0, left[1] - left[0])


def compare_answer(root: Path, answers: dict, draw, redirect=None) -> tuple[str, bool]:
    """Take the row answers (a part at a time) and the weakest pictures (draw them again, show before/after), then
    the picks."""
    root = Path(root)
    st = _state(root).get("compare") or {}
    status = st.get("status")
    if status == "pick":
        return _pick(root, answers, redirect)
    if status == "retry":
        return _retry(root, st, answers, draw, redirect)
    if status == "done":
        if st.get("round", 1) >= 2 or "weakest" not in answers:
            return ("the comparison is done; check and render. A second round is allowed once: story(p, \"looked\", "
                    'answers={"weakest": [...]}).' if st.get("round", 1) < 2 else
                    "the comparison is done (two rounds): check and render."), True
        st = {**st, "status": "ask2", "round": 2, "redo": []}
        status = "ask2"
    if status is None:
        compare_ask(root)
        st = _state(root).get("compare") or {}
    story = _story(root)
    rows = inventory(root, story)
    allowed = candidates(root, story)
    flags = st.get("flags") or {}
    free = _free(root)
    probs, redraw, undone, last = [], {}, [], True
    if status == "ask2":
        kept = {a for a in st.get("redo") or [] if (m := KEEP_HEAD.match(_flat(answers.get(a)))) and _enough(m.group(1))}
        weak, wprobs = _weakest(answers.get("weakest") or [], allowed, free != 0)
        weak = [w for w in weak if w["id"] not in kept]
        left = [a for a in st.get("redo") or [] if a not in kept and a not in {w["id"] for w in weak}]
        probs += wprobs
        if left:
            probs.append(f"round 2: {', '.join(left)} kept the old drawing; give each a new try in \"weakest\" "
                         f'({{"id", "wrong", "fix"}}) or answer it "keep: <why it stays as it is>".')
        for w in weak:
            redraw[w["id"]] = f"{w['wrong']}. Draw it so: {w['fix']}"
    else:
        undone, uprobs = _undo(root, answers.get("undo"), st.get("mended") or {})
        probs += uprobs
        batches = st.get("batches") or [{"sheets": [], "rows": list(rows)}]
        b = min(int(st.get("batch") or 0), len(batches) - 1)
        last = b == len(batches) - 1
        texts = {}
        for key in [k for k in batches[b]["rows"] if k in rows]:
            text = _flat(answers.get(key))
            if text:
                texts[key] = text.lower()
            rp, rd = _row_answer(key, rows[key], text, flags.get(key) or {})
            probs += rp
            for aid, why in rd.items():
                redraw[aid] = (redraw[aid] + "; " if aid in redraw else "") + why
        if len(texts) >= 3 and len(set(texts.values())) == 1:
            probs.append("every row has the same answer: look at each row and answer for it in its own words.")
        dup = {t for t in texts.values() if list(texts.values()).count(t) > 1 and not SAME_HEAD.match(t)}
        if dup:
            probs.append("two rows have the same words: answer each row for what it shows.")
        if last:
            weak, wprobs = _weakest(answers.get("weakest"), allowed, free != 0)
            need = int(st.get("need") or weakest_n(len(allowed)))
            if not wprobs and len(weak) < need:
                wprobs.append(f'"weakest": name {need} drawings (got {len(weak)}): the ones that would most improve '
                              "the film if drawn again.")
            probs += wprobs
            for w in weak:
                redraw[w["id"]] = (redraw[w["id"]] + "; " if w["id"] in redraw else "") + \
                    f"{w['wrong']}. Draw it so: {w['fix']}"
    if probs:
        if undone:
            st = {**st, "mended": {a: w for a, w in (st.get("mended") or {}).items() if a not in undone}}
            _save(root, {**_state(root), "compare": st})
        head = f"undone: {', '.join(undone)} (the originals are back). " if undone else ""
        return head + "Not taken; answer again with every row:\n" + "\n".join(f"- {p}" for p in probs), False
    st = {**st, "mended": {a: w for a, w in (st.get("mended") or {}).items() if a not in undone}}
    said = [f"undone: {', '.join(undone)} (the originals are back)."] if undone else []
    if status != "ask2":
        acc = dict(st.get("acc") or {})
        for aid, why in redraw.items():
            acc[aid] = (acc[aid] + "; " if aid in acc else "") + why
        if not last:
            _save(root, {**_state(root), "compare": {**st, "acc": acc, "batch": int(st.get("batch") or 0) + 1}})
            return "\n".join(said + ["Taken; the next part:", compare_ask(root)]), True
        # what code measured is drawn again whatever the answers said; the pick shows whether the new one is better
        redraw = {}
        for aid, m in (st.get("measured") or {}).items():
            redraw[aid] = f"measured: {m['what']}. Draw it so: {m['fix']}"
        for aid, why in acc.items():
            redraw[aid] = (redraw[aid] + "; " if aid in redraw else "") + why
        st = {**st, "acc": {}}
    rnd = int(st.get("round") or 1)
    if free is not None and len(redraw) > free:
        if free == 0:
            _save(root, {**_state(root), "compare": {**st, "status": "done", "ranking": answers.get("weakest")}})
            still = ", ".join(st.get("measured") or {}) if status != "ask2" else ""
            return "\n".join(said + ["no drawing tries are left (providers.image.max_draws): the weakest are taken "
                                     "as a ranking and the drawings stay as they are" + (f"; still measured: {still}"
                                                                                         if still else "")
                                     + ". Check and render."]), True
        # the measured faults first (they are certain), then the rows' differences and the weakest, as named
        order = list(redraw)
        redraw = {a: redraw[a] for a in order[:free]}
        said.append(f"only {free} drawing tries are left: drawn again {', '.join(redraw)}; not drawn: "
                    f"{', '.join(order[free:])}.")
    if not redraw:
        _save(root, {**_state(root), "compare": {**st, "status": "done"}})
        if status == "ask2":
            # round 1 changed drawings: the film is staged with them
            return _finish(root, said + ["nothing more to draw again; the comparison is done."], redirect)
        return "\n".join(said + ["every row is the same as its first picture and nothing is to draw again: check "
                                 "and render."]), True
    text, ok = _redraw(root, st, redraw, rnd, draw)
    return "\n".join(said + [text]), ok


def _finish(root: Path, rows: list[str], redirect) -> tuple[str, bool]:
    """The comparison is done: direct again so the film is staged with the drawings it changed."""
    if redirect is None:
        rows.append('Direct again (story(p, "direct")) so the film is staged with the drawings, then check and render.')
        return "\n".join(rows), True
    got = redirect()
    text, ok = got if isinstance(got, tuple) else (str(got), True)
    rows.append(str(text))
    if not ok:
        st = _state(root).get("compare") or {}
        _save(root, {**_state(root), "compare": {**st, "redirect": True}})
        rows.append('The film is not staged with the new drawings: fix the screenplay and direct again (story(p, '
                    '"direct")); rendering waits for it.')
    return "\n".join(rows), ok


def _draw_said(text: str) -> str:
    """A draw's head line and each failure with the reason the provider gave."""
    rows = text.splitlines()
    fails = [r.strip() for r in rows[1:] if re.match(r"^\s*\d+\.\s+\S+: failed: ", r)]
    return " ".join([rows[0], *fails]) if rows else ""


def _redraw(root: Path, st: dict, redraw: dict[str, str], rnd: int, draw) -> tuple[str, bool]:
    assets = _assets(root)
    keep_dir = root / OUT / "before"
    keep_dir.mkdir(parents=True, exist_ok=True)
    pairs = {}
    for aid in redraw:
        f = _file(root, assets, aid)
        if f is None:
            continue
        old = keep_dir / f"{aid}{f.suffix}"
        shutil.copy2(f, old)
        pairs[aid] = {"before": old.relative_to(root).as_posix(), "entry": assets[aid], "mtime": f.stat().st_mtime_ns,
                      "why": redraw[aid], "measured": (st.get("measured") or {}).get(aid)}
    items = [{"id": aid, "fix": why} for aid, why in redraw.items()]
    said = []
    for k in range(0, len(items), 8):
        said.append(str(draw(items[k:k + 8])))
    assets = _assets(root)
    made = {aid: p for aid, p in pairs.items() if (f := _file(root, assets, aid)) and f.stat().st_mtime_ns != p["mtime"]}
    failed = {a: redraw[a] for a in redraw if a not in made}
    why = " | ".join(_draw_said(s) for s in said if s)
    if not made:
        # nothing came out (a busy or failed draw): the same redraws wait for a retry
        st = {**st, "status": "retry", "round": rnd, "redraw": redraw, "said": why}
        _save(root, {**_state(root), "compare": st})
        return "none of the drawings came out again. " + _retry_ask(st), False
    sheet = _pick_sheet(root, made)
    _save(root, {**_state(root), "compare": {**st, "status": "pick", "round": rnd, "pairs": made, "sheet": sheet,
                                            "failed": failed, "said": why}})
    text = pick_ask(root)
    if failed:
        text = f"not drawn again: {', '.join(failed)} ({why}); asked again after the pick.\n" + text
    return text, True


def _retry_ask(st: dict) -> str:
    return (f"Not drawn again yet: {', '.join(st.get('redraw') or {})} ({st.get('said') or 'the draw failed'}). Draw "
            'them again: story(p, "looked", answers={"retry": "now"}); or go on with the old drawings: answers='
            '{"skip": "<why they stay as they are>"}.')


def _retry(root: Path, st: dict, answers: dict, draw, redirect) -> tuple[str, bool]:
    skip = _flat(answers.get("skip"))
    if skip:
        if not _enough(skip):
            return 'say in a sentence why the old drawings stay after "skip".', False
        _save(root, {**_state(root), "compare": {**st, "status": "done", "skipped": list(st.get("redraw") or {})}})
        return _finish(root, [f"the old drawings stay ({', '.join(st.get('redraw') or {})}); the comparison is done."],
                       redirect if st.get("pairs") else None)
    if "retry" not in answers:
        return _retry_ask(st), False
    redraw = dict(st.get("redraw") or {})
    free = _free(root)
    if free is not None and free < len(redraw):
        if not free:
            return ('no drawing tries are left: answer {"skip": "<why the old drawings stay>"} (or raise '
                    "providers.image.max_draws)."), False
        redraw = {a: redraw[a] for a in list(redraw)[:free]}
    return _redraw(root, st, redraw, int(st.get("round") or 1), draw)


def _pick_sheet(root: Path, pairs: dict) -> str:
    assets = _assets(root)
    tiles = []
    for aid, p in pairs.items():
        new = _file(root, assets, aid)
        plate = aid.endswith("_plate")
        fit = (420, 760) if plate else (TILE_H, TILE_H * 1.2)
        tiles += [(f"{aid} BEFORE", _tile(root / p["before"], fit=fit)),
                  (f"{aid} AFTER, drawn again because: {p['why'][:60]}", _tile(new, fit=fit))]
    path = root / OUT / "pick_sheet.png"
    _sheet("Before and after, side by side: pick per pair which one stays", tiles, path)
    return path.relative_to(root).as_posix()


def pick_ask(root: Path) -> str:
    st = _state(root).get("compare") or {}
    pairs = st.get("pairs") or {}
    return (f"Drawn again: {', '.join(pairs)}. The pick sheet {st.get('sheet')} shows each BEFORE and AFTER side by "
            'side. Pick per pair which stays: story(p, "looked", answers={'
            + ", ".join(f'"{a}": "after: <what is better now>" or "before: <what the new one broke>"' for a in
                        list(pairs)[:2]) + ", ...}).")


def _ask2(st: dict) -> str:
    redo = st.get("redo") or []
    return ("Round 2 of 2: " + ", ".join(redo) + ' kept the old drawing. Give each a new try: story(p, "looked", '
            'answers={"weakest": [{"id": "<id>", "wrong": "<what is wrong>", "fix": "<a different way to draw it>"}]}), '
            'or answer it "keep: <why it stays as it is>".')


def _measure_now(root: Path, story: dict, ids: set[str]) -> dict[str, str]:
    """What code measures wrong in these drawings as they are now (the faults it mends or draws again)."""
    from . import measure as M
    assets = _assets(root)
    try:
        found = M.findings(story, lambda aid: _file(root, assets, aid))
    except Exception:  # noqa: BLE001
        found = {}
    out = {a: f["what"] for a, f in found.items() if a in ids and not f.get("ask") and not f.get("note")}
    for aid, m in _odd(root, story, ids).items():
        out[aid] = "; ".join(x for x in (out.get(aid), m["what"]) if x)
    return out


def _pick(root: Path, answers: dict, redirect) -> tuple[str, bool]:
    st = _state(root).get("compare") or {}
    pairs = st.get("pairs") or {}
    probs, picks = [], {}
    for aid in pairs:
        text = _flat(answers.get(aid))
        m = PICK_HEAD.match(text)
        if not m:
            probs.append(f'{aid}: answer "after: <what is better now>" or "before: <what the new one broke>".')
            continue
        if not _enough(m.group(2)):
            probs.append(f"{aid}: say in a sentence what you compared after \"{m.group(1)}:\".")
            continue
        picks[aid] = ("before" if m.group(1).lower() in ("before", "old") else "after", m.group(2).lower())
    reasons = [r for _, r in picks.values()]
    if len(reasons) >= 2 and len(set(reasons)) < len(reasons):
        probs.append("each pair has its own reason: say what you see in that pair.")
    now: dict[str, str] = {}
    if not probs:
        # the pick is held to what code measures in both drawings: eyes do not undo a measured fault
        now = _measure_now(root, _story(root), set(pairs))
        for aid, (w, _) in picks.items():
            was = (pairs[aid].get("measured") or {}).get("what")
            if w == "before" and was and aid not in now:
                probs.append(f"{aid}: the old drawing measures {was} and the new one measures clean: answer \"after: "
                             "<what is better now>\" (a new fault you see goes into round 2's \"weakest\").")
            elif w == "after" and aid in now and not was:
                probs.append(f'{aid}: the new drawing measures {now[aid]}, the old one did not: answer "before: '
                             '<what the new one broke>".')
    if probs:
        return "Not taken:\n" + "\n".join(f"- {p}" for p in probs), False
    back = [a for a, (w, _) in picks.items() if w == "before"]
    for aid in back:
        _restore(root, aid, pairs[aid])
    still = [a for a, (w, _) in picks.items() if (w == "after" and a in now) or
             (w == "before" and (pairs[a].get("measured") or {}).get("what"))]
    rnd = int(st.get("round") or 1)
    failed = st.get("failed") or {}
    if back and rnd < 2:
        _save(root, {**_state(root), "compare": {**st, "status": "ask2", "round": 2, "redo": back, "picks": picks}})
        return (f"kept: {', '.join(a for a in picks if a not in back) or 'none'} new; {', '.join(back)} old. "
                + _ask2({"redo": back})), True
    rows = [f"kept: {', '.join(f'{a} {w}' for a, (w, _) in picks.items())}."]
    if still:
        rows.append(f"still measured: {', '.join(still)} (both drawings have it).")
    if failed:
        # a redraw that did not come out is asked again, not dropped
        st = {**st, "status": "retry", "picks": picks, "redraw": failed}
        _save(root, {**_state(root), "compare": st})
        return "\n".join(rows + [_retry_ask(st)]), True
    _save(root, {**_state(root), "compare": {**st, "status": "done", "picks": picks}})
    rows[0] += " The comparison is done."
    text, ok = _finish(root, rows, redirect)
    if ok and rnd < 2 and not back:
        text += '\nA second round is allowed once: story(p, "looked", answers={"weakest": [...]}).'
    return text, ok


def _restore(root: Path, aid: str, pair: dict) -> None:
    """The drawing before the redraw comes back, file and project entry."""
    entry = pair["entry"]
    dest = root / str(entry.get("path") or "")
    shutil.copy2(root / pair["before"], dest)
    raw = D.read_raw(root)
    raw.setdefault("assets", {})[aid] = entry
    D.write_json(root / "project.json", raw)


def compare_wait(root: Path, rep=None) -> str | None:
    """Why a render waits for the comparison: its ask, with the sheets; or the direct it still needs."""
    if (_state(root).get("compare") or {}).get("redirect"):
        return ('the comparison changed drawings and the direct after it was refused: fix the screenplay and direct '
                'again (story(p, "direct")) so the film is staged with them.')
    if not compare_due(root, rep):
        return None
    return compare_ask(root)


# ------------------------------------------------------------------ after a render
def line_sheets(root: Path, spans: list[tuple[float, float]], pics: list, every: float) -> tuple[list[str], dict]:
    """Per review sheet: each picture of the plan, the frame from its middle beside its narration line and the plan's
    words for it; (sheet paths, {sheet number: picture ids})."""
    root = Path(root)
    frames = sorted((root / "build" / "review").glob("watch_*.png"))
    out_dir = root / OUT
    for old in [*out_dir.glob("lines-*.png"), *out_dir.glob("frames/*.png")] if out_dir.is_dir() else ():
        old.unlink(missing_ok=True)
    if not frames or not pics or not spans:
        return [], {}
    times = []
    for f in frames:
        try:
            times.append((int(f.stem[6:]) * every, f))
        except ValueError:
            continue
    try:
        lines, _ = S.voice_lines(root, D.read_raw(root))
    except Exception:  # noqa: BLE001 - the plan's words alone
        lines = []
    said = {ln.i: ln.text for ln in lines}
    by: dict[int, list] = {}
    film = None
    for p in pics:
        end = p.t1 or p.t0 + 2
        mid = (p.t0 + end) / 2
        # the next picture may cut in a little before its word, so the frame keeps clear of the ends
        edge = min(0.3, (end - p.t0) / 4)
        inside = [x for x in times if p.t0 + edge <= x[0] <= end - edge]
        t, f = min(inside or times, key=lambda x: abs(x[0] - mid))
        if not inside:
            # a picture shorter than the review's step would show its neighbour's frame: take its own
            from . import media
            from .workspace import project_paths
            film = film or project_paths(root).film
            got = media.frames_at(film, [mid], out_dir / "frames") if Path(film).is_file() else []
            t, f = (mid, got[0]) if got else (t, f)
        k = next((i for i, (a, b) in enumerate(spans, 1) if a - 1e-6 <= t <= b + 1e-6), len(spans))
        by.setdefault(k, []).append((f"{p.n}.{p.k}", f, p))
    paths, ids = [], {}
    for k in sorted(by):
        path = out_dir / f"lines-{k:02d}_sheet.png"
        _line_sheet(by[k], said, k, path)
        paths.append(path.relative_to(root).as_posix())
        ids[str(k)] = [i for i, _, _ in by[k]]
    return paths, ids


def plan_words(p) -> str:
    bits = [f"{p.who}: {p.does}"]
    bits += [f"holds {p.holds}"] if p.holds else []
    bits += [f"by {p.by}"] if p.by else []
    bits += [f"with {p.other}: {p.odoes}"] if p.other else []
    bits += [f"thing {p.thing}"] if p.thing else []
    bits += [f"at {p.where}"] if p.where else []
    return "; ".join(bits)


def _line_sheet(rows: list, said: dict, k: int, out: Path) -> None:
    from PIL import Image, ImageDraw
    font, cjk = _font(21)
    big, _ = _font(30)
    fh, tw, gap = 420, 440, 20
    cells = []
    for pid, f, p in rows:
        with Image.open(f) as im:
            fr = im.convert("RGB")
        fr = fr.resize((max(1, round(fr.width * fh / fr.height)), fh), Image.Resampling.LANCZOS)
        cells.append((pid, fr, p))
    fw = max(c[1].width for c in cells)
    cw = fw + tw + 3 * gap
    cols = 2
    width = cols * cw + gap
    nrows = -(-len(cells) // cols)
    sheet = Image.new("RGB", (width, 60 + nrows * (fh + gap) + gap), (255, 255, 255))
    draw = ImageDraw.Draw(sheet)
    draw.text((gap, 14), f"sheet {k}: each picture's frame beside its line and the plan's words", fill=(20, 20, 20),
              font=big)
    for i, (pid, fr, p) in enumerate(cells):
        x, y = gap + (i % cols) * cw, 60 + (i // cols) * (fh + gap)
        sheet.paste(fr, (x, y))
        tx = x + fw + gap
        draw.text((tx, y), pid, fill=(150, 30, 30), font=big)
        ty = y + 42
        for line in _wrap(draw, f"line {p.n}: {said.get(p.n, '')}", font, tw, cjk)[:6]:
            draw.text((tx, ty), line, fill=(30, 30, 30), font=font)
            ty += 26
        ty += 8
        for line in _wrap(draw, "plan: " + plan_words(p), font, tw, cjk)[:8]:
            draw.text((tx, ty), line, fill=(40, 70, 140), font=font)
            ty += 26
    out.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out, "PNG")


PIC_ID = re.compile(r"(?<![\d.])(\d{1,3})\.(\d{1,2})(?![\d])")


def pic_ids(text: str) -> list[str]:
    return [f"{int(a)}.{int(b)}" for a, b in PIC_ID.findall(str(text or ""))]


def moments_n(pictures: int) -> int:
    return min(pictures, 3 if pictures >= 20 else 2)


def seen_once_done(root: Path) -> bool:
    return bool((_state(root).get("seen") or {}).get("done"))


def seen_mark(root: Path, weak: dict) -> None:
    _save(root, {**_state(root), "seen": {"done": True, "weak": weak}})

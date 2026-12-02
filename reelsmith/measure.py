"""What code can measure in a film's drawings and frames, so a model's eyes are never the only check: the colour
of each person's clothes, a doubled (ghost) drawing, clothes left see-through, a thing's size against people in a
drawing of several, and how much of the picture a shot uses."""
from __future__ import annotations

import colorsys
import re
from pathlib import Path

SIDE = 320                      # the height drawings are measured at
LINE_V = 0.42                   # darker than this is a drawn line
PAPER_V = 0.92                  # a grey lighter than this is paper (or white cloth)
CLOTH_MIN = 0.006               # a fill under this share of the figure's box is a button, a hand or a mark
BODY_FROM = 0.28                # clothes lie below this share of the figure's height (cap, hair and face above)
GHOST_ALPHA = (24, 200)         # a pixel this see-through is a ghost when it is not a line's soft edge
GHOST_MIN = 0.005               # half see-through patches, of the solid area: good drawings <= 0.0006, a ghost 0.017
SEE_THROUGH = 0.10              # clear inside the outline, of the box: arm loops <= 0.056, a robe left open 0.21
CLASSES = ("red", "orange", "yellow", "yellow-green", "green", "teal", "cyan", "sky blue", "blue", "violet",
           "magenta", "pink", "white", "grey", "black", "brown")
# a colour word in a description, as the class it is drawn in
COLOUR_WORDS = {"red": "red", "crimson": "red", "scarlet": "red", "maroon": "red", "orange": "orange",
                "ochre": "orange", "tan": "orange", "yellow": "yellow", "gold": "yellow", "golden": "yellow",
                "green": "green", "olive": "yellow-green", "teal": "teal", "turquoise": "teal", "cyan": "cyan",
                "blue": "blue", "navy": "blue", "azure": "sky blue", "purple": "violet", "violet": "violet",
                "indigo": "violet", "lilac": "violet", "lavender": "violet", "magenta": "magenta", "pink": "pink",
                "grey": "grey", "gray": "grey", "silver": "grey", "white": "white", "cream": "white",
                "black": "black", "brown": "brown", "leather": "brown", "gilt": "yellow", "gilded": "yellow",
                "beige": "orange", "bronze": "orange", "copper": "orange", "rust": "orange", "ivory": "white",
                "khaki": "yellow"}
CLOTHES = ("robe", "robes", "tunic", "gown", "coat", "cloak", "dress", "jacket", "habit", "smock", "shirt",
           "doublet", "vest", "waistcoat", "suit", "uniform", "apron", "toga", "cassock", "overalls", "jerkin", "frock")
OVER = ("apron", "vest", "waistcoat")
# the colour each class is painted in when the tool recolours clothes
PAINT = {"grey": (196, 196, 196), "white": (250, 248, 242), "red": (190, 60, 50), "orange": (225, 140, 50),
         "yellow": (232, 196, 70), "green": (90, 150, 80), "blue": (70, 110, 180), "brown": (130, 90, 60),
         "black": (60, 60, 60), "violet": (130, 90, 160), "pink": (225, 150, 160), "teal": (60, 150, 150),
         "sky blue": (120, 170, 220), "cyan": (90, 190, 210), "magenta": (190, 70, 150), "yellow-green": (160, 180, 70)}


def colour_class(r: int, g: int, b: int) -> str:
    h, s, v = colorsys.rgb_to_hsv(r / 255, g / 255, b / 255)
    if v < LINE_V:
        return "black"
    if s < 0.13:
        return "white" if v >= PAPER_V else "grey"
    if 0.03 <= h < 0.12 and v < 0.62:
        return "brown"
    return CLASSES[int(((h * 12) + 0.5) % 12)]


def near(a: str, b: str) -> bool:
    """Two classes a drawing may swap without its look changing: the same, or neighbouring hues."""
    if a == b:
        return True
    hues = CLASSES[:12]
    if a in hues and b in hues:
        return abs(hues.index(a) - hues.index(b)) in (1, 11)
    return {a, b} in ({"brown", "orange"}, {"brown", "red"})


def words_clothes(text: str) -> list[str]:
    """The clothes colours a description names, in order: "a grey tunic", "a long grey robe", "a red cap and tunic"."""
    low = str(text or "").lower()
    out = []
    for m in re.finditer(rf"\b([a-z]+)\s+(?:[a-z-]+\s+){{0,2}}?(?:and\s+)?({'|'.join(CLOTHES)})\b", low):
        words = re.findall(r"[a-z]+", low[m.start():m.end()])
        cls = next((COLOUR_WORDS[w] for w in words if w in COLOUR_WORDS), None)
        if cls:
            out.append((m.group(2) in OVER, cls))
    # what is worn over the clothes (an apron) comes after them; an apron alone says nothing of the clothes
    return [c for _, c in sorted(out, key=lambda x: x[0])] if any(not over for over, _ in out) else []


# ------------------------------------------------------------------ the pixels
def _load(path: Path):
    from PIL import Image
    try:
        with Image.open(path) as im:
            img = im.convert("RGBA")
    except (OSError, ValueError):
        return None
    s = min(1.0, SIDE / img.height)
    if s < 1:
        img = img.resize((max(1, round(img.width * s)), max(1, round(img.height * s))), Image.Resampling.NEAREST)
    return img


def _regions(img, avoid: tuple | None = None) -> tuple[list[dict], tuple] | None:
    """The filled areas of a drawing between its lines, each {"cls", "n", "box", "cx", "cy", "cells"}, and the box of
    the drawing (outside `avoid`, the shares of a thing drawn with the people). Paper reached from the edge is not a
    fill; on a sheet without alpha, white paper is told from white cloth by being reachable from the edge."""
    w, h = img.size
    raw = img.tobytes()
    n = w * h
    kind = bytearray(n)                 # 0 fill, 1 line, 2 outside
    cls = [None] * n
    for i in range(n):
        r, g, b, a = raw[4 * i:4 * i + 4]
        if a < 128:
            kind[i] = 2
            continue
        c = colour_class(r, g, b)
        if c == "black":
            kind[i] = 1
        cls[i] = c
    # paper: white or clear joined to the border
    todo = [i for i in range(n) if (i < w or i >= n - w or i % w in (0, w - 1)) and (kind[i] == 2 or cls[i] == "white")]
    for i in todo:
        kind[i] = 2
    while todo:
        j = todo.pop()
        x = j % w
        for k in (j - 1 if x else -1, j + 1 if x + 1 < w else -1, j - w, j + w):
            if 0 <= k < n and kind[k] != 2 and (cls[k] == "white" or (raw[4 * k + 3] < 128)):
                kind[k] = 2
                todo.append(k)
    ys = [i // w for i in range(n) if kind[i] != 2]
    xs = [i % w for i in range(n) if kind[i] != 2]
    if not ys:
        return None
    if avoid:
        # the people's own height, not the thing's beside them, sets where their clothes start
        a0, a1 = avoid[0] * w, avoid[2] * w
        keep = [k for k, x in enumerate(xs) if not a0 <= x < a1]
        if len(keep) >= 0.02 * len(xs):
            xs, ys = [xs[k] for k in keep], [ys[k] for k in keep]
    box = (min(xs), min(ys), max(xs) + 1, max(ys) + 1)
    seen = bytearray(n)
    out = []
    for i in range(n):
        if kind[i] or seen[i]:
            continue
        c0 = cls[i]
        cells, todo = [], [i]
        seen[i] = 1
        while todo:
            j = todo.pop()
            cells.append(j)
            x = j % w
            for k in (j - 1 if x else -1, j + 1 if x + 1 < w else -1, j - w, j + w):
                if 0 <= k < n and not seen[k] and not kind[k] and (cls[k] == c0 or near(cls[k], c0)):
                    seen[k] = 1
                    todo.append(k)
        counts: dict[str, int] = {}
        for j in cells:
            counts[cls[j]] = counts.get(cls[j], 0) + 1
        cx = sum(j % w for j in cells) / len(cells)
        cy = sum(j // w for j in cells) / len(cells)
        if avoid and avoid[0] * w <= cx < avoid[2] * w and avoid[1] * h <= cy < avoid[3] * h:
            continue
        out.append({"cls": max(counts, key=counts.get), "n": len(cells), "cx": cx / w, "cy": cy / h,
                    "box": (min(j % w for j in cells) / w, min(j // w for j in cells) / h,
                            (max(j % w for j in cells) + 1) / w, (max(j // w for j in cells) + 1) / h),
                    "cells": cells})
    return out, (box[0] / w, box[1] / h, box[2] / w, box[3] / h)


def _body(path: Path, people: int = 1, avoid: tuple | None = None):
    """(the fills under the faces big enough to be clothes, biggest first; the drawing's box; the image) or None."""
    img = _load(path)
    if img is None:
        return None
    got = _regions(img, avoid)
    if got is None:
        return None
    regions, box = got
    bw, bh = box[2] - box[0], box[3] - box[1]
    area = bw * bh * img.width * img.height
    # a thing lying on the floor (a scroll, a rug) is far wider than it is tall; clothes never are
    body = [r for r in regions if r["n"] >= CLOTH_MIN * area / people and r["cy"] >= box[1] + BODY_FROM * bh
            and r["cls"] != "black" and (r["box"][2] - r["box"][0]) * img.width <=
            2.2 * (r["box"][3] - r["box"][1]) * img.height]
    body.sort(key=lambda r: -r["n"])
    return body, box, img, area


def palette(path: Path) -> set[str]:
    """The colours a thing's own picture is mostly drawn in: classes over a tenth of its filled area."""
    img = _load(path)
    got = _regions(img) if img is not None else None
    if not got:
        return set()
    counts: dict[str, int] = {}
    for r in got[0]:
        if r["cls"] != "black":
            counts[r["cls"]] = counts.get(r["cls"], 0) + r["n"]
    total = sum(counts.values()) or 1
    return {c for c, n in counts.items() if n >= 0.1 * total}


def clothes(path: Path, people: int = 1, avoid: tuple | None = None, keep_cells: bool = False) -> list[dict] | None:
    """The clothes of the `people` in a drawing, left to right: per person the biggest fill under their face, as
    {"cls", "share" (of the drawing's box), "cx"}. None when nothing is measurable (no fills, or a see-through body)."""
    got = _body(path, people, avoid)
    if got is None:
        return None
    body, box, img, area = got
    bh = box[3] - box[1]
    picked = []
    for r in body:
        # one garment per person: a second fill under the same face (an apron over a tunic) is part of the first
        if any(p["box"][0] < r["cx"] < p["box"][2] and abs(p["cy"] - r["cy"]) < 0.25 * bh for p in picked):
            continue
        picked.append(r)
        if len(picked) == people:
            break
    if not picked:
        return None
    picked.sort(key=lambda r: r["cx"])
    return [{"cls": r["cls"], "share": round(r["n"] / area, 4), "cx": round(r["cx"], 3),
             **({"cells": r["cells"], "size": img.size} if keep_cells else {})} for r in picked]


def sheet_clothes(path: Path, views: int = 4) -> str | None:
    """A model sheet's clothes colour: the class most of its views wear."""
    got = clothes(path, views)
    if not got:
        return None
    counts: dict[str, float] = {}
    for g in got:
        counts[g["cls"]] = counts.get(g["cls"], 0) + g["share"]
    return max(counts, key=counts.get)


def colours_said(text: str) -> set[str]:
    """The colour classes a sentence names ("a dusty ochre floor" -> orange)."""
    low = str(text or "").lower()
    out = {COLOUR_WORDS[w] for w in re.findall(r"[a-z]+", low) if w in COLOUR_WORDS}
    return out | {c for c in ("sky blue", "yellow-green") if c in low}


def ghost(path: Path) -> float:
    """How much of a cut-out is drawn half see-through in patches (a doubled outline, a faded second cap): the share
    of its solid area. A line's soft edge is one or two pixels wide and never counts."""
    from PIL import Image, ImageFilter
    try:
        with Image.open(path) as im:
            if "A" not in im.getbands():
                return 0.0
            a = im.getchannel("A")
    except (OSError, ValueError):
        return 0.0
    s = min(1.0, 2 * SIDE / a.height)
    a = a.resize((max(1, round(a.width * s)), max(1, round(a.height * s))), Image.Resampling.BILINEAR)
    lo, hi = GHOST_ALPHA
    mid = a.point(lambda v: 255 if lo <= v <= hi else 0)
    # a patch survives a 5 px erosion; an antialiased edge does not
    core = mid.filter(ImageFilter.MinFilter(5))
    solid = sum(1 for v in a.tobytes() if v > hi)
    patches = sum(1 for v in core.tobytes() if v)
    return round(patches / max(1, solid), 4)


def _open(path: Path):
    """(share of a person cut-out's box clear inside its outline, mask of those patches at full size or None)."""
    from PIL import Image, ImageFilter
    from .providers.draw import _has_face, _holes
    try:
        with Image.open(path) as im:
            if "A" not in im.getbands():
                return 0.0, None
            alpha = im.getchannel("A")
    except (OSError, ValueError):
        return 0.0, None
    box = alpha.point(lambda v: 255 if v >= 128 else 0).getbbox()
    holes = _holes(alpha)
    if box is None or not holes:
        return 0.0, None
    W, H = holes[0][1], holes[0][2]
    sx, sy = alpha.width / (W - 2), alpha.height / (H - 2)
    area = (box[2] - box[0]) * (box[3] - box[1]) / (sx * sy)
    mask = Image.new("L", (W, H), 0)
    put = mask.load()
    clear = 0
    for cells, _, _ in holes:
        xs, ys = [c % W for c in cells], [c // W for c in cells]
        bw, bh = max(xs) - min(xs) + 1, max(ys) - min(ys) + 1
        # an arm loop is a thin sliver; a body or face left open is a wide patch, or holds drawn marks
        if len(cells) >= 0.012 * area and (len(cells) >= 0.5 * bw * bh and min(bw, bh) >= 0.25 * max(bw, bh)
                                           or _has_face(cells, W)):
            clear += len(cells)
            for x, y in zip(xs, ys):
                put[x, y] = 255
    if not clear:
        return 0.0, None
    mask = mask.filter(ImageFilter.MaxFilter(3)).crop((1, 1, W - 1, H - 1)).resize(alpha.size, Image.NEAREST)
    return round(clear / area, 4), mask


# a face: a paper-coloured disc inside the outline with a pair of eyes at one height. Calibrated on 190 drawings of
# three films: faces spread 0.03-0.19 (a few in crowds to 0.23), a held letter's page 0.25; sizes 0.09-0.25 of the
# drawing's height (hands 0.04, a thought bubble 0.95); a newspaper holds 18+ marks, a face 1-7
FACE_SPREAD = 0.2               # spread of a disc's radius round its middle, over its mean radius
FACE_SIZE = (0.06, 0.45)        # its size (root of its box area) over the drawing's height
FACE_FILL = 0.6                 # share of its box it fills (a disc 0.79)
FACE_HOLES = 0.3                # share of it the drawn marks take; a fist's knuckles or a page of print more
FACE_MARKS = 7
FACE_NEAR = 0.6                 # a second face this size of the biggest or more is a head, not a printed one


def _paper(r: int, g: int, b: int) -> bool:
    _, s, v = colorsys.rgb_to_hsv(r / 255, g / 255, b / 255)
    return v >= 0.8 and s < 0.2


def _face(cells: list[int], w: int) -> dict | None:
    """A paper patch measured as a face: {"box" (pixels), "spread", "fill", "holes", "eyes"}, or None when it is not
    round or holds no marks."""
    import math
    xs, ys = [c % w for c in cells], [c // w for c in cells]
    x0, y0 = min(xs), min(ys)
    bw, bh = max(xs) - x0 + 1, max(ys) - y0 + 1
    if not 0.6 <= bw / bh <= 1.6:
        return None
    n = bw * bh
    m = bytearray(n)
    for x, y in zip(xs, ys):
        m[(y - y0) * bw + x - x0] = 1
    # what lies inside the patch and is not paper: its marks
    out = bytearray(n)
    todo = [k for k in range(n) if not m[k] and (k < bw or k >= n - bw or k % bw in (0, bw - 1))]
    for k in todo:
        out[k] = 1
    while todo:
        k = todo.pop()
        x = k % bw
        for q in (k - 1 if x else -1, k + 1 if x + 1 < bw else -1, k - bw, k + bw):
            if 0 <= q < n and not out[q] and not m[q]:
                out[q] = 1
                todo.append(q)
    inside = {k for k in range(n) if not m[k] and not out[k]}
    if not inside:
        return None
    area = len(cells) + len(inside)
    marks, dots, left = 0, [], set(inside)
    while left:
        k = left.pop()
        mark, todo = [k], [k]
        while todo:
            j = todo.pop()
            x = j % bw
            for q in (j - 1 if x else -1, j + 1 if x + 1 < bw else -1, j - bw, j + bw):
                if q in left:
                    left.remove(q)
                    todo.append(q)
                    mark.append(q)
        marks += 1
        mx, my = [q % bw for q in mark], [q // bw for q in mark]
        a, b = max(mx) - min(mx) + 1, max(my) - min(my) + 1
        if len(mark) >= 2 and max(a, b) <= 2.2 * min(a, b) and max(a, b) <= 0.3 * bw:
            dots.append(((max(mx) + min(mx)) / 2, (max(my) + min(my)) / 2, len(mark)))
    # two eyes: dots of a size at one height, apart
    eyes = any(abs(p[1] - q[1]) <= 0.12 * bh and abs(p[0] - q[0]) >= 0.12 * bw
               and max(p[2], q[2]) <= 3 * min(p[2], q[2]) for i, p in enumerate(dots) for q in dots[i + 1:])
    cx = (sum(xs) + sum(k % bw + x0 for k in inside)) / area
    cy = (sum(ys) + sum(k // bw + y0 for k in inside)) / area
    reach = [0.0] * 16
    for x, y in list(zip(xs, ys)) + [(k % bw + x0, k // bw + y0) for k in inside]:
        i = int((math.atan2(y - cy, x - cx) + math.pi) / (2 * math.pi) * 16) % 16
        reach[i] = max(reach[i], math.hypot(x - cx, y - cy))
    mean = sum(reach) / 16
    spread = (sum((r - mean) ** 2 for r in reach) / 16) ** 0.5 / mean if mean else 9.0
    return {"box": (x0, y0, x0 + bw, y0 + bh), "spread": spread, "fill": area / n, "holes": len(inside) / area,
            "marks": marks, "eyes": eyes}


def heads(path: Path, avoid: tuple | None = None) -> int:
    """How many faces a drawing shows: paper-coloured discs with two eyes, near the biggest one's size (a hand, a
    ball, a plate, a clock or a page of print is none). A face centred inside `avoid` (a thing drawn beside the
    person, a statue) does not count."""
    from PIL import Image
    from .providers.draw import fill_holes
    try:
        with Image.open(path) as im:
            if "A" not in im.getbands():
                return 0
            img = fill_holes(im.convert("RGBA"), body=False)[0]
    except (OSError, ValueError):
        return 0
    s = min(1.0, SIDE / img.height)
    img = img.resize((max(1, round(img.width * s)), max(1, round(img.height * s))), Image.Resampling.BILINEAR)
    w, h = img.size
    raw = img.tobytes()
    n = w * h
    paper = bytearray(n)
    rows = []
    for i in range(n):
        r, g, b, a = raw[4 * i:4 * i + 4]
        if a >= 128:
            rows.append(i // w)
            paper[i] = _paper(r, g, b)
    if not rows:
        return 0
    tall = max(rows) - min(rows) + 1
    seen = bytearray(n)
    faces = []
    for i in range(n):
        if not paper[i] or seen[i]:
            continue
        cells, todo = [], [i]
        seen[i] = 1
        while todo:
            j = todo.pop()
            cells.append(j)
            x = j % w
            for k in (j - 1 if x else -1, j + 1 if x + 1 < w else -1, j - w, j + w):
                if 0 <= k < n and not seen[k] and paper[k]:
                    seen[k] = 1
                    todo.append(k)
        if len(cells) < (FACE_SIZE[0] * tall) ** 2 * 0.4:
            continue
        f = _face(cells, w)
        if f is None:
            continue
        size = ((f["box"][2] - f["box"][0]) * (f["box"][3] - f["box"][1])) ** 0.5 / tall
        mid = ((f["box"][0] + f["box"][2]) / 2 / w, (f["box"][1] + f["box"][3]) / 2 / h)
        if (f["eyes"] and f["fill"] >= FACE_FILL and f["holes"] <= FACE_HOLES and f["marks"] <= FACE_MARKS
                and f["spread"] <= FACE_SPREAD and FACE_SIZE[0] <= size <= FACE_SIZE[1]
                and not (avoid and avoid[0] <= mid[0] <= avoid[2] and avoid[1] <= mid[1] <= avoid[3])):
            faces.append(size)
    big = max(faces, default=0.0)
    return sum(1 for x in faces if x >= FACE_NEAR * big)


def see_through(path: Path) -> float:
    """The share of a person cut-out's box that is clear inside its outline (a body or face left unfilled), the
    holes an arm makes with the body left out."""
    return _open(path)[0]


# ------------------------------------------------------------------ what the tool mends itself
def _save(img, path: Path, keep_time: bool) -> None:
    import os
    st = Path(path).stat()
    part = Path(path).with_name(f".{Path(path).stem}.mend.png")
    img.save(part, "PNG")
    os.replace(part, path)
    if keep_time:
        # a model sheet mended keeps its time, so the drawings made from it do not read as older than it
        os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns))


def fill_open(path: Path, keep_time: bool = False) -> bool:
    """Clothes or a face left see-through become solid, in the drawing's paper white."""
    from PIL import Image
    share, mask = _open(path)
    if share < SEE_THROUGH or mask is None:
        return False
    with Image.open(path) as im:
        img = im.convert("RGBA")
    base = Image.new("RGBA", img.size, PAINT["white"] + (255,))
    base.alpha_composite(img)
    out = img.copy()
    out.paste(base, (0, 0), mask)
    _save(out, path, keep_time)
    return True


def recolour(path: Path, want: str, people: int = 1, sides: tuple[int, ...] | None = None,
             avoid: tuple | None = None, rgb: tuple | None = None, keep_time: bool = False) -> bool:
    """The clothes drawn in another colour than `want` repainted in it (flat fills only; lines, faces and things are
    kept): every measured garment not near `want`, or only those at `sides` (left to right)."""
    from PIL import Image, ImageFilter
    got = clothes(path, people, avoid, keep_cells=True)
    if not got:
        return False
    w, h = got[0]["size"]
    mask = Image.new("L", (w, h), 0)
    put = mask.load()
    wrong = set()
    for i, g in enumerate(got):
        if near(g["cls"], want) or (sides is not None and i not in sides):
            continue
        wrong.add(g["cls"])
        for c in g["cells"]:
            put[c % w, c // w] = 255
    if not wrong:
        return False
    with Image.open(path) as im:
        img = im.convert("RGBA")
    mask = mask.resize(img.size, Image.NEAREST).filter(ImageFilter.MaxFilter(5))
    mask = _and(mask, img.getchannel("A").point(lambda v: 255 if v >= 128 else 0), _class_mask(img, wrong))
    if mask.getbbox() is None:
        return False
    paint = tuple(rgb or PAINT.get(want, PAINT["grey"]))
    img.paste(Image.new("RGBA", img.size, (*paint, 255)), (0, 0), mask)
    _save(img, path, keep_time)
    return True


def _and(*masks):
    from PIL import ImageChops
    out = masks[0]
    for m in masks[1:]:
        out = ImageChops.multiply(out, m)
    return out


def _class_mask(img, classes: set[str]):
    """Where an image's pixels fall in any of `classes` (colour_class done on whole channels)."""
    from PIL import ImageChops
    h, s, v = img.convert("RGB").convert("HSV").split()
    sv, vv = round(0.13 * 255), round(LINE_V * 255)
    low_s = s.point(lambda x: 255 if x < sv else 0)
    lit = v.point(lambda x: 255 if x >= vv else 0)
    out = None
    for c in classes:
        if c == "white":
            m = _and(low_s, v.point(lambda x: 255 if x >= round(PAPER_V * 255) else 0))
        elif c == "grey":
            m = _and(low_s, lit, v.point(lambda x: 255 if x < round(PAPER_V * 255) else 0))
        elif c == "brown":
            m = _and(ImageChops.invert(low_s), lit, v.point(lambda x: 255 if x < round(0.62 * 255) else 0),
                     h.point(lambda x: 255 if 0.03 * 256 <= x < 0.12 * 256 else 0))
        elif c in CLASSES[:12]:
            k = CLASSES.index(c)
            lo, hi = (k - 0.5) * 256 / 12, (k + 0.5) * 256 / 12
            m = _and(ImageChops.invert(low_s), lit,
                     h.point(lambda x: 255 if lo <= x < hi or lo <= x - 256 < hi else 0))
        else:
            continue
        out = m if out is None else ImageChops.lighter(out, m)
    return out if out is not None else s.point(lambda x: 0)


# ------------------------------------------------------------------ the film's drawings, measured
def _avoid(path: Path, beside: bool) -> tuple | None:
    if not beside:
        return None
    from .providers.draw import thing_in
    return thing_in(path)


def expected(c: dict, sheet: Path | None) -> tuple[list[str], str]:
    """The colours a person's clothes may be (the main one first) and where they come from: their words, else their
    model sheet."""
    words = words_clothes(c.get("who") or "")
    if words:
        return words, "words"
    got = sheet_clothes(sheet) if sheet else None
    return ([got] if got else []), "sheet"


def _fits(cls: str, allowed: list[str]) -> bool:
    return any(near(cls, a) for a in allowed)


NEUTRAL = ("white", "grey")     # clothes left paper white or grey: the only drift the tool repaints itself


def _not_black(exp: list[str]) -> list[str]:
    """The colours to measure clothes against: black reads as the drawing's lines, so a black jacket is measured by
    the colours worn with it and the white or grey shirt under it; black alone is not measured."""
    rest = [c for c in exp if c != "black"]
    return rest + [c for c in NEUTRAL if c not in rest] if rest and len(rest) < len(exp) else rest


def off_clothes(path: Path, exp: list[str], avoid: tuple | None = None, things: set[str] = frozenset()) -> str | None:
    """The colour one person's clothes are drawn in when it is none of `exp`: the biggest fill under the face outside
    a held thing's colours, unless a fill of an expected colour a quarter its size is there too (a jacket behind a
    gilt frame or a trunk). None when the clothes fit or nothing is measurable."""
    exp = _not_black(exp)
    if not exp:
        return None             # black clothes read as the drawing's lines: only a tie or a shirt would be measured
    got = _body(path, 1, avoid)
    if not got:
        return None
    body = [r for r in got[0] if not any(near(r["cls"], t) for t in things)]
    if not body or _fits(body[0]["cls"], exp):
        return None
    if any(_fits(r["cls"], exp) and r["n"] >= 0.25 * body[0]["n"] for r in got[0]):
        return None
    return body[0]["cls"]


def _things(story: dict, c: dict, pose: str, file_of) -> tuple[bool, set[str]]:
    """(the pose holds or stands beside a thing, the colours of those things' own pictures)."""
    props = story.get("props") or {}
    tids = [t for t in ((c.get("holds") or {}).get(pose), (c.get("beside") or {}).get(pose)) if t]
    cols: set[str] = set()
    for t in tids:
        f = file_of((props.get(t) or {}).get("asset") or t)
        if f is not None:
            cols |= palette(f)
    return bool(tids), cols


def findings(story: dict, file_of) -> dict[str, dict]:
    """Measured faults per drawing id of the film's people: {"who", "what", "fix", "avoid"}, plus "mend" when the tool
    repairs it itself (("fill",), ("paint", colour, sides, keep time)), "ask" (the colour) when eyes must say what a
    measured colour is, or "note" when the words and the drawings disagree. `file_of(aid)` is the drawing's file."""
    cast = story.get("cast") or {}
    out: dict[str, dict] = {}
    want: dict[str, list[str]] = {}
    for cid, c in cast.items():
        if c.get("pair") or c.get("group"):
            continue
        sheet = file_of(f"{cid}_sheet")
        exp, src = expected(c, sheet)
        want[cid] = exp
        got = sheet_clothes(sheet) if src == "words" and sheet else None
        if got and not _fits(got, exp):
            # the drawings agreeing with their sheet outvote the words: the words change, not the drawings
            fit_sheet = fit_words = 0
            for pose in c.get("poses") or []:
                f = file_of(f"{cid}_{pose}")
                wear = clothes(f) if f is not None and not (c.get("wears") or {}).get(pose) else None
                if wear:
                    fit_sheet += _fits(wear[0]["cls"], [got])
                    fit_words += _fits(wear[0]["cls"], exp)
            entry = {"who": cid, "avoid": None, "what": f"the model sheet's clothes are {got} though its words say "
                     f"{exp[0]}", "fix": f"the clothes {exp[0]}, as the words say"}
            if fit_sheet > fit_words or got not in NEUTRAL:
                want[cid] = [got] + exp
                n = len(c.get("poses") or []) + 1
                # a changed "who" redraws the person too, so a weak model must not take it for the cheap way
                out[f"{cid}_sheet"] = {**entry, "note": True, "what": f"{cid}'s model sheet and {fit_sheet} of its "
                                       f"drawings wear {got}, its words say {exp[0]}", "fix": f"the film shows {cid} in "
                                       f"{got} throughout, so it may stay; changing {cid}'s words to {got} or drawing "
                                       f"in {exp[0]} both draw the sheet and every drawing of {cid} again ({n} tries)"}
            else:
                out[f"{cid}_sheet"] = {**entry, "mend": [("paint", exp[0], None, True)]}
    for cid, c in cast.items():
        group = int(c.get("group") or 0)
        for pose in c.get("poses") or []:
            aid = f"{cid}_{pose}"
            f = file_of(aid)
            if f is None:
                continue
            mend, faults, fixable, ask = [], [], True, None
            g = ghost(f)
            if g >= GHOST_MIN:
                fixable = False
                faults.append((f"{round(100 * g, 1)}% of it drawn half see-through (a doubled or faded outline, a "
                               "ghost cap or hair)", "one clean, solid outline: nothing doubled, faded or see-through"))
            avoid = _avoid(f, pose in (c.get("beside") or {}))
            held, thing_cols = _things(story, c, pose, file_of)
            people = 2 if c.get("pair") else 1
            seen = 0 if group else heads(f, avoid)
            if seen > people:
                fixable = False
                faults.append((f"{seen} faces drawn for {people} {'person' if people == 1 else 'people'} "
                               "(a second head)", f"{'one head' if people == 1 else 'two heads'} only: nothing above "
                               "or behind the person drawn as another face"))
            # a held pane of glass or an empty frame is clear inside the outline by design
            if not held and see_through(f) >= SEE_THROUGH:
                # filled in white, then painted in the person's colour when theirs is another
                mend += [("fill",)] + ([("paint", want[cid][0], None, False)] if want.get(cid) else [])
                faults.append(("clothes or face left see-through inside the outline", "solid clothes and face"))
            if (c.get("wears") or {}).get(pose):
                pass
            elif c.get("pair"):
                pair = list(c["pair"])[:2]
                got = clothes(f, 2)
                if got and len(got) == 2:
                    bad = [i for i, (gc, who) in enumerate(zip(got, pair)) if _not_black(want.get(who) or [])
                           and not _fits(gc["cls"], _not_black(want[who]))
                           and not any(near(gc["cls"], t) for t in thing_cols)]
                    for i in bad:
                        faults.append((f"{pair[i]} wears {got[i]['cls']} here, {want[pair[i]][0]} everywhere else",
                                       f"{pair[i]} in {want[pair[i]][0]} clothes"))
                    if bad and not held and all(got[i]["cls"] in NEUTRAL for i in bad):
                        mend.append(("paint", None, tuple(bad), False))
                    elif bad:
                        ask = got[bad[0]]["cls"]
            elif group:
                # held to its words only: a sheet of several people measures too loosely to hold others to
                exp = words_clothes(c.get("who") or "")
                # a tall thing in front of a group hides whose clothes are whose; a flat one lies apart from them
                tall = avoid is not None and avoid[3] - avoid[1] >= 0.35
                got = None if tall else clothes(f, group)
                if len(exp) == group and got and len(got) == group:
                    extra = sorted({x["cls"] for x in got if not any(near(x["cls"], e) for e in exp)})
                    lost = sorted({e for e in exp if not any(near(x["cls"], e) for x in got)})
                    if extra or lost:
                        fixable = False
                        faults.append((f"the group's clothes are {', '.join(x['cls'] for x in got)}; its words give "
                                       f"{', '.join(exp)}", f"the group in {', '.join(exp)} clothes, as its words say"))
            elif want.get(cid):
                exp = want[cid]
                off = off_clothes(f, exp, avoid, thing_cols)
                if off:
                    faults.append((f"clothes {off}, though {cid} wears {exp[0]}",
                                   f"{cid}'s clothes {exp[0]}, as on the model sheet"))
                    # paper white or grey on a person holding nothing is clothes left unpainted; a saturated colour
                    # may be a gilt frame or a trunk the screenplay never named, so eyes say what it is
                    if off in NEUTRAL and not held:
                        if not any(m[0] == "paint" for m in mend):
                            mend.append(("paint", exp[0], None, False))
                    else:
                        ask = off
            if faults:
                entry = {"who": cid, "what": "; ".join(w for w, _ in faults), "fix": "; ".join(x for _, x in faults),
                         "avoid": avoid}
                if not fixable:
                    out[aid] = entry
                elif ask:
                    # eyes first: the tool repaints nothing it is unsure of (a see-through body is still filled)
                    fill = [m for m in mend if m[0] == "fill"]
                    out[aid] = {**entry, "ask": ask, **({"mend": fill} if fill else {})}
                elif mend:
                    out[aid] = {**entry, "mend": mend}
                if aid in out and c.get("pair"):
                    out[aid]["pair"] = [(want.get(w) or [None])[0] for w in list(c["pair"])[:2]]
    return out


def mend(path: Path, how: list, pair: list | None = None, avoid: tuple | None = None) -> bool:
    """Apply the tool's own repairs to a drawing, in order; True when the file changed."""
    done = False
    for step in how:
        if step[0] == "fill":
            done = fill_open(path) or done
        elif step[0] == "paint" and step[1]:
            n = 4 if Path(path).stem.endswith("_sheet") else 1
            done = recolour(path, step[1], people=n, avoid=avoid, keep_time=step[3]) or done
        elif step[0] == "paint" and pair:
            for i in step[2]:
                if pair[i]:
                    done = recolour(path, pair[i], people=2, sides=(i,), keep_time=step[3]) or done
    return done

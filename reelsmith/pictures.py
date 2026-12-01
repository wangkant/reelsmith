"""The pictures a tool result names, sent with it: the headless loop attaches them as image parts, the MCP server as
image content after the text. One rule for both: sheets first, a few stills beside them, at most `limit` (the loop
PICTURES_MAX, elided later by its context budget; the MCP server fewer, since its client keeps every result)."""
from __future__ import annotations

import io
from pathlib import Path

PICTURES_MAX = 20               # a 150 s film's review is 19 sheets
STILLS_WITH_SHEETS = 4          # the sheets already show the stills; a few at full size for detail
MAX_EDGE = 1440                 # keeps a 1280x1440 watch sheet at full size
PICTURES_LINE = "(look at these pictures, sent with this result, before the next step:"
# tools that make or show pictures; listings (assets, describe, check, stock without a name) only name them
PICTURE_TOOLS = {"preview", "render", "review", "draw", "draw_many", "animate", "tween", "parallax", "capture",
                 "import_asset", "take", "frames", "scenes", "stock", "run_script"}
STORY_PICTURES = {"direct", "plan", "looked", "seen"}


def shows_pictures(name: str, args: dict | None) -> bool:
    """Whether a call of tool `name` with `args` sends the pictures its result names."""
    if name == "story":
        # the comparison, pick and line sheets a story result names are its pictures
        return str((args or {}).get("action") or "").strip().lower() in STORY_PICTURES
    return name in PICTURE_TOOLS and (name != "stock" or bool(str((args or {}).get("name") or "").strip()))


def with_pictures(project, text: str, reader: str = "read_file", limit: int = PICTURES_MAX) -> tuple[str, list[Path]]:
    """The pictures a result names, sheets first, as files to send, and the text with a line saying which those are;
    the rest stay named only (`reader` is the tool that opens one)."""
    from . import tools as rtools
    from .workspace import project_root
    if limit <= 0:
        return text, []
    try:
        root = project_root(project)
        named = rtools.pictures_named(root, text)
    except Exception:  # noqa: BLE001 - the result matters more than its pictures
        return text, []
    if not named:
        return text, []
    sheets = [f for f in named if rtools.is_sheet(f)][:limit]
    room = min(limit - len(sheets), STILLS_WITH_SHEETS if sheets else limit)
    stills = [f for f in named if f not in sheets][:room]
    shown = sheets + stills
    line = f"{PICTURES_LINE} {', '.join(shown)}"
    rest = [f for f in named if f not in shown]
    if rest:
        line += f"; named only ({len(rest)}, open with {reader} if needed): {', '.join(rest)}"
    return f"{text}\n{line})", [root / f for f in shown]


def jpeg(path, max_edge: int = MAX_EDGE) -> bytes:
    """The image downscaled to max_edge, as JPEG q85 (alpha flattened on white)."""
    from PIL import Image, ImageOps
    with Image.open(path) as im:
        im.seek(0)
        im = ImageOps.exif_transpose(im)
        if im.mode in ("RGBA", "LA") or (im.mode == "P" and "transparency" in im.info):
            im = im.convert("RGBA")
            flat = Image.new("RGB", im.size, (255, 255, 255))
            flat.paste(im, mask=im.getchannel("A"))
            im = flat
        else:
            im = im.convert("RGB")
        if max_edge and max(im.size) > max_edge:
            im.thumbnail((max_edge, max_edge), Image.Resampling.LANCZOS)
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=85, optimize=True)
    return buf.getvalue()

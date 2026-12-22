"""Every agent-facing tool (spec 10) as a plain function returning text. The MCP server, the CLI and the runner call
these. No tool raises: a failure comes back as text that says what to do, with `ok` False on the result."""
import copy
import functools
import importlib
import inspect
import json
import os
import re
import shutil
from datetime import datetime
from pathlib import Path

from . import locales, sidecar
from . import render as R
from .checks import check_project, platform_of
from .media import run_tree
from .profiles import PLAYBOOKS, ProfileError, choose, fps_label, parse_canvas
from .workspace import (PROJECT_FILE, WorkspaceError, find_workspace, profile_for, project_file, project_root,
                        root_fence)

ROOT = Path(__file__).resolve().parent.parent
MANUAL = ROOT / "docs" / "manual.md"
PLATFORMS = ROOT / "docs" / "platforms"
KIT_DOC = ROOT / "docs" / "kit.md"
MAX_NOTE_CHARS = 4000
MAX_NOTES_SHOWN = 30000
MAX_LINES = 60
LOOK = "they come with this result, or open them with Read"
SHEET_KEY = "dark bands = outside the safe area (the platform's UI or the title-safe margin), yellow line = its edge"
TYPECHECK_TIMEOUT_S = 5 * 60


class ToolResult(str):
    """The text a tool returns; `ok` is False when the call failed or found blocking problems."""
    ok: bool = True

    def __new__(cls, text: str, ok: bool = True):
        obj = super().__new__(cls, text)
        obj.ok = ok
        return obj


class ToolInputError(ValueError):
    """The call's arguments cannot be used; the message says how to call it."""


def _ok(text: str) -> ToolResult:
    return ToolResult(text, True)


def _fail(text: str) -> ToolResult:
    return ToolResult(text, False)


def _mod(name: str):
    return importlib.import_module(f"{__package__}.{name}")


def tool(fn):
    """Turn every exception into actionable text; plain strings become ok results."""
    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        try:
            result = fn(*args, **kwargs)
        except (ToolInputError, R.RenderError) as exc:
            return _fail(str(exc))
        except WorkspaceError as exc:
            return _fail(f"workspace problem: {exc}")
        except ModuleNotFoundError as exc:
            return _fail(f"{fn.__name__} is unavailable: module {exc.name} is missing from this reelsmith install. "
                         "Tell the operator; other tools still work.")
        except Exception as exc:  # noqa: BLE001 - nothing may reach the client as an exception
            return _fail(f"{fn.__name__} failed: {type(exc).__name__}: {exc}")
        if isinstance(result, ToolResult):
            return result
        return _ok(result if isinstance(result, str) else json.dumps(result, ensure_ascii=False, indent=1))
    return wrapper


_PICTURE = r"\.(?:png|jpe?g|webp|gif)"
PICTURE_FOLDERS = ("assets", "voice", "out", "build")     # the project folders whose pictures a result may name
_NAMED_FILE = re.compile(r"(?:^|(?<=[\s:(\[\"'=,]))\x00?((?:" + "|".join(PICTURE_FOLDERS)
                         + r")/[^\s,;\"'()\[\]<>|*?]*?" + _PICTURE + r")(?![A-Za-z0-9_])", re.I)
_SHEET = re.compile(r"^(?:contact|sheet[_-]|sweep-)|_sheet\.", re.I)     # contact, review, draw-batch, sweep, model


def is_sheet(rel: str) -> bool:
    """A picture of many pictures: a contact, review, sweep, draw-batch or model sheet."""
    return bool(_SHEET.search(str(rel).replace("\\", "/").rsplit("/", 1)[-1]))


def pictures_named(root: Path, text: str, first: list[str] = ()) -> list[str]:
    """Project-relative paths of the pictures `text` names that exist in the project, in the order named."""
    for form in sorted({str(root), root.as_posix()}, key=len, reverse=True):
        text = text.replace(form + "\\", "\x00").replace(form + "/", "\x00")
    found: list[str] = []
    for rel in [*first, *(m.group(1) for m in _NAMED_FILE.finditer(text.replace("\\", "/")))]:
        rel = rel.replace("\\", "/")
        if rel in found or not re.search(_PICTURE + "$", rel, re.I):
            continue
        path = project_file(root, rel)
        if path is not None and path.is_file():
            found.append(rel)
    return found


def _project(project: str, must_exist: bool = True) -> Path:
    if not isinstance(project, str) or not project.strip():
        raise ToolInputError("project must be the path of a project folder (the folder holding project.json)")
    root = project_root(project.strip())
    allowed = root_fence()
    if allowed:
        base = Path(allowed).expanduser().resolve()
        if root != base and base not in root.parents:
            raise ToolInputError(f"{root} is outside {base}: projects must live inside it")
    if must_exist and not (root / PROJECT_FILE).is_file():
        hint = "create it with new_project" if not root.exists() else "write project.json there or call new_project"
        raise ToolInputError(f"no project at {root} ({PROJECT_FILE} missing): {hint}")
    return root


def _lines(rows: list, limit: int = MAX_LINES) -> str:
    rows = [str(r) for r in rows]
    if len(rows) > limit:
        rows = rows[:limit] + [f"... {len(rows) - limit} more"]
    return "\n".join(rows)


def _json_arg(value, what: str):
    if isinstance(value, str):
        try:
            return json.loads(value)
        except ValueError as exc:
            raise ToolInputError(f"{what} is not valid JSON: {exc}") from exc
    return value


def _seconds(root: Path, value) -> float:
    """A Time argument in seconds, read as the project reads it (resolve.time_of); "clip:X.end" means X's last
    frame, where X still shows."""
    seconds = R.seconds_of(root, value)
    if R.ends_clip(value):
        seconds = max(0.0, seconds - 1 / profile_for(root).fps)
    return seconds


# ------------------------------------------------------------------ reading
@tool
def manual(project: str = "", part: str = "") -> str:
    """The reelsmith manual: how the editor works, the project format, Times, every tool, edit ops, components,
    making a film people watch and what blocks delivery. With `project`, the playbook of its profile's platform
    follows (Douyin, Bilibili, YouTube, TikTok, Reels, Xiaohongshu, WeChat Channels): how a film is made there,
    and chapters that cannot apply to the project are left out (the last line names them). `part` gives one
    chapter by its title ("Tools", "Editing footage"). Read it once before your first edit."""
    text = MANUAL.read_text(encoding="utf-8")
    if part and part.strip():
        return _manual_part(text, part)
    if not project:
        books = {}
        for name, book in PLAYBOOKS.items():
            books.setdefault(book, []).append(name)
        listed = "; ".join(f"{', '.join(names)} → {_book_title(book)}" for book, names in books.items())
        return (f"{text}\n---\nPlatform playbooks, one per platform profile: {listed}. Call manual(project) once the "
                f"project exists to get its profile's playbook after this text (files in {PLATFORMS}).\n")
    root = _project(project)
    name = platform_of(root)
    text, left = _manual_for(text, root, name)
    book = PLAYBOOKS.get(name)
    if not book:
        return f"{text}\n---\nThis project's canvas ({name}) is not a platform profile: no playbook.\n{left}"
    lines = (PLATFORMS / f"{book}.md").read_text(encoding="utf-8").splitlines()
    body = lines[1:lines.index("## Sources")] if "## Sources" in lines else lines[1:]
    return (f"{text}\n# This film is for {_book_title(book)}\n\nThe playbook of profile `{name}`; its rules win "
            f"over the general chapters above. Sources for every [^note]: {PLATFORMS / f'{book}.md'}.\n"
            + "\n".join(body).rstrip() + f"\n\n---\n{left}")


def _chapters(text: str) -> list[str]:
    return re.split(r"(?m)^(?=## )", text)


def _chapter_title(chapter: str) -> str:
    return chapter.splitlines()[0].lstrip("#").strip() if chapter.startswith("## ") else ""


def _manual_part(text: str, part: str) -> ToolResult:
    want = part.strip().lower()
    chapters = [c for c in _chapters(text) if _chapter_title(c)]
    found = [c for c in chapters if _chapter_title(c).lower() == want] or \
        [c for c in chapters if _chapter_title(c).lower().startswith(want)]
    if not found:
        return _fail(f"no chapter {part!r}; the chapters are: {', '.join(map(_chapter_title, chapters))}")
    return _ok(found[0].rstrip() + "\n")


def _has_footage(root: Path) -> bool:
    """Imported video, a video clip or a transcript: the footage chapter applies."""
    try:
        data = json.loads((root / PROJECT_FILE).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return True
    assets = data.get("assets") if isinstance(data.get("assets"), dict) else {}
    if any(isinstance(a, dict) and a.get("kind") == "video" for a in assets.values()):
        return True
    clips = [c for t in data.get("tracks") or [] if isinstance(t, dict) for c in t.get("clips") or []]
    return any(isinstance(c, dict) and c.get("type") == "video" for c in clips) or \
        any((root / "assets").glob("*.transcript.json"))


def _manual_for(text: str, root: Path, platform: str) -> tuple[str, str]:
    """The manual without what cannot apply to this project, and the line naming what was left out."""
    left, kept = [], []
    footage = _has_footage(root)
    for chapter in _chapters(text):
        title = _chapter_title(chapter)
        if title == "Tools":
            # the schemas carry the table; the notes under it are said nowhere else
            notes = "".join(r for r in chapter.splitlines(keepends=True) if not r.startswith("|"))
            kept.append(re.sub(r"\n{3,}", "\n\n", notes))
            left.append("the Tools table (the tool descriptions carry it)")
        elif title == "Editing footage" and not footage:
            left.append('"Editing footage" (no video or transcript here)')
        elif title == "The canvas and the platform":
            mine = _one_profile_row(chapter, profile_for(root).name, platform)
            if mine != chapter:
                left.append("other profiles' canvas rows")
            kept.append(mine)
        else:
            kept.append(chapter)
    line = (f"Left out for this project: {'; '.join(left)}. manual(project, part=\"<chapter title>\") gives one "
            "chapter, manual() all.\n") if left else ""
    return "".join(kept), line


def _one_profile_row(chapter: str, *names: str) -> str:
    """The canvas table cut to the project's own profile, and any row its cells point to ("as douyin")."""
    rows = chapter.split("\n")
    table = [i for i, r in enumerate(rows) if r.startswith("| `")]
    mine = [i for i in table if any(f"`{n}`" in rows[i].split("|")[1] for n in names if n)]
    if not mine:
        return chapter
    named = {m for i in mine for m in re.findall(r"\bas ([a-z][\w-]*)", "|".join(rows[i].split("|")[2:]))}
    mine += [i for i in table if any(f"`{n}`" in rows[i].split("|")[1] for n in named)]
    return "\n".join(r for i, r in enumerate(rows) if i not in table or i in mine)


def _book_title(book: str) -> str:
    with (PLATFORMS / f"{book}.md").open(encoding="utf-8") as f:
        return f.readline().lstrip("#").strip()


@tool
def describe(project: str, at: float | str | None = None) -> str:
    """The editor's window as text: canvas, safe area, duration, voice lines, tracks bottom to top with their clips,
    assets and the latest issues. With `at` (seconds or a Time like "line:4"; "clip:c2.end" = c2's last frame),
    only what is on screen then."""
    root = _project(project)
    when = None if at is None or (isinstance(at, str) and not at.strip()) else _seconds(root, at)
    return _mod("resolve").describe(root, when)


@tool
def check(project: str) -> str:
    """Validate the project and apply the owner's rules. Errors block render; warnings and advice are information.
    Run it after a batch of edits and before render."""
    issues = check_project(_project(project))
    errs = [i for i in issues if i.level == "error"]
    warns = [i for i in issues if i.level == "warning"]
    advice = [i for i in issues if i.level == "advice"]
    if errs:
        head = f"BLOCKED: {len(errs)} error(s); render refuses until they are fixed."
    elif issues:
        head = f"OK: no errors ({len(warns)} warning(s), {len(advice)} advice; information only)."
    else:
        head = "OK: no issues."
    text = head + ("\n" + _lines(issues) if issues else "")
    return ToolResult(text, not errs)


@tool
def library(project: str, name: str = "") -> str:
    """The components a component clip can use (built-in presets and your own library): name, source, what it is
    and its prop names. With `name`, one component in full: props schema, example props and the source file to read
    as a model. Also gives the path of the @reelsmith/kit reference (docs/kit.md) and the packages a component can
    import (the renderer's and the workspace's own, added with add_package)."""
    root = _project(project)
    comps = _mod("library").components(root)
    kit = (f"@reelsmith/kit (what a component can import) is documented in {KIT_DOC}: its Exports block lists every "
           "export with its props; read that and the one section the film needs")
    if name:
        comp = comps.get(name)
        if comp is None:
            return _fail(f"no component {name!r}; there are: {', '.join(sorted(comps)) or 'none'}")
        return _component_text(comp, full=True) + "\n" + kit
    if not comps:
        return f"no components found (presets missing and the library is empty)\n{kit}"
    rows = [_component_text(comps[n], full=False) for n in sorted(comps)]
    ws = find_workspace(root)
    where = f"\nYour own components go in {ws.components_dir} (Name.tsx + Name.meta.json)." if ws else ""
    packages = _mod("workbench").packages_text(ws.root if ws else None)
    return (f"{len(rows)} component(s) (props: * = required; library(project, name) gives one in full):\n"
            + "\n".join(rows) + where + f"\n{kit}\n{packages}")


def _first_sentence(text: str, limit: int = 110) -> str:
    text = " ".join(str(text or "").split())
    m = re.match(r"^(.+?[.。!?！？])(\s|$)", text)
    text = m.group(1) if m else text
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _prop_names(schema: dict) -> str:
    props = schema.get("properties") if isinstance(schema, dict) else None
    if not isinstance(props, dict) or not props:
        return "(none)" if isinstance(schema, dict) and schema.get("additionalProperties") is False else "(any)"
    required = set(schema.get("required") or [])
    return ", ".join(f"{k}*" if k in required else k for k in props)


def _component_text(comp, full: bool) -> str:
    name, src, desc, schema, problem = comp.name, comp.source, comp.description, comp.schema, comp.problem
    if not full:
        bad = f"\n  cannot be used: {problem}" if problem else ""
        return f"- {name} ({src}): {_first_sentence(desc)}\n  props: {_prop_names(schema)}{bad}"
    rows = [f"{name} ({src}): {desc}"] + ([f"cannot be used: {problem}"] if problem else []) + \
        ["props schema:", json.dumps(schema, ensure_ascii=False, indent=1)]
    if comp.example is not None:
        rows += ["example props:", json.dumps(comp.example, ensure_ascii=False, indent=1)]
    rows.append(f"source: {comp.path}")
    return "\n".join(rows)


@tool
def notes(project: str) -> str:
    """Your own notes for this workspace (library/NOTES.md): what worked, what to avoid. Read them when you start."""
    root = _project(project)
    ws = find_workspace(root)
    if not ws:
        return _fail("this project is outside a workspace (no workspace.json above it): there are no notes")
    if not ws.notes_path.is_file() or not ws.notes_path.read_text(encoding="utf-8").strip():
        return "no notes yet: add what you learn with note"
    return _head_and_tail(ws.notes_path.read_text(encoding="utf-8"), ws.notes_path)


def _head_and_tail(text: str, path: Path, limit: int = MAX_NOTES_SHOWN) -> str:
    """Long notes lose their middle: standing rules sit at the head, the newest notes at the tail."""
    if len(text) <= limit:
        return text
    head_end = text.rfind("\n", 0, limit // 2) + 1 or limit // 2
    tail_from = len(text) - (limit - head_end)
    tail_start = text.find("\n", tail_from) + 1 or tail_from
    cut = text[head_end:tail_start]
    shown = (text[:head_end] + f"\n[... {len(cut)} characters ({cut.count(chr(10))} lines) left out here; the whole "
             f"file is {path} ...]\n\n" + text[tail_start:])
    return text if len(shown) >= len(text) else shown       # a cut smaller than its marker saves nothing


@tool
def note(project: str, text: str) -> str:
    """Append a dated note at the end of the workspace's library/NOTES.md for future work (a lesson, a preference,
    a fix). Keep it short and specific. To put it under a heading or reword old notes, edit NOTES.md with your
    file tools."""
    root = _project(project)
    text = (text or "").strip()
    if not text:
        raise ToolInputError("text is empty: write the note")
    if len(text) > MAX_NOTE_CHARS:
        raise ToolInputError(f"{len(text)} characters; a note takes at most {MAX_NOTE_CHARS}: keep it short")
    ws = find_workspace(root)
    if not ws:
        return _fail("this project is outside a workspace (no workspace.json above it): notes need a workspace")
    ws.notes_path.parent.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M")
    with ws.notes_path.open("a", encoding="utf-8", newline="\n") as f:
        f.write(f"\n## {stamp} · {root.name}\n{text}\n")
    return f"noted in {ws.notes_path}"


# ------------------------------------------------------------------ editing
@tool
def new_project(project: str, profile: str = "", title: str = "", canvas: str = "", locale: str = "",
                from_project: str = "") -> str:
    """Create a project folder with an empty project.json (no tracks yet), assets/, voice/ and script.md.
    Put it in <workspace>/projects/<name> to get the workspace's library, rules and keys. profile: a profile name
    (landscape, vertical, square, portrait, youtube, shorts, douyin, douyin-long, tiktok, reels, bilibili,
    bilibili-story, xiaohongshu, channels or one of the workspace's); empty takes the workspace's (else landscape).
    A platform profile has a playbook (the result names it; manual(project) returns it) and gets handover.md.
    canvas: "WIDTHxHEIGHT" or "WIDTHxHEIGHT@FPS" ("1920x1080@25", "1920x1080@29.97") for a canvas of your own based on `profile`.
    locale: the film's language as a BCP-47 tag ("en", "zh-CN", "ja"); empty takes the workspace's (else en).
    from_project: the folder of a project to put on this canvas: its assets and voice (hard-linked), edit, meta
    and theme come along (its locale too unless `locale` is given), every box mapped from its safe area to this
    one; look at the result with preview."""
    root = _project(project, must_exist=False)
    if (root / PROJECT_FILE).is_file():
        return _fail(f"{root / PROJECT_FILE} already exists: edit it instead")
    src = old = None
    if from_project:
        src = _project(from_project)
        old = json.loads((src / PROJECT_FILE).read_text(encoding="utf-8"))
        locale = locale or old.get("locale") or ""
    ws = find_workspace(root)
    custom, own = (ws.profiles, ws.config.get("profile")) if ws else (None, None)
    value = None
    try:
        if canvas:
            base = profile or (own if isinstance(own, str) else "")
            value = {**({"base": base} if base else {}), **parse_canvas(canvas)}
        elif profile:
            value = profile
        made = choose(value, own, custom)
    except ProfileError as exc:
        raise ToolInputError(str(exc)) from None
    if locale:
        try:
            locale = locales.check(locale)
        except ValueError as exc:
            raise ToolInputError(str(exc)) from None
    doc = {"version": 2, **({"profile": value} if value else {}), **({"locale": locale} if locale else {}),
           "meta": {"title": title, "desc": "", "topic": "", "shape": "", "sources": []}, "assets": {}, "tracks": []}
    for sub in ("assets", "voice"):
        (root / sub).mkdir(parents=True, exist_ok=True)
    mapped = ""
    if old is not None:
        doc.update({k: v for k, v in old.items() if k not in ("version", "profile", "locale")})
        if title:
            doc["meta"] = {**(doc.get("meta") or {}), "title": title}
        try:
            was = profile_for(src).safe
        except ValueError as exc:
            raise ToolInputError(f"the profile of {src} cannot be read: {exc}") from None
        boxes = _map_boxes(doc.get("tracks") or [], was, made.safe)
        files = _bring_media(src, root, old.get("assets") or {})
        mapped = (f"\nfrom {src}: {files} file(s) brought in, {boxes} box(es) mapped from its safe area x {was.x}-"
                  f"{was.x + was.w}, y {was.y}-{was.y + was.h} to this one; text sizes are as they were. Look at "
                  "every scene with preview before render.")
    # LF on every OS: the files are diffed, hashed and edited by tools that expect it
    (root / PROJECT_FILE).write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8",
                                     newline="\n")
    script = root / "script.md"
    if not script.exists():
        script.write_text("# Research, sources and script\n", encoding="utf-8", newline="\n")
    where = f"in workspace {ws.root}" if ws else "outside any workspace (no library, default rules, keys from env)"
    s = made.safe
    book = PLAYBOOKS.get(platform_of(root))
    playbook = (f"\nplaybook for {_book_title(book)}: {PLATFORMS / f'{book}.md'}; read manual(project) before you "
                "edit: it adds this playbook to the manual" if book else "")
    handover = root / sidecar.HANDOVER_FILE
    if book and not handover.exists():
        handover.write_text(sidecar.handover_skeleton(book, title), encoding="utf-8", newline="\n")
        playbook += f"\n{handover}: what to hand over beside the film; fill its {sidecar.TODO} lines before you deliver"
    return (f"created {root / PROJECT_FILE} {where}: {made.name} {made.width}x{made.height} {fps_label(made.fps)} "
            f"fps, safe area x {s.x}-{s.x + s.w}, y {s.y}-{s.y + s.h}{mapped}{playbook}")


def _map_boxes(tracks: list, was, now) -> int:
    """Every pixel box (and x/y/w/h keyframe) moved from safe area `was` to `now`, x and w by the safe width, y and
    h by the safe height; "full" and "safe" stay."""
    sx, sy = now.w / was.w, now.h / was.h
    at = {"x": lambda v: now.x + (v - was.x) * sx, "y": lambda v: now.y + (v - was.y) * sy,
          "w": lambda v: v * sx, "h": lambda v: v * sy}
    count = 0
    for track in tracks:
        for item in [track] + list(track.get("clips") or []):
            box = item.get("box")
            if isinstance(box, dict):
                item["box"] = {k: (round(at[k](v), 1) if k in at and isinstance(v, (int, float)) else v)
                               for k, v in box.items()}
                count += 1
            for prop, frames in (item.get("keyframes") or {}).items():
                for kf in frames if prop in at and isinstance(frames, list) else []:
                    if isinstance(kf, dict) and isinstance(kf.get("v"), (int, float)):
                        kf["v"] = round(at[prop](kf["v"]), 1)
    return count


def _bring_media(src: Path, root: Path, assets: dict) -> int:
    """The first project's assets/ and voice/ files and every asset file elsewhere in it, at the same paths: media
    hard-linked (else copied), JSON copied so an edit of one project's file never shows in the other."""
    bring_in = _mod("providers.importer")._bring_in
    files = {f for sub in ("assets", "voice") if (src / sub).is_dir() for f in (src / sub).rglob("*") if f.is_file()}
    for entry in assets.values():
        for key in ("path", "transcript"):
            f = (src / str(entry.get(key) or "")).resolve() if isinstance(entry, dict) and entry.get(key) else None
            if f is not None and f.is_file() and src in f.parents:
                files.add(f)
    for f in files:
        dst = root / f.relative_to(src)
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.unlink(missing_ok=True)
        if f.suffix.lower() == ".json":
            shutil.copyfile(f, dst)
        else:
            bring_in(f, dst)
    return len(files)


def _ops_arg(ops) -> list[dict]:
    ops = _json_arg(ops, "ops")
    if isinstance(ops, dict):
        ops = [ops]
    if not isinstance(ops, list) or not ops:
        raise ToolInputError('ops must be a list of edit ops, e.g. '
                             '[{"op": "set", "path": "meta.title", "value": "..."}]')
    for n, op in enumerate(ops):
        if not isinstance(op, dict) or not isinstance(op.get("op"), str):
            raise ToolInputError(f"ops[{n}] must be an object with an \"op\" name (add_clip, update_clip, ...)")
    return ops


@tool
def edit(project: str, ops: list[dict] | dict | str) -> str:
    """Apply a batch of edit ops atomically: all apply and validate, or nothing changes. Ops: add_track,
    update_track, remove_track, add_clip, update_clip, remove_clip, move_clip, split_clip, set_keyframes, add_asset
    (an existing id is replaced), update_asset ({"op": "update_asset", "id", "set": {...}}: deep merge, null
    removes a key), remove_asset, set (see the manual). Ripple edits for footage: ripple_delete ({"start", "end",
    "tracks"?}: take a film range out and close the gap), insert_gap ({"at", "dur", "tracks"?}: open room),
    trim_clip ({"id", "in"?, "out"?, "ripple"?}: a clip's in/out, in source seconds for video and audio). Every
    applied batch can be undone."""
    root = _project(project)
    ops = _ops_arg(ops)
    held = ""
    if (root / "story.json").is_file():
        try:
            held = _mod("story").touched_story_tracks(
                json.loads((root / PROJECT_FILE).read_text(encoding="utf-8-sig")), ops)
        except (OSError, ValueError):
            held = ""
    if held:
        return _fail(f"REFUSED: nothing changed. track {held} is compiled from story.json: change the story "
                     '(story(p, "patch", ...)) instead')
    ok, issues, summary = _mod("ops").apply(root, ops)
    if not ok:
        rows = ["REFUSED: nothing changed."] + [str(i) for i in issues] + ([summary] if summary else [])
        return _fail(_lines(rows))
    text = f"applied: {summary}" if summary else "applied"
    return text + ("\n" + _lines(issues) if issues else "")


@tool
def undo(project: str, steps: int = 1) -> str:
    """Undo the last `steps` edit batches: project.json goes back to the snapshot taken before them. Registering an
    asset (import_asset, speak, draw, capture, animate, transcribe) is a batch too. redo puts back what undo
    replaced."""
    root = _project(project)
    if isinstance(steps, bool) or not isinstance(steps, int) or steps < 1:
        raise ToolInputError("steps must be a whole number >= 1")
    ok, text = _mod("ops").undo(root, steps)
    return ToolResult(text, ok)


@tool
def redo(project: str) -> str:
    """Put back what the last undo replaced (until another edit is made); undo takes it back again."""
    ok, text = _mod("ops").redo(_project(project))
    return ToolResult(text, ok)


# ------------------------------------------------------------------ looking and rendering
def _layout_rows(layout: list[str]) -> list[str]:
    if not layout:
        return ["layout: ok (no words outside the safe area, cut, overflowing, tiny, overlapping or low-contrast)"]
    errs = sum(1 for r in layout if r.startswith("[error]"))
    head = f"layout: {len(layout)} problem(s)" + (f", {errs} would block render" if errs else "")
    return [head] + layout


@tool
def preview(project: str, times: list[float | str] | float | str = [],  # noqa: B006 - never mutated
            sweep: bool = False) -> str:
    """Render stills at the given moments straight from the project (no full render): seconds or Times like
    "line:3", "clip:c2+0.5", "end-1" ("clip:c2.end" = c2's last frame). Up to 24 per call. Returns PNG paths (an
    agent loop that shows pictures sends the sheets with the result, else open them with Read), a contact sheet
    with the platform's UI bands darkened and the safe area outlined, and
    measured layout problems. sweep=true also measures the whole film as render does before it encodes (a still
    every second, spread out on films over 10 minutes, plus one in any text or caption between them; no film is
    made): every layout problem that would stop render shows now, with stills of the flagged moments, sheets of every
    swept still and where one picture holds longest or an earlier picture returns."""
    root = _project(project)
    if isinstance(times, str) and times.strip().startswith("["):
        times = _json_arg(times, "times")
    if times is None or times == "":
        times = []
    if not isinstance(times, list):
        times = [times]                     # one Time on its own
    scenes_note = ""
    if not times and not sweep and (root / "story.json").is_file():
        times = _mod("story").preview_times(root)
        scenes_note = "one still per story scene (its start + 0.6 s) and per shot" if times else ""
    res = R.preview(root, times, sweep=bool(sweep))
    if not res.get("ok"):
        if res.get("stage") == "component":         # leads with "component X crashed at File.tsx:N"
            return _fail(_lines([str(res.get("error"))], 120))
        head = "preview failed" if res.get("transient") else f"preview failed ({res.get('stage')})"
        return _fail(_lines(res.get("crashes", []) + [f"{head}: {res.get('error')}"] + res.get("issues", []), 120))
    rows = list(res.get("crashes") or [])
    if res.get("sweep"):
        sw = res["sweep"]
        every = "one a second" if sw.get("every_s", 1) <= 1 else f"one every {sw['every_s']:g} s"
        rows.append(f"sweep: measured {sw['measured']} still(s), {every} and one in any text or caption between them; "
                    f"kept {sw['kept']} (asked or flagged)")
        if sw.get("sheets"):
            rows.append(f"every swept still, small, its second printed ({LOOK}): {', '.join(sw['sheets'])}")
        rows += [f"{p} (information, not a rule)" for p in sw.get("pictures") or []]
    rows.append(f"{len(res['frames'])} still(s) of a {res['duration_s']} s film at {res['fps']:g} fps"
                + (f", {scenes_note}" if scenes_note else "") + f" ({LOOK}):")
    rows += [f"- {f['t']:.2f}s (frame {f['frame']}): {f['png']}" for f in res["frames"]]
    if res.get("contact"):
        rows.append(f"contact sheet ({SHEET_KEY}; keep words out of the dark bands): {res['contact']}")
    rows += _layout_rows(res.get("layout") or [])
    rows += [f"note: {n}" for n in res.get("notes") or []]
    if res.get("browserErrors"):
        rows += ["browser errors (often a wrong asset path):"] + [f"- {e}" for e in res["browserErrors"][:10]]
    return _lines(rows, 160)


def _timing_text(rep: dict) -> str:
    """The main stages' seconds (the report has render.mjs's finer split)."""
    t = rep.get("timings") or {}
    parts = []
    for stage in ("check", "layout", "film", "master", "film_check"):
        if isinstance(t.get(stage), (int, float)):
            bundle = t.get(f"{stage}_bundle")
            parts.append(f"{stage.replace('_', ' ')} {t[stage]:g} s"
                         + (f" (bundle {bundle:g} s)" if isinstance(bundle, (int, float)) else "")
                         + (" (reused: the same film was measured last time)"
                            if stage == "layout" and rep.get("layout_reused") else ""))
    return f"stages: {', '.join(parts)}" if parts else ""


def _render_text(rep: dict) -> ToolResult:
    fc = rep.get("film_check") or {}
    issues = rep.get("issues") or []
    timing = _timing_text(rep)
    if rep.get("ok"):
        rows = [f"DELIVERED: {rep['film']} ({fc.get('duration_s')} s, {fc.get('width')}x{fc.get('height')} "
                f"{fc.get('fps'):g} fps, {fc.get('vcodec')}/{fc.get('acodec')}, {fc.get('lufs')} LUFS, "
                f"{fc.get('size_mb')} MB; rendered in {rep.get('render_s')} s). Watched below as review watches it."]
        rows += [timing] if timing else []
        side = rep.get("sidecars") or {}
        for c in side.get("captions") or []:
            rows.append(f"captions {c['track']} ({c['language'] or 'no language'}"
                        f"{', hidden: file only' if c['hidden'] else ''}, {c['cues']} cue(s)): {c['srt']}, {c['vtt']}")
        if side.get("chapters"):
            rows.append(f"chapters ({len(side['chapters'])}, also in the mp4): "
                        f"{Path(rep['film']).parent / 'chapters.txt'}")
        rows += [f"{c['name']}: {c['label']} of frame 0, {c['png']}" for c in side.get("covers") or []]
        rows += [f"note: {n}" for n in (fc.get("notes") or []) + (rep.get("notes") or [])]
        rows += [r for r in rep.get("layout") or []] + issues
        return _ok(_lines(rows))
    if rep.get("stage") == "infra":
        rows = [f"NOT DELIVERED: {rep.get('error')}"]
    else:
        rows = [f"NOT DELIVERED (stopped at {rep.get('stage')}): {rep.get('error')}"]
    rows += rep.get("crashes") or []
    if rep.get("stage") == "check":
        rows += issues
    rows += _layout_rows(rep["layout"])[1:] if rep.get("layout") else []
    rows += [f"film check: {p}" for p in fc.get("problems") or []]
    rows += [timing] if timing else []
    if rep.get("rejected_film"):
        rows.append(f"the rejected film (not delivered), to look at: {rep['rejected_film']}")
    if rep.get("layout_frames"):
        rows.append("stills of the flagged moments: " + ", ".join(rep["layout_frames"][:8]))
    rows.append("The previous out/film.mp4 is kept: review watches that film, not this cut."
                if rep.get("kept_previous") else "No film was delivered.")
    rows.append(f"Full report: {Path(rep.get('project', '.')) / 'build' / 'report.json'}")
    return _fail(_lines(rows))


def _draft_text(res: dict) -> ToolResult:
    if not res.get("ok"):
        return _fail(_lines([f"DRAFT FAILED ({res.get('stage')}): {res.get('error')}"] + res.get("issues", [])))
    return _ok(f"DRAFT (not delivered): {res['film']} ({res['width']}x{res['height']}, {res['from_s']:.2f}-"
               f"{res['to_s']:.2f} s of the film; rendered in {res['render_s']:g} s). A quick look: fast-encoded, not "
               "mastered and not checked; render without draft delivers the film. Watched below as review watches "
               "a film.")


@tool
def render(project: str, draft: bool = False, start: float | str = "", end: float | str = "",
           scale: float = R.DRAFT_SCALE) -> str:
    """Render the whole film to out/film.mp4: refuses on check errors; measures text layout (the same pass as
    preview sweep=true); renders, masters loudness and runs the delivery checks; writes every captions track as
    out/captions/<track>.srt and .vtt, the chapters as out/chapters.txt and the covers a platform profile asks for
    (frame 0, cut as its playbook says) as out/cover.png and the like. Anything failing keeps the previous film
    and says what to fix; a transient renderer failure is retried once and said to be one. Takes minutes: preview
    first. draft=true renders a quick low-quality look to build/draft.mp4 instead (no layout pass, no mastering, no
    delivery checks; out/ untouched): `scale` 0.1-1 of the canvas (default 0.5), `start`/`end` (seconds or Times)
    for a part of the film. Every film or draft made is watched at once as review does: look at every sheet the
    result names (sent with it, or open them with Read) before the next step."""
    root = _project(project)
    if draft:
        res = R.draft(root, start, end, scale)
        text = _draft_text(res)
        return _watched(root, text, res["film"], res["from_s"]) if res.get("ok") else text
    if start not in ("", None) or end not in ("", None):
        raise ToolInputError("start and end are for a draft (draft=true): a delivered film is always the whole film")
    wait = _mod("story").head_size_wait(root) or _mod("picplan").render_gate(root)
    if wait:
        return _fail(wait)
    rep = R.render(root)
    text = _render_text(rep)
    if rep.get("ok"):
        watched = _watched(root, text)
        ask = _mod("picplan").after_render(root)
        if not ask:
            return watched
        # the line sheets the ask names come before the review sheets, so they are the pictures sent first
        head = str(text)
        return ToolResult(f"{head}\n{ask}{str(watched)[len(head):]}", watched.ok)
    if rep.get("rejected_film"):
        return _watched(root, ToolResult(f"{text}\nThe sheets below are of the rejected cut, not of out/film.mp4.",
                                         False), rep["rejected_film"])
    return text


def _runs(frames: list[dict], key) -> list[tuple[float, float, object, int]]:
    """Consecutive frames with the same key(frame): [(first t, last t, value, frames), ...]."""
    runs: list[list] = []
    for f in frames:
        v = key(f)
        if runs and runs[-1][2] == v:
            runs[-1][1] = f["t"]
            runs[-1][3] += 1
        else:
            runs.append([f["t"], f["t"], v, 1])
    return [tuple(r) for r in runs]


@tool
def review(project: str, n: int = 0, every: float = R.WATCH_EVERY_S) -> str:
    """Watch the delivered out/film.mp4 as a viewer meets it: a frame every `every` seconds (default 1) from the
    first, on phone-size sheets in order, with the voice line heard at each frame (without narration, the caption on
    screen) and the stretches where the picture does not change. render does this for every cut it makes; call
    review to watch again at another `every`. Look at every sheet, first to last (an agent loop that shows pictures
    sends them with the result, else open them with Read). n > 0: only n evenly spaced frames (2-24) on one sheet."""
    res = R.review(_project(project), n, every)
    if "sheets" not in res:
        rows = [f"{len(res['frames'])} frame(s) of {res['film']} ({res['duration_s']} s), {LOOK}:"]
        rows += [f"- {f['t']:.2f}s: {f['png']}" for f in res["frames"]]
        if res.get("contact"):
            rows.append(f"contact sheet ({SHEET_KEY}): {res['contact']}")
        return ToolResult(_lines(rows), bool(res.get("ok")))
    return ToolResult(_lines(_watch_rows(res), 160), bool(res.get("ok")))


def _watch_rows(res: dict) -> list[str]:
    """review's text for R.watch's sheets: the sheets in order, what is heard at each frame, the still stretches."""
    frames, step, offset = res["frames"], res["every_s"], float(res.get("offset_s") or 0.0)
    rows = [f"watched {res['film']} ({res['duration_s']} s): {len(frames)} frames, one every {step:.4g} s, on "
            f"{len(res['sheets'])} sheet(s) in order at phone size ({SHEET_KEY}). Look at every sheet, first to last, "
            f"before the next step ({LOOK}): this is the film as a viewer meets it."]
    if offset:
        rows.append(f"a draft of a part: the times on the sheets and below are the film's, from {offset:g} s")
    rows += [f"- sheet {i}, {s['from_s']:g}-{s['to_s']:g} s: {s['png']}" for i, s in enumerate(res["sheets"], 1)]
    if not frames:
        rows.append("no frame could be taken: the film is shorter than one step or unreadable; render again")
    span = lambda a, b: f"{a:g} s" if a == b else f"{a:g}-{b:g} s"  # noqa: E731
    if res.get("voice"):
        said = {f["t"]: f["said"] for f in frames}
        rows.append("heard at each frame:")
        rows += [f"- {span(a, b)}: " + (f"[{ln}] {said[a]}" if ln else "(no voice)")
                 for a, b, ln, _ in _runs(frames, lambda f: f.get("line"))]
    elif res.get("captions"):
        rows.append("no voice line (no voice.json); the caption on screen at each frame:")
        rows += [f"- {span(a, b)}: " + (shown or "(no caption)")
                 for a, b, shown, _ in _runs(frames, lambda f: f.get("shown"))]
    else:
        rows.append("no voice line to list (no voice.json): what is heard is footage or music")
    still = [(a, b) for a, b, same, count in _runs(frames, lambda f: bool(f.get("same"))) if same and count >= 2]
    if still:
        rows.append("the picture does not change (a still screen):")
        rows += [f"- {span(max(offset, round(a - step, 2)), b)}" for a, b in still]
    at = f"{offset:g} s + " if offset else ""
    rows.append(f"single frames: {Path(frames[0]['png']).parent if frames else '-'} "
                f"(watch_NNNN.png = {at}NNNN x {step:.6g} s)")
    return rows


def _watched(root: Path, result: ToolResult, film=None, offset: float = 0.0) -> ToolResult:
    """A rendered cut with review's sheets of it after the render's own text; a failed watch never fails the render."""
    try:
        rows = _watch_rows(R.watch(root, film, offset=offset))
    except Exception as exc:  # noqa: BLE001 - the film is made; the sheets are for looking at it
        rows = [f"the watch sheets of this cut could not be made ({type(exc).__name__}: {exc}); look at it with "
                "review"]
    return ToolResult(f"{result}\n{_lines(rows, 160)}", result.ok)


@tool
def export_captions(project: str, track: str = "") -> str:
    """Write captions as subtitle files without rendering: out/captions/<track>.srt (SubRip) and .vtt (WebVTT) for
    every captions track, or only `track`. A hidden captions track is written too: that is how a second language
    ships as a file only. Times are the film's as it stands; render writes the same files with the film."""
    res = R.export_captions(_project(project), track or None)
    if not res.get("ok"):
        return _fail(_lines([res["error"]] + res.get("issues", [])))
    rows = [f"wrote {len(res['files'])} captions track(s):"]
    rows += [f"- {f['track']} ({f['language'] or 'no language'}{', hidden' if f['hidden'] else ''}, {f['cues']} "
             f"cue(s)): {f['srt']}, {f['vtt']}" for f in res["files"]]
    rows += [f"note: {res['note']}"] if res.get("note") else []
    return _lines(rows)


# ------------------------------------------------------------------ typecheck
def _typecheck_config(ws, renderer: Path) -> Path:
    nm = (renderer / "node_modules").as_posix()
    kit = (renderer / "src" / "kit").as_posix()
    own = (ws.root / "node_modules").as_posix()
    comp = ws.components_dir.as_posix()
    renderer_first = [f"{nm}/@types/*", f"{nm}/*", f"{own}/@types/*", f"{own}/*"]
    path = ws.cache_dir / "typecheck" / "tsconfig.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    media_types = path.with_name("media.d.ts")       # what the bundler gives for `import x from "../made/x.png"`
    media_types.write_text("".join(f'declare module "*.{e}" {{ const src: string; export default src; }}\n'
                                   for e in ("png", "svg", "jpg", "jpeg", "webp", "gif", "mp3", "wav", "mp4")),
                           encoding="utf-8", newline="\n")
    cfg = {
        "compilerOptions": {
            "target": "ES2022", "module": "ES2022", "moduleResolution": "bundler", "jsx": "react-jsx",
            "lib": ["DOM", "DOM.Iterable", "ES2022"], "strict": True, "noEmit": True, "skipLibCheck": True,
            "esModuleInterop": True, "forceConsistentCasingInFileNames": True, "types": [],
            "resolveJsonModule": True, "typeRoots": [f"{nm}/@types"],
            # the library sits outside the renderer: bare imports go to the workspace's packages first, the
            # renderer's own (react, remotion) to the renderer first, as the bundle resolves them; @types before a
            # package without types; the kit folder before a stray kit.tsx
            "paths": {"@reelsmith/kit": [f"{kit}/index", kit],
                      **{p: [x.replace("*", p) for x in renderer_first]
                         for p in ("react", "react-dom", "remotion")},
                      **{f"{p}/*": [x.replace("*", f"{p}/*") for x in renderer_first]
                         for p in ("react", "react-dom", "remotion")},
                      "@remotion/*": [x.replace("*", "@remotion/*") for x in renderer_first],
                      "*": [f"{own}/@types/*", f"{own}/*", f"{nm}/@types/*", f"{nm}/*"]},
        },
        "include": [f"{comp}/**/*.tsx", f"{comp}/**/*.ts", media_types.as_posix()],
    }
    path.write_text(json.dumps(cfg, indent=1), encoding="utf-8", newline="\n")
    return path


@tool
def typecheck(project: str) -> str:
    """Type-check your own components (library/components/*.tsx) with the renderer's TypeScript, before a preview
    bundles them. Lists errors in your files; errors elsewhere are counted, not shown."""
    root = _project(project)
    ws = find_workspace(root)
    if not ws:
        return _fail("this project is outside a workspace: there is no component library to check")
    files = sorted(ws.components_dir.glob("*.ts*")) if ws.components_dir.is_dir() else []
    if not files:
        return f"no components in {ws.components_dir} yet: nothing to check"
    renderer = R.RENDERER
    tsc = renderer / "node_modules" / "typescript" / "bin" / "tsc"
    node = shutil.which("node")
    if not node or not tsc.is_file():
        return _fail(f"cannot type-check: {'node is not on PATH' if not node else f'{tsc} is missing'}")
    cfg = _typecheck_config(ws, renderer)
    rc, out, err, timed = run_tree([node, tsc, "-p", cfg, "--pretty", "false"], cwd=ws.library_dir,
                                   timeout=TYPECHECK_TIMEOUT_S)
    if timed:
        return _fail("the type check ran over 5 minutes and was stopped")
    rows = [r.strip() for r in (out + "\n" + err).splitlines() if r.strip()]
    errors = [r for r in rows if re.search(r"error TS\d+", r)]
    mine = [r for r in errors if r.replace("\\", "/").startswith("components/")]
    others = len(errors) - len(mine)
    if rc != 0 and not errors:
        return _fail(f"the type check did not run (exit {rc}): {_lines(rows[-10:], 10)}")
    elsewhere = (f" ({others} error(s) outside your library, in reelsmith's own code: not yours to fix)"
                 if others else "")
    if not mine:
        return f"{len(files)} file(s) in {ws.components_dir}: no type errors{elsewhere}"
    return _fail(f"{len(mine)} type error(s) in {ws.library_dir}{elsewhere}:\n{_lines(mine, 40)}")


# ------------------------------------------------------------------ the workbench (packages, scripts)
def _workspace_of(project: str):
    root = _project(project, must_exist=False)
    ws = find_workspace(root)
    if not ws:
        raise ToolInputError(f"{root} is outside a workspace (no workspace.json above it): packages belong to a "
                             "workspace")
    return root, ws


def _workbench_call(name: str, *args) -> ToolResult:
    W = _mod("workbench")
    try:
        ok, text = getattr(W, name)(*args)
    except W.WorkbenchError as exc:
        raise ToolInputError(str(exc)) from None
    return ToolResult(text, ok)


@tool
def add_package(project: str, names: list[str] = []) -> str:  # noqa: B006 - never mutated
    """Add npm packages your components and scripts can import, e.g. ["d3-shape", "simplex-noise@4.0.3"]: registry
    names, optionally @version or @tag. They go into the workspace (package.json, node_modules) and stay for every
    film; their install scripts never run. No names: reinstall what package.json lists. Packages the renderer ships
    (react, remotion...) are already there; other @remotion/* follow the renderer's version. library lists what can
    be imported."""
    _, ws = _workspace_of(project)
    names = [names] if isinstance(names, str) else list(names or [])
    result = _workbench_call("add_packages", ws.root, names)
    if result.ok and names:
        result = ToolResult(f"{result}\nImport them by name in your components; typecheck sees them too.", True)
    return result


@tool
def run_script(project: str, script: str, args: list[str] = [],  # noqa: B006 - never mutated
               timeout_s: float = 120) -> str:
    """Run a Node script you wrote (.mjs/.js in the project, or library/tools/... to keep it) to make a file or
    precompute data: a texture, a traced path, a baked simulation. Sandboxed: it reads only the project, the library
    and installed packages, writes only <project>/made/ and library/made/ (at most 1 GB a run), gets no keys, no
    network, no node:sqlite, and starts or signals no other process; cwd is the project; stopped after timeout_s. A
    component uses what it made with staticFile("made/...") or an import from "../made/..." (library/made)."""
    root = _project(project)
    return _workbench_call("run_script", root, find_workspace(root), script, list(args or []), timeout_s)


# ------------------------------------------------------------------ providers (assets)
def _provider(name: str, root: Path, **kwargs) -> ToolResult:
    fn = getattr(_mod("providers"), name)
    result = fn(root, **{k: v for k, v in kwargs.items() if v is not None})
    if isinstance(result, tuple):
        return ToolResult(str(result[0]), not result[1])          # providers return text or (text, is_error)
    return _ok(result)


def _id_arg(value: str, what: str = "id") -> str:
    if not isinstance(value, str) or not re.match(r"^[A-Za-z0-9][A-Za-z0-9_\-]{0,63}$", value or ""):
        raise ToolInputError(f"{what} must be 1-64 letters, digits, _ or - (starting with a letter or digit)")
    return value


@tool
def speak(project: str, lines: list[str | dict], gap_s: float = 0.22) -> str:
    """Narrate: one item per voice line, a string or {"text", "pace"?, "emotion"?}. pace: "slower", "normal",
    "faster" or a speed factor 0.5-2 relative to normal (1.0 normal, 0.9 a little slower, 1.1 a little faster).
    emotion: a word or two (at most 20 characters, e.g. "surprised", "calm") passed to the voice as an
    instruction; how much it changes depends on the voice model. gap_s: silence between lines. Writes
    voice/voice.wav and voice/voice.json (line times) from exactly these lines, sets the project's voice if unset:
    always pass every line, changed or not; unchanged lines come from the cache and cost nothing. Paid: estimates
    first and refuses over budget."""
    lines = _json_arg(lines, "lines")
    if not isinstance(lines, list) or not lines:
        raise ToolInputError('lines must be a non-empty list, e.g. ["First line.", {"text": "Second line.", '
                             '"pace": 0.95}]')
    root = _project(project)
    result = _provider("speak", root, lines=lines, gap_s=gap_s)
    if result.ok and (root / "story.json").is_file():
        rep, what = _mod("story").compile_project(root)
        rows = [f"story.json follows the new narration: {what}"] + rep.rows()
        result = ToolResult(f"{result}\n{_lines(rows)}", result.ok)
    return result


@tool
def capture(project: str, url: str, id: str, match: str = "", viewport: str = "") -> str:
    """Screenshot a web page as evidence asset `id` (assets/<id>.png), boxing the sentence that contains `match` (a
    short exact phrase from the page, 8-20 characters is safest; empty boxes the title). viewport: "phone" (430 CSS
    px wide) or "desktop" (1440 CSS px wide); empty follows the canvas (phone on a canvas taller than wide, desktop
    on a wide or square one)."""
    if not re.match(r"^https?://", url or ""):
        raise ToolInputError("url must start with http:// or https://")
    if viewport not in ("", "phone", "desktop"):
        raise ToolInputError('viewport must be "phone", "desktop" or empty (follow the canvas)')
    return _provider("capture", _project(project), url=url, match=match or None, id=_id_arg(id),
                     viewport=viewport or None)


@tool
def draw(project: str, id: str, prompt: str, style_ref_asset: str = "", size: str = "", cutout: bool = False,
         match_asset: str = "", twin_of: str = "", hold_asset: str = "", near_asset: str = "") -> str:
    """Generate an original image asset `id` from `prompt` (optionally in the style of an image asset). size: an
    aspect "9:16", "2:3", "3:4", "4:5", "1:1", "4:3", "3:2", "16:9" (default: nearest the canvas) or "WxH" (sides
    256-4096). Paid or rate-limited by provider; slow (minutes). cutout=true: one subject on a real transparent
    background, scaled down into size (never enlarged), trimmed to itself. match_asset: a plate this picture goes
    into, matching its camera, light and colour (with cutout only the object, trimmed at its own size: place it at
    its real size; without, the same place). twin_of: a cut-out this is the same drawing of, with the one change the
    prompt names (mouth closed, eyes shut); it comes back on that drawing's canvas so the two swap without a jump,
    with the fit reported. Only one of style_ref_asset, match_asset, twin_of. hold_asset: with style_ref_asset a
    person's model sheet, the thing drawn in their hands; near_asset: a thing drawn beside them. Several: draw_many."""
    if not (prompt or "").strip():
        raise ToolInputError("prompt is empty: describe the picture")
    if not isinstance(cutout, bool):
        raise ToolInputError("cutout must be true or false")
    wait = _mod("picplan").gate(_project(project), [str(id)])
    if wait:
        return _fail(wait)
    return _provider("draw", _project(project), id=_id_arg(id), prompt=prompt,
                     style_ref_asset=style_ref_asset or None, size=size or None, cutout=cutout,
                     match_asset=match_asset or None, twin_of=twin_of or None, hold_asset=hold_asset or None,
                     near_asset=near_asset or None)


def _plan_prompts(root: Path) -> dict[str, dict]:
    """Every drawing story.json plans, by id, as its draw_many item."""
    S = _mod("story")
    data, _ = S.read(root)
    return S.build(root, data).prompts if data is not None else {}


@tool
def draw_many(project: str, pictures: list[dict]) -> str:
    """Draw 1-8 pictures at once: each item {"id", "prompt", "size"?, "cutout"?, "style_ref_asset"?,
    "match_asset"?, "twin_of"?, "hold_asset"?, "near_asset"?} with draw's meanings (hold_asset: a thing's picture, shown
    beside the model sheet in style_ref_asset, that the person is drawn holding; near_asset: a thing drawn with them),
    each counted, checked and registered as draw does. A drawing story.json plans may be given by its id alone ({"id"}, plus "fix": what was wrong with its last
    drawing): the plan supplies its prompt. Returns one line per picture in the order given (ok with its path, or
    why not; one failure never loses the others) and a labelled contact sheet under build/draws/: look at the
    sheet, open a single picture only for fine detail. An item whose match_asset, style_ref_asset or twin_of names
    another item waits for that picture and uses the new one (and is not tried if it failed)."""
    pictures = _json_arg(pictures, "pictures")
    if not isinstance(pictures, list) or not pictures:
        raise ToolInputError('pictures must be a non-empty list, e.g. [{"id": "kitchen", "prompt": "...", "size": '
                             '"9:16"}, {"id": "pan", "prompt": "...", "cutout": true, "match_asset": "kitchen"}]')
    if any(isinstance(p, dict) and not str(p.get("prompt") or "").strip() for p in pictures):
        pictures = _mod("picplan").fill(pictures, _plan_prompts(_project(project)))
        bare = [str(p.get("id")) for p in pictures if isinstance(p, dict) and not str(p.get("prompt") or "").strip()]
        if bare:
            raise ToolInputError(f'{", ".join(bare[:6])}: no "prompt", and story.json plans no drawing of that id; '
                                 'give its prompt, or use the ids story(p, "plan") lists')
    wait = _mod("picplan").gate(_project(project), [str(p.get("id")) for p in pictures if isinstance(p, dict)])
    if wait:
        return _fail(wait)
    if hasattr(_mod("providers"), "draw_many"):
        return _provider("draw_many", _project(project), pictures=pictures)
    text, is_error = _mod("providers.draw").draw_many(_project(project), pictures=pictures)
    return ToolResult(str(text), not is_error)


@tool
def animate(project: str, id: str, image_asset: str, motion: str, seconds: float = 4, camera: str = "") -> str:
    """Turn image asset `image_asset` into a short silent video asset `id` (2-12 s) in which `motion` happens
    (what moves in the picture). `camera`: push, pull, pan_left, pan_right, rise or still (default push).
    Paid: estimates first and refuses over budget; a submitted job is resumed, never bought twice."""
    if not (motion or "").strip():
        raise ToolInputError("motion is empty: say what moves in the picture")
    return _provider("animate", _project(project), id=_id_arg(id), image_asset=_id_arg(image_asset, "image_asset"),
                     motion=motion, seconds=seconds, camera=camera or None)


def _motion(name: str, project: str, **kwargs) -> ToolResult:
    text, is_error = getattr(_mod("motion"), name)(_project(project), **kwargs)
    return ToolResult(str(text), not is_error)


@tool
def tween(project: str, id: str, frames: list[str], seconds: list[float], fps: float = 0, hold_first: float = 0,
          hold_last: float = 0) -> str:
    """An action as video asset `id`: `frames` are 2-6 image assets, key pictures of ONE shot in order (same camera,
    framing and size; only the action changes, drawn with match_asset on the first), `seconds` when each is reached
    (0 first, strictly rising). The frames between are filled on this machine (RIFE, free; about 2 s a frame at
    1080x1620): small steps between keys move cleanly, a far jump ghosts, so add a key pose. hold_first/hold_last:
    seconds of stillness at either end. At most 12 s; the pictures' size within the canvas, the project's fps unless
    `fps` is given, no sound and no transparency (a key with transparent pixels is refused: draw it on its full
    background). Play it inside a scene like any video asset. The first call downloads the model (RIFE about 23 MB;
    parallax uses Depth Anything V2 Small about 99 MB) into <workspace>/.cache/models; that folder can be copied to
    another workspace."""
    return _motion("tween", project, id=_id_arg(id), frames=_json_arg(frames, "frames"),
                   seconds=_json_arg(seconds, "seconds"), fps=fps, hold_first=hold_first, hold_last=hold_last)


@tool
def parallax(project: str, id: str, asset: str, seconds: float, move: dict, fps: float = 0) -> str:
    """A camera moving through one still as video asset `id`, `seconds` long (0.5-12): its depth is estimated once
    on this machine (Depth Anything V2, free; kept beside the picture as <name>.depth.png) and near things shift more
    than far ones. `move`: any of dolly (forward, a share of the distance to the nearest thing; about -0.15..0.15),
    truck (right) and pedestal (up), shares of the width (about -0.06..0.06), and ease "in-out" (default) or
    "linear". The picture is enlarged just enough that no border shows; a move that would tear edges or need more
    than 20% enlargement is refused with a size that works. No sound and no transparency (a still with transparent
    pixels is refused: draw it on its full background). Play it inside a scene like any video asset. The first call
    downloads the model (Depth Anything V2 Small about 99 MB; tween uses RIFE about 23 MB) into
    <workspace>/.cache/models; that folder can be copied to another workspace."""
    return _motion("parallax", project, id=_id_arg(id), asset=_id_arg(asset, "asset"), seconds=seconds,
                   move=_json_arg(move, "move"), fps=fps)


@tool
def sound(project: str, id: str, kind: str, seconds: float, seed: int | None = None, gain_db: float = 0) -> str:
    """A sound effect or ambience as audio asset `id`, synthesised on this machine with ffmpeg (free, about a second).
    Beds (stereo, 2-120 s, loop without a seam, levelled to -24 LUFS): room, street, wind, rain, kitchen, fire, water,
    crowd, night, office, cafe, market, forest, sea, train. One-shots (mono, 0.05-8 s, peak -3 dBTP, held tones lower):
    whoosh, thump, tick, pop, sizzle, crackle, pour, drip, steam, tear, clink, shutter, boing, plop, ding, chime, buzz,
    coin, register, poof, splat, zip, slide_up, slide_down, squeak, knock, page, stamp, type, heartbeat, zap, sparkle,
    drum, cymbal, badum, footsteps (an unknown kind lists what each sounds like). The same seed gives the same sound
    (default: from the id); gain_db shifts the level, never past -1 dBTP. Reports loudness, peak, the low/mid/high power
    split (nobody hears it) and a clip ready for edit."""
    text, is_error = _mod("sound").sound(_project(project), id=_id_arg(id), kind=kind,
                                         seconds=seconds, seed=seed, gain_db=gain_db)
    return ToolResult(str(text), not is_error)


@tool
def import_asset(project: str, id: str, source: str, kind: str = "") -> str:
    """Bring a local file into assets/ (any size; hard-linked when it is on the project's drive, so a big recording
    is not stored twice, else copied), or download an http(s) image/video/audio (size-capped), and register it as
    asset `id` (an existing id of the same kind is replaced). `kind` image, video, audio or evidence (a page
    screenshot you have: its box is the whole picture until you set one with the update_asset edit op); empty
    detects it from the file. This is also how music gets in: import a file you are allowed to use."""
    if not (source or "").strip():
        raise ToolInputError("source is empty: give a file path or an http(s) url")
    return _provider("import_asset", _project(project), id=_id_arg(id), source=source.strip(), kind=kind or None)


@tool
def assets(project: str) -> str:
    """The project's assets with kinds, sizes and durations."""
    return _provider("assets", _project(project))


# ------------------------------------------------------------------ stock (the workspace's reusable pictures)
def _stock(name: str, *args, **kwargs) -> ToolResult:
    S = _mod("stock")
    try:
        result = getattr(S, name)(*args, **kwargs)
    except S.StockError as exc:
        raise ToolInputError(str(exc)) from None
    except _mod("providers.config").ProviderError as exc:
        return _fail(str(exc))
    return ToolResult(result[0], not result[1]) if isinstance(result, tuple) else _ok(result)


@tool
def stock(project: str, kind: str = "", name: str = "") -> str:
    """The workspace's stock pictures every film can reuse (library/stock: poses with their twins, sets as layers,
    props), in its own look, and the catalogue names not yet in stock, by kind. `kind` pose, set or prop lists one
    kind with what each catalogue item is. `name` ("pose:shrug") shows one item in full: its files and meta, or the
    pictures take would draw for it. Read it before drawing a pose, a place or a thing: taking is cheaper."""
    return _stock("listing", _project(project), kind, name)


@tool
def take(project: str, items: list[str], cast: str = "", who: str = "") -> str:
    """Bring stock items into this project as image assets: items like ["pose:shrug", "set:kitchen", "prop:coin"]. A
    pose comes with its twins (<id>, <id>_shut, <id>_blink), a set as <id>_<layer>, a prop as <id>. A catalogue item
    not in stock is drawn first in the workspace's look (library/stock/look.json) and kept for later films: a pose
    with its closed-mouth twin and blink (3 draws), a set's plate then its piece, a prop as a cut-out. `cast` and
    `who` (cast="granny", who="an old woman, grey bun, floral padded jacket") make the poses a character of this
    film's own: its model sheet <cast>_sheet is drawn first when the project has none, each pose from it as
    <cast>_<pose> with twins, and they stay in the project. Take one pose first and look at the sheet. A failed twin
    is reported; the pose works without it. Ends with the poses manifest, each set's layer order and the clip's
    pics."""
    items = _json_arg(items, "items")
    if bool(str(cast or "").strip()) != bool(str(who or "").strip()):
        raise ToolInputError('cast and who go together: cast="granny" (a short id), who="what the character is and '
                             'wears, one sentence"')
    return _stock("take", _project(project), items, {"id": cast, "who": who} if str(cast or "").strip() else None)


@tool
def keep(project: str, ids: list[str], kind: str, what: str = "", name: str = "", replace: bool = False) -> str:
    """Save pictures you drew in this project into the workspace's stock, so later films take them. kind "pose": each
    id a pose cut-out, its twins found by name (<id>_shut, _half, _blink, _blink_open); "prop": each id a prop; "set":
    ids are one set's layers back to front (cut-out layers after the first stand in front of the figure), `name` its
    stock id (default: the layers' shared "<name>_" prefix). `what`: one line on what it is (default: the catalogue's
    or the asset's note). An item already in stock is refused unless replace=true."""
    return _stock("keep", _project(project), _json_arg(ids, "ids"), kind, what, name, bool(replace))


# ------------------------------------------------------------------ footage (looking at sources)
def _source_arg(value, what: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ToolInputError(f"{what} must be an asset id (see assets) or a file inside the project folder")
    return value.strip()


@tool
def probe(project: str, source: str) -> str:
    """What a media file holds: container, duration, size; the picture's codec, resolution, fps, rotation and colour
    (primaries, transfer, matrix; an HDR source, PQ, HLG or Dolby Vision, is flagged: the film is SDR and not
    tone-mapped); the sound's codec, channels, sample rate and loudness (LUFS, range, true peak). `source` is an
    asset id or a file inside the project folder. Text, then the same facts as JSON."""
    return _provider("probe", _project(project), source=_source_arg(source, "source"))


@tool
def frames(project: str, asset: str, times: list[float | str] | float | str = [],  # noqa: B006 - never mutated
           every: float = 0, n: int = 0, start: float | str = "", end: float | str = "") -> str:
    """Stills of a SOURCE video (an asset id, or a file inside the project) at source seconds, not the film's:
    `times` (seconds or m:ss, up to 24), or one every `every` seconds (from `start` to `end` if given; up to 48), or
    `n` evenly spaced (default 12). Returns PNG paths and a contact sheet with each still's source time burned
    in (the sheet comes with the result, or open them with Read). Use it to see what a recording holds before you
    cut it; on build/draft.mp4 or
    out/film.mp4 with every=0.1667 over a stretch, to judge animation at 6 frames a second."""
    if isinstance(times, str) and times.strip().startswith("["):
        times = _json_arg(times, "times")
    if times in (None, "") or times == []:
        times = None
    elif not isinstance(times, list):
        times = [times]
    return _provider("frames", _project(project), asset=_source_arg(asset, "asset"), times=times,
                     every=every or None, n=n or None, start=None if start in (None, "") else start,
                     end=None if end in (None, "") else end)


@tool
def scenes(project: str, asset: str, threshold: float = 0.3) -> str:
    """Shot cuts of a source video in source seconds (ffmpeg's scene score; `threshold` 0.01-0.99, lower finds
    softer cuts), every shot's start, end and length, and a contact sheet of each shot's first frame (it comes with
    the result, or open it with Read). Returns text and JSON."""
    return _provider("scenes", _project(project), asset=_source_arg(asset, "asset"), threshold=threshold)


@tool
def silences(project: str, asset: str, min_s: float = 0.5, noise_db: float = -35) -> str:
    """Silent ranges of a source's sound (quieter than `noise_db` dB for at least `min_s` seconds) and the sound
    ranges between them, in source seconds: the cut list for jump cuts (ripple_delete with "src:<clip>@<seconds>"
    Times). Returns text and JSON."""
    return _provider("silences", _project(project), asset=_source_arg(asset, "asset"), min_s=min_s,
                     noise_db=noise_db)


@tool
def transcribe(project: str, asset: str, language: str = "", prompt: str = "") -> str:
    """Word-level transcript of a video or audio asset (what is said and when, in source seconds), saved as
    assets/<id>.transcript.json and linked from the asset. `language`: an ISO code such as "en" or "zh" (empty:
    detected); `prompt`: names and words to spell right. Captions can then follow it (captions track "source":
    "clip:<id>"). Paid with an API provider: estimates first and refuses over budget; the same file with the same
    settings again comes back from the saved transcript, free."""
    return _provider("transcribe", _project(project), asset=_id_arg(asset, "asset"), language=language or None,
                     prompt=prompt or None)


# ------------------------------------------------------------------ the story document
def _story_obj(value, what: str) -> dict:
    value = _json_arg(value, what)
    if not isinstance(value, dict):
        raise ToolInputError(f"{what} must be one JSON object")
    return value


def _story_patch(data: dict, scene, cast, sets, props) -> list[str]:
    done = []
    if scene is not None:
        scene = dict(_story_obj(scene, "scene"))
        scenes = data.setdefault("scenes", [])
        if not isinstance(scenes, list):
            raise ToolInputError("story.json has no scenes list: write the whole story first")
        sid, after, remove = scene.pop("id", None), scene.pop("after", None), scene.pop("remove", False)
        for n, s in enumerate(scenes):
            if isinstance(s, dict) and not s.get("id"):
                scenes[n] = {**s, "id": f"s{n + 1}"}    # the name the tool's messages already use
        ids = [s.get("id") if isinstance(s, dict) else None for s in scenes]
        if remove:
            if sid not in ids:
                raise ToolInputError(f'no scene "{sid}" to remove; scenes: {", ".join(map(str, ids))}')
            scenes.pop(ids.index(sid))
            done.append(f"scene {sid} removed")
        elif not sid:
            raise ToolInputError('the scene needs an "id": the scene it replaces, or a new one')
        elif sid in ids and after is None:
            scenes[ids.index(sid)] = {"id": sid, **scene}
            done.append(f"scene {sid} replaced")
        else:
            if sid in ids:
                scenes.pop(ids.index(sid))
                ids.remove(sid)
            if after is not None and after not in ids:
                raise ToolInputError(f'"after": no scene "{after}"; scenes: {", ".join(map(str, ids))}')
            at = ids.index(after) + 1 if after is not None else len(scenes)
            scenes.insert(at, {"id": sid, **scene})
            done.append(f"scene {sid} {'placed after ' + after if after else 'added at the end'}")
    for key, value in (("cast", cast), ("sets", sets), ("props", props)):
        if value is None:
            continue
        part = data.setdefault(key, {})
        for k, v in _story_obj(value, key).items():
            if v is None:
                part.pop(k, None)
            else:
                part[k] = v
        done.append(f"{key} merged")
    if not done:
        raise ToolInputError('patch needs scene={...} (or {"id": "s4", "remove": true}), cast, sets or props')
    return done


def _story_result(rep, what: str, head: str) -> ToolResult:
    ok = what.startswith("compiled")
    rows = [f"{head}; {what}."] + rep.rows()
    if ok:
        long = [r for r in rep.plan[1:] if "(2." in r or "HOLD" in r]
        if rep.todraw:
            again = f", {len(rep.stale)} to draw again from a changed design" if rep.stale else ""
            rows.append(f'to draw: {len(rep.missing)} picture(s) or sound(s){again}; story(p, "plan") lists the calls')
        if long:
            rows.append(f"holds over 2 s: {len(long)} line(s); the plan marks them")
    return ToolResult(_lines(rows, 80), ok)


def _story_read(root: Path, data: dict) -> str:
    S = _mod("story")
    rows = [json.dumps(data, ensure_ascii=False, indent=1)]
    try:
        b = S.Build(root, data)
        rep = b.run()
        rep.two_steps = _mod("picplan").picture_mode(root)
    except Exception as exc:  # noqa: BLE001 - the file is shown even when it cannot be built
        return "\n".join(rows + [f"(scenes cannot be laid out: {exc})"])
    if not getattr(b, "scenes", None):
        return "\n".join(rows + ["Problems:"] + rep.rows())
    rows.append("Scenes:")
    for out in b.scenes:
        said = [ln for ln in b.lines if ln.t1 > out["at"] and ln.t0 < out["end"]]
        rows.append(f"- {out['id']} {out['at']:.1f}-{out['end']:.1f} s: "
                    + " ".join(f'{ln.i} "{ln.text}"' for ln in said))
        for p in out["people"]:
            poses = list(dict.fromkeys(bt["pose"] for bt in p["beats"]))
            drawn = [x for x in poses if b.has(f"{p['cast']}_{x}")]
            todo = [x for x in poses if x not in drawn]
            rows.append(f"    {p['key']}: drawn {', '.join(drawn) or '-'}"
                        + (f"; placeholders {', '.join(todo)}" if todo else ""))
    if rep.errors or rep.todraw:
        rows += ["Problems:"] + rep.rows()
    return "\n".join(rows)


@tool
def story(project: str, action: str = "read", story: dict | str | None = None, scene: dict | str | None = None,
          cast: dict | str | None = None, sets: dict | str | None = None, props: dict | str | None = None,
          script: dict | str | None = None, answers: dict | str | None = None) -> str:
    """Make the film. "direct": script = the screenplay (per line: part, link, pictures: one every 1.5-2 s, who is
    seen doing exactly what, holding what, where); the director checks the plan, writes story.json and compiles it
    (no script: the saved one); answers: its storyboard's weakest lines. "plan": the drawing calls. "looked":
    answers for step 1, the comparison sheets ("weakest" too), the before/after picks. "seen": per line sheet, by
    picture id, and "weakest". Each result says what to answer. Adjust story.json: "read"; "write"
    (story = the whole file); "patch" (scene = one scene by "id"; cast, sets, props merge, null removes); "schema".
    Anchors: "4" line 4 starts, "4:never" when "never" is said, "4.end", each +/- seconds.
    Example: story(p, "direct", script={"cast": {...}, "sets": {...}, "things": {...}, "lines": [{"n": 1, "part":
    "hook", "pictures": [{"where": "inn", "who": "ann", "does": "slams the key on the table, glaring", "holds":
    "key", "with": {"who": "bob", "does": "backs away, both palms up"}}]}]})"""
    S = _mod("story")
    root = _project(project)
    action = str(action or "read").strip().lower()
    if action == "schema":
        return json.dumps(S.schema(), ensure_ascii=False, indent=1)
    if action == "script_schema":
        return json.dumps(_mod("direct").schema(), ensure_ascii=False, indent=1)
    if action == "direct":
        if story is not None and script is None:
            raise ToolInputError('"direct" takes the screenplay in script={...}; story= is the whole story.json, for '
                                 '"write"')
        return _story_direct(root, script, _story_obj(answers, "answers") if answers is not None else None)
    if action in ("looked", "seen"):
        given = _story_obj(answers, "answers") if answers is not None else None
        if not given:
            raise ToolInputError('answers={...} is needed: "looked" takes {"<drawing id>": "ok" or what is wrong}, '
                                 '"seen" takes {"1": "nothing" or what is wrong, ...} per review sheet')
        PP, F = _mod("picplan"), _mod("refine")
        kept, probs, given = S.head_size_keep(root, given) if action == "looked" else ([], [], given)
        head = ([f"kept as drawn: {', '.join(kept)}."] if kept else []) + probs
        if probs or (kept and not given):
            return ToolResult(_lines(head + ([f"Not taken yet: {', '.join(given)}; answer them again."]
                                             if given else [])), not probs)
        if head:
            # the rest are answered as ever, after the line naming what was kept
            res = story(project, action, answers=given)
            return ToolResult("\n".join(head + [str(res)]), res.ok)
        if action == "seen":
            text, ok = PP.seen(root, given)
            return ToolResult(text, ok)
        # once step 1 is done, "looked" answers the comparison (a redrawn step 1 picture does not reopen step 1)
        if PP._read(root, PP.DRAW_STATE).get("done") and \
                ((F._state(root).get("compare") or {}).get("status") or F.compare_due(root)):
            def redirect():
                res = _story_direct(root, None)
                return _lines(str(res).splitlines(), 40), res.ok

            text, ok = F.compare_answer(root, given, lambda items: draw_many(project, items), redirect)
            return ToolResult(text, ok)
        text, ok = PP.looked(root, given, _plan_prompts(root))
        return ToolResult(text, ok)
    if action == "write":
        if story is None:
            if not S.story_path(root).is_file():
                raise ToolInputError('write needs story={...}: the whole file ({"story": 1, "cast": {...}, '
                                     '"sets": {...}, "props": {...}, "scenes": [...]})')
            rep, what = S.compile_project(root)
            return _story_result(rep, what, f"{S.STORY_FILE} compiled again as it is")
        data = _story_obj(story, "story")
        S.save(root, data)
        _mod("direct").stamp(root, None)
        rep, what = S.compile_project(root, data)
        return _story_result(rep, what, f"{S.STORY_FILE} saved")
    data, why = S.read(root)
    if action == "patch":
        if data is None:
            return _fail(f"{why}; patch changes an existing story")
        before = copy.deepcopy(data)
        done = _story_patch(data, scene, cast, sets, props)
        S.save(root, data)
        _mod("direct").restamp(root, before, data)
        rep, what = S.compile_project(root, data)
        return _story_result(rep, what, f"{S.STORY_FILE} saved ({', '.join(done)})")
    if data is None:
        return _fail(why)
    if action == "read":
        return _story_read(root, data)
    if action == "plan":
        rep = S.build(root, data)
        rows = rep.plan or ["(no table: the story does not lay out yet)"]
        steps = _mod("picplan").plan_steps(root, rep) if rep.todraw and not rep.errors else None
        problems = [r for r in rep.rows() if not (steps and r.startswith("Not drawn yet"))]
        rows += ["Problems:", *problems] if rep.errors or rep.warnings else []
        if steps:
            rows += ["Not drawn yet (placeholders play; check and render refuse until they exist):", *steps]
        elif rep.todraw and not rep.errors:
            rows.append(rep.r7())
        elif not rep.todraw:
            rows.append("Everything is drawn.")
        F = _mod("refine")
        wait = F.screenplay_wait(root)
        if wait:
            rows.append(wait)
        elif not rep.errors and F.compare_due(root, rep):
            rows.append(F.compare_ask(root))
        return ToolResult(_lines(rows, 160), not rep.errors)
    raise ToolInputError(f'action {action!r}: one of "direct", "read", "write", "patch", "plan", "looked", "seen", '
                         '"schema", "script_schema"')


def _story_direct(root: Path, script, answers: dict | None = None) -> ToolResult:
    """Check the screenplay, stage it as story.json and compile it; a refused screenplay leaves story.json as it
    was. Before the first drawing it asks for the storyboard's weakest lines; once all is drawn, for the
    comparison."""
    res = _story_direct_only(root, script)
    if res.ok:
        _mod("refine").redirect_done(root)
    if not res.ok or not _mod("picplan").picture_mode(root):
        return res
    F = _mod("refine")
    data, _ = _mod("direct").read(root)
    rows, ok = [str(res)], res.ok
    if answers and F.screenplay_wait(root):
        why = F.screenplay_answer(root, data or {}, answers)
        if why:
            rows += [f"The storyboard answer is not taken: {why}", F.screenplay_ask(root, data or {}, fresh=False)]
            ok = False
        else:
            rows.append("The storyboard's weakest lines are answered: draw step 1.")
    elif F.screenplay_due(root):
        rows.append(F.screenplay_ask(root, data or {}))
    elif F.screenplay_wait(root):
        rows.append(F.screenplay_ask(root, data or {}, fresh=False))
    elif F.compare_due(root):
        rows.append(F.compare_ask(root))
    return ToolResult(_lines(rows, 200), ok)


def _story_direct_only(root: Path, script) -> ToolResult:
    S, R = _mod("story"), _mod("direct")
    if script is None:
        data, why = R.read(root)
        if data is None:
            raise ToolInputError(why)
        head = f"{R.SCRIPT_FILE} directed again"
    else:
        data = _story_obj(script, "script")
        R.save(root, data)
        head = f"{R.SCRIPT_FILE} saved"
    d = R.direct(root, data)
    if d.errors:
        shown = _mod("picplan").order(d.errors)
        rows = [f"{head}; the screenplay is refused ({len(d.errors)} problem(s)), story.json is unchanged. Change "
                "the screenplay:"] + [f"error: {e}" for e in shown] + [f"warning: {w}" for w in d.warnings[:10]]
        return ToolResult(_lines(rows, 120), False)
    S.save(root, d.story)
    rep, what = S.compile_project(root, d.story)
    rep.warnings = [R.for_screenplay(w) for w in rep.warnings]
    # only a film that compiles counts as directed
    R.stamp(root, data if what.startswith("compiled") else None, d.story)
    steps = _mod("picplan").plan_steps(root, rep) if rep.todraw and not rep.errors else None
    if steps:
        # the drawing calls in their two steps, never the all-at-once list that step 2's gate refuses
        todraw, rep.todraw = rep.todraw, []
        res = _story_result(rep, what, f"{head}; the director wrote {S.STORY_FILE}")
        rep.todraw = todraw
        res = ToolResult(_lines([str(res), f"Not drawn yet: {len(rep.missing)} picture(s) or sound(s), in two "
                                 'steps (story(p, "plan") lists them again):', *steps], 120), res.ok)
    else:
        res = _story_result(rep, what, f"{head}; the director wrote {S.STORY_FILE}")
    extra = [f"warning: {w}" for w in d.warnings] + [f"director: {n}" for n in d.notes] + \
        ([f"drawings: {d.drawings}"] if d.drawings else [])
    return ToolResult(_lines([str(res), *extra], 120), res.ok) if extra else res


STORY_DOC = ROOT / "docs" / "story.md"


def _story_manual(project: str = "", part: str = "") -> str:
    """How to make a drawn story film with the story tool: the steps in order, how times and places are written, and
    what makes it good. Read it once before you start. part="editor" gives the full editor manual instead."""
    if part and part.strip():
        return manual(project, "" if part.strip().lower() == "editor" else part)
    return STORY_DOC.read_text(encoding="utf-8")


_story_manual.__name__ = _story_manual.__qualname__ = "manual"
story_manual = tool(_story_manual)


TOOLS = {f.__name__: f for f in (manual, describe, new_project, edit, undo, redo, check, library, preview, render,
                                 review, export_captions, speak, capture, draw, draw_many, animate, tween, parallax,
                                 sound, import_asset, assets, stock, take, keep,
                                 probe, frames, scenes, silences, transcribe, notes, note, typecheck, add_package,
                                 run_script, story)}
CLIENT_ARGUMENTS = ("wait_for_previous",)      # Gemini CLI offers it on every tool and sends it to the server
GROUPS = {"story": ("new_project", "manual", "notes", "note", "speak", "stock", "take", "draw_many", "story",
                    "sound", "preview", "render", "check"),
          "all": tuple(TOOLS)}
GROUP_ENV = "REELSMITH_TOOLS"


def group_name(name: str | None = None, ws=None) -> str:
    """The tool group of a session: the host's argument, else REELSMITH_TOOLS, else the workspace's "tools", else
    all."""
    config = getattr(ws, "config", None)
    for value in (name, os.environ.get(GROUP_ENV), config.get("tools") if isinstance(config, dict) else None):
        if isinstance(value, str) and value.strip():
            key = value.strip().lower()
            if key not in GROUPS:
                raise ValueError(f"tool group {value!r}: one of {', '.join(GROUPS)}")
            return key
    return "all"


def unknown_arguments(fn, arguments) -> str:
    """What to tell a caller that names arguments `fn` does not take: dropped, they would pass for heeded."""
    takes = inspect.signature(fn).parameters
    unknown = [a for a in arguments if a not in takes and a not in CLIENT_ARGUMENTS]
    return (f"{fn.__name__} was not run: it has no argument {', '.join(unknown)}; it takes {', '.join(takes)}."
            if unknown else "")


def tools_for(group: str = "all") -> dict:
    """{name: function} of a group; a story session's manual is the story manual."""
    if group not in GROUPS:
        raise ValueError(f"tool group {group!r}: one of {', '.join(GROUPS)}")
    picked = {name: TOOLS[name] for name in GROUPS[group]}
    if group == "story":
        picked["manual"] = story_manual
    return picked

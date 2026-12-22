"""Preview stills with layout measurement, the delivered film (render, master, checks, layout, sidecar captions and
chapters), a quick draft film and a review sheet."""
from __future__ import annotations

import functools
import hashlib
import importlib
import json
import math
import os
import re
import shutil
import threading
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from . import media, sidecar
from .checks import LayoutCheck, check_film, check_project, load_and_validate
from .issues import Issue
from .profiles import Profile
from .timeexpr import TimeError, parse as parse_time, to_frame
from .workspace import PROJECT_FILE, find_workspace, profile_for, project_paths, project_root

ROOT = Path(__file__).resolve().parent.parent
RENDERER = Path(os.environ.get("REELSMITH_RENDERER") or ROOT / "renderer")
FILM_TIMEOUT_S = 40 * 60            # the encode may take this long at least ...
FRAME_TIMEOUT_S = 0.25              # ... and this much a frame (a long film)
STILLS_TIMEOUT_S = 15 * 60          # a call of stills, at least ...
STILL_TIMEOUT_S = 3.0               # ... and this much a still
MAX_PREVIEW_FRAMES = 24
KEEP_STILLS = 96                    # earlier previews' stills stay readable; the oldest go past this
SHEET_AREA = 360 * 640              # a tile's pixels: a third of 1080x1920, about a phone at arm's length
SHEET_WIDTH = 2600                  # columns are added while the sheet stays about this wide (at most 6)
WATCH_EVERY_S = 1.0                 # review watches the film a frame a second ...
WATCH_MAX_FRAMES = 150              # ... spread out on films longer than this many seconds
WATCH_SHEET_WIDTH = 1600            # a watch sheet's side stays readable when a model scales it to 1280-1568 px
STILL_DIFF = 0.255                  # mean grey-level change (0-255) under which a frame is "same" (-60 dB, as
                                    # the film check's freezedetect)
FREEZE_MIN_S = 2.0                  # the shortest frozen span the film check records (media.FREEZE_FILTER's d)
LOUD_GAIN_DB = 12.0                # mastering that raises the mix more than this is worth a note
LAYOUT_EVERY_S = 1.0
LOCK_WAIT_S = 60.0                  # how long a render, preview or draft waits for another of the same project
LAYOUT_GRID_MAX = 600               # grid stills of the layout pass; a longer film's grid is spaced out evenly
LAYOUT_BATCH = 200                  # stills per render.mjs call (it takes 600); each batch is pruned before the next
TEXT_TYPES = ("text", "component")  # clips that get a measured still of their own when no grid still lands on them
SWEEP_TILE_W = 120                  # a sweep sheet tile's width; its height follows the canvas
SWEEP_COLS, SWEEP_ROWS = 10, 6      # tiles per sweep sheet: a minute of film at one still a second
SAME_PICTURE_BITS = 15              # of 64 hash bits: one picture moving drifts up to ~11 a second, two differ by 18+
BLANK_STD = 4.0                     # a still this flat (a fade, a black) matches anything: never a return
MAX_RETURNS_LISTED = 4
DRAFT_SCALE = 0.5
# One bundle or render at a time (they share the CPU and webpack's cache). Reentrant: render holds it from resolve
# to film, so a preview in between waits instead of changing what is rendered.
_NODE_LOCK = threading.RLock()
# render.mjs failures a plain retry fixes (its own "transient" flag says so; this catches older renderers)
_TRANSIENT = re.compile(r"net::ERR_(?:CONNECTION_\w+|SOCKET_NOT_CONNECTED|EMPTY_RESPONSE|NETWORK_CHANGED|ADDRESS_\w+)"
                        r"|NetworkError|ECONNRESET|ECONNREFUSED|EPIPE|socket hang up|Target closed|Session closed"
                        r"|Compositor error: No frame found", re.I)
_CRASH = re.compile(r"component (?P<name>[A-Za-z0-9_]+) failed: (?P<msg>.+)", re.S)
_MISSING = re.compile(r'component "(?P<name>[A-Za-z0-9_]+)" (?P<msg>(?:not found|\(\w+\) has no default export).*)',
                      re.S)


class RenderError(RuntimeError):
    """A request the platform cannot carry out as given; the message says what to do."""


_PROJECT_LOCKS: dict[tuple, threading.RLock] = {}
_PROJECT_GUARD = threading.Lock()
_HELD = threading.local()


def _try_os_lock(fh) -> bool:
    try:
        if os.name == "nt":
            import msvcrt
            fh.seek(0)
            msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        return False
    return True


def _os_unlock(fh) -> None:
    if os.name == "nt":
        import msvcrt
        fh.seek(0)
        msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
    else:
        import fcntl
        fcntl.flock(fh, fcntl.LOCK_UN)


@contextmanager
def project_lock(build: Path):
    """One render, preview or draft of a project at a time: another, in this process or another one, waits up to
    LOCK_WAIT_S for its turn and is then refused. The OS drops the lock of a process that dies."""
    Path(build).mkdir(parents=True, exist_ok=True)
    st = os.stat(build)
    key = (st.st_dev, st.st_ino)                # the folder itself, however its path is spelled
    with _PROJECT_GUARD:
        lock = _PROJECT_LOCKS.setdefault(key, threading.RLock())
    until = time.monotonic() + LOCK_WAIT_S
    if not lock.acquire(timeout=LOCK_WAIT_S):
        raise RenderError(f"a render or preview of this project is running in this process and did not finish "
                          f"within {LOCK_WAIT_S:g} s: try again after it")
    try:
        held = _HELD.__dict__.setdefault("keys", set())
        if key in held:
            yield
            return
        with open(Path(build) / "render.lock", "a+b") as fh:
            while not _try_os_lock(fh):
                if time.monotonic() >= until:
                    raise RenderError(f"another render or preview of this project is running (another process) and "
                                      f"did not finish within {LOCK_WAIT_S:g} s: wait for it to finish, then try "
                                      "again")
                time.sleep(0.25)
            held.add(key)
            try:
                yield
            finally:
                held.discard(key)
                _os_unlock(fh)
    finally:
        lock.release()


def _one_at_a_time(fn):
    @functools.wraps(fn)
    def wrapper(project, *args, **kwargs):
        with project_lock(project_paths(project_root(project)).build):
            return fn(project, *args, **kwargs)
    return wrapper


def _mod(name: str):
    return importlib.import_module(f"{__package__}.{name}")


# ------------------------------------------------------------------ render.mjs
def _last_json(stdout: str) -> dict | None:
    for line in reversed((stdout or "").splitlines()):
        line = line.strip()
        if line.startswith("{"):
            try:
                data = json.loads(line)
            except ValueError:
                return None
            return data if isinstance(data, dict) else None
    return None


def node_env(project: Path) -> dict:
    """The environment for render.mjs: REELSMITH_LIBRARY = the workspace's components folder, when there is one, and
    REELSMITH_WORKSPACE = the workspace (its node_modules and library/made)."""
    env = dict(os.environ)
    env.pop("REELSMITH_LIBRARY", None)
    env.pop("REELSMITH_WORKSPACE", None)
    ws = find_workspace(project)
    if ws and ws.components_dir.is_dir():
        env["REELSMITH_LIBRARY"] = str(ws.components_dir)
        env["REELSMITH_WORKSPACE"] = str(ws.root)
    return env


def is_transient(res: dict) -> bool:
    """A failure a plain retry can fix (dev server, socket, network, compositor frame lookup), not the project's."""
    if res.get("ok"):
        return False
    if res.get("transient"):
        return True
    return bool(_TRANSIENT.search(f"{res.get('error') or ''}\n{res.get('log') or ''}"))


def _node_once(cmd: list, project: Path, mode: str, timeout: float, on_line=None) -> dict:
    rc, stdout, stderr, timed = media.run_tree(cmd, cwd=RENDERER, env=node_env(project), timeout=timeout,
                                               on_line=on_line)
    if timed:
        return {"ok": False, "stage": "timeout",
                "error": f"render.mjs {mode} ran over {timeout / 60:.0f} minutes and was stopped: the picture may be "
                         "too heavy (huge images, many blurred layers)"}
    res = _last_json(stdout)
    if res is None:
        packages = _mod("doctor").check_renderer(_mod("doctor").system())
        if not packages.ok:
            return {"ok": False, "stage": "setup", "error": f"{packages.detail}. Run: {packages.fix}"}
        return {"ok": False, "stage": "node", "error": f"render.mjs exited {rc} without a result:\n"
                                                       f"{media.tail(stdout + chr(10) + stderr, 25, 2500)}"}
    if not res.get("ok") and rc != 0 and stderr.strip():
        res.setdefault("log", media.tail(stderr, 15, 1500))
    return res


def run_node(mode: str, resolved: Path, project: Path, out: Path, frames: list[int] | None = None,
             timeout: float = STILLS_TIMEOUT_S, extra: list[str] | None = None, on_line=None) -> dict:
    """`node scripts/render.mjs <mode> <resolved> <project> <out> [frame...] [--option...]`; its last JSON line, or
    a failure shaped like one ({"ok": false, "stage", "error"}). A transient failure is retried once; if it fails
    again the result has stage "infra" and "transient": true. `on_line` hears its log lines as they come."""
    node = shutil.which("node")
    script = RENDERER / "scripts" / "render.mjs"
    if not node:
        return {"ok": False, "stage": "setup", "error": "node is not on PATH"}
    if not script.is_file():
        return {"ok": False, "stage": "setup", "error": f"{script} is missing"}
    cmd = [node, str(script), mode, str(Path(resolved).resolve()), str(Path(project).resolve()),
           str(Path(out).resolve()), *map(str, frames or []), *(extra or [])]
    with _NODE_LOCK:
        res = _node_once(cmd, project, mode, timeout, on_line)
        if is_transient(res):
            first = str(res.get("error") or "").strip().splitlines()[:1]
            res = _node_once(cmd, project, mode, timeout, on_line)
            res["retried"] = first or ["transient failure"]
    if is_transient(res):
        res.update(stage="infra", transient=True)
    return res


def film_timeout(frames: int) -> float:
    """How long an encode of `frames` frames may run before it counts as hung."""
    return max(FILM_TIMEOUT_S, FRAME_TIMEOUT_S * max(0, frames))


def failure_text(res: dict) -> str:
    """render.mjs's failure in a few lines."""
    error = str(res.get("error") or "").strip()
    if res.get("transient"):
        during = f" during {res['during']}" if res.get("during") else ""
        what = "\n".join(error.splitlines()[:2])[:600]
        return (f"the renderer had a transient problem{during} (its local server or browser, not your project); it "
                f"was retried once and failed again: {what}\nRun the same call again.")
    if res.get("stage") == "component":
        # render.mjs leads with "component X crashed at File.tsx:N: ..." and the source lines
        return f"{error}\n  (fix the component, typecheck, then preview that moment again)"
    rows = [f"render.mjs failed at {res.get('stage') or '?'}: {error}"]
    rows += [f"  browser: {e}" for e in _browser_errors(res)[:10]]
    if res.get("log"):
        rows.append(res["log"])
    return "\n".join(rows)


def _browser_errors(res: dict) -> list[str]:
    # "JSHandle@error" is the console's placeholder for an Error object: it says nothing
    return [e for e in res.get("browserErrors") or [] if str(e).strip() not in ("JSHandle@error", "")]


def component_crashes(res: dict) -> dict[str, str]:
    """{component name: what went wrong} from render.mjs's browser errors (stills draw a red box instead)."""
    out: dict[str, str] = {}
    for e in _browser_errors(res):
        m = _CRASH.search(str(e)) or _MISSING.search(str(e))
        if not m or m["name"] in out:
            continue
        lines = [ln.strip() for ln in m["msg"].strip().splitlines() if ln.strip()]
        where = [ln for ln in lines[1:] if ".tsx" in ln and "node_modules" not in ln][:2]
        out[m["name"]] = "\n    ".join(lines[:1] + where)
    return out


def crash_rows(crashes: dict[str, str]) -> list[str]:
    rows = [f"component {name} crashed: {msg}" for name, msg in crashes.items()]
    if rows:
        rows.append("  (its clips show a red error box: fix the component, typecheck, then preview that moment again)")
    return rows


def _crashed_clips(resolved: dict, crashes: dict) -> set[str]:
    return {c.get("id") for t in resolved.get("tracks") or [] for c in t.get("clips") or []
            if c.get("type") == "component" and (c.get("content") or {}).get("name") in crashes}


# ------------------------------------------------------------------ resolve and times
def _resolve(project: Path, inspect: bool, path: Path) -> dict:
    """resolve.resolve(project) with the inspect flag, written to `path` (a copy only this caller reads)."""
    resolved = _mod("resolve").resolve(project)
    resolved["inspect"] = inspect
    _write_json(path, resolved)
    return resolved


def ends_clip(value) -> bool:
    try:
        e = parse_time(value)
    except TimeError:
        return False
    return e.anchor == "clip" and e.at_end and not e.offset


def seconds_of(project: Path, value) -> float:
    """A Time in seconds (resolve.time_of); RenderError with the reason when it cannot be read."""
    try:
        return float(_mod("resolve").time_of(project, value))
    except (TimeError, ValueError) as exc:
        raise RenderError(f"cannot read the time {value!r}: {exc}") from exc


def frame_of(project: Path, value, fps: float, last: int) -> int:
    """The frame a Time shows (halves up, as the timeline rounds); "clip:X.end" is X's last frame."""
    f = to_frame(seconds_of(project, value), fps) - (1 if ends_clip(value) else 0)
    return min(last, max(0, f))


def _fresh_stills(folder: Path) -> None:
    """Ready for a new preview: this call's sheet and measurements only; earlier stills kept (the newest ones)."""
    folder.mkdir(parents=True, exist_ok=True)
    for name in ("inspect.json", "contact.png"):
        (folder / name).unlink(missing_ok=True)
    for old in folder.glob("sweep-*.jpg"):
        old.unlink(missing_ok=True)
    stills = sorted(folder.glob("still_*.png"), key=lambda p: p.stat().st_mtime, reverse=True)
    for old in stills[KEEP_STILLS:]:
        old.unlink(missing_ok=True)


def _clear(folder: Path) -> None:
    if folder.exists():
        shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True, exist_ok=True)


def _read_inspect(out_dir: Path) -> dict:
    data = json.loads((out_dir / "inspect.json").read_text(encoding="utf-8"))
    for fr in data.get("frames") or []:
        png = fr.get("png")
        if png and not Path(png).is_absolute():
            fr["png"] = str(out_dir / png)
    return data


def sheet_tile(profile: Profile) -> tuple[int, int]:
    """A contact-sheet tile in the canvas's aspect, of about SHEET_AREA pixels (even sides)."""
    k = (SHEET_AREA / (profile.width * profile.height)) ** 0.5
    return 2 * max(8, round(profile.width * k / 2)), 2 * max(8, round(profile.height * k / 2))


def _sheet(pngs: list, out: Path, profile: Profile, labels: list[str] | None = None,
           cols: int | None = None) -> str | None:
    pairs = [(p, lab) for p, lab in zip(pngs, labels or [""] * len(pngs)) if p and Path(p).is_file()]
    s = profile.safe
    tile = sheet_tile(profile)
    try:
        sheet = media.contact_sheet([p for p, _ in pairs], out, profile.outside_safe(), (profile.width, profile.height),
                                    tile, outline=(s.x, s.y, s.w, s.h), labels=[lab for _, lab in pairs],
                                    cols=cols or min(6, max(2, SHEET_WIDTH // tile[0])))
    except RuntimeError:                    # no ffmpeg: the stills still come back, without a sheet
        return None
    return str(sheet) if sheet else None


# ------------------------------------------------------------------ the layout pass
def layout_step(resolved: dict, every_s: float = LAYOUT_EVERY_S) -> int:
    """Frames between the layout pass's grid stills: every `every_s` seconds, spaced out past LAYOUT_GRID_MAX."""
    fps = float(resolved.get("fps") or 30)
    total = int(resolved.get("durationInFrames") or 0)
    return max(1, round(every_s * fps), math.ceil(total / LAYOUT_GRID_MAX))


def text_windows(resolved: dict) -> list[tuple[int, int]]:
    """[from, to) frames where each visible text clip, component and caption sits still (outside its enter, exit
    and transitions; its whole span when nothing is left)."""
    out = []
    for t in resolved.get("tracks") or []:
        if t.get("hidden"):
            continue
        if t.get("kind") == "captions":
            out += [(int(it.get("from") or 0), int(it.get("to") or 0)) for it in t.get("items") or []]
            continue
        for c in t.get("clips") or []:
            if c.get("type") not in TEXT_TYPES:
                continue
            a = int(c.get("from") or 0)
            b = a + int(c.get("dur") or 0)
            lo = a + max(int((c.get("enter") or {}).get("dur") or 0), int((c.get("transition") or {}).get("dur") or 0))
            hi = b - int((c.get("exit") or {}).get("dur") or 0)
            if c.get("transitionOut"):
                hi = min(hi, a + int(c["transitionOut"].get("at") or 0))
            out.append((lo, hi) if hi > lo else (a, b))
    return out


def layout_frames(resolved: dict, every_s: float = LAYOUT_EVERY_S) -> list[int]:
    """The frames render measures: a grid (every `every_s` seconds, spaced out evenly past LAYOUT_GRID_MAX stills)
    and the last frame, plus the middle of each text, component and caption that no grid still lands on."""
    total = int(resolved.get("durationInFrames") or 0)
    if total <= 0:
        return []
    step = layout_step(resolved, every_s)
    frames = set(range(0, total, step)) | {total - 1}
    for a, b in text_windows(resolved):
        a, b = max(0, a), min(total, b)
        if b > a and -(-a // step) * step >= b:
            frames.add((a + b - 1) // 2)
    return sorted(frames)


def _flagged(issues: list, fps: float) -> set[int]:
    """The frames issues point at ("clip @ 3.0s")."""
    return {to_frame(float(m.group(1)), fps) for i in issues for m in [re.search(r"@ ([\d.]+)s", i.where)] if m}


def _near(frame: int, flagged: set[int], fps: float) -> bool:
    return any(abs(frame - f) <= max(1, round(0.06 * fps)) for f in flagged)     # times are rounded to 0.1 s


def _prune(shots: list[dict], flagged: set[int], fps: float, keep: set[int]) -> list[dict]:
    """Delete the stills nobody needs (each is a full-size PNG); keep those asked for or near a problem."""
    kept = []
    for s in shots:
        if s["frame"] in keep or _near(s["frame"], flagged, fps):
            kept.append(s)
        else:
            Path(s["png"]).unlink(missing_ok=True)
    return kept


def _merge_res(into: dict, res: dict) -> None:
    for key in ("notes", "browserErrors"):
        into[key] += [x for x in res.get(key) or [] if x not in into[key]]
    into["browserErrors"] = into["browserErrors"][:40]
    parts = res["timings"] if isinstance(res.get("timings"), dict) else {"bundle": res.get("bundleMs")}
    for part, ms in parts.items():
        if isinstance(ms, (int, float)) and not isinstance(ms, bool):
            into["timings"][part] = into["timings"].get(part, 0) + ms
    if res.get("retried") and not into.get("retried"):
        into["retried"] = res["retried"]


_STILL_LINE = re.compile(r"^still (\d+)/\d+ ")
_FILM_LINE = re.compile(r"^render (\d+)% ")


def _quiet(stage: str, progress: float | None = None) -> None:
    """The progress listener when nobody listens."""


def _film_listener(progress):
    """render.mjs's "render N% (...)" lines as the film stage's progress."""
    def heard(line: str) -> None:
        m = _FILM_LINE.match(line)
        if m:
            progress("film", min(1.0, int(m.group(1)) / 100))
    return heard


def measure(json_path: Path, root: Path, out_dir: Path, frames: list[int], profile: Profile, resolved: dict,
            keep: set[int] | None = None, progress=None, look=None) -> dict:
    """Stills of `frames`, measured (section 12), LAYOUT_BATCH a render.mjs call. With `keep` (a sweep or render's
    layout pass) each batch's stills with no problem on them, other than the frames in `keep`, are deleted before
    the next batch, so disk and memory stay bounded however long the film; without it every still stays.
    {ok, layout, frames: [{frame, png}], measured, crashes, res (the calls' results merged)}; a failure is
    {ok: false, node: render.mjs's result}. `progress(fraction)` hears how far it is; `look(stills)` sees each
    batch's stills before any is deleted."""
    fps = float(resolved.get("fps") or profile.fps)
    total = max(1, len(frames))
    check = LayoutCheck(profile, resolved)
    crashes: dict[str, str] = {}
    merged: dict = {"ok": True, "notes": [], "browserErrors": [], "timings": {}}
    shots: list[dict] = []
    measured = 0
    for i in range(0, len(frames), LAYOUT_BATCH):
        batch = frames[i:i + LAYOUT_BATCH]

        def heard(line: str, done: int = i) -> None:
            m = _STILL_LINE.match(line)
            if m:
                progress(min(1.0, (done + int(m.group(1))) / total))
        res = run_node("inspect", json_path, root, out_dir, batch,
                       timeout=max(STILLS_TIMEOUT_S, STILL_TIMEOUT_S * len(batch)), on_line=heard if progress else None)
        if not res.get("ok"):
            return {"ok": False, "node": res}
        inspect = _read_inspect(out_dir)
        for name, why in component_crashes(res).items():
            crashes.setdefault(name, why)
        check.ignore |= _crashed_clips(resolved, crashes)
        check.add(inspect)
        _merge_res(merged, res)
        got = [{"frame": fr.get("frame") or 0, "png": fr["png"], "items": fr.get("items") or []}
               for fr in inspect.get("frames") or [] if fr.get("png")]
        measured += len(got)
        if look:
            look(got)
        shots = _prune(shots + got, check.first_frames(), fps, keep) if keep is not None else shots + got
    layout = check.issues()
    if keep is not None:
        shots = _prune(shots, _flagged(layout, fps), fps, keep)
    _write_json(out_dir / "inspect.json", {"frames": shots})          # the kept stills' measurements
    return {"ok": True, "layout": layout, "frames": [{"frame": s["frame"], "png": s["png"]} for s in shots],
            "measured": measured, "crashes": crashes, "res": merged}


# ------------------------------------------------------------------ the layout pass, kept
def _digest_files(h, folder: Path, base: Path) -> None:
    for f in sorted(p for p in folder.rglob("*") if p.is_file() and "node_modules" not in p.parts):
        h.update(f.relative_to(base).as_posix().encode("utf-8") + b"\0" + f.read_bytes() + b"\0")


def _srcs(value):
    if isinstance(value, dict):
        for k, v in value.items():
            if k == "src" and isinstance(v, str):
                yield v
            else:
                yield from _srcs(v)
    elif isinstance(value, list):
        for v in value:
            yield from _srcs(v)


def layout_key(root: Path, resolved: dict, frames: list[int], profile: Profile) -> str:
    """Everything the layout pass reads: the film as resolved, the frames, the profile, the package's code (the
    measuring, the profiles' units), the renderer's sources, the workspace's components and the size and time of
    every file the film shows."""
    h = hashlib.sha256(json.dumps({**resolved, "inspect": True}, sort_keys=True, ensure_ascii=False).encode("utf-8"))
    h.update(json.dumps(frames).encode() + repr(profile).encode("utf-8"))
    for f in sorted(Path(__file__).parent.glob("*.py")):
        h.update(f.name.encode("utf-8") + b"\0" + f.read_bytes())
    for name in ("src", "scripts"):
        _digest_files(h, RENDERER / name, RENDERER)
    for name in ("package.json", "package-lock.json", "remotion.config.ts", "tsconfig.json"):
        f = RENDERER / name
        h.update(f.read_bytes() if f.is_file() else b"-")
    env = node_env(root)
    library = env.get("REELSMITH_LIBRARY")
    if library:
        _digest_files(h, Path(library), Path(library))
    if env.get("REELSMITH_WORKSPACE"):
        ws_root = Path(env["REELSMITH_WORKSPACE"])
        _digest_files(h, ws_root / "library" / "made", ws_root)
        lock = ws_root / "package-lock.json"
        h.update(lock.read_bytes() if lock.is_file() else b"-")
    for src in sorted(set(_srcs(resolved))):
        try:
            st = (root / src).stat()
            h.update(f"{src}:{st.st_size}:{st.st_mtime_ns}".encode("utf-8"))
        except OSError:
            h.update(f"{src}:-".encode("utf-8"))
    return h.hexdigest()


def _png_digest(png) -> str:
    return hashlib.sha256(Path(png).read_bytes()).hexdigest()


def _keep_layout(paths, key: str, got: dict) -> None:
    """A clean layout pass (no crash) for the next render of the same film, with its stills' digests: a later
    preview reuses their names for other pictures."""
    if got["ok"] and not got["crashes"]:
        frames = [{**s, "sha256": _png_digest(s["png"])} for s in got["frames"]]
        _write_json(paths.build / "layout.json", {
            "key": key, "layout": [i.__dict__ for i in got["layout"]], "frames": frames,
            "measured": got["measured"], "res": got["res"]})


def _kept_layout(paths, key: str) -> dict | None:
    """The kept layout pass for `key`, with its flagged stills on disk as they were; None otherwise."""
    try:
        data = json.loads((paths.build / "layout.json").read_text(encoding="utf-8"))
        if data.get("key") != key or not all(_png_digest(s["png"]) == s.get("sha256") for s in data["frames"]):
            return None
    except (OSError, ValueError, KeyError, TypeError):
        return None
    frames = [{"frame": s["frame"], "png": s["png"]} for s in data["frames"]]
    return {"ok": True, "layout": [Issue(**i) for i in data["layout"]], "frames": frames,
            "measured": data["measured"], "crashes": {}, "res": data["res"]}


# ------------------------------------------------------------------ the sweep's sheet of every second
def picture_hash(im) -> int:
    """A 64-bit difference hash: brightness steps on a 9x8 grid survive a slow push, a caption, a grade."""
    from PIL import Image
    g = im.convert("L").resize((9, 8), Image.Resampling.BOX)
    px = g.tobytes()
    bits = 0
    for y in range(8):
        for x in range(8):
            bits = (bits << 1) | (px[y * 9 + x] < px[y * 9 + x + 1])
    return bits


def hash_distance(a: int, b: int) -> int:
    return bin(a ^ b).count("1")


def glance(frame: int, png, fps: float, width: int = SWEEP_TILE_W) -> dict | None:
    """One swept still, small: its tile, its hash and whether it is flat (kept after the full PNG is deleted)."""
    from PIL import Image, ImageStat
    try:
        with Image.open(png) as im:
            im = im.convert("RGB")
            gray = im.convert("L")
            tile = im.resize((width, max(1, round(im.height * width / im.width))), Image.Resampling.BILINEAR)
            return {"t": round(frame / fps, 2), "tile": tile, "hash": picture_hash(gray),
                    "blank": ImageStat.Stat(gray.resize((64, 64))).stddev[0] < BLANK_STD}
    except OSError:
        return None


def sweep_sheets(seen: list[dict], folder: Path) -> list[str]:
    """Every swept still on sheets of SWEEP_COLS x SWEEP_ROWS small tiles, each with its second printed."""
    from PIL import Image, ImageDraw, ImageFont
    if not seen:
        return []
    tw, th = seen[0]["tile"].size
    try:
        font = ImageFont.load_default(size=max(10, tw // 7))
    except TypeError:                       # an older Pillow: its one bitmap font
        font = ImageFont.load_default()
    out, per = [], SWEEP_COLS * SWEEP_ROWS
    for n, i in enumerate(range(0, len(seen), per), 1):
        page = seen[i:i + per]
        rows = -(-len(page) // SWEEP_COLS)
        sheet = Image.new("RGB", (SWEEP_COLS * (tw + 2), rows * (th + 2)), (24, 24, 24))
        draw = ImageDraw.Draw(sheet)
        for k, s in enumerate(page):
            x, y = (k % SWEEP_COLS) * (tw + 2), (k // SWEEP_COLS) * (th + 2)
            sheet.paste(s["tile"].resize((tw, th)), (x, y))
            label = f"{s['t']:g}s"
            box = draw.textbbox((x + 3, y + 3), label, font=font)
            draw.rectangle((box[0] - 2, box[1] - 1, box[2] + 2, box[3] + 1), fill=(0, 0, 0))
            draw.text((x + 3, y + 3), label, fill=(255, 230, 90), font=font)
        path = folder / f"sweep-{n}.jpg"
        sheet.save(path, quality=85)
        out.append(str(path))
    return out


def _span(run: list[dict]) -> str:
    a, b = run[0]["t"], run[-1]["t"]
    return f"{a:g} s" if a == b else f"{a:g}-{b:g} s"


def picture_runs(seen: list[dict]) -> list[list[dict]]:
    """Consecutive stills that show one picture (a slow push on one plate stays one run)."""
    runs: list[list[dict]] = []
    for s in seen:
        if runs and hash_distance(runs[-1][-1]["hash"], s["hash"]) < SAME_PICTURE_BITS:
            runs[-1].append(s)
        else:
            runs.append([s])
    return runs


def picture_repeats(seen: list[dict]) -> tuple[str, str]:
    """Two lines of information: the longest hold of one picture, and stretches where an earlier picture returns."""
    runs = picture_runs(seen)
    if not runs:
        return "", ""
    longest = max(runs, key=lambda r: (r[-1]["t"] - r[0]["t"], -r[0]["t"]))
    held = longest[-1]["t"] - longest[0]["t"]
    hold = (f"longest hold: one picture holds {_span(longest)} ({held:g} s)" if len(longest) > 1
            else "longest hold: no picture holds from one still to the next")
    back = []
    for k, run in enumerate(runs):
        mine = [s for s in run if not s["blank"]]
        for earlier in runs[:max(0, k - 1)]:
            if any(hash_distance(a["hash"], b["hash"]) < SAME_PICTURE_BITS
                   for a in mine for b in earlier if not b["blank"]):
                back.append(f"{_span(run)} looks like {_span(earlier)}")
                break
    more = f" (+{len(back) - MAX_RETURNS_LISTED} more)" if len(back) > MAX_RETURNS_LISTED else ""
    returns = (f"returns: {'; '.join(back[:MAX_RETURNS_LISTED])}{more}" if back
               else "returns: no earlier picture comes back")
    return hold, returns


# ------------------------------------------------------------------ preview
@_one_at_a_time
def preview(project: str | Path, times: list | None, sweep: bool = False, progress=_quiet) -> dict:
    """Stills at the given Times straight from the project, measured: {ok, frames, contact, layout, ...}. With
    `sweep`, also the layout pass render makes (layout_frames, not encoded): only flagged stills are kept.
    `progress(stage, fraction)` hears how far it is."""
    root = project_root(project)
    paths = project_paths(root)
    times = list(times or [])
    if not times and not sweep:
        raise RenderError("give at least one time (seconds or a Time like \"line:3\" or \"clip:c2+0.5\"), or sweep "
                          "to measure the whole film")
    if len(times) > MAX_PREVIEW_FRAMES:
        raise RenderError(f"at most {MAX_PREVIEW_FRAMES} times per preview; split the request")
    _, issues = load_and_validate(root)
    bad = [str(i) for i in issues if i.level == "error"]
    if bad:
        return {"ok": False, "stage": "check", "error": "the project does not validate; fix these first",
                "issues": bad}
    profile = profile_for(root)
    with _NODE_LOCK:
        json_path = paths.build / "resolved.preview.json"
        resolved = _resolve(root, True, json_path)
        fps = float(resolved.get("fps") or profile.fps)
        last = max(0, int(resolved.get("durationInFrames") or 1) - 1)
        asked = {frame_of(root, t, fps, last) for t in times}
        past = [t for t in times if to_frame(seconds_of(root, t), fps) > last + 1]      # "end" is the last frame
        frames = sorted(asked | (set(layout_frames(resolved)) if sweep else set()))
        _fresh_stills(paths.stills)
        stage = "sweep" if sweep else "stills"
        progress(stage, 0.0)
        seen: list[dict] = []

        def look(stills: list[dict]) -> None:
            seen.extend(g for s in stills for g in [glance(s["frame"], s["png"], fps)] if g)
        got = measure(json_path, root, paths.stills, frames, profile, resolved, keep=asked if sweep else None,
                      progress=lambda f: progress(stage, f), look=look if sweep else None)
        if sweep and got["ok"] and frames == layout_frames(resolved):
            _keep_layout(paths, layout_key(root, resolved, frames, profile), got)
    if not got["ok"]:
        res = got["node"]
        return {"ok": False, "stage": res.get("stage"), "error": failure_text(res),
                "transient": bool(res.get("transient")), "crashes": crash_rows(component_crashes(res))}
    res, crashes, layout = got["res"], got["crashes"], got["layout"]
    shots = [{"frame": s["frame"], "t": round(s["frame"] / fps, 2), "png": s["png"]} for s in got["frames"]]
    tiles = shots[:MAX_PREVIEW_FRAMES]
    out = {"ok": True, "fps": fps, "duration_s": round((resolved.get("durationInFrames") or 0) / fps, 2),
           "frames": shots, "layout": [str(i) for i in layout], "crashes": crash_rows(crashes),
           "contact": _sheet([s["png"] for s in tiles], paths.stills / "contact.png", profile,
                             [f"{s['t']:.2f}s" for s in tiles]),
           "browserErrors": [e for e in _browser_errors(res) if not (_CRASH.search(e) or _MISSING.search(e))],
           "notes": res.get("notes") or []}
    if res.get("retried"):
        out["notes"] = out["notes"] + [f"the renderer had a transient problem and was retried: {res['retried'][0]}"]
    out["notes"] = [f"{f'{t:g} s' if isinstance(t, (int, float)) else t} is past the film's end at "
                    f"{out['duration_s']:.2f} s: showing the last frame" for t in past] + out["notes"]
    if sweep:
        seen.sort(key=lambda g: g["t"])
        out["sweep"] = {"measured": got["measured"], "kept": len(shots),
                        "every_s": round(layout_step(resolved) / fps, 2),
                        "sheets": sweep_sheets(seen, paths.stills), "pictures": [r for r in picture_repeats(seen) if r]}
    return out


# ------------------------------------------------------------------ render
def _has_audio(path: Path) -> bool:
    return any(s.get("codec_type") == "audio" for s in media.probe(path).get("streams") or [])


def _write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")
    os.replace(tmp, path)


def _replace(src: Path, dst: Path, tries: int = 6) -> None:
    """os.replace that waits out a short lock on `dst` (Windows: a player or a scanner holding it)."""
    for n in range(tries):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if n == tries - 1:
                raise
            time.sleep(0.25 * (n + 1))


def _post_meta(root: Path, report: dict, profile: Profile) -> dict:
    data = json.loads((root / PROJECT_FILE).read_text(encoding="utf-8-sig"))
    meta = dict(data.get("meta") or {})
    meta.update(duration_s=(report.get("film_check") or {}).get("duration_s"), profile=profile.name,
                film="film.mp4", rendered_at=datetime.now(timezone.utc).isoformat(timespec="seconds"))
    side = report.get("sidecars") or {}
    if side.get("captions"):
        meta["captions"] = [{"track": c["track"], "language": c["language"], "srt": f"captions/{c['track']}.srt",
                             "vtt": f"captions/{c['track']}.vtt"} for c in side["captions"]]
    if side.get("chapters"):
        meta["chapters"] = side["chapters"]
        meta["chapters_file"] = "chapters.txt"
    if side.get("covers"):
        meta["covers"] = [f"{c['name']}.png" for c in side["covers"]]
    return meta


def cut_digest(data: dict) -> str:
    """The project minus its post meta (title, sources...), which never reaches the film's pixels or sound."""
    body = {k: v for k, v in data.items() if k != "meta"}
    return hashlib.sha256(json.dumps(body, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


def film_inputs(root: Path) -> dict:
    """{cut, components}: recorded with a render so delivery can tell a meta edit or an unused component's edit
    from a change to the film. {} when project.json cannot be read."""
    try:
        data = json.loads((Path(root) / PROJECT_FILE).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    used = sorted({str(c.get("name")) for t in data.get("tracks") or [] if isinstance(t, dict)
                   for c in t.get("clips") or [] if isinstance(c, dict) and c.get("type") == "component"})
    return {"cut": cut_digest(data), "components": used}


def hdr_sources(root: Path) -> list[str]:
    """Warnings for the HDR (PQ, HLG, Dolby Vision) videos the film shows: the renderer does not tone-map them."""
    data = json.loads((Path(root) / PROJECT_FILE).read_text(encoding="utf-8-sig"))
    footage = _mod("providers.footage")
    assets = data.get("assets") or {}
    used = sorted({c["asset"] for t in data.get("tracks") or [] if not t.get("hidden")
                   for c in t.get("clips") or [] if c.get("type") == "video"})
    rows = []
    for aid in used:
        hdr = footage.hdr_of_file(Path(root) / assets[aid]["path"])
        if hdr:
            rows.append(f"[warning] assets.{aid}: HDR video ({hdr}): {footage.HDR_NOTE}")
    return rows


def _sidecars(root: Path, paths, resolved: dict, chapters: list, duration: float, profile: Profile) -> dict:
    """out/captions/*, out/chapters.txt and the profile's covers for the film just delivered (stale ones removed),
    and a note while handover.md still has TODO lines."""
    out: dict = {"notes": [], "captions": sidecar.write_captions(root, resolved, paths.out / "captions")}
    try:
        out["covers"] = sidecar.write_covers(paths.film, profile, paths.out)
    except RuntimeError as exc:
        out["notes"].append(f"the cover could not be cut ({exc}): render again")
    todo = sidecar.handover_todo(root)
    if todo:
        out["notes"].append(f"{root / sidecar.HANDOVER_FILE} still has {todo} {sidecar.TODO} line(s): fill them "
                            "before handing over (the playbook's \"Hand over\" says what goes there)")
    txt = paths.out / "chapters.txt"
    txt.unlink(missing_ok=True)
    if chapters:
        text, why = sidecar.youtube(chapters, duration)
        txt.write_text(text, encoding="utf-8", newline="\n")
        out["chapters"] = [{"t": round(t, 3), "title": title} for t, title in chapters]
        if why:
            out["notes"].append(f"chapters.txt: YouTube shows chapters only when the first starts at 0:00, there are "
                                f"at least 3 and each lasts 10 s or more ({'; '.join(why)})")
    return out


@_one_at_a_time
def render(project: str | Path, progress=_quiet) -> dict:
    """The film into <project>/out/film.mp4, mastered and checked, with its captions as out/captions/<track>.srt and
    .vtt, its chapters as out/chapters.txt (and in the mp4) and the profile's covers as out/<name>.png. Every
    attempt's report goes to build/report.json (the latest attempt, delivered or not); a delivered one also to
    out/report.json. On any failure the previous film stays. Returns the report: {ok, stage, film, issues, layout,
    film_check, timings, ...}. `progress(stage, fraction or None)` hears each stage (check, layout, film, master,
    film check) as it starts and moves."""
    started = time.time()
    root = project_root(project)
    paths = project_paths(root)
    timings: dict = {}
    report: dict = {"ok": False, "stage": "check", "project": str(root), "film": None,
                    "kept_previous": paths.film.is_file(), "timings": timings}
    clock = [started]

    def lap(stage: str, res: dict | None = None) -> None:
        now = time.time()
        timings[stage] = round(now - clock[0], 1)
        clock[0] = now
        node = (res or {}).get("timings") if isinstance((res or {}).get("timings"), dict) else \
            {"bundle": (res or {}).get("bundleMs")}
        for part, ms in node.items():          # render.mjs's own split (bundle, browser, frames)
            if isinstance(ms, (int, float)) and not isinstance(ms, bool):
                timings[f"{stage}_{part}"] = round(ms / 1000, 1)

    def finish(stage: str, error: str | None = None) -> dict:
        report.update(stage=stage, render_s=round(time.time() - started, 1))
        if error:
            report["error"] = error
        else:
            report.update(ok=True, film=str(paths.film), kept_previous=False)
            _write_json(paths.report, report)
        _write_json(paths.build / "report.json", report)
        return report

    def node_failed(stage: str, res: dict) -> dict:
        if res.get("transient"):
            report["transient"] = True
            return finish("infra", failure_text(res))
        if res.get("stage") == "component":
            report["crashes"] = [failure_text(res)]
            return finish("component", "a component crashed (listed in crashes): fix it and render again")
        return finish(stage, failure_text(res))

    with _NODE_LOCK:
        progress("check")
        issues = check_project(root)
        report["issues"] = [str(i) for i in issues]
        report["inputs"] = film_inputs(root)
        lap("check")
        if any(i.level == "error" for i in issues):
            return finish("check", "the project has errors (listed in issues): fix them and render again")
        report["issues"] += hdr_sources(root)
        profile = profile_for(root)
        report["profile"] = profile.name
        # this render's own copies: a preview or check rewriting build/resolved.json cannot change them
        resolved = _resolve(root, False, paths.build / "resolved.film.json")
        inspect_json = paths.build / "resolved.inspect.json"
        _write_json(inspect_json, {**resolved, "inspect": True})
        fps = float(resolved.get("fps") or profile.fps)
        frames = int(resolved.get("durationInFrames") or 0)

        # layout first: a few stills cost far less than the film and are the usual failure
        grid = layout_frames(resolved)
        key = layout_key(root, resolved, grid, profile)
        got = _kept_layout(paths, key)
        progress("layout", None if got else 0.0)
        if got is None:
            _clear(paths.inspect)
            got = measure(inspect_json, root, paths.inspect, grid, profile, resolved, keep=set(),
                          progress=lambda f: progress("layout", f))
            if not got["ok"]:
                return node_failed("layout", got["node"])
            _keep_layout(paths, key, got)
        else:
            report["layout_reused"] = True
        crashes, layout = got["crashes"], got["layout"]
        report["layout"] = [str(i) for i in layout]
        report["layout_frames"] = [s["png"] for s in got["frames"]]
        report["layout_measured"] = got["measured"]
        lap("layout", None if report.get("layout_reused") else got["res"])
        if crashes:
            report["crashes"] = crash_rows(crashes)
            return finish("component", "a component crashed while the layout was measured (listed in crashes): "
                                       "fix it and render again")
        if any(i.level == "error" for i in layout):
            return finish("layout", "words sit where the viewer cannot read them (listed in layout): fix and render "
                                    "again")

        raw, mastered = paths.build / "film.raw.mp4", paths.build / "film.mastered.mp4"
        raw.unlink(missing_ok=True)
        progress("film", 0.0)
        res = run_node("film", paths.build / "resolved.film.json", root, raw, timeout=film_timeout(frames),
                       on_line=_film_listener(progress))
        if not res.get("ok"):
            return node_failed("film", res)
        if not raw.is_file():
            return finish("film", "render.mjs reported ok but wrote no film")
        lap("film", res)

    length = frames / fps if fps else 0.0
    progress("master")
    try:
        sound = _has_audio(raw)
        if not sound and profile.require_audio:
            return finish("master", f"the film has no sound and {profile.name} wants it: add narration (speak) or "
                                    "an audio clip")
        if sound:
            gain = media.master(raw, mastered, profile.lufs, profile.peak_db, timeout=media.scaled_timeout(length))
            report["master_gain_db"] = gain
            if gain > LOUD_GAIN_DB:
                report.setdefault("notes", []).append(
                    f"mastering raised the sound by {gain:g} dB (to {profile.lufs:g} LUFS): the mix as edited is that "
                    "quiet, so a draft (not mastered) sounds far quieter than the film, and all of it comes up, a "
                    "quiet bed and room noise too; without a voice, a bed's volume sets its balance against the "
                    "other sound, not its level")
        else:
            _replace(raw, mastered)             # a silent film: no loudness to master
            report["master"] = "silent film: not mastered"
    except media.SilentAudio as exc:
        if profile.require_audio:
            return finish("master", str(exc))
        _replace(raw, mastered)
        report["master"] = "silent audio: not mastered"
    except RuntimeError as exc:
        return finish("master", str(exc))
    finally:
        raw.unlink(missing_ok=True)
    clean = None
    try:
        if profile.grain > 0:
            clean = paths.build / "film.clean.mp4"     # the stills check reads this: grain would hide a frozen picture
            _replace(mastered, clean)
            try:
                media.add_grain(clean, mastered, profile.grain, timeout=media.scaled_timeout(length, per_s=4.0),
                                max_mb=profile.max_mb)
                grained_mb, clean_mb = (round(p.stat().st_size / 1e6, 1) for p in (mastered, clean))
                if profile.max_mb is not None and grained_mb > profile.max_mb >= clean_mb:
                    raise RuntimeError(f"with it the film is {grained_mb:g} MB, over the {profile.max_mb:g} MB "
                                       "upload limit")
                report["grain"] = profile.grain
            except RuntimeError as exc:
                _replace(clean, mastered)
                clean = None
                report.setdefault("notes", []).append(f"the grain could not be added ({exc}): the film goes "
                                                      "without it")
        chapters = sidecar.chapters(root, fps)
        if chapters:
            try:
                media.add_chapters(mastered, sidecar.ffmetadata(chapters, length),
                                   timeout=media.scaled_timeout(length))
            except RuntimeError as exc:
                report.setdefault("notes", []).append(f"the chapters could not be put in the mp4 ({exc}); "
                                                      "chapters.txt still has them")
        lap("master")
        progress("film check")
        report["film_check"] = check_film(mastered, profile, resolved, motion_from=clean)
    finally:
        if clean is not None:
            clean.unlink(missing_ok=True)
    lap("film_check")
    if not report["film_check"]["ok"]:
        rejected = paths.build / "film.rejected.mp4"
        _replace(mastered, rejected)                # kept to look at, never delivered
        report["rejected_film"] = str(rejected)
        return finish("film_check", f"the film fails delivery: {report['film_check']['why']}")
    paths.out.mkdir(parents=True, exist_ok=True)
    try:
        _replace(mastered, paths.film)
    except PermissionError:
        report["finished_film"] = str(mastered)
        return finish("deliver", f"{paths.film} is held open by another program (a video player?): close it and "
                                 f"render again (the finished film waits at {mastered})")
    report["film_check"]["path"] = str(paths.film)
    side = _sidecars(root, paths, resolved, chapters, length, profile)
    report["sidecars"] = {k: v for k, v in side.items() if k != "notes"}
    report["notes"] = report.get("notes", []) + side["notes"]
    _write_json(paths.meta, _post_meta(root, report, profile))
    return finish("done")


# ------------------------------------------------------------------ captions without a render
def export_captions(project: str | Path, track: str | None = None) -> dict:
    """out/captions/<track>.srt and .vtt from the project as it stands, without rendering: {ok, files} or
    {ok: false, error}."""
    root = project_root(project)
    paths = project_paths(root)
    _, issues = load_and_validate(root)
    bad = [str(i) for i in issues if i.level == "error"]
    if bad:
        return {"ok": False, "error": "the project does not validate; fix these first", "issues": bad}
    with _NODE_LOCK:
        resolved = _resolve(root, False, paths.build / "resolved.captions.json")
    known = [t.get("id") for t in resolved.get("tracks") or [] if t.get("kind") == "captions"]
    if not known:
        return {"ok": False, "error": "the project has no captions track: add one (add_track kind captions)"}
    if track and track not in known:
        return {"ok": False, "error": f"no captions track {track!r}; captions tracks: {', '.join(known)}"}
    folder, note = paths.out / "captions", ""
    if paths.film.is_file() and _delivered_cut(paths) not in (None, film_inputs(root).get("cut")):
        folder = paths.build / "captions"
        note = (f"the cut has changed since {paths.film} was rendered, so these match the project, not that film: "
                f"written to {folder}; out/captions keeps the files that match the film (render to deliver both)")
    out = {"ok": True, "files": sidecar.write_captions(root, resolved, folder, only=track or None)}
    return {**out, "note": note} if note else out


def _delivered_cut(paths) -> str | None:
    """The cut out/film.mp4 was rendered from (out/report.json); None when unknown."""
    try:
        return (json.loads(paths.report.read_text(encoding="utf-8")).get("inputs") or {}).get("cut")
    except (OSError, ValueError, AttributeError):
        return None


# ------------------------------------------------------------------ draft
@_one_at_a_time
def draft(project: str | Path, start=None, end=None, scale=DRAFT_SCALE, progress=_quiet) -> dict:
    """A quick look at the film, or at the part from `start` to `end` (Times): build/draft.mp4 at `scale` of the
    canvas (0.1-1), fast-encoded and not mastered, with no layout pass and no delivery checks. out/ and the reports
    are untouched. {ok, film, from_s, to_s, width, height, render_s} or {ok: false, stage, error}."""
    started = time.time()
    root = project_root(project)
    paths = project_paths(root)
    try:
        scale = float(scale if scale not in (None, "") else DRAFT_SCALE)
    except (TypeError, ValueError):
        raise RenderError(f"scale must be a number from 0.1 to 1, got {scale!r}") from None
    if not 0.1 <= scale <= 1:
        raise RenderError(f"scale must be 0.1-1 (0.5 is half the canvas's width and height), got {scale:g}")
    _, issues = load_and_validate(root)
    bad = [str(i) for i in issues if i.level == "error"]
    if bad:
        return {"ok": False, "stage": "check", "error": "the project does not validate; fix these first",
                "issues": bad}
    profile = profile_for(root)
    raw, dst = paths.build / "draft.raw.mp4", paths.build / "draft.mp4"
    with _NODE_LOCK:
        json_path = paths.build / "resolved.draft.json"
        resolved = _resolve(root, False, json_path)
        fps = float(resolved.get("fps") or profile.fps)
        last = max(0, int(resolved.get("durationInFrames") or 1) - 1)
        a = frame_of(root, start, fps, last) if start not in (None, "") else 0
        b = frame_of(root, end, fps, last) if end not in (None, "") else last
        if b <= a:
            raise RenderError(f"end ({b / fps:.2f} s) must come after start ({a / fps:.2f} s)")
        raw.unlink(missing_ok=True)
        extra = ["--draft", f"--scale={scale:g}"] + ([f"--range={a}-{b}"] if (a, b) != (0, last) else [])
        progress("film", 0.0)
        res = run_node("film", json_path, root, raw, timeout=film_timeout(b - a + 1), extra=extra,
                       on_line=_film_listener(progress))
    if not res.get("ok"):
        return {"ok": False, "stage": res.get("stage"), "error": failure_text(res),
                "transient": bool(res.get("transient"))}
    if not raw.is_file():
        return {"ok": False, "stage": "film", "error": "render.mjs reported ok but wrote no film"}
    try:
        _replace(raw, dst)
    except PermissionError:
        return {"ok": False, "stage": "deliver", "error": f"{dst} is held open by another program (a video player?): "
                                                          f"close it and try again (the new draft is at {raw})"}
    video = next(s for s in media.probe(dst)["streams"] if s.get("codec_type") == "video")
    width, height = int(video["width"]), int(video["height"])
    return {"ok": True, "film": str(dst), "from_s": round(a / fps, 3), "to_s": round((b + 1) / fps, 3),
            "width": width, "height": height, "scale": scale, "render_s": round(time.time() - started, 1)}


# ------------------------------------------------------------------ review
def review(project: str | Path, n: int = 0, every: float = WATCH_EVERY_S) -> dict:
    """The delivered film as a viewer meets it: a frame every `every` seconds from 0 (spread out past
    WATCH_MAX_FRAMES), on phone-size sheets in order with the platform's UI bands darkened, each frame with the
    voice line heard then (without narration, the caption on screen then) and whether the picture changed since the
    frame before. n > 0: n evenly spaced frames on one contact sheet instead (a quick look)."""
    root = project_root(project)
    paths = project_paths(root)
    if not paths.film.is_file():
        raise RenderError("no out/film.mp4 yet: render first")
    length = media.duration(paths.film) or 0.0
    if length <= 0:
        raise RenderError(f"{paths.film} has no readable duration: render again")
    if int(n or 0) > 0:
        profile = profile_for(root)
        _clear(paths.review)
        n = max(2, min(MAX_PREVIEW_FRAMES, int(n)))
        times = [round(length * (i + 0.5) / n, 2) for i in range(n)]
        made = {f.name: f for f in media.frames_at(paths.film, times, paths.review)}
        shots = [{"t": t, "png": str(made[name])} for t in times if (name := f"frame_{t:07.2f}s.png") in made]
        return {"ok": bool(shots), "film": str(paths.film), "duration_s": round(length, 2), "frames": shots,
                "contact": _sheet([s["png"] for s in shots], paths.review / "contact.png", profile,
                                  [f"{s['t']:.2f}s" for s in shots])}
    return watch(root, every=every)


def watch(project: str | Path, film: str | Path | None = None, every: float = WATCH_EVERY_S,
          offset: float = 0.0) -> dict:
    """review's sheets of `film` (default the delivered out/film.mp4, whose film check knows its frozen spans), into
    build/review as review writes them; `offset` is the film second the file starts at (a draft of a part)."""
    root = project_root(project)
    paths = project_paths(root)
    delivered = film is None
    film = paths.film if delivered else Path(film)
    if not film.is_file():
        raise RenderError(f"no {film.name} yet: render first")
    length = media.duration(film) or 0.0
    if length <= 0:
        raise RenderError(f"{film} has no readable duration: render again")
    profile = profile_for(root)
    offset = float(offset or 0.0)
    _clear(paths.review)
    every = max(float(every or WATCH_EVERY_S), length / WATCH_MAX_FRAMES, 0.2)
    shots = [{"t": round(t + offset, 2), "png": str(p)} for t, p in media.frames_every(film, every, paths.review)
             if t < length]
    lines = _voice_lines(root)
    shown = [] if lines else _caption_cues(root)
    still = _unchanged([s["png"] for s in shots])
    spans = _still_spans(paths) if delivered else None
    if spans is not None:       # the film check's frozen spans, and the pictures for runs too short for it to report
        short = _short_runs([s["t"] for s in shots], still)
        still = [i > 0 and _within(spans, shots[i - 1]["t"], s["t"]) or short[i] for i, s in enumerate(shots)]
    for s, same in zip(shots, still):
        ln = next((x for x in lines if x.t0 <= s["t"] < x.t1), None)
        s.update(line=ln.i if ln else None, said=ln.text if ln else "", same=same)
        if shown:
            s["shown"] = next((text for a, b, text in shown if a <= s["t"] < b), "")
    per, cols = _watch_grid(profile)
    sheets = []
    for k in range(0, len(shots), per):
        part = shots[k:k + per]
        sheet = _sheet([s["png"] for s in part], paths.review / f"sheet_{k // per + 1:02d}.png", profile,
                       [f"{s['t']:.1f}s" for s in part], cols=cols)
        if sheet:
            sheets.append({"from_s": part[0]["t"], "to_s": part[-1]["t"], "png": sheet})
    return {"ok": bool(shots) and len(sheets) == -(-len(shots) // per), "film": str(film),
            "duration_s": round(length, 2), "every_s": every, "frames": shots, "sheets": sheets,
            "voice": bool(lines), "captions": bool(shown), "offset_s": offset}


def _voice_lines(root: Path) -> list:
    voice, _ = _mod("document").load_voice(root, _mod("document").load(root).voice)
    return list(voice.lines) if voice else []


def _caption_cues(root: Path) -> list:
    """(start, end, text) of the shown captions tracks: what a viewer reads in a film without narration."""
    resolved = _mod("resolve").resolve(root)
    fps, frames = float(resolved.get("fps") or 30), int(resolved.get("durationInFrames") or 0)
    return sorted(c for t in resolved.get("tracks") or [] if t.get("kind") == "captions" and not t.get("hidden")
                  for c in sidecar.cues(t, fps, frames))


def _still_spans(paths) -> list | None:
    """The film check's frozen stretches of the delivered film (out/report.json); None when it has none recorded."""
    try:
        fc = json.loads(paths.report.read_text(encoding="utf-8")).get("film_check") or {}
    except (OSError, ValueError, AttributeError):
        return None
    return fc.get("still_spans") if isinstance(fc.get("still_spans"), list) else None


def _within(spans: list, a: float, b: float) -> bool:
    return any(x - 0.02 <= a and b <= y + 0.02 for x, y in spans)


def _short_runs(times: list[float], same: list[bool]) -> list[bool]:
    """`same` kept only in runs of unchanged pictures shorter than the film check's freezedetect reports."""
    out = [False] * len(same)
    i = 1
    while i < len(same):
        j = i
        while same[i] and j + 1 < len(same) and same[j + 1]:
            j += 1
        if same[i] and times[j] - times[i - 1] < FREEZE_MIN_S:
            out[i:j + 1] = [True] * (j - i + 1)
        i = j + 1
    return out


def _unchanged(pngs: list[str]) -> list[bool]:
    """Per frame: the picture is the same as the frame before (a still stretch shows as a run of these), by the
    film check's measure (freezedetect's -60 dB) at full size."""
    from PIL import Image, ImageChops, ImageStat
    same, prev = [], None
    for p in pngs:
        with Image.open(p) as im:
            cur = im.convert("L")
        same.append(prev is not None and ImageStat.Stat(ImageChops.difference(cur, prev)).mean[0] < STILL_DIFF)
        prev = cur
    return same


def _watch_grid(profile: Profile) -> tuple[int, int]:
    """Frames per watch sheet and columns: 2-4 columns and 2-4 rows of tiles, about WATCH_SHEET_WIDTH a side."""
    tw, th = sheet_tile(profile)
    cols = max(2, min(4, WATCH_SHEET_WIDTH // tw))
    return cols * max(2, min(4, WATCH_SHEET_WIDTH // th)), cols

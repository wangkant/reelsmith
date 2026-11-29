"""reelsmith run: a headless agent session that makes one film in one project with the reelsmith tools.

reelsmith's own agent loop (agent/) over any OpenAI-compatible Chat Completions API: OpenRouter, DeepSeek, OpenAI or
a custom/local server (agent/providers.py). The session gets the reelsmith tools, file tools fenced by guard.py and
web search; no shell. Its state lives in <project>/build/run_state.json, so an interrupted run resumes its own
session; out/run_report.json says how it ended.
"""
from __future__ import annotations

import argparse
import asyncio
import dataclasses
import json
import os
import re
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

from . import guard
from .agent import providers
from .workspace import PROJECT_FILE, WorkspaceError, find_workspace, project_root

ROOT = Path(__file__).resolve().parent.parent
MANUAL = ROOT / "docs" / "manual.md"
RENDERER_SRC = ROOT / "renderer" / "src"
STATE_FILE = Path("build") / "run_state.json"
REPORT_FILE = Path("out") / "run_report.json"
MESSAGES_FILE = Path("build") / "agent_messages.json"
ENGINES = ("api",)
# the model defaults to the provider's own; a full render may take 55 min in one call
DEFAULTS = {"engine": "api", "provider": providers.DEFAULT, "reasoning": None, "budget_usd": 5.0, "max_minutes": 120,
            "stall_minutes": 60, "max_turns": None, "fixups": 2, "context_tokens": 200_000, "max_image_edge": 1440}


def now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def read_json(path: Path, default=None):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return default


def write_json(path: Path, data) -> None:
    write_text(path, json.dumps(data, ensure_ascii=False, indent=1, default=str))


def write_text(path: Path, text: str) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def sanitized(path) -> str:
    """How Claude Code names a cwd's folder under ~/.claude/projects."""
    return re.sub(r"[^A-Za-z0-9]", "-", str(path))


# ------------------------------------------------------------------ settings
@dataclasses.dataclass
class Settings:
    model: str
    budget_usd: float
    max_minutes: float
    stall_minutes: float
    max_turns: int | None
    fixups: int
    proxy: str | None = None
    engine: str = "api"
    provider: str | None = None                 # the provider's name, and `api` the resolved Provider
    api: providers.Provider | None = None
    reasoning: str | None = None
    web: dict | None = None
    context_tokens: int = 200_000
    max_image_edge: int = 1440
    images: bool | None = None                  # None: the provider's table says whether the model takes images


def _engine(name) -> str:
    key = str(name or "").strip().lower()
    if key not in ENGINES:
        raise WorkspaceError(f'unknown runner engine "{name}": the runner has its own loop only (engine "api"); '
                             "agents such as Claude Code use the reelsmith tools through MCP instead")
    return key


def settings_for(ws, model=None, budget_usd=None, max_minutes=None, max_turns=None, provider=None) -> Settings:
    """CLI flags over workspace.json "runner" over the defaults. The workspace's model goes with the workspace's
    provider: a flag that switches away from it starts from the new one's default model."""
    cfg = dict(DEFAULTS)
    own = (ws.config.get("runner") if ws is not None else None) or {}
    if not isinstance(own, dict):
        raise WorkspaceError('workspace.json "runner" must be an object')
    cfg.update({k: v for k, v in own.items() if v is not None})
    for key, value in (("budget_usd", budget_usd), ("max_minutes", max_minutes), ("max_turns", max_turns)):
        if value is not None:
            cfg[key] = value
    if own.get("engine"):
        _engine(own["engine"])
    own_provider = str(own.get("provider") or DEFAULTS["provider"]).strip().lower()
    api = providers.get(provider or own_provider, own)
    if not model:
        model = own.get("model") if api.name == own_provider and own.get("model") else api.default_model
    if not model:
        raise WorkspaceError(f"the {api.name} provider has no default model: pass --model or set "
                             "workspace.json runner.model")
    reasoning = cfg.get("reasoning") or None
    if reasoning is not None and str(reasoning).lower() not in providers.REASONING:
        raise WorkspaceError(f'runner.reasoning must be {", ".join(providers.REASONING)} or null, not "{reasoning}"')
    web = cfg.get("web")
    if web is not None and not isinstance(web, dict):
        raise WorkspaceError("workspace.json runner.web must be an object")
    images = cfg.get("images")
    if images is not None and not isinstance(images, bool):
        raise WorkspaceError("workspace.json runner.images must be true, false or null")
    try:
        s = Settings(model=str(model), budget_usd=float(cfg["budget_usd"]), max_minutes=float(cfg["max_minutes"]),
                     stall_minutes=float(cfg["stall_minutes"]),
                     max_turns=int(cfg["max_turns"]) if cfg.get("max_turns") else None, fixups=int(cfg["fixups"]),
                     proxy=cfg.get("proxy") or os.environ.get("REELSMITH_PROXY") or None, provider=api.name, api=api,
                     reasoning=str(reasoning).lower() if reasoning else None, web=web,
                     context_tokens=int(cfg["context_tokens"]), max_image_edge=int(cfg["max_image_edge"]),
                     images=images)
    except (TypeError, ValueError) as exc:
        raise WorkspaceError(f"workspace.json runner has a value of the wrong type: {exc}") from None
    if s.budget_usd <= 0 or s.max_minutes <= 0 or s.stall_minutes <= 0:
        raise WorkspaceError("budget_usd, max_minutes and stall_minutes must be > 0")
    if s.context_tokens < 8000 or s.max_image_edge < 64:
        raise WorkspaceError("context_tokens must be at least 8000 and max_image_edge at least 64")
    return s


def key_for(ws, name: str) -> str:
    """A key from the workspace .env, else the environment; "" when neither has it."""
    value = ws.keys.get(name) if ws is not None else None
    return value or os.environ.get(name) or ""


# ------------------------------------------------------------------ prompts
def story_group(ws) -> bool:
    """Whether the session is served the story tool group, whose tools and manual differ."""
    from .tools import group_name
    try:
        return group_name(None, ws) == "story"
    except ValueError:
        return False


STORY_MANUAL = ROOT / "docs" / "story.md"


def system_append(project: Path, ws) -> str:
    notes = ws.notes_path if ws is not None else None
    if story_group(ws):
        return "\n".join([
            "You are making a drawn story film in this project with the reelsmith story tools: you write the film as "
            'story.json with the story tool, which checks it and says what to write instead. Nobody is online: within '
            "what the brief asks, every choice is yours; write your reasons in a note.",
            f"Read the manual first: the manual tool ({STORY_MANUAL}, the steps in order), then the notes"
            + (f" ({notes})" if notes else "") + " for what worked before.",
            f"Project: {project}. Pass it as `project` to every reelsmith tool.",
            "Look at what you make: every tool result shows its pictures; preview and read the stills before you "
            "render, and look at the cuts render shows you.",
        ])
    rows = [
        "You are making a film in this project with the reelsmith tools (describe shows its canvas and locale). "
        "Nobody is online: within what the brief asks, every choice is yours (the cut, the words, the pictures, the "
        "sound); write your reasons in script.md.",
        f"Read the manual first: the manual tool with this project ({MANUAL} followed by its platform's "
        "playbook), then the notes"
        + (f" ({notes})" if notes else "") + " for what worked before.",
        f"Project: {project}. Pass it as `project` to every reelsmith tool.",
        "Look at what you make: preview and read the stills before you render, review the film after.",
    ]
    return "\n".join(rows)


def api_system(project: Path, ws) -> str:
    """The session's whole system prompt: there is no host preset under it."""
    return "\n".join([
        system_append(project, ws),
        "Work only through your tools; there is no shell. A reply without a tool call ends the session, so keep "
        "calling tools until out/film.mp4 is rendered and passes, then answer with a short summary.",
        f"Today is {datetime.now():%Y-%m-%d}.",
    ])


def first_prompt(project: Path, brief: str, story: bool = False) -> str:
    if story:
        return (f"{brief.strip()}\n\nProject: {project}\n"
                "The project is yours: do what the brief asks, following the story manual step by step. Write and "
                'speak the narration (speak), write the film as story.json (story(p, "write")) and fix every problem '
                'it reports, draw what story(p, "plan") lists, then preview, check and render. Finish when '
                "out/film.mp4 passes the render checks and you would publish it, then note what you learned.")
    return (f"{brief.strip()}\n\nProject: {project}\n"
            "The project is yours: do what the brief asks. Edit the material it names (look at it first: probe, "
            "frames, scenes, silences, transcribe), or research and script a film and gather its assets; then edit, "
            "preview, render. Finish when out/film.mp4 passes the render checks and you would publish it, then note "
            "what you learned.")


def resume_prompt(why: str, state: dict, story: bool = False) -> str:
    look = 'story(p, "read"), check' if story else "describe, check"
    return (f"(runner) Resuming: the last run stopped ({why}). Look at what is in the project ({look}) "
            f"and carry on until out/film.mp4 passes. Spent so far: ${state.get('cost_usd', 0):.2f}.")


def fixup_prompt(problems: list[str]) -> str:
    return ("(runner) The film is not delivered yet: " + "; ".join(problems)
            + ". Fix exactly these, render again, and finish.")


# ------------------------------------------------------------------ the model
def api_client(ws, settings: Settings):
    """A ChatClient for the settings' provider and model; the key comes from the workspace .env, else the
    environment (a custom provider without key_env sends none)."""
    prov = settings.api or providers.get(settings.provider)
    key = key_for(ws, prov.key) if prov.key else ""
    if prov.key and not key:
        raise WorkspaceError(f"{prov.key} is missing: put it in the workspace .env or the environment")
    return providers.make_client(prov, settings.model, key, settings.reasoning, proxy=settings.proxy)


def _slim(messages: list[dict]) -> list[dict]:
    """The history without image data: a saved conversation stays small, and a resumed agent can look again."""
    out = []
    for m in messages:
        content = m.get("content")
        if isinstance(content, list) and any(p.get("type") == "image_url" for p in content):
            m = {**m, "content": [p if p.get("type") != "image_url"
                                  else {"type": "text", "text": "[image not kept: look again if you need it]"}
                                  for p in content]}
        out.append(m)
    return out


def save_messages(project: Path, settings: Settings, session_id: str, messages: list[dict],
                  file: Path = MESSAGES_FILE) -> None:
    write_json(project / file, {"engine": "api", "provider": settings.provider, "model": settings.model,
                                "session_id": session_id, "saved_at": now_iso(), "messages": _slim(messages)})


def load_messages(project: Path, session_id: str | None = None, file: Path = MESSAGES_FILE) -> list[dict] | None:
    """The saved conversation (of that session), or None when there is none to go on from."""
    data = read_json(project / file, None)
    if not data or not data["messages"]:
        return None
    if session_id and data.get("session_id") != session_id:
        return None
    return data["messages"]


def api_summary(result: dict) -> dict:
    """One api session's row; the session counts as started once a model call came back."""
    turns = int(result.get("turns") or 0)
    done = result.get("result") is not None and not result.get("error") and not result.get("aborted")
    answer = result.get("result")
    return {"session_id": result.get("session_id") if turns else None, "aborted": result.get("aborted"),
            "error": result.get("error"), "subtype": "success" if done else None, "turns": turns,
            "cost_usd": round(float(result.get("cost_usd") or 0), 6),
            "cost_estimated": bool(result.get("cost_estimated")), "usage": result.get("usage") or {},
            "answer": answer[:1000] if isinstance(answer, str) else None}


# ------------------------------------------------------------------ the session
def _clip(value, limit=4000):
    if isinstance(value, str):
        return value if len(value) <= limit else value[:limit] + f"... [{len(value) - limit} more]"
    if isinstance(value, dict):
        return {k: _clip(v, limit) for k, v in value.items()}
    if isinstance(value, list):
        return [_clip(v, limit) for v in value]
    return value


class SessionLog:
    """build/runner.jsonl gets every message; stdout gets one readable line per step. The agent loop reports its
    steps through say, called and returned."""

    def __init__(self, project: Path, out=None, name: str = "runner.jsonl"):
        self.path = project / "build" / name
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.fh = open(self.path, "a", encoding="utf-8")
        self.out = out or sys.stdout
        self.denials: list[dict] = []

    def event(self, kind: str, **data) -> None:
        row = {"t": now_iso(), "kind": kind, **data}
        self.fh.write(json.dumps(_clip(row), ensure_ascii=False, default=str) + "\n")
        self.fh.flush()

    def line(self, text: str) -> None:
        print(f"[{datetime.now():%H:%M:%S}] {text}", file=self.out, flush=True)

    def say(self, text) -> None:
        text = str(text or "").strip()
        if text:
            self.line("say " + re.sub(r"\s+", " ", text)[:200])

    def called(self, name: str, args, call_id=None, line: str | None = None) -> None:
        self.line(line or f"-> {name} {guard.brief_input(name, args)}")

    def returned(self, call_id, ok: bool, text="", name=None, line: str | None = None) -> None:
        """A tool call's outcome; `line` is what the console shows (failures only)."""
        if line:
            self.line(line)

    def denied(self, tool: str, what: str, why: str) -> None:
        self.denials.append({"tool": tool, "input": what, "reason": why})
        self.event("denied", tool=tool, input=what, reason=why)
        self.line(f"DENY {tool} {what} -- {why}")

    def close(self) -> None:
        self.fh.close()


def stop_reason(row: dict) -> str:
    if row.get("aborted"):
        return row["aborted"]
    if row.get("error"):
        return row["error"]
    if row.get("subtype") and row.get("subtype") != "success":
        return row["subtype"]
    return "finished"


# ------------------------------------------------------------------ delivery
def delivery(project: Path) -> tuple[bool, list[str], dict]:
    """(delivered, problems, check summary): out/film.mp4 exists, render's report says ok, and check has no errors."""
    from .checks import check_project
    issues = check_project(project)
    errors = [str(i) for i in issues if i.level == "error"]
    problems = errors[:10]
    counts = {lvl: sum(1 for i in issues if i.level == lvl) for lvl in ("error", "warning", "advice")}
    film = project / "out" / "film.mp4"
    good, failed = project / "out" / "report.json", project / "build" / "report.json"
    if not film.is_file():
        problems.append("out/film.mp4 does not exist: render it")
    elif (read_json(good, {}) or {}).get("ok") is not True:
        problems.append("out/report.json does not say the film passed: render again")
    elif failed.is_file() and failed.stat().st_mtime > good.stat().st_mtime:
        last = read_json(failed, {}) or {}
        if last.get("ok") is False:
            why = str(last.get("error") or "").strip().splitlines()[:1]
            problems.append(f"the latest render failed at {last.get('stage') or '?'}"
                            + (f" ({why[0][:200]})" if why else "") + "; out/film.mp4 is an older film")
    if film.is_file() and not problems:
        newer = changed_since(project, film.stat().st_mtime)
        if newer:
            problems.append(f"{newer} changed after the last render: render again")
    return not problems, problems, {"counts": counts, "errors": errors[:10]}


def changed_since(project: Path, when: float) -> str | None:
    """The first input of the film (project.json, voice, assets, library components) modified after `when`. With the
    render's recorded inputs, an edit to project.json's meta alone and a component the film does not use are not
    changes to the film."""
    from .render import cut_digest
    inputs = (read_json(project / "out" / "report.json", {}) or {}).get("inputs") or {}
    ws = find_workspace(project)
    roots = [project / "voice", project / "assets"]
    files = [p for r in roots if r.is_dir() for p in r.rglob("*") if p.is_file()]
    if ws is not None and ws.components_dir.is_dir():
        parts = [p for p in ws.components_dir.rglob("*") if p.is_file()]
        used = inputs.get("components")
        if used is not None:
            # a component is its <Name>.meta.json and siblings; helpers without one may be imported by any
            named = {p.name[:-len(".meta.json")] for p in parts if p.name.endswith(".meta.json")}
            parts = [p for p in parts if p.name.split(".")[0] not in named or p.name.split(".")[0] in used]
        files += parts
    doc = project / PROJECT_FILE
    if doc.stat().st_mtime > when + 1:
        data = read_json(doc, None)
        if not (inputs.get("cut") and isinstance(data, dict) and cut_digest(data) == inputs["cut"]):
            return PROJECT_FILE
    for p in files:
        if p.stat().st_mtime > when + 1:
            return p.relative_to(project).as_posix() if p.is_relative_to(project) else p.name
    return None


# ------------------------------------------------------------------ the run
async def in_thread(fn, *args):
    """fn(*args) in a daemon thread. Unlike asyncio.to_thread, Ctrl+C does not wait for an agent that may run
    for an hour: the process exits and the next run resumes from the saved conversation."""
    loop = asyncio.get_running_loop()
    done = loop.create_future()

    def settle(ok: bool, value) -> None:
        if not done.done():
            (done.set_result if ok else done.set_exception)(value)

    def work() -> None:
        try:
            outcome = (True, fn(*args))
        except BaseException as exc:  # noqa: BLE001 - handed to the awaiting task
            outcome = (False, exc)
        try:
            loop.call_soon_threadsafe(settle, *outcome)
        except RuntimeError:                        # the loop is gone: nobody waits any more
            pass
    threading.Thread(target=work, name="reelsmith-agent", daemon=True).start()
    return await done


def _without_images(tools: list) -> list:
    """The tools of a model that takes no images: their pictures become a note, so no request carries one."""
    from .agent.tools import PICTURES_LINE

    def blind(run):
        def wrapped(args):
            result = run(args)
            pics = list(getattr(result, "images", None) or [])
            if not pics:
                return result
            note = f"\n({len(pics)} image(s) not shown: this model takes no images)"
            text = "\n".join(ln for ln in str(result.text).split("\n") if not ln.startswith(PICTURES_LINE))
            return dataclasses.replace(result, text=text + note, images=[])
        return wrapped
    return [dataclasses.replace(t, run=blind(t.run)) for t in tools]


class Run:
    STATE, MESSAGES, LOG = STATE_FILE, MESSAGES_FILE, "runner.jsonl"

    def __init__(self, project, brief: str | None, settings: Settings, ws=None, fresh=False,
                 out=None, client_factory=None, tools_factory=None, stop: threading.Event | None = None):
        self.project = Path(project)
        self.brief = (brief or "").strip()
        self.settings, self.ws = settings, ws
        # seams: settings -> a ChatClient; (project, ws, scope, web) -> tools
        self.client_factory, self.tools_factory = client_factory, tools_factory
        self.stop = stop            # set from another thread: the session ends soon after
        self.state_path = self.project / self.STATE
        self.state = {} if fresh else (read_json(self.state_path, {}) or {})
        self.log = SessionLog(self.project, out, self.LOG)
        self.messages: list[dict] | None = None     # the api conversation of session self.messages_sid
        self.messages_sid: str | None = None
        self.started = time.monotonic()
        self.started_at = now_iso()

    def save(self, **changes) -> None:
        self.state.update(changes, updated_at=now_iso())
        write_json(self.state_path, self.state)

    def api_system(self) -> str:
        return api_system(self.project, self.ws)

    def restart_prompt(self, prompt: str) -> str:
        """The prompt of a session that was to resume but has no saved conversation."""
        brief = self.state.get("brief") or self.brief
        return first_prompt(self.project, brief, story_group(self.ws)) + "\n\n" + prompt

    def spent(self) -> float:
        return round(float(self.state.get("cost_usd") or 0), 4)

    def scope(self) -> guard.Scope:
        return guard.scope_for(self.project, self.ws, extra_read=[MANUAL.parent, RENDERER_SRC])

    def wall_left(self) -> float:
        return self.settings.max_minutes * 60 - (time.monotonic() - self.started)

    def record(self, row: dict) -> None:
        runs = (self.state.get("runs") or []) + [row]
        self.save(cost_usd=round(self.spent() + float(row.get("cost_usd") or 0), 4),
                  turns=int(self.state.get("turns") or 0) + int(row.get("turns") or 0),
                  runs=runs[-30:], last_stop=stop_reason(row),
                  session_id=row.get("session_id") or self.state.get("session_id"))

    async def api_session(self, prompt: str, kind: str, resume: str | None = None) -> dict:
        from .agent.loop import Agent
        s, prov = self.settings, self.settings.api
        budget_left = s.budget_usd - self.spent()
        client = self.client_factory(s) if self.client_factory else api_client(self.ws, s)
        if self.tools_factory is None:
            from .agent.tools import toolbox as tools_factory
        else:
            tools_factory = self.tools_factory
        web = dict(s.web or {})
        if s.proxy and "proxy" not in web:
            web["proxy"] = s.proxy
        tools = tools_factory(self.project, self.ws, self.scope(), web or None)
        for note in getattr(tools, "notes", None) or []:
            self.log.line(f"note: {note}")
        sees = s.images if s.images is not None else prov.can_see(s.model) is not False
        if not sees:
            tools = _without_images(tools)
        history = None
        if resume:
            history = self.messages if self.messages and self.messages_sid == resume \
                else load_messages(self.project, resume, self.MESSAGES)
            if not history:
                self.log.line(f"no saved conversation of session {resume}: starting a new one")
                prompt = self.restart_prompt(prompt)
                resume = None
        self.log.event("run", session=kind, resume=resume, prompt=prompt, engine="api", provider=prov.name,
                       model=s.model)
        self.log.line(f"{kind} session{' ' + resume if resume else ''} on {prov.name} {s.model} "
                      f"(budget left ${budget_left:.2f}{'' if prov.reports_cost else ', priced from a table'})")
        if not sees:
            self.log.line(f"warning: {s.model} takes no images; the agent edits without seeing its stills")
        price = prov.pricer(s.model)
        if price is None and not prov.reports_cost:
            self.log.line(f"warning: no price for {s.model}: the spend is not counted; set workspace.json "
                          "runner.prices")
        self.save(status="running", last_stop="the process was interrupted")

        def on_turn(info: dict) -> None:
            # a killed process loses no conversation and no spend: plan() settles `inflight` on the next start
            save_messages(self.project, s, info["session_id"], info["messages"], self.MESSAGES)
            self.save(session_id=info["session_id"], inflight={
                "session_id": info["session_id"], "cost_usd": info["cost_usd"], "turns": info["turn"],
                "cost_estimated": not prov.reports_cost})
        limits = {"max_turns": s.max_turns, "budget_usd": max(0.0, budget_left), "wall_s": max(60.0, self.wall_left()),
                  "context_tokens": s.context_tokens, "max_image_edge": s.max_image_edge}
        agent = Agent(client, tools, self.api_system(), limits, log=self.log, price=price,
                      on_turn=on_turn, session_id=resume, stop=self.stop.is_set if self.stop else None)
        result = await in_thread(agent.run, prompt, history)
        row = api_summary(result)
        if row["turns"]:
            self.messages, self.messages_sid = result.get("messages"), result.get("session_id")
            save_messages(self.project, s, self.messages_sid, self.messages, self.MESSAGES)
        row.update(kind=kind, ended_at=now_iso())
        self.log.line(f"session spend {'~' if row['cost_estimated'] else ''}${row['cost_usd']:.2f} "
                      f"in {row['turns']} turns")
        self.save(inflight=None)
        self.record(row)
        return row

    def settle_inflight(self) -> None:
        """Count the spend of a session whose process was killed before it could record it."""
        left = self.state.get("inflight")
        if not left:
            return
        row = {"kind": "interrupted", "session_id": left.get("session_id"), "aborted": None,
               "error": "the process was interrupted", "subtype": None, "turns": int(left.get("turns") or 0),
               "cost_usd": round(float(left.get("cost_usd") or 0), 6),
               "cost_estimated": bool(left.get("cost_estimated")), "ended_at": self.state.get("updated_at")}
        self.save(inflight=None)
        self.record(row)

    async def session(self, prompt: str, kind: str, resume: str | None = None) -> dict:
        return await self.api_session(prompt, kind, resume)

    def plan(self) -> tuple[str, str, str | None]:
        """(kind, prompt, resume id) for the first session of this process."""
        sid = self.state.get("session_id")
        if sid and self.state.get("status") not in ("done", None):
            made = self.state.get("engine") or "agent-sdk"      # a state from before the api engine
            if made != self.settings.engine:
                raise WorkspaceError(f"the unfinished run is on the {made} engine, which this reelsmith no longer has: "
                                     "start over with --fresh")
            on = (self.state.get("provider"), self.state.get("model"))
            if on != (self.settings.provider, self.settings.model):
                raise WorkspaceError(f"the unfinished run's session is on {on[0]} {on[1]}: resume it with "
                                     f"--provider {on[0]} --model {on[1]}, or start over with --fresh")
            self.settle_inflight()
            why = self.state.get("last_stop") or "unknown"
            return "resume", resume_prompt(why, self.state, story_group(self.ws)), sid
        if not self.brief:
            raise WorkspaceError("a brief is needed for a new run (--brief \"...\")")
        self.save(status="new", brief=self.brief, started_at=self.started_at, session_id=None, cost_usd=0.0,
                  turns=0, runs=[], engine=self.settings.engine, provider=self.settings.provider,
                  model=self.settings.model, inflight=None)
        return "new", first_prompt(self.project, self.brief, story_group(self.ws)), None

    async def go(self) -> dict:
        kind, prompt, resume = self.plan()
        fixups = 0
        row: dict = {}
        delivered, problems, check = False, [], {}
        if self.spent() >= self.settings.budget_usd - 0.05:
            delivered, problems, check = delivery(self.project)
            if self.settings.budget_usd <= 0.05:
                problems.append(f"a ${self.settings.budget_usd:.2f} budget leaves nothing above the $0.05 reserve: "
                                "raise --budget-usd")
            else:
                problems.append(f"${self.spent():.2f} of the ${self.settings.budget_usd:.2f} budget is already spent: "
                                "raise --budget-usd to go on, or --fresh to start over")
            self.save(status="stopped", delivered=delivered)
            return self.report(delivered, problems, check, row)
        while True:
            row = await self.session(prompt, kind, resume)
            delivered, problems, check = delivery(self.project)
            moved = guard.check_workspace(self.scope())
            if moved:                                   # a fix-up would run on settings the session wrote itself
                delivered, problems = False, [moved, *problems]
                break
            if delivered:
                break
            if row.get("error") and not row.get("session_id"):
                break                                   # never got going: retrying would fail the same way
            if self.spent() >= self.settings.budget_usd - 0.05:
                problems.append(f"the ${self.settings.budget_usd:.2f} budget is used up")
                break
            if self.wall_left() < 120:
                problems.append(f"the {self.settings.max_minutes:g} minute limit is reached")
                break
            if fixups >= self.settings.fixups or not self.state.get("session_id"):
                break
            fixups += 1
            resume = self.state.get("session_id")
            if row.get("error") or row.get("aborted"):      # dropped mid-work: pick it up, not a fix-up
                kind, prompt = "resume", resume_prompt(stop_reason(row), self.state, story_group(self.ws))
            else:
                kind, prompt = "fixup", fixup_prompt(problems)
        status = "done" if delivered else "stopped"
        self.save(status=status, delivered=delivered)
        return self.report(delivered, problems, check, row)

    def report(self, delivered: bool, problems: list[str], check: dict, last: dict) -> dict:
        sessions = self.state.get("runs") or []
        estimated = (any(r.get("cost_estimated") for r in sessions) if sessions
                     else not self.settings.api.reports_cost)
        out = {
            "project": str(self.project), "brief": self.state.get("brief"), "engine": self.settings.engine,
            "provider": self.settings.provider, "model": self.settings.model, "delivered": delivered, "problems": problems, "check": check,
            "film": str(self.project / "out" / "film.mp4") if (self.project / "out" / "film.mp4").is_file() else None,
            "cost_usd": self.spent(), "cost_estimated": estimated,
            "turns": int(self.state.get("turns") or 0),
            "wall_s": round(time.monotonic() - self.started, 1), "started_at": self.started_at,
            "finished_at": now_iso(), "stop": stop_reason(last) if last else None,
            "sessions": self.state.get("runs") or [], "denied": self.log.denials[-50:],
        }
        write_json(self.project / REPORT_FILE, out)
        self.log.line(f"{'DELIVERED' if delivered else 'NOT DELIVERED'} cost=${out['cost_usd']:.2f} "
                      f"turns={out['turns']} wall={out['wall_s'] / 60:.1f} min"
                      + ("" if delivered else " -- " + "; ".join(problems)[:300]))
        self.log.close()
        return out


def run(project, brief: str | None = None, model: str | None = None, budget_usd: float | None = None,
        max_minutes: float | None = None, fresh: bool = False, max_turns: int | None = None, out=None,
        provider: str | None = None, client_factory=None, tools_factory=None) -> dict:
    root = project_root(project)
    if not (root / PROJECT_FILE).is_file():
        raise WorkspaceError(f"no project at {root} ({PROJECT_FILE} missing): create it with `reelsmith new`")
    hidden = guard.shadowed_workspace(root)
    if hidden is not None:              # e.g. one an agent wrote into the project
        raise WorkspaceError(f"{root / 'workspace.json'} hides the workspace at {hidden}: a run takes the settings, "
                             f"rules, keys and budget of its project's workspace. Move what you need into "
                             f"{hidden / 'workspace.json'} and delete it (or move the project out of {hidden})")
    ws = find_workspace(root)
    settings = settings_for(ws, model, budget_usd, max_minutes, max_turns, provider)
    return asyncio.run(Run(root, brief, settings, ws, fresh=fresh, out=out,
                           client_factory=client_factory, tools_factory=tools_factory).go())


def parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="reelsmith run", description="Let an agent make the film in a project.")
    ap.add_argument("project", help="the project folder (reelsmith new makes one)")
    ap.add_argument("--brief", help="what the film is about; needed unless an unfinished run resumes")
    ap.add_argument("--provider", choices=list(providers.PROVIDERS),
                    help=f"who serves the model; default {DEFAULTS['provider']} or workspace.json runner.provider")
    ap.add_argument("--model", help="default " + ", ".join(
        [f"{p.default_model} ({p.name})" for p in providers.PROVIDERS.values() if p.default_model])
        + ", or workspace.json runner.model")
    ap.add_argument("--budget-usd", type=float, help="cap on this run's model spend")
    ap.add_argument("--max-minutes", type=float, help="wall-clock cap for this process")
    ap.add_argument("--max-turns", type=int, help="turn cap per session")
    ap.add_argument("--fresh", action="store_true", help="ignore an unfinished run and start a new session")
    return ap


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    try:
        report = run(args.project, args.brief, args.model, args.budget_usd, args.max_minutes, fresh=args.fresh,
                     max_turns=args.max_turns, provider=args.provider)
    except WorkspaceError as exc:
        print(f"reelsmith run: {exc}", file=sys.stderr)
        return 2
    return 0 if report["delivered"] else 1


if __name__ == "__main__":
    sys.exit(main())

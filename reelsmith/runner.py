"""reelsmith run: a self-hosted agent session that makes one film in one project with the reelsmith tools.

Four engines. "api" (the default) is reelsmith's own agent loop (agent/) over any OpenAI-compatible Chat Completions
API: OpenRouter, DeepSeek, OpenAI or a custom/local server (agent/providers.py). "agent-sdk" is a Claude Agent SDK
session served by Anthropic or DeepSeek (backends.py). Either way the session gets the reelsmith tools, file tools
fenced by guard.py and web search; no shell. "codex" and "dsh" hand the session to an installed coding agent's
headless mode (cli_engines.py), fenced by that agent's own sandbox, with the reelsmith MCP server held to guard.py's
rules. Its state lives in <project>/build/run_state.json, so an interrupted run resumes its own session;
out/run_report.json says how it ended.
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

from . import backends, cli_engines, guard
from .agent import providers
from .agent.loop import STOPPED
from .workspace import PROJECT_FILE, WorkspaceError, find_workspace, project_root

ROOT = Path(__file__).resolve().parent.parent
MANUAL = ROOT / "docs" / "manual.md"
RENDERER_SRC = ROOT / "renderer" / "src"
STATE_FILE = Path("build") / "run_state.json"
REPORT_FILE = Path("out") / "run_report.json"
MESSAGES_FILE = Path("build") / "agent_messages.json"
CHAT_STATE_FILE = Path("build") / "chat_state.json"          # a chat's session is not a headless run's
CHAT_MESSAGES_FILE = Path("build") / "chat_messages.json"
BUDGET_RESERVE = 0.05
ENGINES = ("api", "agent-sdk", *cli_engines.ENGINES)
# the model defaults to the provider's (api) or the backend's (agent-sdk) own
DEFAULTS = {"engine": "api", "provider": providers.DEFAULT, "backend": "anthropic", "effort": "medium",
            "reasoning": None, "budget_usd": 5.0, "max_minutes": 120, "stall_minutes": 60, "max_turns": None,
            "fixups": 2, "context_tokens": 200_000, "max_image_edge": 1440}  # a full render may take 55 min in one call
BUILTIN_TOOLS = ["Read", "Write", "Edit", "Glob", "Grep", "WebSearch", "WebFetch", "TodoWrite"]
MAX_MESSAGE_BYTES = 64 * 1024 * 1024
# the CLI prices a non-Anthropic backend with its Claude table: its own cap only backs up the runner's estimate
CLI_BUDGET_FACTOR = 1000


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
    effort: str | None
    budget_usd: float
    max_minutes: float
    stall_minutes: float
    max_turns: int | None
    fixups: int
    proxy: str | None = None
    backend: str = "anthropic"                  # agent-sdk engine
    engine: str = "agent-sdk"
    provider: str | None = None                 # api engine: the provider's name, and `api` the resolved Provider
    api: providers.Provider | None = None
    reasoning: str | None = None
    web: dict | None = None
    context_tokens: int = 200_000
    max_image_edge: int = 1440
    images: bool | None = None                  # None: the provider's table says whether the model takes images
    prices: dict | None = None                  # codex and dsh engines: runner.prices


def _engine(name) -> str:
    key = str(name or "").strip().lower()
    if key not in ENGINES:
        raise WorkspaceError(f'unknown runner engine "{name}": use {" or ".join(ENGINES)}')
    return key


def _own_engine(own: dict) -> str:
    """The workspace's engine; a workspace that names a backend and no engine predates the api engine."""
    if own.get("engine"):
        return _engine(own["engine"])
    return "agent-sdk" if own.get("backend") else DEFAULTS["engine"]


def settings_for(ws, model=None, budget_usd=None, max_minutes=None, max_turns=None, backend=None, engine=None,
                 provider=None, effort=None) -> Settings:
    """CLI flags over workspace.json "runner" over the defaults. --backend implies the agent-sdk engine and
    --provider the api engine. The workspace's model goes with the workspace's engine and provider (or backend): a
    flag that switches away from them starts from the new one's default model."""
    cfg = dict(DEFAULTS)
    own = (ws.config.get("runner") if ws is not None else None) or {}
    if not isinstance(own, dict):
        raise WorkspaceError('workspace.json "runner" must be an object')
    cfg.update({k: v for k, v in own.items() if v is not None})
    for key, value in (("budget_usd", budget_usd), ("max_minutes", max_minutes), ("max_turns", max_turns)):
        if value is not None:
            cfg[key] = value
    own_engine = _own_engine(own)
    if engine:
        chosen_engine = _engine(engine)
    elif backend and provider:
        raise WorkspaceError("--backend is for the agent-sdk engine and --provider for the api engine: pass one")
    else:
        chosen_engine = "agent-sdk" if backend else "api" if provider else own_engine
    if chosen_engine == "api" and backend:
        raise WorkspaceError("--backend is for --engine agent-sdk; the api engine takes --provider")
    if chosen_engine == "agent-sdk" and provider:
        raise WorkspaceError("--provider is for --engine api; the agent-sdk engine takes --backend")
    if chosen_engine in cli_engines.ENGINES and (backend or provider):
        raise WorkspaceError(f"--backend and --provider are not for the {chosen_engine} engine: it runs on its own "
                             "login (codex) or DeepSeek key (dsh)")
    if effort and chosen_engine == "api":
        raise WorkspaceError("--effort is for the agent-sdk, codex and dsh engines; the api engine takes "
                             "workspace.json runner.reasoning")
    own_model = own.get("model") if chosen_engine == own_engine else None
    api, prices = None, None
    if chosen_engine in cli_engines.ENGINES:
        if not model:
            model = own_model or (cli_engines.codex_user_model() if chosen_engine == "codex"
                                  else cli_engines.DSH_DEFAULT_MODEL)
        own_effort = own.get("effort") if chosen_engine == own_engine else None
        if chosen_engine == "codex":
            cfg["effort"] = effort or own_effort or DEFAULTS["effort"]
            allowed = cli_engines.CODEX_EFFORTS
        else:
            cfg["effort"] = effort or own_effort or None        # DSH's own default (high) unless asked
            allowed = cli_engines.DSH_EFFORTS
        if cfg["effort"] and str(cfg["effort"]).lower() not in allowed:
            raise WorkspaceError(f'the {chosen_engine} engine takes an effort of {", ".join(allowed)}, not '
                                 f'"{cfg["effort"]}"')
        prices = providers._prices(own.get("prices"))
        backend_name, provider_name = DEFAULTS["backend"], None
    elif chosen_engine == "agent-sdk":
        own_backend = backends.get(own.get("backend") or DEFAULTS["backend"])
        chosen = backends.get(backend) if backend else own_backend
        if not model:
            model = own_model if chosen is own_backend and own_model else chosen.model
        backend_name, provider_name = chosen.name, None
        if effort:
            cfg["effort"] = effort
    else:
        own_provider = str(own.get("provider") or DEFAULTS["provider"]).strip().lower()
        api = providers.get(provider or own_provider, own)
        if not model:
            model = own_model if api.name == own_provider and own_model else api.default_model
        if not model:
            raise WorkspaceError(f"the {api.name} provider has no default model: pass --model or set "
                                 "workspace.json runner.model")
        backend_name, provider_name = DEFAULTS["backend"], api.name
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
        s = Settings(model=str(model), effort=cfg.get("effort") or None, budget_usd=float(cfg["budget_usd"]),
                     max_minutes=float(cfg["max_minutes"]), stall_minutes=float(cfg["stall_minutes"]),
                     max_turns=int(cfg["max_turns"]) if cfg.get("max_turns") else None, fixups=int(cfg["fixups"]),
                     proxy=cfg.get("proxy") or os.environ.get("REELSMITH_PROXY") or None, backend=backend_name,
                     engine=chosen_engine, provider=provider_name, api=api,
                     reasoning=str(reasoning).lower() if reasoning else None, web=web,
                     context_tokens=int(cfg["context_tokens"]), max_image_edge=int(cfg["max_image_edge"]),
                     images=images, prices=prices)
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
    """The api engine's whole system prompt: there is no host preset under it."""
    return "\n".join([
        system_append(project, ws),
        "Work only through your tools; there is no shell. A reply without a tool call ends the session, so keep "
        "calling tools until out/film.mp4 is rendered and passes, then answer with a short summary.",
        f"Today is {datetime.now():%Y-%m-%d}.",
    ])


def cli_role(project: Path, ws) -> str:
    """The codex and dsh engines' role: their own system prompt stays, so it opens the first message."""
    media = ("Make media with the reelsmith tools (speak, take, draw_many, sound)" if story_group(ws) else
             "Make media with the reelsmith tools (import_asset downloads and copies files, capture screenshots pages)")
    return "\n".join([
        system_append(project, ws),
        "Nobody will answer questions, and your final answer ends the session: keep working until out/film.mp4 is "
        f"rendered and passes, then answer with a short summary. {media}; build/, out/ and .history/ are theirs.",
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


def chat_system(project: Path, ws) -> str:
    """The conversation's system text (api and agent-sdk engines): no brief, a person at the other end."""
    notes = ws.notes_path if ws is not None else None
    story = story_group(ws)
    return "\n".join([
        ("You edit a drawn story film with the reelsmith story tools (story(p, \"read\") shows story.json, its scenes "
         "and what is drawn)" if story else
         "You edit a film project with the reelsmith tools (describe shows its cut, canvas and locale)")
        + " for a person who is talking to you while they watch it.",
        (f"Read the manual when you need it (the manual tool: {STORY_MANUAL})" if story else
         f"Read the manual when you need it (the manual tool with this project: {MANUAL} and its platform's playbook)")
        + (f"; the notes ({notes}) say what worked before" if notes else "") + ".",
        f"Project: {project}. Pass it as `project` to every reelsmith tool.",
    ])


def chat_intro(project: Path, story: bool = False) -> str:
    """Opens the first message of a conversation on every engine."""
    look = 'story(p, "read")' if story else "describe"
    return ("(reelsmith watch) The person is watching this project in the reelsmith editor window and talking to you "
            f"there. Project: {project}. It may already hold a film: look before you change it ({look}). Do what "
            "they ask with the reelsmith tools, then look at what you changed (preview) before you answer. Render only "
            "when they ask for it or when the change is meant to be final. Answer briefly, in the person's language: "
            "say what you did and what to look at (a time, a clip). A message may start with a line in brackets "
            "saying what the person has selected in the window (a clip and its times, the playhead): \"here\" and "
            "\"this\" mean that. Each message is one turn: when you answer, the turn ends and they may write again.")


def context_line(context: dict | None) -> str:
    """The window's selection as one bracketed line, or "" when there is none."""
    if not isinstance(context, dict):
        return ""
    parts = []
    clip = context.get("clip")
    if isinstance(clip, str) and clip:
        span = [context.get(k) for k in ("start", "end")]
        times = (f" ({span[0]:.2f}-{span[1]:.2f} s)" if all(isinstance(v, (int, float)) for v in span) else "")
        parts.append(f"selected clip {clip}{times}")
    if isinstance(context.get("playhead"), (int, float)):
        parts.append(f"playhead at {context['playhead']:.2f} s")
    return f"[{'; '.join(parts)}]" if parts else ""


# ------------------------------------------------------------------ options
def build_options(project: Path, ws, settings: Settings, scope: guard.Scope, log, resume: str | None = None,
                  budget_left: float | None = None, append: str | None = None, login_ok: bool = False):
    """login_ok: without ANTHROPIC_API_KEY, the anthropic backend runs on the claude CLI's own sign-in (the chat,
    where a person is at the machine)."""
    from claude_agent_sdk import ClaudeAgentOptions, HookMatcher
    backend = backends.get(settings.backend)
    key = key_for(ws, backend.key)
    if not key and not (login_ok and not backend.base_url):
        raise WorkspaceError(f"{backend.key} is missing: put it in the workspace .env or the environment")
    stall_ms = int(settings.stall_minutes * 60 * 1000)
    env = {
        "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
        # nothing of the host's own Claude Code setup reaches the session
        "CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1", "CLAUDE_CODE_DISABLE_CLAUDE_MDS": "1",
        "CLAUDE_CODE_DISABLE_GIT_INSTRUCTIONS": "1", "CLAUDE_CODE_DISABLE_BUNDLED_SKILLS": "1",
        "CLAUDE_CODE_DISABLE_CRON": "1", "CLAUDE_CODE_DISABLE_WORKFLOWS": "1",
        "MCP_TOOL_TIMEOUT": str(stall_ms),          # a render can take many minutes in one call
        "CLAUDE_AGENT_SDK_CLIENT_APP": "reelsmith-runner/1",
    }
    workspace_id = key_for(ws, "ANTHROPIC_WORKSPACE_ID") if backend.name == "anthropic" else ""
    env.update(backends.cli_env(backend, settings.model, key, workspace_id))
    if settings.proxy:
        env.update(HTTPS_PROXY=settings.proxy, HTTP_PROXY=settings.proxy, NO_PROXY="localhost,127.0.0.1")
    server = {"type": "stdio", "command": sys.executable, "args": ["-m", "reelsmith.mcp_server"],
              "env": {"REELSMITH_ROOT": str(scope.home), "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8",
                      "PYTHONSAFEPATH": "1"}}
    from .tools import GROUP_ENV, GROUPS, group_name
    group = group_name(None, ws)
    server["env"][GROUP_ENV] = group
    mcp_tools = [f"{guard.MCP_PREFIX}{name}" for name in GROUPS[group]]
    stderr_path = project / "build" / "runner-cli.log"

    def stderr(line: str) -> None:
        with open(stderr_path, "a", encoding="utf-8") as fh:
            fh.write(line.rstrip("\n") + "\n")

    budget = max(0.01, settings.budget_usd if budget_left is None else budget_left)
    if not backend.cli_cost:
        budget *= CLI_BUDGET_FACTOR                # run_session enforces the real budget
    return ClaudeAgentOptions(
        model=backends.cli_model(backend, settings.model), effort=settings.effort, thinking={"type": "adaptive"},
        max_budget_usd=round(budget, 2), max_turns=settings.max_turns,
        system_prompt={"type": "preset", "preset": "claude_code",
                       "append": system_append(project, ws) if append is None else append},
        tools=BUILTIN_TOOLS, allowed_tools=BUILTIN_TOOLS + mcp_tools, permission_mode="dontAsk",
        setting_sources=[], cwd=str(project), mcp_servers={"reelsmith": server}, strict_mcp_config=True,
        hooks={"PreToolUse": [HookMatcher(matcher=None, hooks=[guard.make_hook(scope, log.denied)], timeout=30)]},
        env=env, resume=resume, stderr=stderr, max_buffer_size=MAX_MESSAGE_BYTES)


# ------------------------------------------------------------------ the api engine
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
    """build/runner.jsonl gets every message; stdout gets one readable line per step. Every engine reports its
    steps through say, called and returned, which a listener (the watch window's chat) hears as they happen."""

    def __init__(self, project: Path, out=None, name: str = "runner.jsonl", listener=None):
        self.path = project / "build" / name
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.fh = open(self.path, "a", encoding="utf-8")
        self.out = out or sys.stdout
        self.denials: list[dict] = []
        self.cli_cost = True        # False: the CLI's cost figure is not this backend's
        self.listener = listener    # (kind, data) for "say", "call" and "result"

    def event(self, kind: str, **data) -> None:
        row = {"t": now_iso(), "kind": kind, **data}
        self.fh.write(json.dumps(_clip(row), ensure_ascii=False, default=str) + "\n")
        self.fh.flush()

    def line(self, text: str) -> None:
        print(f"[{datetime.now():%H:%M:%S}] {text}", file=self.out, flush=True)

    def tell(self, kind: str, **data) -> None:
        if self.listener is None:
            return
        try:
            self.listener(kind, data)
        except Exception:  # noqa: BLE001 - a listener's failure never stops a session
            pass

    def say(self, text) -> None:
        text = str(text or "").strip()
        if text:
            self.line("say " + re.sub(r"\s+", " ", text)[:200])
            self.tell("say", text=text)

    def called(self, name: str, args, call_id=None, line: str | None = None) -> None:
        self.line(line or f"-> {name} {guard.brief_input(name, args)}")
        # the project is the same on every call: the window's line names what else the call got
        rest = {k: v for k, v in args.items() if k != "project"} if isinstance(args, dict) else args
        self.tell("call", name=name, brief=guard.brief_input(name, rest) if rest else "", id=call_id)

    def returned(self, call_id, ok: bool, text="", name=None, line: str | None = None) -> None:
        """A tool call's outcome; `line` is what the console shows (failures only, in each engine's own words)."""
        if line:
            self.line(line)
        self.tell("result", id=call_id, ok=bool(ok), text=re.sub(r"\s+", " ", str(text or "")).strip()[:400],
                  name=name)

    def denied(self, tool: str, what: str, why: str) -> None:
        self.denials.append({"tool": tool, "input": what, "reason": why})
        self.event("denied", tool=tool, input=what, reason=why)
        self.line(f"DENY {tool} {what} -- {why}")

    def message(self, msg) -> None:
        from claude_agent_sdk import AssistantMessage, ResultMessage, SystemMessage, UserMessage
        data = dataclasses.asdict(msg) if dataclasses.is_dataclass(msg) else {"repr": repr(msg)}
        self.event("message", type=type(msg).__name__, data=data)
        if isinstance(msg, SystemMessage) and msg.subtype == "init":
            d = msg.data or {}
            servers = ", ".join(f"{s.get('name')}:{s.get('status')}" for s in d.get("mcp_servers") or [])
            self.line(f"session {d.get('session_id')} model={d.get('model')} tools={len(d.get('tools') or [])} "
                      f"mcp=[{servers}]")
        elif isinstance(msg, AssistantMessage):
            for block in msg.content:
                kind = type(block).__name__
                if kind == "TextBlock" and getattr(msg, "error", None):
                    self.line("say " + re.sub(r"\s+", " ", block.text.strip())[:200])   # the failure ends the turn
                elif kind == "TextBlock":
                    self.say(block.text)
                elif kind == "ToolUseBlock":
                    self.called(block.name, block.input, block.id)
        elif isinstance(msg, UserMessage) and isinstance(msg.content, list):
            for block in msg.content:
                if type(block).__name__ == "ToolResultBlock":
                    text = block.content if isinstance(block.content, str) else json.dumps(block.content,
                                                                                           ensure_ascii=False)
                    self.returned(block.tool_use_id, not block.is_error, text if block.is_error else "",
                                  line="<- error " + re.sub(r"\s+", " ", str(text))[:200] if block.is_error else None)
        elif isinstance(msg, ResultMessage):
            cost = (f"cost=${msg.total_cost_usd or 0:.2f}" if self.cli_cost
                    else f"cli-priced=${msg.total_cost_usd or 0:.2f} (Claude prices, not used)")
            self.line(f"result {msg.subtype} turns={msg.num_turns} {cost}")

    def close(self) -> None:
        self.fh.close()


def merge_usage(dst: dict, src: dict) -> dict:
    """One API message arrives as several AssistantMessages: keep each counter's largest value."""
    for key, value in (src or {}).items():
        if isinstance(value, dict):
            merge_usage(dst.setdefault(key, {}), value)
        elif isinstance(value, (int, float)) and not isinstance(value, bool):
            dst[key] = max(dst.get(key) or 0, value)
    return dst


def estimate_cost(seen: dict, model: str, backend: str = "anthropic") -> float:
    """$ for streamed usage rows at the backend's prices (DeepSeek's at peak)."""
    return round(backends.cost(backends.get(backend), seen, model), 4)


async def run_session(options, prompt: str, log: SessionLog, query_fn=None, on_session=None,
                      stall_s: float = 1800, wall_s: float = 7200, cost_fn=None,
                      budget_usd: float | None = None, stop: threading.Event | None = None) -> dict:
    """Drive one query. Never raises: the outcome says what happened. With cost_fn (usage rows -> $) and budget_usd,
    the session stops once the spend estimated from its streamed usage reaches the budget; with `stop`, once it is
    set (the session is cancelled, as the watchdog cancels it)."""
    if query_fn is None:
        from claude_agent_sdk import query as query_fn
    from claude_agent_sdk import AssistantMessage, ResultMessage, SystemMessage
    outcome = {"session_id": None, "result": None, "error": None, "aborted": None, "messages": 0, "usage": {}}
    started = last = time.monotonic()
    row_cost: dict = {}
    spent = 0.0

    async def consume():
        nonlocal last, spent
        async for msg in query_fn(prompt=prompt, options=options):
            last = time.monotonic()
            outcome["messages"] += 1
            log.message(msg)
            if isinstance(msg, AssistantMessage) and isinstance(getattr(msg, "usage", None), dict):
                key = getattr(msg, "message_id", None) or getattr(msg, "uuid", None) or f"#{outcome['messages']}"
                row = outcome["usage"].setdefault(key, {"model": getattr(msg, "model", None), "usage": {}})
                merge_usage(row["usage"], msg.usage)
                if cost_fn is not None:
                    now_cost = cost_fn({key: row})
                    spent += now_cost - row_cost.get(key, 0.0)
                    row_cost[key] = now_cost
                    if budget_usd is not None and spent >= budget_usd and not outcome["aborted"]:
                        outcome["aborted"] = f"the estimated ${spent:.2f} reached the ${budget_usd:.2f} budget"
                        log.line(f"abort: {outcome['aborted']}")
                        asyncio.current_task().cancel()     # lands in the SDK's next await, like the watchdog's
            sid = getattr(msg, "session_id", None)
            if isinstance(msg, SystemMessage) and isinstance(msg.data, dict):
                sid = sid or msg.data.get("session_id")
            if sid and sid != outcome["session_id"]:
                outcome["session_id"] = sid
                if on_session:
                    on_session(sid)
            if isinstance(msg, ResultMessage):
                outcome["result"] = msg

    task = asyncio.create_task(consume())
    tick = min(30.0, max(0.05, stall_s / 4), 0.25 if stop is not None else 30.0)
    while not task.done():
        await asyncio.wait({task}, timeout=tick)
        now = time.monotonic()
        if task.done():
            break
        if not outcome["aborted"]:
            if stop is not None and stop.is_set():
                outcome["aborted"] = STOPPED
            elif now - last > stall_s:
                outcome["aborted"] = f"no message for {int(now - last)} s"
            elif now - started > wall_s:
                outcome["aborted"] = f"over the {wall_s / 60:g} minute limit"
            if outcome["aborted"]:
                log.line(f"abort: {outcome['aborted']}")
        if outcome["aborted"]:
            task.cancel()
    try:
        await task
    except (KeyboardInterrupt, SystemExit):
        raise
    except BaseException as exc:  # noqa: BLE001 - the SDK's task groups wrap a cancel in an exception group
        if outcome["aborted"]:
            pass
        elif isinstance(exc, asyncio.CancelledError):
            raise
        else:
            outcome["error"] = f"{type(exc).__name__}: {str(exc)[:400]}"
            log.line(f"session error {outcome['error']}")
    return outcome


def summary(outcome: dict, model: str, backend: str = "anthropic") -> dict:
    """One session's row. Its cost is the CLI's figure when the CLI prices the backend right, else an estimate from
    the usage (the larger of the streamed messages' and the CLI's per-model totals, which add background calls)."""
    b = backends.get(backend)
    r = outcome.get("result")
    row = {"session_id": outcome.get("session_id"), "aborted": outcome.get("aborted"), "error": outcome.get("error")}
    streamed = estimate_cost(outcome.get("usage") or {}, model, b.name)
    if r is not None:
        row.update(subtype=r.subtype, is_error=r.is_error, turns=r.num_turns or 0, cost_usd=r.total_cost_usd or 0.0,
                   stop_reason=getattr(r, "stop_reason", None))
        if not b.cli_cost:
            totals = backends.model_usage_rows(getattr(r, "model_usage", None))
            if not totals and isinstance(getattr(r, "usage", None), dict):
                totals = {"result": {"model": model, "usage": r.usage}}
            row.update(cost_usd=max(streamed, estimate_cost(totals, model, b.name)), cost_estimated=True,
                       cli_cost_usd=r.total_cost_usd or 0.0)
    else:
        row.update(turns=0, cost_usd=streamed, cost_estimated=True)
    return row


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
    LOGIN_OK = False                # agent-sdk: may run on the claude CLI's sign-in without a key

    def __init__(self, project, brief: str | None, settings: Settings, ws=None, query_fn=None, fresh=False,
                 out=None, client_factory=None, tools_factory=None, stop: threading.Event | None = None):
        self.project = Path(project)
        self.brief = (brief or "").strip()
        self.settings, self.ws, self.query_fn = settings, ws, query_fn
        # api engine seams: settings -> a ChatClient; (project, ws, scope, web) -> tools
        self.client_factory, self.tools_factory = client_factory, tools_factory
        self.stop = stop            # set from another thread: every engine ends the session soon after
        self.api = settings.engine == "api"
        self.cli = settings.engine in cli_engines.ENGINES
        self.state_path = self.project / self.STATE
        self.state = {} if fresh else (read_json(self.state_path, {}) or {})
        self.backend = backends.get(settings.backend)
        self.log = SessionLog(self.project, out, self.LOG)
        self.log.cli_cost = self.backend.cli_cost
        self.messages: list[dict] | None = None     # the api conversation of session self.messages_sid
        self.messages_sid: str | None = None
        self.started = time.monotonic()
        self.started_at = now_iso()

    def save(self, **changes) -> None:
        self.state.update(changes, updated_at=now_iso())
        write_json(self.state_path, self.state)

    # what the session is told; a conversation says other things
    def sdk_append(self) -> str:
        return system_append(self.project, self.ws)

    def api_system(self) -> str:
        return api_system(self.project, self.ws)

    def cli_role(self) -> str:
        return cli_role(self.project, self.ws)

    def restart_prompt(self, prompt: str) -> str:
        """The prompt of a session that was to resume but has no saved conversation (api engine)."""
        brief = self.state.get("brief") or self.brief
        return first_prompt(self.project, brief, story_group(self.ws)) + "\n\n" + prompt

    def spent(self) -> float:
        return round(float(self.state.get("cost_usd") or 0), 4)

    def scope(self) -> guard.Scope:
        spill = None if self.settings.engine != "agent-sdk" else \
            Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude") / "projects" / sanitized(self.project)
        return guard.scope_for(self.project, self.ws, extra_read=[MANUAL.parent, RENDERER_SRC], spill=spill)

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

    async def cli_session(self, prompt: str, kind: str, resume: str | None = None) -> dict:
        """One codex or dsh session: the agent's headless mode as a child process, its events folded into a row."""
        s, engine = self.settings, self.settings.engine
        budget_left = s.budget_usd - self.spent()
        scope = self.scope()
        srv = cli_engines.server(scope)
        stall_s = s.stall_minutes * 60
        if not resume:
            prompt = self.cli_role() + "\n\n" + prompt
        if engine == "codex":
            exe = cli_engines.find_codex()
            if not exe:
                raise WorkspaceError("the Codex CLI is not installed here: install it (npm i -g @openai/codex) and "
                                     "sign in, or set CODEX_EXE")
            price = cli_engines.price_for(s.model, s.prices)
            cmd = cli_engines.codex_command(exe, self.project, scope, srv, s.model, s.effort, stall_s, resume, s.proxy)
            env = cli_engines.codex_env(s.proxy)
            stream_cls, extra = cli_engines.CodexStream, {}
        else:
            key = key_for(self.ws, "DEEPSEEK_API_KEY")
            if not key:
                raise WorkspaceError("DEEPSEEK_API_KEY is missing: put it in the workspace .env or the environment")
            exe = cli_engines.find_dsh()
            if not exe:
                raise WorkspaceError("DeepSeek Harness is not installed here: install Node.js (for npx "
                                     f"{cli_engines.DSH_PACKAGE}) or set DSH_EXE to the dsh command")
            price = cli_engines.price_for(s.model, s.prices, backends.BACKENDS["deepseek"].prices)
            patch = self.project / "build" / "dsh-patch.yml"
            write_text(patch, cli_engines.dsh_patch(srv, s.model, s.effort, stall_s))
            cmd = cli_engines.dsh_command(exe, patch, resume)
            version = cli_engines.dsh_version(exe)
            self.log.line(f"dsh {version or '(version unknown)'}: {' '.join(exe)}" + (
                "" if version == cli_engines.DSH_VERSION else f" (tested with {cli_engines.DSH_VERSION})"))
            env = cli_engines.dsh_env(key, scope.home / ".cache" / "dsh", s.proxy)
            stream_cls, extra = cli_engines.DshStream, {"max_turns": s.max_turns}
        model = s.model or "its default model"
        self.log.event("run", session=kind, resume=resume, prompt=prompt, engine=engine, model=s.model, command=cmd)
        self.log.line(f"{kind} session{' ' + resume if resume else ''} on {engine} {model} (budget left "
                      f"${budget_left:.2f}{'' if price else ', not counted: no price'})")
        if price is None:
            self.log.line(f"warning: no price for {model}: tokens are reported but the spend is not counted; set "
                          "workspace.json runner.prices")
        elif engine == "codex":
            self.log.line("note: Codex reports its usage when a session ends, so the budget is checked between "
                          "sessions")
        self.save(status="running", last_stop="the process was interrupted")

        def progress(outcome: dict) -> None:
            # a killed process loses no spend: plan() settles `inflight` on the next start
            if outcome.get("session_id"):
                self.save(session_id=outcome["session_id"], inflight={
                    "session_id": outcome["session_id"], "cost_usd": outcome.get("cost_usd") or 0.0,
                    "turns": outcome.get("turns") or 0, "cost_estimated": True})
        stream = stream_cls(self.log, price, progress, **extra)
        outcome = await in_thread(cli_engines.drive, cmd, self.project, env, prompt, stream, stall_s,
                                  max(60.0, self.wall_left()), max(0.0, budget_left),
                                  self.project / "build" / "runner-cli.log", self.stop)
        row = cli_engines.summary(outcome)
        row.update(kind=kind, ended_at=now_iso())
        spend = f"~${row['cost_usd']:.2f}" if row["cost_known"] else "not counted"
        self.log.line(f"session spend {spend} in {row['turns']} turns, {row['tool_calls']} tool calls")
        self.save(inflight=None)
        self.record(row)
        return row

    async def session(self, prompt: str, kind: str, resume: str | None = None) -> dict:
        if self.api:
            return await self.api_session(prompt, kind, resume)
        if self.cli:
            return await self.cli_session(prompt, kind, resume)
        budget_left = self.settings.budget_usd - self.spent()
        options = build_options(self.project, self.ws, self.settings, self.scope(), self.log, resume=resume,
                                budget_left=budget_left, append=self.sdk_append(), login_ok=self.LOGIN_OK)
        model, b = self.settings.model, self.backend
        self.log.event("run", session=kind, resume=resume, prompt=prompt, backend=b.name, model=model)
        self.log.line(f"{kind} session{' ' + resume if resume else ''} on {b.name} {model} "
                      f"(budget left ${budget_left:.2f}{'' if b.cli_cost else ', estimated at peak prices'})")
        if not backends.can_see(b, model):
            self.log.line(f"warning: {model} takes no images; reading a still will fail")
        self.save(status="running", last_stop="the process was interrupted")

        def remember(sid):
            self.save(session_id=sid)
        own_budget = {} if b.cli_cost else {
            "cost_fn": lambda rows: backends.cost(b, rows, model), "budget_usd": budget_left}
        outcome = await run_session(options, prompt, self.log, query_fn=self.query_fn, on_session=remember,
                                    stall_s=self.settings.stall_minutes * 60, wall_s=max(60.0, self.wall_left()),
                                    stop=self.stop, **own_budget)
        row = summary(outcome, model, b.name)
        row.update(kind=kind, ended_at=now_iso())
        if not b.cli_cost:
            self.log.line(f"session spend ~${row['cost_usd']:.2f} (estimated at {b.name} peak prices)")
        self.record(row)
        return row

    def plan(self) -> tuple[str, str, str | None]:
        """(kind, prompt, resume id) for the first session of this process."""
        sid = self.state.get("session_id")
        if sid and self.state.get("status") not in ("done", None):
            made = self.state.get("engine") or "agent-sdk"      # a state from before the api engine
            if made != self.settings.engine:
                raise WorkspaceError(f"the unfinished run is on the {made} engine: resume it with --engine {made}, "
                                     "or start over with --fresh")
            if self.api:
                on = (self.state.get("provider"), self.state.get("model"))
                if on != (self.settings.provider, self.settings.model):
                    raise WorkspaceError(f"the unfinished run's session is on {on[0]} {on[1]}: resume it with "
                                         f"--provider {on[0]} --model {on[1]}, or start over with --fresh")
                self.settle_inflight()
            elif self.cli:
                on = self.state.get("model") or ""
                if on != (self.settings.model or ""):
                    raise WorkspaceError(f"the unfinished run's session is on {made} {on or '(its default model)'}: "
                                         f"resume it with --model {on or '<that model>'}, or start over with --fresh")
                self.settle_inflight()
            else:
                made_on = self.state.get("backend") or "anthropic"
                if made_on != self.backend.name:
                    raise WorkspaceError(f"the unfinished run's session is on {made_on}: resume it with --backend "
                                         f"{made_on}, or start over with --fresh")
            why = self.state.get("last_stop") or "unknown"
            return "resume", resume_prompt(why, self.state, story_group(self.ws)), sid
        if not self.brief:
            raise WorkspaceError("a brief is needed for a new run (--brief \"...\")")
        self.save(status="new", brief=self.brief, started_at=self.started_at, session_id=None, cost_usd=0.0,
                  turns=0, runs=[], engine=self.settings.engine, provider=self.settings.provider,
                  backend=None if self.api or self.cli else self.backend.name, model=self.settings.model,
                  inflight=None)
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
        if self.api:
            estimated = (any(r.get("cost_estimated") for r in sessions) if sessions
                         else not self.settings.api.reports_cost)
        elif self.cli:
            estimated = True
        else:
            estimated = not self.backend.cli_cost
        out = {
            "project": str(self.project), "brief": self.state.get("brief"), "engine": self.settings.engine,
            "provider": self.settings.provider, "backend": None if self.api or self.cli else self.backend.name,
            "model": self.settings.model, "delivered": delivered, "problems": problems, "check": check,
            "film": str(self.project / "out" / "film.mp4") if (self.project / "out" / "film.mp4").is_file() else None,
            "cost_usd": self.spent(), "cost_estimated": estimated,
            "turns": int(self.state.get("turns") or 0),
            "wall_s": round(time.monotonic() - self.started, 1), "started_at": self.started_at,
            "finished_at": now_iso(), "stop": stop_reason(last) if last else None,
            "sessions": self.state.get("runs") or [], "denied": self.log.denials[-50:],
        }
        if self.cli:
            usage: dict = {}
            for r in sessions:
                for k, v in (r.get("usage") or {}).items():
                    if isinstance(v, (int, float)) and not isinstance(v, bool):
                        usage[k] = usage.get(k, 0) + v
            out.update(cost_known=all(r.get("cost_known", True) for r in sessions), usage=usage)
        write_json(self.project / REPORT_FILE, out)
        self.log.line(f"{'DELIVERED' if delivered else 'NOT DELIVERED'} cost=${out['cost_usd']:.2f} "
                      f"turns={out['turns']} wall={out['wall_s'] / 60:.1f} min"
                      + ("" if delivered else " -- " + "; ".join(problems)[:300]))
        self.log.close()
        return out


class Conversation(Run):
    """The watch window's chat: one message is one turn, resumed on the same session next time, with no delivery
    fix-ups. Its own state (build/chat_state.json), saved api conversation and log, so a headless run never shares
    its session. The budget is the workspace runner's, counted across the conversation."""
    STATE, MESSAGES, LOG = CHAT_STATE_FILE, CHAT_MESSAGES_FILE, "chat.jsonl"
    LOGIN_OK = True

    def __init__(self, project, settings: Settings, ws=None, listener=None, **kw):
        super().__init__(project, None, settings, ws, out=kw.pop("out", None) or _Discard(), **kw)
        self.log.listener = listener

    def sdk_append(self) -> str:
        return chat_system(self.project, self.ws)

    def api_system(self) -> str:
        return "\n".join([chat_system(self.project, self.ws),
                          "Work only through your tools; there is no shell. Answering without a tool call ends your "
                          "turn: do that once the person's message is dealt with.",
                          f"Today is {datetime.now():%Y-%m-%d}."])

    def cli_role(self) -> str:
        media = "speak, take, draw_many, sound" if story_group(self.ws) else \
            "import_asset downloads and copies files, capture screenshots pages"
        return (chat_system(self.project, self.ws) + f"\nMake media with the reelsmith tools ({media}); build/, out/ "
                "and .history/ are theirs.")

    def restart_prompt(self, prompt: str) -> str:
        return prompt if prompt.startswith("(reelsmith watch)") else \
            chat_intro(self.project, story_group(self.ws)) + "\n\n" + prompt

    def same_session(self) -> str | None:
        """The session to resume: only one made on these settings (another engine or model starts a new one)."""
        st, s = self.state, self.settings
        if not st.get("session_id") or st.get("engine") != s.engine or (st.get("model") or "") != (s.model or ""):
            return None
        if self.api and st.get("provider") != s.provider:
            return None
        if not self.api and not self.cli and st.get("backend") != self.backend.name:
            return None
        return st["session_id"]

    async def turn(self, message: str, context: dict | None = None) -> dict:
        """One turn. The row says how it ended: refused (the budget), aborted (STOPPED when stopped), error."""
        self.started = time.monotonic()          # max_minutes holds per turn: a conversation lasts as long as it likes
        if self.state.get("inflight"):
            self.settle_inflight()
        s = self.settings
        if self.spent() >= s.budget_usd - BUDGET_RESERVE:
            self.log.close()
            return {"refused": "budget", "cost_usd": 0.0, "spent_usd": self.spent(), "budget_usd": s.budget_usd,
                    "turns": 0}
        resume = self.same_session()
        line = context_line(context)
        prompt = (line + "\n" if line else "") + message.strip()
        if not resume:
            prompt = chat_intro(self.project, story_group(self.ws)) + "\n\n" + prompt
            self.save(session_id=None, engine=s.engine, provider=s.provider, model=s.model,
                      backend=None if self.api or self.cli else self.backend.name, started_at=now_iso())
        try:
            row = await self.session(prompt, "chat", resume)
        except WorkspaceError as exc:
            row = {"session_id": None, "error": str(exc), "aborted": None, "turns": 0, "cost_usd": 0.0}
        finally:
            self.log.close()
        moved = guard.check_workspace(self.scope())
        if moved:
            row["error"] = moved
        self.save(status="stopped" if row.get("aborted") == STOPPED else "idle")
        row.update(spent_usd=self.spent(), budget_usd=s.budget_usd)
        if self.spent() >= s.budget_usd - BUDGET_RESERVE:
            row["budget_used_up"] = True
        return row


class _Discard:
    """The console of a conversation: the window shows its steps."""

    def write(self, text):
        return len(text)

    def flush(self):
        pass


def run(project, brief: str | None = None, model: str | None = None, budget_usd: float | None = None,
        max_minutes: float | None = None, query_fn=None, fresh: bool = False, max_turns: int | None = None,
        out=None, backend: str | None = None, engine: str | None = None, provider: str | None = None,
        client_factory=None, tools_factory=None, effort: str | None = None) -> dict:
    root = project_root(project)
    if not (root / PROJECT_FILE).is_file():
        raise WorkspaceError(f"no project at {root} ({PROJECT_FILE} missing): create it with `reelsmith new`")
    hidden = guard.shadowed_workspace(root)
    if hidden is not None:              # e.g. left by an earlier codex or dsh session, whose sandbox writes the project
        raise WorkspaceError(f"{root / 'workspace.json'} hides the workspace at {hidden}: a run takes the settings, "
                             f"rules, keys and budget of its project's workspace. Move what you need into "
                             f"{hidden / 'workspace.json'} and delete it (or move the project out of {hidden})")
    ws = find_workspace(root)
    settings = settings_for(ws, model, budget_usd, max_minutes, max_turns, backend, engine, provider, effort)
    return asyncio.run(Run(root, brief, settings, ws, query_fn=query_fn, fresh=fresh, out=out,
                           client_factory=client_factory, tools_factory=tools_factory).go())


def parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="reelsmith run", description="Let an agent make the film in a project.")
    ap.add_argument("project", help="the project folder (reelsmith new makes one)")
    ap.add_argument("--brief", help="what the film is about; needed unless an unfinished run resumes")
    ap.add_argument("--engine", choices=ENGINES,
                    help="api: reelsmith's own loop over an OpenAI-compatible API (default); agent-sdk: a Claude "
                         "Agent SDK session; codex: the Codex CLI's `codex exec`; dsh: DeepSeek Harness headless; or "
                         "workspace.json runner.engine")
    ap.add_argument("--provider", choices=list(providers.PROVIDERS),
                    help=f"api engine: who serves the model; default {DEFAULTS['provider']} or workspace.json "
                         "runner.provider")
    ap.add_argument("--backend", choices=sorted(backends.BACKENDS),
                    help="agent-sdk engine: who serves the model; default anthropic or workspace.json runner.backend")
    ap.add_argument("--model", help="default " + ", ".join(
        [f"{p.default_model} ({p.name})" for p in providers.PROVIDERS.values() if p.default_model]
        + [f"{b.model} (agent-sdk {b.name})" for b in backends.BACKENDS.values()]
        + ["Codex's own (codex)", f"{cli_engines.DSH_DEFAULT_MODEL} (dsh)"]) + ", or workspace.json runner.model")
    ap.add_argument("--effort", help="agent-sdk, codex and dsh engines: the model's effort (or workspace.json "
                                     "runner.effort)")
    ap.add_argument("--budget-usd", type=float, help="cap on this run's model spend")
    ap.add_argument("--max-minutes", type=float, help="wall-clock cap for this process")
    ap.add_argument("--max-turns", type=int, help="turn cap per session")
    ap.add_argument("--fresh", action="store_true", help="ignore an unfinished run and start a new session")
    return ap


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    try:
        report = run(args.project, args.brief, args.model, args.budget_usd, args.max_minutes, fresh=args.fresh,
                     max_turns=args.max_turns, backend=args.backend, engine=args.engine, provider=args.provider,
                     effort=args.effort)
    except WorkspaceError as exc:
        print(f"reelsmith run: {exc}", file=sys.stderr)
        return 2
    return 0 if report["delivered"] else 1


if __name__ == "__main__":
    sys.exit(main())

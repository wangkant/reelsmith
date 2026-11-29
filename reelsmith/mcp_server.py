"""MCP server: every reelsmith tool for Claude Code, Codex, DeepSeek Harness, Cursor, the runner or any MCP client.

Each tool is tools.py's function as is: same parameters, its docstring as the description, its text as the result
(flagged is_error when the call failed or found blocking problems). stdio by default; `--http` serves streamable HTTP
on a loopback address, or on any address with --allow-remote and a bearer token.
"""
import argparse
import hmac
import inspect
import ipaddress
import json
import os
import sys
from pathlib import Path

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import CallToolResult, TextContent
from pydantic import ValidationError

from . import __version__, tools

INSTRUCTIONS = """reelsmith is your video editing app: you edit an NLE-style project (tracks, clips, keyframes, text,
shapes, components) with edit; reelsmith renders, measures layout and enforces delivery. Any canvas, any language;
no fixed order and no template. Start with notes and manual (once; manual(project) adds the playbook of the
project's platform: Douyin, Bilibili, YouTube...). Every tool takes `project` = the folder holding
project.json (new_project makes one, with a profile and a locale). To edit footage, import_asset it and look first
(probe, frames, scenes, silences, transcribe), then cut with ripple_delete and trim_clip at "src:<clip>@<seconds>"
Times. To make a film from a script, gather assets with speak, capture, draw, animate and import_asset. Loop: edit
-> check -> preview (look at the stills; sweep=true measures the whole film's layout as render would) -> fix ->
render -> review; render(draft=true) is a quick look at a stretch as video, export_captions writes .srt/.vtt.
speak, animate and transcribe cost money and draw spends Codex tries: they estimate first and refuse over budget.
When the presets and the kit fall short, write components and equip yourself: add_package brings npm libraries in,
run_script runs a sandboxed Node script of yours that makes files (manual: Bring your own tools).
Failures come back as text that says what to do."""

ROOT = Path(__file__).resolve().parent.parent
TOKEN_ENV = "REELSMITH_MCP_TOKEN"
GUARD_ENV = "REELSMITH_GUARD_PROJECT"
DEFAULT_PORT = 8765
MIN_TOKEN = 16
LOOPBACK_HOSTS = ("127.0.0.1", "localhost", "[::1]")
JSON_KINDS = {"array": "a list", "object": "an object", "string": "a string", "number": "a number",
              "integer": "a whole number", "boolean": "true or false"}


def _kinds(schema: dict) -> str:
    kinds = list(dict.fromkeys(JSON_KINDS[s["type"]] for s in schema.get("anyOf", [schema])
                               if s.get("type") in JSON_KINDS))
    return ", ".join(kinds[:-1]) + " or " + kinds[-1] if len(kinds) > 1 else (kinds or ["another value"])[0]


def argument_text(name: str, arguments: dict, exc: ValidationError, schema: dict) -> str:
    """A schema rejection as a sentence per argument, instead of pydantic's report."""
    props, rows = schema.get("properties") or {}, {}
    for err in exc.errors():
        field = str(err["loc"][0]) if err["loc"] else "arguments"
        if field in rows:
            continue
        if err["type"] == "missing":
            rows[field] = f"{field} is required"
        else:
            got = json.dumps(arguments.get(field), ensure_ascii=False, default=str)
            rows[field] = f"{field} takes {_kinds(props.get(field, {}))}, not {got[:80]}"
    return f"{name} was not run: " + "; ".join(rows.values()) + ". Fix the arguments and call it again."


class Server(MCPServer):
    async def call_tool(self, name, arguments, context=None):
        try:
            return await super().call_tool(name, arguments, context)
        except ToolError as exc:
            if not isinstance(exc.__cause__, ValidationError):
                raise
            schema = next((t.input_schema for t in await self.list_tools() if t.name == name), {})
            raise ToolError(argument_text(name, arguments, exc.__cause__, schema)) from exc.__cause__


mcp = Server("reelsmith", instructions=INSTRUCTIONS, version=__version__)


def guard_scope():
    """With REELSMITH_GUARD_PROJECT set (the runner's codex and dsh engines), every call is held to that project, its
    workspace and the runner guard's rules for paths and URLs, as on the other engines."""
    project = os.environ.get(GUARD_ENV)
    if not project:
        return None
    from . import guard
    from .workspace import WORKSPACE_FILE, Workspace, find_workspace, project_root
    root = project_root(project)
    # the runner sets REELSMITH_ROOT to the workspace it started with: a workspace.json the agent wrote into the
    # project since then (its sandbox may write there) must not become a later session's workspace
    fence = os.environ.get("REELSMITH_ROOT")
    home = Path(fence).expanduser().resolve() if fence else None
    if home is not None and (home == root or home in root.parents) and (home / WORKSPACE_FILE).is_file():
        ws = Workspace.load(home)
    else:
        ws = find_workspace(root)
    return guard.scope_for(root, ws, extra_read=[ROOT / "docs", ROOT / "renderer" / "src"])


GUARD = guard_scope()


def _refusal(kwargs: dict) -> str:
    if GUARD is None:
        return ""
    from . import guard
    try:
        return guard.check_mcp(kwargs, GUARD)
    except Exception as exc:  # noqa: BLE001 - fail closed, like the runner's hook
        return f"The guard failed on this call ({type(exc).__name__}): try another way."


def _expose(fn) -> None:
    """Register `fn` under its own name with its own signature and docstring; results become text content."""
    def call(**kwargs) -> CallToolResult:
        why = _refusal(kwargs)
        if why:
            return CallToolResult(content=[TextContent(type="text", text=f"Refused by the run's guard: {why}")],
                                  is_error=True)
        result = fn(**kwargs)
        return CallToolResult(content=[TextContent(type="text", text=str(result))],
                              is_error=not getattr(result, "ok", True))

    call.__signature__ = inspect.signature(fn).replace(return_annotation=CallToolResult)
    call.__name__ = call.__qualname__ = fn.__name__
    mcp.add_tool(call, name=fn.__name__, description=inspect.cleandoc(fn.__doc__ or fn.__name__))


EXPOSED: dict = {}


def select(group: str) -> None:
    """Serve exactly the tools of `group` ("all" or "story")."""
    want = tools.tools_for(group)
    for name in [n for n in EXPOSED if n not in want or EXPOSED[n] is not want[n]]:
        mcp.remove_tool(name)
        EXPOSED.pop(name)
    for name, fn in want.items():
        if name not in EXPOSED:
            _expose(fn)
            EXPOSED[name] = fn


try:
    select(tools.group_name())
except ValueError as _exc:      # a wrong REELSMITH_TOOLS: serve everything and say so
    print(f"reelsmith mcp: {_exc}; serving all tools", file=sys.stderr)
    select("all")


# ------------------------------------------------------------------ HTTP
def loopback(host: str) -> bool:
    if str(host).strip().lower() == "localhost":
        return True
    try:
        return ipaddress.ip_address(str(host).strip("[]")).is_loopback
    except ValueError:
        return False


class BearerAuth:
    """ASGI wrapper: every HTTP request must carry `Authorization: Bearer <token>`."""

    def __init__(self, app, token: str):
        self.app, self.expected = app, b"Bearer " + token.encode("utf-8")

    async def __call__(self, scope, receive, send):
        if scope.get("type") == "http":
            got = dict(scope.get("headers") or []).get(b"authorization", b"")
            if not hmac.compare_digest(got, self.expected):
                await send({"type": "http.response.start", "status": 401,
                            "headers": [(b"content-type", b"application/json"), (b"www-authenticate", b"Bearer")]})
                await send({"type": "http.response.body", "body": b'{"error": "a bearer token is required"}'})
                return
        await self.app(scope, receive, send)


def _host_header(host: str) -> str:
    """host as a browser writes it in a Host header: lower case, an IPv6 address compressed and in brackets."""
    name = str(host).strip().strip("[]").lower()
    try:
        ip = ipaddress.ip_address(name)
    except ValueError:
        return name
    return f"[{ip.compressed}]" if ip.version == 6 else ip.compressed


def rebinding_guard(host: str) -> TransportSecuritySettings | None:
    """Host and Origin checks for a loopback bind. The SDK applies its own only to the exact strings 127.0.0.1,
    localhost and ::1, which would leave 127.0.0.2 or LOCALHOST open to a DNS-rebinding page."""
    if not loopback(host):
        return None
    names = list(dict.fromkeys([_host_header(host), *LOOPBACK_HOSTS]))
    return TransportSecuritySettings(enable_dns_rebinding_protection=True,
                                     allowed_hosts=[n + port for n in names for port in ("", ":*")],
                                     allowed_origins=[f"http://{n}{port}" for n in names for port in ("", ":*")])


def http_app(host: str, token: str = ""):
    """The streamable HTTP app at /mcp, with DNS-rebinding protection on any loopback host."""
    app = mcp.streamable_http_app(host=host, transport_security=rebinding_guard(host))
    return BearerAuth(app, token) if token else app


def check_http(host: str, allow_remote: bool, token: str, token_env: str = TOKEN_ENV, root: str | None = None) -> str:
    """'' when serving on host is allowed, else why not. A remote bind needs a token and a root folder."""
    if loopback(host):
        return ""
    if not allow_remote:
        return (f"{host} is not a loopback address: the tools read and write files on this machine, so bind "
                "127.0.0.1 (the default), or pass --allow-remote with a bearer token and --root")
    if len(token) < MIN_TOKEN:
        return (f"--allow-remote needs a bearer token of at least {MIN_TOKEN} characters in ${token_env}; clients "
                "send it as `Authorization: Bearer <token>`")
    if not root or not Path(root).expanduser().is_dir():
        return ("--allow-remote needs --root (or REELSMITH_ROOT), an existing folder: remote callers may only reach "
                "projects and imports inside it")
    return ""


def serve_http(host: str = "127.0.0.1", port: int = DEFAULT_PORT, allow_remote: bool = False,
               token_env: str = TOKEN_ENV) -> int:
    token = os.environ.get(token_env) or ""
    why = check_http(host, allow_remote, token, token_env, os.environ.get("REELSMITH_ROOT"))
    if why:
        print(f"reelsmith mcp: {why}", file=sys.stderr)
        return 2
    import uvicorn
    shown = f"[{host}]" if ":" in host else host
    print(f"reelsmith MCP server: http://{shown}:{port}/mcp" + (" (bearer token required)" if token else ""),
          file=sys.stderr, flush=True)
    if not loopback(host):
        print("reelsmith mcp: this is plain HTTP: the token and every call cross the network in the clear. Serve it "
              "behind TLS (a reverse proxy) on a network you trust.", file=sys.stderr, flush=True)
    uvicorn.run(http_app(host, token), host=host, port=port, log_level="warning")
    return 0


def parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="reelsmith mcp", description="Serve the reelsmith tools over MCP: stdio by "
                                 "default, or streamable HTTP with --http.")
    ap.add_argument("--http", action="store_true", help="serve streamable HTTP at http://HOST:PORT/mcp")
    ap.add_argument("--host", default="127.0.0.1", help="the address to bind (default 127.0.0.1)")
    ap.add_argument("--port", type=int, default=DEFAULT_PORT, help=f"the port (default {DEFAULT_PORT})")
    ap.add_argument("--allow-remote", action="store_true",
                    help=f"allow a non-loopback --host; requires a bearer token in ${TOKEN_ENV} (or --token-env) "
                         "and --root")
    ap.add_argument("--token-env", default=TOKEN_ENV,
                    help="the environment variable holding the bearer token; when it is set, every request needs it")
    ap.add_argument("--root", help="set REELSMITH_ROOT: the tools refuse projects and imports outside this folder")
    ap.add_argument("--tools", help=f"the tool group to serve: {', '.join(tools.GROUPS)} (default: "
                                    f"${tools.GROUP_ENV}, else all)")
    return ap


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(sys.argv[1:] if argv is None else argv)
    if args.root:
        root = Path(args.root).expanduser().resolve()
        if not root.is_dir():
            print(f"reelsmith mcp: --root {root} is not a folder", file=sys.stderr)
            return 2
        os.environ["REELSMITH_ROOT"] = str(root)
    if args.tools:
        try:
            select(tools.group_name(args.tools))
        except ValueError as exc:
            print(f"reelsmith mcp: --tools: {exc}", file=sys.stderr)
            return 2
        os.environ[tools.GROUP_ENV] = args.tools.strip().lower()
    if not args.http:
        if args.allow_remote or args.host != "127.0.0.1" or args.port != DEFAULT_PORT:
            print("reelsmith mcp: --host, --port and --allow-remote go with --http", file=sys.stderr)
            return 2
        mcp.run("stdio")
        return 0
    return serve_http(args.host, args.port, args.allow_remote, args.token_env)


if __name__ == "__main__":
    sys.exit(main())

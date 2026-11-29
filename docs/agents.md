# reelsmith with coding agents

reelsmith is a Claude Code plugin: an MCP server whose tools edit, preview and render a film, and a skill that
tells the agent how to use them. The full contract of the tools is [manual.md](manual.md), which `manual(project)`
follows with the project's platform playbook from [platforms/](platforms/); drawn story films have their own manual,
[story.md](story.md); the full reference is [editor-spec.md](editor-spec.md) (the tools and transports in section
10, the runner in section 11).

To have an agent install and check reelsmith by itself, point it at [setup-for-agents.md](setup-for-agents.md).

## Claude Code

```text
/plugin marketplace add wangkant/reelsmith
/plugin install reelsmith@reelsmith
```

- The plugin starts its MCP server with `uv run` on the plugin folder, so the Python side installs itself on the
  first start; the machine needs uv, Node.js 20+ and ffmpeg. The renderer's Node packages are installed once per
  plugin version: `npm ci` in the plugin's `renderer/` folder (the skill gives the exact command).
- Tool results carry the pictures they name (stills, contact sheets, drawings, a render's watch sheets) as images,
  sheets first and at most six per result, so the session sees them without opening files; the rest are named for
  Read. `REELSMITH_MCP_IMAGES` sets that number (0-20; 0 sends none).
- `render` can run for many minutes in one call: raise `MCP_TOOL_TIMEOUT` (milliseconds) if its calls time out.
- To serve only the tools for drawn story films, set `REELSMITH_TOOLS=story` in the environment Claude Code starts
  in, or `"tools": "story"` in the workspace's `workspace.json`.

## The skill

`skills/reelsmith/SKILL.md` (the Agent Skills format) tells an agent what reelsmith is (an editor it drives, not a
text-to-video model), when to use it (any request to make or edit a video), the story workflow first, then the
editor's loop (manual, notes, new project, assets, edit, preview, check, render) and the rules that save a render.
It is short and sends the agent to the `manual` tool for the contract.

## Other MCP clients

Any MCP-capable agent can use the same server: install a checkout (`pip install -e`, see
[setup-for-agents.md](setup-for-agents.md)) and point the client at `reelsmith-mcp` over stdio.

- **stdio:** `reelsmith-mcp`, `reelsmith mcp` or `python -m reelsmith.mcp_server`.
- **HTTP:** `reelsmith mcp --http` serves streamable HTTP at `http://127.0.0.1:8765/mcp` (`--host`, `--port`). It
  binds loopback addresses only; `--allow-remote` takes any address and needs a bearer token of at least 16
  characters in `REELSMITH_MCP_TOKEN` (or the variable `--token-env` names), which clients send as
  `Authorization: Bearer <token>`, and `--root <folder>` (or `REELSMITH_ROOT`) to fence the projects remote callers
  reach. It is plain HTTP: put a remote bind behind TLS (a reverse proxy) on a network you trust. While the token
  variable is set, loopback requests need the token too.

## Headless runs

`reelsmith run <project> --brief "..."` makes one film with no client attached, on reelsmith's own agent loop over
any OpenAI-compatible API (OpenRouter by default, DeepSeek, OpenAI or a custom endpoint). It gets the same tools with
their pictures, file and web tools fenced by a guard, delivery checks and fix-up sessions, and an interrupted run
resumes its own session. Section 11 of [editor-spec.md](editor-spec.md) has the settings and how spend is counted.

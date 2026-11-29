<h1 align="center">reelsmith</h1>

<p align="center">
  <b>A video editing harness for AI coding agents, packaged as a Claude Code plugin.</b><br>
  The agent edits a timeline, inspects its own rendered frames,<br>
  and delivers a film only after it passes layout, loudness and delivery checks.
</p>

<p align="center">
  <a href="docs/media/sea.mp4"><img src="docs/media/sea.webp" width="720" alt="Moments from a 30-second explainer on why the sea is salty: a title over aerial footage of a river delta, a sentence highlighted on a NOAA page, a step-by-step scene over a sunset sea, a number counting up to 35 g"></a>
</p>

<p align="center"><sub>
  Produced by a coding agent with reelsmith: script, narration, pictures, evidence capture, edit and render.<br>
  <a href="docs/media/sea.mp4">Watch with sound</a> · <a href="examples/sea">Project files</a>
</sub></p>

A language model can write a script and invoke a renderer, but it cannot see the result: a title that runs off the
frame, a caption over a face, a cut that lands mid-word. reelsmith gives the agent an editor rather than a pipeline.
The agent builds the film from footage, pictures, narration and React components, or writes a drawn story film as
one `story.json`; reelsmith keeps every edit valid and undoable, renders it with Remotion, measures the text on
rendered frames, masters the loudness and enforces the delivery rules. Every tool result that names pictures carries
them as images, so the agent looks at its stills, drawings and render sheets as it works.

<p align="center">
  <img src="docs/media/preview.webp" width="100%" alt="A contact sheet of eight stills from the film with the safe area outlined; in the seventh, a number card is cut off by the right edge">
</p>

## Installation

Requirements: [uv](https://docs.astral.sh/uv/), Node.js 20+ and ffmpeg on `PATH`. In Claude Code:

```text
/plugin marketplace add wangkant/reelsmith
/plugin install reelsmith@reelsmith
```

The plugin's MCP server starts with `uv run`, which installs the Python side on its first start. The renderer's
Node packages are installed once per plugin version, in the plugin's `renderer/` folder:

```sh
npm ci && npx remotion browser ensure
```

The reelsmith skill gives the agent this command with the plugin folder filled in, and the agent can run it for you.

## Installation by a coding agent

Paste the following into Claude Code or another coding agent:

```text
Read https://raw.githubusercontent.com/wangkant/reelsmith/main/docs/setup-for-agents.md and set up reelsmith for me.
```

The agent asks before installing any system tool, checks the machine with `reelsmith doctor` and renders a test film
without a paid call.

## A first film

1. Start Claude Code in a folder for your films (a workspace: copy [examples/workspace](examples/workspace) there for
   shared settings, rules, keys and notes).
2. Ask for the film: *"Make a 40-second drawn story, vertical, about why bread rises"* or *"Cut ~/videos/talk.mp4 to
   its best 90 seconds, remove the pauses and add English captions"*.
3. The agent writes the story or edits the timeline, looks at every preview, and renders `out/film.mp4` once it
   passes the checks; captions also come out as `.srt` and `.vtt`.

## Tool groups

| Group | Tools |
|---|---|
| `all` (default) | The full editor: project, edit and undo, describe, check, preview, render, review, captions; footage tools (probe, frames, scenes, silences, transcribe); assets (speak, capture, draw, animate, tween, parallax, sound, import); the workspace stock (stock, take, keep); notes, components, packages and scripts; and the `story` tool. |
| `story` | Only what a drawn story film needs: the `story` tool with manual, new project, speak, stock, take, draw_many, sound, preview, check, render, notes and note. See [docs/story.md](docs/story.md). |

Choose the group with `REELSMITH_TOOLS=story`, `"tools": "story"` in workspace.json, or `reelsmith mcp --tools story`.

## Optional services

Editing, previews, checks and rendering run locally at no cost. `speak` (narration) and `animate` (image-to-video)
need an [OpenRouter](https://openrouter.ai) key, `draw` the signed-in [Codex CLI](https://github.com/openai/codex),
and `transcribe` an OpenAI-compatible endpoint or the local faster-whisper extra. Keys live in the workspace `.env`.
Paid calls are estimated first and refused above `budget.per_project_usd` (default $1) or below the account floor
`budget.min_balance_usd` (default $5).

## Headless use

Without a coding agent, `reelsmith run <project> --brief "..."` makes one film on reelsmith's own agent loop over
any OpenAI-compatible API (OpenRouter by default, `--provider deepseek|openai|custom`). Other MCP clients start the
same server with `reelsmith-mcp` from a checkout (`pip install -e .`); see [docs/agents.md](docs/agents.md).

## Documentation

- [docs/story.md](docs/story.md): making a drawn story film.
- [docs/manual.md](docs/manual.md): the editor manual, as returned by the `manual` tool.
- [docs/platforms/](docs/platforms/): the platform playbooks.
- [docs/editor-spec.md](docs/editor-spec.md): the full reference.
- [docs/agents.md](docs/agents.md): the plugin, other MCP clients and headless runs.
- [docs/kit.md](docs/kit.md): `@reelsmith/kit`, for writing components.

## Development

```sh
pip install -e ".[dev]" && pytest
cd renderer && npm run typecheck && node test/selftest.mjs && node test/stage.test.mjs && cd ..
claude plugin validate .
```

## License

reelsmith is open source under the [Apache License 2.0](LICENSE): it may be used, modified and shared, for
commercial purposes too. Releases published before 10 November 2026 were made under the MIT license, and those
from then until 18 November 2026 under the PolyForm Noncommercial License 1.0.0.

The renderer depends on [Remotion](https://www.remotion.dev), which has its own license: free for individuals and
small teams, with a company license required for larger organisations (https://www.remotion.dev/license). The
bundled Smiley Sans font is under the SIL Open Font License
([renderer/src/fonts/SmileySans-OFL.txt](renderer/src/fonts/SmileySans-OFL.txt)).

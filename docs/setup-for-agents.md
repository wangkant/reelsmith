# Set up reelsmith: a guide for AI coding agents

You are a coding agent and the user asked you to set up reelsmith for them. Follow the steps in order; it takes a few
minutes plus downloads. Every command is given for Windows PowerShell and for macOS/Linux bash.

**What reelsmith is.** A video editing harness for coding agents: a Python package with an MCP server and a CLI, a
Remotion renderer (Node.js) and ffmpeg. The agent edits a timeline (or writes a drawn story film as `story.json`)
with tools, looks at the pictures each result carries, and renders through checks that refuse a broken film.

**Two ways in.**

- **Claude Code:** reelsmith is a plugin. Its MCP server starts with `uv`, which installs the Python side by itself;
  you install the renderer's Node packages once. Steps 1, 2, 4, 5 and 6.
- **Any other MCP client, or headless runs (`reelsmith run`):** a checkout with its own `.venv`. Steps 1, 3, 4, 5
  and 6; the client then starts `reelsmith-mcp` from that `.venv` over stdio.

## Rules

1. Ask the user only for: where to put the workspace (suggest `~/studio` for `<workspace>`; for the second way also
   `~/reelsmith` for `<install>`), which agent they use if you cannot tell which one you are, and whether you may
   install missing system tools. Ask these in one message at the start; decide everything else yourself, except the
   changes rule 3 lists.
2. Never ask the user to paste an API key into the chat, and never print a key's value (no `cat .env`, no echoing
   a key variable). Keys are optional; the user writes them into `<workspace>/.env` themselves.
3. Do not install system software (Python, uv, Node.js, ffmpeg, Git, Homebrew, browsers), install anything globally
   (`npm install -g`), add a plugin or change the user's `PATH` or shell startup files without the user's yes.
   Packages inside the plugin folder, `<install>/.venv` and `<install>/renderer` are part of the setup the user
   asked for. Sign-ins (`codex login`) are the user's to do.
4. When a command fails, stop and report it: the command, the last 20 lines of its output, what you think is wrong
   and the fix you propose. Do not loop on guesses.
5. Write every folder as an absolute path in every command. Each of your commands may run in a fresh shell, so
   variables, `cd` and an activated venv may not carry over.
6. Git, uv, pip and npm need the network. If your sandbox blocks it, ask for permission to run those commands.
7. A `sudo` command that asks for a password is the user's to run: give it to them to paste in their terminal.

## 1. Look at the machine

PowerShell:

```powershell
$PSVersionTable.PSVersion.ToString(); [Environment]::OSVersion.VersionString
Get-Command python, py, uv, node, npm, ffmpeg, ffprobe, git, winget -ErrorAction SilentlyContinue | ForEach-Object { "$($_.Name)  $($_.Source)" }
uv --version; node --version
```

bash:

```bash
uname -sm; echo "$SHELL"
for t in python3 uv node npm ffmpeg ffprobe git brew apt-get dnf pacman; do printf '%-8s %s\n' "$t" "$(command -v $t)"; done
uv --version; node --version
```

Both ways need Node.js 20+ and ffmpeg with ffprobe. The plugin needs uv (it fetches a Python 3.10+ itself when the
machine has none); a checkout needs Python 3.10+ and Git. If anything is missing or too old, list it for the user,
ask once (rule 3), then install it:

| tool | Windows (winget) | macOS (Homebrew) | Debian/Ubuntu (apt) |
|---|---|---|---|
| uv | `winget install -e --id astral-sh.uv` | `brew install uv` | `curl -LsSf https://astral.sh/uv/install.sh \| sh` |
| Node.js | `winget install -e --id OpenJS.NodeJS.LTS` | `brew install node` | `curl -fsSL https://deb.nodesource.com/setup_22.x \| sudo -E bash - && sudo apt-get install -y nodejs` |
| ffmpeg | `winget install -e --id Gyan.FFmpeg` | `brew install ffmpeg` | `sudo apt-get install -y ffmpeg` |
| Python | `winget install -e --id Python.Python.3.12` | `brew install python@3.12` | `sudo apt-get install -y python3 python3-venv python3-pip` |
| Git | `winget install -e --id Git.Git` | `brew install git` | `sudo apt-get install -y git` |

- winget asks to accept the package and source agreements: add `--accept-package-agreements
  --accept-source-agreements` once the user has said yes to the install. A new install is not on your shell's
  `PATH` until the agent restarts; until then start each PowerShell command with:

  ```powershell
  $env:Path = [Environment]::GetEnvironmentVariable("Path", "Machine") + ";" + [Environment]::GetEnvironmentVariable("Path", "User")
  ```

- macOS without Homebrew: ask the user to install it from https://brew.sh (it needs their password).
- On Windows, a `python` that prints nothing or opens the Microsoft Store is a stub: use `py -3` if it exists.
- Debian 12 and Ubuntu 24.04 ship Node.js 18, hence NodeSource.

## 2. Claude Code: add the plugin

With the user's yes, add the marketplace and install the plugin from a shell (or the user types
`/plugin marketplace add wangkant/reelsmith` and `/plugin install reelsmith@reelsmith` in Claude Code):

```bash
claude plugin marketplace add wangkant/reelsmith
claude plugin install reelsmith@reelsmith
```

The plugin lives in Claude Code's plugin cache, under `~/.claude/plugins/cache/`; call that folder `<plugin>` (the
folder holding `.claude-plugin/plugin.json`; the reelsmith skill's first commands carry it filled in). Its Python
environment goes to `<data>/venv`, where `<data>` is `~/.claude/plugins/data/reelsmith-reelsmith`. Install the
renderer's packages and Remotion's browser:

PowerShell:

```powershell
Set-Location -LiteralPath "<plugin>\renderer" -ErrorAction Stop; npm.cmd ci; npx.cmd remotion browser ensure
```

bash:

```bash
cd "<plugin>/renderer" && npm ci && npx remotion browser ensure
```

- `npm.cmd` because PowerShell's execution policy often blocks `npm.ps1`; `npx.cmd` likewise.
- `npm ci` ends with audit, funding and "new major version of npm" notices: ignore them. Do not run `npm audit fix`
  (it rewrites the lock file) or upgrade npm (a global change).
- A plugin update moves `<plugin>`: run this step again in the new folder.

From here on, `reelsmith` means the plugin's own command, run through uv:

- Windows: `$env:UV_PROJECT_ENVIRONMENT = "<data>\venv"; uv run --project "<plugin>" reelsmith`
- macOS/Linux: `UV_PROJECT_ENVIRONMENT="<data>/venv" uv run --project "<plugin>" reelsmith`

Go on with step 4.

## 3. Other MCP clients and headless runs: a checkout

```bash
git clone https://github.com/wangkant/reelsmith "<install>"
```

If `<install>` already holds a reelsmith checkout, update it instead (see Update, below). If it exists, is not
empty and holds something else, ask the user for another folder; never clear it.

PowerShell (use `py -3` for `python` if step 1 found the stub):

```powershell
python -m venv "<install>\.venv"
& "<install>\.venv\Scripts\python.exe" -m pip install --upgrade pip
& "<install>\.venv\Scripts\python.exe" -m pip install -e "<install>[capture,web]"
npm.cmd ci --prefix "<install>\renderer"
```

bash:

```bash
python3 -m venv "<install>/.venv"
"<install>/.venv/bin/python" -m pip install --upgrade pip
"<install>/.venv/bin/python" -m pip install -e "<install>[capture,web]"
npm ci --prefix "<install>/renderer"
```

- The extras: `capture` (screenshots of web pages as evidence; it drives Edge, Chrome or Playwright's Chromium) and
  `web` (keyless web search for headless runs). Add `transcribe` (faster-whisper, free local speech-to-text, a large
  download) only if the user wants it.
- Debian/Ubuntu: if `python3 -m venv` fails, the fix is `sudo apt-get install -y python3-venv` (rule 7).

From here on, `reelsmith` means the full path of the installed command:

- Windows: `& "<install>\.venv\Scripts\reelsmith.exe"`
- macOS/Linux: `"<install>/.venv/bin/reelsmith"`

The MCP client starts `<install>/.venv/bin/reelsmith-mcp` (Windows: `<install>\.venv\Scripts\reelsmith-mcp.exe`)
over stdio with no arguments; add it to the client's MCP settings under the name `reelsmith` with a tool timeout of an
hour (one render may take many minutes), and give the client `skills/reelsmith/SKILL.md` if it reads skills.

## 4. Check with doctor

```bash
reelsmith doctor --json
```

It checks the machine without spending anything or touching the network and prints one JSON object: `ok` (true
when every required check passes) and `checks`, each with `name`, `ok`, `required`, `detail`, `fix` (the exact command
for this OS) and `enables` (what an optional check unlocks). Exit status 0 means ready.

- For each check with `"required": true` and `"ok": false`, run its `fix` (asking first when it installs system
  software), then run doctor again. Repeat until `ok` is true.
- Optional checks (`remotion-browser`, `capture`, `codex`, `faster-whisper`, the `key:` rows, `uv`, `on-path`) never
  block. Note them for your report. If `capture` lacks only a browser, offer its fix (it downloads Playwright's
  Chromium) for users who want web screenshots. `remotion-browser` downloads itself on the first preview or render.
- `codex`'s fix is a global npm install (rule 3); after it the user runs `codex login` themselves (it opens a
  browser). When its fix is `codex login`, Codex is installed but not signed in: that is the user's to run too.
- `uv` matters for the plugin only, `on-path` for clients that start `reelsmith-mcp` by its bare name only; the
  latter's fix changes the user's `PATH`, so run it only if the user wants that and says yes.

## 5. Make a workspace

A workspace is the folder for the user's films: settings, rules, keys, a component library and the agent's notes,
with projects in `<workspace>/projects/<name>`. Copy the starter from `<plugin>` or `<install>` (written `<root>`):

PowerShell:

```powershell
New-Item -ItemType Directory -Force "<workspace>" | Out-Null; Copy-Item -Recurse -Force "<root>\examples\workspace\*" "<workspace>"
```

bash:

```bash
mkdir -p "<workspace>" && cp -R "<root>/examples/workspace/." "<workspace>/"
```

The starter is a landscape 1920x1080 canvas in English (`workspace.json`: set `"profile": "vertical"` or
`"locale": "zh-CN"` if the user asked for that), with no hard rules and one sample component.

Keys go in `<workspace>/.env` as `NAME=value` lines. All are optional; editing, previews, rendering, checks, the
footage tools, imports and `capture` need none:

| key | enables |
|---|---|
| `OPENROUTER_API_KEY` | `speak` (narration), `animate` (image-to-video) and the default provider of `reelsmith run` |
| `OPENAI_API_KEY` | `transcribe` through OpenAI (or install the `transcribe` extra and set `providers.transcribe.provider` to `"local"`) |
| `DEEPSEEK_API_KEY` | `reelsmith run <project> --provider deepseek` |
| `TAVILY_API_KEY` | web search in `reelsmith run` when the `web` extra is not installed |

`reelsmith run` makes films headless, without a coding agent; the last two keys serve it alone. Doctor's `key:`
rows list every key reelsmith reads, with what each enables. `draw` (pictures) uses the Codex CLI's own sign-in, not
a key. Write `<workspace>/.env` with your file tool, holding comments only, so the user can fill it in:

```text
# Optional keys for reelsmith. Add the value after =, save, and never paste it into a chat.
# OPENROUTER_API_KEY=
# OPENAI_API_KEY=
```

Then check the workspace (it is now a required check):

```bash
reelsmith doctor --json --workspace "<workspace>"
```

## 6. Smoke test (free)

```bash
reelsmith new "<workspace>/projects/hello"
```

Write `<workspace>/projects/hello/ops.json` with your file tool:

```json
[
  {"op": "add_track", "track": {"id": "v1", "kind": "visual", "clips": []}},
  {"op": "add_clip", "track": "v1", "clip": {"id": "hello", "type": "text", "text": "Hello from **reelsmith**",
    "start": 0, "dur": 3, "box": "safe", "style": {"size": 120, "align": "center", "valign": "middle"},
    "enter": {"preset": "rise", "dur": 0.5}}}
]
```

Then (forward slashes work on Windows too; keep the quotes around the `@` argument in PowerShell):

```bash
reelsmith edit "<workspace>/projects/hello" "@<workspace>/projects/hello/ops.json"
reelsmith preview "<workspace>/projects/hello" 1 2.5
```

`preview` prints PNG paths. The first preview or render bundles the renderer, so it can take a minute or two. Read
the 1.00 s still: it shows "Hello from reelsmith" centred on a dark canvas, "reelsmith" in red. Then render:

```bash
reelsmith render "<workspace>/projects/hello"
```

Its first line starts with `DELIVERED:` and gives the film's path (`<workspace>/projects/hello/out/film.mp4`),
length and format; stage times and notes follow. No step here calls a paid service.

## 7. Report to the user

Keep it short:

- Where things are: `<plugin>` or `<install>`, `<workspace>`, the test film.
- What works now (the doctor rows that pass), and what needs something: a key in `<workspace>/.env` (name which
  key enables which tool), the Codex CLI for `draw`, a browser for `capture`.
- Claude Code: restart it in `<workspace>` so the plugin's server starts (its first start installs the Python
  packages; if it times out, reconnect it with `/mcp`). Renders that time out can raise `MCP_TOOL_TIMEOUT`
  (milliseconds). Other clients: restart them too.
- A first request to try: "Make a 30-second drawn story about why bread rises" or "Cut my recording at
  ~/videos/talk.mp4 to its best 90 seconds and add captions".

## Update

Claude Code: `claude plugin marketplace update reelsmith`, then `claude plugin update reelsmith@reelsmith`; then
step 2's renderer packages in the new `<plugin>` folder. A checkout:

PowerShell:

```powershell
git -C "<install>" pull --ff-only
& "<install>\.venv\Scripts\python.exe" -m pip install -e "<install>[capture,web]"
git -C "<install>" diff --quiet ORIG_HEAD HEAD -- renderer/package-lock.json; if ($LASTEXITCODE -ne 0) { npm.cmd ci --prefix "<install>\renderer" }
```

bash:

```bash
git -C "<install>" pull --ff-only
"<install>/.venv/bin/python" -m pip install -e "<install>[capture,web]"
git -C "<install>" diff --quiet ORIG_HEAD HEAD -- renderer/package-lock.json || npm ci --prefix "<install>/renderer"
```

The last line reinstalls the renderer's packages only when the pull changed their lock file: `npm ci` empties
`renderer/node_modules`, Remotion's downloaded browser included, which the next preview then downloads again. Then
`reelsmith doctor --json --workspace "<workspace>"`.

## Undo

Claude Code: `claude plugin uninstall reelsmith@reelsmith` (it also deletes `<data>`), then
`claude plugin marketplace remove reelsmith`. A checkout: remove the server from the client's MCP settings and
delete `<install>`. Delete `<workspace>` only if the user says so: it holds their projects. System tools you
installed stay unless the user asks you to remove them.

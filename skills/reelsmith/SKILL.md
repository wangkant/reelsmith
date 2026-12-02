---
name: reelsmith
description: Make or edit a video with reelsmith, a video editing harness the agent drives through MCP tools (a timeline of tracks, clips, text and components, or a drawn story film written as story.json, that reelsmith renders and checks), not a text-to-video model. Use when the user asks for a narrated drawn or animated short, or to cut, trim, edit, caption, subtitle, narrate, re-time or render a video, film, recording, talk, vlog, short, reel, explainer, slideshow or YouTube video, to turn their footage or pictures into one, or mentions reelsmith, a project.json or a story.json.
---

# reelsmith

reelsmith is a video editing app you operate with its MCP tools. You decide the story, the cut, the words and the
pictures; reelsmith keeps the project valid, renders it with Remotion, measures where words land, masters the
loudness and refuses to deliver a broken film. Any canvas (landscape by default, vertical, square or custom) and
any language. Every result that names pictures (stills, contact sheets, drawings, the watch sheets of a render)
carries the first few as images (sheets first): look at them before the next call, and open the rest it names
with Read when they matter.

## Before the first film

1. The tools come from the plugin's `reelsmith` MCP server. If they are missing, `uv` is not on PATH or the
   server's first start (it installs its Python packages once) timed out: ask the user to install uv
   (https://docs.astral.sh/uv/) or to reconnect the server with `/mcp`.
2. The renderer needs its Node packages once per plugin version. If a preview or render fails because it cannot
   find `remotion`, or doctor's `renderer` check fails, ask the user, then run `cd "${CLAUDE_PLUGIN_ROOT}/renderer" && npm ci && npx remotion browser ensure` (a few hundred
   MB). Node.js 20+ and ffmpeg must be on PATH.
3. `UV_PROJECT_ENVIRONMENT="${CLAUDE_PLUGIN_DATA}/venv" uv run --extra capture --project "${CLAUDE_PLUGIN_ROOT}" reelsmith doctor`
   checks the machine and prints the fix for each missing piece. It is local and free.

## A drawn, narrated film (start here)

People drawn in key poses act out a narration. You write one file, `story.json`, with the `story` tool, which
checks every write and says what to write instead. The steps are in `${CLAUDE_PLUGIN_ROOT}/docs/story.md`; follow
them in order:

1. `new_project(project, profile?, locale?)`, then `notes(project)` and `stock(project)` for what exists.
2. Write the narration, one short sentence per line, and `speak` every line.
3. Plan each line: the set, who is there, a pose change on a word, what moves, when the picture cuts closer.
4. `story(project, "write", story={...})`: the cast with every planned pose, the sets, the props and the first
   scenes. Times are anchors on the narration (`"4"`, `"4:word"`, `"4.end"`), never frames.
5. Fix every problem the result lists with `story(project, "patch", scene={...})`.
6. `story(project, "plan")` lists what is not drawn yet as ready calls (`take`, `draw_many`): run them and look at
   every sheet.
7. Patch the remaining scenes, then `preview`, `check`, `render(draft=true)` and `render`. Look at the render's
   sheets, fix, render again, and `note` what you learned.

A film directed from a screenplay (`story(project, "direct", script={...})`) also asks you to look harder, and
each ask says exactly what to answer: before any drawing, the storyboard's two weakest lines (rewrite them or keep
them with a reason), and every line the tool's measures name (the lead alone too long, one picture over and over,
no bubble, mark or card where the narration has a thought, surprise or number, an ending that shows the opening
again, too many pictures with empty hands, one gesture over and over, a thing the line says lies or breaks while its
look stands whole): change each as its before/after shows (it is measured again, and "keep" does not answer it while it still
measures weak); once everything is drawn, the comparison sheets (a row per person, per thing, the places:
answer per row with the drawing id that differs or "same: <two things you checked>") and the weakest drawings, which
the tool draws again and shows before and after for you to pick; after the first render, the line sheets (every
picture beside its line and plan: answer per sheet with a picture id) and the weakest moments, changed before the
next render. Answers that do not point at an id, or are the same for every row, are refused. What code can measure
(clothes colour, see-through or doubled drawings, a thing's size against people) it mends (originals kept, `"undo"`
puts one back), draws again, or asks about by name; a pick never undoes a measured fault. A drawing whose head
reads far off the person's size makes render wait: draw it again once with the call the refusal gives, or answer
`story(project, "looked", answers={"<id>": "keep: <why>"})`. A long comparison comes in
parts of six sheets. The director also does some things itself, so do not write them by hand: a mark of the
right kind or a number card on cue words the screenplay left bare, two people framed close as a two-shot, a cut in
on someone held small beside a tall thing, and a slow push-in on a long shot. A bubble or a stamp it can only offer:
the storyboard lists where one would fit.

## Everything else: the editor

For the user's footage, a film from a script, components, or anything a story cannot say, call `manual(project)`
first: the full contract (the project format, the Time grammar, every edit op, the components, what blocks
delivery) and the playbook of the project's platform. When this skill and the manual disagree, the manual wins.

- **Their footage**: `import_asset` it, then look before you cut: `probe`, `frames`, `scenes`, `silences`,
  `transcribe` (every word with its time). Cut at source times, `"src:<clip>@<seconds>"`, with `ripple_delete` and
  `trim_clip`; captions follow the speech with a captions track whose `source` is `"clip:<id>"`.
- **A film from a script**: write `script.md`, `speak` the lines, `capture` a web page as evidence, `draw` a
  picture, `animate` a picture into a clip, `import_asset` music or pictures.
- `edit(project, ops)` applies a batch whole or not at all and `undo` reverts it; `describe` shows the timeline.
- The loop: `check`, `preview` the key moments (`sweep=true` measures the whole film as render does), fix, `render`.
- The profile (`new_project`) sets the canvas and the platform rules; the locale (BCP-47, default `en`) is the
  film's language.

## Rules

- Every tool takes `project`, the folder holding `project.json`: pass an absolute path. Tools never raise: an error
  result says what to fix, with clip ids and times.
- Look at the pictures before you render; your idea of the frame is not the frame.
- Words stay inside the profile's safe area and above its minimum size; `render` refuses text outside it, a mostly
  black film and whatever the profile forbids.
- speak, animate and transcribe cost money and draw spends limited tries: each estimates first and refuses over the
  budget. `speak` always takes every line (unchanged ones come from the cache, free).
- Keys live in the workspace `.env`, which the user writes; never ask for a key in the chat.
- `build/`, `out/` and `.history/` belong to reelsmith. Do what the user asked for (their footage, their length,
  their language); decide the rest yourself and write the reasons in `script.md` or a note.

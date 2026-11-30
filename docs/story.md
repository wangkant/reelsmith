# Making a drawn story film

You make a film in which drawn people act out a narration. You do not write code. You write one file,
`story.json`, and the `story` tool turns it into the film. It checks the file every time you write it and tells you
exactly what to change. Work through the steps in order. After every step, look at what you made: every tool result
shows its pictures; read them before the next call.

## 1. Read the workspace

Call `notes(p)` for the owner's rules and `stock(p)` for the drawings that already exist. Kept poses, sets and props
cost nothing to take. Note the look: it decides how everything is drawn, and you never change it.

## 2. Write the narration, then speak it

One sentence per line, short lines, 10 to 16 lines for a minute. Each line should give the picture something to do:
someone does something, something arrives, breaks, changes hands. Call `speak(p, lines)` with every line. From now
on every time in the film is a word of a line. If you change a line later, speak all lines again; the story follows
the new timing by itself, and the tool tells you which anchors no longer match.

## 3. Plan the story on paper

For each line decide: where it happens (the set), who is there, what each person does on which word, which objects
move, when the picture cuts closer. Plan at least one new pose for every line and never more than three seconds of
one pose. A person needs many poses: a lead in a one-minute film usually needs eight to twelve. Plan them now, so
they are drawn together.

## 4. Write the cast, sets and props, then the first scenes

Write `story.json` with `story(p, "write", story={...})`. Cast: each person's id, the name shown on screen, a
one-sentence `who` (age, time, place, clothes), and every pose you planned. Sets and props: their ids. Then write
the scenes. A scene starts on a line or on a word, and lasts until the next scene starts.

```json
{"story": 1,
 "cast": {"ann": {"name": "Ann", "role": "the baker", "who": "a baker in her thirties, white apron, red scarf",
                  "poses": ["think", "shrug", "laugh"]}},
 "sets": {"kitchen": {"what": "a small kitchen: a stove, shelves of jars, a window, a tiled floor",
                     "furniture": [{"kind": "table", "from": "middle", "to": "right"}]}},
 "props": {"cake": {"w": 0.2}},
 "scenes": [{"id": "open", "start": "1", "set": "kitchen", "people": {"ann": {"at": "left", "pose": "think"}}}]}
```

**Times are anchors.** `"4"` is the start of line 4, `"4:sweeter"` the moment "sweeter" is said in line 4,
`"4:cups#2"` the second "cups" in that line, `"4.end"` the end of the line. Add `+0.3` or `-0.2` seconds when you
must, never more than 3. Copy the words exactly as they are written in the line. Never write frames.

**Where.** People stand on slots: `far_left`, `left`, `middle`, `right`, `far_right` (or a number 0-1 across the
width). Things stand at a slot and a level: `floor`, `waist`, `head`, `wall`, `table`, `shelf1` to `shelf6`, `hand`.
The tool works out the pixels and tells you when people overlap, so leave a slot between two people.

A scene:

```json
{"id": "cake", "start": "4", "set": "kitchen",
 "people": {"ann": {"at": "left", "pose": "think"}, "bob": {"at": "right", "pose": "smug"}},
 "beats": [{"who": "ann", "pose": "shrug", "on": "4:never"},
           {"who": "bob", "pose": "laugh", "on": "4:again", "mirror": true}],
 "things": [{"prop": "cake", "do": "drop", "at": "middle", "level": "table", "on": "4:cake"}],
 "shots": [{"shot": "close", "of": "cake", "on": "4:cake"}, {"shot": "wide", "on": "4:again"}],
 "words": [{"text": "Never again", "on": "4:never"}],
 "marks": [{"mark": "shock", "of": "ann", "on": "4:cake"}],
 "sounds": [{"sound": "sfx_thump", "on": "4:cake"}]}
```

- **people**: who is in the scene, on which slot, in which pose. `"enter": {"by": "walk", "on": "4:door"}` brings
  someone in (walk, drop or pop); `"exit"` takes them out. `"crowd#2"` is a second copy of the same person. A
  person steps only with walk drawings (cast `walk`, default the poses `walk` and `walk_pass`); without them they
  glide in their pose. A pose drawn much wider than tall (over 1.4 to 1: lying, crawling) is sized by its length,
  so the body stays the size it is standing.
- **beats**: a new pose on a word; `"nod": "4:never"` instead nods on a stressed word; `"walk": "right"` walks there.
  `"mirror": true` shows the pose the other way round, which counts as a new picture; the person stays turned
  until a beat says `"mirror": false`.
- **things**: `appear`, `toss` (an arc that lands), `hand` (from one person to another), `drop`, `pile` (`n`
  copies, `arrange` stack, row, shelves, scatter or grid, one every `every` seconds), `leave`, `tip`. A thing
  handed `from` someone starts in their hand, and a thing that is ever held is drawn in front of people, hanging from
  the chin down when it would cover the holder's face. The tool finds the hand on the drawing (its front-most point between
  shoulders and hips); when a pose holds things elsewhere, give the cast `"hands": {"give": [0.8, 0.4]}`: per pose,
  where the hand is as shares of that pose's picture (x from its left edge, y from its top).
- **shots**: `wide`, `mid` or `close` on a person or a thing. Cut on a word, at least every two lines. A shot of a
  person frames the face: the whole head inside, the eyes about a third down (a held staff or sign never takes the
  middle). `"of": ["ann", "bob"]` frames both heads, and a shot `"at"` a slot frames the heads standing there; the
  zoom pulls back until every head fits, so stand two people on neighbouring slots for a close two-shot. A shot of a
  thing stands it just over the captions band with a strip of floor under it (a thing high on a wall sits at the top
  of the frame and the zoom drops); a mid or close shot that lays the captions across a thing is a warning.
- **words**: a card says the key words of the line (a few words, never the whole line); `stamp` thumps down the key
  number or verdict; `label` writes beside a thing (`"side"`: top, left, right) or `"on"` it; `note` gives a source (it sits left, just over the captions band, or at the top of the safe area while a close shot
  fills the bottom); `strike` crosses out a card by its `id`. Name tags appear by themselves when a named person first
  comes on, right over the head as the shot in force frames it or beside it, never on a head, a body or a thing; a
  crowded tag shrinks to the smallest a phone reads, waits for a later shot or scene that gives it room and at least
  1.5 s, and is left out (with a warning) when none does or a card up then already names the person. A tag ends at
  the next cut. A card or a stamp never lies on a face (a stamp neither on a thing): it slides aside, rises to the top
  of the safe area or drops to just over the captions band, else it is an error. Words never shrink below what a phone
  reads, and two words that would cover each other are an error that says which to move.
- **marks**: drawn effects by a head or over a thing: shock, anger, sweat, question, exclaim, sparkles, tears, hearts,
  idea, dust, splash, speed, burst, star, poof, steam, flash; confetti, rain, snow, petals and bubbles fill the
  picture.
- **sounds**: a sound effect on a word; make one with `sound(p, id, kind, seconds)`.

- **sets**: every scene happens in a set, so the picture is never empty paper. A set the catalogue lacks needs
  `"what"`: one sentence naming the place and four or more things in it; its plate is drawn from it. A plate that
  comes back with a blank or faint floor, an empty upper half, or painted over (strong colour or a hue outside the
  palette over much of it, so the paper no longer shows) is drawn once more and then reported as a problem to fix; the
  film lays a plain tinted ground under a blank floor meanwhile. Only a scene meant to show nothing writes
  `"bare": true` instead of a set.

Write the first three scenes, then read the result.

## 5. Read what the tool says

The result lists problems, each with what to write instead. Fix them with `story(p, "patch", scene={...})`, which
replaces the scene with the same id. Common ones: a word that is not in the line (it shows you the line), a pose
held too long (it suggests the words to put a beat on), no pose change on a line, no cut for too many lines, people
overlapping, words too wide. Do not move on with errors: the film plays the last version without them.

## 6. Draw what is missing

Call `story(p, "plan")`. It ends with a list of what is not drawn yet, already written as the calls that draw it:
one `take` per person for the poses the catalogue has, one `draw_many` for the rest, one for the props. Run them as
given. Look at every sheet that comes back: the same person must look the same in every pose; the pose must read at
a glance; nothing may be cut off. Redraw a bad one by its id. Until a drawing exists the film shows a dashed box in
its place, so you can already check the staging. After drawing, `story(p, "write")` with no story compiles the saved
file again so the film uses the new drawings (any patch does the same).

## 7. Write the rest of the scenes

Patch scene by scene to the end of the narration. Then call `story(p, "plan")` and read the table: every line has a
pose change, no hold over three seconds, a cut at least every two lines, something new on screen every two seconds.
The plan marks every problem.

## 8. Look at it

Call `preview(p)`. It shows one still per scene and per shot. Check each still as a viewer would: who is this, what
is happening, can I read the words, is anyone cut off or hidden behind a thing or behind the captions? Fix with
patches and preview again.

## 9. Check and render

Call `check(p)`, fix what it reports, then `render(p, draft=true)` for a quick look at the motion, then `render(p)`.
Render watches the film and shows you its cuts; look at them. When something is wrong, patch the scene and render
again.

## 10. Note what you learned

One line with `note(p, ...)` about anything the next film should do differently.

## What makes it good

- Something lands every one or two seconds, on the word that names it.
- People act: a lead changes pose on almost every line, leans and nods while holding, and never stands frozen. The
  film keeps every held drawing alive by itself (a line boil, breathing, a small weight shift), while the set holds
  still behind.
- Objects have weight: they drop, bounce, are handed over and piled up instead of just appearing.
- Cut close for the detail the line is about, then back wide.
- Few words on screen, large, the key word of the line.
- People are always drawn poses. Never draw a person in code, not even in a custom component.

## When the story cannot say it

For one effect the story has no word for, write a small component in `library/components/` and name it in a scene's
`extra` (`{"component": "Name", "on": "4", "until": "4.end", "props": {...}}`) or as a whole scene's `component`.
Keep it to that one effect; the editor manual's Components chapter (`manual(p, "editor")`) explains components.
Under a scene's `component` the film shows only the paper. An `extra` also gets `story_shot`, the scene's cuts (wrap
the drawing in `<Framing cuts={props.story_shot}>` to follow them), and `story_places`, the pixels of the slots,
levels and props on stage, so it can draw at a thing.

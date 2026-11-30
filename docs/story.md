# Making a drawn story film

You make a film in which drawn people act out a narration. You do not write code. You write a small screenplay:
for each narration line, where it happens, who is there, what each person visibly does, and how the line follows the
one before. The `story` tool checks that the plot holds together, then a director stages it for you as `story.json`
(where people stand, which pose on which word, cuts, entrances, name tags, things in hands) and compiles the film.
Every result says exactly what to change. Work through the steps in order. After every step, look at what you made:
every tool result shows its pictures; read them before the next call.

## 1. Read the workspace

Call `notes(p)` for the owner's rules and `stock(p)` for the drawings that already exist. Kept poses, sets and props
cost nothing to take. Note the look: it decides how everything is drawn, and you never change it.

## 2. Write the narration, then speak it

One sentence per line, short lines, 10 to 16 lines for a minute. Each line should give the picture something to do:
someone does something, something arrives, breaks, changes hands. Name the people who act in the line, and introduce
a person in the narration before the line where they act. Call `speak(p, lines)` with every line. If you change a
line later, speak all lines again and direct again.

## 3. Write the screenplay

Call `story(p, "direct", script={...})`. One entry in `lines` for every narration line, with `n` its number. Write
only what the example shows: nothing about pixels, poses or times.

```json
{"cast": {"zhang": {"name": "Zhang", "role": "the envoy", "who": "a Han envoy in a long grey robe and a black cap",
                    "lead": true},
          "guard": {"name": "the guard", "who": "a steppe guard in a fur hat and a short coat", "aka": ["guards"]},
          "king": {"name": "the king", "role": "steppe ruler", "who": "an old steppe king in a fur cloak and a crown"}},
 "sets": {"palace": {"what": "a palace hall: red pillars, a throne, banners, a stone floor"},
          "steppe": {"what": "a grass steppe: round felt tents, a cart, low hills, horses far off"}},
 "things": {"staff": {"what": "a long envoy's staff with a red tassel"}},
 "lines": [
  {"n": 1, "part": "hook", "set": "steppe", "does": [{"who": "zhang", "act": "hold_up", "what": "staff"}]},
  {"n": 2, "part": "who", "link": "back", "set": "palace", "does": [{"who": "zhang", "act": "bow"}]},
  {"n": 3, "part": "want", "link": "so", "set": "steppe", "does": [{"who": "zhang", "act": "walk", "to": "right"}],
   "thing": {"id": "staff", "with": "zhang"}},
  {"n": 4, "part": "obstacle", "link": "but", "does": [{"who": "guard", "act": "stop", "to": "zhang", "on": "guards"}],
   "feel": {"zhang": "shock"}},
  {"n": 5, "link": "then", "does": [{"who": "guard", "act": "take", "what": "staff", "to": "zhang"}]},
  {"n": 6, "part": "turn", "link": "but", "does": [{"who": "king", "act": "give", "what": "staff", "to": "zhang"}]},
  {"n": 7, "part": "outcome", "link": "so", "does": [{"who": "zhang", "act": "cheer"}]},
  {"n": 8, "part": "close", "link": "so", "does": [{"who": "zhang", "act": "look_far"}], "show": "zhang"}]}
```

- **cast**: `name` is shown in a name tag the first time the person is on screen; `who` is one sentence (age, time,
  place, clothes) the drawings follow; `aka` lists the other words the narration uses for the person. One person is
  the `lead`. A group (soldiers, guards, a crowd) is one person of the cast who stands for it.
- **a line**: `set` (where; later lines keep it until one names another), `does` (who does which act, at most
  four), `feel` (a face: `{"zhang": "shock"}`), `thing` (a thing in a hand: `{"id": "staff", "with": "zhang"}`, or
  `{"id": "staff"}` on the floor), `show` (what the picture closes on: a person, a thing or `"wide"`), `say` (a few key
  words on a card), `elsewhere` (people the line only talks about, who are not there: `["king"]`;
  each of them must be on screen in some other line). People who were there in the line before stay one line more,
  then go.
- **an act**: `who` and `act`; `to` the person or thing it is done to (or a side: `left`, `right`, `off`); `what` the
  thing it uses; `on` a word of the line when it must land on that word (else the acts of a line follow each other
  through it).
- **parts and links**: a line may start a `part`. Every film has, in this order: `hook` (line 1), `who` (who the lead
  is), `want` (what the lead wants), `obstacle` (what stands in the way), `turn` (what changes), `outcome` (how it
  ends), `close` (the last line). Every line after the first says how it follows the one before in `link`: `so`,
  `but`, `then`, `because`, `meanwhile`, `back`. A hook that shows a later moment (the ending first; write
  `"ahead": true` on it) is followed by a line that goes `back` and says when; a hook whose place or people come
  back only after the `want` line, or a line 2 that says "years ago", is such a moment. `close` is the last line
  alone, `outcome` starts in the second half, and no middle part runs over 40 % of the lines. From the `obstacle`
  to the `turn`, someone on screen acts against the lead (stop, grab, push, argue, take, turn_away), or the lead
  fights someone: a captor, an army or the police is a person of `cast`. A thing is used by whoever has it: it
  changes hands with `give` or `take`, or, off screen, by `"thing": {"id": ..., "with": ...}`.

Acts (an act that uses a thing needs `what`):

| act | what it shows | "to" | poses it draws (the first one drawn is used) |
|---|---|---|---|
| `stand` | stands at ease | - | neutral, hands_hips |
| `talk` | talks, an open hand out | a person | explain, point_up, count; the one acted on: think |
| `point` | points at someone or something | a person or a thing | point_side, point_up; the one acted on: surprised |
| `walk` | walks to someone or to a side; walks in when not on stage yet | a person or a side | walk drawings |
| `run` | runs to someone, or off when no one is named | a person or a side | walk drawings |
| `enter` | walks in | a person or a side | walk drawings |
| `leave` | walks out | a person or a side | walk drawings |
| `give` | holds the thing out; it goes to the hand of the one named | a person | give, carry; the one acted on: take |
| `take` | takes the thing from someone or from the floor | a person or a thing | take, carry; the one acted on: give |
| `hold_up` | holds the thing up to show it | - | hold_up, cradle, carry |
| `read` | reads the thing in the hands | - | read, peer |
| `write` | writes on the thing | - | write |
| `bow` | bows to someone | a person | bow, clasp; the one acted on: smug |
| `kneel` | kneels before someone | a person | kneel, crouch; the one acted on: smug |
| `sit` | sits on the ground | - | sit |
| `look_far` | looks far off | - | shield_eyes, look_up |
| `turn_away` | turns the back on someone | a person | back, turn; the one acted on: sad |
| `stop` | holds a palm out: stop; blocks the way | a person | stop, cross_x; the one acted on: recoil, surprised |
| `grab` | seizes someone or something | a person or a thing | grab, push; the one acted on: scared, recoil |
| `push` | pushes someone away | a person | push; the one acted on: recoil |
| `argue` | argues, jabbing a finger | a person | argue, angry, nope; the one acted on: argue, angry |
| `cheer` | cheers, arms up | - | celebrate, excited |
| `laugh` | laughs | - | laugh, big_smile |
| `cry` | cries | - | cry, sad |
| `think` | thinks, hand on chin | - | think, confused |
| `shock` | jumps in shock | - | shock, recoil |
| `wait` | waits | - | worried, bored |

Feelings: `shock`, `surprised`, `happy`, `proud`, `sad`, `angry`, `scared`, `worried`, `think`, `confused`, `doubt`,
`relieved`, `determined`, `love`, `idea`, `tired`. Each is a face, and most add a drawn mark by the head.

## 4. Read what the screenplay check says

The screenplay is refused, with the field to change, when the plot does not hold together: a part missing or out of
order, a line with no `link`, a hook that shows the ending with no way back, a person the line names who is not on
screen, a person on screen before the narration introduces them (by `name` or `aka`), the lead acting before the
`who` line, three lines running where nobody does anything, a new person, set or thing in the last two lines, the
lead on screen in fewer than two thirds of the lines. Change the screenplay and direct again; nothing else changes
until it passes. A workspace sets its own parts in `rules.json` (`"story": {"parts": [...]}`), and may set how many
lines and seconds its films have (`"lines": [16, 20]`, `"length_s": [55, 75]`): a narration outside them is refused.

Once it passes, the director writes `story.json` and compiles it: everyone gets a place where nobody overlaps, the
poses change on the words, the camera cuts wide on a new set and close on a feeling, on a thing in use and on a
newcomer, and a thing is in a hand only on the lines that say so. What it cannot stage comes back as a `director:`
line naming the line to simplify. `story(p, "direct")` with no script directs the saved screenplay again.

## 5. Draw what is missing

Call `story(p, "plan")`. It ends with a list of what is not drawn yet, already written as the calls that draw it:
one `take` per person for the poses the acts need, one `draw_many` for the rest, one for the sets and things. Run them
as given. Look at every sheet that comes back: the same person must look the same in every pose; the pose must read at
a glance; nothing may be cut off. Redraw a bad one by its id. Until a drawing exists the film shows a dashed box in
its place, so you can already check the staging. After drawing, direct again (`story(p, "direct")`): the director
prefers poses that are drawn, so the film uses the new drawings.

## 6. Read the plan

The plan's table has a row per line: every line has a pose change, no hold over three seconds, a cut at least every
two lines, something new on screen every two seconds. The plan marks every problem.

## 7. Look at it

Call `preview(p)`. It shows one still per scene and per shot. Check each still as a viewer would: who is this, what
is happening, can I read the words, is anyone cut off or hidden behind a thing or behind the captions? Fix it in the
screenplay (who is there, what they do, what the picture shows) and direct again.

## 8. Check and render

Call `check(p)`, fix what it reports, then `render(p, draft=true)` for a quick look at the motion, then `render(p)`.
Render watches the film and shows you its cuts; look at them. When something is wrong, change the screenplay, direct
and render again.

## 9. Note what you learned

One line with `note(p, ...)` about anything the next film should do differently.

## What makes it good

- Something lands every one or two seconds, on the word that names it.
- People act: what the line says happens on screen, done by the person the line names.
- The plot holds together: the viewer always knows who this is and why it follows from the line before.
- Objects have weight: they are handed over, taken and shown instead of just appearing.
- Few words on screen, large, the key word of the line.
- People are always drawn poses. Never draw a person in code, not even in a custom component.

## Adjusting a scene by hand

`story.json` is what the director wrote: one scene per set (ids `l<first line>`), each with its people, beats,
things, shots, marks and sounds. You can read it (`story(p, "read")`) and change one scene with
`story(p, "patch", scene={...})`; directing again replaces those changes, so make them last. The rest of this manual
is that form.

```json
{"story": 1,
 "cast": {"ann": {"name": "Ann", "role": "the baker", "who": "a baker in her thirties, white apron, red scarf",
                  "poses": ["think", "shrug", "laugh"]}},
 "sets": {"kitchen": {"what": "a small kitchen: a stove, shelves of jars, a window, a tiled floor",
                     "furniture": [{"kind": "table", "from": "middle", "to": "right"}]}},
 "props": {"cake": {"w": 0.2}},
 "scenes": [{"id": "open", "start": "1", "set": "kitchen", "people": {"ann": {"at": "left", "pose": "think"}}}]}
```

A person's `poses` are the drawings the scenes use. A scene starts on a line or on a word, and lasts until the next
scene starts.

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
  the chin down when it would cover the holder's face. The tool finds the hand on the drawing (its front-most point
  between shoulders and hips); when a pose holds things elsewhere, give the cast `"hands": {"give": [0.8, 0.4]}`: per
  pose, where the hand is as shares of that pose's picture (x from its left edge, y from its top). A prop's `what`
  describes it for its drawing.
- **shots**: `wide`, `mid` or `close` on a person or a thing. Cut on a word, at least every two lines. A shot of a
  person frames the face: the whole head inside, the eyes about a third down (a held staff or sign never takes the
  middle). `"of": ["ann", "bob"]` frames both heads, and a shot `"at"` a slot frames the heads standing there; the
  zoom pulls back until every head fits, so stand two people on neighbouring slots for a close two-shot. A shot of a
  thing stands it just over the captions band with a strip of floor under it (a thing high on a wall sits at the top
  of the frame and the zoom drops); a mid or close shot that lays the captions across a thing is a warning.
- **words**: a card says the key words of the line (a few words, never the whole line); `stamp` thumps down the key
  number or verdict; `label` writes beside a thing (`"side"`: top, left, right) or `"on"` it; `note` gives a source (it
  sits left, just over the captions band, or at the top of the safe area while a close shot fills the bottom);
  `strike` crosses out a card by its `id`. Name tags appear by themselves when a named person first comes on, right
  over the head as the shot in force frames it or beside it, never on a head, a body or a thing; a crowded tag shrinks
  to the smallest a phone reads, waits for a later shot or scene that gives it room and at least 1.5 s, and is left
  out (with a warning) when none does or a card up then already names the person. A tag ends at the next cut. A card
  or a stamp never lies on a face (a stamp neither on a thing): it slides aside, rises to the top of the safe area or
  drops to just over the captions band, else it is an error. Words never shrink below what a phone reads, and two
  words that would cover each other are an error that says which to move.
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

A write or a patch lists problems, each with what to write instead: a word that is not in the line (it shows you the
line), a pose held too long (it suggests the words to put a beat on), no pose change on a line, no cut for too many
lines, people overlapping, words too wide. Do not move on with errors: the film plays the last version without them.

## When the story cannot say it

For one effect the story has no word for, write a small component in `library/components/` and name it in a scene's
`extra` (`{"component": "Name", "on": "4", "until": "4.end", "props": {...}}`) or as a whole scene's `component`.
Keep it to that one effect; the editor manual's Components chapter (`manual(p, "editor")`) explains components.
Under a scene's `component` the film shows only the paper. An `extra` also gets `story_shot`, the scene's cuts (wrap
the drawing in `<Framing cuts={props.story_shot}>` to follow them), and `story_places`, the pixels of the slots,
levels and props on stage, so it can draw at a thing.

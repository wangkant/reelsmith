# Making a drawn story film

You make a film in which drawn people act out a narration. You do not write code. You write a small screenplay:
for each narration line, the pictures the viewer sees, one every 1.5-2 seconds: who is seen, doing exactly what with
the body and hands, holding what, where. The `story` tool checks the plan and the plot, then a director stages it as
`story.json` (who stands where, which drawing on which word, cuts, name tags) and compiles the film. Every result says
exactly what to change. Work through the steps in order. After every step, look at what you made: every tool result
shows its pictures; read them before the next call.
## 1. Read the workspace

Call `notes(p)` for the owner's rules and `stock(p)` for the drawings that already exist. Kept poses, sets and props
cost nothing to take. Note the look: it decides how everything is drawn, and you never change it.

## 2. Write the narration, then speak it

One sentence per line, short lines, 10 to 16 lines for a minute. Each line should give the picture something to do:
someone does something, something arrives, breaks, changes hands. Name the people who act in the line, and introduce
a person in the narration before the line where they act. Call `speak(p, lines)` with every line. If you change a
line later, speak all lines again and direct again.

## 3. Write the screenplay: the picture plan

Call `story(p, "direct", script={...})`. One entry in `lines` for every narration line, with `n` its number, its
`part`, its `link` and its `pictures`. Write only what the example shows: nothing about pixels, poses or times.

```json
{"cast": {"perugia": {"name": "佩鲁贾", "role": "意大利工人", "lead": true, "aka": ["工人"],
                      "who": "a slim Italian workman with a moustache, a dark flat cap, a plain grey jacket"},
          "poggi": {"name": "波吉", "role": "馆长", "who": "an old museum director with a white beard, round spectacles"},
          "cop": {"name": "", "who": "a policeman of the 1910s with a kepi cap and a big moustache"}},
 "sets": {"louvre": {"what": "a museum gallery wall: framed paintings, an empty space with four bare hooks"},
          "attic": {"what": "a workman's attic: a sloping roof beam, a small window, a shelf, a coat on a hook"},
          "hotel": {"what": "a hotel room: a tall window with red shutters, a wall lamp, coat hooks, a door"}},
 "things": {"painting": {"what": "a small portrait of a smiling woman in a wide gold frame", "w": 0.2},
            "glass": {"what": "a large pane of clear glass, a thin outline with two shine strokes"},
            "notice": {"what": "a paper reward notice with a sketch of an empty frame", "at": "wall"}},
 "lines": [
  {"n": 1, "part": "hook", "pictures": [
   {"where": "louvre", "who": "perugia", "does": "tiptoes in on bent legs, the painting tucked under one arm, looking back over his shoulder", "holds": "painting"},
   {"on": "不是神偷", "who": "perugia", "does": "faces us hugging the painting to his chest, a guilty grin", "holds": "painting", "mark": "sweat"}]},
  {"n": 2, "part": "who", "link": "then", "pictures": [
   {"who": "perugia", "does": "holds a big pane of glass upright in both hands, a proud workman's smile", "holds": "glass"},
   {"on": "把画", "where": "attic", "who": "perugia", "does": "bends over and lowers the painting into an open trunk with both hands", "holds": "painting", "by": "trunk"},
   {"on": "两年多", "who": "perugia", "does": "sits on the shut trunk, legs crossed, whistling innocently", "by": "trunk", "card": "两年多"}]},
  {"n": 6, "part": "want", "link": "because", "pictures": [
   {"who": "perugia", "does": "cups one hand behind his ear, leaning in to listen"},
   {"on": "拿破仑", "who": "perugia", "does": "points up in outrage, the other fist clenched", "bubble": "Napoleon in a bicorne hat running off with a small framed portrait"}]},
  {"n": 10, "part": "turn", "link": "but", "pictures": [
   {"who": "perugia", "does": "holds the painting out at arm's length, a trusting smile", "holds": "painting", "with": {"who": "poggi", "does": "reaches out with both open hands to take it"}},
   {"on": "就把画", "who": "poggi", "does": "walks off with the painting tucked under his arm", "holds": "painting"}]},
  {"n": 12, "part": "close", "link": "so", "pictures": [
   {"where": "hotel", "who": "cop", "does": "grips his arm, standing stern", "with": {"who": "perugia", "does": "stands with his wrists in handcuffs, head hanging"}, "touch": true},
   {"on": "亲手", "who": "perugia", "does": "buries his face in his handcuffed hands, one tear on his cheek"}]}]}
```

This is how specific a picture must be. A picture:

- `on`: the word of the line it starts on, copied exactly (`"word#2"` for its second time). The first picture of a line
  starts with the line and has no `on`.
- `who`: the one person seen. Only the people a picture names are on screen, big. Everyone else present is off screen
  for that picture.
- `does`: exactly what the body and the hands do, in plain English words, as you would tell an illustrator: "rubs his
  hands together, grinning", "cups a hand behind his ear", "holds the letter up to the lamp, squinting". Never
  "stands", "talks", "looks", "is happy": those are refused, and so is a stock gesture alone ("raises one hand",
  "points one finger", "holds the crown"): say what the hands do to something, and why. Two pictures in a row with
  the same `does` are refused. Every object `does` names is a thing of `things`, given in `holds` or `by`; an object
  named only in words is refused. Hold on to another person (grab, grip, hug, arrest) only with `with` and
  `"touch": true`. Arms may go up over the head. A sitting, bending or kneeling drawing keeps the person's size.
- `holds`: the thing of `things` in the hands, drawn into this picture (leave it out: the hands are empty). A thing is
  in one pair of hands per picture; to hand it over, one holds it out and the other reaches (`with`), and in the next
  picture the other holds it.
- `with`: a second person in the same picture, facing the first: `{"who", "does", "holds"}`. Two people at most.
  `"touch": true` when they touch (handcuffs, a hug, a handshake, carrying someone): both are drawn together in one
  picture. Hands that meet over a thing handed over are fine without it.
- `where`: the place, a set of `sets`; later pictures keep it. A new place is a new picture of its own, with its
  floor clear. Give each part of the story its place: one place may hold at most 40 % of the film.
- `mark` (optional): a drawn mark by the head: shock, anger, sweat, question, exclaim, sparkles, tears, hearts, idea,
  resolve (a glint: a determined beat, never a shock)... Where you leave a picture bare, the director adds a mark of
  the cue's kind on the cue word of its narration itself (a doubt, a rumour, a surprise, anger, strain, a success, a
  determined beat) and a card for a number or a span of time; with no cue in the narration, the mark of the face the
  picture's own `does` gives ("breathing hard" a sweat, a shrug a question, "jaw set" a resolve). It spreads them over
  the film up to a good film's rate (about one every four seconds, each where the film has gone longest without one,
  one a picture, never the same mark again within three seconds of the last one going (a shock staged as a resolve
  counts as a resolve), none in the first second and no card in the first three, none on one drawing of two; a
  group's above its heads). No one kind of mark goes over a quarter of the film's marks, cards and bubbles, the
  screenplay's own counted and kept: past that a picture takes the next cue its words have, or stays bare, and the
  kind used least comes first. A sweat drop or an anger vein stands wholly beside the head, never over the face. In a picture of two, the mark goes to the one the line
  names before the cue word; else a start (shock, sweat) goes to the other when the acting person does something to
  them, and to the acting person when not.
- `card` (optional): a number, a date or a sum on a card, at most 6 characters or 3 words. Never the narration's own
  words: the captions show them already.
- `bubble` (optional): a thought bubble beside the person, what it shows ("Napoleon running off with the portrait").
  A key fact the person did not see (who bought it, what it cost, what they hope for) goes in a bubble. A thing of
  `things` by its id (`"bubble": "painting"`) shows that thing's own picture inside a drawn bubble: nothing new to
  draw. A person of `cast` by their id (`"bubble": "geri"`) shows one of their drawings from that picture or before
  it, hands free, or is drawn from their `who` while none is; never the thinker's own id, nor a group's.
  The cloud stays inside the safe width. The bubble stands by the thinker's head and its trail points at it.
- `stamp` (optional): a short red stamp across the picture's bubble or thing ("假", "FAKE"): the line says "that is not
  so".
- `by` (optional): a thing of `things` drawn with the person, not held: the trunk he sits on, the tub she stands in.
  A thing drawn into several pictures gets its own picture first, and every drawing of it is shown that picture (also
  when the person holds something else, and in a drawing of two), so it keeps one look and one size against the
  person; a drawing whose thing comes out blank, see-through or another size is named for drawing again.
- `wears` (optional): clothes other than the model sheet's, for this picture only ("wrapped in a white towel").
- `thing` (optional): a thing of `things` seen in the place, not held; its `at` in `things` says where it sits: `floor`,
  `wall` or `table`.

- **cast**: `name` is shown in a name tag on the picture where the narration first says it (else a word of `aka`), and
  never earlier. A tag stays up at least 1.5 s (the lead's 2 s): the next cut waits for it, the shot moves to make
  room beside or over the head, and a name said too near the end of the person's last scene gets no tag and a note
  with the fix (say it earlier). Keep `name` and `role` a word or two each, `"name": ""` for someone never named. `who` is one sentence
  (age, time, place, clothes) every drawing of the person follows; the person wears the same clothes in every picture
  unless the picture says `wears`. Colours in `who` keep to the look's colours, and a thing the person holds is not also
  in their `who`. In a drawn look a person is hair or a hat, a beard and one garment, so the lead and anyone with a
  `role` name the one that says their trade and time at a glance (a sculptor of 1500: "a dusty cloth cap and a
  leather apron over a short belted tunic"); a `who` of only hair and a plain tunic is refused (a suit, a dress,
  overalls or a t-shirt say their time themselves). A tunic, shirt or coat is drawn short, to the hip; only a robe,
  gown, dress, skirt or cloak reaches the knee. A person whose `who` changes after they were drawn is drawn again,
  sheet and every pose, so they never change look between pictures; the old drawings play until then.
  One person is the `lead`. A group seen together (a crowd, soldiers, a family) is one entry with `"group"`: how many
  people (2-6), and a `who` that says how each one differs (height, hat, clothes): `"crowd": {"name": "", "who": "a
  gawking crowd: a tall thin man in a top hat, a short plump woman in a bonnet, a boy in a flat cap, an old man with
  white whiskers", "group": 4}`. Its model sheet shows the different people side by side and every picture of it is
  one drawing of them bunched together doing the picture's act, staged as one figure as wide as the safe area in a
  wide shot. A group fills its picture: it takes no `with` and never walks in or off. A `who` that starts with a
  crowd (`a gawking crowd`, `four guards`) without `group`, a group described as alike or with fewer people described
  than it has (up to four), or one group split into numbered entries with the same `who` (`fan1`, `fan2`) is refused
  with this fix; one person whose `who` only mentions others ("who leads a group of detectives") is not.
- **things**: `what` is the one description every drawing of the thing uses, the same words each time; `aka` lists
  the words the narration names it by (a work's title); a thing the narration keeps naming in its own words with no
  `aka` is named by the storyboard with the word to add.
- **the subject**: the person or thing the hook names (and any 《title》 in it) is what the film is about, and it is
  seen: a thing it names is in a picture (`by` or `thing`) from the `outcome` line on, where it is finished, found or
  unveiled, and in line 1 itself when line 1 is the later moment (`"ahead": true`). A 《title》 in line 1 that is in
  neither `cast` nor `things` is refused with the entry to add, unless line 1 says it is something nobody sees
  (《...》这首歌, a law, a show). Never leave it out to be safe: a statue, a painting, a building or a book is a thing,
  drawn in the film's look as a plain outline (a statue is one smooth stone-white figure as simple as the people, with
  no body detail; a nude one is not dressed but drawn plain with a playful sticker over the spot, a small cartoon
  bird or a mosaic patch), so it is always fine to show. People in the hook or the close who look up, point up or
  crane at something look at a thing in the picture: give that picture `"by"`, or they are refused as looking at
  nothing; a stare at someone or into space is fine.
- **sets**: `what` names the place and four or more things in it, by the walls; two places must not describe the same
  things.
- **a line**: `part`, `link`, `pictures`, and `elsewhere` (people the line only talks about, who are not there:
  `["king"]`; each of them must be in a picture of some other line).
- **parts and links**: a line may start a `part`. Every film has, in this order: `hook` (line 1), `who` (who the lead
  is), `want` (what the lead wants), `obstacle` (what stands in the way), `turn` (what changes), `outcome` (how it
  ends), `close` (the last line). Every line after the first says how it follows the one before in `link`: `so`,
  `but`, `then`, `because`, `meanwhile`, `back`. A hook that shows a later moment (the ending first; write
  `"ahead": true` on it) is followed by a line that goes `back` and says when. `close` is the last line alone,
  `outcome` starts in the second half, and no middle part runs over 40 % of the lines. From the `obstacle` to the
  `turn`, someone on screen acts against the lead (stops, grabs, pushes, argues with, takes from): a captor, an army or
  the police is a person of `cast`.

## 4. Read what the screenplay check says

The screenplay is refused, with the exact fix, when the picture plan or the plot does not hold. The picture plan:
a line without pictures; a picture on screen over 3 seconds ("add a picture with "on": "<a word>"..."); a picture under
0.8 seconds (the message names as many `on` words as the picture needs, or a later word for the next picture); a
`bubble` of a word or two that shows nothing, or one on a group; the same picture twice in a row; more than one
picture in ten that says nothing visible ("say what the hands and body do..."); an object named only in words; a hold
on someone drawn alone; one place for over 40 % of the film (the message names the lines that move, the new place to
add and the pictures to write it on); a thin or repeated place; a card that repeats the narration; a thing in two
pairs of hands or also worn; a person the line names who is in none of its pictures. Every kind of problem is shown
at once, the film's shape first. The plot: a part missing or out of order, a line with no `link`, a hook that shows the ending with
no way back, a person the line names who is in none of its pictures, a person on screen before the narration
introduces them (by `name` or `aka`), the lead acting before the `who` line, a new person, set or thing in the last two
lines, the lead in the pictures of fewer than two thirds of the lines. Change the screenplay and direct again; nothing
else changes until it passes. A workspace sets its own parts in `rules.json` (`"story": {"parts": [...]}`), and may set
how many lines and seconds its films have (`"lines": [16, 20]`, `"length_s": [55, 75]`).

Once it passes, the director writes `story.json` and compiles it: a scene for each run of pictures in one place with
the same people, one person in the middle or two facing each other, a drawing for every picture landing on its word
with the thing drawn in the hands, a nod halfway through a longer picture, name tags on the word that names the person.
Shots follow a good film's rhythm by themselves: a place the film has not shown yet opens wide; most pictures are mid
shots, the person about 0.6 of the frame's height however small they stand on the canvas; a reaction (a `mark`, or the
first picture of a line that turns, `but` or `turn`) with empty hands is a close-up (about 0.8); a wide shot only where
the picture needs it: a group, one drawing of two, a bubble or a thing beside the person, or a tall thing shown whole. A
stretch of five seconds or more in which everyone stands under 45 % of the frame is staged closer once more; what stays
small is named in a note with the fix (a picture of one person alone doing the line's act). One person in one place
keeps about one size from scene to scene (at most 1.3 times bigger or smaller than where they were last seen there):
a closer look comes from the camera, which zooms the place with them. A name tag with no room at the name moves to a
picture of that person at most 6 s later; past that it is left out with the fix (say the name earlier). The people
of a scene, alone, beside a thing or facing each other, stand where the wall round and behind every head and hat
they show in the scene is quiet (no line, lamp, frame or coloured shape touching it or under it): moved together a
little aside, or standing a little smaller, in one place for the whole scene; a person beside a thing or a bubble
stands on its other side, facing it, when only that clears the head. A head still over a busy wall gets a thin rim
only where the wall's lines meet its outline, in the one plain colour right by the outline as the head sways, so the
lines stop short of the hat and nothing else is washed; an exclamation or question mark goes to the quiet side of
the head. Two people keep their sides from cut to cut; someone who walks in or off walks in or off, and a picture
never shows an empty room: someone who walks in alone is already partly in frame on its first frame, and someone who walks off alone
holds the pose, then walks at their own pace so the cut comes as they reach the frame's edge. Places are drawn with a
small patch of the wall's own surface (bricks, stone courses, planks) right behind the heads, nothing hung there, and
the things of the place's trade and time close around it at shoulder to head height (shelves of wares, tools, framed
pictures, a lamp, a curtain, a coat on a hook) with one large thing at one side, several in the look's two accent
colours, so a mid shot always shows where the person is; the wall out to both edges is full too, and one thing hangs
from above at one side (a lamp on a chain, a pulley rope). A plate whose wall beside the heads is bare (over 30 % of it,
head to chest height, without a drawn thing or colour), whose wall is bare where people stand, or that shows a blank
patch walled in by drawing (a blotch), or whose left and right thirds hold too few things drawn large enough to read
(under 30 % of them crossed by a line at a sixteenth of the width; a good film's rooms 36-50 %), is drawn again with
the fix for it. Every drawing of a person is sized by their
head, measured on their drawings without a thing beside them; a head that reads far off the rest is sized by height
instead and named, and a person who changes size between pictures in one place is named with the drawing to look at.
A tall thing drawn with someone (a block, a statue) is shown whole where the film needs it: its first picture, a line
that names it, the film's subject from the outcome on, a group with it. That picture is a scene of its own, seen wide,
its people standing small enough to keep the thing under the platform's top (never under about 30 % of the frame);
in every other picture the thing may run off the top of a mid shot, and only the heads and the safe area limit the
size. A shot that would hold people under 45 % of the frame for more than 2.5 s (a tall thing shown whole, a place
seen first) holds wide about 1.6 s, then cuts in on the person with the thing cropped; a tall thing shown whole
holds wide about 1.1 s, then a mid shot frames the person and the thing's nearest part (the head off the middle,
away from the thing) and rises to take in its top; its first picture and a line that names it hold as any small shot
does; a group or a thought bubble stays wide; the cut waits until the line has named the thing, and is left out when
the name comes too late to leave time after it. Someone seen beside the lead and drawn more than 1.15 times off them in
head or height (measured in the pictures they share) keeps one size factor in every picture of the film, nearer the
lead, to the middle of the two ratios: a pair looks one size and nobody changes size from scene to scene. Two with a thing held out between them stand closer:
the hands and the thing may cross, never a face. Two people facing each other stand close
(a reaching hand may pass the other's body, never their face) and are framed together with both heads just inside
the safe width, about as large as a good film's two-shot (each about half the frame's height), their feet on the
captions band's top rather than just under it. A mark a closer shot would put past the frame's edge moves to the
head's other side or nearer the head, else it is left out with a warning and another picture takes its place. A shot held 2.2 s or longer pushes in slowly toward the heads (up to 8 %), only while every head stays in the
safe area, clear of a card up then, and never while a name tag is up. A scene whose drawing still runs past the safe area (a head, a thing shown whole, or a group drawing past the
safe width) stands smaller on its own, down to 70 % of its size. A wide shot of people standing small comes closer
(to about 46 %) with their feet kept over the captions; under the captions the plate's floor runs on, as in any good
film, since the platform's own words cover that band. It says how many drawings the film needs and how many
drawing tries are left. A plan that needs more than the tries left, less a quarter of them (at most 15) kept for
drawing again what comes out wrong, is refused: repeat a picture's exact `does` (the same person with the same words,
`holds` and `wears` is one drawing), or use fewer people, places or things.

Once a screenplay passes, and again whenever its pictures change after it was answered, the result also shows a
storyboard (drawings already made do not skip it): one row per
line with its part and link, the narration and each picture's who and does. Find the two weakest lines (where a
picture shows least of what its line says, or the plot jumps) and direct again with them rewritten and the answer:
`story(p, "direct", script={...}, answers={"4": "rewrote: he now carves the block with his mallet", "9": "keep: the
handover is already on the word that says it"})`. "rewrote" is taken only when that line's pictures changed (who,
does, holds, by, with, where, mark, bubble, card, stamp); "keep" needs a reason about what its pictures show (cast,
thing and place ids alone say nothing), and each line is named once. Asked again after a change, the lines changed
since the last answer are named and "rewrote" answers them. Drawing is refused until then.

Before that, the tool measures the storyboard against a good film and names weak lines itself, each with its
picture as it is now and as it could be after (made from that line, `<...>` where your own words go):

- **The lead alone too long**: a stretch with only the lead in the pictures longer than 12 s (a good film keeps it
  to about 10 s: someone hands over, stops, watches or answers; a bubble of a person keeps the lead company, one of a
  thing does not). The line in the stretch gets a `"with"` of someone its narration names, else someone in the
  pictures beside it, else someone seen nearest, with what the two do to each other written out; or a picture of a
  group added. Only someone the narration has introduced by that line is brought in; with no one yet, the stretch is
  not named.
- **One picture over and over**: one person with the same thing (`by` or `holds`) in the same place more than 4
  times, the same `does` again in the same place, or the same `with` (the second person doing the same) pasted into
  several lines. Each picture past the fourth is named, each with its own way out: a close look with a `mark`,
  another thing in the hands, another person with them, or another place.
- **Too little inner life**: fewer than a quarter of the lines carry a `bubble` (a few words of what it shows), a
  feeling `mark`, a `card` or a `stamp` (a good film has one on about half). Lines whose narration has a thought, a
  rumour, a surprise, a doubt or a number are named with the exact field: `"bubble"`, `"mark": "shock"`,
  `"mark": "question"`, `"mark": "resolve"`, or the number said, as `"card"`. A mark counts on the picture its word
  falls in, and of its kind: a shock on a surprise, a question on a doubt, a resolve on a determined beat ("偏要",
  "认定", "insists"). A line whose cue the director marks or puts on a card by itself (a bare picture of one person
  where its word falls) counts as showing it and is not named. Where a line says someone thinks, fears, wants, hears
  or says something about a person of `cast` or a thing with a picture of its own, the bubble asked or offered is that
  id. The storyboard also offers, without asking, a `bubble` or a `stamp` where a line thinks, hears or refuses
  something, since only you can say what it shows.
- **Empty hands**: over 55 % of the pictures of one person with nothing in anyone's hands (a good film: about 40 %),
  in a plan of 16 pictures or more. Up to three pictures are named, each with a thing already in `things` that this
  person holds elsewhere, the line names, the picture's `does` names or the line's other pictures show: `"holds"` it
  and say what the hands do with it; never a thing that would then show the person with it in one place more than 4
  times. A line is answered once the pictures named in it hold something, even while
  the film's share still names other pictures.
- **Too long with nothing felt**: a stretch over 12 s with no bubble, mark, card or stamp, the director's own
  counted. The picture in its middle is named: a `"stamp"` in the line's own word across a bubble or a thing seen in
  the place (`thing`) where the line refuses, a `"bubble"` of a thing the film already draws where the line names it
  (by its id, so nothing new is drawn), else a mark. A stamp never lies across a thing in the hands or a `by`.
- **One gesture over and over, or none**: one person doing one gesture (wipes, leans, grins; holding aside) on more
  than 3 pictures, a picture doing what the one before it of the same person did, or an idle picture ("arms at his
  sides", "stands still"). At most two pictures are named, each with an act its own line says ("凿" -> chips at the
  block with short blows), never one another person of the line does; a hand's work keeps the tool the person holds
  elsewhere, and a thing that would show one picture over and over is left out.
- **A thing the line describes otherwise**: a line says a thing standing in the place lies, is broken, huge, small or
  covered ("躺着一块巨石") and its look in `things` says nothing of it: the words to add to its `what` (no picture
  changes; answer the line "rewrote" once they are added). When other lines show the thing too, the line gets a thing
  of its own instead (`"block_lying"`, its look with the words added), written into that line's pictures. A thing in the hands, a person the clause names, or a
  clause said of someone or of a feeling ("巨大的压力") is not measured.
- **A thing with no word for it**: a thing without `aka` whose pictures' lines keep saying one word: the word to add
  to its `aka` (no picture changes; answer the line "rewrote" once it is added). A word only the opening and the close
  say is the film's frame, not a name, and is not offered.
- **The ending shows the opening again**: the last line ends on the hook's people in the hook's place with nothing
  new (no other person, no other thing), or shows nothing else. Its last picture is named: the result, or someone's
  reaction to how it ended.

An example's `<...>` copied as it stands into `does`, `bubble`, `card`, `stamp` or `wears` is refused: write your own
words there. Every named line is answered "rewrote" once it is changed as its example shows. It is measured again: still weak the
same way is refused with the fix again, and so is a picture whose hands are still on "it" after its thing was taken
out. "keep" answers a named line only once the measures no longer name it. A plan in which the measures find nothing
is asked only for its two weakest lines.

## 5. Draw in two steps

Call `story(p, "plan")`. It ends with the drawing calls, written for you by id (`draw_many(p, [{"id": ...}])`):
`draw_many` fills each prompt from the plan, built from the person's model sheet, the picture's `does`, the thing's
one description (its own picture is sent beside the sheet) and the look. Give the ids as written; add `"fix"` to an
item to say what was wrong with its last drawing.

1. **Step 1**: the places, the model sheets, the things and three key moments. Run those calls, then look at the
   contact sheet the result shows, picture by picture, and answer for every step 1 picture, the ones that were
   already drawn too: `story(p, "looked", answers={"louvre_plate": "ok: a gallery with four empty hooks in the middle",
   "perugia_tiptoes_bent_legs_painting": "the painting is not in his hands"})`. "ok: " and what the picture shows, in
   words of its own for each picture, or what is wrong in one sentence: that one comes back as a draw call with
   your sentence added as the fix; run it and answer again. The start of the answer decides: "ok", "nothing" or "keep"
   first is fine, anything else is a problem. A picture that will not come out right: make it simpler in the
   screenplay (one person instead of `with` and `touch`, no `by` or `wears`) and direct again, or answer it
   `"skip: <why>"` and it is drawn with step 2. Check: does the place have nothing standing on the floor
   where people stand, and no thing the story removes (a painting on a wall it was stolen from)? Is the person the one
   of the model sheet, in the same clothes? Is the thing in the hands, the same thing every time?
2. **Step 2**: after every step 1 picture was answered "ok", `story(p, "plan")` lists the rest. `draw` and `draw_many`
   refuse every other drawing until then, whatever its id.

Then direct again (`story(p, "direct")`): the director stages the film with the drawings.

## 5b. Compare the drawings and draw the weakest again

Once every drawing is there, `direct`, `plan` and `render` show the comparison sheets the tool makes (no drawing is
spent on them): a row per person (the model sheet first, then every drawing of them at one scale), a row per thing
(its own picture, then every drawing it is in, cut to it, on every sheet of the row), and the places. Render is
refused until they are answered, one entry per row key the result lists. A comparison of more sheets than one result
shows (six) is asked in parts: each part names its sheets and only its rows; `weakest` comes with the last part.

```json
{"perugia": "perugia_bends_lowers_painting: his cap is red, the sheet's is dark",
 "poggi": "same: white beard, round spectacles",
 "painting": "same: gold frame, smiling woman",
 "attic": "same: sloping roof beam, small window",
 "weakest": [{"id": "perugia_sits_shut_trunk", "wrong": "the trunk is drawn half his size",
              "fix": "a trunk as high as his knees, him sitting on its lid"}, ...]}
```

- A person or a thing: the id of the drawing that differs and what differs (it is drawn again with that), or
  `"same: "` and two things you checked, in the row's own words (drawing ids do not count); a difference in one
  drawing goes after "but": `"same: brown coat, but bob_slams_door has a green hat"`. A sentence that says nothing
  differs starts with "same:". A drawing the tool measured (a colour its model sheet does not have) is named with
  that colour: `"perugia_grins: the orange is the gilt frame he holds"`.
- A place: `"same: "` and two things you see on its plate, at least one its words do not name; or what is wrong (the
  plate is drawn again).

Before the sheets are made, code measures what eyes pass over: each person's clothes colour against their words
(`who`) or, without a colour there, their model sheet, in every pose, pair and group drawing; clothes or a face left
see-through; a drawing half see-through in patches (a doubled or faded cap, ghost hair); and a thing drawn with two
or more people at another size against their heads than in its other drawings; a second face in a drawing of one
person (a head drawn again over a bar, behind a shoulder); black reads as the drawing's lines, so a person in
black alone is not measured, and one in black with another colour is measured by that colour (or the white or grey
shirt under a black jacket). The tool mends in the file only what
it is sure of: clothes left paper white or grey on a person holding nothing, and see-through clothes on a person
holding nothing (a held pane of glass or frame is clear by design). Each original is kept in `build/refine/mended`,
shown beside its mend on `mended_sheet.png`, and put back with `"undo": {"<id>": "<what the mend broke>"}`. A
saturated colour that may be a thing nobody named (a gilt frame, a trunk) is asked, not repainted; a held thing's own
colours are never counted as clothes. A mend that changes how big the head reads (people are sized by it) is put
back and the drawing is drawn again instead. When a model sheet and most of its drawings agree on a colour and the
words say another, the result says so once and nothing is repainted: the film is consistent, and changing the words
or drawing again both draw that person's sheet and every drawing again. Doubled drawings
and a thing at the wrong size are drawn again with the tool's fix whatever the answers say, and come back on the pick
sheet like the weakest. A pose whose head reads far off the person's size in their other drawings (arms and a cup
raised over it make the drawing tall) is sized by its height, and render waits until it is drawn again once with the
fix the result gives, or answered `story(p, "looked", answers={"<id>": "keep: <why>"})`; a redraw still off is
sized by its height without another ask. Only an answer starting with "keep" is taken that way: "ok: ..." or what is
wrong goes on to the drawing's own question. A thing held up over the head (the head starts well down the drawing)
keeps the drawing's top under the safe top at the person's head size, smaller if it must; a shot of that person frames
the thing whole, pulling back if it has to. A thing held at the chest never shrinks the person. Marks by a head
(gloom, a question, an idea, sparkles...) keep clear of it in every shot: lifted over it, moved beside it or drawn
smaller, else left out with a warning; a mark that a cut or a new pose would catch in its last moment ends there.
- `weakest`: the weakest drawings of the film (three from twelve drawings, fewer in a small film), each with what is
  wrong and how it should be drawn.

The tool draws them all again and shows a pick sheet, each BEFORE and AFTER side by side. Pick per pair:
`{"perugia_sits_shut_trunk": "after: the trunk is knee high and he sits on it"}` or `"before: <what the new one
broke>"`. Both drawings are measured again: a drawing measured wrong cannot be picked back over a new one that
measures clean, and a new one with a fault the old one had not cannot be picked. A pair kept old gets one more round:
a new `fix` in `weakest`, or `"keep: <why>"`. Then the film is directed again by itself; if that direct is refused,
render waits until a direct goes through. When the drawing tries left cannot cover the redraws, the measured ones are
drawn first, then the rest as named, up to the tries left; with none left `weakest` is a ranking (`{"id", "wrong"}`).
A redraw that does not come out (a busy drawing service) waits: `{"retry": "now"}` draws it again, `{"skip":
"<why>"}` goes on with the old drawings.

## 6. Read the plan

The plan's table has a row per line: every line has a pose change, no hold over three seconds, a cut at least every
two lines, something new on screen every two seconds. The plan marks every problem.

## 7. Look at it

Call `preview(p)`. It shows one still per scene and per shot. Check each still as a viewer would: who is this, what
is happening, can I read the words, is anyone cut off or hidden behind a thing or behind the captions? Fix it in the
picture plan and direct again.

## 8. Check, render, and answer for every sheet

Call `check(p)`, fix what it reports, then `render(p)`. Render watches the film and shows its line sheets first: per
review sheet, every picture of the plan, named `line.picture` (`3.2`), as the frame from its middle beside its
narration line and the plan's words for it. Per sheet, which picture does not show what its line and plan say?
Answer for each sheet, naming a picture id on it: `story(p, "seen", answers={"1": "nothing: 3.2 the policeman
searches the floor, then shrugs under the notice", "2": "5.1: the policeman stands with his back to Peruggia"})`. A
"nothing" answer describes the picture the result names for that sheet. After the first render, also name the
weakest moments of the film (two, three in a film of twenty pictures), not all from one line, and what changes in the
picture (the person, the thing, the place, a size or a position): `"weakest": {"4.2": "he lifts the trunk lid, not
stands beside it", "9.1": "..."}`; each is changed before the next render like a problem, or kept by its id:
`"keep: 4.2 <why it stays>"`. Fix what you named from the picture itself: draw a drawing again
(`draw_many(p, [{"id": "<its id>", "fix": "<what was wrong>"}])`), give a place its own plate, or change the picture
row and direct again. The next render is refused until every sheet was answered, and refused again while a sheet you
named has no drawing, place or picture row of its own changed. A sheet that cannot be fixed is answered again on its
own as `"keep: <why it stays>"`; the other sheets keep their answers.

## 9. Note what you learned

One line with `note(p, ...)` about anything the next film should do differently.

## What makes it good

- Something lands every one or two seconds, on the word that names it.
- People act: what the line says happens on screen, done by the person the line names.
- The plot holds together: the viewer always knows who this is and why it follows from the line before.
- Objects have weight: they are handed over, taken and shown instead of just appearing.
- Few words on screen, large, the key word of the line.
- People are always drawn poses. Never draw a person in code, not even in a custom component.

## Acts instead of pictures

A workspace whose `rules.json` says `"story": {"pictures": false}` writes a line's `does` instead of its pictures; the
director then stages whole scenes of everyone present. Each line: `set`, `does` (who does which act, at most four),
`feel` (a face: `{"zhang": "shock"}`), `thing` (`{"id": "staff", "with": "zhang"}`), `show`, `say`, `elsewhere`.

Call `story(p, "direct", script={...})`. One entry in `lines` for every narration line, with `n` its number. Write
only what the example shows: nothing about pixels, poses or times. For each line you say who does what, to whom, with
what; an act is a word of the table below or what the person does in a few plain words.

Acts of the table (an act that uses a thing needs `what`; any other act can be written in plain words):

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
| `argue` | argues, jabbing a finger | a person | argue, angry, nope; the one acted on: worried, recoil |
| `cheer` | cheers, arms up | - | celebrate, excited |
| `laugh` | laughs | - | laugh, big_smile |
| `cry` | cries | - | cry, sad |
| `think` | thinks, hand on chin | - | think, confused |
| `shock` | jumps in shock | - | shock, recoil |
| `wait` | waits | - | worried, bored |

Feelings: `shock`, `surprised`, `happy`, `proud`, `sad`, `angry`, `scared`, `worried`, `think`, `confused`, `doubt`,
`relieved`, `determined`, `love`, `idea`, `tired`. Each is a face, and most add a drawn mark by the head.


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

A person's `poses` are the drawings the scenes use; `draw` says, for a pose drawn for this film, what the drawing shows,
`holds` names the prop drawn in its hands and `beside` a prop drawn into its picture but not held. A person with
`"tag": false` in a scene gets their name tag in a later scene. A scene starts on a line or on a word, and lasts until the next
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
  middle); without a `zoom` it comes as close as the person needs to fill about 0.6 of the height (mid) or 0.8
  (close), however small they stand. A person with `"crop": true` may have the thing drawn with them run off the top:
  only the head keeps them inside the safe area. `"of": ["ann", "bob"]` frames both heads, and a shot `"at"` a slot frames the heads standing there; the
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
  idea, resolve, dust, splash, speed, burst, star, poof, steam, flash; confetti, rain, snow, petals and bubbles fill the
  picture.
- **sounds**: a sound effect on a word; make one with `sound(p, id, kind, seconds)`.
- **sets**: every scene happens in a set, so the picture is never empty paper. A set the catalogue lacks needs
  `"what"`: one sentence naming the place and four or more things in it, the furniture at the sides; its plate is drawn
  from it with the middle of the floor and the wall behind it clear, where the people stand. A plate with things
  standing in the middle is drawn once more and then reported: people in front of a table or a statue look as if they
  stood on it or held it. A plate that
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

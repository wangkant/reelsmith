// The props contract of the StoryFilm preset: what reelsmith/story.py compiles from story.json. Types only.
// Every `at` / `*_at` is a frame from the clip start (resolve turned the "line:N+s" Times into frames); every
// position is canvas px; asset ids are looked up in `pics` as `${id}_asset` (an id that is not drawn yet is absent
// from `pics`, and its `drawn` flag is false: show a dashed placeholder).
import type { AssetRef } from "./helpers";

export type StoryFilmProps = {
  pics: Record<string, AssetRef>;
  story: StoryDoc;
};

export type StoryDoc = {
  v: 1;
  canvas: [number, number];
  look: StoryLook;
  scenes: StoryScene[];
  /** asset ids the story names that are not in the project yet (placeholders play) */
  undrawn: string[];
  /** a short hash of each narration line's text when compiled (check reports a changed voice) */
  voice: string[];
};

export type StoryLook = {
  /** theme tokens or CSS colours */
  paper: string;
  line: { color: string; weight: number };
  boil: { amount: number; every: number };
  accents: string[];
  words: { font: string; frame: number; tilt: number };
  tag: { size: number; sub: number; fill: string };
  stamp: { size: number; color: string };
  /** "shut": the drawings' mouths stay as drawn; "voice": mouths follow the narration */
  mouths: "shut" | "voice";
  /** the soles' line and a standing figure's height at size 1, px */
  floor: number;
  figure: number;
};

export type StoryScene = {
  id: string;
  at: number;
  end_at: number;
  /** a library component plays this stretch on the story_extra track: draw only the paper */
  component: string | null;
  set: StorySet | null;
  people: StoryPerson[];
  items: StoryItem[];
  /** hard cuts; the first is the scene's own wide start (z 1, centre); a held one may push in `to` by `until_at` */
  shots: { at: number; x: number; y: number; z: number; to?: { x: number; y: number; z: number }; until_at?: number }[];
  /** the stage's own ground: a tint from y to the bottom edge (a blank plate floor, a plate that stops short, a bare
   *  scene), with a drawn edge line when `edge`; `wash` tints the backdrop above it (a blank upper half) */
  ground?: { y: number; wash: boolean; edge: boolean } | null;
  words: StoryWord[];
  marks: StoryMark[];
};

export type StorySet = {
  plate: string;
  plate_drawn: boolean;
  /** pieces drawn over the people, back to front */
  front: string[];
  flip: boolean;
  /** y: the top of the piece; a shelf's rows_y are its boards from the lowest up */
  furniture: { kind: "table" | "shelf" | "counter" | "board"; x0: number; x1: number; y: number; rows: number; rows_y: number[] }[];
};

export type StoryPose = {
  /** the drawing's asset id (not an `asset` key: an undrawn id must not reach the timeline's asset check) */
  pic: string;
  shut?: string; half?: string; blink?: string; blink_open?: string;
  /** feet as a share of the picture width (Pose.feet) */
  feet: number;
  /** Pose.scale: a picture wider than tall is sized by its width, so a lying body matches the standing poses */
  scale?: number;
  drawn: boolean;
  /** Pose.halo: a paper rim around the head over a busy wall, [x, y, r] as shares of the picture (r of its height) */
  halo?: [number, number, number];
  /** Pose.rims: where the rim is drawn and in which colour (the wall's colour there) */
  rims?: { color: string; arcs: [number, number][] }[];
};

export type StoryPerson = {
  /** "ann" or a second copy "ann#2" */
  key: string;
  cast: string;
  name: string;
  role: string;
  /** where the feet stand when not walking; y is the floor */
  x: number; y: number;
  /** Performer's h */
  h: number;
  facing: "right" | "left";
  idle: "breathe" | "still" | "sway" | "bob" | "shiver";
  poses: Record<string, StoryPose>;
  /** pose ids of the walk drawings (Walker); [] slides the current pose */
  walk: string[];
  /** Performer's beats plus a mirror per beat */
  beats: { at: number; pose: string; flip: boolean; dir: number }[];
  /** nudges: stressed words and clause starts while a pose is held */
  nods: { at: number }[];
  /** the person is a Walker between at and end_at, from x0 to x1 (enter: off stage before at) */
  walks: { kind: "enter" | "walk" | "exit"; at: number; end_at: number; x0: number; x1: number; glide?: boolean }[];
  /** visible from on_at; gone from off_at (null: to the scene's end, or after an exit walk) */
  on_at: number;
  enter: "walk" | "drop" | "pop" | "none";
  off_at: number | null;
  exit: "walk" | "pop" | "poof" | "cut" | "none";
  /** the paper colour of the rim around the heads of the poses that have a halo */
  halo?: string;
};

export type StoryItem = {
  /** one copy of a prop on stage */
  id: string;
  prop: string;
  pic: string;
  drawn: boolean;
  w: number; h: number;
  /** its base (bottom centre) where it arrives */
  x: number; y: number;
  at: number;
  by: "pop" | "drop" | "grow" | "none";
  /** in front of the people (held up or carried) */
  front: boolean;
  pile: "stack" | "row" | "shelves" | "scatter" | "grid" | null;
  /** base points: toss and hand go on an arc, drop falls and squashes, tip falls over where it stands */
  /** lift: the arc's height as a share of the canvas height (0: a thing following the same hand) */
  moves: { do: "toss" | "hand" | "drop" | "tip"; at: number; end_at: number; from: [number, number]; to: [number, number]; lift?: number }[];
  leave_at: number | null;
  leave_by: "poof" | "shrink" | "cut" | "off_left" | "off_right" | "none";
  /** its own picture shown inside a drawn thought bubble */
  frame?: "bubble";
  /** the thinker's head, canvas px: where the bubble's trail points */
  aim?: [number, number];
};

export type StoryWord = {
  kind: "card" | "stamp" | "tag" | "label" | "note" | "strike";
  /** "**x**" marks accent words; "\n" breaks a line */
  text: string;
  sub: string;
  at: number;
  until_at: number;
  /** the centre: a label's in the unframed picture (projected with framingAt), every other word's on the screen
   *  (a tag as the shot in force frames its person) */
  x: number; y: number;
  /** the estimated box and the font size, px */
  w: number; h: number; size: number;
  /** a tag's role line, px */
  sub_size?: number;
  font: string;
  style: "plain" | "accent";
  /** a card's row in the words zone */
  row: number | null;
  id: string | null;
  /** tag/label: the person key or prop it names; strike: the card id */
  of: string | null;
  side: "left" | "right" | "top" | "on";
};

export type StoryMark = {
  /** a kit drawing by name: shock ShockLines, anger AngerVein, ..., confetti/rain/snow/petals/bubbles fill the picture */
  mark: string;
  at: number;
  until_at: number | null;
  /** repeat every this many seconds until until_at */
  every_s: number | null;
  x: number; y: number;
  /** a size reference, px */
  r: number;
  area: boolean;
  /** how far a gloom cloud's rain falls, px (it stops over the head) */
  reach?: number;
};

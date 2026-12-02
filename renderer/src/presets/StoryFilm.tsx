// A drawn story film: plays the document the story tool compiles from story.json (scenes on sets, people acting
// drawn poses, props with weight, hard cuts, word cards and marks) with the stage kit. Every time is a frame from the
// clip start and every position canvas px, both worked out in Python, so validation and playback agree.
import React from "react";
import { Img, random, useCurrentFrame } from "remotion";
import {
  actAt, AngerVein, assetSrc, Boil, Bubbles, Burst, Confetti, Cracks, DizzyStars, drop, DustPuff, FocusLines, fontFamily,
  Framing, framingAt, GloomLines, Hearts, IdeaBulb, ImpactFlash, in2, isAsset, LineStyle, MusicNotes, out3, Performer, Petals,
  Poof, popAt, PopMark, prog, Rain, ShockLines, Snow, Sparkles, Splash, SpeedLines, SteamCurls, SweatDrop, Tears, themeColor,
  ToonStar, toss, useClip, useUnit, Walker, walkAt, withAlpha, wob, Zzz,
} from "@reelsmith/kit";
import type { ActOptions, AssetRef, Nudge, Pose, Tokens } from "@reelsmith/kit";
import type { StoryDoc, StoryFilmProps, StoryItem, StoryMark, StoryPerson, StoryScene, StoryWord } from "../kit/story";

type Pics = Record<string, AssetRef | string>;
type Ctx = { f: number; fps: number; W: number; H: number; u: number; pics: Pics; theme: Tokens; doc: StoryDoc };

const refOf = (pics: Pics, id?: string | null): AssetRef | null => {
  const r = id ? pics?.[`${id}_asset`] : undefined;
  return isAsset(r) ? r : null;
};

/** The scene playing at frame f (the first one before it starts, the last one after the narration). */
const sceneAt = (scenes: StoryScene[], f: number): StoryScene | null => {
  let cur: StoryScene | null = scenes[0] ?? null;
  for (const s of scenes) if (f >= s.at) cur = s;
  return cur;
};

/** A dashed box naming what is not drawn yet: the staging reads before the drawing exists. */
function Placeholder({ x, y, w, h, id, ink }: { x: number; y: number; w: number; h: number; id: string; ink: string }) {
  return (
    <div data-noinspect="" style={{
      position: "absolute", left: x, top: y, width: w, height: h, boxSizing: "border-box", border: `6px dashed ${ink}`,
      background: withAlpha(ink, 0.06), color: ink, fontFamily: "monospace", fontSize: Math.max(22, Math.min(44, w / 8)),
      display: "flex", alignItems: "center", justifyContent: "center", textAlign: "center", overflow: "hidden", wordBreak: "break-all",
    }}>{id}</div>
  );
}

// ------------------------------------------------------------------ set

function SetPlate({ sc, c }: { sc: StoryScene; c: Ctx }) {
  const set = sc.set;
  if (!set) return null;
  const ink = themeColor(c.theme, c.doc.look.line.color, "ink");
  const plate = refOf(c.pics, set.plate);
  const full = (r: AssetRef) => {
    const [iw, ih] = r.size && r.size[0] > 0 ? r.size : [c.W, c.H];
    return { position: "absolute" as const, left: 0, top: 0, width: c.W, height: (c.W * ih) / iw,
      transform: set.flip ? "scaleX(-1)" : undefined };
  };
  return plate ? <Img src={assetSrc(plate)} style={full(plate)} />
    : <Placeholder x={c.W * 0.04} y={c.H * 0.04} w={c.W * 0.92} h={c.H * 0.3} id={set.plate} ink={ink} />;
}

/** The stage's own ground where the plate leaves paper: a flat tint from the floor line to the bottom edge (multiplied,
 *  so a drawn floor still shows), a hand-drawn edge and a few texture strokes; `wash` tints the backdrop above. */
function Ground({ sc, c }: { sc: StoryScene; c: Ctx }) {
  const g = sc.ground;
  if (!g) return null;
  const look = c.doc.look;
  const ink = themeColor(c.theme, look.line.color, "ink");
  const tint = themeColor(c.theme, look.accents[1] ?? "gold", "gold");
  const lw = look.line.weight * c.u;
  const { W, H } = c;
  const seed = sc.id;
  const wobble = (y: number, k: string) => {
    let d = `M${-lw} ${y.toFixed(1)}`;
    for (let i = 1; i <= 12; i++) d += ` L${((W + 2 * lw) * i / 12 - lw).toFixed(1)} ${(y + (random(`${seed}${k}${i}`) - 0.5) * 0.006 * H).toFixed(1)}`;
    return d;
  };
  // short strokes across the ground, sparser near the edge, as a pen marks planks or earth
  const strokes = Array.from({ length: 16 }, (_, i) => {
    const r = (k: string) => random(`${seed}g${k}${i}`);
    const y = g.y + (0.08 + 0.9 * Math.pow(r("y"), 0.8)) * (H - g.y);
    const x = r("x") * W, len = (0.05 + 0.08 * r("l")) * W;
    return <path key={i} d={`M${x.toFixed(1)} ${y.toFixed(1)} q${(len / 2).toFixed(1)} ${(-0.004 * H).toFixed(1)} ${len.toFixed(1)} 0`}
      fill="none" stroke={ink} strokeWidth={lw * 0.55} strokeLinecap="round" opacity={0.45} />;
  });
  return (
    <svg width={W} height={H} style={{ position: "absolute", left: 0, top: 0, mixBlendMode: "multiply" }}>
      {g.wash ? <rect x={0} y={0} width={W} height={Math.min(g.y, H)} fill={withAlpha(tint, 0.14)} /> : null}
      {g.y < H ? <>
        <path d={`${wobble(g.y, "e")} L${W + lw} ${H + lw} L${-lw} ${H + lw} Z`} fill={withAlpha(tint, 0.42)} />
        {g.edge ? <path d={wobble(g.y, "e")} fill="none" stroke={ink} strokeWidth={lw} strokeLinecap="round" strokeLinejoin="round" /> : null}
        {strokes}
      </> : null}
    </svg>
  );
}

function SetFront({ sc, c }: { sc: StoryScene; c: Ctx }) {
  if (!sc.set) return null;
  return <>{sc.set.front.map((id) => {
    const r = refOf(c.pics, id);
    if (!r) return null;
    const [iw, ih] = r.size && r.size[0] > 0 ? r.size : [c.W, c.H];
    return <Img key={id} src={assetSrc(r)} style={{ position: "absolute", left: 0, top: 0, width: c.W, height: (c.W * ih) / iw,
      transform: sc.set?.flip ? "scaleX(-1)" : undefined }} />;
  })}</>;
}

function Furniture({ sc, c }: { sc: StoryScene; c: Ctx }) {
  if (!sc.set) return null;
  const look = c.doc.look;
  const ink = themeColor(c.theme, look.line.color, "ink");
  const wood = themeColor(c.theme, look.accents[1] ?? "gold", "gold");
  const lw = look.line.weight * c.u;
  const floor = look.floor;
  const slab = (key: string, x: number, y: number, w: number, h: number, fill = wood) =>
    <rect key={key} x={x} y={y} width={w} height={h} rx={lw * 0.6} fill={fill} stroke={ink} strokeWidth={lw} strokeLinejoin="round" />;
  return (
    <svg width={c.W} height={c.H} style={{ position: "absolute", left: 0, top: 0, overflow: "visible" }}>
      {sc.set.furniture.map((p, i) => {
        const w = p.x1 - p.x0, t = 0.018 * c.H;
        if (p.kind === "table") {
          const leg = Math.max(lw * 1.6, 0.012 * c.W);
          return <g key={i}>
            {slab("l", p.x0 + 0.06 * w, p.y + t, leg, floor - p.y - t)}
            {slab("r", p.x1 - 0.06 * w - leg, p.y + t, leg, floor - p.y - t)}
            {slab("t", p.x0, p.y, w, t)}
          </g>;
        }
        if (p.kind === "counter") return <g key={i}>{slab("b", p.x0, p.y, w, floor - p.y)}{slab("t", p.x0 - 0.02 * w, p.y, w * 1.04, t)}</g>;
        if (p.kind === "shelf") {
          const post = Math.max(lw * 1.4, 0.01 * c.W), board = 0.012 * c.H;
          return <g key={i}>
            {slab("pl", p.x0, p.y, post, floor - p.y)}
            {slab("pr", p.x1 - post, p.y, post, floor - p.y)}
            {[...p.rows_y, floor].map((ry, k) => slab(`b${k}`, p.x0, ry, w, board))}
          </g>;
        }
        return <g key={i}>{slab("w", p.x0, p.y, w, 0.12 * c.H, themeColor(c.theme, "snow"))}</g>;
      })}
    </svg>
  );
}

// ------------------------------------------------------------------ people

/** Where a person's feet are at frame f, and the walk in progress (if any). */
const placeAt = (p: StoryPerson, f: number) => {
  let x = p.x;
  for (const w of [...p.walks].sort((a, b) => a.at - b.at)) {
    if (f >= w.end_at) x = w.x1;
    else if (f >= w.at) return { x: w.x0, walk: w };
    else if (w.kind === "enter") x = w.x0;
  }
  return { x, walk: null };
};

const NOD = 12;
/** A length written in frames at 30 fps, at this film's rate. */
const at30 = (frames: number, fps: number) => Math.max(1, Math.round((frames * fps) / 30));
const WORD_POP_MAX = 1.04;

function Person({ p, c, key2 }: { p: StoryPerson; c: Ctx; key2: string }) {
  const { f, fps, pics } = c;
  const look = c.doc.look;
  const ink = themeColor(c.theme, look.line.color, "ink");
  const exitWalk = p.walks.find((w) => w.kind === "exit");
  if (f < p.on_at || (exitWalk && f >= exitWalk.end_at)) return null;
  const outLen = p.exit === "poof" ? at30(22, fps) : p.exit === "pop" ? at30(6, fps) : 0;
  if (p.off_at !== null && f >= p.off_at + outLen) return null;

  const poses: Record<string, Pose> = {};
  for (const [id, sp] of Object.entries(p.poses)) {
    const src = refOf(pics, sp.pic);
    if (!src) continue;
    const twin = (k?: string) => refOf(pics, k) ?? undefined;
    poses[id] = { src, shut: twin(sp.shut), half: twin(sp.half), blink: twin(sp.blink), blinkOpen: twin(sp.blink_open), feet: sp.feet,
      scale: sp.scale, halo: sp.halo, rims: sp.rims };
  }
  const beats = p.beats.map((b) => ({ at: b.at, pose: b.pose, flip: b.flip, dir: b.dir }));
  // a held drawing never stands dead still: it breathes, shifts its weight and bobs a little (each person on its own
  // rhythm); "still" keeps only the line boil
  const o: ActOptions = p.idle === "still" ? { breath: 0, sway: 0 } : p.idle === "sway" ? { sway: 2.2, swayPeriod: 2.6 }
    : { breath: 0.018, breathPeriod: 2.4 + random(`${p.key}b`) * 0.8, sway: 1.1, swayPeriod: 3.4 + random(`${p.key}s`) * 1.4 };
  const act = actAt(beats, f, { fps, ...o });
  const { x: standX, walk } = placeAt(p, f);
  const h = p.h, y = p.y;

  const nudge = (g: number): Nudge => {
    let dx = 0, dy = 0, rot = 0, sy = 1;
    for (const n of p.nods) {
      const k = g - n.at;
      if (k >= 0 && k < at30(NOD, fps)) {
        const s = Math.sin((Math.PI * k) / at30(NOD, fps));
        dy += 0.016 * h * s; rot += 1.8 * s;
      }
    }
    if (p.idle === "bob") dy -= 0.01 * h * Math.abs(Math.sin((Math.PI * g) / (0.45 * fps)));
    if (p.idle === "breathe") dy -= 0.005 * h * (1 + Math.sin((2 * Math.PI * g) / (2.9 * fps) + 6.28 * random(`${p.key}p`)));
    if (p.idle === "shiver") { dx += 0.004 * h * Math.sin(g * 2.9); rot += 0.6 * Math.sin(g * 3.7); }
    if (p.enter === "drop") {
      const d = drop(g, p.on_at, y - c.H * 1.1, y, { dur: Math.round(0.35 * fps), fps });
      dy += d.y - y; sy *= d.sy;
    }
    return { dx, dy, rot, sy };
  };

  // pop in, pop or shrink out: a scale about the feet
  let s = 1;
  if (p.enter === "pop") { const k = popAt(f - p.on_at); s = k ? (k[0] + k[1]) / 2 : 0; }
  if (p.off_at !== null && f >= p.off_at && p.exit === "pop") s *= 1 - prog(f, p.off_at, outLen);
  const hidePoof = p.exit === "poof" && p.off_at !== null && f >= p.off_at + at30(8, fps);

  let body: React.ReactNode;
  const walkPoses = p.walk.map((id) => poses[id]).filter(Boolean);
  // a person carrying a thing glides in the drawing that holds it, so the thing stays in view
  if (walk && !walk.glide && walkPoses.length && walkPoses.length === p.walk.length) {
    const mirror = (walk.x1 < walk.x0) === (p.facing === "right");
    body = <Walker drawings={walkPoses} x0={walk.x0} x1={walk.x1} at={walk.at} dur={walk.end_at - walk.at} y={y} h={h} flip={mirror} f={f} />;
  } else {
    const w = walk ? walkAt(f, { at: walk.at, dur: walk.end_at - walk.at, x0: walk.x0, x1: walk.x1, h }) : null;
    const x = w ? w.x : standX;
    // gliding without walk drawings: face the way they go
    const turn = !!walk && (walk.x1 < walk.x0) === (p.facing === "right");
    const pose = poses[act.pose];
    body = pose
      ? <Performer poses={poses} beats={beats} x={x} y={y} h={h} f={f} flip={walk ? turn !== act.flip : false} {...o} seed={`${key2}${p.key}`}
          halo={walk ? undefined : p.halo}
          level={look.mouths === "voice" ? undefined : () => 0}
          nudge={(g) => { const n = nudge(g); return { ...n, dy: (n.dy ?? 0) + (w ? w.dy : 0) }; }} />
      : <Placeholder x={x - 0.22 * h} y={y - h} w={0.44 * h} h={h} id={p.poses[act.pose]?.pic ?? `${p.cast}_${act.pose}`} ink={ink} />;
  }
  return (
    <>
      {hidePoof ? null : s === 1 ? body : (
        <div style={{ position: "absolute", left: 0, top: 0, width: c.W, height: c.H, transformOrigin: `${standX}px ${y}px`,
          transform: `scale(${Math.max(0, s)})` }}>{body}</div>
      )}
      {p.exit === "poof" && p.off_at !== null ? <Poof x={standX} y={y - 0.45 * h} at={p.off_at} len={outLen} size={0.7 * h} f={f} /> : null}
    </>
  );
}

// ------------------------------------------------------------------ props

const LEAVE = 9;

function Item({ it, c }: { it: StoryItem; c: Ctx }) {
  const { f, fps, W, H, pics } = c;
  const ink = themeColor(c.theme, c.doc.look.line.color, "ink");
  if (f < it.at) return null;
  const leaveLen = it.leave_by.startsWith("off") ? at30(14, fps) : at30(LEAVE, fps), poofLen = at30(22, fps);
  if (it.leave_at !== null && f >= it.leave_at + (it.leave_by === "cut" ? 0 : leaveLen)) {
    return it.leave_by === "poof" ? <Poof x={it.x} y={it.y - it.h / 2} at={it.leave_at} len={poofLen} size={Math.max(it.w, it.h) * 1.5} f={f} /> : null;
  }
  let x = it.x, y = it.y, sx = 1, sy = 1, rot = 0, s = 1, tip = false;
  if (it.by === "pop") { const k = popAt(f - it.at); if (k) { sx = k[0]; sy = k[1]; } }
  if (it.by === "drop") { const d = drop(f, it.at, it.y - H * 0.7, it.y, { fps }); y = d.y; sx = d.sx; sy = d.sy; }
  if (it.by === "grow") s = out3(prog(f, it.at, at30(12, fps)));
  const started = it.moves.filter((m) => f >= m.at);
  for (const m of started.slice(0, -1)) { x = m.to[0]; y = m.to[1]; if (m.do === "tip") { rot = 90; tip = true; } }
  const m = started[started.length - 1];
  if (m) {
    const len = Math.max(1, m.end_at - m.at);
    if (m.do === "toss" || m.do === "hand") {
      const t = toss(f, m.at, m.from, m.to, len, (m.lift ?? (m.do === "toss" ? 0.16 : 0.05)) * H, m.do === "toss" ? 360 : 0);
      x = t.x; y = t.y; sx = t.sx; sy = t.sy; rot = t.r;
    } else if (m.do === "drop") {
      const d = drop(f, m.at, m.from[1], m.to[1], { dur: len, fps });
      x = m.to[0]; y = d.y; sx = d.sx; sy = d.sy;
    } else {
      x = m.from[0]; y = m.from[1]; tip = true;
      rot = f < m.end_at ? 90 * in2(prog(f, m.at, len)) : 90 + wob(f, m.end_at, -10, 2.2, 3, fps);
    }
  }
  if (it.leave_at !== null && f >= it.leave_at) {
    const k = prog(f, it.leave_at, leaveLen);
    if (it.leave_by === "shrink") s *= 1 - k;
    if (it.leave_by === "off_left") x -= in2(k) * W;
    if (it.leave_by === "off_right") x += in2(k) * W;
  }
  const pic = refOf(pics, it.pic);
  const box: React.CSSProperties = {
    position: "absolute", left: x - it.w / 2, top: y - it.h, width: it.w, height: it.h,
    transformOrigin: tip ? `${it.w}px ${it.h}px` : `${it.w / 2}px ${it.h}px`,
    transform: `rotate(${rot}deg) scale(${sx * s}, ${sy * s})`,
  };
  const poof = it.leave_at !== null && it.leave_by === "poof" && f >= it.leave_at
    ? <Poof x={it.x} y={it.y - it.h / 2} at={it.leave_at} len={poofLen} size={Math.max(it.w, it.h) * 1.5} f={f} /> : null;
  const frame = it.frame === "bubble"
    ? <ThoughtFrame w={it.w} h={it.h} ink={ink} paper={themeColor(c.theme, c.doc.look.paper, "paper")} left={x > W / 2}
        aim={it.aim ? [it.aim[0] - (x - it.w / 2), it.aim[1] - (y - it.h)] : undefined} />
    : null;
  return (
    <>
      {pic ? <div style={box}>{frame}<Img src={assetSrc(pic)} style={{ position: "relative", width: it.w, height: it.h, display: "block" }} /></div>
        : <div style={box}><Placeholder x={0} y={0} w={it.w} h={it.h} id={it.pic} ink={ink} /></div>}
      {poof}
    </>
  );
}

/** A thought bubble drawn round a thing's own picture: a paper-filled cloud of round bumps, its trail of two small
 *  circles toward the thinker's head (`aim`, box px), else below it on the side of the middle. */
function ThoughtFrame({ w, h, ink, paper, left, aim }: {
  w: number; h: number; ink: string; paper: string; left: boolean; aim?: [number, number];
}) {
  const rx = 0.5 * w + 0.22 * Math.max(w, h), ry = 0.5 * h + 0.2 * Math.max(w, h);
  const cx = w / 2, cy = h / 2, n = 11, stroke = Math.max(3, 0.012 * Math.max(w, h));
  const bumps = Array.from({ length: n }, (_, i) => {
    const a = (2 * Math.PI * i) / n;
    return { x: cx + rx * Math.cos(a), y: cy + ry * Math.sin(a), r: 0.36 * Math.min(rx, ry) };
  });
  const side = left ? -1 : 1, tr = 0.09 * Math.min(rx, ry);
  let trail = [{ x: cx + side * 0.62 * rx, y: cy + 1.18 * ry, r: tr * 1.5 }, { x: cx + side * 0.86 * rx, y: cy + 1.42 * ry, r: tr }];
  if (aim) {
    const dx = aim[0] - cx, dy = aim[1] - cy, dist = Math.hypot(dx, dy);
    const ux = dx / Math.max(dist, 1e-6), uy = dy / Math.max(dist, 1e-6);
    // the cloud's edge that way, past its bumps; the two circles step from there toward the head
    const edge = 1 / Math.hypot(ux / rx, uy / ry) + 0.36 * Math.min(rx, ry);
    const d1 = edge + 2.2 * tr, d2 = Math.min(edge + 5.2 * tr, dist - 2 * tr);
    if (d2 > d1) trail = [{ x: cx + ux * d1, y: cy + uy * d1, r: tr * 1.5 }, { x: cx + ux * d2, y: cy + uy * d2, r: tr }];
  }
  const pad = Math.max(rx, ry);
  return (
    <svg style={{ position: "absolute", left: -pad, top: -pad, overflow: "visible" }} width={w + 2 * pad} height={h + 2 * pad}>
      <g transform={`translate(${pad} ${pad})`}>
        {bumps.map((b, i) => <circle key={`o${i}`} cx={b.x} cy={b.y} r={b.r} fill={paper} stroke={ink} strokeWidth={stroke * 2} />)}
        {bumps.map((b, i) => <circle key={`i${i}`} cx={b.x} cy={b.y} r={b.r} fill={paper} />)}
        <ellipse cx={cx} cy={cy} rx={rx} ry={ry} fill={paper} />
        {trail.map((t, i) => <circle key={`t${i}`} cx={t.x} cy={t.y} r={t.r} fill={paper} stroke={ink} strokeWidth={stroke} />)}
      </g>
    </svg>
  );
}

// ------------------------------------------------------------------ marks

const DEFAULT_LEN: Record<string, number> = { shock: 24, flash: 3, burst: 14, dust: 22, splash: 24, speed: 10, poof: 22, star: 20 };

function Mark({ m, sc, c, at }: { m: StoryMark; sc: StoryScene; c: Ctx; at: number }) {
  const { f, fps, W, H } = c;
  const r = m.r, x = m.x, y = m.y;
  const len = m.until_at !== null && m.every_s === null ? Math.max(4, m.until_at - at) : at30(DEFAULT_LEN[m.mark] ?? 60, fps);
  const area = { x: 0, y: 0, w: W, h: H, at, len: (m.until_at ?? sc.end_at) - at, f };
  const k = { x, y, at, len, f, seed: `${m.mark}${at}` };
  switch (m.mark) {
    case "shock": return <ShockLines {...k} size={r * 1.1} />;
    case "anger": return <AngerVein {...k} size={r * 0.6} />;
    case "sweat": return <SweatDrop {...k} size={r * 0.36} />;
    case "question": return <PopMark {...k} kind="?" size={r * 1.1} />;
    case "exclaim": return <PopMark {...k} kind="!" size={r * 1.1} />;
    case "sparkles": return <Sparkles {...k} r={r} size={r * 0.3} />;
    // a determined beat: one bold glint by the eye, not a start of surprise
    case "resolve": return <Sparkles {...k} n={1} r={r * 0.25} size={r * 0.55} seed={`resolve${at}`} />;
    case "tears": return <Tears {...k} size={r * 0.26} />;
    case "hearts": return <Hearts {...k} size={r * 0.37} />;
    case "idea": return <IdeaBulb {...k} size={r} />;
    case "gloom": return <GloomLines {...k} size={r * 1.4} reach={m.reach ?? undefined} />;
    case "dizzy": return <DizzyStars {...k} size={r * 1.7} />;
    case "zzz": return <Zzz {...k} size={r * 0.46} />;
    case "music": return <MusicNotes {...k} size={r * 0.5} />;
    case "burst": return <Burst {...k} r={r * 0.8} />;
    case "star": return <ToonStar x={x} y={y} at={at} len={len} r={r * 0.35} f={f} />;
    case "dust": return <DustPuff {...k} w={r * 1.7} />;
    case "splash": return <Splash {...k} w={r * 1.2} />;
    case "speed": return <SpeedLines x={x} y={y} at={at} life={len} len={r * 1.6} seed={k.seed} f={f} />;
    case "poof": return <Poof {...k} size={r * 2} />;
    case "steam": return f < at + len ? <SteamCurls x={x} y={y} at={at} scale={r / 150} f={f} /> : null;
    case "cracks": return f < at + Math.max(len, (m.until_at ?? sc.end_at) - at) ? <Cracks x={x} y={y} at={at} reach={r * 2} seed={k.seed} f={f} /> : null;
    case "flash": return <ImpactFlash x={0} y={0} w={W} h={H} at={at} len={Math.min(3, len)} cx={x} cy={y} f={f} />;
    case "focus": return <FocusLines x={0} y={0} w={W} h={H} at={at} len={len} cx={x} cy={y} f={f} />;
    case "confetti": return <Confetti {...area} />;
    case "rain": return <Rain {...area} />;
    case "snow": return <Snow {...area} />;
    case "petals": return <Petals {...area} />;
    case "bubbles": return <Bubbles {...area} />;
    default: return null;
  }
}

/** Every start of a mark: once, or every `every_s` until `until_at`. */
const markStarts = (m: StoryMark, fps: number, end: number): number[] => {
  if (m.every_s === null || !(m.every_s > 0)) return [m.at];
  const step = Math.max(1, m.every_s * fps), until = m.until_at ?? end, out: number[] = [];
  for (let t = m.at; t < until && out.length < 120; t += step) out.push(Math.round(t));
  return out;
};

// ------------------------------------------------------------------ words

/** "**x**" runs take the accent colour. */
const runs = (text: string, accent: string) =>
  text.split(/(\*\*[^*]+\*\*)/).filter(Boolean).map((t, i) =>
    t.startsWith("**") && t.endsWith("**") ? <span key={i} style={{ color: accent }}>{t.slice(2, -2)}</span> : <span key={i}>{t}</span>);

function Word({ w, c, sc }: { w: StoryWord; c: Ctx; sc: StoryScene }) {
  const { f, fps, W, H, u, theme } = c;
  const look = c.doc.look;
  const ink = themeColor(theme, look.line.color, "ink");
  const paper = themeColor(theme, "snow");
  const accent = themeColor(theme, look.accents[0] ?? "accent", "accent");
  const j = f - w.at, j30 = (j * 30) / fps;
  // words pop without growing past their measured width (the story tool fits them to the safe area)
  const pop = (popAt(j) ?? [0, 0]).map((v) => Math.min(v, WORD_POP_MAX));
  const font = fontFamily(w.font);
  const base: React.CSSProperties = { position: "absolute", left: w.x, top: w.y, whiteSpace: "pre", textAlign: "center",
    fontFamily: font, lineHeight: 1.15 };
  if (w.kind === "card") {
    const filled = w.style === "accent";
    const tilt = ((w.row ?? 0) % 2 ? 1 : -1) * look.words.tilt;
    return <div style={{ ...base, fontSize: w.size, color: filled ? paper : ink, background: filled ? accent : paper,
      border: `${look.words.frame * u}px solid ${ink}`, borderRadius: w.size * 0.14, padding: `${w.size * 0.06}px ${w.size * 0.36}px`,
      transform: `translate(-50%, -50%) rotate(${tilt}deg) scale(${pop[0]}, ${pop[1]})` }}>{runs(w.text, filled ? ink : accent)}</div>;
  }
  if (w.kind === "stamp") {
    const k = out3(prog(f, w.at, at30(7, fps))), color = themeColor(theme, look.stamp.color, "accent");
    const shake = j30 < 10 ? Math.sin(j30 * 2.6) * (10 - j30) * 0.6 * u : 0;
    return <div style={{ ...base, fontSize: w.size, color, border: `${w.size * 0.07}px solid ${color}`, borderRadius: w.size * 0.1,
      padding: `${w.size * 0.04}px ${w.size * 0.24}px`, letterSpacing: w.size * 0.05, opacity: Math.min(1, k * 1.5) * 0.95,
      mixBlendMode: "multiply", background: withAlpha(paper, 0.35),
      transform: `translate(calc(-50% + ${shake}px), -50%) rotate(-8deg) scale(${2.2 - 1.2 * k})` }}>{runs(w.text, ink)}</div>;
  }
  if (w.kind === "tag") {
    const fill = themeColor(theme, look.tag.fill, "accent");
    return <div style={{ ...base, color: paper, background: fill, border: `${look.words.frame * u}px solid ${ink}`, borderRadius: w.size * 0.3,
      padding: `${w.size * 0.06}px ${w.size * 0.4}px`, transform: `translate(-50%, -50%) scale(${pop[0]}, ${pop[1]})` }}>
      <div style={{ fontSize: w.size }}>{w.text}</div>
      {w.sub ? <div style={{ fontSize: w.sub_size ?? look.tag.sub * u, opacity: 0.92 }}>{w.sub}</div> : null}
    </div>;
  }
  if (w.kind === "label") {
    // a label sits on its object as the shot frames it
    const v = framingAt(sc.shots, f, W, H, [W, H]);
    const lx = W / 2 + (w.x - v.x) * v.z, ly = H / 2 + (w.y - v.y) * v.z;
    return <div style={{ ...base, left: lx, top: ly, fontSize: w.size, color: ink, background: withAlpha(paper, 0.88),
      borderRadius: w.size * 0.2, padding: `0 ${w.size * 0.25}px`,
      transform: `translate(-50%, -50%) scale(${pop[0] * v.z}, ${pop[1] * v.z})` }}>
      {runs(w.text, accent)}</div>;
  }
  if (w.kind === "note") {
    return <div style={{ ...base, fontSize: w.size, color: ink, background: withAlpha(paper, 0.92), padding: `0 ${w.size * 0.3}px`,
      borderRadius: w.size * 0.2, border: `${Math.max(2, look.words.frame * u * 0.5)}px solid ${withAlpha(ink, 0.5)}`, opacity: Math.min(1, j / at30(6, fps)), transform: "translate(-50%, -50%)" }}>{w.text}</div>;
  }
  // strike: a line drawn through the card it names
  const grow = out3(prog(f, w.at, at30(6, fps)));
  return <div style={{ position: "absolute", left: w.x - (w.w * 1.08 * grow) / 2, top: w.y - Math.max(8, w.size * 0.06) / 2,
    width: w.w * 1.08 * grow, height: Math.max(8 * u, w.size * 0.09), background: accent, borderRadius: 99,
    transform: "rotate(-7deg)" }} />;
}

// ------------------------------------------------------------------ the film

export default function StoryFilm({ props }: { props: StoryFilmProps }) {
  const f = useCurrentFrame();
  const { w: W, h: H, fps, theme } = useClip();
  const u = useUnit();
  const doc = props?.story;
  if (!doc || !Array.isArray(doc.scenes)) throw new Error("StoryFilm: props.story is missing; it is written by the story tool");
  const c: Ctx = { f, fps, W, H, u, pics: props.pics ?? {}, theme, doc };
  const look = doc.look;
  const paper = themeColor(theme, look.paper, "paper");
  const sc = sceneAt(doc.scenes, f);
  const n = sc ? doc.scenes.indexOf(sc) : 0;
  const bg: React.CSSProperties = { position: "absolute", left: 0, top: 0, width: W, height: H, background: paper, overflow: "hidden" };
  if (!sc || sc.component) return <div style={bg} />;
  const live = (w: StoryWord) => f >= w.at && f < w.until_at;
  return (
    <div style={bg}>
      <Framing cuts={sc.shots} scene={[W, H]} f={f}>
        <LineStyle color={themeColor(theme, look.line.color, "ink")} weight={look.line.weight * u} paper={themeColor(theme, "snow")}
          spark={themeColor(theme, look.accents[1] ?? "gold", "gold")}>
          {/* the set holds still and the people and things boil on it, so they read as alive, not pasted */}
          <SetPlate sc={sc} c={c} />
          <Ground sc={sc} c={c} />
          <Furniture sc={sc} c={c} />
          <Boil amount={look.boil.amount} every={look.boil.every} seed={1 + (n % 7)} f={f}>
            {sc.items.filter((it) => !it.front).map((it) => <Item key={it.id} it={it} c={c} />)}
            {sc.people.map((p) => <Person key={p.key} p={p} c={c} key2={sc.id} />)}
            {sc.items.filter((it) => it.front).map((it) => <Item key={it.id} it={it} c={c} />)}
          </Boil>
          <SetFront sc={sc} c={c} />
          <Boil amount={look.boil.amount} every={look.boil.every} seed={3 + (n % 7)} f={f}>
            {sc.marks.flatMap((m, i) => markStarts(m, fps, sc.end_at).map((at) => <Mark key={`${i}.${at}`} m={m} sc={sc} c={c} at={at} />))}
          </Boil>
        </LineStyle>
      </Framing>
      {sc.words.filter(live).map((w, i) => <Word key={i} w={w} c={c} sc={sc} />)}
    </div>
  );
}

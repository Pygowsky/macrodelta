import type { Frame, Spot } from './api.ts'

// Summoner's Rift bounds. Game y grows upwards and screen y grows downwards, so y is inverted.
export const BOUNDS = { minX: -120, minY: -120, maxX: 14870, maxY: 14980 }
export const MAP_SIZE = 1000
export const toScreen = (x: number, y: number) => ({
  x: (x - BOUNDS.minX) / (BOUNDS.maxX - BOUNDS.minX) * MAP_SIZE,
  y: (BOUNDS.maxY - y) / (BOUNDS.maxY - BOUNDS.minY) * MAP_SIZE,
})

// The replay window, in seconds from the take.
export const FROM = -60, TO = 60
/** GRID sends positions only with game events, so quiet stretches have none. Shorter pauses than this are not worth flagging. */
export const GAP_S = 10

export interface Gap { from: number; to: number; reason: 'before' | 'silent' | 'ended' }

/** Stretches of the window without positions, GAP_S or longer. gameEnd is the end of the game in seconds from the take. */
export function findGaps(frames: Frame[], gameEnd: number): Gap[] {
  const gaps: Gap[] = []
  const add = (from: number, to: number, reason: Gap['reason']) => { if (to - from >= GAP_S) gaps.push({ from, to, reason }) }
  if (!frames.length) return gaps
  add(FROM, frames[0].offset_s, 'before')
  for (let i = 0; i + 1 < frames.length; i++) add(frames[i].offset_s, frames[i + 1].offset_s, 'silent')
  const last = frames[frames.length - 1].offset_s
  add(last, TO, gameEnd - last < GAP_S ? 'ended' : 'silent')
  return gaps
}

/** The gap that t is inside. Both ends of a gap are real snapshots, so they do not count. */
export const gapAt = (gaps: Gap[], t: number) => gaps.find(g => g.from < t && t < g.to) ?? null

/** Playback rate across a gap: a 20s gap takes 1.2s to watch, any gap 0.8s to 2s, and never slower than normal playback. */
export const gapRate = (gap: Gap, speed: number) => Math.max(speed, (gap.to - gap.from) / Math.min(2, Math.max(.8, (gap.to - gap.from) * .06)))

/** The replay time after watching for some real seconds, faster inside gaps and at normal speed everywhere else. */
export function advance(t: number, seconds: number, speed: number, gaps: Gap[]) {
  while (t < TO) {
    const gap = gaps.find(g => g.from <= t && t < g.to)
    const next = gap ? gap.to : Math.min(TO, ...gaps.filter(g => g.from > t).map(g => g.from))
    const rate = gap ? gapRate(gap, speed) : speed
    if (t + seconds * rate < next) return t + seconds * rate
    seconds -= (next - t) / rate
    t = next
  }
  return t
}

type Point = { x: number; y: number }
const known = (s: Spot | undefined): s is Spot & Point => s !== undefined && s.x !== null && s.y !== null

/** Whether two snapshots of one player may be joined: both alive, no recall, teleport or respawn, and no missing snapshot. */
export function connected(a: Frame, b: Frame, slot: number, step: number) {
  const from = a.players[slot], to = b.players[slot]
  return known(from) && known(to) && from.alive && to.alive && !to.jump && b.offset_s - a.offset_s <= step
}

/** Path of one player between from and to, as separate polylines that never cross a break. */
export function trail(frames: Frame[], slot: number, step: number, from: number, to: number): Point[][] {
  const lines: Point[][] = []
  let line: Point[] = []
  for (let i = 0; i + 1 < frames.length; i++) {
    const a = frames[i], b = frames[i + 1]
    if (!connected(a, b, slot, step)) { line = []; continue }
    const start = Math.max(from, a.offset_s), end = Math.min(to, b.offset_s)
    if (start >= end) continue
    if (!line.length) lines.push(line = [between(a, b, slot, start)])
    line.push(between(a, b, slot, end))
  }
  return lines
}

function between(a: Frame, b: Frame, slot: number, t: number): Point {
  const from = a.players[slot] as Spot & Point, to = b.players[slot] as Spot & Point
  const share = (t - a.offset_s) / (b.offset_s - a.offset_s)
  return { x: from.x + (to.x - from.x) * share, y: from.y + (to.y - from.y) * share }
}

/** Where to draw a player at time t. Across a break the last snapshot is held, never moved. */
export function spotAt(frames: Frame[], slot: number, step: number, t: number): (Point & { alive: boolean }) | null {
  if (!frames.length) return null
  let i = frames.length - 1
  while (i > 0 && frames[i].offset_s > t) i--
  const a = frames[i], b = frames[i + 1], here = a.players[slot]
  if (!known(here)) return null
  if (b && t > a.offset_s && connected(a, b, slot, step)) return { ...between(a, b, slot, t), alive: true }
  return { x: here.x, y: here.y, alive: here.alive }
}

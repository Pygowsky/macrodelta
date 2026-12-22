import type { Frame, Spot } from './api.ts'

// Summoner's Rift bounds. Game y grows upwards and screen y grows downwards, so y is inverted.
export const BOUNDS = { minX: -120, minY: -120, maxX: 14870, maxY: 14980 }
export const MAP_SIZE = 1000
export const toScreen = (x: number, y: number) => ({
  x: (x - BOUNDS.minX) / (BOUNDS.maxX - BOUNDS.minX) * MAP_SIZE,
  y: (BOUNDS.maxY - y) / (BOUNDS.maxY - BOUNDS.minY) * MAP_SIZE,
})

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

/** Where to draw a player at time t. Across a break the last snapshot is held; stale marks a missing snapshot. */
export function spotAt(frames: Frame[], slot: number, step: number, t: number): (Point & { alive: boolean; stale: boolean }) | null {
  if (!frames.length) return null
  let i = frames.length - 1
  while (i > 0 && frames[i].offset_s > t) i--
  const a = frames[i], b = frames[i + 1], here = a.players[slot]
  if (!known(here)) return null
  if (b && t > a.offset_s && connected(a, b, slot, step)) return { ...between(a, b, slot, t), alive: true, stale: false }
  return { x: here.x, y: here.y, alive: here.alive, stale: Math.abs(t - a.offset_s) > step }
}

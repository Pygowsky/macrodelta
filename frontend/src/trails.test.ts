import assert from 'node:assert/strict'
import { test } from 'node:test'
import type { Frame } from './api.ts'
import { spotAt, toScreen, trail } from './trails.ts'

const frame = (offset_s: number, x: number | null, alive = true, jump = false): Frame => ({ offset_s, players: [{ slot: 0, x, y: x === null ? null : 100, alive, jump }] })
const xs = (lines: { x: number }[][]) => lines.map(line => line.map(p => p.x))
const all = (frames: Frame[]) => xs(trail(frames, 0, 5, -60, 60))

test('a walk is one line', () => assert.deepEqual(all([frame(0, 0), frame(5, 10), frame(10, 20)]), [[0, 10, 20]]))
test('a recall or teleport breaks the line', () => assert.deepEqual(all([frame(0, 0), frame(5, 10), frame(10, 9000, true, true), frame(15, 9010)]), [[0, 10], [9000, 9010]]))
test('a death breaks the line until the player moves again', () => assert.deepEqual(all([frame(0, 0), frame(5, 10), frame(10, 12, false), frame(15, 500, true, true), frame(20, 510)]), [[0, 10], [500, 510]]))
test('missing snapshots and positions break the line', () => {
  assert.deepEqual(all([frame(0, 0), frame(5, 10), frame(15, 30), frame(20, 40)]), [[0, 10], [30, 40]])
  assert.deepEqual(all([frame(0, 0), frame(5, null), frame(10, 20)]), [])
})
test('the line is clipped to the requested time', () => assert.deepEqual(xs(trail([frame(0, 0), frame(5, 10), frame(10, 20)], 0, 5, 2.5, 7.5)), [[5, 10, 15]]))
test('a marker never glides across a jump', () => {
  const frames = [frame(0, 0), frame(5, 9000, true, true)]
  assert.equal(spotAt(frames, 0, 5, 4.9)?.x, 0)
  assert.equal(spotAt(frames, 0, 5, 5)?.x, 9000)
  assert.equal(spotAt([frame(0, 0), frame(5, 10)], 0, 5, 2.5)?.x, 5)
})
test('blue base is bottom left, red base top right, and the pits are on their river sides', () => {
  const [blue, red, dragon, baron] = [toScreen(1572, 1678), toScreen(13243, 13235), toScreen(9837, 4397), toScreen(5007, 10471)]
  assert.ok(blue.x < 200 && blue.y > 800 && red.x > 800 && red.y < 200)
  assert.ok(dragon.x > 500 && dragon.y > 500 && baron.x < 500 && baron.y < 500)
})

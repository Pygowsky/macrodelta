import assert from 'node:assert/strict'
import { test } from 'node:test'
import type { Frame } from './api.ts'
import { advance, findGaps, gapAt, gapRate, spotAt, toScreen, trail } from './trails.ts'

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
const at = (...offsets: number[]) => offsets.map(o => frame(o, o * 10))
const every5 = (from: number, to: number) => Array.from({ length: (to - from) / 5 + 1 }, (_, i) => from + i * 5)
// Take 15618: nothing between -55s and -35s, and the last snapshot is at +55s.
const take15618 = at(-60, -55, ...every5(-35, 55))

test('only gaps of 10s or more are flagged', () => {
  assert.deepEqual(findGaps(take15618, 800), [{ from: -55, to: -35, reason: 'silent' }])
  assert.deepEqual(findGaps(at(...every5(-60, 60)), 800), [])
  assert.deepEqual(findGaps(at(...every5(-60, 0), ...every5(10, 60)), 800), [{ from: 0, to: 10, reason: 'silent' }])
  assert.deepEqual(findGaps([], 800), [])
})
test('a repeated snapshot is not a gap', () => assert.deepEqual(findGaps(every5(-60, 60).map(o => frame(o, 7)), 800), []))
test('gaps at the edges say whether the game had ended', () => {
  assert.deepEqual(findGaps(at(...every5(-45, 20)), 22), [{ from: -60, to: -45, reason: 'before' }, { from: 20, to: 60, reason: 'ended' }])
  assert.equal(findGaps(at(...every5(-60, 40)), 800)[0].reason, 'silent')
})
test('the snapshots at both ends of a gap are real', () => {
  const gaps = findGaps(take15618, 800)
  assert.deepEqual([-55, -54.5, -45, -35.5, -35, -28].map(t => gapAt(gaps, t) !== null), [false, true, true, true, false, false])
})
test('icons hold through a gap, snap at its end, and no line crosses it', () => {
  assert.deepEqual([-54, -45, -35.1].map(t => spotAt(take15618, 0, 5, t)?.x), [-550, -550, -550])
  assert.equal(spotAt(take15618, 0, 5, -35)?.x, -350)
  assert.deepEqual(xs(trail(take15618, 0, 5, -60, -25)), [[-600, -550], [-350, -300, -250]])
})
test('playback speeds through gaps only, and takes 1 to 2 seconds for a 20s gap', () => {
  const gaps = findGaps(take15618, 800)
  for (const speed of [5, 10, 20]) {
    const wall = 20 / gapRate(gaps[0], speed)
    assert.ok(wall >= 1 && wall <= 2, `${speed}x takes ${wall}s`)
    assert.ok(Math.abs(advance(-55, wall / 2, speed, gaps) - -45) < 1e-9)
    assert.equal(advance(0, 1, speed, gaps), speed)
  }
  // One long frame gives the same result as many short ones, and playback stops at the end.
  let t = -60
  for (let i = 0; i < 400; i++) t = advance(t, .01, 5, gaps)
  assert.ok(Math.abs(t - advance(-60, 4, 5, gaps)) < 1e-6 && t > -35)
  assert.equal(advance(50, 60, 10, gaps), 60)
})
test('blue base is bottom left, red base top right, and the pits are on their river sides', () => {
  const [blue, red, dragon, baron] = [toScreen(1572, 1678), toScreen(13243, 13235), toScreen(9837, 4397), toScreen(5007, 10471)]
  assert.ok(blue.x < 200 && blue.y > 800 && red.x > 800 && red.y < 200)
  assert.ok(dragon.x > 500 && dragon.y > 500 && baron.x < 500 && baron.y < 500)
})

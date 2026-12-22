import assert from 'node:assert/strict'
import test from 'node:test'
import { answersFor, graphicsAfter, longGap, openQuestions, payload, runText, shownChanges, suggested, timeText, totals } from '../src/lib/shortCleanup.js'

const change = (id, kind, extra = {}) => ({ id, kind, can_keep: true, why: ['x'], sign: `s-${id}`, ...extra })
const short = { id: 'sh_1', changes: [change('b1', 'words'), change('b2', 'off', { can_keep: false }), change('b3', 'ask'), change('b4', 'confirm'), change('b5', 'design')] }

test('every row starts on the suggested fix, except a question', () => {
  assert.deepEqual(short.changes.map(suggested), ['fix', 'off', null, 'fix', 'fix'])
  for (const c of short.changes) if (suggested(c)) assert.equal(answersFor(c)[0].value, suggested(c))
  assert.equal(openQuestions(short), 1)
  assert.equal(openQuestions(short, { b3: 'keep' }), 0)
})

test("someone else's quote with no source can't simply be kept", () => {
  assert.deepEqual(answersFor(short.changes[1]).map((a) => a.value), ['off'])
})

test('an unanswered question comes off, never stays by default', () => {
  assert.deepEqual(payload([short], {}), [{ id: 'sh_1', edited: false, choices: { b1: 'fix', b2: 'off', b3: 'off', b4: 'fix', b5: 'fix' }, signs: { b1: 's-b1', b2: 's-b2', b3: 's-b3', b4: 's-b4', b5: 's-b5' } }])
  assert.equal(payload([short], { sh_1: { b3: 'keep' } })[0].choices.b3, 'keep')
  assert.deepEqual(payload([short], {}, { sh_1: true }), [])
})

test('a card filed under the wrong design is not listed or counted', () => {
  assert.equal(shownChanges(short).length, 4)
  assert.deepEqual(totals([short]), { words: 1, trim: 0, off: 1, check: 2 })
})

test('the graphics count and the long gap follow his answers', () => {
  const s = { ...short, graphics: 9, gap: 20 }
  assert.deepEqual([graphicsAfter(s), longGap(s)], [7, 20])
  assert.deepEqual([graphicsAfter(s, { b3: 'keep' }), longGap(s, { b3: 'keep' })], [8, 0])
  assert.equal(graphicsAfter({ graphics: 4, changes: [change('banner', 'off')] }), 4)
})

test('the time is said the way he would say it', () => {
  assert.deepEqual([1, 6, 23, 67, 95].map(timeText), ['about 1 minute', 'about 6 minutes', 'about 25 minutes', 'about an hour', 'about 1.5 hours'])
})

test('progress counts the one being made', () => {
  assert.deepEqual(runText({ done: ['a'], failed: [], skipped: ['b'], todo: ['d', 'e'], now: 'c' }), { made: 1, all: 5, at: 3 })
})

import test from 'node:test'
import assert from 'node:assert/strict'
import { cardFor, howItGrows, rowTitle, rows, whyNow } from '../src/lib/moveRows.js'

const due = { key: 'due:GOOD', kind: 'due', ticker: 'GOOD', days: 10, times: 2.1, result: { state: 'open' } }
const five = { key: 'series:five:2027-01', kind: 'series', ticker: '5 STOCKS', title: 'FIVE (JAN. 2027)', from: '2026-12-25', to: '2026-12-31', date: '2026-12-26', last: '2026-12-01', n: 6, times: 1.1, now: true }
const steps = ['before', 'stream', 'after'].map((step, i) => ({ step, date: `2027-01-2${7 + i}`, title: `T ${step}` }))
const event = { key: 'earnings:GOOD', kind: 'earnings', ticker: 'GOOD', name: 'Good', date: '2027-01-28', sure: false, when: '', next: 'before', steps, last: { before: { watch: 10 }, stream: { watch: 20 } }, now: false }
const look = { at: 'x', old: '', verdict: 'enough', facts: [], angles: [{ question: 'Can Good win?', why: 'News.', fresh: 3, facts: [], points: [] }] }

test('a closed row says why now and what it brings', () => {
  assert.equal(whyNow({ ...due, earnings: { date: '2027-01-28', sure: false } }, look), "Your last one was 10 days ago. There are 3 new facts from the last 30 days. It reports earnings likely around Jan 28.")
  assert.equal(howItGrows(due), 'Your GOOD videos get 2.1x the watch hours of your usual video.')
  assert.match(howItGrows(due, { people: { say: 'many', rate: 9.2 }, usual: 4.6 }), /, and 9\.2 new subscribers per 1,000 clicks \(usual 4\.6\)\.$/)
  assert.match(whyNow({ kind: 'interview', days: null }), /^$/)
})

test('a new card is filled in, so only the day is left', () => {
  assert.equal(cardFor(due, look).title, 'Can Good win?')
  assert.deepEqual(cardFor(due), { ticker: 'GOOD', title: 'GOOD update' })
  assert.deepEqual(cardFor(five), { ticker: '5 STOCKS', title: 'FIVE (JAN. 2027)', target_date: '2026-12-26' })
  assert.deepEqual([cardFor(event).title, cardFor(event, null, 'after').target_date], ['T before', '2027-01-29'])
  assert.deepEqual(cardFor({ kind: 'interview' }), { ticker: '', title: 'CEO interview' })
})

test('the series does not promise more than it brings', () => {
  assert.equal(rowTitle(five), 'Make your five stocks video for January')
  assert.match(howItGrows(five), /about as many watch hours as your usual video/)
  assert.match(howItGrows({ ...five, times: 0.6 }), /fewer watch hours than/)
  assert.ok(!howItGrows({ ...five, times: null }).includes('watch hours'))
})

test('earnings say how sure the day is, and when a video on it is weak', () => {
  assert.equal(whyNow(event), 'Good reports likely around Jan 28.')
  assert.equal(whyNow({ ...event, steps: steps.map((s) => ({ ...s, gone: s.step !== 'after' })) }), 'Good reported on Jan 28.')
  assert.equal(whyNow({ ...event, sure: true, when: 'after' }), 'Good reports on Jan 28, after the market closes.')
  assert.equal(howItGrows(event, { streams: { times: 1.54 } }), 'Last time you made 2 uploads from it, together 30 watch hours.')
  assert.match(howItGrows({ ...event, now: true }, { streams: { times: 1.54 } }), /three uploads: .* get 1\.5x the watch hours of your usual one\.$/)
  assert.match(howItGrows({ ...event, times: 0.4 }), /only 0\.4x your usual, so the livestream may be enough\.$/)
  assert.deepEqual([rowTitle(event), rowTitle({ ...event, now: true }), rowTitle({ ...event, now: true, next: 'stream' })], ['Good earnings', 'Make your Good earnings prediction', 'Go live for Good earnings'])
})

test('what has a date comes first, dismissed and doubled ones are left out', () => {
  const data = { moves: [due, { ...due, key: 'a', under: true }, { ...due, key: 'b', result: { state: 'skipped' } }], plans: { list: [five, event] } }
  const { now, later } = rows(data)
  assert.deepEqual([now.map((m) => m.key), later.map((m) => m.key)], [['series:five:2027-01', 'due:GOOD'], ['earnings:GOOD']])
  assert.deepEqual(rows({ moves: [due], plans: { on: false } }).later, [])
})

import test from 'node:test'
import assert from 'node:assert/strict'
import { arrange, clock, isoDay, laterShow, pct, watchRows } from '../src/lib/marketNews.js'

const story = (id, batch, rank, more = {}) => ({ id, batch, rank, sector: 'chips', time: '', updates: [], ...more })
const data = {
  sectors: [{ key: 'macro', name: 'Markets' }, { key: 'chips', name: 'Chips' }],
  batches: [{ id: 'empty' }, { id: 'morning' }, { id: 'afternoon' }],
  stories: [story('a', 'morning', 9), story('b', 'morning', 7, { updates: [{ batch: 'afternoon' }] }), story('c', 'afternoon', 4), story('d', 'morning', 3, { sector: 'macro' })],
}

test('the afternoon shows only what is new or changed, and keeps the rest below', () => {
  const v = arrange(data, true)
  assert.deepEqual(v.top.map((s) => [s.id, s.mark]), [['b', 'Updated']])
  assert.deepEqual(v.sectors.map((x) => [x.key, x.stories.map((s) => s.id)]), [['chips', ['c']]])
  assert.deepEqual(v.older.map((s) => s.id), ['a', 'd'])
  assert.deepEqual([v.added, v.updated, v.first.id], [1, 1, 'morning'])
})

test('the whole day has every story exactly once', () => {
  const v = arrange(data, false)
  assert.deepEqual([...v.top, ...v.sectors.flatMap((x) => x.stories)].map((s) => s.id).sort(), ['a', 'b', 'c', 'd'])
  assert.equal(v.older.length, 0)
})

test('an empty day has nothing to show', () => {
  const v = arrange({ stories: [], batches: [], sectors: [] }, false)
  assert.deepEqual([v.first, v.top, v.sectors], [null, [], []])
})

test('times say the day only when it is another day', () => {
  assert.equal(clock('2026-12-24T06:05', '2026-12-24'), '6:05 AM')
  assert.equal(clock('2026-12-23T16:48', '2026-12-24'), 'Wed 4:48 PM')
  assert.equal(clock('2026-12-24T00:30', '2026-12-24'), '12:30 AM')
  assert.equal(clock('', '2026-12-24'), '')
})

test('the watchlist sorts by move, or by change since the morning', () => {
  const live = { stocks: [{ symbol: 'A', price: 110, pct: 1 }, { symbol: 'B', price: 50, pct: 5 }] }
  const before = { stocks: [{ symbol: 'A', price: 100 }, { symbol: 'B', price: 50 }] }
  assert.deepEqual(watchRows(live, before, false).map((r) => r.symbol), ['B', 'A'])
  const since = watchRows(live, before, true)
  assert.equal(since[0].symbol, 'A')
  assert.equal(pct(since[0].since), '+10.00%')
  assert.equal(pct(-0.001), '0.00%')
  assert.equal(pct(null), '')
})

test('days roll over the new year', () => assert.equal(isoDay('2026-12-31', 1), '2027-01-01'))

test('checking again before the same show keeps the whole list on screen', () => {
  const day = (h) => ({ stories: [story('a', 'm', 5)], batches: [{ id: 'm', started: '2026-12-24T06:40:00-05:00', finished: 'x' }, { id: 'b', started: `2026-12-24T${h}:20:00-05:00`, finished: 'x' }] })
  assert.equal(laterShow(day('07')), false)
  assert.equal(laterShow(day('13')), true)
  assert.equal(laterShow({ stories: [], batches: [] }), false)
})

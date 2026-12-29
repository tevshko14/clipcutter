import test from 'node:test'
import assert from 'node:assert/strict'
import { agenda, arrange, clock, isoDay, joinable, lastTime, laterShow, matches, openVideos, pct, searchView, tickerCounts, watchRows } from '../src/lib/marketNews.js'

const story = (id, batch, rank, more = {}) => ({ id, batch, rank, sector: 'chips', tickers: [], time: '', updates: [], ...more })
const data = {
  sectors: [{ key: 'macro', name: 'Markets' }, { key: 'chips', name: 'Chips' }],
  batches: [{ id: 'empty' }, { id: 'morning' }, { id: 'afternoon' }],
  stories: [story('a', 'morning', 9), story('b', 'morning', 7, { updates: [{ batch: 'afternoon' }] }), story('c', 'afternoon', 4), story('d', 'morning', 3, { sector: 'macro' })],
}

test('the afternoon shows only what is new or changed, and keeps the rest below', () => {
  const v = arrange(data, true, { sort: 'rank' })
  assert.deepEqual(v.top.map((s) => [s.id, s.mark]), [['b', 'Updated']])
  assert.deepEqual(v.sectors.map((x) => [x.key, x.stories.map((s) => s.id)]), [['chips', ['c']]])
  assert.deepEqual(v.older.map((s) => s.id), ['a', 'd'])
  assert.deepEqual([v.added, v.updated, v.first.id], [1, 1, 'morning'])
})

test('the whole day has every story exactly once', () => {
  const v = arrange(data, false, { sort: 'rank' })
  assert.deepEqual([...v.top, ...v.sectors.flatMap((x) => x.stories)].map((s) => s.id).sort(), ['a', 'b', 'c', 'd'])
  assert.equal(v.older.length, 0)
})

test('a search shows this day first, mentions apart, and other days below', () => {
  const d = { ...data, day: '2026-12-24', now: '2026-12-24T15:00' }
  const hit = (day, id, says = '', tickers = []) => ({ day, id, says, tickers })
  const found = [hit('2026-12-24', 'c'), hit('2026-12-24', 'a'), hit('2026-12-23', 'a', '', ['MU']), hit('2026-12-24', 'd', 'A sentence.')]
  const ids = (v) => [v.main, v.also, v.days].map((x) => x.map((s) => s.id))
  const v = searchView(d, found, { sort: 'rank' })
  assert.deepEqual(ids(v), [['a', 'c'], ['d'], ['a']])
  assert.deepEqual([v.main[1].mark, v.also[0].says], ['New', 'A sentence.'])
  assert.deepEqual(ids(searchView(d, found, { filter: { ticker: 'MU' } })), [[], [], ['a']])
  assert.deepEqual(ids(searchView(d, found, { filter: { time: '3' } })), [[], [], []])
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

test('top stories stay their own block, and both blocks go newest first', () => {
  const list = { ...data, day: '2026-12-24', stories: [
    story('big-old', 'morning', 9, { time: '2026-12-23T16:05' }), story('big-new', 'morning', 7, { time: '2026-12-24T06:00' }),
    story('none', 'morning', 5), story('fresh', 'morning', 3, { time: '2026-12-24T06:30' }),
    story('moved', 'morning', 3, { time: '2026-12-23T16:01', updates: [{ batch: 'morning', time: '2026-12-24T07:10' }, { batch: 'morning', time: '' }] }),
  ] }
  const v = arrange(list, false)
  assert.deepEqual([v.top.map((s) => s.id), v.more.map((s) => s.id), v.sectors.length], [['big-new', 'big-old'], ['moved', 'fresh', 'none'], 0])
  assert.equal(lastTime(list.stories[2]), '')
})

test('filters by ticker and by time', () => {
  const day = '2026-12-24', now = '2026-12-24T07:20'
  const s = story('a', 'm', 5, { tickers: ['HOOD', 'COIN'], time: '2026-12-24T06:25' })
  const got = (f, x = s) => matches(x, f, day, now)
  assert.deepEqual([got({}), got({ ticker: 'COIN' }), got({ ticker: 'CO' }), got({ time: '1' }), got({ time: '0.5' }), got({ time: 'day' })], [true, true, false, true, false, true])
  const eve = { ...s, time: '2026-12-23T23:50' }
  assert.deepEqual([got({ time: 'day' }, eve), got({ time: '12' }, eve), got({ time: '3' }, eve), got({ time: '12' }, { ...s, time: '' })], [false, true, false, false])
  assert.deepEqual(tickerCounts([s, { tickers: ['COIN'] }]), [['COIN', 2], ['HOOD', 1]])
})

test("a filter doesn't change what counts as new", () => {
  const v = arrange({ ...data, day: 'x' }, true, { filter: { ticker: 'RKLB' } })
  assert.deepEqual([v.first.id, v.added, v.updated, v.shown], ['morning', 1, 1, 0])
})

test('the calendar for the day goes by the clock, with results, and nothing twice', () => {
  const v = agenda({
    day: '2026-12-24', today: '2026-12-24', now: '2026-12-24T09:00',
    releases: [
      { name: 'Freddie Mac weekly mortgage rates', time: '2026-12-24T12:00', rows: [{ label: '30-year', expected: '', actual: '' }] },
      { name: 'November retail sales', time: '2026-12-24T08:30', rows: [{ label: 'Sales', expected: '0.3%', actual: '0.5%' }, { label: 'x', expected: '', actual: '' }] },
    ],
    coming: [
      { date: '2026-12-24', what: 'US stocks close early at 1 p.m. Eastern', tickers: [] },
      { date: '2026-12-24', time: '08:30', what: 'Retail sales for November', tickers: [] },
      { date: '2026-12-24', time: '10:00', what: 'November new home sales', tickers: [] },
      { date: '2026-12-24', time: '', what: 'Nike earnings after the close', tickers: ['NKE'] },
      { date: '2027-01-08', what: 'December jobs report, 8:30 a.m. Eastern', tickers: [] },
    ],
  })
  assert.deepEqual(v.today.map((x) => [x.time, x.what, x.rows.length, x.past]), [
    ['08:30', 'November retail sales', 1, true], ['10:00', 'November new home sales', 0, false],
    ['12:00', 'Freddie Mac weekly mortgage rates', 0, false], ['13:00', 'US stocks close early', 0, false], ['', 'Nike earnings after the close', 0, false],
  ])
  assert.deepEqual(v.later.map((x) => [x.date, x.time, x.what]), [['2027-01-08', '08:30', 'December jobs report']])
  assert.deepEqual(agenda({ day: 'x' }), { today: [], later: [] })
})

test('stories that can join a video: biggest first, found by ticker or word, never one twice', () => {
  const s = [story('mu', 'm', 4, { tickers: ['MU'], headline: 'Micron builds' }), story('hood', 'm', 8, { tickers: ['HOOD'], headline: 'Robinhood pays its CEO' }), story('bmnr', 'm', 9, { tickers: ['BMNR'], headline: 'Tom Lee on pay' })]
  assert.deepEqual(joinable(s, ['bmnr']).map((x) => x.id), ['hood', 'mu'])
  assert.deepEqual(joinable(s, [], 'hood ceo').map((x) => x.id), ['hood'])
  assert.deepEqual(joinable(s, [], 'zzz'), [])
})

test('only videos that are not out yet can take a story, the next one up first', () => {
  const v = [{ id: 'later', stage: 'idea', target_date: '2026-12-30' }, { id: 'out', stage: 'published', target_date: '2026-12-20' }, { id: 'open', stage: 'scripting', target_date: '' }, { id: 'next', stage: 'editing', target_date: '2026-12-25' }]
  assert.deepEqual(openVideos(v).map((x) => x.id), ['next', 'later', 'open'])
})

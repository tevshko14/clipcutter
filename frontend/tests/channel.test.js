import test from 'node:test'
import assert from 'node:assert/strict'
import { curvePath, part, afterDays, ageOf, doublings, fits, fullYears, reason, find, held, howItGoes, length, listed, matching, monthName, openNote, place, ready, sort, steps } from '../src/lib/channel.js'

const item = (more = {}) => ({ id: 'a', type: 'Video', ticker: 'MU', sure: { type: true, ticker: true }, why: '', use: null, ok: false, ...more })
const unsure = { type: true, ticker: false }

test('a video is ready when its labels are sure or approved and its numbers stand', () => {
  assert.equal(ready(item()), true)
  assert.equal(ready(item({ sure: unsure })), false)
  assert.equal(ready(item({ sure: unsure, ok: true })), true)
  assert.equal(ready(item({ ticker: '', ok: true })), false)
  assert.equal(ready(item({ why: 'More clicks than views' })), false)
  assert.equal(ready(item({ why: 'More clicks than views', use: true })), true)
})

test('what needs an OK is kept apart from what filled in by itself', () => {
  const s = sort({
    new: [item(), item({ id: 'b', sure: unsure }), item({ id: 'c', ticker: '', sure: unsure }), item({ id: 'd', why: 'x' })],
    changed: [{}], held: [{ use: null }, { use: true }, { use: false }],
  })
  assert.deepEqual([s.auto.length, s.ask.length, s.suggested.length, s.add, s.update, s.waiting, s.canSave], [1, 3, 1, 1, 2, 4, true])
  assert.equal(sort({ new: [item({ sure: unsure })], changed: [], held: [{ use: null }] }).canSave, false)
})

test('the list sorts both ways and keeps missing numbers last', () => {
  const v = (id, views, date = '2026-01-01') => ({ id, title: `Video ${id}`, ticker: 'MU', type: 'Video', date, sec: 60, views, watch: 1, ctr: null, imp: 0, subs: 0, rev: 0 })
  const all = [v('a', 5), v('b', null), v('c', 9, '2025-01-01')]
  assert.deepEqual(find(all, { by: 'views' }).map((x) => x.id), ['c', 'a', 'b'])
  assert.deepEqual(find(all, { by: 'views', down: false }).map((x) => x.id), ['a', 'c', 'b'])
  assert.deepEqual(find(all, { year: '2025' }).map((x) => x.id), ['c'])
  assert.deepEqual(find(all, { text: 'VIDEO A' }).map((x) => x.id), ['a'])
})

test('lengths, minutes and axis steps read well', () => {
  assert.deepEqual([length(57), length(1127), length(8092)], ['0:57', '18:47', '2:14:52'])
  assert.equal(held({ watch: 10, views: 200 }), 3)
  assert.equal(held({ watch: 10, views: 0 }), null)
  assert.deepEqual(steps(11347), [0, 5000, 10000, 15000])
  assert.deepEqual(steps(62), [0, 20, 40, 60, 80])
  assert.deepEqual(steps(0), [0, 1])
})

test('a month says which part of it counts, and why it is not finished', () => {
  const since = '2026-08-27'
  assert.deepEqual([['2026-08', 'from'], ['2026-08', 'to'], ['2026-09', ''], ['2027-01', '']].map(([month, part]) => monthName({ month, part }, since)), ['Aug 27+', 'Aug 1-26', 'Sep', 'Jan 2027'])
  assert.equal(openNote({ month: '2026-11', open: '' }, '2026-12-25'), null)
  assert.match(openNote({ month: '2026-12', open: 'running' }, '2026-12-25').text, /^Dec is still running\. These numbers are from Dec 25/)
  assert.match(openNote({ month: '2026-11', open: 'early' }, '2026-11-30').text, /next export completes/)
})

test('a year that was split can be one again, also when the next one has begun', () => {
  const p = (key, label = key) => ({ key, label })
  const whole = p('2026whole', '2026')
  const names = (list) => fullYears(list, whole).map((x) => x.key)
  assert.deepEqual(names([p('new', 'Since Aug 27, 2026'), p('2026', '2026 to Aug 26'), p('2025')]), ['2026whole', '2025'])
  assert.deepEqual(names([p('new'), p('2027'), p('2026new'), p('2026'), p('2025')]), ['2027', '2026whole', '2025'])
  assert.deepEqual(fullYears([p('2025')], null).map((x) => x.key), ['2025'])
})

test('the list can start where the new way of counting starts', () => {
  const v = (id, date) => ({ id, title: id, ticker: 'MU', type: 'Video', date })
  assert.deepEqual(find([v('a', '2026-08-26'), v('b', '2026-08-27'), v('c', '2027-01-02')], { since: '2026-08-27' }).map((x) => x.id), ['c', 'b'])
})

test('typing a label offers the ones already used', () => {
  const labels = ['AMZN', 'MACRO NEWS', 'MU', 'POWER HOUR']
  assert.deepEqual(matching(labels, ''), labels)
  assert.deepEqual(matching(labels, ' m'), ['MACRO NEWS', 'MU', 'AMZN'])
  assert.deepEqual(matching(labels, 'hour'), ['POWER HOUR'])
  assert.deepEqual(matching(labels, 'brand new'), [])
})

test('times the usual sit on an axis in doublings', () => {
  assert.deepEqual(doublings([1, 1.2]), [-1, 1])
  assert.deepEqual(doublings([0.2, 3, 40]), [-3, 4])
  assert.equal(place(1, [-2, 2]), 50)
  assert.equal(place(100, [-2, 2]), 100)
  assert.deepEqual([listed([]), listed(['A']), listed(['A', 'B', 'C'])], ['', 'A', 'A, B and C'])
})

test('an upload says how long it has been out', () => {
  assert.deepEqual([0.01, 1, 1.9, 2.4, 9].map(ageOf), ['1 hour old', '24 hours old', '46 hours old', '2 days old', '9 days old'])
  assert.deepEqual([afterDays([1]), afterDays([1, 2, 7])], ['1 day', '1, 2 and 7 days'])
})

test('a video says in words where it lost or won', () => {
  const v = (how, ...why) => ({ how, why })
  assert.deepEqual([v('usual'), v('poor', 'clicked', 'stayed'), v('poor', 'shown'), v('poor'), v('good', 'stayed'), v('good')].map(reason),
    ['About as usual', 'Few clicked, and people left early', 'Shown too little', 'A bit less of everything', 'People stayed longer', 'A bit more of everything'])
  assert.deepEqual([reason(v('good', 'sec')), reason(v('good', 'sec'), 'Livestream')], ['Longer than usual', 'You were live longer'])
  assert.deepEqual(['all', 'clicked', 'shown', 'good'].map((f) => fits(v('poor', 'clicked'), f)), [true, true, false, false])
  assert.deepEqual([fits(v('good', 'clicked'), 'clicked'), fits(v('good', 'clicked'), 'good')], [false, true])
})

test('a curve is a line through every part, and a share a whole percentage', () => {
  assert.equal(curvePath([1, 0.5], (i) => i * 10, (n) => 20 - n * 20), 'M0.0 0.0L10.0 10.0')
  assert.deepEqual([part(0.625), part(1.2), part(null)], ['63%', '120%', '–'])
})

test('an upload is ahead, behind or too close to call', () => {
  assert.deepEqual([1.25, 1.24, 1, 0.76, 0.75].map(howItGoes), ['ahead', 'usual', 'usual', 'usual', 'behind'])
})

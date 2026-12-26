import test from 'node:test'
import assert from 'node:assert/strict'
import { alsoPeople, between, linePoints, outcome, peopleTold, peopleWord, picked, replayed, rough, soFar, spell, title, told, why, yearMarks } from '../src/lib/nextMoves.js'

test('a guess is never shown as exact', () => {
  assert.deepEqual([417, 3312, 76, 3, 1249].map(rough), [400, 3300, 80, 10, 1200])
  assert.equal(between({ low: 417, high: 3312 }), '400 to 3,300')
})

test('every move says what and why', () => {
  const due = { kind: 'due', ticker: 'GOOD', days: 12, n: 6, above: 5, watch: 1234.2, range: { low: 417, high: 3312 } }
  assert.equal(title(due), 'Make a GOOD video')
  assert.equal(why(due), 'Your last one was 12 days ago. 5 of your last 6 beat your usual video, typically with 1,234 watch hours. The next one will likely get 400 to 3,300.')
  assert.ok(!why({ ...due, range: null }).includes('likely'))
  const hold = { kind: 'hold', ticker: 'COOL', now: 500, was: 1000 }
  assert.match(why(hold, [{ watch: 640 }, { watch: 320 }]), /The newest 2 have 640 and 320 so far\./)
  assert.ok(!why(hold).includes('so far'))
  assert.match(why({ kind: 'interview', n: 5, above: 4, times: 1.96, days: 41, best: [{ title: 'CEO', watch: 2345 }] }), /4 of your last 5 .* 2\.0x\. The last one was 41 days ago\. Your best: CEO \(2,345 watch hours\)\./)
})

test('what came of a move', () => {
  assert.deepEqual([{ state: 'done', times: 2.1 }, { state: 'done', times: 0.6 }, { state: 'missed' }].map((r) => outcome(r)[0]), ['Made it, 2.1x your usual', 'Made it, 0.6x your usual', 'Not made'])
})

test('a peak says its months', () => {
  assert.deepEqual([['2025-11-16', '2025-12-14'], ['2025-12-20', '2026-01-10'], ['2026-05-01', '2026-05-23']].map(([from, to]) => spell({ from, to })), ['Nov to Dec 2025', 'Dec 2025 to Jan 2026', 'May 2026'])
})

test('highlights are the ones that move, and every stock can be shown and sorted', () => {
  const t = (way, now, last = '2026-12-01', shown = 9, named = true) => ({ way, now, few: now ? null : 5, last, shown, named })
  const rows = { A: t('steady', 9), B: t('rising', 1, '2026-12-20'), C: t('cooling', 1), D: t('quiet', 1, '2025-02-01'), E: t('', null, '2026-12-22', 1), F: t('steady', 20, '2026-11-01', 40), OTHER: t('steady', 30, '2026-10-01', 8, false) }
  const names = (view) => picked(rows, '2026-12-25', view).map((s) => s.ticker).join(' ')
  assert.equal(names(), 'C B F A')
  assert.equal(names({ all: true }), 'C B OTHER F A D E')
  assert.equal(names({ all: true, by: 'watch' }), 'OTHER F A E B C D')
  assert.equal(names({ all: true, by: 'last' }).slice(0, 3), 'E B')
  assert.equal(names({ all: true, by: 'shown' }).slice(0, 3), 'F A')
  assert.equal(names({ by: 'name' }), 'A B C F')
})

test('one too new to count gets a dot but does not move the line', () => {
  const dots = [['2026-06-01', 100], ['2026-08-01', 100]].map(([date, watch]) => ({ date, watch }))
  const with1 = linePoints(dots, '2026-12-25', 730, 100, 100, [{ date: '2026-12-26', watch: 9 }])
  assert.equal(with1.path, linePoints(dots, '2026-12-25', 730, 100, 100).path)
  assert.deepEqual([with1.dots.length, with1.dots[2].new, with1.dots[2].x], [3, true, 100])
  assert.equal(linePoints([dots[0]], '2026-12-25', 730, 100, 100).dots[0].y, 50, 'one alone is neither high nor low')
  assert.match(told({ title: 'A', date: '2026-10-01', watch: 200, new: true }), /Too new to count yet$/)
})

test('how the moves went, in a sentence', () => {
  const m = (state, times) => ({ result: { state, times } })
  assert.equal(soFar([]), '')
  assert.equal(soFar([m('missed')]), 'So far you made 0 of 1 move.')
  assert.equal(soFar([m('done', 2), m('done', 0.5), m('waiting'), m('missed')]), 'So far you made 3 of 4 moves. 1 of the 2 with numbers beat your usual video.')
})

test('a line runs from old to new, and one hit does not bend it', () => {
  const dots = [['2026-06-01', 100], ['2026-08-01', 100], ['2026-10-01', 1600], ['2026-12-25', 100]].map(([date, watch]) => ({ date, watch }))
  const { dots: at, path } = linePoints(dots, '2026-12-25', 540, 100, 100)
  assert.deepEqual([at[3].x, Math.round(at[3].y), at[2].y], [100, 5, 0])
  assert.ok(at[0].x < at[1].x && path.endsWith('L100.0 4.8'))
  assert.deepEqual(linePoints([], '2026-12-25', 540, 100, 100), { dots: [], path: '' })
})

test('a long break stops the line instead of drawing a trend through it', () => {
  const path = (dates) => linePoints(dates.map((date) => ({ date, watch: 100 })), '2026-12-25', 730, 100, 100).path.replace(/[^ML]/g, '')
  assert.equal(path(['2026-01-01', '2026-09-01', '2026-10-01', '2026-11-01']), 'MMLL')
  assert.equal(path(['2026-08-01', '2026-09-01', '2026-10-01']), 'MLL')
})

test('the years are marked, wherever today is', () => {
  const at = (today) => yearMarks(today, 730).map((m) => `${m.label} ${Math.round(m.x)}`)
  assert.deepEqual(at('2026-12-25'), ['2025 1', 'Jul 26', '2026 51', 'Jul 76'])
  assert.deepEqual(at('2027-01-05'), ['2025 0', 'Jul 24', '2026 49', 'Jul 74'])
  assert.deepEqual(at('2027-06-15'), ['2025 0', '2026 27', 'Jul 52', '2027 77'])
})

test('a dot says how it did next to the usual', () => {
  assert.equal(told({ title: 'A', date: '2026-10-01', watch: 200, times: 2 }), 'A. Oct 1, 2026, 200 watch hours, 2.0x your usual then')
  assert.ok(!told({ title: 'A', date: '2026-10-01', watch: 200, times: null }).includes('usual'))
})

test('the replay needs enough videos to say something', () => {
  assert.equal(replayed({ followed: { n: 4, above: 4 }, other: { n: 100, above: 50 } }), '')
  assert.equal(replayed({ followed: { n: 10, above: 8 }, other: { n: 100, above: 50 } }), '8 of the 10 videos that fit a move beat your usual one. Of the other 100, 50 did.')
})

test('new people: what the figure, the move and the explanation say', () => {
  const p = (say, n, start = false) => ({ say, n, start, rate: 12.34, times: 2 })
  assert.deepEqual([p('many', 5), p('few', 5), p('early', 1), p('early', 2), p('early', 2, true)].map(peopleWord), ['Many', 'Few', '1 video only', '2 videos only', 'Strong start'])
  const m = { kind: 'people', ticker: 'NEW', n: 3, rate: 12.34, usual: 4.6, days: 20, start: true }
  assert.equal(title(m), 'Make a NEW video for new people')
  assert.equal(why(m), 'It started strong: your last 3 brought 12 new subscribers per 1,000 clicks, your usual is 4.6. Your last one was 20 days ago.')
  assert.match(why({ ...m, start: false }), /^Your last 3 brought/)
  assert.equal(alsoPeople(p('usual', 5)) + alsoPeople(undefined), '')
  assert.match(alsoPeople(p('many', 5), 4.6), /12 new subscribers per 1,000 clicks, your usual is 4\.6\./)
  const held = (n) => ({ many: { n, right: 6 }, few: { n, right: 7 } })
  assert.match(peopleTold({ usual: 4.6, held: held(10) }), /6 of 10 times for many and 7 of 10 for few/)
  assert.ok(!peopleTold({ usual: 4.6, held: held(9) }).includes('last year'))
  assert.equal(outcome({ state: 'done', times: 2 }, 'people')[0], 'Made it, 2.0x your usual new people')
})

test('the lines can be sorted by new people, the ones with too few videos below, and the ones without a figure last', () => {
  const rows = { A: { people: { times: 0.6 } }, B: {}, C: { people: { times: 2 } }, D: { people: { times: 1.8, say: 'early' } }, E: { people: { times: 1.9, say: 'early', start: true } } }
  assert.deepEqual(picked(rows, '2026-12-25', { all: true, by: 'people' }).map((s) => s.ticker), ['C', 'E', 'A', 'D', 'B'])
})

import test from 'node:test'
import assert from 'node:assert/strict'
import { against, because, notes, ordered, toldOn } from '../src/lib/angles.js'

const facts = [
  { id: 'f1', headline: 'Old news', what: 'Known.', url: 'https://a.test/1', date: '2026-12-01', status: 'confirmed', weight: 3, covered: { title: 'Mine', date: '2026-12-10' } },
  { id: 'f2', headline: 'Small news', what: 'New.', url: 'https://a.test/2', date: '2026-12-20', status: 'claim', weight: 1, covered: null },
  { id: 'f3', headline: 'Big news', what: 'New too.', url: 'https://a.test/3', date: '', status: 'confirmed', weight: 3, covered: null },
]
const angle = { question: 'Why?', why: 'Because.', points: ['One', 'Two'], facts: ['f1', 'f2', 'f3', 'gone'], repeats: 'Skip the members.', before: { title: 'A warning', date: '2026-01-10' }, missing: '', counter: 'It was approved in July.', new: 2, fresh: 1, told: 1 }
const look = { last: '2026-12-10', facts, angles: [angle], read: [{ date: '2026-12-10' }, { date: '2026-12-03' }] }

test('the verdict says what it rests on', () => {
  assert.equal(because(look), "The best angle has 2 facts your scripts don't have, 1 of them from the last 30 days. Another 1 you already told.")
  assert.match(because({ ...look, angles: [] }), /^3 facts turned up, but nothing that makes a video/)
  assert.match(because({ ...look, facts: [], angles: [] }), /^Nothing with a link/)
})

test('it says what it was held against, and what not', () => {
  assert.equal(against(look), "Held against your scripts from Dec 10 and Dec 3. For older videos and livestreams it only had the titles.")
  assert.match(against({ read: ['2026-12-10', '2026-12-03', '2026-11-20'].map((date) => ({ date })) }), /from Dec 10, Dec 3 and Nov 20\./)
  assert.match(against({ read: [] }), /titles only/)
})

test('new facts come first, and what was told stays out of the card', () => {
  assert.deepEqual(ordered(facts).map((f) => f.id), ['f3', 'f2', 'f1'])
  const text = notes(look, angle)
  assert.ok(!text.includes('Old news') && !text.includes('Still to find out'))
  assert.ok(text.includes('- Big news. New too.\n  https://a.test/3') && text.includes('- Small news (Dec 20), a claim. New.') && text.includes('Already said: Skip the members.') && text.includes('Maybe covered before: A warning (Jan 10, 2026)') && text.includes('The other side: It was approved in July.'))
  assert.equal(toldOn(facts[0]), 'You told this on Dec 10')
})

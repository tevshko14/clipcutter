import test from 'node:test'
import assert from 'node:assert/strict'
import { agrees, fell, headline, held, odd } from '../src/lib/worth.js'

const side = (say, above = 8, n = 10) => ({ say, above, n })
const show = (label, say, rev, subs) => ({ label, say, by: { rev: side(rev), subs: side(subs) } })

test('the headline says what each show is good at', () => {
  assert.equal(headline([show('A', 'usual', 'usual', 'more'), show('B', 'more', 'more', 'less')], [{ label: 'C' }]), 'A brings subscribers, B brings watch hours and revenue, C falls short')
  assert.equal(headline([], [{ label: 'C' }, { label: 'D' }]), 'C and D fall short')
})

test('a line only when something disagrees with the watch hours', () => {
  assert.equal(odd(show('A', 'more', 'more', 'more')), '')
  assert.equal(odd(show('A', 'more', 'usual', 'usual')), '')
  assert.equal(odd(show('A', 'usual', 'usual', 'more')), 'gets about your usual watch hours, but more subscribers (8 of 10 beat your usual).')
  assert.equal(odd(show('A', 'more', 'more', 'less')), 'gets more watch hours and more revenue, but fewer subscribers (8 of 10 beat your usual).')
  assert.equal(odd(show('A', 'less', 'less', 'more')), 'gets fewer watch hours and less revenue, but more subscribers (8 of 10 beat your usual).')
  assert.equal(odd({ say: 'early', by: { rev: null, subs: side('more') } }), '')
  assert.equal(odd({ say: 'usual', by: { rev: null, subs: null } }), '')
  assert.equal(odd({ say: 'usual' }), '')
})

test('how often subscribers were right, once there is enough to say', () => {
  assert.match(held({ more: { n: 20, right: 15 }, less: { n: 12, right: 8 } }), /right 15 of 20 times when they said more, and 8 of 12 times when they said fewer\./)
  assert.equal(held({ more: { n: 9, right: 9 }, less: { n: 12, right: 8 } }), '')
  assert.equal(held(undefined), '')
})

test('a move says whether the others agree', () => {
  assert.equal(agrees({ rev: side('more', 6, 6), subs: side('more', 6, 6) }), ' Revenue and subscribers beat your usual 6 of 6 times too.')
  assert.equal(agrees({ rev: side('more', 6, 6), subs: side('usual', 2, 6) }), ' Revenue beat your usual 6 of 6 times, subscribers beat your usual 2 of 6 times.')
  assert.equal(agrees({}), '')
})

test('a cooling stock says what else fell', () => {
  assert.equal(fell({ rev: 0.5, subs: 0.4, views: 0.75 }), ' Revenue and subscribers fell too. Views fell by 25%.')
  assert.equal(fell({ rev: 0.5, subs: 1.1, views: 1.02 }), ' Revenue fell too. Subscribers held up. Views held up, so it may turn.')
  assert.equal(fell({}), '')
})

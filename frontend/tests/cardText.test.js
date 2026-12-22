import assert from 'node:assert/strict'
import test from 'node:test'
import { cardMetric, fieldText, withFieldText, withMetric } from '../src/lib/cardText.js'

test('typing a metric changes the number the card draws', () => {
  const card = { statNumber: 100, suffix: '%', statUnit: 'Exposure' }
  assert.equal(cardMetric(card), '100%')
  const next = withMetric(card, '$1.6 trillion')
  assert.deepEqual([next.prefix, next.statNumber, next.suffix, next.decimals], ['$', 1.6, 'T', 1])
  assert.equal(cardMetric(next), '$1.6T')
  assert.equal(next.statUnit, 'Exposure')
  assert.equal(withMetric({ toValue: 5, fromValue: 0 }, '-28.7%').toValue, 28.7)
  assert.equal(cardMetric(withMetric({}, '-28.7%')), '-28.7%')
})

test('half-typed text stays in the box', () => {
  assert.equal(cardMetric(withMetric({ statNumber: 5 }, '$')), '$')
  assert.equal(cardMetric(withMetric(withMetric({ statNumber: 5 }, ''), '40%')), '40%')
})

test('nested text fields are edited without touching the original', () => {
  const props = { items: [{ label: 'A', metric: '30%' }, { label: 'B' }], bullets: ['x', 'up 5%'] }
  const next = withFieldText(props, 'items[0].metric', '35%')
  assert.equal(fieldText(next, 'items[0].metric'), '35%')
  assert.equal(props.items[0].metric, '30%')
  assert.deepEqual(withFieldText(props, 'bullets[1]', 'up 6%').bullets, ['x', 'up 6%'])
})

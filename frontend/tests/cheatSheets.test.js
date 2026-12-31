import test from 'node:test'
import assert from 'node:assert/strict'
import { barWidth, checkedAt, findSheets, priceText, startsAgain, worth } from '../src/lib/cheatSheets.js'

const SHEETS = [
  { key: 'GOOGL', name: 'Google', said: 'google|alphabet|gemini|waymo' }, { key: 'MU', name: 'Micron', said: 'micron' }, { key: 'MSFT', name: 'Microsoft', said: 'microsoft|azure' },
  { key: 'BMNR', name: 'BitMine and ETH', said: 'bit ?mine|\\bether(eum)?\\b' }, { key: 'AIMONEY', name: 'Who pays for AI data centers', said: 'circular|take.or.pay' }, { key: 'BTC', name: 'Bitcoin', said: 'bitcoin' },
]
const find = (q) => findSheets(SHEETS, q).map((s) => s.key)

test('a sheet is found by ticker, name or another word for it', () => {
  assert.equal(find('').length, 6)
  assert.deepEqual(find('mu'), ['MU'])
  assert.deepEqual(find('micros'), ['MSFT'])
  assert.deepEqual(find('micr'), ['MU', 'MSFT'])
  assert.deepEqual(find('gemini'), ['GOOGL'])
  assert.deepEqual(find('eth'), ['BMNR'])
  assert.deepEqual(find('bit'), ['BMNR', 'BTC'])
  assert.deepEqual(find('circ'), ['AIMONEY'])
  assert.deepEqual(find('data'), ['AIMONEY'])
  assert.deepEqual(find('ford'), [])
})

test('prices read like a sentence', () => {
  const p = priceText({ price: 279.8, after: { price: 281, when: 'premarket' }, off_high: -20, worth: '3.384T' })
  assert.deepEqual(p, { price: '$279.80', after: '$281.00 premarket', rest: '20% below its 12-month high, worth $3.38 trillion' })
  assert.equal(priceText({ price: 101234.5, off_high: 0, worth: '' }).price, '$101,235')
  assert.equal(priceText({ price: 5, off_high: null, worth: '' }).rest, '')
  assert.equal(worth('35.17B'), '$35.2 billion')
  assert.equal(worth('?'), '')
})

test('bars are measured against the biggest change', () => {
  const rows = [{ change: '+1,020%' }, { change: '-51%' }, { change: '' }]
  assert.deepEqual(rows.map((r) => barWidth(r.change, rows)), [100, 5, 0])
})

test('when it was checked', () => {
  assert.equal(startsAgain('2027-01-02T19:00:00-05:00', '2026-12-30'), 'on Saturday at 7:00 PM')
  assert.equal(startsAgain('2026-12-30T21:50:00-05:00', '2026-12-30'), 'at 9:50 PM')
  assert.equal(checkedAt('2026-12-30T21:12:00-05:00', '2026-12-30'), 'today at 9:12 PM')
  assert.equal(checkedAt('2026-12-30T00:05:00-05:00', '2026-12-31'), 'yesterday at 12:05 AM')
  assert.equal(checkedAt('2026-12-28T09:30:00-05:00', '2026-12-31'), 'Monday at 9:30 AM')
  assert.equal(checkedAt('2026-12-03T09:30:00-05:00', '2026-12-31'), 'Dec 3')
  assert.equal(checkedAt('', '2026-12-31'), '')
})

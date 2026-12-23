import test from 'node:test'
import assert from 'node:assert/strict'
import { shortDay, sinceText } from '../src/lib/receipts.js'

test('a receipt shows a pretty date and the move, good or bad', () => {
  assert.equal(shortDay('2026-12-05'), 'Dec 5, 2026')
  assert.equal(shortDay(''), '')
  assert.deepEqual([12.6, -9.7, 0, null].map(sinceText), ['Up 12.6% since', 'Down 9.7% since', 'Flat since', 'Too recent'])
})

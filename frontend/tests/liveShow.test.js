import test from 'node:test'
import assert from 'node:assert/strict'
import { elapsed, hms, markedAt, markKey } from '../src/lib/liveShow.js'

test('the clock counts from the start and never goes below zero', () => {
  const show = { started_at: '2026-12-24T12:30:00.500000+00:00' }
  assert.equal(elapsed(show, Date.parse('2026-12-24T12:42:35Z')), 754)
  assert.deepEqual([elapsed(show, 0), elapsed(null), elapsed({ started_at: '' })], [0, 0, 0])
  assert.deepEqual([hms(0), hms(754), hms(3754), hms(36000)], ['0:00', '12:34', '1:02:34', '10:00:00'])
})

test('T and C mark, but not while typing or with a modifier', () => {
  const at = (inside) => ({ closest: () => inside })
  const key = (k, more = {}) => markKey({ key: k, target: at(null), ...more })
  assert.deepEqual([key('t'), key('T'), key('c'), key('x')], ['timestamp', 'timestamp', 'clip', ''])
  assert.deepEqual([key('c', { metaKey: true }), key('t', { repeat: true }), key('t', { target: at({}) })], ['', '', ''])
})

test('a story shows its own latest mark', () => {
  const list = [{ type: 'timestamp', note: 'A', elapsed_seconds: 5 }, { type: 'clip', note: 'A', elapsed_seconds: 9 }, { type: 'timestamp', note: 'A', elapsed_seconds: 7 }]
  assert.deepEqual([markedAt(list, 'A'), markedAt(list, 'B'), markedAt(undefined, 'A')], [7, null, null])
})

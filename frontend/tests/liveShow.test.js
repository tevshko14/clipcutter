import test from 'node:test'
import assert from 'node:assert/strict'
import { elapsed, hms, markedAt, markRows, marksFor, other } from '../src/lib/liveShow.js'

test('the clock counts from the start and never goes below zero', () => {
  const show = { started_at: '2026-12-24T12:30:00.500000+00:00' }
  assert.equal(elapsed(show, Date.parse('2026-12-24T12:42:35Z')), 754)
  assert.deepEqual([elapsed(show, 0), elapsed(null), elapsed({ started_at: '' })], [0, 0, 0])
  assert.deepEqual([hms(0), hms(754), hms(3754), hms(36000)], ['0:00', '12:34', '1:02:34', '10:00:00'])
})

test('the marks are listed newest first, with the one being worked on in its place', () => {
  const list = [{ id: 'a', type: 'timestamp', note: 'One', elapsed_seconds: 5 }, { id: 'b', type: 'clip', note: '', elapsed_seconds: 90 }]
  const see = (last) => markRows(list, last).map((r) => [r.id, r.note, Boolean(r.current)])
  assert.deepEqual(see(null), [['b', '', false], ['a', 'One', false]])
  assert.deepEqual(see({ key: 7, id: '', type: 'clip', at: 100, note: '' })[0], [7, '', true]) // not saved yet, already on the list
  assert.deepEqual(see({ key: 7, id: 'a', type: 'timestamp', at: 5, note: 'Changed' }), [['b', '', false], ['a', 'Changed', true]]) // never listed twice
  assert.deepEqual(markRows(undefined, null), [])
})

test('in market news a clip comes first, everywhere else a timestamp', () => {
  assert.deepEqual([marksFor(true), marksFor(false), other('clip'), other('timestamp')], [['clip', 'timestamp'], ['timestamp', 'clip'], 'timestamp', 'clip'])
})

test('a story shows its own latest mark, whichever kind', () => {
  const list = [{ type: 'timestamp', note: 'A', elapsed_seconds: 5 }, { type: 'clip', note: 'A', elapsed_seconds: 9 }, { type: 'clip', note: 'A', elapsed_seconds: 12 }]
  assert.deepEqual([markedAt(list, 'A'), markedAt(list, 'B'), markedAt(undefined, 'A')], [12, null, null])
})

import assert from 'node:assert/strict'
import test from 'node:test'
import { nextPart } from '../src/lib/ideaPreview.js'

const parts = [{ start: 100, end: 110 }, { start: 40, end: 60 }, { start: 200, end: 205 }]

test('plays each part in the order the Short uses them, then stops', () => {
  assert.deepEqual(nextPart(parts, 105, 0), { at: 0, to: null })
  assert.deepEqual(nextPart(parts, 110.1, 0), { at: 1, to: 40 })
  assert.deepEqual(nextPart(parts, 60, 1), { at: 2, to: 200 })
  assert.deepEqual(nextPart(parts, 205.2, 2), { at: 0, to: 'end' })
})

test('jumps even when the recording runs straight into a part that comes later', () => {
  const opened = [{ start: 50, end: 60 }, { start: 0, end: 50 }, { start: 60, end: 80 }]
  assert.deepEqual(nextPart(opened, 60.1, 0), { at: 1, to: 0 })
  assert.deepEqual(nextPart(opened, 50, 1), { at: 2, to: 60 })
})

test('leaves him alone when he drags somewhere else', () => {
  assert.deepEqual(nextPart(parts, 150, 0), { at: 0, to: null })
  assert.deepEqual(nextPart(parts, 50, 0), { at: 1, to: null })
  assert.deepEqual(nextPart([], 5, 0), { at: 0, to: null })
})

import assert from 'node:assert/strict'
import test from 'node:test'
import { nextJump } from '../src/lib/ideaPreview.js'

const parts = [{ start: 100, end: 110 }, { start: 40, end: 60 }, { start: 200, end: 205 }]

test('plays each part in the order the Short uses them, then stops', () => {
  assert.equal(nextJump(parts, 105), null)
  assert.equal(nextJump(parts, 110.1), 40)
  assert.equal(nextJump(parts, 60), 200)
  assert.equal(nextJump(parts, 205.2), 'end')
})

test('leaves him alone when he drags somewhere else', () => {
  assert.equal(nextJump(parts, 150), null)
  assert.equal(nextJump([], 5), null)
})

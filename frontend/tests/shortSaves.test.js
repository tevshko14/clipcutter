import assert from 'node:assert/strict'
import test from 'node:test'
import { createShortSaves } from '../src/lib/shortSaves.js'

test('independent timers and coalescing before render', async () => {
  const writes = []
  const s = createShortSaves(async (id, fields) => writes.push([id, fields]), assert.fail)
  await s.save('a', { spec: 1 }, 500)
  await s.save('b', { spec: 2 }, 500)
  await s.save('a', { title: 'new' })
  await s.flushAll()
  assert.deepEqual(writes, [['a', {spec: 1, title: 'new'}], ['b', {spec: 2}]])
})

test('concurrent saves remain ordered', async () => {
  const calls = []
  let release
  const gate = new Promise(resolve => { release = resolve })
  const s = createShortSaves(async (_, f) => { calls.push(f.spec); await gate }, assert.fail)
  const first = s.save('one', {spec: 1})
  await Promise.resolve()
  const second = s.save('one', {spec: 2})
  assert.deepEqual(calls, [1])
  release()
  await Promise.all([first, second])
  assert.deepEqual(calls, [1, 2])
})

test('failed save blocks render and retries the draft', async () => {
  let ok = false
  const s = createShortSaves(async (_, f) => { if (!ok) throw Error('offline'); assert.equal(f.spec, 3) }, () => {})
  await s.save('s', {spec: 3}, 500)
  assert.equal(await s.flush('s'), false)
  ok = true
  assert.equal(await s.flush('s'), true)
})

test('queued edits remember every graphic he typed in', async () => {
  const writes = []
  const s = createShortSaves(async (_, f) => writes.push(f), assert.fail)
  await s.save('a', { spec: { beats: [1] }, typed_ids: ['b1'] }, 500)
  await s.save('a', { spec: { beats: [2] }, typed_ids: ['b2'] }, 500)
  await s.save('a', { spec: { captions: {} } })
  assert.deepEqual(writes, [{ spec: { beats: [2], captions: {} }, typed_ids: ['b1', 'b2'] }])
})

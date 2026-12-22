import test from 'node:test'
import assert from 'node:assert/strict'
import { readThread, threadText } from '../src/lib/xThread.js'

const item = (x) => ({ project_id: 'p1', stage: 'published', x_thread: x })

test('a finished draft is found where the server puts it', () => {
  const t = readThread(item({ status: 'ready', strategy: { posts: [{ text: ' One ', attachments: ['a.png'] }, { text: '' }], reply_plug: 'Video: [YOUTUBE_LINK]' } }))
  assert.equal(t.ready, true)
  assert.deepEqual(t.posts, [{ text: 'One', slides: ['a.png'] }])
  assert.equal(t.reply, 'Video: [YOUTUBE_LINK]')
})

test('writing, failed and missing threads', () => {
  assert.equal(readThread(item({ status: 'generating' })).busy, true)
  assert.equal(readThread(item({ status: 'error', error_text: 'Timed out' })).error, 'Timed out')
  for (const none of [null, {}, item({ status: 'idle', strategy: null })]) {
    const t = readThread(none)
    assert.deepEqual([t.busy, t.ready, t.posts.length], [false, false, 0])
  }
})

test('one long post is copied without a number, a thread with them', () => {
  assert.equal(threadText([{ text: 'A' }]), 'A')
  assert.equal(threadText([{ text: 'A' }, { text: 'B' }]), '1/ A\n\n2/ B')
})

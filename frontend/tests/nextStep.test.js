import test from 'node:test'
import assert from 'node:assert/strict'
import { doneSteps, nextStep, openingScreen, VIDEO_STEPS } from '../src/lib/nextStep.js'
import { realTicker } from '../src/lib/ticker.js'

const done = { done: true }

test('a new video asks for its script, then slides, then the recording', () => {
  assert.equal(nextStep({ stage: 'idea' }).value, 'script')
  assert.equal(nextStep({ stage: 'scripting', checklist: { script: done } }).value, 'visuals')
  const ready = { stage: 'ready_to_record', checklist: { script: done, visuals: done } }
  assert.equal(nextStep(ready).action, 'recording')
  assert.equal(openingScreen(ready), 3)
  assert.equal(doneSteps(ready).plan, true)
})

test('a card moved to Record by hand is not sent back for a script', () => {
  assert.equal(nextStep({ stage: 'ready_to_record' }).action, 'recording')
})

test('a recording leads to building the cut, and a running cut has no button', () => {
  assert.equal(nextStep({ stage: 'ready_to_record', checklist: { raw_video: { path_or_url: '/a.mp4' } } }).action, 'build')
  const running = nextStep({ stage: 'editing', roughcut_job_id: 'a', roughcut_job: { status: 'aligning', progress: 41.6 } })
  assert.match(running.text, /42%/)
  assert.equal(running.button, undefined)
})

test('a finished cut is reviewed, then packaged once it is exported', () => {
  const cut = (job) => nextStep({ stage: 'editing', roughcut_job_id: 'a', roughcut_job: job })
  assert.equal(cut({ status: 'ready' }).action, 'roughcut')
  assert.equal(cut({ status: 'error' }).action, 'roughcut')
  assert.equal(cut({ status: 'ready', fcpxml_path: '/a.fcpxml' }).action, 'package')
})

test('packaging goes title, description, scheduled, published', () => {
  assert.equal(nextStep({ stage: 'packaging' }).value, 'title')
  assert.equal(nextStep({ stage: 'packaging', packaging: { titles: ['a'] } }).value, 'description')
  assert.equal(nextStep({ stage: 'packaging', packaging: { titles: ['a'], desc_intro: 'b' } }).value, 'scheduled')
  assert.equal(nextStep({ stage: 'scheduled' }).value, 'published')
})

test('nothing is asked for while busy, archived, or live without a cut', () => {
  assert.equal(nextStep({ stage: 'idea', busy: true }), null)
  assert.equal(nextStep({ stage: 'archived' }), null)
  assert.equal(nextStep({ stage: 'published' }), null)
  assert.equal(nextStep({ stage: 'published', roughcut_job_id: 'a' }).value, 5)
})

test('every screen belongs to exactly one step', () => {
  assert.deepEqual(VIDEO_STEPS.flatMap((s) => s.screens), [0, 1, 2, 3, 4, 5])
})

test('a stand-in word is not a ticker', () => {
  assert.equal(realTicker('video'), '')
  assert.equal(realTicker(null), '')
  assert.equal(realTicker(' nbis '), 'NBIS')
})

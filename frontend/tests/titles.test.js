import test from 'node:test'
import assert from 'node:assert/strict'
import { isExtra, onlyTicker } from '../src/lib/titles.js'

const nbis = { ticker: 'NBIS', name: 'Nebius', strict: false }, now = { ticker: 'NOW', name: 'ServiceNow', strict: true }

test('only the ticker, and not the name', () => {
  assert.deepEqual(['NBIS Just CRASHED', 'Why I sold $NBIS', 'NEBIUS Just CRASHED (NBIS)', "Nebius's Problem", 'This is SCARY', 'What nbis means', ''].map((t) => onlyTicker(t, nbis)), [true, true, false, false, false, false, false])
  assert.equal(onlyTicker('NBIS fell', null), false)
})

test('a ticker that is also a word needs a $ or brackets', () => {
  assert.deepEqual(["Stocks I'm BUYING NOW", 'Is it over? (NOW)', '$NOW fell', 'ServiceNow fell (NOW)'].map((t) => onlyTicker(t, now)), [false, true, true, false])
})

test('extra titles are kept apart from the ones an AI is judged on', () => {
  assert.deepEqual([{}, { from_results: true }, { from_name: true }].map(isExtra), [false, true, true])
})

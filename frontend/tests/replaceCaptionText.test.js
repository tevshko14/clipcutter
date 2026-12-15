import assert from 'node:assert/strict'
import test from 'node:test'
import { replaceCaptionText } from '../src/lib/replaceCaptionText.js'

test('all adjacent words, literal punctuation and dollar signs, original timing', () => {
  const rows = [{word:'X+',start:0}, {word:'x+',start:1}, {word:'X+X+',start:2}, {word:'x',start:3}]
  const {words, hits} = replaceCaptionText(rows, 'x+', '$&')
  assert.equal(hits, 3)
  assert.deepEqual(words.map(w => w.word), ['$&', '$&', '$&$&', 'x'])
  assert.deepEqual(words.map(w => w.start), [0,1,2,3])
  assert.equal(rows[0].word, 'X+')
})

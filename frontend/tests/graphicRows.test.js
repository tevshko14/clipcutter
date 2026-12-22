import test from 'node:test'
import assert from 'node:assert/strict'
import { emptyLike, graphicLabel, readRows, setRow } from '../src/lib/graphicRows.js'

test('editing one field leaves the other rows and fields alone', () => {
  const cases = [{ name: 'Bear', price: '$44' }, { name: 'Base', price: '$129', eps: '$5.86' }]
  assert.deepEqual(setRow(cases, 1, 'price', '$130'), [{ name: 'Bear', price: '$44' }, { name: 'Base', price: '$130', eps: '$5.86' }])
  assert.equal(cases[1].price, '$129')
  assert.deepEqual(setRow(undefined, 0, 'name', 'Bull'), [{ name: 'Bull' }])
})

test('a broken list still gives one row to fill in', () => {
  assert.deepEqual(readRows('x'), [{}])
  assert.deepEqual(readRows([null, ['a'], { name: 'Oracle' }]), [{ name: 'Oracle' }])
})

test('a missing field is empty, not the sample figure', () => {
  assert.equal(emptyLike('$90'), '')
  assert.equal(emptyLike(true), false)
  assert.deepEqual(emptyLike([{ name: 'Bear' }]), [])
  assert.equal(emptyLike(45), undefined)
  assert.equal(graphicLabel('price_math', 'today'), 'Share price today')
  assert.equal(graphicLabel('stat_hero', 'today'), '')
})

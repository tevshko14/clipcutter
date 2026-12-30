import test from 'node:test'
import assert from 'node:assert/strict'
import { canApprove, cardFields, daySaved, dayValue, cardLine, graphicsOf, heldText, isPosted, lastDay, lengthOf, listOf, madeOn, nextId, postedLabel, postedMonths, postedOn, postingText, previewParts, problems, reviewList, shareText, tickChange, whyText, sourceText } from '../src/lib/shortReview.js'

const job = (id, over = {}) => ({ id, lifecycle_stage: 'active', status: 'ready', output_mp4_path: '/x.mp4', source_kind: 'clip', spec: {}, ...over })

test('older Shorts land in the right list', () => {
  assert.equal(listOf({}), 'decide')
  assert.equal(listOf(job('a', { lifecycle_stage: 'scheduled' })), 'approved')
  assert.equal(listOf(job('a', { lifecycle_stage: 'posted' })), 'posted')
  assert.equal(listOf(job('a', { lifecycle_stage: 'archived' })), 'approved')
  assert.equal(listOf(job('a', { lifecycle_stage: 'rejected' })), 'rejected')
})

test('approved holds what is still to post, posted ones have their own list, newest first', () => {
  const jobs = [job('old', { lifecycle_stage: 'posted', posted_at: '2026-12-01 10:00:00' }), job('late', { lifecycle_stage: 'posted', posted_at: '2026-12-09 10:00:00' }), job('ticked', { lifecycle_stage: 'scheduled', posted_yt: true }), job('new', { lifecycle_stage: 'scheduled' }), job('open')]
  assert.deepEqual(reviewList(jobs, 'approved').map((j) => j.id), ['ticked', 'new']) // on YouTube only is still one to post
  assert.deepEqual(reviewList(jobs, 'posted').map((j) => j.id), ['late', 'old'])
  assert.deepEqual(jobs.map(isPosted), [true, true, true, false, false])
})

test('the ones he can watch come first and keep their order', () => {
  const jobs = [job('draft', { status: 'draft', output_mp4_path: '' }), job('b'), job('making', { status: 'rendering' }), job('c'), job('done', { lifecycle_stage: 'posted' }), job('rc', { source_kind: 'roughcut' })]
  assert.deepEqual(reviewList(jobs, 'decide').map((j) => j.id), ['b', 'c', 'rc', 'making', 'draft'])
  assert.deepEqual(reviewList(jobs, 'decide', 'roughcut').map((j) => j.id), ['rc'])
})

test('skip goes to the next one, wraps, and stops when it is alone', () => {
  const list = [job('a'), job('b'), job('c')]
  assert.equal(nextId(list, 'a'), 'b')
  assert.equal(nextId(list, 'c'), 'a')
  assert.equal(nextId([job('a')], 'a'), null)
  assert.equal(nextId([], 'a'), null)
})

test('a video that is out of date cannot be approved', () => {
  assert.equal(canApprove(job('a'), false), true)
  assert.equal(canApprove(job('a'), true), false)
  assert.equal(canApprove(job('a', { status: 'rendering' }), false), false)
  assert.equal(canApprove(job('a', { output_mp4_path: '' }), false), false)
})

test('problems are plain and drop checks of an old video', () => {
  const checked = job('a', { render_meta: { visual_qa: { issues: [
    { category: 'faded_or_dim', timestamp: '0:12', description: 'luma 12' },
    { category: 'unverified_fact', description: 'Shows "$5".' },
    { category: 'missing_prices', description: 'No prices for XYZ.' },
  ] } } })
  assert.deepEqual(problems(checked, { held: 1 }).map((p) => p.kind), ['held', 'check', 'check'])
  assert.equal(problems(checked)[0].text, 'The picture looks dark (at 0:12).')
  assert.deepEqual(problems(checked, { edited: true }).map((p) => p.kind), ['edited'])
  assert.deepEqual(problems(job('a')), [])
  assert.deepEqual(problems(job('a', { status: 'error', error_text: 'Stopped' }))[0], { kind: 'error', text: 'Stopped', fix: 'make' })
})

test('an older video says its unconfirmed graphics are showing, a newer one that they are left out', () => {
  assert.match(heldText(job('a'), 2, false, ['$5', '10%', '3x', '9']), /^2 graphics in this video show .*: \u201C\$5\u201D, \u201C10%\u201D, \u201C3x\u201D and 1 more\. Check/)
  assert.match(heldText(job('a', { render_meta: { held: [{ id: 'b1' }] } }), 1), /^1 graphic is left out/)
  assert.match(heldText(job('a'), 1, true), /^1 graphic is left out/) // the next video will leave it out
  assert.match(heldText(job('a', { status: 'draft', output_mp4_path: '' }), 1), /^1 graphic is left out/)
})

test('length follows the video until it is changed', () => {
  const j = job('a', { spec: { duration_est_sec: 200 }, render_meta: { duration_sec: 100 } })
  assert.equal(lengthOf(j), 100)
  assert.equal(lengthOf(j, true), 200)
  assert.equal(problems(j, { edited: true })[1].kind, 'long')
})

test('trimmed pauses do not break up the preview, reordered parts do', () => {
  assert.deepEqual(previewParts({ segments: [{ start: 1, end: 5 }, { start: 5.2, end: 9 }, { start: 2, end: 3 }] }), [{ start: 1, end: 9 }, { start: 2, end: 3 }])
  assert.deepEqual(previewParts(undefined), [])
})

test('posting text lists only what has been written', () => {
  assert.deepEqual(postingText(job('a')), [])
  assert.deepEqual(postingText(job('a', { packaging: { youtube_shorts: { titles: [{ title: 'T' }] }, tiktok: { caption: 'C' } } })), [['YouTube title', 'T'], ['TikTok caption', 'C']])
})

test('each graphic gets one line and the words he can retype', () => {
  const stat = { id: 'b1', start: 5, props: { ticker: 'NBIS', headline: 'The Operative Word', statNumber: 0, statUnit: 'If they deliver', sentiment: 'gold' } }
  assert.equal(cardLine(stat), '0 · The Operative Word')
  assert.equal(cardLine({ props: { headline: 'The word', statement: 'IF' } }), 'IF · The word')
  assert.equal(cardLine({ props: { quote: 'It works' } }), '“It works”')
  assert.equal(cardLine({ props: { ticker: 'NBIS' } }), 'NBIS chart')
  assert.deepEqual(cardFields(stat).map((f) => f.path).sort(), ['headline', 'statNumber', 'statUnit'])
  const list = graphicsOf({ beats: [stat, { kind: 'broll', start: 1 }, { start: 2, props: {} }] })
  assert.deepEqual(list.map((g) => [g.key, g.index]), [['b3', 2], ['b1', 0]])
})

test('the day a Short was created, in local time', () => {
  const now = new Date(2026, 11, 26, 12)
  const utc = (d) => d.toISOString().slice(0, 19).replace('T', ' ')
  assert.equal(madeOn({ created_at: utc(new Date(2026, 11, 24, 23, 30)) }, now), 'Dec 24', 'late in the evening is still that day')
  assert.equal(madeOn({ created_at: utc(new Date(2026, 11, 24, 0, 10)) }, now), 'Dec 24')
  assert.equal(madeOn({ created_at: utc(new Date(2026, 11, 23, 12)) }, new Date(2027, 0, 2)), 'Dec 23, 2026')
  for (const nothing of [null, {}, { created_at: '' }, { created_at: 'soon' }]) assert.equal(madeOn(nothing, now), '')
})

test('hashtags go along with the caption, each one once', () => {
  const packaging = { instagram_reels: { caption: 'Words', hashtags: ['#BMNR', '#ETH'] }, tiktok: { caption: 'Words #BMNR', hashtags: ['#bmnr', '#ETH'] } }
  assert.deepEqual(postingText(job('a', { packaging })), [['Instagram caption', 'Words\n\n#BMNR #ETH'], ['TikTok caption', 'Words #BMNR #ETH']])
})

test('one tick for everywhere, with single apps when he needs them', () => {
  const approved = job('a', { lifecycle_stage: 'scheduled' })
  const all = tickChange(approved, 'all', true)
  assert.deepEqual(all, { posted_yt: 1, posted_ig: 1, posted_tt: 1, lifecycle_stage: 'posted' })
  assert.equal(postedLabel({ ...approved, ...all }), 'Posted everywhere')
  const two = { ...approved, ...all, ...tickChange({ ...approved, ...all }, 'posted_tt', false) }
  assert.equal(postedLabel(two), 'Posted on YouTube and Instagram only')
  assert.equal(two.lifecycle_stage, 'scheduled') // still one to post
  assert.equal(tickChange(two, 'posted_tt', true).lifecycle_stage, 'posted')
  assert.equal(tickChange(two, 'all', false).lifecycle_stage, 'scheduled')
  // Marked as posted before there were ticks
  const old = job('b', { lifecycle_stage: 'posted' })
  assert.equal(postedOn(old).length, 3)
  assert.deepEqual(tickChange(old, 'posted_ig', false), { posted_yt: 1, posted_ig: 0, posted_tt: 1, lifecycle_stage: 'scheduled' })
})

test('only the last day before a Short moves is marked', () => {
  const now = Date.parse('2026-12-29T12:00:00Z'), rule = { on: true, days: 3 }
  const at = (updated_at, over) => lastDay(job('a', { updated_at, ...over }), rule, now)
  assert.equal(at('2026-12-27 11:00:00'), true)
  assert.equal(at('2026-12-27 13:00:00'), false)
  assert.equal(at('2026-12-27 11:00:00', { source_kind: 'edited_short' }), false)
  assert.equal(at('2026-12-27 11:00:00', { lifecycle_stage: 'scheduled' }), false)
  assert.equal(lastDay(job('a', { updated_at: '2026-12-27 11:00:00' }), { ...rule, on: false }, now), false)
})

test('why a Short was rejected, and how many he approves', () => {
  const reasons = { graphics: 'Graphics are off' }
  assert.deepEqual(whyText({ reasons: ['graphics'], note: 'busy' }, reasons, 3), { head: 'You rejected this one.', why: 'Graphics are off \u00B7 \u201Cbusy\u201D' })
  assert.deepEqual(whyText({ reasons: [], auto: true }, reasons, 3), { head: 'Moved here after 3 days without an answer.', why: '' })
  assert.equal(shareText({ of: 4, yes: 1, why: [] }).line, '')
  assert.deepEqual(shareText({ of: 20, yes: 9, before: { of: 20, yes: 5 }, why: [{ reason: 'Graphics are off', times: 4 }] }),
    { line: 'You approved 9 of your last 20 Shorts.', before: 'Of the 20 before that it was 5.', why: 'Most often wrong: graphics are off (4).' })
})

test('posted Shorts are counted by the month he posted them, on his clock', () => {
  const at = (id, day, hour = 12) => job(id, { lifecycle_stage: 'posted', posted_at: new Date(`${day}T${String(hour).padStart(2, '0')}:00:00`).toISOString().slice(0, 19).replace('T', ' ') })
  const jobs = [at('c', '2027-01-01', 0), at('b', '2026-12-31', 23), at('a', '2026-12-02')]
  const shape = (m) => [m.label, m.count, m.jobs.map((j) => j.id)]
  assert.deepEqual(postedMonths(jobs).map(shape), [['January 2027', 1, ['c']], ['December 2026', 2, ['b', 'a']]])
  assert.deepEqual(postedMonths(jobs, { '2026-12': 4, '2026-11': 7 }).map(shape), [['January 2027', 1, ['c']], ['December 2026', 6, ['b', 'a']], ['November 2026', 7, []]])
  assert.deepEqual(postedMonths([]), [])
  assert.equal(dayValue(daySaved('2026-12-31')), '2026-12-31')
  assert.equal(dayValue(''), '')
})

test('where a Short came from', () => {
  assert.deepEqual(sourceText({ kind: 'video', title: 'My video', at: [42, 252] }), { lead: 'From', name: 'My video', at: 'around 0:42 and 4:12' })
  assert.deepEqual(sourceText({ kind: 'stream', title: 'Red Day', at: [4000] }), { lead: 'From your livestream', name: 'Red Day', at: 'around 1:06:40' })
  assert.equal(sourceText({ kind: 'video', title: 'A', at: [1, 60, 120, 180, 240] }).at, 'around 0:01, 1:00, 2:00 and 2 more places')
  assert.equal(sourceText({ kind: 'file', title: 'A', at: [] }).at, '')
})

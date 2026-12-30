import { cardMetric } from './cardText.js'
// Deciding on finished Shorts: which list one is in, the order to go through them, and what needs his attention.

/** 'rejected', 'decide' (not answered yet), 'approved' (still to post) or 'posted'. Stored as lifecycle_stage rejected / active / scheduled / posted. */
export const listOf = (job) => ({ active: 'decide', rejected: 'rejected', posted: 'posted' }[job?.lifecycle_stage || 'active'] || 'approved')
export const isPosted = (job) => !!(job && (job.lifecycle_stage === 'posted' || job.posted_yt || job.posted_ig || job.posted_tt))

/** A saved time, which is in UTC, as a Date. null when there is none. */
export function savedTime(text) {
  const m = /^(\d{4}-\d{2}-\d{2})[ T](\d{2}:\d{2}:\d{2})/.exec(text || '')
  const d = m && new Date(`${m[1]}T${m[2]}Z`)
  return d && !Number.isNaN(d.getTime()) ? d : null
}

/** A day as "Dec 24", with the year once that is another one. Shown in local time. */
export const madeOn = (job, now = new Date()) => dayText(job?.created_at, now)
export function dayText(text, now = new Date()) {
  const d = savedTime(text)
  if (!d) return ''
  return d.toLocaleDateString('en-US', { month: 'short', day: 'numeric', ...(d.getFullYear() !== now.getFullYear() && { year: 'numeric' }) })
}

/** True on the last day before an unanswered Short moves to Rejected. Any change to it starts its days again. */
export function lastDay(job, { on, days }, now = Date.now()) {
  const changed = savedTime(job?.updated_at)
  if (!on || !changed || listOf(job) !== 'decide' || isPosted(job) || job.source_kind === 'edited_short' || job.status === 'rendering') return false
  return now - changed.getTime() > (days - 1) * 86400000
}

/** Why a Short is in Rejected. */
export function whyText(row, reasons, days) {
  const why = [...(row?.reasons || []).map((k) => reasons[k]).filter(Boolean), row?.note && `\u201C${row.note}\u201D`].filter(Boolean).join(' \u00B7 ')
  return { head: row?.auto ? `Moved here after ${days} days without an answer.` : 'You rejected this one.', why }
}

/** How many of the latest Shorts he approved. Nothing to say before there are five. */
export function shareText(share) {
  if (!share || share.of < 5) return { line: '', before: '', why: '' }
  const line = `You approved ${share.yes} of your last ${share.of} Shorts.`
  const before = share.before ? `Of the ${share.before.of} before that it was ${share.before.yes}.` : ''
  const why = share.why.length ? `Most often wrong: ${share.why.map((w) => `${w.reason.toLowerCase()} (${w.times})`).join(', ')}.` : ''
  return { line, before, why }
}

export const GROUPS = [
  { id: 'watch', label: 'Ready to watch' },
  { id: 'making', label: 'Being made' },
  { id: 'unmade', label: 'No video yet' },
]
export const groupOf = (job) => (job.status === 'ready' && job.output_mp4_path ? 'watch' : job.status === 'rendering' ? 'making' : 'unmade')

/** One list, with the ones he can watch right now first, and the ones already posted last. */
export function reviewList(jobs, list, source = 'all') {
  const rank = (j) => GROUPS.findIndex((g) => g.id === groupOf(j))
  return jobs
    .filter((j) => listOf(j) === list && (source === 'all' || j.source_kind === source))
    .map((job, i) => ({ job, i }))
    .sort((a, b) => (list === 'posted' && (b.job.posted_at || '').localeCompare(a.job.posted_at || '')) || rank(a.job) - rank(b.job) || a.i - b.i)
    .map(({ job }) => job)
}

/** The Short after this one, back to the top at the end. null when there is no other. */
export function nextId(ordered, id) {
  const at = ordered.findIndex((j) => j.id === id)
  const next = ordered[(at + 1) % ordered.length]
  return next && next.id !== id ? next.id : null
}

const LONGEST = 180 // seconds; YouTube stops calling it a Short after three minutes
const PLAIN = {
  blank_frame: 'The picture looks black',
  faded_or_dim: 'The picture looks dark',
  safe_zone: "The captions may sit under the app's own buttons",
  caption_break: 'A number is split across two captions',
  overlap: 'The first graphic overlaps the opening title',
  format: 'The video is the wrong size for a Short',
}

export const lengthOf = (job, edited = false) => {
  const planned = Number(job?.spec?.duration_est_sec || 0)
  const made = Number(job?.render_meta?.duration_sec || 0)
  return edited ? planned || made : made || planned
}

/** Videos made before numbers were checked still show graphics that a new video would leave out. */
export const showsUnchecked = (job, edited = false) => job.status === 'ready' && !!job.output_mp4_path && !edited && !job.render_meta?.held

export function heldText(job, held, edited = false, shown = []) {
  const these = shown.length ? `: ${shown.slice(0, 3).map((t) => `\u201C${t.length > 44 ? `${t.slice(0, 42).trimEnd()}…` : t}\u201D`).join(', ')}${shown.length > 3 ? ` and ${shown.length - 3} more` : ''}` : ''
  if (showsUnchecked(job, edited)) return `${held === 1 ? '1 graphic in this video shows' : `${held} graphics in this video show`} a number or quote nobody has confirmed${these}. Check before you post it.`
  return `${held === 1 ? '1 graphic is' : `${held} graphics are`} left out until you confirm the number or quote${these}. You're on camera there instead.`
}

/** What he should know before he answers, most important first. `fix` says which button goes with it. */
export function problems(job, { held = 0, shown = [], edited = false } = {}) {
  const found = []
  if (job.status === 'error') found.push({ kind: 'error', text: (job.error_text || '').replace(/^Short render interrupted on close.*/, 'Making this video was interrupted when ClipCutter closed.') || 'The video could not be made.', fix: 'make' })
  if (edited && job.output_mp4_path && job.status === 'ready') {
    found.push({ kind: 'edited', text: 'You changed this Short after its video was made. Make it again to see the changes.', fix: 'make' })
  }
  if (held > 0) {
    found.push({ kind: 'held', text: heldText(job, held, edited, shown), fix: 'graphics' })
  }
  if (lengthOf(job, edited) > LONGEST) found.push({ kind: 'long', text: "It's over 3 minutes, so YouTube won't treat it as a Short.", fix: 'trim' })
  // The checks describe the finished video, so they stop applying once it has been changed.
  if (job.status === 'ready' && !edited) {
    for (const issue of job.render_meta?.visual_qa?.issues || []) {
      if (issue.category === 'unverified_fact' && held > 0) continue
      const plain = PLAIN[issue.category]
      found.push({ kind: 'check', text: plain ? `${plain}${issue.timestamp ? ` (at ${issue.timestamp})` : ''}.` : issue.description })
    }
  }
  return found.filter((p) => p.text)
}

export const canApprove = (job, edited) => groupOf(job) === 'watch' && !edited

/** The parts of the recording a Short uses. Trimmed pauses are too short to jump over while previewing. */
export function previewParts(spec) {
  const parts = []
  for (const s of spec?.segments || []) {
    const start = Number(s.start), end = Number(s.end)
    const last = parts[parts.length - 1]
    if (last && start >= last.end && start - last.end < 0.4) last.end = end
    else parts.push({ start, end })
  }
  return parts
}

/** Everything he pastes when posting, by app. Empty until the titles and captions have been written. */
export function postingText(job) {
  const { youtube_shorts: yt, instagram_reels: ig, tiktok: tt } = job?.packaging || {}
  // The hashtags are kept apart from the caption, which sometimes has a few of them already.
  const tagged = (part) => {
    const text = part?.caption || ''
    const own = new Set((text.match(/#\w+/g) || []).map((t) => t.toLowerCase()))
    const more = text ? (part.hashtags || []).filter((t) => !own.has(t.toLowerCase())) : []
    return more.length ? `${text}${own.size ? ' ' : '\n\n'}${more.join(' ')}` : text
  }
  return [
    ['YouTube title', yt?.best_title || yt?.titles?.[0]?.title],
    ['YouTube description', yt?.description],
    ['YouTube pinned comment', yt?.pinned_comment],
    ['Instagram caption', tagged(ig)],
    ['TikTok caption', tagged(tt)],
  ].filter(([, text]) => text)
}

/** The two posts for X he can pick from. */
export const X_SIDES = [['take', 'Your take'], ['question', 'Open question']]

// ---------- Where it's posted ----------

export const APPS = [['posted_yt', 'YouTube'], ['posted_ig', 'Instagram'], ['posted_tt', 'TikTok']]

/** The apps it's on. One marked as posted before there were ticks counts as everywhere. X is on its own. */
export function postedOn(job) {
  const on = APPS.filter(([key]) => job?.[key]).map(([, name]) => name)
  return !on.length && job?.lifecycle_stage === 'posted' ? APPS.map(([, name]) => name) : on
}

export function postedLabel(job) {
  const on = postedOn(job)
  return on.length && on.length < APPS.length ? `Posted on ${on.join(' and ')} only` : 'Posted everywhere'
}

const pad = (n) => String(n).padStart(2, '0')

/** The day he posted it, for a date field: "2026-12-29". And back: noon that day, saved in UTC like every other time. */
export const dayValue = (text) => { const d = savedTime(text); return d ? `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}` : '' }
export const daySaved = (day) => new Date(`${day}T12:00:00`).toISOString().slice(0, 19).replace('T', ' ')

/** Posted Shorts by the month he posted them, newest first. `older` counts the ones too far back to be in the list. */
export function postedMonths(jobs, older = {}) {
  const months = new Map(Object.entries(older).map(([key, count]) => [key, { key, count, jobs: [] }]))
  for (const job of jobs) {
    const key = dayValue(job.posted_at).slice(0, 7)
    if (!months.has(key)) months.set(key, { key, count: 0, jobs: [] })
    const month = months.get(key)
    month.jobs.push(job)
    month.count += 1
  }
  return [...months.values()].sort((a, b) => b.key.localeCompare(a.key))
    .map((m) => ({ ...m, label: m.key ? new Date(`${m.key}-01T12:00:00`).toLocaleDateString('en-US', { month: 'long', year: 'numeric' }) : 'No day known' }))
}

/** What to save when he ticks one app, or 'all' of them. It is posted once all of them are ticked, and approved until then. */
export function tickChange(job, key, on) {
  const now = postedOn(job)
  const fields = Object.fromEntries(APPS.map(([k, name]) => [k, (key === 'all' || k === key ? on : now.includes(name)) ? 1 : 0]))
  return { ...fields, lifecycle_stage: Object.values(fields).every(Boolean) ? 'posted' : 'scheduled' }
}

// ---------- Fixing one graphic ----------

const HIDDEN = new Set(['ticker', 'sentiment', 'mode', 'prefix', 'suffix', 'decimals', 'fromValue', 'toValue', 'statNumber', 'value', 'timeframe', 'companyName', 'direction', 'highlightPhrase', 'accent', 'badge', 'highlight', 'presenterSafe', 'overCamera', 'floorY', 'priceData', 'data', 'series', 'points', 'color', 'theme'])
const NAMES = {
  kicker: 'Small line at the top', headline: 'Headline', title: 'Headline', label: 'Headline', statement: 'Big words', statUnit: 'Line under the number', sublabel: 'Line under the number',
  quote: 'Quote', speaker: 'Who said it', role: 'Their role', stamp: 'Stamp', verdict: 'Bottom line', callout: 'Note on the chart', metric: 'Value', display: 'Value',
}

/** The graphics he can fix, in order, with their place in the plan. */
export const graphicsOf = (spec) => (spec?.beats || [])
  .map((beat, index) => ({ key: String(beat?.id || `b${index + 1}`), beat, index }))
  .filter(({ beat }) => beat && (beat.kind || 'motion') === 'motion')
  .sort((a, b) => (a.beat.start || 0) - (b.beat.start || 0))

/** Every piece of text on a graphic he can retype: {path, name}, by the names cardText.js reads. */
export function cardFields({ props = {} } = {}) {
  const found = []
  const number = ['statNumber', 'toValue'].find((k) => props[k] !== undefined && props[k] !== null) // also when he just cleared it
  if (number) found.push({ path: number, name: 'Number' })
  const walk = (node, path, name) => {
    if (typeof node === 'string') { if (node.trim() || path) found.push({ path, name }) }
    else if (Array.isArray(node)) node.forEach((v, i) => walk(v, `${path}[${i}]`, `${name} ${i + 1}`))
    else if (node && typeof node === 'object') {
      for (const [k, v] of Object.entries(node)) {
        if (HIDDEN.has(k)) continue
        const own = NAMES[k] || k.replace(/([A-Z])/g, ' $1').toLowerCase().replace(/^./, (c) => c.toUpperCase())
        walk(v, path ? `${path}.${k}` : k, name ? `${name}, ${own.toLowerCase()}` : own)
      }
    }
  }
  walk(props, '', '')
  return found
}

/** One line that says which graphic this is. */
export function cardLine({ props = {} } = {}) {
  const p = props || {}
  const big = cardMetric(p) || p.statement || p.stamp || (p.statNumber === '' && p.statUnit)
    || (p.leftValue && p.rightValue ? `${p.leftValue} to ${p.rightValue}` : '')
    || (p.expected && p.actual ? `${p.expected} expected, ${p.actual} actual` : '')
  if (p.quote) return `“${p.quote}”`
  const about = p.headline || p.title || p.label || p.kicker || ''
  return [big, about].filter(Boolean).join(' · ') || (p.ticker ? `${p.ticker} chart` : 'Graphic')
}

const spot = (s) => (s >= 3600 ? `${Math.floor(s / 3600)}:${String(Math.floor((s % 3600) / 60)).padStart(2, '0')}` : `${Math.floor(s / 60)}`) + `:${String(Math.floor(s % 60)).padStart(2, '0')}`

/** The video or livestream a Short was cut from, and where in it: "around 4:12 and 9:20". */
export function sourceText(source) {
  const at = (source?.at || []).map(spot)
  const list = at.length > 4 ? `${at.slice(0, 3).join(', ')} and ${at.length - 3} more places` : at.length > 1 ? `${at.slice(0, -1).join(', ')} and ${at.at(-1)}` : at[0] || ''
  return { lead: source?.kind === 'stream' ? 'From your livestream' : 'From', name: source?.title || '', at: list && `around ${list}` }
}

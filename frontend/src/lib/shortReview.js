// Deciding on finished Shorts: which list one is in, the order to go through them, and what needs his attention.

/** 'decide' (not answered yet), 'post' (approved) or 'posted'. Stored as lifecycle_stage active / scheduled / posted. */
export function listOf(job) {
  const stage = job?.lifecycle_stage || 'active'
  if (stage === 'active') return 'decide'
  return stage === 'scheduled' ? 'post' : 'posted'
}

export const GROUPS = [
  { id: 'watch', label: 'Ready to watch' },
  { id: 'making', label: 'Being made' },
  { id: 'unmade', label: 'No video yet' },
]
export const groupOf = (job) => (job.status === 'ready' && job.output_mp4_path ? 'watch' : job.status === 'rendering' ? 'making' : 'unmade')

/** One list, with the ones he can watch right now first. */
export function reviewList(jobs, list, source = 'all') {
  const rank = (j) => GROUPS.findIndex((g) => g.id === groupOf(j))
  return jobs
    .filter((j) => listOf(j) === list && (source === 'all' || j.source_kind === source))
    .map((job, i) => ({ job, i }))
    .sort((a, b) => rank(a.job) - rank(b.job) || a.i - b.i)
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
  return [
    ['YouTube title', yt?.best_title || yt?.titles?.[0]?.title],
    ['YouTube description', yt?.description],
    ['YouTube pinned comment', yt?.pinned_comment],
    ['Instagram caption', ig?.caption],
    ['TikTok caption', tt?.caption],
  ].filter(([, text]) => text)
}

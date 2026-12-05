// Canonical Stage visual identity (7 unmistakable, non-overlapping semantic colors) & pretty date formatting

export const STAGE_META = {
  idea: {
    id: 'idea',
    label: '1. Idea',
    shortLabel: 'Idea',
    dot: 'bg-slate-400',
    bar: 'bg-slate-400',
    pill: 'border-slate-500/40 bg-slate-500/12 text-slate-600 dark:text-slate-300',
    select: 'border-slate-500/40 bg-slate-500/12 text-slate-700 dark:text-slate-200',
    tone: 'default',
  },
  scripting: {
    id: 'scripting',
    label: '2. Scripting',
    shortLabel: 'Scripting',
    dot: 'bg-sky-500',
    bar: 'bg-sky-500',
    pill: 'border-sky-500/40 bg-sky-500/12 text-sky-700 dark:text-sky-300',
    select: 'border-sky-500/45 bg-sky-500/12 text-sky-700 dark:text-sky-200',
    tone: 'info',
  },
  ready_to_record: {
    id: 'ready_to_record',
    label: '3. Ready to Record',
    shortLabel: 'Record',
    dot: 'bg-amber-500',
    bar: 'bg-amber-500',
    pill: 'border-amber-500/45 bg-amber-500/15 text-amber-700 dark:text-amber-300',
    select: 'border-amber-500/45 bg-amber-500/15 text-amber-700 dark:text-amber-200',
    tone: 'warn',
  },
  editing: {
    id: 'editing',
    label: '4. Editing & Animations',
    shortLabel: 'Editing',
    dot: 'bg-violet-500',
    bar: 'bg-violet-500',
    pill: 'border-violet-500/45 bg-violet-500/15 text-violet-700 dark:text-violet-300',
    select: 'border-violet-500/45 bg-violet-500/15 text-violet-700 dark:text-violet-200',
    tone: 'info',
  },
  packaging: {
    id: 'packaging',
    label: '5. Packaging',
    shortLabel: 'Packaging',
    dot: 'bg-rose-500',
    bar: 'bg-rose-500',
    pill: 'border-rose-500/45 bg-rose-500/15 text-rose-700 dark:text-rose-300',
    select: 'border-rose-500/45 bg-rose-500/15 text-rose-700 dark:text-rose-200',
    tone: 'danger',
  },
  scheduled: {
    id: 'scheduled',
    label: '6. Scheduled',
    shortLabel: 'Scheduled',
    dot: 'bg-teal-400',
    bar: 'bg-teal-400',
    pill: 'border-teal-400/45 bg-teal-400/15 text-teal-700 dark:text-teal-300',
    select: 'border-teal-400/45 bg-teal-400/15 text-teal-700 dark:text-teal-200',
    tone: 'info',
  },
  published: {
    id: 'published',
    label: '7. Published',
    shortLabel: 'Published',
    dot: 'bg-emerald-500',
    bar: 'bg-emerald-500',
    pill: 'border-emerald-500/45 bg-emerald-500/15 text-emerald-700 dark:text-emerald-300',
    select: 'border-emerald-500/45 bg-emerald-500/15 text-emerald-700 dark:text-emerald-200',
    tone: 'ok',
  },
  archived: {
    id: 'archived',
    label: 'Archived',
    shortLabel: 'Archived',
    dot: 'bg-zinc-500',
    bar: 'bg-zinc-500',
    pill: 'border-zinc-500/35 bg-zinc-500/10 text-zinc-500 dark:text-zinc-400',
    select: 'border-zinc-500/35 bg-zinc-500/10 text-zinc-500 dark:text-zinc-400',
    tone: 'default',
  },
}

export const KANBAN_ACTIVE_STAGES = [
  STAGE_META.idea,
  STAGE_META.scripting,
  STAGE_META.ready_to_record,
  STAGE_META.editing,
  STAGE_META.packaging,
  STAGE_META.scheduled,
]

export const ALL_STAGE_OPTIONS = [
  STAGE_META.idea,
  STAGE_META.scripting,
  STAGE_META.ready_to_record,
  STAGE_META.editing,
  STAGE_META.packaging,
  STAGE_META.scheduled,
  STAGE_META.published,
  STAGE_META.archived,
]

export function getStageMeta(stage) {
  return STAGE_META[stage] || STAGE_META.idea
}

export function stagePillStyle(stage) {
  return getStageMeta(stage).pill
}

export function stageSelectStyle(stage) {
  return getStageMeta(stage).select
}

export function stageShortLabel(stage) {
  return getStageMeta(stage).shortLabel
}

export function stageDisplayLabel(stage) {
  return getStageMeta(stage).label
}

export function isPostRecordStage(stage) {
  return stage === 'editing' || stage === 'packaging' || stage === 'scheduled' || stage === 'published' || stage === 'archived'
}

export function getPreprodProgress(proj) {
  if (!proj) return { done: 0, total: 3 }
  if (typeof proj.preprod_done === 'number') {
    return { done: proj.preprod_done, total: proj.preprod_total || 3 }
  }
  const cl = proj.checklist || {}
  const done = ['research', 'script', 'visuals'].filter((k) => cl[k]?.done).length
  return { done, total: 3 }
}

/**
 * Format an ISO date string ("2026-12-05") into a pretty human card label ("Sat, Dec 5", "Today · Dec 5", "Tomorrow · Dec 6").
 */
export function formatPrettyDate(isoStr, { includeRelative = true } = {}) {
  const clean = (isoStr || '').slice(0, 10)
  if (!/^\d{4}-\d{2}-\d{2}$/.test(clean)) return ''
  const [y, m, d] = clean.split('-').map(Number)
  const dt = new Date(y, m - 1, d)
  if (Number.isNaN(dt.getTime())) return ''

  const monthShort = dt.toLocaleString('en-US', { month: 'short' })
  const weekday = dt.toLocaleString('en-US', { weekday: 'short' })

  if (includeRelative) {
    const now = new Date()
    const today = new Date(now.getFullYear(), now.getMonth(), now.getDate())
    const diffDays = Math.round((dt.getTime() - today.getTime()) / 86400000)
    if (diffDays === 0) return `Today · ${monthShort} ${d}`
    if (diffDays === 1) return `Tomorrow · ${monthShort} ${d}`
  }

  return `${weekday}, ${monthShort} ${d}`
}

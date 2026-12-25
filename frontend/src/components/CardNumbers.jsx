import React, { useEffect, useState } from 'react'
import { api } from '@/lib/api'
import { cn } from '@/lib/utils'
import { count, day, percent } from '@/lib/channel'

const PARTS = [
  ['views', 'views', count], ['ctr', 'click rate', percent], ['minutes', 'minutes watched on average', (n) => n.toFixed(1)], ['subs', 'new subscribers', count],
]

/** How a published video did, next to the usual video of the half year before it. */
export function CardNumbers({ projectId }) {
  const [n, setN] = useState(null)
  useEffect(() => {
    let on = true
    setN(null)
    void api('GET', `/api/producer/projects/${encodeURIComponent(projectId)}/numbers`).then((d) => { if (on) setN(d.numbers || null) })
    return () => { on = false }
  }, [projectId])
  if (!n) return null
  return (
    <div className="flex shrink-0 flex-wrap items-baseline gap-x-7 gap-y-1 border-b border-[var(--border)] bg-[var(--surface)] px-5 py-2.5 text-[13px] tabular-nums" title={`On YouTube: ${n.title}\n${n.of ? `Usual is the middle of the ${n.of} videos before it${n.since ? `, since YouTube changed how it counts views on ${day(n.since)}` : ''}.` : 'There are too few videos before it to say what is usual.'}`}>
      {PARTS.filter(([key]) => n[key] !== null).map(([key, name, show]) => {
        const usual = n.usual[key]
        return (
          <span key={key} className="text-[var(--ink-secondary)]">
            <b className="text-[15px] font-semibold text-[var(--ink)]">{show(n[key])}</b> {name}
            {usual > 0 && <span className={cn('ml-1.5', !n.early && n[key] >= usual ? 'text-[var(--ok)]' : 'text-[var(--ink-muted)]')}>usually {show(usual)}</span>}
          </span>
        )
      })}
      {!n.by_title && <span className="text-[var(--ink-muted)]">Matched by stock and date: {n.title}</span>}
      {n.early && <span className="text-[var(--ink-muted)]">Still early, these numbers are from its first days.</span>}
    </div>
  )
}

import React, { useEffect, useState } from 'react'
import { api } from '@/lib/api'
import { Modal, Tag } from '@/components/ui/primitives'

const KINDS = { new: ['New', 'info'], better: ['Better', 'neutral'], fixed: ['Fixed', 'ok'] }

// "2026-12-22" is a calendar date. new Date() would read it as UTC and show the day before.
function prettyDate(iso) {
  const [y, m, d] = iso.split('-').map(Number)
  return new Date(y, m - 1, d).toLocaleDateString('en-US', { month: 'short', day: 'numeric', year: 'numeric' })
}

/** The version number in the sidebar. Clicking it shows what changed in each update. */
export function ChangeLog() {
  const [log, setLog] = useState(null)
  const [open, setOpen] = useState(false)

  const load = () => api('GET', '/api/changelog').then((d) => { if (!d.error) setLog(d) })
  useEffect(() => { load() }, [])

  if (!log) return null
  return (
    <>
      <button
        type="button"
        onClick={() => { setOpen(true); load() }}
        title="See what changed in each update"
        className="flex w-full items-center justify-between rounded-[7px] px-2.5 py-1.5 text-[11.5px] text-[var(--ink-muted)] hover:bg-[var(--surface-hover)] hover:text-[var(--ink)] cursor-pointer transition-colors"
      >
        <span>Version {log.version}</span>
        <span className="hidden xl:inline">What's new</span>
      </button>

      <Modal
        open={open}
        onOpenChange={setOpen}
        title="What's new in ClipCutter"
        description={`You're on version ${log.version}`}
        maxWidth="max-w-[600px]"
      >
        <div className="-mr-2 max-h-[62vh] space-y-6 overflow-y-auto pr-3" tabIndex={0} aria-label="Change log">
          {log.releases.map((r) => (
            <section key={r.version}>
              <div className="flex items-baseline justify-between gap-3">
                <h3 className="text-[13.5px] font-semibold text-[var(--ink)]">{r.title}</h3>
                <span className="shrink-0 text-[11.5px] text-[var(--ink-muted)]">{r.version} · {prettyDate(r.date)}</span>
              </div>
              <ul className="mt-2 space-y-1.5">
                {r.changes.map((c) => (
                  <li key={c.text} className="flex items-start gap-2.5 text-[12.5px] leading-[1.5] text-[var(--ink-secondary)]">
                    <span className="w-[50px] shrink-0"><Tag tone={KINDS[c.kind]?.[1]}>{KINDS[c.kind]?.[0] || c.kind}</Tag></span>
                    <span>{c.text}</span>
                  </li>
                ))}
              </ul>
            </section>
          ))}
        </div>
      </Modal>
    </>
  )
}

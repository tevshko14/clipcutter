import React, { useEffect, useState } from 'react'
import { ChevronDown, ChevronUp } from 'lucide-react'
import { api } from '@/lib/api'
import { listed } from '@/lib/channel'
import { onlyTicker } from '@/lib/titles'
import { Button, ToggleSwitch } from '@/components/ui/primitives'

const clicks = (n) => `${n.toFixed(1)}x`

/** What viewers clicked on this stock before, next to the title and thumbnail ideas. */
export function TitleResults({ ticker, extra, onExtra, label = 'One extra title per AI from these results' }) {
  const [found, setFound] = useState(null)
  const [open, setOpen] = useState(false)

  useEffect(() => {
    let gone = false
    const later = setTimeout(async () => {
      const d = await api('GET', `/api/title-lab/results?ticker=${encodeURIComponent(ticker || '')}`)
      if (!gone) setFound(d.error ? null : d)
    }, 300)
    return () => { gone = true; clearTimeout(later) }
  }, [ticker])

  if (!found?.better.length) return null
  const Arrow = open ? ChevronUp : ChevronDown
  return (
    <div className="rounded-[9px] border border-[var(--border)] bg-[var(--surface-subtle)] px-3.5 py-2.5">
      <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2">
        <button type="button" onClick={() => setOpen((v) => !v)} aria-expanded={open} className="flex cursor-pointer items-center gap-1.5 text-left text-[13px] font-semibold">
          <Arrow className="h-3.5 w-3.5 shrink-0" />{found.own ? `What got clicked on your ${found.ticker} videos` : 'What got clicked on your channel'}
        </button>
        <ToggleSwitch checked={extra} onCheckedChange={onExtra} label={label} />
      </div>
      {open && (
        <div className="mt-2.5 border-t border-[var(--border)] pt-2.5">
          <p className="mb-2 text-[13px] text-[var(--ink-secondary)]">
            {found.own && `From ${found.n} videos. `}Click rate next to your usual one in the weeks around it, since YouTube changed how it counts.
            {found.habits.length > 0 && ` Titles with ${listed(found.habits.map((h) => `${h.name} got ${clicks(h.times)}`))} the clicks of others about the same stock.`}
          </p>
          <div className="grid gap-x-6 gap-y-3 lg:grid-cols-2">
            <Side name={found.own && found.borrowed ? 'More clicks than usual, all stocks' : 'More clicks than usual'} rows={found.better} good />
            {found.worse.length > 0 && <Side name={found.own && found.borrowed ? `Fewer clicks than usual, ${found.ticker}` : 'Fewer clicks than usual'} rows={found.worse} />}
          </div>
        </div>
      )}
    </div>
  )
}

/** One title with the company's name, when its ticker isn't that name. */
export function CompanyName({ ticker, company, onCompany, on, onOn }) {
  useEffect(() => {
    let gone = false
    const later = setTimeout(async () => {
      const d = await api('GET', `/api/title-lab/company?ticker=${encodeURIComponent(ticker || '')}`)
      if (!gone) onCompany(d.company || null)
    }, 300)
    return () => { gone = true; clearTimeout(later) }
  }, [ticker, onCompany])

  if (!company) return null
  return (
    <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 rounded-[9px] border border-[var(--border)] bg-[var(--surface-subtle)] px-3.5 py-2.5">
      <p className="text-[13px]"><span className="font-semibold">{company.name}, not only {company.ticker}.</span> <span className="text-[var(--ink-secondary)]">So far, mostly on your Nebius videos, titles with the name reached more people who aren't subscribed.</span></p>
      <ToggleSwitch id="company-name" checked={on} onCheckedChange={onOn} label={`Always one title with "${company.name}"`} />
    </div>
  )
}

/** A short note under a title that has the ticker and not the name. */
export function OnlyTicker({ title, company }) {
  if (!onlyTicker(title, company)) return null
  return <p data-only-ticker className="text-[13px] text-[var(--warn)]">Only says {company.ticker}. New viewers may know {company.name} better.</p>
}

function Side({ name, rows, good = false }) {
  return (
    <div>
      <h3 className="mb-1.5 text-[12px] font-medium text-[var(--ink-muted)]">{name}</h3>
      <ul className="space-y-2">
        {rows.map((r) => (
          <li key={r.id} className="flex items-center gap-3">
            <img src={`https://i.ytimg.com/vi/${r.id}/mqdefault.jpg`} alt="" loading="lazy" referrerPolicy="no-referrer" className="aspect-video w-[104px] shrink-0 rounded-[6px] bg-[var(--surface-active)] object-cover" />
            <div className="min-w-0 text-[13px]">
              <p className="line-clamp-2 leading-snug">{r.title}</p>
              <p className="mt-0.5 text-[12px] tabular-nums text-[var(--ink-secondary)]"><b className={good ? 'font-semibold text-[var(--ok)]' : 'font-semibold text-[var(--warn)]'}>{clicks(r.times)}</b> your usual, {r.ctr.toFixed(1)}% clicked</p>
            </div>
          </li>
        ))}
      </ul>
    </div>
  )
}

/** The extra titles, apart from the ones made by the playbook. */
export function ExtraTitles({ lanes, ...rest }) {
  const of = (kind) => lanes.flatMap((lane) => (lane.titles || []).filter((t) => t[kind]).map((t) => ({ t, lane })))
  return <><Extras name="Extra, from your results" rows={of('from_results')} {...rest} /><Extras name="Extra, with the company's name" rows={of('from_name')} {...rest} /></>
}

function Extras({ name, rows, picked, useLabel, usedLabel, onPick, onCopy, onTweak }) {
  if (!rows.length) return null
  return (
    <section className="rounded-[12px] border border-[var(--border)] bg-[var(--surface)] px-4 py-3">
      <h3 className="text-[13px] font-semibold">{name}</h3>
      <ul>
        {rows.map(({ t, lane }) => (
          <li key={lane.id} className="flex flex-wrap items-center gap-x-4 gap-y-2 border-b border-[var(--border)] py-3 last:border-0 last:pb-1">
            <div className="min-w-[280px] flex-1">
              <p className="text-[15px] font-semibold leading-snug">{t.title}</p>
              <p className="mt-1 text-[13px] leading-relaxed text-[var(--ink-secondary)]">{t.why_tevis}</p>
              <p className="mt-1 text-[12px] text-[var(--ink-muted)]">{lane.name}, {t.score}/100{t.thumbnail_hook && `, thumbnail: ${t.thumbnail_hook}`}</p>
            </div>
            <div className="flex items-center gap-1.5">
              <Button variant="ghost" size="xs" onClick={() => onCopy(t.title)}>Copy</Button>
              <Button variant="ghost" size="xs" onClick={() => onTweak(t.title, t.thumbnail_hook || '', lane.id)}>Tweak</Button>
              <Button variant="secondary" size="xs" onClick={() => onPick(t, lane.id)}>{picked === t.title ? usedLabel : useLabel}</Button>
            </div>
          </li>
        ))}
      </ul>
    </section>
  )
}

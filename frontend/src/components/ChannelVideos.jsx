import React, { useEffect, useMemo, useState } from 'react'
import { ArrowDown, ArrowUp, Loader2, Pencil, Search } from 'lucide-react'
import { toast } from 'sonner'
import { api } from '@/lib/api'
import { cn } from '@/lib/utils'
import { TYPES, count, day, find, held, length, many, money, percent } from '@/lib/channel'
import { Label, LabelForm } from '@/components/ChannelLabel'
import { Button, Input, Select } from '@/components/ui/primitives'

const PAGE = 100
const COLUMNS = [
  ['date', 'Published', (v) => day(v.date, true)], ['sec', 'Length', (v) => length(v.sec)], ['views', 'Views', (v) => count(v.views)], ['engaged', 'Engaged views', (v) => count(v.engaged)],
  ['held', 'Minutes watched', (v) => (held(v) === null ? '–' : held(v).toFixed(1))], ['ctr', 'Click rate', (v) => percent(v.ctr)], ['imp', 'Impressions', (v) => count(v.imp)],
  ['subs', 'Subscribers', (v) => count(v.subs)], ['rev', 'Revenue', (v) => money(v.rev)],
]

/** Every video like in the sheet. Clicking a label corrects it. */
export function ChannelVideos({ labels, through, since, onChanged }) {
  const [videos, setVideos] = useState(null)
  const [error, setError] = useState('')
  const [q, setQ] = useState({ text: '', type: '', year: '', since: '', ticker: '', by: 'date', down: true })
  const [shown, setShown] = useState(PAGE)
  const [editing, setEditing] = useState('')
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    void api('GET', '/api/channel/videos').then((d) => { if (d.error) setError(d.error); else { setVideos(d.videos); setError('') } })
  }, [through])
  const cols = useMemo(() => COLUMNS.filter(([key]) => key !== 'engaged' || videos?.some((v) => v.engaged !== null)), [videos])
  const list = useMemo(() => find(videos || [], q), [videos, q])
  const years = useMemo(() => [...new Set((videos || []).map((v) => v.date.slice(0, 4)))].sort().reverse(), [videos])
  const set = (more) => { setQ((old) => ({ ...old, ...more })); setShown(PAGE) }

  async function relabel(v, type, ticker) {
    setBusy(true)
    const d = await api('PUT', `/api/channel/videos/${encodeURIComponent(v.id)}`, { type, ticker })
    setBusy(false)
    if (d.error) { toast.error(d.error); return }
    setVideos((old) => old.map((x) => (x.id === v.id ? d.video : x)))
    setEditing('')
    onChanged()
  }

  if (error) return <p className="py-20 text-center text-[14px] text-[var(--ink-secondary)]">{error}</p>
  if (!videos) return <div className="flex justify-center py-20"><Loader2 className="h-5 w-5 animate-spin text-[var(--ink-muted)]" /></div>

  const head = (key, name, left = false) => {
    const on = q.by === key
    const Arrow = q.down ? ArrowDown : ArrowUp
    return (
      <th key={key} aria-sort={on ? (q.down ? 'descending' : 'ascending') : 'none'} className={left ? 'py-2 text-left font-medium' : 'pl-3 text-right font-medium'}>
        <button type="button" onClick={() => set(on ? { down: !q.down } : { by: key, down: !['title', 'type', 'ticker'].includes(key) })} className="inline-flex cursor-pointer items-center gap-1 whitespace-nowrap hover:text-[var(--ink)]">
          {name}{on && <Arrow className="h-3 w-3" />}
        </button>
      </th>
    )
  }
  return (
    <div className="px-5 pb-8">
      <div className="flex flex-wrap items-center gap-2 py-3">
        <div className="relative">
          <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-[var(--ink-muted)]" />
          <Input aria-label="Search videos" placeholder="Search titles" value={q.text} onChange={(e) => set({ text: e.target.value })} className="h-8 w-[220px] pl-8" />
        </div>
        <Select title="Year" value={q.since ? 'new' : q.year} onChange={(e) => set(e.target.value === 'new' ? { year: '', since } : { year: e.target.value, since: '' })}><option value="">Any time</option><option value="new">Since {day(since, true)}</option>{years.map((y) => <option key={y}>{y}</option>)}</Select>
        <Select title="Kind of video" value={q.type} onChange={(e) => set({ type: e.target.value })}><option value="">Any kind</option>{TYPES.map((t) => <option key={t}>{t}</option>)}</Select>
        <Select title="Ticker or show" value={q.ticker} onChange={(e) => set({ ticker: e.target.value })} className="max-w-[200px]"><option value="">Any label</option>{labels.map((t) => <option key={t}>{t}</option>)}</Select>
        <span className="ml-1 text-[13px] text-[var(--ink-secondary)]">{many(list.length, 'video')}</span>
      </div>
      <div className="overflow-x-auto">
        <table className="w-full text-[13px] tabular-nums">
          <thead className="text-[12px] text-[var(--ink-muted)]"><tr className="border-b border-[var(--border)]">{head('title', 'Title', true)}{head('type', 'Kind', true)}{head('ticker', 'Label', true)}{cols.map(([key, name]) => head(key, name))}</tr></thead>
          <tbody>
            {list.slice(0, shown).map((v) => (
              <tr key={v.id} className="border-b border-[var(--border)] hover:bg-[var(--surface-hover)]">
                <td className="max-w-[260px] truncate py-2 pr-3 2xl:max-w-[420px]" title={v.title}>{v.title}</td>
                {editing === v.id
                  ? <td colSpan={cols.length + 2} className="py-1"><LabelForm type={v.type} ticker={v.ticker} labels={labels} button="Save" busy={busy} onCancel={() => setEditing('')} onSubmit={(type, ticker) => relabel(v, type, ticker)} /></td>
                  : (
                    <>
                      <td className="pr-4 text-[var(--ink-secondary)]">{v.type || '–'}</td>
                      <td className="whitespace-nowrap">
                        <button type="button" onClick={() => setEditing(v.id)} title="Change the kind or label" className="group inline-flex cursor-pointer items-center gap-1.5">
                          <Label ticker={v.ticker} /><Pencil className="h-3 w-3 text-[var(--ink-muted)] opacity-0 group-hover:opacity-100 group-focus-visible:opacity-100" />
                        </button>
                      </td>
                      {cols.map(([key, , show]) => {
                        const old = ['views', 'held'].includes(key) && v.date < since
                        return <td key={key} className={cn('whitespace-nowrap pl-3 text-right', old && 'text-[var(--ink-muted)]')} title={old ? `Counted the old way, so it doesn't compare with videos from ${day(since, true)} on` : undefined}>{show(v)}</td>
                      })}
                    </>
                  )}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {list.length === 0 && <p className="py-12 text-center text-[14px] text-[var(--ink-secondary)]">No video matches that.</p>}
      {list.length > shown && <div className="pt-4 text-center"><Button size="sm" onClick={() => setShown(shown + PAGE)}>Show {Math.min(PAGE, list.length - shown)} more</Button></div>}
    </div>
  )
}

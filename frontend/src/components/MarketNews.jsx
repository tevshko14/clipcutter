import React, { useCallback, useEffect, useState } from 'react'
import { CalendarPlus, Check, ChevronDown, ExternalLink, FileText, Loader2, RefreshCw } from 'lucide-react'
import { toast } from 'sonner'
import { api } from '@/lib/api'
import { cn } from '@/lib/utils'
import { arrange, clock, isoDay, laterShow, pct, watchRows } from '@/lib/marketNews'
import { Button, Input, Modal, SegmentedControl, Select, StatusDot, Tag, ToggleSwitch } from '@/components/ui/primitives'

const TONE = { good: 'ok', bad: 'danger', mixed: 'warn' }
const TONE_SAYS = { good: 'Good news', bad: 'Bad news', mixed: 'Mixed' }
const STATUS = { confirmed: 'Confirmed', reported: 'Reported', claim: "One side's claim" }

const at = (iso) => {
  // Runs are saved with their Eastern offset, so the clock in the text is already Eastern.
  return clock(iso, String(iso || '').slice(0, 10))
}
const dayName = (iso, opts) => {
  const [y, m, d] = iso.split('-').map(Number)
  return new Date(y, m - 1, d).toLocaleDateString('en-US', opts)
}
const longDay = (iso) => dayName(iso, { weekday: 'long', month: 'long', day: 'numeric' })
const shortDay = (iso) => dayName(iso, { weekday: 'short', month: 'short', day: 'numeric' })

export function MarketNews({ onOpenCard, onCardsChanged }) {
  const [data, setData] = useState(null)
  const [day, setDay] = useState('')
  const [live, setLive] = useState(null)
  const [mode, setMode] = useState('') // '' lets the day decide: everything for the first show, only what's new for a later one
  const [open, setOpen] = useState({})
  const [older, setOlder] = useState(false)
  const [making, setMaking] = useState(null)
  const [busy, setBusy] = useState('')

  const load = useCallback(async () => {
    const d = await api('GET', `/api/news${day ? `?day=${day}` : ''}`)
    if (!d.error) setData(d)
  }, [day])

  const running = Boolean(data?.run)
  useEffect(() => {
    load()
    const t = setInterval(load, running ? 2500 : 20000)
    return () => clearInterval(t)
  }, [load, running])

  const isToday = !data || data.day === data.today
  useEffect(() => {
    if (!isToday) return
    const get = async () => {
      const p = await api('GET', '/api/news/prices')
      if (p.ok) setLive(p)
    }
    get()
    const t = setInterval(get, 60000)
    return () => clearInterval(t)
  }, [isToday])

  if (!data) {
    return (
      <div className="flex items-center justify-center gap-2 py-24 text-[13px] text-[var(--ink-muted)]">
        <Loader2 className="h-4 w-4 animate-spin" />
        Loading…
      </div>
    )
  }

  const canSplit = arrange(data, false).added + arrange(data, false).updated > 0
  const since = canSplit && (mode ? mode === 'since' : laterShow(data))
  const view = arrange(data, since)
  const last = [...data.batches].reverse().find((b) => b.finished)
  const worked = [...data.batches].reverse().find((b) => b.finished && !b.problem)
  const firstClock = view.first ? at(view.first.started) : ''
  const sinceLabel = firstClock.endsWith('AM') ? 'this morning' : firstClock
  const before = view.first ? data.prices[view.first.id] : null
  const shownPrices = isToday && live ? live : Object.values(data.prices).sort((a, b) => b.at - a.at)[0]
  const empty = !data.stories.length
  const failed = !running && last?.failed?.length && !last.problem

  async function checkNow() {
    setBusy('check')
    const d = await api('POST', '/api/news/check', {})
    setBusy('')
    if (d.error) { toast.error(d.error); return }
    setDay('')
    setMode('')
    setData(d)
  }

  async function makePdf() {
    setBusy('pdf')
    const d = await api('POST', `/api/news/${data.day}/pdf`, {})
    setBusy('')
    if (d.error) toast.error(d.error)
    else toast.success('The PDF is open in Preview')
  }

  async function setAuto(on) {
    const d = await api('PUT', '/api/news/settings', { auto: on })
    if (d.error) toast.error(d.error)
    else setData((x) => ({ ...x, settings: d.settings, next: d.next }))
  }

  const isOpen = (s, i, top) => open[s.id] ?? (top && i === 0)
  const row = (s, i, top) => (
    <Story key={s.id} story={s} day={data.day} first={view.first} big={top} open={isOpen(s, i, top)}
      onToggle={() => setOpen((o) => ({ ...o, [s.id]: !isOpen(s, i, top) }))} onMake={() => setMaking(s)} onOpenCard={onOpenCard} />
  )

  return (
    <div className="bg-[var(--surface)]">
      <header className="flex flex-wrap items-center justify-between gap-x-4 gap-y-3 border-b border-[var(--border)] px-6 py-4">
        <div className="min-w-0 flex-1 basis-[320px]">
          <h1 className="text-[18px] font-semibold tracking-[-0.02em] text-[var(--ink)]">{longDay(data.day)}</h1>
          <p className="mt-0.5 text-[13px] text-[var(--ink-secondary)]">
            {worked ? `Updated ${at(worked.finished)}` : isToday ? 'Not checked yet' : 'No news saved'}
            {canSplit && ` · ${[view.added && `${view.added} new`, view.updated && `${view.updated} updated`].filter(Boolean).join(', ')} since ${firstClock}`}
            {data.note && ` · ${data.note}`}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {canSplit && (
            <SegmentedControl value={since ? 'since' : 'all'} onChange={setMode}
              options={[{ value: 'since', label: `Since ${sinceLabel}` }, { value: 'all', label: 'Whole day' }]} />
          )}
          {data.days.length > 1 && (
            <Select value={data.day} onChange={(e) => { setDay(e.target.value); setMode(''); setOpen({}) }} className="h-8 text-[13px]" aria-label="Day">
              {data.days.map((d) => <option key={d} value={d}>{d === data.today ? 'Today' : shortDay(d)}</option>)}
            </Select>
          )}
          {!empty && (
            <Button variant="ghost" size="sm" onClick={makePdf} disabled={busy === 'pdf'}>
              {busy === 'pdf' ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <FileText className="h-3.5 w-3.5" />}
              PDF
            </Button>
          )}
          <Button variant="primary" size="sm" onClick={checkNow} disabled={running || busy === 'check'}>
            {running || busy === 'check' ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <RefreshCw className="h-3.5 w-3.5" />}
            {running ? 'Checking…' : 'Check now'}
          </Button>
        </div>
      </header>

      {shownPrices?.market?.length > 0 && (
        <div className="flex flex-wrap gap-x-7 gap-y-1.5 border-b border-[var(--border)] px-6 py-3 text-[13px]">
          {shownPrices.market.map((m) => (
            <span key={m.symbol} className="whitespace-nowrap text-[var(--ink-secondary)]">
              {m.name} <span className="font-medium tabular-nums text-[var(--ink)]">{m.price}</span> <Move v={m.pct} plain={m.symbol === 'US10Y'} />
            </span>
          ))}
        </div>
      )}

      {data.run && <Progress run={data.run} />}
      {!running && last?.problem && (
        <Notice>
          {last.problem} {empty ? '' : 'Everything found so far is still here. '}{data.settings.auto && last.id in SHOWS ? 'It tries again by itself.' : 'Try Check now again in a bit.'}
        </Notice>
      )}
      {failed ? <Notice>Couldn&apos;t finish looking at: {last.failed.map((k) => TOPIC[k] || k).join(', ')}. {last.id in SHOWS ? 'It tries again by itself.' : 'Check now looks again.'}</Notice> : null}

      <div className="grid grid-cols-1 lg:grid-cols-[minmax(0,1fr)_270px] xl:grid-cols-[minmax(0,1fr)_320px]">
        <div className="min-w-0 px-6 py-5">
          {empty && !running && (
            <div className="py-16 text-center">
              <p className="text-[14px] font-medium text-[var(--ink)]">No news yet for this day</p>
              {isToday && <p className="mt-1 text-[13px] text-[var(--ink-secondary)]">Click Check now. The first stories show up in about two minutes, the whole list in about four.</p>}
            </div>
          )}
          {view.top.length > 0 && (
            <Group name={since ? 'New for the show' : 'Top stories for the show'}>{view.top.map((s, i) => row(s, i, true))}</Group>
          )}
          {view.sectors.length > 0 && view.top.length > 0 && <h2 className="mt-8 text-[14px] font-semibold text-[var(--ink)]">More news</h2>}
          {view.sectors.map((x) => <Group key={x.key} name={x.name} small>{x.stories.map((s, i) => row(s, i, false))}</Group>)}
          {view.older.length > 0 && (
            <section className="mt-8">
              <button type="button" aria-expanded={older} onClick={() => setOlder(!older)}
                className="flex w-full cursor-pointer items-center gap-2 border-t border-[var(--border)] py-3 text-left text-[13px] text-[var(--ink-secondary)] hover:text-[var(--ink)]">
                <ChevronDown className={cn('h-3.5 w-3.5 transition-transform', !older && '-rotate-90')} />
                From {firstClock.endsWith('AM') ? 'this morning' : 'earlier'}, nothing new ({view.older.length})
              </button>
              {older && <div className="divide-y divide-[var(--border)]">{view.older.map((s, i) => row(s, i, false))}</div>}
            </section>
          )}
        </div>

        <aside className="space-y-7 border-t border-[var(--border)] px-6 py-5 lg:border-l lg:border-t-0">
          {data.releases.map((r) => <Release key={r.name} release={r} day={data.day} />)}
          {shownPrices?.stocks?.length > 0 && <Watchlist rows={watchRows(shownPrices, before, since)} since={since} from={firstClock} />}
          {data.coming.length > 0 && (
            <section>
              <h2 className="border-b border-[var(--border)] pb-2 text-[13px] font-semibold text-[var(--ink)]">Coming up</h2>
              {data.coming.map((c) => (
                <div key={c.date + c.what} className="grid grid-cols-[84px_1fr] gap-3 border-b border-[var(--border)] py-2 text-[13px] last:border-0">
                  <span className="text-[var(--ink-muted)]">{c.date === data.day ? 'Today' : shortDay(c.date)}</span>
                  <span className="text-[var(--ink-secondary)]">{c.tickers.length > 0 && <b className="font-medium text-[var(--ink)]">{c.tickers.join(' ')} </b>}{c.what}</span>
                </div>
              ))}
            </section>
          )}
          <section className="text-[13px] text-[var(--ink-secondary)]">
            <div className="flex items-center justify-between gap-3">
              <span className="font-medium text-[var(--ink)]">Check before every show</span>
              <ToggleSwitch checked={data.settings.auto} onCheckedChange={setAuto} ariaLabel="Check before every show" />
            </div>
            <p className="mt-1">
              {data.settings.auto
                ? `Weekdays at ${hour(data.settings.morning)} and ${hour(data.settings.afternoon)}, or as soon as your Mac is on. Leave ClipCutter open. It uses only your Claude plan.`
                : 'Off. The list only changes when you click Check now.'}
            </p>
          </section>
        </aside>
      </div>

      {making && (
        <MakeVideo story={making} day={data.day} today={data.today} onClose={() => setMaking(null)}
          onMade={(d) => { setMaking(null); setData(d); onCardsChanged?.() }} />
      )}
    </div>
  )
}

const SHOWS = { morning: 1, afternoon: 1 }
const TOPIC = { markets: 'Markets and economy', core: 'Your main stocks', chips: 'Chips', ai: 'AI companies and big tech', infra: 'AI infrastructure', fintech: 'Fintech and crypto', space: 'Space, cars and software' }
const hour = (t) => clock(`2000-01-01T${t}`, '2000-01-01')

function Move({ v, plain }) {
  return <span className={cn('tabular-nums', plain || !v ? 'text-[var(--ink-secondary)]' : v > 0 ? 'text-[var(--ok)]' : 'text-[var(--brand)]')}>{pct(v)}</span>
}

function Notice({ children }) {
  return <div role="status" className="border-b border-[var(--border)] bg-[var(--surface-subtle)] px-6 py-2.5 text-[13px] text-[var(--ink-secondary)]">{children}</div>
}

function Progress({ run }) {
  const left = run.topics.filter((t) => t.state === 'waiting' || t.state === 'searching')
  return (
    <div role="status" className="flex items-start gap-2 border-b border-[var(--border)] bg-[var(--surface-subtle)] px-6 py-2.5 text-[13px] text-[var(--ink-secondary)]">
      <Loader2 className="mt-0.5 h-3.5 w-3.5 shrink-0 animate-spin text-[var(--info)]" />
      <span>{left.length ? `Still looking at: ${left.map((t) => t.name).join(', ')}. Stories appear as they're found.` : 'Putting the list in order…'}</span>
    </div>
  )
}

function Group({ name, small, children }) {
  return (
    <section className={small ? 'mt-4' : ''}>
      <h2 className={cn('border-b border-[var(--border)] pb-2', small ? 'text-[13px] text-[var(--ink-muted)]' : 'text-[14px] font-semibold text-[var(--ink)]')}>{name}</h2>
      <div className="divide-y divide-[var(--border)]">{children}</div>
    </section>
  )
}

function Links({ links }) {
  return links.map((x) => (
    <a key={x.url} href={x.url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-[var(--info)] hover:underline">
      {x.source}<ExternalLink className="h-3 w-3" />
    </a>
  ))
}

function Story({ story: s, day, first, big, open, onToggle, onMake, onOpenCard }) {
  const news = s.updates.filter((u) => u.batch !== first?.id)
  const newest = news[news.length - 1]
  return (
    <article className={big ? 'py-3' : 'py-2'}>
      <button type="button" onClick={onToggle} aria-expanded={open} className="group flex w-full cursor-pointer items-start gap-3 text-left">
        <span title={TONE_SAYS[s.tone]} className={cn('flex shrink-0 items-center', big ? 'h-[21px]' : 'h-[19px]')}><StatusDot tone={TONE[s.tone]} /><span className="sr-only">{TONE_SAYS[s.tone]}</span></span>
        <span className="min-w-0 flex-1">
          <span className={cn('leading-snug text-[var(--ink)]', big ? 'text-[15px] font-semibold' : 'text-[14px]')}>
            {s.tickers.length > 0 && <span className="mr-2 text-[13px] font-semibold text-[var(--ink-secondary)]">{s.tickers.slice(0, 3).join(' ')}</span>}
            {s.headline}
          </span>
          {newest && !open && <span className="mt-0.5 block text-[13px] text-[var(--ink-secondary)]">{newest.text}</span>}
        </span>
        <span className="flex shrink-0 items-center gap-2 pt-0.5 text-[12px] text-[var(--ink-muted)]">
          {s.project_id && <Check className="h-3.5 w-3.5 text-[var(--ok)]" aria-label="On your calendar" />}
          {s.mark && <Tag tone={s.mark === 'New' ? 'ok' : 'info'}>{s.mark}</Tag>}
          <span className="hidden whitespace-nowrap tabular-nums sm:inline">{clock(newest?.time || s.time, day) || 'Time not shown'}</span>
          <ChevronDown className={cn('h-3.5 w-3.5 transition-transform', !open && '-rotate-90')} />
        </span>
      </button>

      {open && (
        <div className="mt-2 max-w-[760px] space-y-2.5 pl-[19px] text-[14px] leading-relaxed text-[var(--ink-secondary)]">
          {[...s.updates].reverse().map((u) => (
            <div key={u.id} className="border-l-2 border-[var(--info)] pl-3">
              <p className="text-[var(--ink)]"><span className="mr-1.5 text-[13px] text-[var(--ink-muted)]">{clock(u.time, day) || 'Time not shown'}</span>{u.text}</p>
              <p className="text-[13px]">{STATUS[u.status]} · <Links links={[u]} /></p>
            </div>
          ))}
          {s.updates.length > 0 && <p className="text-[13px] text-[var(--ink-muted)]">Earlier{s.time && `, ${clock(s.time, day)}`}</p>}
          {s.what && <p className="text-[var(--ink)]">{s.what}</p>}
          {s.table && <Table columns={s.table.columns} rows={s.table.rows} />}
          {s.numbers.length > 0 && (
            <dl className="flex flex-wrap gap-x-7 gap-y-1.5 text-[13px]">
              {s.numbers.map((n) => <div key={n.label}><dt className="inline">{n.label} </dt><dd className="inline font-semibold tabular-nums text-[var(--ink)]">{n.value}</dd></div>)}
            </dl>
          )}
          {s.why && <p><b className="font-medium text-[var(--ink)]">Why it matters:</b> {s.why}</p>}
          {s.unknown && <p><b className="font-medium text-[var(--ink)]">Not settled:</b> {s.unknown}</p>}
          {s.ask && <p><b className="font-medium text-[var(--ink)]">Ask on air:</b> {s.ask}</p>}
          <div className="flex flex-wrap items-center gap-x-4 gap-y-2 pt-0.5 text-[13px]">
            <span>{STATUS[s.status]}</span>
            <Links links={s.links} />
            {s.project_id ? (
              <Button variant="ghost" size="xs" onClick={() => onOpenCard(s.project_id)}><Check className="h-3 w-3" />Open the card</Button>
            ) : (
              <Button variant="secondary" size="xs" onClick={onMake}><CalendarPlus className="h-3 w-3" />Make a video</Button>
            )}
          </div>
        </div>
      )}
    </article>
  )
}

function Table({ columns, rows }) {
  return (
    <div className="overflow-x-auto">
      <table className="text-left text-[13px]">
        <thead><tr>{columns.map((c, i) => <th key={i} className="border-b border-[var(--border)] py-1 pr-4 font-normal text-[var(--ink-muted)]">{c}</th>)}</tr></thead>
        <tbody>{rows.map((r, i) => <tr key={i}>{r.map((c, j) => <td key={j} className={cn('border-b border-[var(--border)] py-1 pr-4', j && 'font-medium tabular-nums text-[var(--ink)]')}>{c}</td>)}</tr>)}</tbody>
      </table>
    </div>
  )
}

function Release({ release: r, day }) {
  const out = r.rows.some((x) => x.actual)
  return (
    <section>
      <div className="flex items-baseline justify-between gap-3 pb-1">
        <h2 className="text-[13px] font-semibold text-[var(--ink)]">{r.name}</h2>
        {out ? <Tag tone="ok">Results in</Tag> : <span className="text-[12px] text-[var(--ink-muted)]">{clock(r.time, day)}</span>}
      </div>
      <Table columns={['', 'Expected', 'Actual']} rows={r.rows.map((x) => [x.label, x.expected || '?', x.actual || (out ? '?' : 'Not out yet')])} />
    </section>
  )
}

function Watchlist({ rows, since, from }) {
  const early = rows.some((r) => r.premarket)
  return (
    <section>
      <div className="flex items-baseline justify-between gap-3 border-b border-[var(--border)] pb-2">
        <h2 className="text-[13px] font-semibold text-[var(--ink)]">Watchlist</h2>
        <span className="text-[12px] text-[var(--ink-muted)]">{since ? `Biggest moves since ${from}` : early ? 'Premarket' : 'Last price'}</span>
      </div>
      <table className="w-full text-[13px] tabular-nums">
        <tbody>
          {rows.map((r) => (
            <tr key={r.symbol} className="border-b border-[var(--border)] last:border-0">
              <td className="py-1.5 font-medium text-[var(--ink)]">{r.symbol}</td>
              <td className="py-1.5 text-right text-[var(--ink-secondary)]">${r.price.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}</td>
              {since && <td className="py-1.5 pl-3 text-right" title={`Since ${from}`}><Move v={r.since} /></td>}
              <td className="py-1.5 pl-3 text-right" title="Today"><Move v={r.pct} plain={since} /></td>
            </tr>
          ))}
        </tbody>
      </table>
      {since && <p className="pt-1.5 text-[12px] text-[var(--ink-muted)]">First since {from}, then today.</p>}
    </section>
  )
}

function MakeVideo({ story, day, today, onClose, onMade }) {
  const [title, setTitle] = useState(story.headline)
  const [ticker, setTicker] = useState(story.tickers[0] || '')
  const [date, setDate] = useState(today)
  const [saving, setSaving] = useState(false)

  async function save() {
    if (!title.trim() || !date || saving) return
    setSaving(true)
    const d = await api('POST', `/api/news/${day}/stories/${story.id}/card`, { title: title.trim(), ticker: ticker.trim(), target_date: date })
    setSaving(false)
    if (d.error) { toast.error(d.error); return }
    toast.success(`On your calendar for ${shortDay(date)}`)
    onMade(d)
  }

  return (
    <Modal open onOpenChange={(o) => !o && onClose()} title="Make a video" description="The story, its numbers and its links go in the description." maxWidth="max-w-[520px]">
      <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); save() }}>
        <div className="grid grid-cols-[1fr_96px] gap-3">
          <label className="text-[13px] text-[var(--ink-secondary)]">Title
            <Input value={title} onChange={(e) => setTitle(e.target.value)} autoFocus className="mt-1" />
          </label>
          <label className="text-[13px] text-[var(--ink-secondary)]">Ticker
            <Input value={ticker} onChange={(e) => setTicker(e.target.value.toUpperCase())} maxLength={12} className="mt-1" />
          </label>
        </div>
        <fieldset>
          <legend className="text-[13px] text-[var(--ink-secondary)]">Day</legend>
          <div className="mt-1.5 grid grid-cols-7 gap-1.5">
            {Array.from({ length: 7 }, (_, i) => isoDay(today, i)).map((d, i) => (
              <button key={d} type="button" aria-pressed={d === date} onClick={() => setDate(d)}
                className={cn('cursor-pointer rounded-[8px] border py-1.5 text-center text-[12px]',
                  d === date ? 'border-[var(--ink)] bg-[var(--ink)] text-[var(--surface)]' : 'border-[var(--border-strong)] text-[var(--ink-secondary)] hover:bg-[var(--surface-hover)]')}>
                {i ? dayName(d, { weekday: 'short' }) : 'Today'}<span className="block text-[14px] font-medium">{Number(d.slice(8))}</span>
              </button>
            ))}
          </div>
          <label className="mt-2 flex items-center gap-2 text-[13px] text-[var(--ink-secondary)]">Another day
            <Input type="date" min={today} value={date} onChange={(e) => setDate(e.target.value)} className="w-[150px]" />
          </label>
        </fieldset>
        <div className="flex justify-end gap-2">
          <Button variant="ghost" size="sm" onClick={onClose}>Cancel</Button>
          <Button variant="primary" size="sm" type="submit" disabled={saving || !title.trim() || !date}>
            {saving ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <CalendarPlus className="h-3.5 w-3.5" />}Add to calendar
          </Button>
        </div>
      </form>
    </Modal>
  )
}

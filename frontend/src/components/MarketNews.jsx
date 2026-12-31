import React, { useCallback, useEffect, useRef, useState } from 'react'
import { CalendarPlus, Check, ChevronDown, ExternalLink, FileText, Loader2, Plus, RefreshCw, Scissors, Search, X } from 'lucide-react'
import { toast } from 'sonner'
import { api } from '@/lib/api'
import { cn } from '@/lib/utils'
import { agenda, arrange, clock, isoDay, joinable, lastTime, laterShow, latestCheck, openVideos, pct, searchView, tickerCounts, watchRows } from '@/lib/marketNews'
import { LivePanel, useLive } from '@/components/LiveBar'
import { CheatSheet, SheetPicker } from '@/components/CheatSheets'
import { hms, markedAt, marksFor } from '@/lib/liveShow'
import { TickerBadge } from '@/components/ui/TickerBadge'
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

export function MarketNews({ onOpenCard }) {
  const [data, setData] = useState(null)
  const [day, setDay] = useState('')
  const [live, setLive] = useState(null)
  const [mode, setMode] = useState('') // '' lets the day decide: everything for the first show, only what's new for a later one
  const [open, setOpen] = useState({})
  const [sort, setSort] = useState(() => localStorage.getItem('cc_news_sort') || 'time')
  const [ticker, setTicker] = useState('')
  const [time, setTime] = useState('')
  const [query, setQuery] = useState('')
  const [found, setFound] = useState(null) // the last search and what it found, on every day. Until then the list stays.
  const [making, setMaking] = useState(null)
  const [busy, setBusy] = useState('')
  const [asking, setAsking] = useState('')
  const [sheet, setSheet] = useState('') // the cheat sheet that is open instead of the list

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

  // Again with every refresh of the list, so a story that just came in is found too.
  const asked = query.trim()
  const searching = asked.length > 1
  useEffect(() => {
    if (!searching) { setFound(null); return }
    let gone = false
    const t = setTimeout(async () => {
      const d = await api('GET', `/api/news/search?q=${encodeURIComponent(asked)}`)
      if (!gone && d.found) setFound({ asked, stories: d.found })
    }, 150)
    return () => { gone = true; clearTimeout(t) }
  }, [asked, searching, data])

  // A story he opened from another day comes into view once that day is on screen.
  const goTo = useRef(null)
  useEffect(() => {
    const story = data?.day === goTo.current?.day && document.getElementById(`news-${goTo.current?.id}`)
    if (!story) return
    goTo.current = null
    story.scrollIntoView({ block: 'start' })
  }, [data])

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

  const whole = arrange(data, false)
  const canSplit = whole.added + whole.updated + whole.foundLater > 0
  const since = canSplit && (mode ? mode === 'since' : laterShow(data))
  const view = arrange(data, since, { sort, filter: { ticker, time } })
  const check = latestCheck(data)
  const checkClock = check ? clock(check.from, data.day) : ''
  const onlyLatest = time === 'new'
  const filtered = Boolean(ticker || time)
  const hits = searching && found ? searchView(data, found.stories, { sort, filter: { ticker, time } }) : null
  const plan = agenda(data)
  const last = [...data.batches].reverse().find((b) => b.finished)
  const worked = [...data.batches].reverse().find((b) => b.finished && !b.problem)
  const firstClock = view.first ? at(view.first.started) : ''
  const sinceLabel = firstClock.endsWith('AM') ? 'this morning' : firstClock
  const cutoff = onlyLatest ? checkClock : firstClock
  const before = view.first ? data.prices[view.first.id] : null
  const shownPrices = isToday && live ? live : Object.values(data.prices).sort((a, b) => b.at - a.at)[0]
  const empty = !data.stories.length
  const failed = !running && last?.failed?.length && !last.problem

  async function checkNow() {
    setBusy('check')
    const d = await api('POST', '/api/news/check', {})
    setBusy('')
    if (d.error) { toast.error(d.error); return }
    pickDay('')
    if (onlyLatest) setTime('new') // this check is what he wants to see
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

  async function explain(s) {
    setAsking(s.id)
    const d = await api('POST', `/api/news/${data.day}/stories/${s.id}/explain`, {})
    setAsking('')
    if (d.error) toast.error(d.error)
    else setData(d)
  }

  function pickSort(v) {
    localStorage.setItem('cc_news_sort', v)
    setSort(v)
  }

  function pickDay(v) {
    goTo.current = null
    setDay(v)
    setMode('')
    setOpen({})
    setTicker('')
    setTime('')
    setQuery('')
  }

  // The search stays, so he can go on to the next one it found.
  function openOn(x) {
    setDay(x.day)
    setMode('')
    setOpen({ [x.id]: true })
    goTo.current = x
  }

  const isOpen = (s, i, top) => open[s.id] ?? (top && i === 0)
  const row = (s, i, top) => (
    <Story key={s.id} story={s} ticker={ticker} day={data.day} first={view.first} big={top} open={isOpen(s, i, top)}
      explaining={asking === s.id || data.explaining?.includes(s.id)} onExplain={() => explain(s)}
      onToggle={() => setOpen((o) => ({ ...o, [s.id]: !isOpen(s, i, top) }))} onMake={() => setMaking(s)} onOpenCard={onOpenCard} />
  )

  return (
    <div className="bg-[var(--surface)]">
      <header className="flex flex-wrap items-center justify-between gap-x-4 gap-y-3 border-b border-[var(--border)] px-6 py-4">
        <div className="min-w-0 flex-1 basis-[320px]">
          <h1 className="text-[24px] font-semibold tracking-[-0.025em] text-[var(--ink)]">{longDay(data.day)}</h1>
          <p className="mt-0.5 text-[13px] text-[var(--ink-secondary)]">
            {worked ? `Updated ${at(worked.finished)}` : isToday ? 'Not checked yet' : 'No news saved'}
            {canSplit && ` · ${[whole.added && `${whole.added} new`, whole.updated && `${whole.updated} updated`].filter(Boolean).join(', ') || 'Nothing new'} since ${firstClock}`}
            {data.note && ` · ${data.note}`}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {canSplit && (
            <SegmentedControl value={since ? 'since' : 'all'} onChange={setMode}
              options={[{ value: 'since', label: `Since ${sinceLabel}` }, { value: 'all', label: 'Whole day' }]} />
          )}
          {data.days.length > 1 && (
            <Select value={data.day} onChange={(e) => pickDay(e.target.value)} className="h-8 text-[13px]" aria-label="Day">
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
        <Tape market={shownPrices.market} />
      )}

      {data.run && <Progress run={data.run} />}
      {!running && last?.problem && (
        <Notice>
          {last.problem} {empty ? '' : 'Everything found so far is still here. '}{data.settings.auto && last.id in SHOWS ? 'It tries again by itself.' : 'Try Check now again in a bit.'}
        </Notice>
      )}
      {failed ? <Notice>Couldn&apos;t finish looking at: {last.failed.map((k) => TOPIC[k] || k).join(', ')}. {last.id in SHOWS ? 'It tries again by itself.' : 'Check now looks again.'}</Notice> : null}

      <div className="grid grid-cols-1 lg:grid-cols-[minmax(0,1fr)_270px] xl:grid-cols-[minmax(0,1fr)_320px]">
        {sheet && <CheatSheet key={sheet} id={sheet} onClose={() => setSheet('')} />}
        <div className={cn('min-w-0 px-6 py-5', sheet && 'hidden')}>
          {empty && !running && !hits && (
            <div className="py-16 text-center">
              <p className="text-[14px] font-medium text-[var(--ink)]">No news yet for this day</p>
              {isToday && <p className="mt-1 text-[13px] text-[var(--ink-secondary)]">Click Check now. The first stories show up in about two minutes, the whole list in about four.</p>}
            </div>
          )}
          {(!empty || data.days.length > 1) && (
            <div className="mb-4 flex flex-wrap items-center gap-2">
              <div className="relative w-full sm:w-[230px]">
                <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-[var(--ink-muted)]" />
                <Input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Search the news" aria-label="Search the news" className="h-8 pl-8 pr-8" />
                {query && (
                  <button type="button" aria-label="Clear the search" onClick={() => setQuery('')} className="absolute right-1.5 top-1/2 -translate-y-1/2 cursor-pointer rounded p-1 text-[var(--ink-muted)] hover:text-[var(--ink)]"><X className="h-3.5 w-3.5" /></button>
                )}
              </div>
              {!empty && <>
              <Select value={sort} onChange={(e) => pickSort(e.target.value)} title="Sort">
                <option value="time">Newest first</option>
                <option value="rank">Most important, by sector</option>
              </Select>
              <TickerFilter counts={tickerCounts(data.stories)} value={ticker} onChange={setTicker} />
              <Select value={time} onChange={(e) => setTime(e.target.value)} title="Filter by time">
                <option value="">Any time</option>
                {check && <option value="new">New since {checkClock}</option>}
                {isToday && <option value="1">Last hour</option>}
                {isToday && <option value="3">Last 3 hours</option>}
                {isToday && <option value="12">Last 12 hours</option>}
                <option value="day">{isToday ? 'Today only' : 'That day only'}</option>
              </Select>
              {filtered && !hits && (
                <>
                  <span className="text-[13px] text-[var(--ink-secondary)]">
                    {view.shown} of {data.stories.length} stories{view.untimed > 0 && `, ${view.untimed} without a time left out`}
                  </span>
                  <Button variant="ghost" size="xs" onClick={() => { setTicker(''); setTime('') }}><X className="h-3 w-3" />Clear</Button>
                </>
              )}
              </>}
            </div>
          )}
          {hits ? <Found hits={hits} asked={found.asked} filtered={filtered} today={data.today} row={(s) => row(s, 1, false)} onOpen={openOn} /> : <>
          {filtered && view.shown === 0 && <p className="py-10 text-center text-[13px] text-[var(--ink-secondary)]">{onlyLatest ? `Nothing new${ticker ? ` about ${ticker}` : ''} since ${checkClock}.` : 'No stories match.'} Clear the filters to see the whole list.</p>}
          {view.top.length > 0 && (
            <Group name={onlyLatest ? `New since ${checkClock}` : since ? 'New for the show' : 'Top stories for the show'}>{view.top.map((s, i) => row(s, i, true))}</Group>
          )}
          {view.more.length > 0 && <Group name="More news" later={view.top.length > 0}>{view.more.map((s, i) => row(s, i, false))}</Group>}
          {view.sectors.length > 0 && view.top.length > 0 && <h2 className="mt-10 text-[20px] font-semibold tracking-[-0.02em] text-[var(--ink)]">More news</h2>}
          {view.sectors.map((x) => <Group key={x.key} name={x.name} small>{x.stories.map((s, i) => row(s, i, false))}</Group>)}
          {view.late.length > 0 && (
            <Group name="New to you, but older" says={`From before ${cutoff}, but not on your list until now.`} later={view.top.length + view.more.length + view.sectors.length > 0}>
              {view.late.map((s, i) => row(s, i, false))}
            </Group>
          )}
          {view.again.length > 0 && <Fold name={`On an earlier day's list, nothing new (${view.again.length})`}>{view.again.map((s, i) => row(s, i, false))}</Fold>}
          {view.older.length > 0 && <Fold name={`From ${firstClock.endsWith('AM') ? 'this morning' : 'earlier'}, nothing new (${view.older.length})`}>{view.older.map((s, i) => row(s, i, false))}</Fold>}
          </>}
        </div>

        <aside className="space-y-7 border-t border-[var(--border)] px-6 py-5 lg:border-l lg:border-t-0">
          <LivePanel />
          <SheetPicker open={sheet} onOpen={setSheet} />
          {data.batches.length > 0 && <Today items={plan.today} name={isToday ? 'Coming up today' : 'On the calendar that day'} />}
          {shownPrices?.stocks?.length > 0 && <Watchlist rows={watchRows(shownPrices, before, since)} since={since} from={firstClock} />}
          {plan.later.length > 0 && (
            <section>
              <h2 className="border-b border-[var(--border)] pb-2 text-[14px] font-semibold text-[var(--ink)]">Later dates</h2>
              {plan.later.map((c) => (
                <div key={c.date + c.what} className="grid grid-cols-[84px_1fr] gap-3 border-b border-[var(--border)] py-2 text-[13px] last:border-0">
                  <span className="text-[var(--ink-muted)]">{shortDay(c.date)}{c.time && <span className="block text-[12px]">{hour(c.time)}</span>}</span>
                  <span className="text-[var(--ink-secondary)]">{c.tickers.length > 0 && <span className="mr-1 inline-flex flex-wrap gap-1 align-middle">{c.tickers.slice(0, 3).map((t) => <TickerBadge key={t} ticker={t} />)}</span>}{c.what}</span>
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
          onMade={(d) => { setMaking(null); setData(d) }} />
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

/** Stories he doesn't need for the show, closed until he asks. */
function Fold({ name, children }) {
  const [open, setOpen] = useState(false)
  return (
    <section className="mt-8">
      <button type="button" aria-expanded={open} onClick={() => setOpen(!open)}
        className="flex w-full cursor-pointer items-center gap-2 border-t border-[var(--border)] py-3 text-left text-[13px] text-[var(--ink-secondary)] hover:text-[var(--ink)]">
        <ChevronDown className={cn('h-3.5 w-3.5 transition-transform', !open && '-rotate-90')} />
        {name}
      </button>
      {open && <div className="divide-y divide-[var(--border)]">{children}</div>}
    </section>
  )
}

function Group({ name, says, small, later, children }) {
  return (
    <section className={small ? 'mt-6' : later ? 'mt-10' : ''}>
      <div className="border-b border-[var(--border)] pb-2.5">
        <h2 className={small ? 'text-[14px] font-medium text-[var(--ink-secondary)]' : 'text-[20px] font-semibold tracking-[-0.02em] text-[var(--ink)]'}>{name}</h2>
        {says && <p className="mt-0.5 text-[13px] text-[var(--ink-secondary)]">{says}</p>}
      </div>
      <div className="divide-y divide-[var(--border)]">{children}</div>
    </section>
  )
}

function Found({ hits, asked, filtered, today, row, onOpen }) {
  const { main, also, days } = hits
  if (!main.length && !also.length && !days.length) {
    return <p className="py-10 text-center text-[13px] text-[var(--ink-secondary)]">Nothing about &ldquo;{asked}&rdquo; in your saved news{filtered && ' with these filters'}.</p>
  }
  return (
    <div>
      {!main.length && !also.length && <p className="pb-6 text-[13px] text-[var(--ink-secondary)]">Nothing on this day{filtered && ' with these filters'}.</p>}
      {main.length > 0 && <Group name={`${main.length} ${main.length === 1 ? 'story' : 'stories'} about it`}>{main.map(row)}</Group>}
      {also.length > 0 && <Group name={`Mentioned in ${also.length}${main.length ? ' more' : ''}`} later={main.length > 0}>{also.map(row)}</Group>}
      {days.length > 0 && (
        <Group name={`On other days (${days.length})`} later={main.length + also.length > 0}>
          {days.map((x) => (
            <button key={x.day + x.id} type="button" onClick={() => onOpen(x)} className="-mx-3 grid w-[calc(100%+24px)] cursor-pointer grid-cols-[84px_1fr] gap-3 px-3 py-3 text-left hover:bg-[var(--surface-hover)]">
              <span className="pt-0.5 text-[13px] text-[var(--ink-muted)]">{x.day === today ? 'Today' : shortDay(x.day)}</span>
              <span className="min-w-0">
                <span className="block text-[14px] font-medium leading-snug text-[var(--ink)]">{x.headline}</span>
                {x.says && <span className="mt-1 block text-[13px] leading-snug text-[var(--ink-secondary)]">{x.says}</span>}
                {x.tickers.length > 0 && <span className="mt-1.5 flex flex-wrap gap-1">{x.tickers.slice(0, 4).map((t) => <TickerBadge key={t} ticker={t} />)}</span>}
              </span>
            </button>
          ))}
        </Group>
      )}
    </div>
  )
}

function TickerFilter({ counts, value, onChange }) {
  const [open, setOpen] = useState(false)
  const [find, setFind] = useState('')
  const box = useRef(null)
  useEffect(() => {
    if (!open) return
    const away = (e) => { if (!box.current?.contains(e.target)) setOpen(false) }
    window.addEventListener('pointerdown', away, true)
    return () => window.removeEventListener('pointerdown', away, true)
  }, [open])
  const hits = counts.filter(([t]) => t.startsWith(find.trim().toUpperCase()))
  const pick = (t) => { onChange(t); setOpen(false); setFind('') }
  return (
    <div ref={box} className="relative" onKeyDown={(e) => e.key === 'Escape' && setOpen(false)}>
      <button type="button" aria-haspopup="listbox" aria-expanded={open} onClick={() => setOpen(!open)}
        className="inline-flex h-8 cursor-pointer items-center gap-2 rounded-[7px] border border-[var(--border-strong)] bg-[var(--surface)] pl-3 pr-2.5 text-[13px] text-[var(--ink)] hover:bg-[var(--surface-hover)]">
        {value ? <TickerBadge key={value} ticker={value} /> : 'All tickers'}
        <ChevronDown className={cn('h-3.5 w-3.5 text-[var(--ink-muted)] transition-transform', open && 'rotate-180')} />
      </button>
      {open && (
        <div className="absolute left-0 top-9 z-30 w-[220px] rounded-[10px] border border-[var(--border-strong)] bg-[var(--surface)] p-1.5" style={{ boxShadow: 'var(--shadow-popover)' }}>
          <Input autoFocus value={find} onChange={(e) => setFind(e.target.value)} placeholder="Type a ticker" aria-label="Type a ticker"
            onKeyDown={(e) => { if (e.key === 'Enter' && hits.length) pick(hits[0][0]) }} />
          <div role="listbox" className="mt-1.5 max-h-[260px] overflow-y-auto">
            {!find && <Pick on={!value} onClick={() => pick('')}>All tickers</Pick>}
            {hits.map(([t, n]) => <Pick key={t} on={t === value} n={n} onClick={() => pick(t)}><TickerBadge ticker={t} /></Pick>)}
            {!hits.length && <p className="px-2.5 py-2 text-[13px] text-[var(--ink-muted)]">Not in the news on this day</p>}
          </div>
        </div>
      )}
    </div>
  )
}

function Pick({ on, n, onClick, children }) {
  return (
    <button type="button" role="option" aria-selected={on} onClick={onClick}
      className={cn('flex w-full cursor-pointer items-center justify-between rounded-[7px] px-2.5 py-1.5 text-left text-[13px] text-[var(--ink)] hover:bg-[var(--surface-hover)]', on && 'bg-[var(--surface-active)]')}>
      {children}<span className="text-[12px] tabular-nums text-[var(--ink-muted)]">{n}</span>
    </button>
  )
}

function Links({ links }) {
  return links.map((x) => (
    <a key={x.url} href={x.url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-[var(--info)] hover:underline">
      {x.source}<ExternalLink className="h-3 w-3" />
    </a>
  ))
}

const PARTS = [['background', 'Background'], ['analysis', 'Why it matters, in depth'], ['good', 'The good case'], ['bad', 'The bad case'], ['watch', 'What to watch']]

function Story({ story: s, day, first, ticker, big, open, explaining, onExplain, onToggle, onMake, onOpenCard }) {
  const [deep, setDeep] = useState(false)
  const live = useLive()
  const marked = live.show ? markedAt(live.entries, s.headline) : null
  const news = s.updates.filter((u) => u.batch !== first?.id)
  const newest = news[news.length - 1]
  const more = PARTS.filter(([k]) => s.more?.[k])
  // The whole story opens and closes it, except its links and buttons, or when he is selecting text.
  const click = (e) => {
    if (e.target.closest('a, button:not([data-toggle])') || (window.getSelection()?.toString() && !e.target.closest('[data-toggle]'))) return
    onToggle()
  }
  return (
    <article id={`news-${s.id}`} onClick={click} className={cn('-mx-3 scroll-mt-4 cursor-pointer px-3 transition-colors', big ? 'py-5' : 'py-3.5', !open && 'hover:bg-[var(--surface-hover)]')}>
      <div className="flex items-start gap-3">
      <button type="button" data-toggle aria-expanded={open} className="flex min-w-0 flex-1 cursor-pointer items-start gap-4 text-left">
        <span className="min-w-0 flex-1">
          <span className={cn('block text-balance font-semibold text-[var(--ink)]', big ? 'text-[20px] leading-[1.3] tracking-[-0.015em]' : 'text-[16px] leading-[1.4]')}>{s.headline}</span>
          <span className="mt-1.5 flex flex-wrap items-center gap-x-2 gap-y-1 text-[13px] text-[var(--ink-secondary)]">
            <span title={TONE_SAYS[s.tone]} className="flex items-center"><StatusDot tone={TONE[s.tone]} /><span className="sr-only">{TONE_SAYS[s.tone]}</span></span>
            {[...s.tickers].sort((a, b) => (b === ticker) - (a === ticker)).slice(0, 4).map((t) => <TickerBadge key={t} ticker={t} />)}
            <span className="whitespace-nowrap tabular-nums">{clock(lastTime(s), day) || 'Time not shown'}</span>
            <span className="text-[var(--ink-muted)]">{(newest || s.links[0]).source}</span>
            {s.mark && <Tag tone={{ New: 'ok', Updated: 'info' }[s.mark]}>{s.mark}</Tag>}
            {s.again && <span title={s.again.headline}><Tag>Also on {dayName(s.again.day, { weekday: 'long' })}</Tag></span>}
            {s.project_id && <span className="inline-flex items-center gap-1 text-[var(--ok)]"><Check className="h-3.5 w-3.5" />On your calendar</span>}
          </span>
          {(s.says || newest) && !open && <span className="mt-1.5 block text-[14px] leading-normal text-[var(--ink)]">{s.says || newest.text}</span>}
        </span>
        <ChevronDown className={cn('mt-1.5 h-4 w-4 shrink-0 text-[var(--ink-muted)] transition-transform', !open && '-rotate-90')} />
      </button>
      {live.show && (marked === null ? (
        <Button variant="secondary" size="xs" className="w-[78px] shrink-0" onClick={() => live.mark(marksFor(true)[0], s.headline)} title="Save a potential clip with this headline"><Scissors className="h-3 w-3" />Clip</Button>
      ) : (
        <span className="inline-flex h-7 w-[78px] shrink-0 items-center justify-center gap-1 text-[13px] tabular-nums text-[var(--ok)]" title="You marked this story here"><Check className="h-3.5 w-3.5" />{hms(marked)}</span>
      ))}
      </div>

      {open && (
        <div className="mt-4 max-w-[720px] space-y-5 text-[16px] leading-[1.6] text-[var(--ink)]">
          {[...s.updates].reverse().map((u) => (
            <div key={u.id} className="border-l-2 border-[var(--info)] pl-4">
              <p>{u.text}</p>
              <p className="mt-0.5 text-[13px] text-[var(--ink-secondary)]">{clock(u.time, day) || 'Time not shown'} · {STATUS[u.status]} · <Links links={[u]} /></p>
            </div>
          ))}
          {s.updates.length > 0 && <p className="text-[13px] text-[var(--ink-secondary)]">Earlier{s.time && `, ${clock(s.time, day)}`}</p>}
          {s.what && <p>{s.what}</p>}
          {s.numbers.length > 0 && (
            <dl className="grid grid-cols-[repeat(auto-fit,minmax(150px,1fr))] gap-x-6 gap-y-3">
              {s.numbers.map((n) => (
                <div key={n.label} className="flex flex-col-reverse justify-end">
                  <dt className="text-[13px] leading-snug text-[var(--ink-secondary)]">{n.label}</dt>
                  <dd className="text-[18px] font-semibold leading-snug tabular-nums">{n.value}</dd>
                </div>
              ))}
            </dl>
          )}
          {s.table && <Table columns={s.table.columns} rows={s.table.rows} />}
          {s.why && <Part name="Why it matters">{s.why}</Part>}
          {s.unknown && <Part name="Not settled">{s.unknown}</Part>}
          {s.ask && <Part name="Ask on air">{s.ask}</Part>}
          {deep && more.length > 0 && (
            <div className="space-y-5 border-t border-[var(--border)] pt-5">
              {more.map(([k, name]) => <Part key={k} name={name}>{s.more[k]}</Part>)}
            </div>
          )}
          <div className="flex flex-wrap items-center gap-2">
            {more.length > 0 ? (
              <Button variant="secondary" size="sm" aria-expanded={deep} onClick={() => setDeep(!deep)}>
                <ChevronDown className={cn('h-3.5 w-3.5 transition-transform', deep && 'rotate-180')} />{deep ? 'Hide the breakdown' : 'Full breakdown'}
              </Button>
            ) : (
              <Button variant="secondary" size="sm" disabled={explaining} onClick={onExplain}>
                {explaining ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <ChevronDown className="h-3.5 w-3.5" />}{explaining ? 'Writing the breakdown, about a minute' : 'Write a full breakdown'}
              </Button>
            )}
            {s.project_id ? (
              <Button variant="ghost" size="sm" onClick={() => onOpenCard(s.project_id)}><Check className="h-3.5 w-3.5" />Open the card</Button>
            ) : (
              <Button variant="secondary" size="sm" onClick={onMake}><CalendarPlus className="h-3.5 w-3.5" />Make a video</Button>
            )}
            <span className="ml-1 flex flex-wrap items-center gap-x-3 text-[13px] text-[var(--ink-secondary)]">{STATUS[s.status]}<Links links={s.links} /></span>
          </div>
        </div>
      )}
    </article>
  )
}

function Part({ name, children }) {
  return (
    <div>
      <h3 className="text-[14px] font-semibold text-[var(--ink-secondary)]">{name}</h3>
      <p className="mt-0.5">{children}</p>
    </div>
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

/** Futures, rates and crypto as one line that keeps running. It stops while the mouse is on it. */
function Tape({ market }) {
  const half = (copy) => (
    <div key={copy} aria-hidden={copy > 0 || undefined} className="flex min-w-[100cqw] shrink-0 justify-around">
      {market.map((m) => (
        <span key={m.symbol} className="whitespace-nowrap px-5 text-[var(--ink-secondary)]">
          {m.name} <span className="font-medium tabular-nums text-[var(--ink)]">{m.price}</span> <Move v={m.pct} plain={m.symbol === 'US10Y'} />
        </span>
      ))}
    </div>
  )
  return (
    <div className="overflow-hidden border-b border-[var(--border)] py-3 text-[14px] [container-type:inline-size]">
      <div className="tape flex w-max" style={{ '--tape-time': `${market.length * 6}s` }}>{[0, 1].map(half)}</div>
    </div>
  )
}

/** Today's reminders by the clock: reports with their numbers, and everything else worth a mention. */
function Today({ items, name }) {
  return (
    <section>
      <h2 className="border-b border-[var(--border)] pb-2 text-[14px] font-semibold text-[var(--ink)]">{name}</h2>
      {items.length === 0 && <p className="pt-2 text-[13px] text-[var(--ink-secondary)]">Nothing big on the calendar.</p>}
      {items.map((x) => (
        <div key={x.time + x.what} className="grid grid-cols-[68px_1fr] gap-3 border-b border-[var(--border)] py-2.5 text-[13px] last:border-0">
          <span className={cn('whitespace-nowrap tabular-nums', x.past ? 'text-[var(--ink-muted)]' : 'font-medium text-[var(--ink)]')}>{x.time ? hour(x.time) : 'Any time'}</span>
          <div className="min-w-0">
            <p className={cn('leading-snug', x.past && !x.out ? 'text-[var(--ink-muted)]' : 'text-[var(--ink)]')}>
              {x.tickers.length > 0 && <span className="mr-1 inline-flex flex-wrap gap-1 align-middle">{x.tickers.slice(0, 3).map((t) => <TickerBadge key={t} ticker={t} />)}</span>}
              {x.what}
            </p>
            {x.rows.map((row) => (
              <p key={row.label} className="mt-1 leading-snug text-[var(--ink-secondary)]">
                {row.label}: {row.actual && <b className="font-semibold text-[var(--ink)]">{row.actual}</b>}{row.actual && row.expected && ', '}{row.expected && `expected ${row.expected}`}
              </p>
            ))}
            {x.report && x.past && !x.out && <p className="mt-1 text-[12px] text-[var(--ink-muted)]">The result comes with the next check.</p>}
          </div>
        </div>
      ))}
    </section>
  )
}

function Watchlist({ rows, since, from }) {
  const early = rows.some((r) => r.premarket)
  return (
    <section>
      <div className="flex items-baseline justify-between gap-3 border-b border-[var(--border)] pb-2">
        <h2 className="text-[14px] font-semibold text-[var(--ink)]">Watchlist</h2>
        <span className="text-[12px] text-[var(--ink-muted)]">{since ? `Biggest moves since ${from}` : early ? 'Premarket' : 'Last price'}</span>
      </div>
      <table className={cn('w-full tabular-nums', since ? 'text-[12px]' : 'text-[13px]')}>
        <tbody>
          {rows.map((r) => (
            <tr key={r.symbol} className="border-b border-[var(--border)] last:border-0">
              <td className="py-1.5"><TickerBadge ticker={r.symbol} /></td>
              <td className="py-1.5 text-right text-[var(--ink-secondary)]">${r.price.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}</td>
              {since && <td className="py-1.5 pl-2 text-right" title={`Since ${from}`}><Move v={r.since} /></td>}
              <td className={cn('py-1.5 text-right', since ? 'pl-2' : 'pl-3')} title="Today"><Move v={r.pct} plain={since} /></td>
            </tr>
          ))}
        </tbody>
      </table>
      {since && <p className="pt-1.5 text-[12px] text-[var(--ink-muted)]">First since {from}, then today.</p>}
    </section>
  )
}

export function MakeVideo({ story, day, today, onClose, onMade }) {
  const [title, setTitle] = useState(story.headline)
  const [ticker, setTicker] = useState(story.tickers[0] || '')
  const [date, setDate] = useState(today)
  const [saving, setSaving] = useState(false)
  const [stories, setStories] = useState([]) // the day's list, to add more stories from
  const [videos, setVideos] = useState([]) // cards this can go into instead
  const [where, setWhere] = useState('new')
  const [into, setInto] = useState('')
  const [also, setAlso] = useState([])
  const [adding, setAdding] = useState(false)
  const [query, setQuery] = useState('')

  useEffect(() => {
    let gone = false
    api('GET', `/api/news?day=${day}`).then((d) => { if (!gone && d.stories) setStories(d.stories) })
    api('GET', '/api/producer/projects').then((d) => { if (!gone && d.projects) setVideos(openVideos(d.projects)) })
    return () => { gone = true }
  }, [day])

  const ready = where === 'new' ? title.trim() && date : into
  async function save() {
    if (!ready || saving) return
    setSaving(true)
    const d = await api('POST', `/api/news/${day}/stories/${story.id}/card`,
      { also: also.map((s) => s.id), ...(where === 'new' ? { title: title.trim(), ticker: ticker.trim(), target_date: date } : { into }) })
    setSaving(false)
    if (d.error) { toast.error(d.error); return }
    toast.success(where === 'new' ? `On your calendar for ${shortDay(date)}` : `Added to ${d.project.title}`)
    onMade(d)
  }
  function add(s) {
    setAlso((a) => [...a, s])
    setAdding(false)
    setQuery('')
  }
  const found = joinable(stories, [story.id, ...also.map((s) => s.id)], query)

  return (
    <Modal open onOpenChange={(o) => !o && onClose()} title="Make a video" description="Each story, its numbers and its links go in the description." maxWidth="max-w-[560px]">
      <form className="max-h-[74vh] space-y-4 overflow-y-auto px-0.5 pb-0.5" onSubmit={(e) => { e.preventDefault(); save() }}>
        {videos.length > 0 && (
          <SegmentedControl value={where} onChange={setWhere} options={[{ value: 'new', label: 'New video' }, { value: 'old', label: 'Add to a video you have' }]} />
        )}
        {where === 'old' && (
          <>
            <div className="flex items-center gap-2 text-[14px] text-[var(--ink)]">
              {story.tickers[0] && <TickerBadge ticker={story.tickers[0]} />}<span className="min-w-0 truncate">{story.headline}</span>
            </div>
            <div role="radiogroup" aria-label="Your videos" className="max-h-[230px] divide-y divide-[var(--border)] overflow-y-auto rounded-[8px] border border-[var(--border)]">
              {videos.map((v) => (
                <button key={v.id} type="button" role="radio" aria-checked={into === v.id} onClick={() => setInto(v.id)}
                  className={cn('flex w-full cursor-pointer items-center gap-2.5 px-3 py-2 text-left text-[13px]', into === v.id ? 'bg-[var(--surface-active)]' : 'hover:bg-[var(--surface-hover)]')}>
                  <Check className={cn('h-3.5 w-3.5 shrink-0', into === v.id ? 'text-[var(--ok)]' : 'opacity-0')} />
                  <TickerBadge ticker={v.ticker} />
                  <span className="min-w-0 flex-1 truncate text-[var(--ink)]">{v.title}</span>
                  <span className="shrink-0 text-[12px] text-[var(--ink-muted)]">{v.target_date ? shortDay(v.target_date.slice(0, 10)) : 'No day'}</span>
                </button>
              ))}
            </div>
          </>
        )}
        {where === 'new' && (
          <div className="grid grid-cols-[1fr_96px] gap-3">
            <label className="text-[13px] text-[var(--ink-secondary)]">Title
              <Input value={title} onChange={(e) => setTitle(e.target.value)} autoFocus className="mt-1" />
            </label>
            <label className="text-[13px] text-[var(--ink-secondary)]">Ticker
              <Input value={ticker} onChange={(e) => setTicker(e.target.value.toUpperCase())} maxLength={12} className="mt-1" />
            </label>
          </div>
        )}

        <div>
          <p className="text-[13px] text-[var(--ink-secondary)]">Also in this video</p>
          {also.map((s) => (
            <div key={s.id} className="mt-1.5 flex items-center gap-2 rounded-[8px] border border-[var(--border)] px-2.5 py-1.5 text-[13px] text-[var(--ink)]">
              {s.tickers[0] && <TickerBadge ticker={s.tickers[0]} />}
              <span className="min-w-0 flex-1 truncate" title={s.headline}>{s.headline}</span>
              <Button variant="ghost" size="icon-xs" aria-label={`Take out ${s.headline}`} onClick={() => setAlso((a) => a.filter((x) => x.id !== s.id))}><X className="h-3.5 w-3.5" /></Button>
            </div>
          ))}
          {!adding && <Button size="sm" className="mt-1.5" onClick={() => setAdding(true)}><Plus className="h-3.5 w-3.5" />Add another story</Button>}
          {adding && (
            <div className="mt-1.5 rounded-[8px] border border-[var(--border)]">
              <input value={query} onChange={(e) => setQuery(e.target.value)} autoFocus aria-label="Find a story" placeholder="Find a story by ticker or word"
                onKeyDown={(e) => {
                  if (e.key === 'Enter') { e.preventDefault(); if (query && found[0]) add(found[0]) }
                  if (e.key === 'Escape') { e.stopPropagation(); setAdding(false); setQuery('') }
                }}
                className="w-full border-b border-[var(--border)] bg-transparent px-3 py-2 text-[13px] text-[var(--ink)] outline-none placeholder:text-[var(--ink-muted)]" />
              <div className="max-h-[190px] overflow-y-auto py-1">
                {found.map((s) => (
                  <button key={s.id} type="button" onClick={() => add(s)} className="flex w-full cursor-pointer items-center gap-2 px-3 py-1.5 text-left text-[13px] text-[var(--ink)] hover:bg-[var(--surface-hover)]">
                    {s.tickers[0] && <TickerBadge ticker={s.tickers[0]} />}<span className="min-w-0 truncate">{s.headline}</span>
                  </button>
                ))}
                {found.length === 0 && <p className="px-3 py-2 text-[13px] text-[var(--ink-muted)]">No story with that on this day's list.</p>}
              </div>
            </div>
          )}
        </div>

        {where === 'new' && <fieldset>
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
        </fieldset>}
        <div className="flex justify-end gap-2">
          <Button variant="ghost" size="sm" onClick={onClose}>Cancel</Button>
          <Button variant="primary" size="sm" type="submit" disabled={saving || !ready}>
            {saving ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <CalendarPlus className="h-3.5 w-3.5" />}{where === 'new' ? 'Add to calendar' : 'Add to this video'}
          </Button>
        </div>
      </form>
    </Modal>
  )
}

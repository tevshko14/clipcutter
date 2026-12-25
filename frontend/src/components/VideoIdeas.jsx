import React, { useCallback, useEffect, useState } from 'react'
import { CalendarPlus, Check, ChevronDown, Loader2, RefreshCw, X } from 'lucide-react'
import { toast } from 'sonner'
import { api } from '@/lib/api'
import { cn } from '@/lib/utils'
import { Way } from '@/components/NextMoves'
import { between } from '@/lib/nextMoves'
import { MakeVideo } from '@/components/MarketNews'
import { TickerBadge } from '@/components/ui/TickerBadge'
import { Button, Tag } from '@/components/ui/primitives'

const LEVEL = { well: ['Runs well for you', 'ok'], usual: ['About your usual', 'info'], low: ['Runs low for you', 'warn'], early: ['Too early to say', 'neutral'], new: ['Little history', 'neutral'] }
const k = (n) => (n >= 1000 ? `${(n / 1000).toFixed(n >= 100000 ? 0 : 1).replace('.0', '')}k` : String(n))
const day = (iso) => { const [y, m, d] = iso.split('-').map(Number); return new Date(y, m - 1, d).toLocaleDateString('en-US', { month: 'short', day: 'numeric' }) }
const ago = (n) => (n === 0 ? 'today' : n === 1 ? 'yesterday' : `${n} days ago`)

/** What to make next: today's news next to how each stock has done on the channel. */
export function VideoIdeas({ onUpdateNumbers, onOpenNewVideo, onOpenCard, onCardsChanged }) {
  const [data, setData] = useState(null)
  const [error, setError] = useState('')
  const [open, setOpen] = useState('')
  const [making, setMaking] = useState(null)
  const [showCleared, setShowCleared] = useState(false)

  const load = useCallback(async () => {
    const d = await api('GET', '/api/ideas')
    if (d.error) setError(d.error)
    else { setData(d); setError('') }
  }, [])
  useEffect(() => {
    void load()
    window.addEventListener('focus', load)
    return () => window.removeEventListener('focus', load)
  }, [load])

  /** Take an idea away or put it back. `item` is {day, story} or {day, ticker}. */
  async function clear(item, name, gone = true) {
    const d = await api('POST', '/api/ideas/clear', { ...item, gone })
    if (d.error) { toast.error(d.error); return }
    setData(d)
    if (gone) toast('Cleared from Ideas', { description: name, action: { label: 'Undo', onClick: () => clear(item, name, false) } })
  }

  if (!data) {
    return error
      ? <div className="py-20 text-center text-[14px] text-[var(--ink-secondary)]">{error} <Button size="xs" className="ml-2" onClick={load}>Try again</Button></div>
      : <div className="flex justify-center py-20"><Loader2 className="h-5 w-5 animate-spin text-[var(--ink-muted)]" /></div>
  }
  const most = Math.max(data.usual, ...data.stocks.map((s) => s.typical), 1)
  return (
    <div className="min-h-full bg-[var(--surface)]">
      <header className="flex flex-wrap items-center justify-between gap-3 border-b border-[var(--border)] px-6 py-4">
        <div>
          <h1 className="text-[24px] font-semibold tracking-[-0.025em] text-[var(--ink)]">What to make next</h1>
          <p className="mt-0.5 text-[13px] text-[var(--ink-secondary)]">
            {data.day === data.today ? "Today's" : `${day(data.day)}'s`} news, next to how each stock does on your channel. Your usual video since {day(data.since)} gets {k(data.usual)} watch hours.
          </p>
        </div>
        <div className="flex items-center gap-3 text-[13px] text-[var(--ink-secondary)]">
          <span>{data.through ? `Numbers through ${day(data.through)}` : 'No channel numbers yet'}{data.waiting > 0 && `, ${data.waiting} newer videos not counted`}</span>
          <Button size="sm" onClick={onUpdateNumbers} title="Add a new YouTube Studio export"><RefreshCw className="h-3.5 w-3.5" />Update numbers</Button>
        </div>
      </header>

      <div className="grid grid-cols-1 lg:grid-cols-[minmax(0,1fr)_400px]">
        <div className="min-w-0 px-6 py-5">
          <h2 className="border-b border-[var(--border)] pb-3 text-[18px] font-semibold tracking-[-0.02em] text-[var(--ink)]">In the news today</h2>
          {data.picks.length === 0 && <p className="py-10 text-center text-[14px] text-[var(--ink-secondary)]">Nothing yet. Ideas show up here once Market Desk has checked the news.</p>}
          {data.picks.map((p) => {
            const s = data.stories[p.story]
            const on = open === s.id
            return (
              <article key={s.id} className="border-b border-[var(--border)] py-4 last:border-0">
                <div className="flex items-start gap-4">
                  <button type="button" aria-expanded={on} onClick={() => setOpen(on ? '' : s.id)} className="min-w-0 flex-1 cursor-pointer text-left">
                    <span className="flex items-start gap-2 text-[17px] font-semibold leading-snug tracking-[-0.015em] text-[var(--ink)]">
                      {s.headline}<ChevronDown className={cn('mt-1 h-4 w-4 shrink-0 text-[var(--ink-muted)] transition-transform', on && 'rotate-180')} />
                    </span>
                    <Record r={p.record} />
                  </button>
                  {s.project_id
                    ? <Button size="sm" variant="ghost" className="shrink-0" onClick={() => onOpenCard(s.project_id)}><Check className="h-3.5 w-3.5" />On your calendar</Button>
                    : <Button size="sm" className="shrink-0" onClick={() => setMaking(s)}><CalendarPlus className="h-3.5 w-3.5" />Make a video</Button>}
                  <ClearButton name={s.headline} onClick={() => clear({ day: data.day, story: s.id }, s.headline)} />
                </div>
                {on && (
                  <div className="mt-3 max-w-[70ch] space-y-3 text-[15px] leading-relaxed text-[var(--ink)]">
                    <p>{s.what}</p>
                    <Line name="Why it matters">{s.why}</Line>
                    <Line name="An angle to start from">{s.ask}</Line>
                    {p.record.best && <Line name={`Your best on ${p.record.ticker}`}>{p.record.best.title} <span className="text-[var(--ink-secondary)]">({k(p.record.best.views)} views)</span></Line>}
                    {p.record.last_title && <Line name="Your last one">{p.record.last_title}</Line>}
                  </div>
                )}
              </article>
            )
          })}

          {data.quiet.length > 0 && (
            <>
              <h2 className="mt-8 border-b border-[var(--border)] pb-3 text-[18px] font-semibold tracking-[-0.02em] text-[var(--ink)]">Good for you, but quiet lately</h2>
              {data.quiet.map(({ record: r, story }) => (
                <div key={r.ticker} className="flex items-center gap-4 border-b border-[var(--border)] py-3.5 last:border-0">
                  <div className="min-w-0 flex-1">
                    <Record r={r} top />
                    <p className="mt-1 truncate text-[13px] text-[var(--ink-secondary)]">{story ? `In the news: ${data.stories[story].headline}` : `Your best: ${r.best.title} (${k(r.best.views)})`}</p>
                  </div>
                  <Button size="sm" className="shrink-0" onClick={() => onOpenNewVideo('card', { ticker: r.ticker })}><CalendarPlus className="h-3.5 w-3.5" />Make a video</Button>
                  <ClearButton name={r.ticker} onClick={() => clear({ day: data.day, ticker: r.ticker }, r.ticker)} />
                </div>
              ))}
            </>
          )}

          {data.cleared.length > 0 && (
            <div className="mt-6 text-[13px] text-[var(--ink-secondary)]">
              <button type="button" aria-expanded={showCleared} onClick={() => setShowCleared(!showCleared)} className="flex cursor-pointer items-center gap-1 py-1 hover:text-[var(--ink)]">
                {data.cleared.length} cleared this week<ChevronDown className={cn('h-3.5 w-3.5 transition-transform', showCleared && 'rotate-180')} />
              </button>
              {showCleared && data.cleared.map((c) => (
                <div key={c.day + (c.story || c.ticker)} className="flex items-center gap-4 border-b border-[var(--border)] py-2 last:border-0">
                  <span className="min-w-0 flex-1 truncate" title={c.name}>{c.name}</span>
                  <Button size="xs" variant="ghost" className="shrink-0" onClick={() => clear({ day: c.day, story: c.story, ticker: c.ticker }, c.name, false)}>Put back</Button>
                </div>
              ))}
            </div>
          )}
        </div>

        <aside className="space-y-8 border-t border-[var(--border)] px-6 py-5 lg:border-l lg:border-t-0">
          <section>
            <div className="flex items-baseline justify-between border-b border-[var(--border)] pb-2">
              <h2 className="text-[14px] font-semibold text-[var(--ink)]">Typical watch hours by stock</h2>
              <span className="text-[12px] text-[var(--ink-muted)]" title="Your new starting line, from when YouTube changed how it counts views">Since {day(data.since)}</span>
            </div>
            <div className="relative pt-2">
              {data.stocks.map((s) => (
                <div key={s.ticker} title={`${s.videos} videos. Click rate ${s.ctr ?? 'unknown'}%, ${s.subs} new subscribers per 1,000 views. Last one ${s.days === null ? 'unknown' : ago(s.days)}.`}
                  className="grid grid-cols-[84px_1fr_44px_62px] items-center gap-2 py-1 text-[13px] tabular-nums">
                  <span><TickerBadge ticker={s.ticker} /></span>
                  <span className="relative h-2 rounded-full bg-[var(--surface-active)]">
                    <span className={cn('absolute inset-y-0 left-0 rounded-full', s.typical >= data.usual ? 'bg-[var(--ok)]' : 'bg-[var(--ink-muted)]')} style={{ width: `${(s.typical / most) * 100}%` }} />
                    <span className="absolute -inset-y-1 w-px bg-[var(--ink)]" style={{ left: `${(data.usual / most) * 100}%` }} />
                  </span>
                  <span className="text-right font-medium text-[var(--ink)]">{k(s.typical)}</span>
                  <span className="text-right text-[12px] text-[var(--ink-muted)]">{s.videos} videos</span>
                </div>
              ))}
            </div>
            <p className="mt-2 text-[12px] text-[var(--ink-muted)]">The line marks your usual video, {k(data.usual)} watch hours.</p>
          </section>
          <section>
            <h2 className="border-b border-[var(--border)] pb-2 text-[14px] font-semibold text-[var(--ink)]">Latest videos with numbers</h2>
            {data.recent.slice(0, 8).map((v) => (
              <div key={v.id} className="grid grid-cols-[1fr_auto] gap-3 border-b border-[var(--border)] py-2 text-[13px] last:border-0">
                <div className="min-w-0">
                  <p className="truncate text-[var(--ink)]" title={v.title}>{v.title}</p>
                  <p className="text-[12px] text-[var(--ink-muted)]">{day(v.date)}{v.ctr !== null && `, ${v.ctr.toFixed(1)}% click rate`}</p>
                </div>
                <div className="text-right tabular-nums">
                  <p className="font-medium text-[var(--ink)]">{k(v.watch)} hours</p>
                  {v.early
                    ? <p className="text-[12px] text-[var(--ink-muted)]" title="Less than a week old when these numbers were read, so it isn't compared yet">early</p>
                    : <p className={cn('text-[12px]', v.ratio >= 1 ? 'text-[var(--ok)]' : 'text-[var(--ink-muted)]')}>{v.ratio >= 1 ? '+' : ''}{Math.round((v.ratio - 1) * 100)}%</p>}
                </div>
              </div>
            ))}
          </section>
        </aside>
      </div>

      {making && <MakeVideo story={making} day={data.day} today={data.today} onClose={() => setMaking(null)} onMade={() => { setMaking(null); void load(); onCardsChanged?.() }} />}
    </div>
  )
}

const ClearButton = ({ name, onClick }) => (
  <Button size="icon" variant="ghost" className="shrink-0" title="Clear from Ideas" aria-label={`Clear from Ideas: ${name}`} onClick={onClick}><X className="h-4 w-4" /></Button>
)

/** One line: the stock, how it does, and when it was last covered. */
function Record({ r, top = false }) {
  const [label, tone] = LEVEL[r.level]
  return (
    <span className={cn('flex flex-wrap items-center gap-x-2.5 gap-y-1 text-[13px] text-[var(--ink-secondary)]', !top && 'mt-2')}>
      <TickerBadge ticker={r.ticker} />
      <Tag tone={tone}>{label}</Tag>
      {['rising', 'cooling'].includes(r.way) && <Way way={r.way} />}
      {r.level !== 'new' && <span><b className="font-semibold text-[var(--ink)]">{r.ratio.toFixed(1)}x</b> your usual watch hours over {r.videos} videos{r.months > 6 && ' in a year'}</span>}
      {r.level === 'new' && <span>{r.videos ? `${r.videos} video${r.videos === 1 ? '' : 's'} with numbers` : 'No numbers yet'}</span>}
      <span>{r.days === null ? 'Never covered' : `Last one ${ago(r.days)}`}</span>
      {r.range && <span title="About two out of three videos land in this range, going by your last months">Likely {between(r.range)} watch hours</span>}
    </span>
  )
}

const Line = ({ name, children }) => (children ? <div><p className="text-[13px] font-semibold text-[var(--ink-secondary)]">{name}</p><p>{children}</p></div> : null)

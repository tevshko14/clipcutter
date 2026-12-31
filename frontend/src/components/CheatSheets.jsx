import React, { useCallback, useEffect, useRef, useState } from 'react'
import { ArrowLeft, Loader2, Plus, RefreshCw, Search, X } from 'lucide-react'
import { toast } from 'sonner'
import { api } from '@/lib/api'
import { cn } from '@/lib/utils'
import { barWidth, checkedAt, findSheets, priceText, startsAgain } from '@/lib/cheatSheets'
import { pct } from '@/lib/marketNews'
import { TickerBadge } from '@/components/ui/TickerBadge'
import { Button, Input, Tag, ToggleSwitch } from '@/components/ui/primitives'

const todayEastern = () => new Date().toLocaleDateString('en-CA', { timeZone: 'America/New_York' })
const shortDay = (iso) => {
  const [y, m, d] = iso.slice(0, 10).split('-').map(Number)
  return new Date(y, m - 1, d).toLocaleDateString('en-US', { month: 'short', day: 'numeric' })
}
const NO_BADGE = new Set(['OPENAI'])

/** Every company and topic with a sheet, one click or a few letters away. */
export function SheetPicker({ open, onOpen }) {
  const [data, setData] = useState(null)
  const [typed, setTyped] = useState('')

  const load = useCallback(async () => {
    const d = await api('GET', '/api/sheets')
    if (!d.error) setData(d)
  }, [])
  const busy = Boolean(data?.sheets.some((s) => s.busy))
  useEffect(() => {
    load()
    const t = setInterval(load, busy ? 4000 : 30000)
    return () => clearInterval(t)
  }, [load, busy, open])

  if (!data) return null
  const hits = findSheets(data.sheets, typed)
  const missing = data.sheets.filter((s) => !s.made).length
  const pick = (s) => {
    onOpen(s.key)
    setTyped('')
  }

  async function setAuto(auto) {
    const d = await api('PUT', '/api/sheets/settings', { auto })
    if (d.error) toast.error(d.error)
    else setData(d)
  }

  const says = !data.settings.auto ? 'They only change when you click Update now.'
    : !missing ? 'They stay up to date by themselves.'
      : data.waits ? `${missing} still to come. They start by themselves ${startsAgain(data.waits, todayEastern())}, when your Claude limit starts again.`
        : `${missing} still to come. They get made one by one, never while you are live.`

  const chip = (s) => (
    <button key={s.key} type="button" onClick={() => pick(s)} aria-pressed={open === s.key} title={s.made ? s.name : `${s.name}, not made yet`}
      className={cn('inline-flex min-h-7 max-w-full cursor-pointer items-center gap-1.5 rounded-[6px] px-1 text-left text-[13px] text-[var(--ink)] hover:bg-[var(--surface-hover)]', open === s.key && 'bg-[var(--surface-active)]', !s.made && 'opacity-50 hover:opacity-100')}>
      {s.kind === 'company' && !NO_BADGE.has(s.key) ? <TickerBadge ticker={s.key} /> : <span className="px-0.5">{s.name}</span>}
      {s.busy && <Loader2 className="h-3 w-3 animate-spin text-[var(--ink-muted)]" />}
    </button>
  )
  return (
    <section aria-label="Cheat sheets">
      <h2 className="text-[14px] font-semibold text-[var(--ink)]">Cheat sheets</h2>
      <div className="relative mt-2">
        <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-[var(--ink-muted)]" />
        <Input value={typed} onChange={(e) => setTyped(e.target.value)} placeholder="Type a company or topic" aria-label="Find a cheat sheet" className="h-9 pl-8 pr-8"
          onKeyDown={(e) => {
            if (e.key === 'Enter' && typed.trim() && hits.length) pick(hits[0])
            if (e.key === 'Escape') setTyped('')
          }} />
        {typed && <button type="button" aria-label="Clear" onClick={() => setTyped('')} className="absolute right-1.5 top-1/2 -translate-y-1/2 cursor-pointer rounded p-1 text-[var(--ink-muted)] hover:text-[var(--ink)]"><X className="h-3.5 w-3.5" /></button>}
      </div>
      {hits.length === 0 && <p className="mt-2 text-[13px] text-[var(--ink-secondary)]">There&apos;s no sheet for that.</p>}
      <div className="mt-2 flex flex-wrap gap-x-1 gap-y-0.5">{hits.filter((s) => s.kind === 'company').map(chip)}</div>
      <div className="mt-1 flex flex-wrap gap-x-2 gap-y-0.5">{hits.filter((s) => s.kind === 'topic').map(chip)}</div>
      {!typed && (
        <div className="mt-2.5 flex items-start justify-between gap-3 text-[12px] text-[var(--ink-secondary)]">
          <span>{says}</span>
          <ToggleSwitch checked={data.settings.auto} onCheckedChange={setAuto} ariaLabel="Keep the cheat sheets up to date" />
        </div>
      )}
    </section>
  )
}

function Sources({ links }) {
  return links.map((l) => (
    <React.Fragment key={l.url}>{' '}<a href={l.url} target="_blank" rel="noreferrer" title={l.date ? shortDay(l.date) : undefined} className="ml-0.5 whitespace-nowrap text-[12px] text-[var(--ink-muted)] hover:text-[var(--info)] hover:underline">{l.source}</a></React.Fragment>
  ))
}

const CROSS = 'cursor-pointer rounded p-0.5 text-[var(--ink-muted)] opacity-0 hover:text-[var(--ink)] focus-visible:opacity-100 group-hover/line:opacity-100'

/** One line. The cross only shows while the mouse is on it, so it doesn't get in the way of reading. */
function Line({ line, onRemove, children, as: As = 'li', className }) {
  return (
    <As className={cn('group/line relative pr-6', className)}>
      {children}
      {line.new && <Tag tone="ok" className="ml-1.5 align-middle">New</Tag>}
      <button type="button" aria-label="Remove this line" title="Remove this line" onClick={() => onRemove(line)} className={cn('absolute right-0 top-0.5', CROSS)}><X className="h-3.5 w-3.5" /></button>
    </As>
  )
}

const Head = ({ children, says }) => (
  <div className="mb-2">
    <h2 className="text-[15px] font-semibold text-[var(--ink)]">{children}</h2>
    {says && <p className="text-[13px] text-[var(--ink-secondary)]">{says}</p>}
  </div>
)

function Change({ v }) {
  return v == null ? null : <span className={cn('tabular-nums', v > 0 ? 'text-[var(--ok)]' : v < 0 ? 'text-[var(--brand)]' : '')}>{pct(v)}</span>
}

function Price({ row, named }) {
  const p = priceText(row)
  return (
    <p className="mt-1 text-[14px] text-[var(--ink-secondary)]">
      {named && <span className="font-medium text-[var(--ink)]">{row.symbol} </span>}
      <span className="font-semibold tabular-nums text-[var(--ink)]">{p.price}</span> <Change v={row.pct} />
      {p.after && <>, {p.after} <Change v={row.after.pct} /></>}
      {p.rest && `. ${p.rest[0].toUpperCase()}${p.rest.slice(1)}.`}
    </p>
  )
}

const SIDES = { company: ['Bull case', 'Bear case'], topic: ['Good for stocks', 'Bad for stocks'] }

export function CheatSheet({ id, onClose }) {
  const [d, setD] = useState(null)
  const [prices, setPrices] = useState([])
  const [own, setOwn] = useState('')
  const top = useRef(null)

  const load = useCallback(async () => {
    const x = await api('GET', `/api/sheets/${id}`)
    if (x.error) toast.error(x.error)
    else setD(x)
  }, [id])
  const busy = Boolean(d?.busy)
  useEffect(() => {
    load()
    const t = setInterval(load, busy ? 4000 : 60000)
    return () => clearInterval(t)
  }, [load, busy])
  useEffect(() => {
    const get = async () => {
      const p = await api('GET', `/api/sheets/${id}/price`)
      if (p.ok) setPrices(p.rows)
    }
    get()
    const t = setInterval(get, 60000)
    return () => clearInterval(t)
  }, [id])
  const ready = Boolean(d)
  useEffect(() => { if (ready) top.current?.scrollIntoView({ block: 'start' }) }, [ready])

  async function send(method, path, body) {
    const x = await api(method, `/api/sheets/${id}${path}`, body)
    if (x.error) {
      toast.error(x.error)
      return false
    }
    setD(x)
    return true
  }
  async function remove(line, mine = false) {
    if (await send('DELETE', `/lines/${line.id}`)) {
      toast('Removed. It stays off this sheet.', { action: { label: 'Undo', onClick: () => send('POST', '/back', mine ? { own: line } : { id: line.id }) } })
    }
  }
  async function add(e) {
    e.preventDefault()
    if (own.trim() && await send('POST', '/lines', { text: own })) setOwn('')
  }

  if (!d) return <div className="flex items-center justify-center gap-2 py-24 text-[13px] text-[var(--ink-muted)]"><Loader2 className="h-4 w-4 animate-spin" />Loading…</div>
  const [good, bad] = SIDES[d.kind]
  const list = (rows) => (
    <ul className="space-y-2">
      {rows.map((x) => <Line key={x.id} line={x} onRemove={remove}>{x.text}<Sources links={x.links} /></Line>)}
    </ul>
  )
  return (
    <article ref={top} className="min-w-0 px-6 py-5 text-[15px] leading-[1.5] text-[var(--ink)] [container-type:inline-size]">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <Button variant="secondary" size="sm" onClick={onClose}><ArrowLeft className="h-3.5 w-3.5" />Back to the news</Button>
        <span className="flex items-center gap-2 text-[13px] text-[var(--ink-secondary)]">
          {busy
            ? <span role="status" className="flex items-center gap-1.5"><Loader2 className="h-3.5 w-3.5 animate-spin" />{d.busy === 'checking' ? 'Checking every line' : 'Looking up the facts'}, a few minutes</span>
            : d.made ? `Facts checked ${checkedAt(d.made, todayEastern())}` : ''}
          {!busy && <Button variant="ghost" size="sm" onClick={() => send('POST', '/update')}><RefreshCw className="h-3.5 w-3.5" />{d.made ? 'Update now' : 'Make it now'}</Button>}
        </span>
      </div>

      <h1 className="mt-4 flex items-center gap-2.5 text-[26px] font-semibold leading-tight tracking-[-0.025em]">{d.name}{d.kind === 'company' && !NO_BADGE.has(id) && <TickerBadge ticker={id} size="md" />}</h1>
      {prices.map((r) => <Price key={r.symbol} row={r} named={prices.length > 1} />)}
      {d.problem && !busy && <p role="status" className="mt-2 text-[13px] text-[var(--ink-secondary)]">The last update didn&apos;t work. {d.problem}{d.made ? ' This is still the sheet from before.' : ''}</p>}
      {!d.made && !busy && <p className="mt-6 text-[14px] text-[var(--ink-secondary)]">This sheet isn&apos;t made yet.{d.news.length > 0 && ' The latest news is here already.'}</p>}
      {d.big && <Line as="p" line={d.big} onRemove={remove} className="mt-3 max-w-[760px] text-[19px] leading-[1.4]">{d.big.text}</Line>}

      {/* Two columns that each fill up by themselves. In a narrow window it's one, in the order he needs it. */}
      <div className="mt-5 grid items-start gap-x-10 gap-y-6 @[680px]:grid-cols-2 [&_section]:border-t [&_section]:border-[var(--border)] [&_section]:pt-4">
        <div className="contents @[680px]:block @[680px]:space-y-6">
          {(d.numbers.length > 0 || d.foot || d.next) && (
            <section className="order-1">
              <Head says={d.period}>{d.kind === 'company' && d.numbers.filter((x) => x.change).length > 1 ? "How fast it's growing" : 'Key numbers'}</Head>
              <table className="w-full">
                <tbody>
                  {d.numbers.map((x) => {
                    const down = x.change.startsWith('-')
                    return (
                      <tr key={x.id} className="group/line align-top">
                        <td className="py-1 pr-2"><a href={x.links[0].url} target="_blank" rel="noreferrer" title={x.links[0].source} className="hover:underline">{x.label}</a>{x.new && <Tag tone="ok" className="ml-1.5">New</Tag>}</td>
                        <td className="whitespace-nowrap py-1 pr-3 text-right font-semibold tabular-nums">{x.value}</td>
                        <td className={cn('whitespace-nowrap py-1 pr-2 text-right font-medium tabular-nums', down ? 'text-[var(--brand)]' : 'text-[var(--ok)]')}>{x.change}</td>
                        <td className="w-[20%] pt-2.5">{x.change && <span className={cn('block h-2 rounded-r-[3px]', down ? 'bg-[var(--brand)]' : 'bg-[var(--ok)]')} style={{ width: `${barWidth(x.change, d.numbers)}%` }} />}</td>
                        <td className="w-6 pt-1.5"><button type="button" aria-label="Remove this line" title="Remove this line" onClick={() => remove(x)} className={CROSS}><X className="h-3.5 w-3.5" /></button></td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
              {d.foot && <Line as="p" line={d.foot} onRemove={remove} className="mt-2 text-[14px] text-[var(--ink-secondary)]">{d.foot.text}<Sources links={d.foot.links} /></Line>}
              {d.next && (
                <p className="mt-2 text-[14px] text-[var(--ink-secondary)]">
                  Next earnings: {d.next.sure ? '' : 'probably around '}{shortDay(d.next.date)}{{ before: ', before the open', after: ', after the close' }[d.next.when] || ''}{d.next.sure ? '' : ', not confirmed'}.
                </p>
              )}
            </section>
          )}
          {d.bull.length > 0 && <section className="order-3"><Head>{good}</Head>{list(d.bull)}</section>}
          {d.bear.length > 0 && <section className="order-4"><Head>{bad}</Head>{list(d.bear)}</section>}
          <section className="order-7">
            <Head>Your own lines</Head>
            {d.own.length > 0 && <ul className="mb-2 space-y-2">{d.own.map((x) => <Line key={x.id} line={x} onRemove={(l) => remove(l, true)}>{x.text}</Line>)}</ul>}
            <form onSubmit={add} className="flex gap-2">
              <Input value={own} onChange={(e) => setOwn(e.target.value)} maxLength={300} placeholder="Add a line. Updates never change it." aria-label="Add your own line" className="h-8 flex-1" />
              <Button type="submit" variant="secondary" size="sm" disabled={!own.trim()}><Plus className="h-3.5 w-3.5" />Add</Button>
            </form>
            {d.gone > 0 && (
              <p className="mt-2 text-[13px] text-[var(--ink-muted)]">
                You removed {d.gone} {d.gone === 1 ? 'line' : 'lines'}. <button type="button" className="cursor-pointer underline hover:text-[var(--ink)]" onClick={() => send('POST', '/back', {})}>Put back</button>
              </p>
            )}
          </section>
        </div>
        <div className="contents @[680px]:block @[680px]:space-y-6">
          {d.asks.length > 0 && (
            <section className="order-2">
              <Head>If someone asks</Head>
              <div className="space-y-3">
                {d.asks.map((x) => <Line as="div" key={x.id} line={x} onRemove={remove}><span className="block font-semibold">{x.q}</span>{x.text}<Sources links={x.links} /></Line>)}
              </div>
            </section>
          )}
          {d.news.length > 0 && (
            <section className="order-5">
              <Head>Latest news</Head>
              <ul className="space-y-2">
                {d.news.map((x) => (
                  <Line key={x.id} line={x} onRemove={remove}>
                    <span className="mr-1.5 text-[13px] tabular-nums text-[var(--ink-secondary)]">{shortDay(x.time)}</span>{x.text}<Sources links={[{ url: x.url, source: x.source }]} />
                  </Line>
                ))}
              </ul>
            </section>
          )}
          {d.deals.length > 0 && <section className="order-6"><Head>{d.kind === 'company' ? 'Deals and stakes' : 'Deals and decisions'}</Head>{list(d.deals)}</section>}
        </div>
      </div>
    </article>
  )
}

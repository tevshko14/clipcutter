import React, { useState } from 'react'
import { MEASURES, OPEN, PLURAL, TYPES, count, day, fullYears, money, monthName, openNote, plural } from '@/lib/channel'
import { Groups, Legend, Lines, Stacks } from '@/components/ChannelCharts'
import { Label } from '@/components/ChannelLabel'
import { Tip } from '@/components/ui/Tip'
import { Button, SegmentedControl, Select, ToggleSwitch } from '@/components/ui/primitives'

const COLOR = { Video: 'var(--chart-1)', Livestream: 'var(--chart-2)', Short: 'var(--chart-3)' }
const SPLIT = ['var(--chart-4)', 'var(--chart-5)', 'var(--chart-6)']
const ROWS = 12
const NAME = { views: 'Average views', engaged: 'Engaged views', watch: 'Watch hours', rev: 'Revenue', ctr: 'Click rate', subs: 'New subscribers' }
const ENGAGED = { value: 'engaged', label: 'Engaged views', long: 'Average engaged views', show: count }
const SHOW = { ...Object.fromEntries(MEASURES.map((m) => [m.value, m.show])), engaged: count, subs: (n) => (n === null ? '–' : n.toFixed(1)) }

/** Videos, livestreams and Shorts each on their own, in stretches of time where every view was counted the same way. */
export function ChannelOverview({ data: saved }) {
  const [kind, setKind] = useState('Video')
  const [picked, setPicked] = useState('')
  const [measure, setMeasure] = useState('views')
  const [joined, setJoined] = useState(() => localStorage.getItem('channel.fullYear') === 'on')
  const full = joined && Boolean(saved.whole)
  const data = full ? { ...saved, full, periods: fullYears(saved.periods, saved.whole), years: fullYears(saved.years, saved.whole) } : saved
  if (!data.periods.length) return <p className="py-20 text-center text-[14px] text-[var(--ink-secondary)]">Add a YouTube Studio export to see your channel here.</p>

  const p = data.periods.find((x) => x.key === picked) || data.periods[0]
  const cut = day(data.since, true)
  const year = data.since.slice(0, 4)
  const choices = MEASURES.map((m) => (full && data.alike && m.value === 'views' ? ENGAGED : m)) // counted the same all year, views are not
  const at = choices[MEASURES.findIndex((m) => m.value === measure)]
  const measures = <SegmentedControl value={at.value} onChange={(v) => setMeasure(v === 'engaged' ? 'views' : v)} options={choices.map(({ value, label }) => ({ value, label }))} />
  const join = (on) => {
    localStorage.setItem('channel.fullYear', on ? 'on' : 'off')
    setJoined(on)
    setPicked(on ? saved.whole.key : '')
  }
  return (
    <div className="mx-auto max-w-[1180px] space-y-9 px-6 py-6">
      <section>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <SegmentedControl value={kind} onChange={setKind} options={[...TYPES.map((t) => ({ value: t, label: PLURAL[t] })), { value: 'all', label: 'All together' }]} />
          <div className="flex items-center gap-4">
            {saved.whole && <ToggleSwitch id="full-year" checked={full} onCheckedChange={join} label={`Full year ${year}`} />}
            <Select title="Period" value={p.key} onChange={(e) => setPicked(e.target.value)}>{data.periods.map((x) => <option key={x.key} value={x.key}>{x.label}</option>)}</Select>
          </div>
        </div>
        <p className="mt-3 text-[13px] text-[var(--ink-secondary)]">
          {full ? (data.alike
            ? `YouTube counts more views since ${cut}. The charts use engaged views, which are counted the same all along, so every month and year compares fairly.`
            : `YouTube counts more views since ${cut}, so views from before and after don't compare. Watch hours, revenue and click rate do.`)
            : p.new ? `YouTube started counting a view the moment a video plays. Everything here is from ${cut} on, so it all compares fairly.` : `Views here were counted the old way, so don't compare them with views from ${cut} on.`}
          {kind === 'Short' && " Only YouTube's numbers, without Instagram and TikTok."}
        </p>
        {p.thin && <p className="mt-2 text-[13px] text-[var(--warn)]">The saved numbers for this year are far lower than what YouTube shows. A Lifetime export with these videos in it fixes that.</p>}
      </section>
      {kind === 'all'
        ? <Together data={data} p={p} at={at} measures={measures} />
        : <Kind key={kind + p.key} data={data} p={p} kind={kind} at={at} measures={measures} />}
    </div>
  )
}

function Kind({ data, p, kind, at, measures }) {
  const [all, setAll] = useState(false)
  const sum = p.kinds[kind]
  if (!sum.n) return <p className="py-10 text-center text-[14px] text-[var(--ink-secondary)]">No {PLURAL[kind]} in this period.</p>

  const cols = ['views', ...(data.engaged ? ['engaged'] : []), 'watch', 'rev', 'ctr', 'subs']
  const row = (s) => [count(s.n), ...cols.map((c) => SHOW[c](s[c]))]
  const heads = ['Uploads', ...cols.map((c) => NAME[c])]
  const { labels, open } = axis(p.months, data)
  const last = open[open.length - 1]
  const split = sum.lines.map((c, i) => ({ name: c, color: SPLIT[i % SPLIT.length], values: p.months.map((m) => m.kinds[kind].lines[c][at.value]) }))
  const what = kind === 'Livestream' ? 'show' : 'stock'
  return (
    <>
      <section>
        <p className="mb-3 flex items-center gap-2 text-[13px] text-[var(--ink-secondary)]">Averages per {plural(kind)}{last && <>, with <Month label={labels[labels.length - 1]} note={last} /></>}</p>
        <dl className="grid grid-cols-3 gap-y-4 border-y border-[var(--border)] py-4 sm:flex sm:justify-between">
          {[['Uploads', count(sum.n)], ...cols.map((c) => [NAME[c], SHOW[c](sum[c])])].map(([k, v]) => (
            <div key={k}><dt className="text-[12px] text-[var(--ink-muted)]">{k}</dt><dd className="mt-0.5 text-[20px] font-semibold tracking-[-0.02em] tabular-nums">{v}</dd></div>
          ))}
        </dl>
      </section>

      <section>
        <Title name="Month by month" aside={measures}>{at.long} per {plural(kind)}, by the month it came out.</Title>
        <Lines name={`${at.long} per ${plural(kind)} by month`} labels={labels} open={open} format={at.show} series={[{ name: at.long, color: COLOR[kind], values: p.months.map((m) => m.kinds[kind][at.value]) }]} />
        <Table className="mt-3" head={['Month', ...heads]} rows={p.months.map((m, i) => [<Month key={m.month} label={labels[i]} note={open[i]} />, ...row(m.kinds[kind])])} />
      </section>

      {split.length > 1 && (
        <section>
          <Title name={kind === 'Video' ? sum.lines.join(', ') : 'Your most frequent shows'} aside={<Legend series={split} />}>{at.long} per {plural(kind)}. A month without one leaves a gap.</Title>
          <Lines name={`${at.long} per month for ${sum.lines.join(', ')}`} labels={labels} open={open} format={at.show} series={split} />
          <Table className="mt-3" head={['Month', ...sum.lines]} rows={p.months.map((m, i) => [<Month key={m.month} label={labels[i]} note={open[i]} />, ...split.map((s) => at.show(s.values[i]))])} />
        </section>
      )}

      <section>
        <Title name={`By ${what}`}>Average per {plural(kind)}, most uploads first.</Title>
        <Table head={[what === 'show' ? 'Show' : 'Stock', ...heads]} rows={(all ? sum.by : sum.by.slice(0, ROWS)).map((r) => [<Label key={r.ticker} ticker={r.ticker} />, ...row(r)])} />
        {!all && sum.by.length > ROWS && <Button size="sm" variant="ghost" className="mt-2" onClick={() => setAll(true)}>Show all {sum.by.length}</Button>}
      </section>

      {p.new && <Across data={data} kind={kind} />}
    </>
  )
}

/** The only fair look back over the change: what YouTube still counts like before. */
function Across({ data, kind }) {
  const { labels, open } = axis(data.long, data)
  const line = (key, long, show) => (
    <div>
      <h3 className="mb-1 text-[14px] font-semibold">{long}</h3>
      <Lines name={`${long} by month, last ${data.long.length} months`} labels={labels} open={open} format={show} height={170} series={[{ name: long, color: COLOR[kind], values: data.long.map((m) => m.kinds[kind][key]) }]} />
    </div>
  )
  return (
    <section>
      <Title name="Compared with before the change">Watch hours and revenue are still counted like before, so these two can reach further back.</Title>
      <div className="space-y-6">{line('watch', `Watch hours per ${plural(kind)}`, count)}{line('rev', `Revenue per ${plural(kind)}`, money)}</div>
    </section>
  )
}

function Together({ data, p, at, measures }) {
  const { labels, open } = axis(p.months, data)
  const series = (values) => TYPES.map((t) => ({ name: PLURAL[t], color: COLOR[t], values: values(t) }))
  const uploads = series((t) => p.months.map((m) => m.kinds[t].n))
  const earned = series((t) => p.months.map((m) => m.kinds[t].all.rev))
  const dollars = (n) => `$${count(n)}`
  const sum = (m, key) => TYPES.reduce((s, t) => s + m.kinds[t].all[key], 0)
  const years = [...data.years].reverse()
  const byYear = series((t) => years.map((y) => y.kinds[t][at.value]))
  const thin = years.filter((y) => y.thin).map((y) => y.label)
  const whole = p.all.all
  return (
    <>
      <section>
        <Title name="What each kind brings in">Totals for this period.</Title>
        <Table head={['Kind', 'Uploads', 'Watch hours', 'Revenue', 'Share of revenue', 'New subscribers']}
          rows={[...TYPES.map((t) => [PLURAL[t], p.kinds[t].n, p.kinds[t].all]), ['Everything', p.all.n, whole]].map(([name, n, a]) => [name, count(n), count(a.watch), dollars(a.rev), whole.rev ? `${Math.round((100 * a.rev) / whole.rev)}%` : '–', count(a.subs)])} />
      </section>

      <section>
        <Title name="Revenue per month" aside={<Legend series={earned} />}>By the month the upload came out.</Title>
        <Stacks name="Revenue per month by kind" labels={labels} open={open} format={dollars} series={earned} />
      </section>

      <section>
        <Title name="Uploads per month" aside={<Legend series={uploads} />}>Everything you posted.</Title>
        <Stacks name="Uploads per month by kind" labels={labels} open={open} format={count} series={uploads} />
        <Table className="mt-3" head={['Month', ...TYPES.map((t) => PLURAL[t]), 'Watch hours', 'Revenue', 'New subscribers']}
          rows={p.months.map((m, i) => [<Month key={m.month} label={labels[i]} note={open[i]} />, ...TYPES.map((t) => count(m.kinds[t].n)), count(sum(m, 'watch')), dollars(sum(m, 'rev')), count(sum(m, 'subs'))])} />
      </section>

      <section>
        <Title name="Year by year" aside={measures}>
          {at.long} per upload.{at.value === 'views' && !data.full && ` ${data.since.slice(0, 4)} is split where YouTube changed how it counts views.`}{thin.length > 0 && ` The saved numbers for ${thin.join(' and ')} are too low to compare.`}
        </Title>
        <Groups name={`${at.long} per upload by year and kind`} labels={years.map((y) => y.label)} format={at.show} series={byYear} />
        <div className="mt-2 flex justify-end"><Legend series={byYear} /></div>
        <Table className="mt-3" head={['Year', ...TYPES.flatMap((t) => [PLURAL[t], at.long])]} rows={data.years.map((y) => [y.label, ...TYPES.flatMap((t) => [count(y.kinds[t].n), at.show(y.kinds[t][at.value])])])} />
      </section>
    </>
  )
}

const axis = (months, data) => ({ labels: months.map((m) => monthName(m, data.since)), open: months.map((m) => openNote(m, data.read)) })

const Month = ({ label, note }) => (
  <span className="inline-flex items-center gap-2">{label}{note && <Tip text={note.text}><span className="rounded-full border border-dashed border-[var(--warn)] px-1.5 text-[11px] text-[var(--warn)]">{OPEN[note.state]}</span></Tip>}</span>
)

const Title = ({ name, aside, children }) => (
  <div className="mb-3 flex flex-wrap items-end justify-between gap-3">
    <div><h2 className="text-[18px] font-semibold tracking-[-0.02em]">{name}</h2><p className="mt-0.5 text-[13px] text-[var(--ink-secondary)]">{children}</p></div>
    {aside}
  </div>
)

const Table = ({ head, rows, className = 'mt-4' }) => (
  <div className={`overflow-x-auto ${className}`}>
    <table className="w-full text-[13px] tabular-nums">
      <thead><tr className="border-b border-[var(--border)] text-[12px] text-[var(--ink-muted)]">{head.map((h, i) => <th key={i} className={i ? 'pl-4 text-right font-medium' : 'py-2 text-left font-medium'}>{h}</th>)}</tr></thead>
      <tbody>{rows.map((r, n) => <tr key={n} className="border-b border-[var(--border)] last:border-0">{r.map((c, i) => <td key={i} className={i ? 'pl-4 text-right' : 'whitespace-nowrap py-2'}>{c}</td>)}</tr>)}</tbody>
    </table>
  </div>
)

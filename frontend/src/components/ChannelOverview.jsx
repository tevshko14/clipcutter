import React, { useState } from 'react'
import { MONTHS, PLURAL, TYPES, count, money, percent } from '@/lib/channel'
import { Groups, Legend, Lines, Stacks } from '@/components/ChannelCharts'
import { Label } from '@/components/ChannelLabel'
import { Button, SegmentedControl } from '@/components/ui/primitives'

const COLOR = { Video: 'var(--chart-1)', Livestream: 'var(--chart-2)', Short: 'var(--chart-3)' }
const CORE = ['var(--chart-4)', 'var(--chart-5)', 'var(--chart-6)']
const ROWS = 12

/** The tables and charts from the sheet, made from the same rows. */
export function ChannelOverview({ data }) {
  const [picked, setPicked] = useState(0)
  const [kind, setKind] = useState('Video')
  const [all, setAll] = useState(false)
  if (!data.years.length) return <p className="py-20 text-center text-[14px] text-[var(--ink-secondary)]">Add a YouTube Studio export to see your channel here.</p>

  const y = data.years.find((v) => v.year === picked) || data.years[0]
  const today = new Date()
  const months = y.months
  const running = (m) => y.year === today.getFullYear() && m.month === today.getMonth() + 1
  const labels = months.map((m) => MONTHS[m.month - 1])
  const mix = TYPES.map((t) => ({ name: PLURAL[t], color: COLOR[t], values: months.map((m) => m.n[t]) }))
  const core = data.core.map((c, i) => ({ name: c, color: CORE[i % CORE.length], values: months.map((m) => m.core[c]) }))
  const years = [...data.years].reverse()
  const byYear = TYPES.map((t) => ({ name: PLURAL[t], color: COLOR[t], values: years.map((v) => v.types[t].views) }))
  const thin = years.filter((v) => v.thin).map((v) => v.year)
  const table = y.tables[kind]
  const open = months.find(running)

  return (
    <div className="mx-auto max-w-[1180px] space-y-9 px-6 py-6">
      <section>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h2 className="text-[18px] font-semibold tracking-[-0.02em]">{y.year}</h2>
          <SegmentedControl value={y.year} onChange={(v) => { setPicked(v); setAll(false) }} options={data.years.map((v) => ({ value: v.year, label: String(v.year) }))} />
        </div>
        {y.thin && <p className="mt-2 text-[13px] text-[var(--warn)]">The saved numbers for this year are far lower than what YouTube shows, so don't compare them with later years. A Lifetime export with these videos in it fixes that.</p>}
        <Table head={['Kind', 'Uploads', 'Average views', 'Average revenue', 'Average click rate']}
          rows={[...TYPES.filter((t) => y.types[t].n).map((t) => [PLURAL[t], y.types[t]]), ['Everything', y.all]].map(([name, s]) => [name, count(s.n), count(s.views), money(s.rev), percent(s.ctr)])} />
      </section>

      <section>
        <Title name="Average views per upload">Everything you posted, by the month it came out.{open && ` ${MONTHS[open.month - 1]} is still running, and its newest videos are still collecting views.`}</Title>
        <Lines name="Average views per upload by month" labels={labels} format={count} series={[{ name: 'Average views', color: 'var(--ink-secondary)', values: months.map((m) => m.views) }]} />
        <div className="mt-5 flex flex-wrap items-baseline justify-between gap-2"><h3 className="text-[14px] font-semibold">Uploads per month</h3><Legend series={mix} /></div>
        <Stacks name="Uploads per month by kind" labels={labels} format={count} series={mix} />
        <Table className="mt-3" head={['Month', ...TYPES.map((t) => PLURAL[t]), 'Average views', 'New subscribers']}
          rows={months.map((m) => [`${MONTHS[m.month - 1]}${running(m) ? ' so far' : ''}`, ...TYPES.map((t) => count(m.n[t])), count(m.views), count(m.subs)])} />
      </section>

      <section>
        <Title name={`${data.core.join(', ')} videos`} aside={<Legend series={core} />}>Average views per month, long videos only.</Title>
        <Lines name={`Average views per month for ${data.core.join(', ')}`} labels={labels} format={count} series={core} />
        <Table className="mt-3" head={['Month', ...data.core]} rows={months.map((m) => [`${MONTHS[m.month - 1]}${running(m) ? ' so far' : ''}`, ...data.core.map((c) => count(m.core[c]))])} />
      </section>

      <section>
        <Title name="By stock and show" aside={<SegmentedControl value={kind} onChange={(v) => { setKind(v); setAll(false) }} options={TYPES.map((t) => ({ value: t, label: PLURAL[t] }))} />}>Most uploads in {y.year} first.</Title>
        {table.length
          ? <Table head={['Label', 'Uploads', 'Average views', 'Average revenue', 'Average click rate']}
              rows={(all ? table : table.slice(0, ROWS)).map((r) => [<Label key={r.ticker} ticker={r.ticker} />, count(r.n), count(r.views), money(r.rev), percent(r.ctr)])} />
          : <p className="py-6 text-[14px] text-[var(--ink-secondary)]">No {PLURAL[kind].toLowerCase()} in {y.year}.</p>}
        {!all && table.length > ROWS && <Button size="sm" variant="ghost" className="mt-2" onClick={() => setAll(true)}>Show all {table.length}</Button>}
      </section>

      <section>
        <Title name="Year by year" aside={<Legend series={byYear} />}>Average views per upload.{thin.length > 0 && ` The saved numbers for ${thin.join(' and ')} are too low to compare.`}</Title>
        <Groups name="Average views per upload by year and kind" labels={years.map((v) => String(v.year))} format={count} series={byYear} />
        <Table className="mt-3" head={['Year', ...TYPES.flatMap((t) => [PLURAL[t], 'Average views', 'Average revenue'])]}
          rows={data.years.map((v) => [v.year, ...TYPES.flatMap((t) => [count(v.types[t].n), count(v.types[t].views), money(v.types[t].rev)])])} />
      </section>
    </div>
  )
}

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
      <tbody>{rows.map((r, n) => <tr key={n} className="border-b border-[var(--border)] last:border-0">{r.map((c, i) => <td key={i} className={i ? 'pl-4 text-right' : 'py-2'}>{c}</td>)}</tr>)}</tbody>
    </table>
  </div>
)

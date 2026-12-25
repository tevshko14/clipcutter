import React, { useEffect, useRef, useState } from 'react'
import { OPEN, short, steps } from '@/lib/channel'

const LEFT = 46, TOP = 10, RIGHT = 12

function useWidth() {
  const ref = useRef(null)
  const [width, setWidth] = useState(0)
  useEffect(() => {
    const seen = new ResizeObserver(([e]) => setWidth(Math.floor(e.contentRect.width)))
    seen.observe(ref.current)
    return () => seen.disconnect()
  }, [])
  return [ref, width]
}

/** The frame every chart shares: axis, one column per label, and what a column holds on hover. Charts under each other line up. */
function Frame({ name, labels, series, height: tall, format, highest, open = [], children }) {
  const BOTTOM = open.some(Boolean) ? 38 : 24 // a month that isn't finished says so under its name
  const height = tall + BOTTOM - 24
  const [ref, width] = useWidth()
  const [at, setAt] = useState(null)
  const ticks = steps(highest)
  const top = ticks[ticks.length - 1]
  const slot = Math.max(0, width - LEFT - RIGHT) / labels.length
  const x = (i) => LEFT + slot * (i + 0.5)
  const y = (v) => TOP + (height - TOP - BOTTOM) * (1 - v / top)
  const point = at === null ? null : series.map((s) => ({ ...s, value: s.values[at] })).filter((s) => s.value !== null && s.value !== undefined)
  return (
    <div ref={ref} className="relative" style={{ height }} onMouseLeave={() => setAt(null)}>
      {width > 0 && (
        <svg width={width} height={height} role="img" aria-label={name} className="block text-[11px] tabular-nums">
          {ticks.map((t) => (
            <g key={t}>
              <line x1={LEFT} x2={width - RIGHT} y1={y(t)} y2={y(t)} stroke="var(--border)" />
              <text x={LEFT - 8} y={y(t) + 4} textAnchor="end" fill="var(--ink-muted)">{short(t)}</text>
            </g>
          ))}
          {at !== null && <line x1={x(at)} x2={x(at)} y1={TOP} y2={height - BOTTOM} stroke="var(--border-strong)" />}
          {children({ x, y, slot })}
          {labels.map((l, i) => (
            <g key={i} textAnchor="middle">
              <text x={x(i)} y={height - BOTTOM + 18} fill={at === i ? 'var(--ink)' : 'var(--ink-muted)'}>{l}</text>
              {open[i] && <text x={x(i)} y={height - BOTTOM + 32} fill="var(--warn)">{OPEN[open[i].state]}</text>}
            </g>
          ))}
          {labels.map((l, i) => <rect key={i} x={LEFT + slot * i} y={0} width={slot} height={height} fill="transparent" onMouseEnter={() => setAt(i)} />)}
        </svg>
      )}
      {point?.length > 0 && (
        <div className="pointer-events-none absolute z-10 max-w-[250px] rounded-[8px] border border-[var(--border-strong)] bg-[var(--surface)] px-2.5 py-1.5 text-[12px] shadow-md"
          style={{ top: TOP, ...(x(at) > width / 2 ? { right: width - x(at) + 10 } : { left: x(at) + 10 }) }}>
          <p className="mb-0.5 font-medium">{labels[at]}</p>
          {point.map((s) => (
            <p key={s.name} className="flex items-center gap-2 whitespace-nowrap tabular-nums">
              <i className="h-2 w-2 rounded-full" style={{ background: s.color }} /><span className="text-[var(--ink-secondary)]">{s.name}</span><b className="ml-auto pl-3 font-semibold">{format(s.value)}</b>
            </p>
          ))}
          {open[at] && <p className="mt-1 border-t border-[var(--border)] pt-1 leading-snug text-[var(--ink-secondary)]">{open[at].text}</p>}
        </div>
      )}
    </div>
  )
}

const reach = (series) => Math.max(0, ...series.flatMap((s) => s.values.map((v) => v || 0)))

/** Lines with a dot per month. A month without a video leaves a gap. One that isn't finished has a hollow dot on a dotted line. */
export function Lines({ height = 200, ...props }) {
  return (
    <Frame {...props} height={height} highest={reach(props.series)}>
      {({ x, y }) => props.series.map((s) => (
        <g key={s.name}>
          {s.values.map((v, i) => (i > 0 && v !== null && s.values[i - 1] !== null
            ? <line key={i} x1={x(i - 1)} y1={y(s.values[i - 1])} x2={x(i)} y2={y(v)} stroke={s.color} strokeWidth="2" strokeLinecap="round" strokeDasharray={props.open?.[i] ? '1 6' : undefined} /> : null))}
          {s.values.map((v, i) => v !== null && <circle key={i} cx={x(i)} cy={y(v)} r={props.open?.[i] ? 3.5 : 4} fill={props.open?.[i] ? 'var(--surface)' : s.color} stroke={props.open?.[i] ? s.color : 'var(--surface)'} strokeWidth="2" />)}
        </g>
      ))}
    </Frame>
  )
}

/** A bar with a rounded top that sits flat on what is under it. */
function bar(x, y, w, h, round) {
  const r = round ? Math.min(4, h, w / 2) : 0
  return `M${x},${y + h}V${y + r}Q${x},${y} ${x + r},${y}H${x + w - r}Q${x + w},${y} ${x + w},${y + r}V${y + h}Z`
}

export function Stacks({ height = 160, ...props }) {
  const { labels, series, open = [] } = props
  const totals = labels.map((_, i) => series.reduce((sum, s) => sum + (s.values[i] || 0), 0))
  return (
    <Frame {...props} height={height} highest={Math.max(0, ...totals)}>
      {({ x, y, slot }) => labels.map((_, i) => {
        const w = Math.min(24, slot * 0.6)
        const parts = series.filter((s) => s.values[i] > 0)
        let under = 0
        return parts.map((s, n) => {
          const from = y(under)
          under += s.values[i]
          const h = Math.max(1, from - y(under) - (n ? 2 : 0))
          return <path key={i + s.name} d={bar(x(i) - w / 2, y(under), w, h, n === parts.length - 1)} fill={s.color} fillOpacity={open[i] ? 0.5 : 1} />
        })
      })}
    </Frame>
  )
}

export function Groups({ height = 200, ...props }) {
  const { labels, series } = props
  return (
    <Frame {...props} height={height} highest={reach(series)}>
      {({ x, y, slot }) => {
        const w = Math.min(24, (slot * 0.7) / series.length)
        return labels.map((l, i) => series.map((s, n) => s.values[i] > 0 && (
          <path key={l + s.name} d={bar(x(i) + (n - series.length / 2) * (w + 2), y(s.values[i]), w, y(0) - y(s.values[i]), true)} fill={s.color} />
        )))
      }}
    </Frame>
  )
}

export const Legend = ({ series }) => (
  <span className="flex flex-wrap items-center gap-x-4 gap-y-1 text-[12px] text-[var(--ink-secondary)]">
    {series.map((s) => <span key={s.name} className="inline-flex items-center gap-1.5"><i className="h-2 w-2 rounded-full" style={{ background: s.color }} />{s.name}</span>)}
  </span>
)

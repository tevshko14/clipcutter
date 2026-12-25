import React from 'react'
import { ExternalLink } from 'lucide-react'
import { curvePath, length, none, part } from '@/lib/channel'

const NAMES = { graphic: 'First graphic', over: "Let's get into the news", ask: 'Subscribe line', story: 'The story starts' }

/** What the hand-over and the subscribe line usually cost, next to the same time without them. */
export function OverNote({ over }) {
  return (
    <p className="mt-4 max-w-[82ch] text-[14px] leading-relaxed text-[var(--ink-secondary)]">
      From "let's get into the news" until the story starts, <b className="font-semibold text-[var(--ink)]">{part(over.lost)}</b> of the people still watching usually leave. In the same time right before and after it, that's <b className="font-semibold text-[var(--ink)]">{part(over.normal)}</b>. It was more in {over.more} of {over.n} videos.
    </p>
  )
}

const W = 460, H = 150, LEFT = 38, TOP = 22, BASE = H - 20

/** The first minutes of one video, with the moments of its opening. */
export function OpeningChart({ opening, go }) {
  const { marks, line, until } = opening
  const seen = line.flatMap((p) => [p.here, p.usual]).filter((n) => !none(n))
  const top = Math.max(1, ...seen), low = Math.max(0, Math.floor(Math.min(...seen) * 10) / 10 - 0.05)
  const x = (sec) => LEFT + (Math.min(sec, until) / until) * (W - LEFT - 16), y = (n) => TOP + ((top - n) / (top - low)) * (BASE - TOP)
  const shown = line.filter((p) => p.sec <= until), usual = shown.filter((p) => !none(p.usual))
  const path = (points, key) => curvePath(points.map((p) => p[key]), (i) => x(points[i].sec), y)
  // Two moments can be a second apart: their numbers then sit side by side
  const at = marks.reduce((xs, m) => [...xs, Math.max(x(m.sec), (xs.at(-1) ?? -99) + 17)], [])
  return (
    <div className="flex flex-wrap items-start gap-x-8 gap-y-3">
      <svg width={W} height={H} role="img" aria-label={`Still watching in the first ${length(Math.round(until))}`} className="block shrink-0 text-[11px]">
        {[1, low].map((n) => <text key={n} x={LEFT - 6} y={y(n) + 4} textAnchor="end" fill="var(--ink-muted)">{part(n)}</text>)}
        <line x1={LEFT} x2={W - 16} y1={BASE} y2={BASE} stroke="var(--border)" />
        {[0, 30, 60, 90, 120].filter((s) => s <= until).map((s) => <text key={s} x={x(s)} y={H - 5} textAnchor="middle" fill="var(--ink-muted)">{length(s)}</text>)}
        {marks.map((m) => <line key={m.key} x1={x(m.sec)} x2={x(m.sec)} y1={TOP} y2={BASE} stroke="var(--ink-muted)" strokeDasharray="2 3" />)}
        {usual.length > 1 && <path d={path(usual, 'usual')} fill="none" stroke="var(--ink-muted)" strokeWidth="1.5" strokeDasharray="3 3" />}
        <path d={path(shown, 'here')} fill="none" stroke="var(--chart-1)" strokeWidth="2" strokeLinejoin="round" />
        {marks.map((m, i) => (
          <g key={m.key}>
            <circle cx={x(m.sec)} cy={y(m.here)} r="3.5" fill="var(--chart-1)" stroke="var(--surface)" strokeWidth="1.5" />
            <text x={at[i]} y={12} textAnchor="middle" fontWeight="600" fill="var(--ink)">{i + 1}</text>
          </g>
        ))}
      </svg>
      <div className="min-w-[280px] text-[13px]">
        <ol>
          {marks.map((m, i) => (
            <li key={m.key}>
              <button type="button" onClick={() => go(Math.round(m.sec))} className="group flex w-full cursor-pointer items-baseline gap-2 rounded-[6px] py-0.5 text-left hover:underline">
                <b className="w-3 font-semibold">{i + 1}</b><span className="w-9">{length(Math.round(m.sec))}</span><span className="w-[150px]">{NAMES[m.key]}</span>
                <span className="whitespace-nowrap text-[var(--ink-secondary)]">{part(m.here)}{!none(m.usual) && `, usually ${part(m.usual)}`}</span><ExternalLink className="h-3 w-3 self-center opacity-0 group-hover:opacity-100 group-focus-visible:opacity-100" />
              </button>
            </li>
          ))}
        </ol>
        {!none(opening.lost) && <p className="mt-2 max-w-[44ch] text-[var(--ink-secondary)]">{part(opening.lost)} left between "let's get into the news" and the story. In the same time right before and after it, {part(opening.normal)} did.</p>}
      </div>
    </div>
  )
}

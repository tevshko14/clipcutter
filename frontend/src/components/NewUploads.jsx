import React, { useCallback, useEffect, useState } from 'react'
import { Loader2, RefreshCw } from 'lucide-react'
import { toast } from 'sonner'
import { api } from '@/lib/api'
import { PLURAL, TYPES, afterDays, ageOf, count, howItGoes, plural, short, waited } from '@/lib/channel'
import { Label } from '@/components/ChannelLabel'
import { Tip } from '@/components/ui/Tip'
import { Button, SegmentedControl } from '@/components/ui/primitives'

const clock = (at) => {
  const d = new Date(at * 1000), time = d.toLocaleTimeString('en-US', { hour: 'numeric', minute: '2-digit' })
  return d.toDateString() === new Date().toDateString() ? time : `${d.toLocaleDateString('en-US', { month: 'short', day: 'numeric' })}, ${time}`
}
const FIRST = 7 // days the little line shows

/** Every new upload's views next to the usual one at the same age: the first answer after a day, updated every day, final after a week. */
export function NewUploads() {
  const [data, setData] = useState(null)
  const [error, setError] = useState('')
  const [kind, setKind] = useState('Video')
  const [busy, setBusy] = useState(false)

  const load = useCallback(async () => {
    const d = await api('GET', '/api/channel/new')
    if (d.error) setError(d.error)
    else { setData(d); setError('') }
  }, [])
  useEffect(() => {
    void load()
    window.addEventListener('focus', load)
    return () => window.removeEventListener('focus', load)
  }, [load])

  async function check() {
    setBusy(true)
    const d = await api('POST', '/api/channel/new', {})
    setBusy(false)
    if (d.error) { toast.error(d.error); return }
    if (data.read && d.read === data.read) toast('These counts are from a few minutes ago', { description: 'You can check again 10 minutes after the last look.' })
    setData(d)
  }

  if (!data) return error ? <p className="py-20 text-center text-[14px] text-[var(--ink-secondary)]">{error}</p> : <div className="flex justify-center py-20"><Loader2 className="h-5 w-5 animate-spin text-[var(--ink-muted)]" /></div>
  const { uploads, usual, days } = data.kinds[kind]
  const scored = uploads.filter((u) => u.against)
  const ahead = scored.filter((u) => howItGoes(u.against.times) === 'ahead').length, behind = scored.filter((u) => howItGoes(u.against.times) === 'behind').length
  const learning = data.ages.filter((a) => !usual[a])
  const most = Math.max(1, ...uploads.flatMap((u) => u.line.map(([, n]) => n)))
  const late = data.read && Date.now() / 1000 - data.read > 26 * 3600
  return (
    <>
      <div className="mt-6 flex flex-wrap items-end justify-between gap-3">
        <h2 className="text-[26px] font-semibold leading-tight tracking-[-0.025em]">
          {scored.length ? `${ahead} ahead of your usual, ${behind} behind` : 'Your newest uploads'}
        </h2>
        <SegmentedControl value={kind} onChange={setKind} options={TYPES.map((t) => ({ value: t, label: PLURAL[t] }))} />
      </div>
      <p className="mt-2 flex flex-wrap items-center gap-x-2 text-[14px] leading-relaxed text-[var(--ink-secondary)]">
        <span>{data.read ? `The views anyone can see on YouTube, last read ${clock(data.read)}. ClipCutter looks about every 6 hours while it's open.` : "ClipCutter hasn't read your public views yet. It does so by itself within a few minutes."}</span>
        <Button size="xs" variant="ghost" disabled={busy} onClick={check}>{busy ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <RefreshCw className="h-3.5 w-3.5" />}Check now</Button>
      </p>
      {late && <p className="mt-1 text-[13px] text-[var(--warn)]">These counts are more than a day old. ClipCutter was closed, or YouTube didn't answer.</p>}
      {uploads.length > 0 && (
        <p className="mt-1 max-w-[82ch] text-[13px] leading-relaxed text-[var(--ink-secondary)]">
          Every {plural(kind)} gets its first answer after one day. It's updated every day and final after {waited(days)}.{learning.length > 0 && ` ClipCutter is still learning what's usual after ${afterDays(learning)}.`}
        </p>
      )}

      {uploads.length === 0 ? <p className="py-16 text-center text-[14px] text-[var(--ink-secondary)]">No {PLURAL[kind]} in the last three weeks.</p> : (
        <div className="mt-5 overflow-x-auto">
          <table className="w-full min-w-[1010px] text-[13px] tabular-nums">
            <thead>
              <tr className="border-b border-[var(--border)] text-right text-[12px] text-[var(--ink-muted)]">
                <th className="py-1.5 text-left font-medium">Upload</th><th className="pl-4 text-left font-medium">First week</th><th className="pl-3 font-medium">Views now</th><th className="pl-3 font-medium">Last 24 hours</th>
                {data.ages.map((a) => <th key={a} className="whitespace-nowrap pl-3 font-medium">Day {a}</th>)}
                <th className="pl-5 font-medium">Next to your usual</th>
              </tr>
            </thead>
            <tbody>
              {uploads.map((u) => (
                <tr key={u.id} className="border-b border-[var(--border)] text-right last:border-0">
                  <td className="max-w-[270px] py-2.5 text-left">
                    <p className="truncate text-[14px] font-medium" title={u.title}>{u.title}</p>
                    <p className="mt-0.5 flex items-center gap-2 text-[12px] text-[var(--ink-secondary)]">{u.label && <Label ticker={u.label} />}{ageOf(u.age)}{u.saved && <Tip text="YouTube's public list only has your 15 newest of each kind, so this one's views are from your last export." className="cursor-help underline decoration-dotted underline-offset-2">from your export</Tip>}</p>
                  </td>
                  <td className="pl-4"><Curve line={u.line} most={most} /></td>
                  <td className="pl-3 text-[14px] font-semibold">{count(u.views)}</td>
                  <td className="pl-3">{u.day === null ? <None /> : `+${count(Math.max(0, u.day))}`}</td>
                  {data.ages.map((a) => <td key={a} className="pl-3"><Day n={u.marks[a]} times={u.daily[a]} a={a} usual={usual[a]} kind={kind} /></td>)}
                  <td className="pl-5"><Against u={u} kind={kind} days={days} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {kind === 'Short' && <p className="mt-3 text-[13px] text-[var(--ink-secondary)]">Only YouTube's numbers, without Instagram and TikTok.</p>}
    </>
  )
}

const None = () => <span className="text-[var(--ink-muted)]">–</span>

const TONE = { ahead: 'text-[var(--ok)]', behind: 'text-[var(--warn)]', usual: '' }
const SAYS = { ahead: 'Ahead', behind: 'Behind', usual: 'About as usual' }

/** The views an upload had after so many days, and how that compares. */
function Day({ n, times, a, usual, kind }) {
  if (n === null) return <None />
  return (
    <Tip focusable={false} text={`${count(n)} views after ${a} ${a === 1 ? 'day' : 'days'}.${usual ? ` Your usual ${plural(kind)} has about ${count(usual.usual)} by then.` : ''}`}>
      <span className="block text-right">{short(n)}{times !== undefined && <span className={`block text-[12px] ${TONE[howItGoes(times)] || 'text-[var(--ink-secondary)]'}`}>{times.toFixed(1)}x</span>}</span>
    </Tip>
  )
}

function Against({ u, kind, days }) {
  const a = u.against
  if (!a) {
    const hours = Math.max(1, Math.ceil((1 - u.age) * 24))
    return u.age < 1
      ? <span className="whitespace-nowrap text-[12px] text-[var(--ink-secondary)]">First answer in {hours} {hours === 1 ? 'hour' : 'hours'}</span>
      : <Tip text={`ClipCutter can't say yet what's usual at this age. It gets compared as soon as it can, at the latest after ${waited(days)}.`}><span className="text-[var(--ink-muted)]">Not yet</span></Tip>
  }
  const how = howItGoes(a.times)
  const why = !a.days ? `Your usual ${plural(kind)} ends up at ${count(a.usual)} views. That's the middle of ${a.of} others.`
    : a.end ? `Your usual ${plural(kind)} ends up at ${count(a.end)} views, the middle of ${a.of} others${a.share < 0.995 ? `, and has ${Math.round(a.share * 100)}% of that after ${a.days} ${a.days === 1 ? 'day' : 'days'}` : ''}.`
      : `Your usual ${plural(kind)} has ${count(a.usual)} views after ${a.days} ${a.days === 1 ? 'day' : 'days'}. That's the middle of ${a.of} others.`
  return (
    <Tip text={why}>
      <span className="block whitespace-nowrap text-right"><b className={`text-[14px] font-semibold ${TONE[how]}`}>{SAYS[how]}</b> <span className="text-[14px]">{a.times.toFixed(1)}x</span>
        <span className="block text-[12px] text-[var(--ink-secondary)]">{u.final ? 'Final' : a.days ? `So far, after ${a.days} ${a.days === 1 ? 'day' : 'days'}` : 'So far'}</span></span>
    </Tip>
  )
}

/** The first week's views as a small line, all on the same scale. */
function Curve({ line, most }) {
  const W = 110, H = 26
  const points = line.filter(([d]) => d <= FIRST).map(([d, n]) => [2 + (d / FIRST) * (W - 4), H - 3 - (n / most) * (H - 6)])
  if (!points.length) return <None />
  const [x, y] = points[points.length - 1]
  return (
    <svg width={W} height={H} aria-hidden="true" className="block">
      <line x1="0" x2={W} y1={H - 1} y2={H - 1} stroke="var(--border)" />
      {points.length > 1 && <polyline points={points.map((p) => p.join(',')).join(' ')} fill="none" stroke="var(--chart-1)" strokeWidth="2" strokeLinejoin="round" strokeLinecap="round" />}
      <circle cx={x} cy={y} r="2.5" fill="var(--chart-1)" />
    </svg>
  )
}

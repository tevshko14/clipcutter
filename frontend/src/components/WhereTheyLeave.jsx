import React, { useCallback, useEffect, useState } from 'react'
import { ChevronDown, ExternalLink, Loader2, RefreshCw } from 'lucide-react'
import { toast } from 'sonner'
import { api } from '@/lib/api'
import { PLURAL, TYPES, curvePath, day, length, many, part, plural } from '@/lib/channel'
import { Label } from '@/components/ChannelLabel'
import { OpeningChart, OverNote } from '@/components/OpeningMarks'
import { Button, Input, SegmentedControl, ToggleSwitch } from '@/components/ui/primitives'

const go = (url) => void api('POST', '/api/open-url', { url })
const spot = (sec) => (sec >= 60 ? `${sec / 60} minutes` : `${sec} seconds`)

/** Who is still watching at every moment of each upload, next to the usual one, and where clearly more left. */
export function WhereTheyLeave() {
  const [kind, setKind] = useState('Video')
  const [data, setData] = useState(null)
  const [error, setError] = useState('')
  const load = useCallback(async () => {
    const d = await api('GET', `/api/channel/leave?kind=${kind}`)
    if (d.error) setError(d.error)
    else { setData({ ...d, kind }); setError('') }
  }, [kind])
  useEffect(() => { void load() }, [load])
  const moving = data && (data.login.waiting || data.work.of > 0)
  useEffect(() => {
    if (!moving) return undefined
    const t = setInterval(load, 2000)
    return () => clearInterval(t)
  }, [moving, load])

  if (error) return <p className="py-20 text-center text-[14px] text-[var(--ink-secondary)]">{error}</p>
  if (!data) return <div className="flex justify-center py-20"><Loader2 className="h-5 w-5 animate-spin text-[var(--ink-muted)]" /></div>
  if (!data.login.connected && !data.uploads.length) return <Connect login={data.login} problem={data.work.kind === 'login' ? data.work.error : ''} load={load} />
  return (
    <>
      <div className="mt-6"><SegmentedControl value={kind} onChange={setKind} options={TYPES.map((t) => ({ value: t, label: PLURAL[t] }))} /></div>
      {data.kind === kind && <Curves data={data} kind={kind} load={load} />}
    </>
  )
}

function Curves({ data, kind, load }) {
  const { uploads, work, login } = data
  const one = plural(kind)
  const tall = Math.min(1.5, Math.max(1, ...uploads.flatMap((u) => u.curve)))
  const later = data.missing - data.young
  const [marks, setMarks] = useState(() => localStorage.getItem('cc_opening_marks') !== 'off')
  const known = uploads.some((u) => u.opening)
  const flip = (on) => { setMarks(on); localStorage.setItem('cc_opening_marks', on ? 'on' : 'off') }
  return (
    <>
      <h2 className="mt-5 text-[26px] font-semibold leading-tight tracking-[-0.025em]">
        {data.start !== null ? `Your usual ${one} still has ${part(data.start)} of its viewers after ${spot(data.mark)}` : `Where viewers leave your ${one}s`}
      </h2>
      <p className="mt-2 max-w-[82ch] text-[14px] leading-relaxed text-[var(--ink-secondary)]">
        {data.half !== null && `Halfway through it's ${part(data.half)}. `}
        {data.beside !== null && `At most moments your ${one}s hold on to viewers better than ${part(data.beside)} of YouTube videos that are as long. `}
        {data.usual === null && `It takes ${data.enough} ${one}s to know what's usual, and ${uploads.length} ${uploads.length === 1 ? 'has' : 'have'} a curve so far. `}
        {data.young > 0 && `${many(data.young, `newer ${one}`)} ${data.young > 1 ? 'are' : 'is'} missing, because YouTube needs about three days. `}
        {later > 0 && work.of === 0 && `YouTube has no curve for ${later} others yet. `}
        {kind === 'Livestream' && 'YouTube measures in 100 steps, so a moment in a two-hour livestream is right to about a minute.'}
      </p>
      <Reading data={data} load={load} />
      {(!login.connected || work.kind === 'login') && <Connect login={login} problem={work.error} load={load} again />}

      {uploads.length > 0 && (
        <>
          {marks && data.over && <OverNote over={data.over} />}
          <p className="mt-5 flex items-center gap-5 text-[12px] text-[var(--ink-secondary)]">
            <span className="flex items-center gap-1.5"><svg width="18" height="4" aria-hidden="true"><line x1="0" x2="18" y1="2" y2="2" stroke="var(--chart-1)" strokeWidth="2" /></svg>This {one}</span>
            {data.usual && <span className="flex items-center gap-1.5"><svg width="18" height="4" aria-hidden="true"><line x1="0" x2="18" y1="2" y2="2" stroke="var(--ink-muted)" strokeWidth="1.5" strokeDasharray="3 3" /></svg>Your usual {one}</span>}
            {data.usual && <span className="flex items-center gap-1.5"><i className="h-2 w-2 rounded-full bg-[var(--warn)]" />Lost more than usual</span>}
            {marks && known && <span className="flex items-center gap-1.5"><i className="h-3 w-2 bg-[var(--ink-muted)] opacity-35" />"Let's get into the news" and the subscribe line</span>}
            {known && <span className="ml-auto"><ToggleSwitch checked={marks} onCheckedChange={flip} label="Opening moments" /></span>}
          </p>
          <div className="mt-1 overflow-x-auto">
            <table className="w-full min-w-[760px] text-[13px] tabular-nums">
              <thead>
                <tr className="border-b border-[var(--border)] text-right text-[12px] text-[var(--ink-muted)]">
                  <th className="py-1.5 text-left font-medium">{kind}</th><th className="pl-4 text-left font-medium">Still watching</th><th className="pl-4 font-medium">After {spot(data.mark)}</th><th className="pl-4 font-medium">Halfway</th><th className="pl-6 text-left font-medium">Where you lost more than usual</th>
                </tr>
              </thead>
              <tbody>{uploads.map((u) => <Row key={u.id} u={marks ? u : { ...u, opening: undefined }} tall={tall} />)}</tbody>
            </table>
          </div>
        </>
      )}
    </>
  )
}

/** What is being read, when it last was, and what stood in the way. */
function Reading({ data, load }) {
  const { work, login, read } = data
  async function again() {
    const d = await api('POST', '/api/channel/leave', {})
    if (d.error) toast.error(d.error)
    setTimeout(load, 700)
  }
  async function out() {
    const d = await api('DELETE', '/api/youtube/login')
    if (d.error) toast.error(d.error)
    else toast('ClipCutter is signed out of YouTube', { description: 'What it already read stays here, and nothing new comes in.' })
    void load()
  }
  if (!login.connected) return null
  if (work.of > 0) return <p className="mt-2 flex items-center gap-2 text-[13px] text-[var(--ink-secondary)]"><Loader2 className="h-3.5 w-3.5 animate-spin" />Reading from YouTube, {work.done} of {work.of}</p>
  return (
    <p className="mt-2 flex flex-wrap items-center gap-x-2 text-[13px] text-[var(--ink-secondary)]">
      {work.error ? <span className="text-[var(--warn)]">{work.error}</span> : read ? `Last read ${new Date(read * 1000).toLocaleString('en-US', { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' })}. New ones come in by themselves.` : 'Reading starts in a moment.'}
      <Button size="xs" variant="ghost" onClick={again}><RefreshCw className="h-3.5 w-3.5" />Read now</Button>
      <Button size="xs" variant="ghost" onClick={out}>Sign out</Button>
    </p>
  )
}

function Row({ u, tall }) {
  const [open, setOpen] = useState(false)
  const link = (sec) => `https://www.youtube.com/watch?v=${u.id}&t=${Math.max(0, sec - 5)}s` // a little before, to see what happened
  const next = (n, usual) => <>{n === null ? '–' : <b className="text-[14px] font-semibold">{part(n)}</b>}{n !== null && usual !== null && <span className="block whitespace-nowrap text-[12px] text-[var(--ink-secondary)]">usually {part(usual)}</span>}</>
  const wide = open && u.opening
  return (
    <>
    <tr className={`text-right align-middle ${wide ? '' : 'border-b border-[var(--border)] last:border-0'}`}>
      <td className="max-w-[270px] py-2.5 text-left">
        <p className="line-clamp-2 text-[14px] font-medium leading-snug">{u.title}</p>
        <p className="mt-1 flex flex-wrap items-center gap-x-2 gap-y-1 text-[12px] text-[var(--ink-secondary)]"><span className="shrink-0"><Label ticker={u.label} /></span><span className="whitespace-nowrap">{day(u.date)}, {length(u.sec)}</span></p>
        {u.opening && <button type="button" aria-expanded={!!wide} onClick={() => setOpen(!open)} className="mt-1 flex cursor-pointer items-center gap-1 text-[12px] font-medium hover:underline">The opening<ChevronDown className={`h-3.5 w-3.5 transition-transform ${wide ? 'rotate-180' : ''}`} /></button>}
      </td>
      <td className="pl-4"><Curve u={u} tall={tall} /></td>
      <td className="pl-4">{next(u.start, u.start_usual)}</td>
      <td className="pl-4">{next(u.half, u.half_usual)}</td>
      <td className="py-2.5 pl-6 text-left">
        {u.drops.map((m) => (
          <button key={m.i} type="button" onClick={() => go(link(m.sec))} className="group flex w-full cursor-pointer items-center gap-2 rounded-[6px] py-0.5 text-left hover:underline">
            <b className="w-[52px] font-semibold">{length(m.sec)}</b><span className="whitespace-nowrap">Lost {part(m.lost)}, usually {part(m.usual)}</span><ExternalLink className="h-3 w-3 opacity-0 group-hover:opacity-100 group-focus-visible:opacity-100" />
          </button>
        ))}
        {u.again.map((m) => (
          <button key={m.i} type="button" onClick={() => go(link(m.sec))} className="group flex w-full cursor-pointer items-center gap-2 rounded-[6px] py-0.5 text-left text-[var(--ok)] hover:underline">
            <b className="w-[52px] font-semibold">{length(m.sec)}</b><span className="whitespace-nowrap">Watched again or skipped to</span><ExternalLink className="h-3 w-3 opacity-0 group-hover:opacity-100 group-focus-visible:opacity-100" />
          </button>
        ))}
        {!u.drops.length && !u.again.length && <span className="text-[var(--ink-secondary)]">{u.usual ? 'Nowhere in particular' : '–'}</span>}
      </td>
    </tr>
    {wide && <tr className="border-b border-[var(--border)] last:border-0"><td colSpan={5} className="pb-5 pt-1"><OpeningChart opening={u.opening} go={(sec) => go(link(sec))} /></td></tr>}
    </>
  )
}

const H = 64
const ROOMY = '(min-width: 1200px)'

/** The curve gives way in a small window, so the moments next to it stay in view. */
function useCurveWidth() {
  const [roomy, setRoomy] = useState(() => window.matchMedia(ROOMY).matches)
  useEffect(() => {
    const m = window.matchMedia(ROOMY), look = () => setRoomy(m.matches)
    m.addEventListener('change', look)
    return () => m.removeEventListener('change', look)
  }, [])
  return roomy ? 300 : 170
}

/** Who is still watching, from start to end. Point at it to read any moment. */
function Curve({ u, tall }) {
  const [on, setOn] = useState(null)
  const W = useCurveWidth()
  const x = (i) => ((i + 0.5) / u.curve.length) * W, y = (n) => H - 2 - (Math.min(n, tall) / tall) * (H - 6)
  const [over, story] = ['over', 'story'].map((k) => u.opening?.marks.find((m) => m.key === k))
  const move = (e) => {
    const r = e.currentTarget.getBoundingClientRect()
    setOn(Math.max(0, Math.min(u.curve.length - 1, Math.floor(((e.clientX - r.left) / r.width) * u.curve.length))))
  }
  return (
    <div className="relative" style={{ width: W }}>
      <svg width={W} height={H} role="img" aria-label={`Still watching: ${part(u.curve[0])} at the start, ${part(u.half)} halfway, ${part(u.curve[u.curve.length - 1])} at the end`} className="block" onMouseMove={move} onMouseLeave={() => setOn(null)}>
        <line x1="0" x2={W} y1={H - 1} y2={H - 1} stroke="var(--border)" />
        {over && story && <rect x={(over.sec / u.sec) * W} width={Math.max(3, ((story.sec - over.sec) / u.sec) * W)} y="0" height={H - 1} fill="var(--ink-muted)" opacity="0.35" />}
        {u.usual && <path d={curvePath(u.usual, x, y)} fill="none" stroke="var(--ink-muted)" strokeWidth="1.5" strokeDasharray="3 3" />}
        <path d={curvePath(u.curve, x, y)} fill="none" stroke="var(--chart-1)" strokeWidth="2" strokeLinejoin="round" />
        {u.drops.map((m) => <circle key={m.i} cx={x(m.i)} cy={y(u.curve[m.i])} r="4" fill="var(--warn)" stroke="var(--surface)" strokeWidth="1.5" />)}
        {on !== null && <line x1={x(on)} x2={x(on)} y1="0" y2={H} stroke="var(--ink-muted)" />}
      </svg>
      {on !== null && (
        <span className="pointer-events-none absolute bottom-full z-10 mb-1 -translate-x-1/2 whitespace-nowrap rounded-[8px] border border-[var(--border-strong)] bg-[var(--surface)] px-2 py-1 text-[12px] shadow-md" style={{ left: x(on) }}>
          {length(Math.round((on * u.sec) / u.curve.length))}: {part(u.curve[on])}{u.usual && `, usually ${part(u.usual[on])}`}
        </span>
      )}
    </div>
  )
}

/** The one-time setup, or just the sign-in when the setup is done. */
export function Connect({ login, problem, load, again = false }) {
  const [id, setId] = useState('')
  const [secret, setSecret] = useState('')
  const [fresh, setFresh] = useState(false) // he wants to enter another ID
  const [busy, setBusy] = useState(false)
  const ask = !login.app || fresh
  async function sign() {
    setBusy(true)
    const d = await api('POST', '/api/youtube/login', ask ? { client_id: id, client_secret: secret } : {})
    setBusy(false)
    if (d.error) { toast.error(d.error); return }
    setSecret('')
    setFresh(false)
    void load()
  }
  const wrong = login.error || problem
  return (
    <section className={again ? 'mt-5' : 'mt-6'}>
      {!again && (
        <>
          <h2 className="text-[26px] font-semibold leading-tight tracking-[-0.025em]">See where viewers leave</h2>
          <p className="mt-2 max-w-[76ch] text-[14px] leading-relaxed text-[var(--ink-secondary)]">
            Only you can see who is still watching at each moment, so YouTube asks for your sign-in, once. It opens in your browser and ClipCutter never sees your password. It can read your numbers, and can't post, change or delete anything.
          </p>
        </>
      )}
      {wrong && <p className="mt-3 max-w-[76ch] text-[14px] text-[var(--warn)]">{wrong}</p>}
      {ask && (
        <>
          <ol className="mt-5 grid max-w-[76ch] gap-3 text-[14px] leading-relaxed">
            <Step n={1}><Out url="https://console.cloud.google.com/auth/overview/personal">Open Google's page for personal apps</Out> with the Google account that owns your channel. Pick <b className="font-semibold">Desktop app</b> as the type and continue.</Step>
            <Step n={2}>Google shows a <b className="font-semibold">client ID</b> and a <b className="font-semibold">client secret</b>. Copy both in here. Google shows the secret only once.</Step>
            <Step n={3}>
              For that same project, switch on these three, each with the blue button on its page: <Out url="https://console.cloud.google.com/apis/library/youtubeanalytics.googleapis.com">YouTube Analytics API</Out>, <Out url="https://console.cloud.google.com/apis/library/youtubereporting.googleapis.com">YouTube Reporting API</Out> and <Out url="https://console.cloud.google.com/apis/library/youtube.googleapis.com">YouTube Data API v3</Out>.
            </Step>
            <Step n={4}>Sign in below and tick every box on Google's page. They only allow reading.</Step>
          </ol>
          <div className="mt-5 grid max-w-[560px] gap-3">
            <label className="grid gap-1 text-[13px] font-medium">Client ID<Input value={id} onChange={(e) => setId(e.target.value)} placeholder="…apps.googleusercontent.com" autoComplete="off" spellCheck={false} /></label>
            <label className="grid gap-1 text-[13px] font-medium">Client secret<Input type="password" value={secret} onChange={(e) => setSecret(e.target.value)} autoComplete="off" /></label>
          </div>
        </>
      )}
      <div className="mt-5 flex flex-wrap items-center gap-3">
        <Button variant="primary" disabled={busy || (ask && (!id.trim() || !secret.trim()))} onClick={sign}>{login.waiting ? 'Open the sign-in again' : 'Sign in with Google'}</Button>
        {login.waiting && <span className="flex items-center gap-2 text-[13px] text-[var(--ink-secondary)]"><Loader2 className="h-3.5 w-3.5 animate-spin" />Finish signing in in your browser</span>}
        {login.app && !fresh && <Button size="sm" variant="ghost" onClick={() => setFresh(true)}>Use another client ID</Button>}
      </div>
    </section>
  )
}

const Step = ({ n, children }) => <li className="flex gap-3"><b className="w-4 shrink-0 font-semibold text-[var(--ink-muted)]">{n}</b><span>{children}</span></li>
const Out = ({ url, children }) => <button type="button" onClick={() => go(url)} className="cursor-pointer font-medium text-[var(--ink)] underline underline-offset-2">{children}</button>

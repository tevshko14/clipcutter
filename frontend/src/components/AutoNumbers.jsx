import React, { useCallback, useEffect, useRef, useState } from 'react'
import { Check, ChevronDown, Loader2, RefreshCw } from 'lucide-react'
import { toast } from 'sonner'
import { api } from '@/lib/api'
import { cn } from '@/lib/utils'
import { count, day, many, money, percent } from '@/lib/channel'
import { Connect } from '@/components/WhereTheyLeave'
import { Button } from '@/components/ui/primitives'

const NUMBERS = [['views', 'Views', count], ['watch', 'Watch hours', (n) => n.toFixed(1)], ['subs', 'Subscribers', count], ['rev', 'Revenue', money], ['imp', 'Impressions', count], ['ctr', 'Click rate', percent]]

/** The numbers straight from YouTube: how far that is, how they compare with his export, and the button to use them. */
export function AutoNumbers({ act, onRead }) {
  const [data, setData] = useState(null)
  const [setup, setSetup] = useState(false)
  const [busy, setBusy] = useState(false)
  const load = useCallback(async () => {
    const d = await api('GET', '/api/channel/auto')
    if (!d.error) setData(d.auto)
  }, [])
  useEffect(() => { void load() }, [load])
  const moving = data && (data.login.waiting || data.work.busy)
  useEffect(() => {
    if (!moving) return undefined
    const t = setInterval(load, 2000)
    return () => clearInterval(t)
  }, [moving, load])

  const was = useRef(false)
  const reading = Boolean(data?.work.busy)
  useEffect(() => {
    if (was.current && !reading) onRead() // new videos may wait now
    was.current = reading
  }, [reading, onRead])

  async function go(method, body) {
    setBusy(true)
    const d = await act(method, '/api/channel/auto', body)
    setBusy(false)
    if (d) setData(d.auto)
    return d
  }
  async function stop() {
    if (await go('DELETE')) { toast('Your numbers only change with an export now'); void load() }
  }

  if (!data) return null
  const { login, step, match, work } = data
  if (!login.connected) {
    return (
      <Block title="Get these numbers without an export" action={!setup && <Button size="sm" onClick={() => setSetup(true)}>{login.app ? 'Sign in' : 'Set it up'}</Button>}
        text="ClipCutter can read them from YouTube every day with your own sign-in. It compares them with your last export before it uses any, and new videos still wait here for your OK.">
        {(setup || login.waiting || work.kind === 'login') && <Connect login={login} problem={work.kind === 'login' ? work.error : ''} load={load} again />}
      </Block>
    )
  }
  const from = data.at && day(data.at), refused = work.kind === 'login'
  const says = !data.money
    ? ['Revenue is missing from your sign-in', "The box for revenue wasn't ticked on Google's page. Sign out under Insights, Where they leave, then sign in again and tick every box."]
    : {
        export: ['Add one export first', "ClipCutter compares YouTube's numbers with it before it uses any."],
        wait: [`Waiting for YouTube to reach ${from}`, `YouTube finishes counting two or three days later${data.last ? ` and is at ${day(data.last)} now` : ''}. Then ClipCutter compares every number with your export of ${from}.`],
        again: [`Next, ClipCutter compares every number with your export of ${from}`, 'It does that by itself within six hours, or when you press Read now.'],
        reach: ['Impressions and click rate are on their way', 'YouTube makes those reports from the first sign-in on, and needs a day or two to send the last 30 days.'],
        differs: [`Some numbers don't match your export of ${from}`, "So ClipCutter doesn't use them, and your saved numbers stay as they are."],
        ready: [`YouTube's numbers match your export of ${from}`, 'Use them and you see every change here first. Nothing is saved until you press Save, and from then on they stay up to date.'],
        check: ["The first numbers from YouTube wait for you", 'Look through them and press Save. From then on they stay up to date.'],
        on: ['Your numbers update by themselves', `They're complete through ${data.through ? day(data.through) : 'the last export'}. New videos wait here for your OK.`],
      }[step]
  return (
    <Block title={says[0]} text={says[1]} good={data.money && (step === 'on' || step === 'ready')}
      action={data.money && step === 'ready' && <Button variant="primary" size="sm" disabled={busy || work.busy} onClick={() => go('POST', { use: true })}>{busy && <Loader2 className="h-3.5 w-3.5 animate-spin" />}{busy ? 'Reading from YouTube' : 'Use them'}</Button>}>
      {data.gap && <p className="mt-2 text-[14px] text-[var(--warn)]">A day of impressions is missing at YouTube, so the numbers stop there. If it doesn't come in, add an export and they go on from that.</p>}
      {refused && <Connect login={login} problem={work.error} load={load} again />}
      {match && <Match match={match} open={step === 'differs'} />}
      <p className="mt-2 flex flex-wrap items-center gap-x-2 text-[13px] text-[var(--ink-secondary)]">
        {work.busy ? <span className="flex items-center gap-2"><Loader2 className="h-3.5 w-3.5 animate-spin" />Reading from YouTube</span>
          : work.error && !refused ? <span className="text-[var(--warn)]">{work.error}</span>
            : data.read && `Last read ${new Date(data.read * 1000).toLocaleString('en-US', { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' })}`}
        {!work.busy && !busy && <Button size="xs" variant="ghost" onClick={async () => { await go('POST', {}); setTimeout(load, 700) }}><RefreshCw className="h-3.5 w-3.5" />Read now</Button>}
        {step === 'on' && !busy && <Button size="xs" variant="ghost" onClick={stop}>Go back to exports</Button>}
      </p>
    </Block>
  )
}

function Block({ title, text, good, action, children }) {
  return (
    <section className="mb-8 border-b border-[var(--border)] pb-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="max-w-[62ch]">
          <h2 className="flex items-center gap-2 text-[17px] font-semibold tracking-[-0.015em]">{good && <Check className="h-4 w-4 shrink-0 text-[var(--ok)]" />}{title}</h2>
          <p className="mt-1 text-[14px] leading-relaxed text-[var(--ink-secondary)]">{text}</p>
        </div>
        {action}
      </div>
      {children}
    </section>
  )
}

/** Every kind of number next to the export, with the ones that are furthest off. */
function Match({ match, open: first }) {
  const [open, setOpen] = useState(first)
  const off = NUMBERS.some(([key]) => match.of[key].off.length)
  return (
    <div className="mt-3">
      <button type="button" aria-expanded={open} onClick={() => setOpen(!open)} className="flex cursor-pointer items-center gap-1.5 py-1 text-left text-[14px] font-medium hover:text-[var(--ink-secondary)]">
        How the {many(match.videos, 'video')} in that export compare<ChevronDown className={cn('h-4 w-4 text-[var(--ink-muted)] transition-transform', open && 'rotate-180')} />
      </button>
      {open && (
        <table className={cn('mt-1 text-[13px] tabular-nums', off ? 'w-full' : 'w-[320px]')}>
          <thead><tr className="border-b border-[var(--border)] text-left text-[12px] text-[var(--ink-muted)]"><th className="py-1.5 font-medium">Number</th><th className="pr-6 text-right font-medium">Match</th><th className="font-medium">{off && 'Furthest off'}</th></tr></thead>
          <tbody>
            {NUMBERS.map(([key, name, show]) => {
              const m = match.of[key], far = m.off[0]
              return (
                <tr key={key} className="border-b border-[var(--border)] align-top last:border-0">
                  <td className="whitespace-nowrap py-2 pr-4">{name}</td>
                  <td className={cn('whitespace-nowrap py-2 pr-6 text-right font-medium', !m.ok && 'text-[var(--warn)]')}>{m.of ? `${count(m.right)} of ${count(m.of)}` : 'None yet'}</td>
                  <td className="py-2 text-[var(--ink-secondary)]">{far && <>{far.title}: <span className="whitespace-nowrap">{show(far.his)} in your export, {show(far.ours)} from YouTube</span></>}</td>
                </tr>
              )
            })}
          </tbody>
        </table>
      )}
    </div>
  )
}

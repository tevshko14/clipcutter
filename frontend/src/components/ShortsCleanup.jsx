import React, { useCallback, useEffect, useRef, useState } from 'react'
import { AlertTriangle, ArrowLeft, ArrowRight, ChevronDown, Loader2, Sparkles } from 'lucide-react'
import { toast } from 'sonner'
import { api } from '@/lib/api'
import { cn } from '@/lib/utils'
import { madeOn } from '@/lib/shortReview'
import { answerOf, answersFor, graphicsAfter, longGap, openQuestions, payload, runText, shownChanges, timeText, totals, why } from '@/lib/shortCleanup'
import { Button } from './ui/primitives'

const clock = (s) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}`
const plural = (n, one, many = `${one}s`) => `${n} ${n === 1 ? one : many}`

/** The clean-up list and how a run is going. `onMade` runs whenever a Short got its new version. */
export function useShortsCleanup(onMade) {
  const [state, setState] = useState({ shorts: [], run: null, waiting: [] })
  const seen = useRef(0)
  const told = useRef(new Set())
  const made = useRef(onMade)
  made.current = onMade

  const load = useCallback(async (progressOnly = false) => {
    const res = await api('GET', `/api/shorts/cleanup${progressOnly ? '?progress=1' : ''}`)
    if (!res?.ok) return
    setState((s) => ({ shorts: res.shorts || s.shorts, run: res.run, waiting: res.waiting }))
    const count = res.run.done.length + res.run.failed.length + res.run.skipped.length
    if (count > seen.current) {
      const fresh = res.run.done.filter((id) => !told.current.has(id))
      fresh.forEach((id) => told.current.add(id))
      made.current(fresh)
    }
    seen.current = count
    return res
  }, [])

  useEffect(() => { void load() }, [load])
  const running = !!state.run?.running
  const was = useRef(false)
  useEffect(() => {
    if (was.current && !running) {
      void load()
      const { done, failed, skipped } = state.run
      toast.success(`${plural(done.length, 'Short')} cleaned up`, {
        description: [failed.length && `${failed.length} couldn't be made and kept the old video`, skipped.length && `${skipped.length} changed since you saw the list`].filter(Boolean).join('. ') || 'Watch the new versions, then keep them or go back.',
      })
    }
    was.current = running
    if (!running) return undefined
    const timer = setInterval(() => void load(true), 3000)
    return () => clearInterval(timer)
  }, [running]) // eslint-disable-line react-hooks/exhaustive-deps

  const start = async (shorts) => {
    const res = await api('POST', '/api/shorts/cleanup', { shorts })
    if (res?.error) { toast.error(res.error); return false }
    seen.current = 0
    told.current = new Set()
    setState((s) => ({ ...s, run: res.run }))
    return true
  }
  const stop = async () => {
    const res = await api('POST', '/api/shorts/cleanup', { stop: true })
    if (res?.run) setState((s) => ({ ...s, run: res.run }))
  }
  return { ...state, running, load, start, stop }
}

/** Above the list in Review: what can be cleaned up, or how the run is going. */
export function CleanupCard({ cleanup, titleOf, onOpen }) {
  const { run, running, shorts } = cleanup
  if (running) {
    const { at, all } = runText(run)
    return (
      <div role="status" className="space-y-1.5 border-b border-[var(--border)] p-3 text-[13px]">
        <div className="flex items-center justify-between gap-2">
          <span className="font-medium">Cleaning up {at} of {all}</span>
          <Button size="sm" variant="ghost" disabled={run.stop} onClick={cleanup.stop}>{run.stop ? 'Stopping' : 'Stop'}</Button>
        </div>
        <div className="h-1.5 overflow-hidden rounded-full bg-[var(--surface-active)]"><div className="h-full bg-[var(--ink)] transition-all" style={{ width: `${Math.max(3, ((at - 1) / all) * 100)}%` }} /></div>
        <p className="truncate text-[var(--ink-secondary)]">{run.stop ? 'Stops after this one.' : titleOf(run.now)}</p>
      </div>
    )
  }
  if (!shorts.length) return null
  return (
    <button type="button" onClick={onOpen} className="flex w-full cursor-pointer items-center gap-2.5 border-b border-[var(--border)] px-3.5 py-3 text-left text-[13px] hover:bg-[var(--surface-hover)]">
      <Sparkles className="h-4 w-4 shrink-0 text-[var(--ink-secondary)]" />
      <span className="min-w-0 flex-1"><span className="block font-medium">Clean up {plural(shorts.length, 'Short')}</span><span className="block text-[var(--ink-secondary)]">Made-up numbers and quotes</span></span>
      <ArrowRight className="h-4 w-4 shrink-0 text-[var(--ink-muted)]" />
    </button>
  )
}

function Change({ change, pick, onPick, disabled }) {
  const answer = answerOf(change, pick)
  const gone = answer === 'off'
  const changed = answer === 'fix' && (change.kind === 'words' || change.kind === 'trim')
  return (
    <li className="space-y-2 border-t border-[var(--border)] px-4 py-3" data-change={change.id}>
      <div className="flex gap-3 text-[13px]">
        <span className="w-9 shrink-0 tabular-nums text-[var(--ink-muted)]">{clock(change.start)}</span>
        <div className="min-w-0 flex-1 space-y-1">
          <p className={cn('break-words', (gone || changed) && 'text-[var(--ink-muted)] line-through decoration-[var(--ink-muted)]')}>{change.was}</p>
          {changed && <p className="break-words font-medium text-[var(--ink)]">{change.now}</p>}
          {gone && <p className="font-medium text-[var(--ink)]">You on camera</p>}
          <p className="text-[var(--ink-secondary)]">{why(change)}</p>
        </div>
      </div>
      <div className="flex flex-wrap gap-1.5 pl-12">
        {answersFor(change).map((a) => (
          <Button key={a.value} size="sm" disabled={disabled} aria-pressed={answer === a.value} onClick={() => onPick(a.value)}
            className={cn(answer === a.value && 'border-[var(--ink-secondary)] bg-[var(--surface-active)] text-[var(--ink)]')}>{a.label}</Button>
        ))}
      </div>
    </li>
  )
}

/** Every fix, before anything is touched. */
export default function ShortsCleanup({ cleanup, editedMap = {}, minutesEach, onBack }) {
  // The ones that ask him something come first.
  const shorts = [...cleanup.shorts].sort((a, b) => openQuestions(b) - openQuestions(a))
  const [picks, setPicks] = useState({})
  const [skipped, setSkipped] = useState({})
  const [closed, setClosed] = useState({})
  const [starting, setStarting] = useState(false)
  const chosen = shorts.filter((s) => !skipped[s.id])
  const count = totals(chosen)
  const questions = chosen.reduce((n, s) => n + openQuestions(s, picks[s.id]), 0)
  const time = timeText(Math.max(1, Math.round(chosen.length * minutesEach)))

  const go = async () => {
    setStarting(true)
    const ok = await cleanup.start(payload(shorts, picks, skipped, editedMap))
    setStarting(false)
    if (ok) onBack()
  }

  return (
    <div className="flex min-h-0 flex-1 flex-col" data-shorts-cleanup>
      <div className="min-h-0 flex-1 overflow-y-auto p-5">
        <div className="mx-auto max-w-[860px] space-y-5">
          <div>
            <Button size="sm" variant="ghost" onClick={onBack} className="-ml-2 mb-2"><ArrowLeft className="h-4 w-4" />Back to Review</Button>
            <h2 className="text-[20px] font-semibold tracking-[-0.015em]">Clean up made-up numbers and quotes</h2>
            <p className="mt-1 max-w-[640px] text-[13px] leading-relaxed text-[var(--ink-secondary)]">
              These don't match what you said in the video or your script. Check the fixes, change any you don't agree with, then make them all at once. You keep the video you have now until you've watched the new one.
            </p>
            {shorts.length > 0 && (
              <p className="mt-3 text-[13px]">
                {[count.words && `${plural(count.words, 'quote')} in your own words`, count.trim && `${plural(count.trim, 'line')} taken off a card`, count.off && `${plural(count.off, 'card')} taken off`, count.check && `${count.check} to check`].filter(Boolean).join(' \u00B7 ')}
              </p>
            )}
          </div>
          {shorts.length > 1 && (
            <div className="flex items-center justify-between gap-3 text-[13px] text-[var(--ink-secondary)]">
              <span>{chosen.length} of {shorts.length} ticked</span>
              <Button size="sm" variant="ghost" disabled={starting} onClick={() => setSkipped(chosen.length ? Object.fromEntries(shorts.map((s) => [s.id, true])) : {})}>{chosen.length ? 'Untick all' : 'Tick all'}</Button>
            </div>
          )}
          {!shorts.length && <p className="py-10 text-center text-[13px] text-[var(--ink-secondary)]">Nothing to clean up.</p>}
          {shorts.map((s) => {
            const off = !!skipped[s.id], open = !closed[s.id] && !off, asks = openQuestions(s, picks[s.id])
            const left = graphicsAfter(s, picks[s.id]), gap = longGap(s, picks[s.id])
            return (
              <section key={s.id} aria-label={s.title} data-cleanup-short={s.id} className={cn('overflow-hidden rounded-[12px] border border-[var(--border)] bg-[var(--surface)]', off && 'opacity-60')}>
                <div className="flex items-center gap-3 px-4 py-3">
                  <input type="checkbox" checked={!off} onChange={(e) => setSkipped((m) => ({ ...m, [s.id]: !e.target.checked }))} aria-label={`Clean up ${s.title}`} className="h-4 w-4 shrink-0 cursor-pointer accent-emerald-500" />
                  <button type="button" aria-expanded={open} disabled={off} onClick={() => setClosed((m) => ({ ...m, [s.id]: open }))} className="flex min-w-0 flex-1 cursor-pointer items-center gap-3 text-left">
                    <span className="min-w-0 flex-1">
                      <span className="block truncate text-[14px] font-medium">{s.title}</span>
                      <span className="block text-[13px] text-[var(--ink-secondary)]">{[s.ticker, clock(s.seconds), madeOn(s), left === s.graphics ? `keeps all ${plural(s.graphics, 'graphic')}` : `${plural(s.graphics, 'graphic')}, ${left} after`].filter(Boolean).join(' \u00B7 ')}</span>
                    </span>
                    {asks > 0 && <span className="flex shrink-0 items-center gap-1.5 text-[13px]"><span className="h-1.5 w-1.5 rounded-full bg-amber-500" />{plural(asks, 'question')}</span>}
                    <ChevronDown className={cn('h-4 w-4 shrink-0 text-[var(--ink-muted)] transition-transform', open && 'rotate-180')} />
                  </button>
                </div>
                {open && gap > 0 && <p className="flex items-center gap-2 border-t border-[var(--border)] px-4 py-2.5 text-[13px]"><AlertTriangle className="h-4 w-4 shrink-0 text-amber-500" />This one will go {gap} seconds without a graphic.</p>}
                {open && (
                  <ul>
                    {shownChanges(s).map((c) => (
                      <Change key={c.id} change={c} pick={picks[s.id] || {}} disabled={starting} onPick={(value) => setPicks((m) => ({ ...m, [s.id]: { ...m[s.id], [c.id]: value } }))} />
                    ))}
                  </ul>
                )}
              </section>
            )
          })}
        </div>
      </div>
      {shorts.length > 0 && (
        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-[var(--border)] bg-[var(--surface)] px-5 py-3">
          <p className="text-[13px] text-[var(--ink-secondary)]">
            Takes {time}. You can keep working, and stop at any time.{questions > 0 && ` ${plural(questions, 'question')} not answered: without a yes, ${questions === 1 ? 'that card comes' : 'those cards come'} off.`}
          </p>
          <Button variant="primary" disabled={!chosen.length || starting} onClick={go}>{starting && <Loader2 className="h-4 w-4 animate-spin" />}Make {plural(chosen.length, 'new version')}</Button>
        </div>
      )}
    </div>
  )
}

import React, { useCallback, useEffect, useRef, useState } from 'react'
import { toast } from 'sonner'
import { Check, Loader2, Play, RotateCcw, X } from 'lucide-react'
import { PublishedSwitch, SourceLine } from './ShortSource'
import { api } from '@/lib/api'
import { cn } from '@/lib/utils'
import { madeOn } from '@/lib/shortReview'
import { nextPart } from '@/lib/ideaPreview'

const BTN = 'flex items-center justify-center gap-1.5 rounded-[8px] border border-[var(--border-strong)] bg-[var(--surface)] px-3 py-1.5 text-[13px] font-medium text-[var(--ink)] hover:bg-[var(--surface-hover)] cursor-pointer disabled:opacity-50'
const length = (s) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}`

/** Plays only the parts of the recording this idea would use. */
export function RecordingPreview({ idea }) {
  const ref = useRef(null)
  const part = useRef(0)
  const [on, setOn] = useState(false)
  const [failed, setFailed] = useState(false)
  if (failed) return <Frame>The recording can't be opened, so there is no preview. You can still read what you say.</Frame>
  if (!on) {
    return (
      <button type="button" onClick={() => setOn(true)} aria-label={`Play ${idea.title}`} className="block w-full cursor-pointer">
        <Frame><Play className="h-6 w-6" /><span>Play {length(idea.seconds)}</span></Frame>
      </button>
    )
  }
  if (idea.preview) {
    return <video controls autoPlay playsInline src={`/api/shorts/jobs/${idea.id}/draft-preview`} onError={() => setFailed(true)} className="aspect-video w-full rounded-[8px] bg-black" />
  }
  return (
    <video
      ref={ref} controls autoPlay playsInline preload="metadata"
      src={`/api/shorts/jobs/${idea.id}/source-video`}
      onError={() => setFailed(true)}
      onLoadedMetadata={() => { if (idea.segments[0]) ref.current.currentTime = idea.segments[0].start }}
      onTimeUpdate={() => {
        const v = ref.current
        if (v.paused || v.seeking) return
        const { at, to } = nextPart(idea.segments, v.currentTime, part.current)
        part.current = at
        if (to === 'end') { v.pause(); v.currentTime = idea.segments[0].start } else if (to !== null) v.currentTime = to
      }}
      className="aspect-video w-full rounded-[8px] bg-black"
    />
  )
}

function Frame({ children }) {
  return (
    <div className="flex aspect-video w-full flex-col items-center justify-center gap-1.5 rounded-[8px] border border-[var(--border)] bg-[var(--surface-subtle)] p-3 text-center text-[13px] text-[var(--ink-secondary)]">
      {children}
    </div>
  )
}

function IdeaCard({ idea, reasons, busy, onAnswer }) {
  const [saying, setSaying] = useState(false)
  const [note, setNote] = useState('')
  const [full, setFull] = useState(false)
  const passed = idea.stage === 'passed'
  return (
    <article data-idea={idea.id} className="surface-card grid gap-4 rounded-[12px] p-4 md:grid-cols-[300px_minmax(0,1fr)]">
      <RecordingPreview idea={idea} />
      <div className="min-w-0 space-y-2.5">
        <div>
          <h3 className="text-[16px] font-semibold leading-snug">{idea.title}</h3>
          <p className="mt-0.5 text-[13px] text-[var(--ink-muted)]">
            {[idea.ticker, length(idea.seconds), idea.score ? `AI score ${idea.score}` : '', madeOn(idea)].filter(Boolean).join(' · ')}
          </p>
          <SourceLine source={idea.source} places className="mt-1" />
        </div>
        {idea.draft_note && <p className="text-[13px] text-[var(--ink-muted)]">{idea.draft_note}</p>}
        {idea.take && <p className="text-[13px] text-[var(--ink-secondary)]"><span className="font-medium text-[var(--ink)]">The take: </span>{idea.take}</p>}
        <div className="space-y-1 text-[13px] text-[var(--ink-secondary)]">
          {full ? <p className="max-h-52 overflow-y-auto leading-relaxed">{idea.text}</p> : (
            <>
              {idea.opens && <p><span className="font-medium text-[var(--ink)]">Opens: </span>{idea.opens}</p>}
              {idea.ends && <p><span className="font-medium text-[var(--ink)]">Ends: </span>{idea.ends}</p>}
            </>
          )}
          {idea.text && <button type="button" onClick={() => setFull(!full)} className="cursor-pointer text-[13px] underline underline-offset-2">{full ? 'Show less' : 'Read all of it'}</button>}
        </div>

        {passed ? (
          <div className="flex flex-wrap items-center gap-3 pt-1 text-[13px] text-[var(--ink-secondary)]">
            <span>{[idea.waited ? 'Moved here after 3 days without an answer' : 'You passed', idea.reason, idea.note].filter(Boolean).join(' · ')}</span>
            <button type="button" className={BTN} disabled={busy} onClick={() => onAnswer(idea, { answer: 'undo' })}><RotateCcw className="h-3.5 w-3.5" />Bring back</button>
          </div>
        ) : saying ? (
          <div className="space-y-2 rounded-[8px] border border-[var(--border)] bg-[var(--surface-subtle)] p-3">
            <p className="text-[13px] font-medium">Why not? One click and it's gone.</p>
            <div className="flex flex-wrap gap-1.5">
              {Object.entries(reasons).map(([key, label]) => (
                <button key={key} type="button" className={BTN} disabled={busy} onClick={() => onAnswer(idea, { answer: 'no', reason: key, note })}>{label}</button>
              ))}
              <button type="button" className={cn(BTN, 'text-[var(--ink-secondary)]')} disabled={busy} onClick={() => onAnswer(idea, { answer: 'no', note })}>Just no</button>
            </div>
            <div className="flex gap-2">
              <input value={note} onChange={(e) => setNote(e.target.value)} maxLength={300} aria-label="Anything else"
                placeholder="Anything else? (optional, type it before you pick)"
                className="h-8 min-w-0 flex-1 rounded-[7px] border border-[var(--border-strong)] bg-[var(--surface)] px-2.5 text-[13px]" />
              <button type="button" className={BTN} onClick={() => setSaying(false)}>Back</button>
            </div>
          </div>
        ) : (
          <div className="flex gap-2 pt-1">
            <button type="button" disabled={busy} onClick={() => onAnswer(idea, { answer: 'yes' })}
              className="flex items-center gap-1.5 rounded-[7px] bg-[var(--cta-bg)] px-4 py-1.5 text-[13px] font-medium text-[var(--cta-ink)] hover:bg-[var(--cta-hover)] cursor-pointer disabled:opacity-50">
              {busy ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Check className="h-3.5 w-3.5" />}Yes, make it
            </button>
            <button type="button" className={BTN} disabled={busy} onClick={() => setSaying(true)}><X className="h-3.5 w-3.5" />No</button>
          </div>
        )}
      </div>
    </article>
  )
}

/** Shorts the AI found, waiting for Tevis's yes or no. Nothing is edited or rendered before a yes. */
export default function ShortIdeas({ published, refresh, onCount, onYes, onOpenLibrary }) {
  const [stage, setStage] = useState('idea')
  const [ideas, setIdeas] = useState(null)
  const [reasons, setReasons] = useState({})
  const [busy, setBusy] = useState('')

  const load = useCallback(async () => {
    const res = await api('GET', `/api/shorts/ideas?stage=${stage}`)
    if (!res?.ok) { toast.error(res?.error || 'Could not load your ideas'); return }
    setIdeas(res.ideas)
    setReasons(res.reasons)
    if (stage === 'idea') onCount(res.ideas.length)
  }, [stage, onCount])
  useEffect(() => { void load() }, [load, refresh])

  const send = async (idea, body) => {
    setBusy(idea.id)
    const res = await api('POST', `/api/shorts/ideas/${idea.id}`, body)
    setBusy('')
    if (!res?.ok) {
      toast.error(res?.error || 'Could not save your answer')
      void load()
      return
    }
    setIdeas((list) => (list || []).filter((i) => i.id !== idea.id))
    onCount(res.waiting)
    if (body.answer === 'yes') {
      toast.success('Making it now', { description: `${idea.title}. Find it in Shorts.` })
      onYes(idea, res.task_id)
    } else if (body.answer === 'no') {
      toast('Passed', { description: idea.title, action: { label: 'Undo', onClick: async () => {
        await api('POST', `/api/shorts/ideas/${idea.id}`, { answer: 'undo' })
        void load()
      } } })
    } else toast.success('Back in your ideas')
  }

  return (
    <div className="flex-1 overflow-y-auto p-5">
      <div className="mx-auto max-w-5xl space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <p className="text-[13px] text-[var(--ink-secondary)]">
            {stage === 'idea' ? 'Say yes and it gets edited and rendered. Say no and the AI learns from why.' : "Ideas you said no to. The AI won't offer these again."}
          </p>
          <button type="button" className={BTN} onClick={() => { setIdeas(null); setStage(stage === 'idea' ? 'passed' : 'idea') }}>
            {stage === 'idea' ? 'Ones you passed on' : 'Back to ideas'}
          </button>
        </div>
        {stage === 'idea' && <PublishedSwitch published={published} />}
        {ideas === null ? (
          <div className="flex justify-center p-10"><Loader2 className="h-5 w-5 animate-spin text-[var(--ink-muted)]" /></div>
        ) : ideas.length === 0 ? (
          <div className="surface-card rounded-[12px] p-10 text-center">
            <div className="text-[14px] font-medium">{stage === 'idea' ? 'No ideas waiting' : "You haven't passed on any yet"}</div>
            {stage === 'idea' && (
              <>
                <p className="mt-1 text-[13px] text-[var(--ink-secondary)]">Pick a clip or video in Source videos and the AI will look for Shorts in it.</p>
                <button type="button" onClick={onOpenLibrary} className={cn(BTN, 'mx-auto mt-3')}>Open Source videos</button>
              </>
            )}
          </div>
        ) : ideas.map((idea) => <IdeaCard key={idea.id} idea={idea} reasons={reasons} busy={busy === idea.id} onAnswer={send} />)}
      </div>
    </div>
  )
}

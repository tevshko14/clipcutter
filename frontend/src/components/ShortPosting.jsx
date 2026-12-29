import React, { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { AlertTriangle, Check, CheckCircle2, ChevronDown, Copy, Download, FolderOpen, Loader2, RotateCcw, Wand2 } from 'lucide-react'
import { cn } from '@/lib/utils'
import { APPS, X_SIDES, daySaved, dayValue, listOf, postedLabel, postedOn, postingText, tickChange } from '@/lib/shortReview'
import { AppLogo } from './ui/AppLogo'
import { Button } from './ui/primitives'

const Label = ({ children }) => <h3 className="text-[13px] font-semibold">{children}</h3>
const Tick = ({ checked, some = false, onChange, children }) => (
  <label className="flex cursor-pointer items-center gap-2 text-[13px]">
    <input type="checkbox" checked={checked} ref={(el) => { if (el) el.indeterminate = some }} onChange={(e) => onChange(e.target.checked)} className="h-4 w-4 cursor-pointer accent-emerald-500" />{children}
  </label>
)

/** The post for X, from two sides. He can type in it, or say what should change. */
function XPost({ job, act }) {
  const post = job.packaging?.x_post || {}
  const sides = X_SIDES.filter(([id]) => post[id])
  const [side, setSide] = useState(sides[0]?.[0])
  const saved = post[side]?.text || ''
  const [text, setText] = useState(saved)
  const [note, setNote] = useState('')
  const [busy, setBusy] = useState(false)
  const box = useRef(null)
  useEffect(() => { setText(saved) }, [saved, side])
  useLayoutEffect(() => {
    if (!box.current) return
    box.current.style.height = 'auto'
    box.current.style.height = `${box.current.scrollHeight + 2}px`
  }, [text])
  const save = async () => { if (text.trim() && text !== saved) await act.xSave(side, text) }
  const again = async () => {
    setBusy(true)
    await save()
    if (await act.xAgain(side, note.trim(), text)) setNote('')
    setBusy(false)
  }
  const check = text === saved ? post[side]?.check || [] : []
  return (
    <div className="space-y-2 rounded-[10px] border border-[var(--border)] bg-[var(--surface)] p-3">
      <div className="flex flex-wrap items-center gap-1.5">
        {sides.map(([id, label]) => (
          <Button key={id} size="sm" variant={side === id ? 'secondary' : 'ghost'} aria-pressed={side === id} disabled={busy} onClick={async () => { await save(); setSide(id) }}>{label}</Button>
        ))}
        <Button size="sm" className="ml-auto" onClick={() => act.copy(text, 'Post for X')} aria-label="Copy post for X"><Copy className="h-3.5 w-3.5" />Copy</Button>
      </div>
      <textarea ref={box} aria-label="Post for X" value={text} disabled={busy} onChange={(e) => setText(e.target.value)} onBlur={save}
        className="block w-full resize-none overflow-hidden rounded-[8px] border border-[var(--border)] bg-[var(--surface-subtle)] px-3 py-2.5 text-[14px] leading-relaxed text-[var(--ink)] outline-none focus:border-[var(--border-strong)] disabled:opacity-60" />
      {check.length > 0 && (
        <p className="flex items-start gap-2 text-[13px] text-[var(--ink-secondary)]"><AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-500" />You don't say {check.join(', ')} in the video. Worth a look before you post it.</p>
      )}
      <form className="flex flex-wrap gap-2" onSubmit={(e) => { e.preventDefault(); if (!busy) void again() }}>
        <input value={note} disabled={busy} onChange={(e) => setNote(e.target.value)} placeholder="What should change? (optional)" aria-label="What should change in the post for X"
          className="h-9 min-w-[180px] flex-1 rounded-[8px] border border-[var(--border-strong)] bg-[var(--surface-subtle)] px-3 text-[13px] text-[var(--ink)] outline-none" />
        <Button type="submit" disabled={busy}>{busy ? <Loader2 className="h-4 w-4 animate-spin" /> : <Wand2 className="h-4 w-4" />}{busy ? 'Writing…' : 'Write it again'}</Button>
      </form>
    </div>
  )
}

function Posted({ job, act }) {
  const [open, setOpen] = useState(false)
  const on = postedOn(job)
  const all = on.length === APPS.length
  return (
    <div className="space-y-2.5">
      <Label>Where it's posted</Label>
      <div className="flex flex-wrap items-center gap-2">
        <Tick checked={all} some={on.length > 0 && !all} onChange={(yes) => act.tick(tickChange(job, 'all', yes))}>{postedLabel(job)}</Tick>
        <button type="button" aria-expanded={open} onClick={() => setOpen(!open)} className="flex cursor-pointer items-center gap-1 rounded-[7px] px-1.5 py-0.5 text-[13px] text-[var(--ink-secondary)] hover:text-[var(--ink)]">
          YouTube, Instagram, TikTok<ChevronDown className={cn('h-4 w-4 transition-transform', open && 'rotate-180')} />
        </button>
      </div>
      {open && (
        <div className="flex flex-wrap gap-5 pl-6">
          {APPS.map(([key, label]) => <Tick key={key} checked={on.includes(label)} onChange={(yes) => act.tick(tickChange(job, key, yes))}><AppLogo app={label} />{label}</Tick>)}
        </div>
      )}
      <Tick checked={!!job.posted_x} onChange={(yes) => act.tick({ posted_x: yes ? 1 : 0 })}><AppLogo app="X" />Posted on X</Tick>
      {listOf(job) === 'posted' && (
        <label className="flex items-center gap-2 text-[13px] text-[var(--ink-secondary)]">Counts for
          <input type="date" value={dayValue(job.posted_at)} max={dayValue(new Date().toISOString())} onChange={(e) => { if (e.target.value && e.target.value <= e.target.max) act.tick({ posted_at: daySaved(e.target.value) }) }}
            title="The day you posted it. It decides the month it's counted in." className="h-8 rounded-[7px] border border-[var(--border-strong)] bg-[var(--surface)] px-2 text-[13px] text-[var(--ink)]" />
        </label>
      )}
    </div>
  )
}

/** Everything he needs to post an approved Short: the file, the words, and a tick when it's out. */
export function PostPanel({ job, act }) {
  const text = postingText(job)
  const { texts, copy } = job.posting || {}
  const writing = texts?.state === 'writing'
  const forX = X_SIDES.some(([id]) => job.packaging?.x_post?.[id])
  const wait = (what) => <p role="status" className="flex items-center gap-2 text-[13px] text-[var(--ink-secondary)]"><Loader2 className="h-4 w-4 animate-spin" />{what}</p>
  return (
    <section aria-label="Post this Short" className="space-y-6">
      {(job.output_mp4_path || listOf(job) !== 'posted') && (
        <div className="flex flex-wrap items-center gap-2 text-[13px]">
          {listOf(job) !== 'posted' && <Button variant="primary" className="h-10 px-5 text-[14px]" title="On YouTube, Instagram and TikTok. It moves to Posted, and the next one to post comes up." onClick={() => act.tick(tickChange(job, 'all', true))}><CheckCircle2 className="h-4 w-4" />Mark as posted</Button>}
          {job.output_mp4_path && <>
          {copy?.name && <span title={copy.name} className="flex items-center gap-2"><Check className="h-4 w-4 shrink-0 text-emerald-500" />Saved to your Downloads</span>}
          {copy && !copy.name && <span className="flex items-center gap-2"><AlertTriangle className="h-4 w-4 shrink-0 text-amber-500" />It couldn't be saved to Downloads.</span>}
          {!copy?.name && <Button size="sm" onClick={act.download}><Download className="h-3.5 w-3.5" />Save to Downloads</Button>}
          <Button size="sm" onClick={act.reveal}><FolderOpen className="h-3.5 w-3.5" />Show the file</Button>
          </>}
        </div>
      )}
      {texts?.state === 'failed' && (
        <div role="alert" className="flex flex-wrap items-center gap-2 rounded-[10px] border border-amber-500/40 bg-amber-500/8 px-3.5 py-2.5 text-[13px]">
          <span className="min-w-0 flex-1">{text.length ? 'The post for X' : forX ? 'The titles and captions' : 'The texts'} couldn't be written. {texts.why}</span>
          <Button size="sm" onClick={act.write}>Try again</Button>
        </div>
      )}
      <div className="space-y-1.5">
        <Label>Titles and captions</Label>
        {(text.length ? text : [['Title', job.title]]).map(([label, value]) => (
          <div key={label} className="flex items-start gap-3 rounded-[8px] border border-[var(--border)] bg-[var(--surface)] px-3 py-2">
            <AppLogo app={label.split(' ')[0]} size={22} className="mt-0.5" />
            <div className="min-w-0 flex-1">
              <div className="text-[13px] text-[var(--ink-muted)]">{label}</div>
              <div className="line-clamp-2 text-[13px]">{value}</div>
            </div>
            <Button size="sm" onClick={() => act.copy(value, label)} aria-label={`Copy ${label}`}><Copy className="h-3.5 w-3.5" />Copy</Button>
          </div>
        ))}
        {writing && !text.length && wait('Writing your titles and captions. About half a minute.')}
        <div className="flex flex-wrap items-center gap-2 pt-1">
          {!text.length && !writing && texts?.state !== 'failed' && <Button onClick={act.write}><Wand2 className="h-4 w-4" />Write them with AI</Button>}
          <Button variant={text.length ? 'secondary' : 'ghost'} onClick={() => act.adjust('packaging')}>{text.length ? 'Edit or rewrite' : 'Cover and more'}</Button>
        </div>
      </div>
      {(forX || texts?.state !== 'failed') && (
        <div className="space-y-1.5">
          <div className="flex items-center gap-2"><AppLogo app="X" /><Label>Post for X</Label></div>
          {forX ? <XPost key={job.id} job={job} act={act} />
            : writing ? wait('Writing two posts for X, so you can pick.')
              : <Button onClick={act.write}><Wand2 className="h-4 w-4" />Write a post for X</Button>}
        </div>
      )}
      <Posted job={job} act={act} />
      <Button variant="ghost" onClick={() => act.move('active')}><RotateCcw className="h-4 w-4" />Back to deciding</Button>
    </section>
  )
}

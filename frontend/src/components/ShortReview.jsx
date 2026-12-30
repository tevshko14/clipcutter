import React, { useEffect, useRef, useState } from 'react'
import {
  AlertTriangle, Check, CheckCircle2, ChevronRight, Download, Film, FolderOpen, Layers, List, Loader2,
  MoreHorizontal, Plus, Scissors, ShieldCheck, SkipForward, SlidersHorizontal, ThumbsDown, Trash2, Type, Video, Wand2, Wrench,
} from 'lucide-react'
import { cn } from '@/lib/utils'
import { GROUPS, canApprove, groupOf, dayText, isPosted, lastDay, lengthOf, listOf, madeOn, postedMonths, postedOn, previewParts, problems, tickChange } from '@/lib/shortReview'
import { ActionMenu } from './ui/ActionMenu'
import { Button, Modal, Select } from './ui/primitives'
import { NameQuestions } from './NameQuestions'
import { RecordingPreview } from './ShortIdeas'
import { GraphicFixes, NextLines } from './ShortFixes'
import { CleanupCard } from './ShortsCleanup'
import { RejectPanel, RejectedCard, RejectedHead } from './ShortReject'
import { PostPanel } from './ShortPosting'
import { PublishedLines, SourceLine } from './ShortSource'

const LISTS = [['rejected', 'Rejected'], ['decide', 'To decide'], ['approved', 'Approved'], ['posted', 'Posted']]
const EMPTY = {
  decide: ['Nothing left to decide', 'Say yes to an idea, or pick a source video, and the Short shows up here.'],
  approved: ['Nothing left to post', 'Shorts you approve wait here, with their titles and captions to copy, until you mark them as posted.'],
  posted: ['Nothing posted yet', 'Shorts you mark as posted end up here, counted by month.'],
  rejected: ['Nothing rejected', 'Shorts you reject end up here, and so do the ones you leave for three days. You can always bring one back.'],
}
const SOURCES = [['all', 'All Shorts'], ['clip', 'From livestreams'], ['roughcut', 'From rough cuts'], ['edited_video', 'From edited videos'], ['edited_short', 'Edited elsewhere'], ['companion', 'Recorded as a Short']]
const clock = (s) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}`
const Label = ({ children }) => <h3 className="text-[13px] font-semibold">{children}</h3>
const Key = ({ children }) => <kbd className="ml-0.5 rounded border border-current px-1 font-mono-ui text-[12px] font-normal opacity-50">{children}</kbd>

function Queue({ jobs, list, counts, onList, source, onSource, selectedId, onSelect, edited, loading, onAdd, className, cleanup, onCleanup, titleOf, rejects, olderPosted, published }) {
  const months = list === 'posted' ? postedMonths(jobs, source === 'all' ? olderPosted : {}) : []
  const [folded, setFolded] = useState({}) // months he opened or closed himself; without that only the newest is open
  const isOpen = (m, i) => folded[m.key] ?? i === 0
  useEffect(() => { // the Short on screen is never hidden in a closed month
    const at = months.findIndex((m) => m.jobs.some((j) => j.id === selectedId))
    if (at > 0) setFolded((f) => ({ ...f, [months[at].key]: true }))
  }, [selectedId]) // eslint-disable-line react-hooks/exhaustive-deps
  const row = (j) => {
    const note = j.status === 'rendering' ? `${Math.round(j.progress || 0)}%` : j.status === 'error' ? 'Stopped' : edited[j.id] ? 'Changed' : cleanup.waiting.includes(j.id) ? 'New version' : list === 'posted' ? j.posted_at && `Posted ${dayText(j.posted_at)}` : list === 'approved' && isPosted(j) ? `On ${postedOn(j).join(', ')}` : j.posted_x ? 'On X' : lastDay(j, rejects) ? 'Last day' : list === 'rejected' && rejects.rows[j.id]?.auto ? 'No answer' : ''
    return (
      <button key={j.id} type="button" data-short={j.id} aria-current={j.id === selectedId || undefined} onClick={() => onSelect(j.id)}
        className={cn('block w-full rounded-[7px] px-2.5 py-2 text-left cursor-pointer', j.id === selectedId ? 'bg-[var(--surface-active)]' : 'hover:bg-[var(--surface-hover)]')}>
        <span className="line-clamp-2 text-[13px] font-medium leading-snug text-[var(--ink)]">{j.title || 'Untitled Short'}</span>
        <span className="mt-0.5 flex justify-between gap-2 text-[13px] text-[var(--ink-muted)]">
          <span title={madeOn(j) && `Created ${madeOn(j)}`}>{[j.ticker, lengthOf(j) ? clock(lengthOf(j)) : '', list !== 'posted' && madeOn(j)].filter(Boolean).join(' · ')}</span>
          {note && <span title={note === 'Last day' ? `Moves to Rejected after ${rejects.days} days without an answer` : undefined} className={j.status === 'error' ? 'text-rose-500' : 'text-[var(--ink-secondary)]'}>{note}</span>}
        </span>
        {list === 'decide' && <SourceLine source={j.source} className="mt-0.5" />}
      </button>
    )
  }
  return (
    <aside className={cn('flex min-h-0 flex-col border-r border-[var(--border)] bg-[var(--surface-subtle)]', className)}>
      <div className="space-y-2 border-b border-[var(--border)] p-2.5">
        <div role="tablist" aria-label="Shorts lists" className="flex justify-between gap-0.5">
          {LISTS.map(([id, label]) => (
            <button key={id} type="button" role="tab" aria-selected={list === id} onClick={() => onList(id)}
              className={cn('flex-auto whitespace-nowrap rounded-[7px] px-1 py-1 text-center text-[13px] leading-tight cursor-pointer', list === id ? 'bg-[var(--surface-active)] font-semibold text-[var(--ink)]' : 'text-[var(--ink-secondary)] hover:text-[var(--ink)]')}>
              {label} <span className="block tabular-nums opacity-60">{counts[id]}</span>
            </button>
          ))}
        </div>
        <div className="flex items-center gap-1.5">
          <Select value={source} onChange={(e) => onSource(e.target.value)} title="Show Shorts from one kind of source" className="min-w-0 flex-1">
            {SOURCES.map(([id, label]) => <option key={id} value={id}>{label}</option>)}
          </Select>
          <Button size="icon" onClick={onAdd} aria-label="Add a Short from a source video" title="Add a Short from a source video"><Plus className="h-4 w-4" /></Button>
        </div>
      </div>
      {list === 'decide' && <CleanupCard cleanup={cleanup} titleOf={titleOf} onOpen={onCleanup} />}
      {list === 'decide' && <PublishedLines published={published} />}
      {list === 'rejected' && <RejectedHead rejects={rejects} />}
      <div className="flex-1 overflow-y-auto p-2">
        {jobs.length === 0 && !months.length && <p className="px-3 py-6 text-center text-[13px] text-[var(--ink-secondary)]">{loading ? 'Loading your Shorts…' : source === 'all' ? EMPTY[list][0] : 'None from this source.'}</p>}
        {months.map((m, i) => (
          <section key={m.key} className="mb-1.5">
            <button type="button" aria-expanded={isOpen(m, i)} onClick={() => setFolded((f) => ({ ...f, [m.key]: !isOpen(m, i) }))}
              className="flex w-full cursor-pointer items-center gap-1.5 rounded-[7px] px-1.5 py-1.5 text-left text-[13px] font-medium text-[var(--ink)] hover:bg-[var(--surface-hover)]">
              <ChevronRight className={cn('h-4 w-4 text-[var(--ink-muted)] transition-transform', isOpen(m, i) && 'rotate-90')} />{m.label}
              <span className="ml-auto pr-1 font-normal tabular-nums text-[var(--ink-secondary)]">{m.count} posted</span>
            </button>
            {isOpen(m, i) && m.jobs.map(row)}
            {isOpen(m, i) && m.count > m.jobs.length && <p className="px-2.5 py-1.5 text-[13px] text-[var(--ink-muted)]">{m.jobs.length ? `${m.count - m.jobs.length} more` : 'These'} from further back {m.jobs.length ? 'aren\'t listed.' : 'are only counted.'}</p>}
          </section>
        ))}
        {(list === 'decide' ? GROUPS : list === 'posted' ? [] : [{ id: 'all' }]).map((g) => {
          const inGroup = g.id === 'all' ? jobs : jobs.filter((j) => groupOf(j) === g.id)
          if (!inGroup.length) return null
          return (
            <section key={g.id} className="mb-3">
              {list === 'decide' && <h2 className="px-2.5 pb-1 pt-1.5 text-[13px] text-[var(--ink-muted)]">{g.label} ({inGroup.length})</h2>}
              {inGroup.map(row)}
            </section>
          )
        })}
      </div>
    </aside>
  )
}

function Player({ job, view, videoRef, autoPlay, version, old }) {
  const [missing, setMissing] = useState(false)
  if (view === 'recording') {
    return (
      <div className="w-full max-w-[400px] space-y-2 @[680px]:w-[380px]">
        <RecordingPreview idea={{ id: job.id, title: job.title, seconds: lengthOf(job, true), segments: previewParts(job.spec) }} />
        <p className="text-center text-[13px] text-[var(--ink-secondary)]">The recording with your cuts. Graphics and captions are added when the video is made.</p>
      </div>
    )
  }
  return (
    <div className="flex aspect-[9/16] h-[min(58vh,560px)] items-center justify-center overflow-hidden rounded-[14px] border border-[var(--border)] bg-black @[680px]:h-[min(calc(100vh-150px),720px)]">
      {missing ? <p className="p-6 text-center text-[13px] text-white">The finished video can't be opened. It may have been moved or deleted. Make it again to get it back.</p> : (
        <video ref={videoRef} src={`/api/shorts/jobs/${job.id}/${old ? 'version' : 'video'}?v=${encodeURIComponent(version)}`} controls playsInline autoPlay={autoPlay}
          onError={() => setMissing(true)} aria-label={job.title} className="h-full w-full object-contain" />
      )}
    </div>
  )
}

function Nudge({ label, steps, disabled, onNudge }) {
  return (
    <div className="flex flex-wrap items-center gap-1.5">
      <span className="w-12 text-[13px] text-[var(--ink-secondary)]">{label}</span>
      {steps.map((s) => (
        <Button key={s} size="sm" disabled={disabled} onClick={() => onNudge(s)}>{Math.abs(s) === 0.5 ? '½' : Math.abs(s)}s {s < 0 ? 'earlier' : 'later'}</Button>
      ))}
    </div>
  )
}

function FixPanel({ job, act, layouts, trimming, directing, slowAi, onClose, videoRef, live }) {
  const off = trimming || !!directing || job.status === 'rendering'
  return (
    <section aria-label="Fix this Short" className="space-y-4 rounded-[12px] border border-[var(--border-strong)] bg-[var(--surface)] p-4">
      <div className="flex items-center justify-between"><Label>What needs fixing?</Label><Button size="sm" variant="ghost" onClick={onClose}>Close</Button></div>
      {(job.spec?.segments || []).length > 0 && (
        <div className="space-y-2">
          <Nudge label="Start" steps={[-2, -0.5, 0.5, 2]} disabled={off} onNudge={(s) => act.trim({ deltaStart: s })} />
          <Nudge label="End" steps={[-2, -0.5, 0.5, 2]} disabled={off} onNudge={(s) => act.trim({ deltaEnd: s })} />
          <div className="flex items-center gap-2 pl-[54px]">
            <Button size="sm" disabled={off} onClick={() => act.trim({ finishSentence: true })}>Finish the last sentence</Button>
            {trimming && <Loader2 className="h-4 w-4 animate-spin text-[var(--ink-muted)]" />}
          </div>
          <NextLines job={job} off={off} onAdd={(through) => act.trim({ through })} />
        </div>
      )}
      <GraphicFixes key={job.id} job={job} act={act} off={off} videoRef={videoRef} live={live} />
      {(job.spec?.words || []).length > 0 && (
        <div className="flex flex-wrap gap-2">
          <Button disabled={off} onClick={act.cutWords}><Scissors className="h-4 w-4" />Cut or bring back words</Button>
          <Button disabled={off} onClick={act.captions}><Type className="h-4 w-4" />Correct a caption</Button>
        </div>
      )}
      <label className="flex flex-wrap items-center gap-2 text-[13px]">
        <span className="w-12 text-[var(--ink-secondary)]">Layout</span>
        <Select value={job.layout} disabled={off} onChange={(e) => act.layout(e.target.value)} className="min-w-[260px]">
          {layouts.map((l) => <option key={l.id} value={l.id}>{l.name}</option>)}
        </Select>
      </label>
      <div className="flex flex-wrap items-center gap-2 border-t border-[var(--border)] pt-3">
        <Button disabled={off} onClick={() => act.direct()}>{directing ? <Loader2 className="h-4 w-4 animate-spin" /> : <Wand2 className="h-4 w-4" />}{directing || 'Let the AI edit it again'}</Button>
        <span className="text-[13px] text-[var(--ink-secondary)]">New cuts, layout and graphics. Graphics you changed yourself stay.{slowAi ? ' Takes a few minutes.' : ''}</span>
      </div>
    </section>
  )
}

/** Watch a finished Short, then approve it, fix it or skip it. Every detailed control is behind Adjust. */
export default function ShortReview({
  jobs, list, counts, onList, source, onSource, job, onSelect, held, names, unconfirmed, editedMap, layouts, loading, act,
  trimming, directing, directorError, slowAi, exporting, checking, version, paused, onAdd, cleanup, onCleanup, titleOf, rejects, olderPosted, published,
}) {
  const [fixing, setFixing] = useState(false)
  const [rejecting, setRejecting] = useState(false)
  const [reading, setReading] = useState(false)
  const [deleting, setDeleting] = useState(false)
  const [browsing, setBrowsing] = useState(false) // the list, on a narrow window
  const [view, setView] = useState('final')
  const [playNext, setPlayNext] = useState(false) // after an answer the next one starts by itself
  const videoRef = useRef(null)
  const movedAt = useRef(0)
  const edited = !!editedMap[job?.id]
  const where = job && listOf(job)
  const watchable = job && groupOf(job) === 'watch'
  const twoVersions = watchable && cleanup.waiting.includes(job.id)
  const watchingOld = twoVersions && view === 'old'

  useEffect(() => { setFixing(false); setRejecting(false); setReading(false); setView('final'); movedAt.current = Date.now() }, [job?.id])
  useEffect(() => { document.querySelector(`[data-short="${job?.id}"]`)?.scrollIntoView({ block: 'nearest' }) }, [job?.id, list])

  const go = (run) => { setPlayNext(true); run() }
  const run = {
    ...act,
    trim: (change) => { setView('recording'); act.trim(change) },
    make: () => { setFixing(false); setView('final'); act.make() },
  }
  const approve = () => {
    if (!canApprove(job, edited)) return
    videoRef.current?.pause()
    setPlayNext(false)
    act.approve()
  }

  const onKey = useRef(null)
  onKey.current = (e) => {
    if (paused || deleting || !job || where !== 'decide' || e.repeat || e.metaKey || e.ctrlKey || e.altKey) return
    if (e.target.closest?.('input, textarea, select, [contenteditable], [role="menu"], [role="dialog"]')) return
    if (Date.now() - movedAt.current < 500) return // a double press must not answer the next one unseen
    const key = e.key.toLowerCase()
    if (key === 'a') approve()
    else if (key === 'f' && job.status !== 'rendering') { setRejecting(false); setFixing((v) => !v) }
    else if (key === 'r' && job.status !== 'rendering') { setFixing(false); setRejecting((v) => !v) }
    else if (key === 's') go(act.skip)
    else if (key === ' ' && videoRef.current && !e.target.closest?.('button, video')) {
      if (videoRef.current.paused) void videoRef.current.play()
      else videoRef.current.pause()
    } else return
    e.preventDefault()
  }
  useEffect(() => {
    const listen = (e) => onKey.current(e)
    window.addEventListener('keydown', listen)
    return () => window.removeEventListener('keydown', listen)
  }, [])

  const spec = job?.spec || {}
  const spoken = (spec.words || []).map((w) => String(w.word || '').trim()).join(' ')
  const notes = job && where !== 'rejected' ? problems(job, { held, shown: unconfirmed, edited }) : []
  const checked = watchable && where !== 'rejected' && !edited && job.render_meta?.visual_qa?.status === 'pass' && !notes.length
  const canPreview = !!spec.source_video && previewParts(spec).length > 0
  const showing = watchable && (view === 'final' || watchingOld) ? 'final' : canPreview ? 'recording' : 'none'
  const makeLabel = !job?.output_mp4_path ? 'Make the video' : job.status === 'error' ? 'Try again' : 'Make it again'

  return (
    <div className="grid min-h-0 flex-1 grid-cols-1 min-[1000px]:grid-cols-[300px_minmax(0,1fr)]">
      <Queue jobs={jobs} list={list} counts={counts} onList={onList} source={source} onSource={onSource} selectedId={job?.id} edited={editedMap}
        loading={loading} onAdd={onAdd} onSelect={(id) => { setPlayNext(false); setBrowsing(false); onSelect(id) }} cleanup={cleanup} onCleanup={onCleanup} titleOf={titleOf} rejects={rejects} olderPosted={olderPosted} published={published} className={cn(!browsing && 'max-[1000px]:hidden')} />

      <div className={cn('@container min-h-0 overflow-y-auto p-5', browsing && 'max-[1000px]:hidden')}>
        <Button className="mb-3 min-[1000px]:hidden" onClick={() => setBrowsing(true)}><List className="h-4 w-4" />All Shorts</Button>
        {!job ? (
          <div className="mx-auto mt-[18vh] max-w-sm text-center">
            {loading ? <Loader2 className="mx-auto h-5 w-5 animate-spin text-[var(--ink-muted)]" /> : (
              <>
                <h2 className="text-[16px] font-semibold">{EMPTY[list][0]}</h2>
                <p className="mt-1 text-[13px] text-[var(--ink-secondary)]">{EMPTY[list][1]}</p>
                {list === 'decide' && <Button className="mt-4" onClick={onAdd}>Open Source videos</Button>}
              </>
            )}
          </div>
        ) : (
          <div className="mx-auto grid max-w-[1040px] items-start gap-7 @[680px]:grid-cols-[auto_minmax(0,1fr)]" data-review={job.id}>
            <div className="flex min-w-0 flex-col items-center gap-2.5 @[680px]:min-w-[300px]">
              {showing === 'none' ? (
                <div className="flex aspect-[9/16] h-[320px] flex-col items-center justify-center gap-2 rounded-[14px] border border-dashed border-[var(--border-strong)] p-6 text-center text-[13px] text-[var(--ink-secondary)] @[680px]:h-[min(calc(100vh-150px),720px)]">
                  <Film className="h-6 w-6" />{job.status === 'rendering' ? 'Your video is being made.' : "There's no video yet."}
                </div>
              ) : <Player old={watchingOld} key={showing === 'final' ? `${job.id}:${version}:${watchingOld}` : JSON.stringify([job.id, previewParts(spec)])} job={job} view={showing} videoRef={videoRef} autoPlay={playNext} version={version} />}
              {twoVersions && (
                <div className="flex gap-1.5">
                  {[['final', 'New version'], ['old', 'Old version']].map(([id, label]) => (
                    <Button key={id} size="sm" variant={view === id ? 'secondary' : 'ghost'} aria-pressed={view === id} onClick={() => setView(id)}>{label}</Button>
                  ))}
                </div>
              )}
              {watchable && canPreview && !twoVersions && (edited || fixing || view === 'recording') && (
                <div className="flex gap-1.5">
                  {[['final', 'Finished video'], ['recording', edited ? 'Your new cut' : 'The recording']].map(([id, label]) => (
                    <Button key={id} size="sm" variant={view === id ? 'secondary' : 'ghost'} aria-pressed={view === id} onClick={() => setView(id)}>{label}</Button>
                  ))}
                </div>
              )}
            </div>

            <div className="min-w-0 space-y-5">
              <header className="flex items-start gap-3">
                <div className="min-w-0 flex-1">
                  <h2 className="text-[20px] font-semibold leading-tight tracking-[-0.015em]">{job.title || 'Untitled Short'}</h2>
                  <p className="mt-1 text-[13px] text-[var(--ink-secondary)]">
                    {[job.ticker, lengthOf(job, edited) ? clock(lengthOf(job, edited)) : '', layouts.find((l) => l.id === job.layout)?.name, madeOn(job) && `Created ${madeOn(job)}`.replaceAll(' ', '\u00A0')].filter(Boolean).join(' · ')}
                  </p>
                  <SourceLine source={job.source} places className="mt-1.5" />
                </div>
                <Button onClick={() => act.adjust()} title="Every detailed control for this Short"><SlidersHorizontal className="h-4 w-4" />Adjust</Button>
                <ActionMenu items={[
                  job.output_mp4_path && { label: 'Show the file', icon: FolderOpen, onSelect: act.reveal },
                  job.output_mp4_path && { label: 'Save a copy to Downloads', icon: Download, onSelect: act.download },
                  { label: 'Export for Resolve', icon: Layers, onSelect: act.resolve },
                  watchable && { label: 'Check the video for problems', icon: ShieldCheck, onSelect: act.check },
                  where === 'decide' && { label: 'Already posted', icon: CheckCircle2, onSelect: () => act.move('posted', tickChange(job, 'all', true)) },
                  { label: 'Delete', icon: Trash2, danger: true, onSelect: () => setDeleting(true) },
                ]}>
                  <Button size="icon" className="h-9 w-9" aria-label="More for this Short"><MoreHorizontal className="h-4 w-4" /></Button>
                </ActionMenu>
              </header>

              {(exporting || checking) && <p className="flex items-center gap-2 text-[13px] text-[var(--ink-secondary)]"><Loader2 className="h-4 w-4 animate-spin" />{exporting || 'Checking the video…'}</p>}

              {job.status === 'rendering' && (
                <div role="status" className="space-y-1.5">
                  <div className="flex justify-between text-[13px]"><span>{directing || 'Making your video'}</span><span className="tabular-nums">{Math.round(job.progress || 0)}%</span></div>
                  <div className="h-1.5 overflow-hidden rounded-full bg-[var(--surface-active)]"><div className="h-full bg-[var(--ink)] transition-all duration-300" style={{ width: `${Math.max(3, job.progress || 0)}%` }} /></div>
                  <p className="text-[13px] text-[var(--ink-secondary)]">You can carry on with the next one while this runs.</p>
                </div>
              )}

              {twoVersions && (
                <section aria-label="Two versions" className="space-y-2.5 rounded-[12px] border border-[var(--border-strong)] bg-[var(--surface)] p-4 text-[13px]">
                  <p>This is the cleaned-up version. You still have the old one. The one you don't keep goes to the Trash.</p>
                  <div className="flex flex-wrap gap-2">
                    <Button onClick={() => { setView('final'); act.keepVersion('new') }}>Keep the new one</Button>
                    <Button variant="ghost" onClick={() => { setView('final'); act.keepVersion('old') }}>Go back to the old one</Button>
                  </div>
                </section>
              )}
              {where !== 'rejected' && <NameQuestions key={job.id} names={names} onAnswer={act.name} />}
              {notes.length > 0 && (
                <ul className="space-y-2 rounded-[10px] border border-amber-500/40 bg-amber-500/8 px-3.5 py-3">
                  {notes.map((n) => (
                    <li key={n.kind + n.text} className="flex items-start gap-2.5 text-[13px]">
                      <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-500" />
                      <span className="min-w-0 flex-1 break-words">{n.text}</span>
                      {n.fix === 'graphics' && <button type="button" onClick={() => act.adjust('graphics')} className="shrink-0 cursor-pointer font-medium underline underline-offset-2">Check them</button>}
                      {n.fix === 'trim' && <button type="button" onClick={() => setFixing(true)} className="shrink-0 cursor-pointer font-medium underline underline-offset-2">Trim it</button>}
                    </li>
                  ))}
                </ul>
              )}
              {directorError && (
                <div role="alert" className="space-y-2 rounded-[10px] border border-rose-500/45 p-3 text-[13px]">
                  <p>{directorError}</p>
                  <div className="flex gap-2"><Button size="sm" onClick={() => act.direct()}>Try again</Button><Button size="sm" onClick={() => act.direct('v1')}>Use the quick editor</Button></div>
                </div>
              )}
              {checked && <p className="flex items-center gap-2 text-[13px] text-[var(--ink-secondary)]"><Check className="h-4 w-4 text-emerald-500" />Checked automatically. No problems found.</p>}

              {where === 'decide' && (
                <div className="flex flex-wrap gap-2">
                  {canApprove(job, edited)
                    ? <Button variant="primary" className="h-10 px-5 text-[14px]" onClick={approve}><Check className="h-4 w-4" />Approve<Key>A</Key></Button>
                    : <Button variant="primary" className="h-10 px-5 text-[14px]" disabled={job.status === 'rendering' || !!directing || trimming} onClick={run.make}>{job.status === 'rendering' ? <Loader2 className="h-4 w-4 animate-spin" /> : <Video className="h-4 w-4" />}{job.status === 'rendering' ? 'Making it' : makeLabel}</Button>}
                  <Button className="h-10 px-3 text-[14px]" aria-expanded={fixing} disabled={job.status === 'rendering'} onClick={() => { setRejecting(false); setFixing(!fixing) }}><Wrench className="h-4 w-4" />Fix<Key>F</Key></Button>
                  <Button className="h-10 px-3 text-[14px]" aria-expanded={rejecting} disabled={job.status === 'rendering' || !!directing || trimming} onClick={() => { setFixing(false); setRejecting(!rejecting) }}><ThumbsDown className="h-4 w-4" />Reject<Key>R</Key></Button>
                  <Button className="h-10 px-3 text-[14px]" disabled={jobs.length < 2} onClick={() => go(act.skip)}><SkipForward className="h-4 w-4" />Skip<Key>S</Key></Button>
                </div>
              )}

              {where === 'decide' && fixing && (
                <FixPanel job={job} act={run} layouts={layouts} trimming={trimming} directing={directing} slowAi={slowAi} onClose={() => setFixing(false)} videoRef={videoRef} live={showing === 'final'} />
              )}
              {where === 'decide' && rejecting && (
                <RejectPanel key={job.id} reasons={rejects.reasons} onClose={() => setRejecting(false)} onDone={(reasons, note) => { videoRef.current?.pause(); setPlayNext(true); return act.reject(reasons, note) }} />
              )}
              {where === 'rejected' && <RejectedCard key={job.id} id={job.id} rejects={rejects} onWhy={act.sayWhy} onBack={act.bringBack} />}
              {(where === 'approved' || where === 'posted') && (
                <>
                  {!canApprove(job, edited) && <Button disabled={job.status === 'rendering'} onClick={run.make}><Video className="h-4 w-4" />{makeLabel}</Button>}
                  <PostPanel key={job.id} job={job} act={act} />
                </>
              )}

              {(where === 'decide' || where === 'rejected') && (
                <div className="space-y-2 text-[13px] leading-relaxed text-[var(--ink-secondary)]">
                  {spec.take_summary && <p><span className="font-medium text-[var(--ink)]">The take: </span>{spec.take_summary}</p>}
                  {spec.hook_line && <p><span className="font-medium text-[var(--ink)]">Opens: </span>{spec.hook_line}</p>}
                  {spec.closing_line && <p><span className="font-medium text-[var(--ink)]">Ends: </span>{spec.closing_line}</p>}
                  {!spec.take_summary && spec.producer_brief?.core_thesis && <p><span className="font-medium text-[var(--ink)]">The point: </span>{spec.producer_brief.core_thesis}</p>}
                  {spoken && (
                    <>
                      <button type="button" aria-expanded={reading} onClick={() => setReading(!reading)} className="flex cursor-pointer items-center gap-1 font-medium text-[var(--ink)]"><ChevronRight className={cn('h-4 w-4 transition-transform', reading && 'rotate-90')} />Read what you say</button>
                      {reading && <p className="max-h-60 overflow-y-auto">{spoken}</p>}
                    </>
                  )}
                </div>
              )}
            </div>
          </div>
        )}
      </div>

      <Modal open={deleting && !!job} onOpenChange={setDeleting} maxWidth="max-w-[440px]" title="Delete this Short?" description={job?.title}>
        <p className="text-[13px] text-[var(--ink-secondary)]">Its edit, graphics and captions are gone for good. {job?.output_mp4_path ? 'The finished video file stays on your Mac.' : ''}</p>
        <div className="mt-4 flex justify-end gap-2">
          <Button onClick={() => setDeleting(false)}>Keep it</Button>
          <Button variant="brand" onClick={() => { setDeleting(false); act.remove() }}>Delete</Button>
        </div>
      </Modal>
    </div>
  )
}

import React, { useState, useRef } from 'react'
import { ImagePlus, Sparkles, Loader2 } from 'lucide-react'
import { toast } from 'sonner'
import { api, apiUpload } from '@/lib/api'
import { cn, estDurationBadge } from '@/lib/utils'
import { Button, SegmentedControl, StatusDot } from '@/components/ui/primitives'

const MODES = [
  { value: 'mobile', label: 'Mobile (168px)' },
  { value: 'desktop-dark', label: 'Desktop Dark' },
  { value: 'desktop-light', label: 'Desktop Light' },
]

export function ThumbnailLab({ project, activeTitle, activeHook, onProjectUpdated }) {
  const [mode, setMode] = useState('mobile')
  const [cacheBust, setCacheBust] = useState(1)
  const fileRef = useRef(null)

  const hasThumb = Boolean(project?.thumbnail_path)
  const imgUrl = hasThumb ? `/api/producer/projects/${project.id}/thumbnail/image?v=${cacheBust}` : ''
  const audit = project?.thumbnail_audit || {}
  const hasAudit = Boolean(audit?.overall_score)
  const score = Number(audit?.overall_score || 0)
  const durBadge = estDurationBadge(project?.script_stats?.est_range_min)

  async function handlePick() {
    const d = await api('POST', `/api/producer/projects/${project.id}/thumbnail/pick`, {})
    if (d.path) {
      const up = await api('POST', `/api/producer/projects/${project.id}/thumbnail`, { path: d.path })
      if (up.error) toast.error(up.error)
      else {
        setCacheBust(Date.now())
        onProjectUpdated(up.project)
        toast.success('Thumbnail loaded into simulator')
      }
      return
    }
    if (d.error) fileRef.current?.click()
  }

  async function handleFileInput(e) {
    const f = e.target.files?.[0]
    if (!f) return
    const fd = new FormData()
    fd.append('file', f)
    const d = await apiUpload(`/api/producer/projects/${project.id}/thumbnail`, fd)
    e.target.value = ''
    if (d.error) toast.error(d.error)
    else {
      setCacheBust(Date.now())
      onProjectUpdated(d.project)
      toast.success('Thumbnail loaded into simulator')
    }
  }

  async function handleAudit() {
    const d = await api('POST', `/api/producer/projects/${project.id}/thumbnail/audit`, {
      title: activeTitle || project.title || '',
      thumbnail_hook: activeHook || '',
    })
    if (d.error) { toast.error(d.error); return }
    onProjectUpdated(d.project)
    toast.success('Auditing mobile legibility, contrast & title synergy…')
  }

  const thumbBox = hasThumb ? (
    <img src={imgUrl} alt="Draft Thumbnail" className="h-full w-full object-cover block" />
  ) : (
    <div className="h-full w-full flex flex-col items-center justify-center bg-[#18191f] text-center px-2">
      <span className="font-mono-ui text-[10px] font-semibold text-zinc-300">DROP THUMBNAIL</span>
      <span className="text-[9.5px] text-zinc-500 mt-0.5">1280×720 PNG/JPG</span>
    </div>
  )

  const scores = audit.scores || {}
  const subBars = [
    ['Mobile Legibility', scores.mobile_legibility],
    ['Title Synergy', scores.title_synergy],
    ['Visual Hierarchy', scores.visual_hierarchy],
    ['Emotional Hook', scores.emotional_hook],
  ]

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between gap-3 flex-wrap">
        <SegmentedControl options={MODES} value={mode} onChange={setMode} />
        <div className="flex items-center gap-2">
          <input ref={fileRef} type="file" accept=".png,.jpg,.jpeg,.webp" className="hidden" onChange={handleFileInput} />
          <Button variant="secondary" size="xs" onClick={handlePick}>
            <ImagePlus className="h-3.5 w-3.5" />
            {hasThumb ? 'Replace Image…' : 'Upload Thumbnail…'}
          </Button>
          <Button variant="primary" size="xs" onClick={handleAudit} disabled={!hasThumb || project.busy}>
            {project.busy ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Sparkles className="h-3.5 w-3.5" />}
            {hasAudit ? 'Re-Audit CTR' : 'Run AI CTR Audit'}
          </Button>
        </div>
      </div>

      <div className="grid grid-cols-1 xl:grid-cols-[1.15fr_1fr] gap-5 items-start">
        {/* Feed Simulator */}
        <div>
          {mode === 'mobile' ? (
            <div className="mx-auto max-w-[388px] rounded-[14px] border border-[var(--border-strong)] bg-[#0f0f0f] text-[#f1f1f1] p-3.5">
              <div className="flex items-center justify-between font-mono-ui text-[9.5px] text-zinc-500 mb-2">
                <span>YouTube Mobile · 168px Squint Test</span>
                <span>9:41</span>
              </div>
              <div className="flex gap-2.5 pb-2.5 border-b border-white/10">
                <div className="relative w-[168px] aspect-video rounded-[8px] overflow-hidden shrink-0 bg-zinc-900">
                  {thumbBox}
                  <span className="absolute right-1.5 bottom-1.5 rounded bg-black/85 px-1 py-0.5 font-mono-ui text-[10px] font-semibold text-white leading-none">
                    {durBadge}
                  </span>
                </div>
                <div className="min-w-0 flex-1">
                  <div className="text-[12px] font-semibold leading-snug line-clamp-2">{activeTitle || project.title}</div>
                  <div className="text-[10.5px] text-zinc-400 mt-1">Fundamentals of Investing</div>
                  <div className="text-[10.5px] text-zinc-500">14K views · 3 hours ago</div>
                </div>
              </div>
              <div className="flex gap-2.5 pt-2.5 opacity-60">
                <div className="relative w-[168px] aspect-video rounded-[8px] overflow-hidden shrink-0 bg-gradient-to-br from-slate-800 to-slate-950 flex items-center justify-center font-mono-ui text-[9.5px] text-zinc-400">
                  COMPETITOR
                  <span className="absolute right-1.5 bottom-1.5 rounded bg-black/85 px-1 py-0.5 font-mono-ui text-[10px] text-white leading-none">
                    18:05
                  </span>
                </div>
                <div className="min-w-0 flex-1">
                  <div className="text-[12px] font-semibold leading-snug line-clamp-2">
                    Fed Rate Cut Warning: Why Big Money Is Rotating NOW
                  </div>
                  <div className="text-[10.5px] text-zinc-400 mt-1">Wall Street Desk</div>
                  <div className="text-[10.5px] text-zinc-500">42K views · 5 hours ago</div>
                </div>
              </div>
            </div>
          ) : (
            <div
              className={cn(
                'rounded-[12px] border p-3.5',
                mode === 'desktop-light'
                  ? 'bg-white text-[#0f0f0f] border-zinc-300'
                  : 'bg-[#0f0f0f] text-[#f1f1f1] border-[var(--border-strong)]'
              )}
            >
              <div className="font-mono-ui text-[10px] opacity-55 mb-2.5">
                YouTube Home Grid ({mode === 'desktop-light' ? 'Light' : 'Dark'})
              </div>
              <div className="grid grid-cols-3 gap-3">
                <div className="opacity-55">
                  <div className="relative aspect-video rounded-[8px] overflow-hidden bg-gradient-to-br from-slate-800 to-slate-950 flex items-center justify-center font-mono-ui text-[9.5px] text-zinc-400 mb-1.5">
                    COMPETITOR
                    <span className="absolute right-1.5 bottom-1.5 rounded bg-black/85 px-1 py-0.5 font-mono-ui text-[9.5px] text-white leading-none">14:22</span>
                  </div>
                  <div className="text-[11.5px] font-semibold leading-snug line-clamp-2">The AI Trade Just Shifted — 3 Stocks</div>
                </div>
                <div>
                  <div className="relative aspect-video rounded-[8px] overflow-hidden ring-1 ring-[var(--brand)] mb-1.5">
                    {thumbBox}
                    <span className="absolute right-1.5 bottom-1.5 rounded bg-black/85 px-1 py-0.5 font-mono-ui text-[9.5px] text-white leading-none">{durBadge}</span>
                  </div>
                  <div className="text-[11.5px] font-semibold leading-snug line-clamp-2">{activeTitle || project.title}</div>
                  <div className="text-[10px] opacity-60 mt-0.5">Fundamentals of Investing</div>
                </div>
                <div className="opacity-55">
                  <div className="relative aspect-video rounded-[8px] overflow-hidden bg-gradient-to-br from-zinc-800 to-zinc-950 flex items-center justify-center font-mono-ui text-[9.5px] text-zinc-400 mb-1.5">
                    COMPETITOR
                    <span className="absolute right-1.5 bottom-1.5 rounded bg-black/85 px-1 py-0.5 font-mono-ui text-[9.5px] text-white leading-none">21:10</span>
                  </div>
                  <div className="text-[11.5px] font-semibold leading-snug line-clamp-2">Earnings Breakdown: What Street Missed</div>
                </div>
              </div>
            </div>
          )}
          <div className="mt-2 flex items-center justify-between text-[11px] text-[var(--ink-muted)]">
            <span>Drop any PNG/JPG onto Producer to swap live.</span>
            {activeHook && <span className="font-mono-ui">Hook: {activeHook}</span>}
          </div>
        </div>

        {/* CTR Audit Scorecard */}
        <div className="rounded-[12px] border border-[var(--border)] bg-[var(--surface-subtle)] p-4">
          {hasAudit ? (
            <div className="space-y-3.5">
              <div className="flex items-center gap-3">
                <div
                  className={cn(
                    'flex h-11 w-11 shrink-0 items-center justify-center rounded-full border-2 font-mono-ui text-[15px] font-bold',
                    score >= 8
                      ? 'border-[var(--ok)] text-[var(--ok)]'
                      : score >= 6
                      ? 'border-[var(--warn)] text-[var(--warn)]'
                      : 'border-[var(--brand)] text-[var(--brand)]'
                  )}
                >
                  {score}/10
                </div>
                <div className="min-w-0">
                  <div className="text-[13.5px] font-semibold text-[var(--ink)]">{audit.verdict || 'CTR Audit'}</div>
                  <div className="text-[11px] text-[var(--ink-muted)] truncate">
                    vs &ldquo;{audit.audited_title || activeTitle}&rdquo;
                  </div>
                </div>
              </div>

              <div className="grid grid-cols-2 gap-2">
                {subBars.map(([lbl, val]) => {
                  const n = Number(val || 0)
                  const barCol = n >= 8 ? 'bg-[var(--ok)]' : n >= 6 ? 'bg-[var(--warn)]' : 'bg-[var(--brand)]'
                  return (
                    <div key={lbl} className="rounded-[8px] border border-[var(--border)] bg-[var(--surface)] px-2.5 py-2">
                      <div className="flex items-center justify-between text-[11px] text-[var(--ink-secondary)] mb-1.5">
                        <span>{lbl}</span>
                        <span className="font-mono-ui font-semibold text-[var(--ink)]">{n}/10</span>
                      </div>
                      <div className="h-[3.5px] rounded-full bg-[var(--border)] overflow-hidden">
                        <div className={cn('h-full rounded-full', barCol)} style={{ width: `${Math.min(100, n * 10)}%` }} />
                      </div>
                    </div>
                  )
                })}
              </div>

              {audit.title_synergy_note && (
                <div className="text-[12px] text-[var(--ink-secondary)] leading-relaxed pt-2 border-t border-[var(--border)]">
                  <span className="font-medium text-[var(--ink)]">Synergy: </span>
                  {audit.title_synergy_note}
                  {audit.suggested_text_swap && (
                    <div className="mt-1 font-mono-ui text-[11px] text-[var(--ink-muted)]">Alt hook: {audit.suggested_text_swap}</div>
                  )}
                </div>
              )}

              {(audit.fixes || []).length > 0 && (
                <div className="pt-2 border-t border-[var(--border)] space-y-2">
                  <div className="text-[10.5px] font-semibold uppercase tracking-[0.06em] text-[var(--ink-muted)]">Top Fixes</div>
                  {audit.fixes.map((fx, i) => (
                    <div key={i} className="text-[12px] leading-snug">
                      <div className="flex items-start gap-2">
                        <StatusDot tone="danger" className="mt-1.5" />
                        <div>
                          <div className="font-medium text-[var(--ink)]">{fx.fix}</div>
                          <div className="text-[11.5px] text-[var(--ink-secondary)]">{fx.why}</div>
                        </div>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          ) : (
            <div className="py-8 text-center">
              <div className="text-[13px] font-medium text-[var(--ink)]">AI CTR &amp; Packaging Audit</div>
              <p className="mt-1 text-[12px] text-[var(--ink-secondary)]">
                {hasThumb
                  ? 'Thumbnail loaded. Click Run AI CTR Audit to check 168px readability & title synergy.'
                  : 'Upload or drop a draft thumbnail to preview at phone scale and score CTR.'}
              </p>
            </div>
          )}
        </div>
      </div>
    </div>
  )
}

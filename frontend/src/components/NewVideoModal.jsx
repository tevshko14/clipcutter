import React, { useState, useEffect } from 'react'
import { ArrowRight, CheckSquare, FileText, Sparkles } from 'lucide-react'
import { toast } from 'sonner'
import { api } from '@/lib/api'
import { cn } from '@/lib/utils'
import { Button, Input, Modal, SegmentedControl, Select, Tag, Textarea, ToggleSwitch } from '@/components/ui/primitives'
import { ALL_STAGE_OPTIONS } from '@/components/KanbanBoard'

const MODES = [
  { value: 'card', label: 'New Card' },
  { value: 'pitch', label: 'AI Pitch' },
  { value: 'research', label: 'Research' },
  { value: 'script', label: 'Script → Slides' },
  { value: 'publish', label: 'Publish' },
]

const MODE_COPY = {
  card: {
    desc: 'Create a placeholder card on your Calendar & Board with a 7-stage checklist. Upload/link ChatGPT docs & folders or trigger ClipCutter AI only on the stages you want.',
    placeholder: 'Optional working notes, thesis, or ChatGPT link — saved as plain notes (does NOT trigger an LLM)…',
    cta: 'Create Card',
  },
  pitch: {
    desc: 'Run ClipCutter AI immediately: continuity memory, live research, and 3 packaging-first angles.',
    placeholder: "Example: Video on SOFI covering loan platform growth, why I think Wall Street is missing the fee-revenue shift, and my updated valuation…",
    cta: 'Run AI Research & 3 Angles',
  },
  research: {
    desc: 'Paste ChatGPT research, filing notes, or drop a .pdf/.txt/.md to distill into 3 angles or a script.',
    placeholder: 'Paste your research notes, filing summary, or transcript here — or click Import File…',
    cta: 'Distill Into 3 Angles',
  },
  script: {
    desc: 'Paste or import a finished script. Keeps your wording untouched, opens Screen-2 PDF, and builds 1080p slides.',
    placeholder: '# Optional Working Title\n\nPaste your recording script here — or click Import File…',
    cta: 'Build PDF & 1080p Slides',
  },
  publish: {
    desc: 'Jump straight to Step 4: Title Lab, Sponsor Toggles, and 168px Mobile Thumbnail Lab.',
    placeholder: 'Optional: paste your transcript or rough talking points so Titles & Description stay grounded…',
    cta: 'Open Publish Kit & Thumbnail Lab',
  },
}

const QUICK_TAGS = ['Tier 1 Core', 'Tier 2 Validation', 'ChatGPT Script', 'Fiscal Sponsor', 'Urgent']

export function NewVideoModal({ open, onOpenChange, initialMode = 'card', initialSeed = null, onCreated }) {
  const [mode, setMode] = useState(initialMode)
  const [text, setText] = useState('')
  const [ticker, setTicker] = useState('')
  const [title, setTitle] = useState('')
  const [targetDate, setTargetDate] = useState('')
  const [startStage, setStartStage] = useState('idea')
  const [selectedTags, setSelectedTags] = useState([])
  const [slotId, setSlotId] = useState('')
  const [filename, setFilename] = useState('')
  const [deepDive, setDeepDive] = useState(false)
  const [darkPdf, setDarkPdf] = useState(false)
  const [directToScript, setDirectToScript] = useState(false)
  const [buildPdf, setBuildPdf] = useState(true)
  const [buildSlides, setBuildSlides] = useState(true)
  const [polishVoice, setPolishVoice] = useState(false)
  const [autoGenPub, setAutoGenPub] = useState(true)
  const [submitting, setSubmitting] = useState(false)

  useEffect(() => {
    if (open) {
      const m = initialMode || 'card'
      setMode(m)
      setTicker((initialSeed?.ticker || '').toUpperCase())
      setTitle(initialSeed?.title || '')
      setTargetDate(initialSeed?.target_date || '')
      setStartStage(initialSeed?.stage || 'idea')
      setSelectedTags(Array.isArray(initialSeed?.tags) ? initialSeed.tags : [])
      setSlotId(initialSeed?.slot_id || '')
      setFilename(initialSeed?.filename || '')
      if (initialSeed?.text) {
        setText(initialSeed.text)
      } else if (m !== 'script' && initialSeed?.notes) {
        setText(initialSeed.notes)
      } else {
        setText('')
      }
    }
  }, [open, initialMode, initialSeed])

  const copy = MODE_COPY[mode] || MODE_COPY.card
  const ctaLabel =
    mode === 'research' && directToScript
      ? 'Write Script, PDF & Slides'
      : mode === 'script' && !buildSlides
      ? 'Save Script & Build PDF'
      : copy.cta

  function toggleTag(t) {
    setSelectedTags((prev) => (prev.includes(t) ? prev.filter((x) => x !== t) : [...prev, t]))
  }

  async function handlePickFile() {
    const d = await api('POST', '/api/producer/pick-doc', {})
    if (d.error) {
      toast.error(d.error)
      return
    }
    if (d.text) {
      setText(d.text)
      setFilename(d.filename || '')
      toast.success(`Loaded ${d.filename || 'file'}`)
    }
  }

  async function handleSubmit() {
    const trimmed = text.trim()

    // Default fast path: create a clean placeholder card with 7-stage checklist & ZERO LLM calls!
    if (mode === 'card') {
      const tk = (ticker.trim() || 'VIDEO').toUpperCase()
      const tl = title.trim() || tk
      if (!ticker.trim() && !title.trim()) {
        toast.error('Enter a ticker or working title for the card')
        return
      }
      setSubmitting(true)
      try {
        const d = await api('POST', '/api/pipeline/cards', {
          ticker: tk,
          title: tl,
          target_date: targetDate.trim(),
          stage: startStage || 'idea',
          tags: selectedTags,
          pitch_text: trimmed,
        })
        if (d.error) {
          toast.error(d.error)
          return
        }
        setText('')
        setTicker('')
        setTitle('')
        setTargetDate('')
        setSelectedTags([])
        onOpenChange(false)
        onCreated?.(d.project.id, 0, d.project)
        toast.success(`Created ${tk} card — upload/link files or generate any stage inside`)
      } finally {
        setSubmitting(false)
      }
      return
    }

    if (mode !== 'publish' && !trimmed) {
      toast.error(mode === 'pitch' ? 'Add a video idea first' : `Paste or import your ${mode} first`)
      return
    }
    if (mode === 'publish' && !trimmed && !ticker.trim() && !title.trim()) {
      toast.error('Enter a ticker, title, or notes first')
      return
    }

    setSubmitting(true)
    try {
      const d = await api('POST', '/api/producer/projects', {
        entry_mode: mode,
        content_text: trimmed,
        pitch_text: trimmed,
        ticker: ticker.trim().toUpperCase(),
        title: title.trim(),
        slot_id: slotId,
        runtime_tier: deepDive ? 'deep' : 'tight',
        pdf_dark: darkPdf,
        direct_to_script: directToScript,
        build_pdf: buildPdf,
        build_slides: buildSlides,
        polish_voice: polishVoice,
        auto_generate: autoGenPub,
      })
      if (d.error) {
        toast.error(d.error)
        return
      }
      setText('')
      setTicker('')
      setTitle('')
      setSlotId('')
      setFilename('')
      onOpenChange(false)
      onCreated?.(d.project_id, d.initial_step || 1, d.project)
      toast.success('Project started')
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <Modal
      open={open}
      onOpenChange={onOpenChange}
      title={mode === 'card' ? 'New Video Card' : 'New Video Project (AI Workflow)'}
      description={copy.desc}
      maxWidth="max-w-[680px]"
    >
      <div className="space-y-4">
        <div className="flex items-center justify-between gap-2.5 flex-wrap">
          <SegmentedControl options={MODES} value={mode} onChange={setMode} />
          {mode !== 'pitch' && mode !== 'card' && (
            <Button variant="secondary" size="xs" onClick={handlePickFile}>
              <FileText className="h-3.5 w-3.5" />
              Import File…
            </Button>
          )}
        </div>

        {/* Default Card Placeholder Form (Zero LLM triggered) */}
        {mode === 'card' ? (
          <div className="space-y-3.5">
            <div className="grid grid-cols-1 sm:grid-cols-[130px_1fr] gap-2.5">
              <div>
                <label className="block text-[11px] font-medium text-[var(--ink-secondary)] mb-1">Ticker</label>
                <Input
                  value={ticker}
                  onChange={(e) => setTicker(e.target.value.toUpperCase())}
                  placeholder="SOFI, NBIS…"
                  className="font-mono-ui text-[12.5px] uppercase"
                  autoFocus
                />
              </div>
              <div>
                <label className="block text-[11px] font-medium text-[var(--ink-secondary)] mb-1">Working Title / Topic</label>
                <Input
                  value={title}
                  onChange={(e) => setTitle(e.target.value)}
                  placeholder="Video topic or working title…"
                  onKeyDown={(e) => { if (e.key === 'Enter') handleSubmit() }}
                />
              </div>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
              <div>
                <label className="block text-[11px] font-medium text-[var(--ink-secondary)] mb-1">Target Calendar Date (optional)</label>
                <Input
                  type="date"
                  value={targetDate}
                  onChange={(e) => setTargetDate(e.target.value)}
                  className="font-mono-ui text-[12px]"
                />
              </div>
              <div>
                <label className="block text-[11px] font-medium text-[var(--ink-secondary)] mb-1">Starting Stage</label>
                <Select value={startStage} onChange={(e) => setStartStage(e.target.value)} className="w-full h-9 text-[12.5px]">
                  {ALL_STAGE_OPTIONS.filter((o) => o.id !== 'archived').map((o) => (
                    <option key={o.id} value={o.id}>{o.label}</option>
                  ))}
                </Select>
              </div>
            </div>

            <div>
              <label className="block text-[11px] font-medium text-[var(--ink-secondary)] mb-1.5">Tags (optional)</label>
              <div className="flex items-center gap-1.5 flex-wrap">
                {QUICK_TAGS.map((t) => {
                  const active = selectedTags.includes(t)
                  return (
                    <button
                      key={t}
                      type="button"
                      onClick={() => toggleTag(t)}
                      className={cn(
                        'rounded-full border px-2.5 py-1 text-[11px] cursor-pointer transition-colors',
                        active
                          ? 'border-[var(--ink)] bg-[var(--ink)] text-[var(--bg)] font-medium'
                          : 'border-[var(--border-strong)] bg-[var(--surface-subtle)] text-[var(--ink-secondary)] hover:text-[var(--ink)]'
                      )}
                    >
                      {active ? '✓ ' : '+ '}{t}
                    </button>
                  )
                })}
              </div>
            </div>

            <div>
              <label className="block text-[11px] font-medium text-[var(--ink-secondary)] mb-1">Notes / Working Brief (optional — no AI run)</label>
              <Textarea
                value={text}
                onChange={(e) => setText(e.target.value)}
                placeholder={copy.placeholder}
                rows={3}
              />
            </div>

            <div className="flex items-center justify-between gap-2 pt-2.5 border-t border-[var(--border)] flex-wrap">
              <span className="text-[11.5px] text-[var(--ink-muted)]">
                Opens the 7-stage Checklist where you can upload/link ChatGPT docs or generate in ClipCutter.
              </span>
              <div className="flex items-center gap-2 ml-auto">
                <Button variant="ghost" size="sm" onClick={() => onOpenChange(false)}>
                  Cancel
                </Button>
                <Button variant="primary" size="md" onClick={handleSubmit} disabled={submitting}>
                  <CheckSquare className="h-3.5 w-3.5" />
                  {submitting ? 'Creating…' : 'Create Card'}
                </Button>
              </div>
            </div>
          </div>
        ) : (
          <>
            {mode !== 'pitch' && (
              <div className="flex items-center gap-2.5 flex-wrap">
                <Input
                  value={ticker}
                  onChange={(e) => setTicker(e.target.value.toUpperCase())}
                  placeholder="Ticker (e.g. MU)"
                  className="w-[155px] font-mono-ui text-[12px]"
                />
                {(mode === 'script' || mode === 'publish') && (
                  <Input
                    value={title}
                    onChange={(e) => setTitle(e.target.value)}
                    placeholder="Optional Working Title…"
                    className="flex-1 min-w-[220px]"
                  />
                )}
                {filename && <Tag tone="ok">{filename}</Tag>}
              </div>
            )}

            <Textarea
              value={text}
              onChange={(e) => setText(e.target.value)}
              placeholder={copy.placeholder}
              rows={mode === 'script' || mode === 'research' ? 8 : 5}
              className={mode === 'script' ? 'font-mono-ui text-[12px]' : ''}
              autoFocus
            />

            <div className="space-y-3 pt-2.5 border-t border-[var(--border)]">
              <div className="flex items-center gap-x-4 gap-y-2 flex-wrap">
                {(mode === 'pitch' || mode === 'research') && (
                  <ToggleSwitch id="nv-deep" checked={deepDive} onCheckedChange={setDeepDive} label="Deep Dive (18–22m)" />
                )}
                {mode === 'research' && (
                  <ToggleSwitch id="nv-direct" checked={directToScript} onCheckedChange={setDirectToScript} label="Skip Angles → Script" />
                )}
                {mode === 'script' && (
                  <>
                    <ToggleSwitch id="nv-pdf" checked={buildPdf} onCheckedChange={setBuildPdf} label="Screen-2 PDF" />
                    <ToggleSwitch id="nv-slides" checked={buildSlides} onCheckedChange={setBuildSlides} label="1080p Slides" />
                    <ToggleSwitch id="nv-polish" checked={polishVoice} onCheckedChange={setPolishVoice} label="Voice Polish" />
                  </>
                )}
                {mode !== 'publish' && (
                  <ToggleSwitch id="nv-darkpdf" checked={darkPdf} onCheckedChange={setDarkPdf} label="Dark PDF" />
                )}
                {mode === 'publish' && (
                  <ToggleSwitch id="nv-autogen" checked={autoGenPub} onCheckedChange={setAutoGenPub} label="Auto-Generate Titles" />
                )}
              </div>

              <div className="flex items-center justify-end gap-2">
                <Button variant="ghost" size="sm" onClick={() => onOpenChange(false)}>
                  Cancel
                </Button>
                <Button variant="primary" size="md" onClick={handleSubmit} disabled={submitting}>
                  {submitting ? <Sparkles className="h-3.5 w-3.5 animate-spin" /> : null}
                  {submitting ? 'Starting…' : ctaLabel}
                  {!submitting && <ArrowRight className="h-3.5 w-3.5" />}
                </Button>
              </div>
            </div>
          </>
        )}
      </div>
    </Modal>
  )
}

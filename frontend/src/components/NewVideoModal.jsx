import React, { useState, useEffect } from 'react'
import { FileText, ArrowRight, Sparkles } from 'lucide-react'
import { toast } from 'sonner'
import { api } from '@/lib/api'
import { Button, Input, Modal, SegmentedControl, Tag, Textarea, ToggleSwitch } from '@/components/ui/primitives'

const MODES = [
  { value: 'pitch', label: 'Voice Pitch' },
  { value: 'research', label: 'Research / Notes' },
  { value: 'script', label: 'Script → Slides' },
  { value: 'publish', label: 'Publish & Thumb' },
]

const MODE_COPY = {
  pitch: {
    desc: 'Speak or type your idea. Continuity memory, live research, and 3 packaging-first angles build automatically.',
    placeholder: "Example: Video on SOFI covering loan platform growth, why I think Wall Street is missing the fee-revenue shift, and my updated valuation…",
    cta: 'Research & Build 3 Angles',
  },
  research: {
    desc: 'Paste ChatGPT research, filing notes, or drop a .pdf/.txt/.md. Skips redundant web search.',
    placeholder: 'Paste your research notes, filing summary, or transcript here — or click Import File…',
    cta: 'Distill Into 3 Angles',
  },
  script: {
    desc: 'Paste or import a finished script. Keeps your wording untouched, opens Screen-2 PDF, and builds 1080p slides.',
    placeholder: '# Optional Working Title\n\nPaste your recording script here — or click Import File…',
    cta: 'Build PDF & 1080p Slides',
  },
  publish: {
    desc: 'Jump straight to Step 4: Title Test Set, Sponsor Toggles, and 168px Mobile Thumbnail Lab.',
    placeholder: 'Optional: paste your transcript or rough talking points so Titles & Description stay grounded…',
    cta: 'Open Publish Kit & Thumbnail Lab',
  },
}

export function NewVideoModal({ open, onOpenChange, initialMode = 'pitch', initialSeed = null, onCreated }) {
  const [mode, setMode] = useState(initialMode)
  const [text, setText] = useState('')
  const [ticker, setTicker] = useState('')
  const [title, setTitle] = useState('')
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
      const m = initialMode || 'pitch'
      setMode(m)
      setTicker((initialSeed?.ticker || '').toUpperCase())
      setTitle(initialSeed?.title || '')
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

  const copy = MODE_COPY[mode] || MODE_COPY.pitch
  const ctaLabel =
    mode === 'research' && directToScript
      ? 'Write Script, PDF & Slides'
      : mode === 'script' && !buildSlides
      ? 'Save Script & Build PDF'
      : copy.cta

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
      title="New Video Project"
      description={copy.desc}
      maxWidth="max-w-[680px]"
    >
      <div className="space-y-4">
        <div className="flex items-center justify-between gap-3 flex-wrap">
          <SegmentedControl options={MODES} value={mode} onChange={setMode} />
          {mode !== 'pitch' && (
            <Button variant="secondary" size="xs" onClick={handlePickFile}>
              <FileText className="h-3.5 w-3.5" />
              Import File…
            </Button>
          )}
        </div>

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
      </div>
    </Modal>
  )
}

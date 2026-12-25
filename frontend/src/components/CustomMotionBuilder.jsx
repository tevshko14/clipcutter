import React, { useState, useEffect, useMemo, useCallback } from 'react'
import { Player } from '@remotion/player'
import { DynamicMotionClip } from '@motion/DynamicMotionClip'
import { PLAIN_BACKDROP } from '@motion/cleanKit'
import {
  Check,
  ChevronDown,
  ChevronRight,
  Code2,
  Download,
  Film,
  FolderOpen,
  Loader2,
  Plus,
  RefreshCw,
  Send,
  Sparkles,
  Trash2,
  TrendingUp,
} from 'lucide-react'
import { toast } from 'sonner'
import { api, apiUpload, pollBgTask } from '@/lib/api'
import { cn } from '@/lib/utils'
import { emptyLike, GRAPHIC_ROWS, graphicLabel, readRows, ROW_LIMIT, setRow } from '@/lib/graphicRows'
import { ReceiptFinder } from '@/components/ReceiptFinder'
import { Button, Input, Tag, ToggleSwitch } from '@/components/ui/primitives'

const CHECKER_BG = {
  backgroundImage:
    'linear-gradient(45deg, rgba(148,163,184,0.18) 25%, transparent 25%), ' +
    'linear-gradient(-45deg, rgba(148,163,184,0.18) 25%, transparent 25%), ' +
    'linear-gradient(45deg, transparent 75%, rgba(148,163,184,0.18) 75%), ' +
    'linear-gradient(-45deg, transparent 75%, rgba(148,163,184,0.18) 75%)',
  backgroundSize: '16px 16px',
  backgroundPosition: '0 0, 0 8px, 8px -8px, -8px 0px',
  backgroundColor: '#161922',
}

const CHART_TEMPLATES = new Set(['stock_price_trace', 'stock_drawdown_chart', 'pip_chart_frame', 'catalyst_chart', 'ticker_bug_overlay'])
const TIMEFRAMES = ['1M', '3M', '6M', 'YTD', '1Y', '3Y', '5Y']
const HIDDEN_FORM_KEYS = new Set(['pricePoints', 'dateLabels', 'logoPath', 'logoDataUri', 'imagePath', 'speech', 'priceDates', 'priceSource', 'clipPath', 'clipUrl', 'saidOn', 'saidIn', 'business', 'businessName', 'priceName', 'figuresTitle', 'figuresSub', 'metric', 'since', 'ahead'])

function safeClone(obj) {
  try {
    return JSON.parse(JSON.stringify(obj || {}))
  } catch {
    return {}
  }
}

function prettyFieldLabel(key) {
  return String(key || '')
    .replace(/([a-z])([A-Z])/g, '$1 $2')
    .replace(/_/g, ' ')
    .replace(/\b\w/g, (c) => c.toUpperCase())
}

function GraphicRows({ spec, value, onChange }) {
  const rows = readRows(value)
  return (
    <div className="space-y-2">
      {rows.map((row, i) => (
        <div key={i} className="rounded-[8px] border border-[var(--border)] p-2.5 space-y-2">
          <div className="flex items-center justify-between">
            <span className="text-[12px] font-semibold text-[var(--ink)]">{row.name || `${spec.one} ${i + 1}`}</span>
            {rows.length > 1 && (
              <button
                type="button"
                aria-label={`Remove ${row.name || `${spec.one} ${i + 1}`}`}
                onClick={() => onChange(rows.filter((_, j) => j !== i))}
                className="text-[var(--ink-muted)] hover:text-[var(--ink)] cursor-pointer"
              >
                <Trash2 className="h-3 w-3" />
              </button>
            )}
          </div>
          <div className="grid grid-cols-2 gap-2">
            {spec.fields.filter((f) => !f[2]).map(([field, label]) => (
              <label key={field} className="block text-[12px] font-medium text-[var(--ink-muted)]">
                {label}
                <Input
                  value={String(row[field] ?? '')}
                  onChange={(e) => onChange(setRow(rows, i, field, e.target.value))}
                  className="mt-1 h-8 text-[13px]"
                />
              </label>
            ))}
          </div>
          <div className="flex flex-wrap gap-x-5 gap-y-1.5 empty:hidden">
            {spec.fields.filter((f) => f[2]).map(([field, label]) => (
              <ToggleSwitch
                key={field}
                checked={Boolean(row[field])}
                onCheckedChange={(v) => onChange(setRow(rows, i, field, v))}
                label={label}
              />
            ))}
          </div>
        </div>
      ))}
      {rows.length < ROW_LIMIT && (
        <Button variant="outline" size="sm" onClick={() => onChange([...rows, {}])}>
          <Plus className="h-3 w-3" />
          <span>Add {spec.one.toLowerCase()}</span>
        </Button>
      )}
    </div>
  )
}

function parseTimecodeToSec(tc) {
  const s = String(tc || '').trim()
  if (!s) return 0
  if (/^\d+(\.\d+)?$/.test(s)) return Math.max(0, parseFloat(s))
  const parts = s.split(':').map((x) => parseFloat(x))
  if (parts.some((n) => !Number.isFinite(n))) return 0
  if (parts.length === 2) return Math.max(0, parts[0] * 60 + parts[1])
  if (parts.length === 3) return Math.max(0, parts[0] * 3600 + parts[1] * 60 + parts[2])
  return 0
}

export function CustomMotionBuilder({
  templates = [],
  style,
  presets = [],
  initialTemplateId = 'stock_price_trace',
  initialProps = null,
  editingCueTarget = null,
  onClearEditingCue = null,
  onReturnToRoughCut = null,
  look = 'clean',
}) {
  const templateMap = useMemo(() => {
    const m = {}
    for (const t of templates) m[t.id] = t
    return m
  }, [templates])

  const defaultTplId = templateMap[initialTemplateId]
    ? initialTemplateId
    : templateMap.stock_price_trace
      ? 'stock_price_trace'
      : templates[0]?.id || 'stat_hero'

  const [tplId, setTplId] = useState(defaultTplId)
  const [label, setLabel] = useState('')
  const [durationSec, setDurationSec] = useState(7.0)
  const [presetId, setPresetId] = useState('active')
  const [propsObj, setPropsObj] = useState(() =>
    safeClone(initialProps || templateMap[defaultTplId]?.sample_props || {})
  )
  const [showChecker, setShowChecker] = useState(true)
  const [showRawJson, setShowRawJson] = useState(false)
  const [rawJsonDraft, setRawJsonDraft] = useState('')
  const [rawJsonErr, setRawJsonErr] = useState('')

  // Ticker / Chart data controls
  const [tickerInput, setTickerInput] = useState('')
  const [timeframeInput, setTimeframeInput] = useState('1Y')
  const [fetchingTicker, setFetchingTicker] = useState(false)
  const [tickerBadge, setTickerBadge] = useState('')
  const [showCustomPoints, setShowCustomPoints] = useState(false)
  const [pointsCsv, setPointsCsv] = useState('')
  const [datesCsv, setDatesCsv] = useState('')

  // AI Quick-Fill
  const [aiBrief, setAiBrief] = useState('')
  const [aiFilling, setAiFilling] = useState(false)

  // Rendering & History
  const [rendering, setRendering] = useState(false)
  const [customLogos, setCustomLogos] = useState([])
  const [logoTicker, setLogoTicker] = useState('')
  const [uploadingLogo, setUploadingLogo] = useState(false)
  const [showLogoMgr, setShowLogoMgr] = useState(false)
  const [renderResult, setRenderResult] = useState(null)
  // Bind the result to the inputs at request time, even if the draft changes
  // while rendering. A history item gets a fresh render on its first V3 insert.
  const renderKey = JSON.stringify([tplId, label, durationSec, presetId, propsObj, style, presets])
  const lastRendered = renderResult?.key === renderKey ? renderResult.item : null
  const setLastRendered = (item) => setRenderResult(item ? { item, key: renderKey } : null)
  const [history, setHistory] = useState([])
  const [outDir, setOutDir] = useState('~/ClipCutter_Motion')

  // Send to Rough Cut Timeline
  const [roughCuts, setRoughCuts] = useState([])
  const [targetJobId, setTargetJobId] = useState('')
  const [targetTimecode, setTargetTimecode] = useState('01:00')
  const [sendingToRc, setSendingToRc] = useState(false)
  const [updatingCue, setUpdatingCue] = useState(false)

  useEffect(() => {
    if (editingCueTarget?.jobId) setTargetJobId(editingCueTarget.jobId)
  }, [editingCueTarget?.cueId, editingCueTarget?.jobId])

  const handleUpdateExistingRoughCutCue = async () => {
    if (!editingCueTarget?.jobId || !editingCueTarget?.cueId || !currentTpl) return
    if (badSeries) return toast.error(seriesError)
    setUpdatingCue(true)
    try {
      const start = await api('POST', '/api/motion/custom/update-roughcut-cue', {
        job_id: editingCueTarget.jobId,
        cue_id: editingCueTarget.cueId,
        template: currentTpl.id,
        label: label.trim() || currentTpl.label,
        duration_sec: durationSec,
        style_preset: presetId,
        props: propsObj,
        async: true,
      })
      const res = await pollBgTask(start)
      if (!res?.ok) {
        toast.error(res?.error || 'Could not update Rough Cut cue')
        return
      }
      toast.success(res.message || 'Updated & re-rendered cue on your Rough Cut!')
    } catch (e) {
      toast.error(e?.message || 'Could not update Rough Cut cue')
    } finally {
      setUpdatingCue(false)
    }
  }

  const currentTpl = templateMap[tplId] || templates[0] || null
  const isChartTpl = CHART_TEMPLATES.has(tplId)
  const minimumPoints = 4
  const badSeries = isChartTpl && tplId !== 'ticker_bug_overlay' && (
    !Array.isArray(propsObj?.pricePoints) || propsObj.pricePoints.length < minimumPoints ||
    propsObj.pricePoints.some((v) => !['number', 'string'].includes(typeof v) || !Number.isFinite(Number(v)) || Number(v) <= 0)
  )
  const seriesError = `Enter at least ${minimumPoints} positive prices, or fetch data before rendering.`

  // Sync when caller switches template from Gallery Inspector -> Customize & Render
  useEffect(() => {
    if (initialTemplateId && templateMap[initialTemplateId]) {
      setTplId(initialTemplateId)
      const base = safeClone(initialProps || templateMap[initialTemplateId].sample_props || {})
      setPropsObj(base)
      // A graphic opened from a Rough Cut keeps its own name and length, not the design's defaults.
      const cue = editingCueTarget?.template === initialTemplateId ? editingCueTarget : null
      setLabel(cue?.label || base.headline || base.companyName || templateMap[initialTemplateId].label || '')
      setDurationSec(Number(cue?.durationSec || templateMap[initialTemplateId].default_duration_sec || 6.5))
      setTickerInput(String(base.ticker || ''))
      setTimeframeInput(String(base.timeframe || '1Y'))
      setPointsCsv(Array.isArray(base.pricePoints) ? base.pricePoints.join(', ') : '')
      setDatesCsv(Array.isArray(base.dateLabels) ? base.dateLabels.join(', ') : '')
      setRawJsonDraft(JSON.stringify(base, null, 2))
      setTickerBadge('')
    }
  }, [initialTemplateId, initialProps, templateMap, editingCueTarget?.cueId])

  // Load history + Rough Cut jobs on mount
  const loadHistory = useCallback(async () => {
    try {
      const d = await api('GET', '/api/motion/custom/history')
      if (d?.ok) {
        setHistory(d.items || [])
        if (d.out_dir) setOutDir(d.out_dir)
      }
    } catch {}
  }, [])

  const loadCustomLogos = useCallback(async () => {
    try {
      const d = await api('GET', '/api/motion/logos')
      if (d?.ok) setCustomLogos(d.logos || [])
    } catch {}
  }, [])

  useEffect(() => {
    loadHistory()
    loadCustomLogos()
    api('GET', '/api/roughcut/jobs')
      .then((d) => {
        const jobs = (d?.jobs || []).filter((j) => j.status === 'ready')
        setRoughCuts(jobs)
        if (jobs.length) setTargetJobId((id) => id || jobs[0].id)
      })
      .catch(() => {})
  }, [loadHistory, loadCustomLogos])

  const handleUploadCustomLogo = async (file) => {
    if (!file) return
    const sym = String(logoTicker || tickerInput || propsObj.ticker || '').trim().toUpperCase().replace(/^\$/, '')
    if (!sym) {
      toast.error('Type the ticker or company name first')
      return
    }
    setUploadingLogo(true)
    try {
      const fd = new FormData()
      fd.append('ticker', sym)
      fd.append('file', file)
      const d = await apiUpload('/api/motion/logos', fd)
      if (!d?.ok) {
        toast.error(d?.error || 'Logo upload failed')
        return
      }
      setCustomLogos(d.logos || [])
      setLogoTicker('')
      toast.success(`${d.logo.ticker} logo saved. New graphics will show it.`)
    } finally {
      setUploadingLogo(false)
    }
  }

  const handleDeleteCustomLogo = async (lg) => {
    const file = await fetch(lg.url).then((r) => (r.ok ? r.blob() : null)).catch(() => null)
    const d = await api('DELETE', `/api/motion/logos/${lg.ticker}`)
    if (!d?.ok) return
    setCustomLogos(d.logos || [])
    toast.success(`${lg.ticker} logo removed`, {
      duration: 10000,
      action: file && {
        label: 'Undo',
        onClick: async () => {
          const fd = new FormData()
          fd.append('ticker', lg.ticker)
          fd.append('file', file, `${lg.ticker}.png`)
          const back = await apiUpload('/api/motion/logos', fd)
          if (back?.ok) setCustomLogos(back.logos || [])
          else toast.error(back?.error || "The logo couldn't be put back")
        },
      },
    })
  }

  // The live preview shows the same logos the finished graphic gets.
  const [previewLogos, setPreviewLogos] = useState(null)
  useEffect(() => {
    let stale = false
    const wait = setTimeout(async () => {
      try {
        const d = await api('POST', '/api/motion/logos/for', { props: propsObj })
        if (!stale) setPreviewLogos(d?.logos || null)
      } catch {}
    }, 300)
    return () => { stale = true; clearTimeout(wait) }
  }, [propsObj, customLogos])

  const effectiveStyle = useMemo(() => {
    if (presetId === 'active') return style
    const pr = presets.find((p) => p.id === presetId)
    return pr?.style || style
  }, [presetId, presets, style])

  const selectTemplate = (nextId) => {
    setTplId(nextId)
    const t = templateMap[nextId]
    if (!t) return
    const nextProps = safeClone(t.sample_props || {})
    setPropsObj(nextProps)
    setLabel(nextProps.headline || nextProps.companyName || t.label || '')
    setDurationSec(Number(t.default_duration_sec || 6.5))
    setTickerInput(String(nextProps.ticker || ''))
    setTimeframeInput(String(nextProps.timeframe || '1Y'))
    setPointsCsv(Array.isArray(nextProps.pricePoints) ? nextProps.pricePoints.join(', ') : '')
    setDatesCsv(Array.isArray(nextProps.dateLabels) ? nextProps.dateLabels.join(', ') : '')
    setRawJsonDraft(JSON.stringify(nextProps, null, 2))
    setRawJsonErr('')
    setTickerBadge('')
    setLastRendered(null)
  }

  const updateProp = (key, val) => {
    setPropsObj((prev) => {
      const next = { ...prev, [key]: val }
      setRawJsonDraft(JSON.stringify(next, null, 2))
      return next
    })
  }

  const handleFetchTicker = async () => {
    const tk = String(tickerInput || propsObj.ticker || '').trim().toUpperCase().replace(/^\$/, '')
    if (!tk) {
      toast.error('Enter a stock/ETF ticker first (e.g. TSLA, SOFI, DXYZ, SPCX)')
      return
    }
    setFetchingTicker(true)
    try {
      const d = await api('POST', '/api/motion/fetch-ticker', {
        ticker: tk,
        timeframe: timeframeInput || '1Y',
      })
      if (!d?.ok) {
        toast.error(d?.error || `No Yahoo Finance quote found for ${tk}`)
        setShowCustomPoints(true)
        return
      }
      setPropsObj((prev) => {
        const next = {
          ...prev,
          ticker: d.ticker,
          companyName: d.companyName || d.ticker,
          exchange: d.exchange || prev.exchange || '',
          timeframe: d.timeframe || timeframeInput || '1Y',
          pricePoints: d.pricePoints || [],
          priceSource: 'Yahoo Finance',
          currency: d.currency || 'USD',
          dateLabels: d.dateLabels || [],
          priceDates: d.priceDates || [],
        }
        if (d.logoPath) next.logoPath = d.logoPath
        if (d.logoDataUri) next.logoDataUri = d.logoDataUri
        if (tplId === 'catalyst_chart') next.priceBadge = `$${d.latestPrice}`
        if (tplId === 'ticker_bug_overlay') next.price = `$${d.latestPrice}`
        setRawJsonDraft(JSON.stringify(next, null, 2))
        return next
      })
      setTickerInput(d.ticker)
      setPointsCsv((d.pricePoints || []).join(', '))
      setDatesCsv((d.dateLabels || []).join(', '))
      setLabel(`${d.ticker} ${d.timeframe || timeframeInput} Stock Chart`)
      const sign = Number(d.changePct) >= 0 ? '+' : ''
      setTickerBadge(`${d.ticker} · $${d.latestPrice} (${sign}${d.changePct}% · ${(d.pricePoints || []).length} pts)`)
      toast.success(`Loaded live Yahoo Finance data for $${d.ticker}`)
    } catch (e) {
      toast.error(e?.message || `Could not fetch ${tk} — try Custom Data Points for private companies`)
      setShowCustomPoints(true)
    } finally {
      setFetchingTicker(false)
    }
  }

  const applyCustomPoints = (ptsStr, datesStr) => {
    setPointsCsv(ptsStr)
    setDatesCsv(datesStr)
    const nums = ptsStr
      .split(/[,\s]+/)
      .filter(Boolean)
      .map((x) => Number(x))
    const lbls = datesStr
      .split(',')
      .map((x) => x.trim())
      .filter(Boolean)
    // Always sync draft even on incomplete or erased input so stale points never survive.
    setPropsObj((prev) => {
      const next = {
        ...prev,
        priceSource: 'Custom series',
        pricePoints: nums,
        dateLabels: lbls,
      }
      setRawJsonDraft(JSON.stringify(next, null, 2))
      return next
    })
  }

  const loadSpaceXValuationPreset = () => {
    const next = {
      ...propsObj,
      ticker: 'SPACEX',
      companyName: 'SpaceX (Private Valuation $B)',
      exchange: 'PRIVATE',
      timeframe: '5Y',
      headline: 'SpaceX Private Valuation Trajectory ($B)',
      callout: '$350B Tender Valuation',
      priceSource: 'Illustrative preset',
      pricePoints: [74, 100, 127, 137, 150, 180, 210, 350],
      dateLabels: ['2021', '2022', '2023', '2024', '2025'],
      logoPath: '',
      logoDataUri: '',
    }
    setPropsObj(next)
    setTickerInput('SPACEX')
    setTimeframeInput('5Y')
    setPointsCsv(next.pricePoints.join(', '))
    setDatesCsv(next.dateLabels.join(', '))
    setLabel('SpaceX Valuation Trajectory')
    setTickerBadge('Custom Private Data · 8 valuation milestones ($74B -> $350B)')
    setShowCustomPoints(true)
    setRawJsonDraft(JSON.stringify(next, null, 2))
  }

  const handleAiFill = async () => {
    if (!aiBrief.trim()) return
    setAiFilling(true)
    try {
      const d = await api('POST', '/api/motion/custom/ai-fill', {
        prompt: aiBrief.trim(),
        template: tplId,
      })
      if (!d?.ok) {
        toast.error(d?.error || 'AI quick-fill failed')
        return
      }
      if (d.template && templateMap[d.template]) setTplId(d.template)
      const np = safeClone(d.props || {})
      setPropsObj(np)
      if (d.label) setLabel(d.label)
      if (d.duration_sec) setDurationSec(Number(d.duration_sec))
      if (np.ticker) setTickerInput(String(np.ticker))
      if (np.timeframe) setTimeframeInput(String(np.timeframe))
      if (Array.isArray(np.pricePoints)) setPointsCsv(np.pricePoints.join(', '))
      if (Array.isArray(np.dateLabels)) setDatesCsv(np.dateLabels.join(', '))
      setRawJsonDraft(JSON.stringify(np, null, 2))
      toast.success(`Populated via ${d.engine || 'AI'}`)
    } catch (e) {
      toast.error(e?.message || 'AI quick-fill failed')
    } finally {
      setAiFilling(false)
    }
  }

  const handleRender = async (reveal = true) => {
    if (!currentTpl) return
    if (badSeries) return toast.error(seriesError)
    setRendering(true)
    try {
      const start = await api('POST', '/api/motion/custom/render', {
        template: currentTpl.id,
        label: label.trim() || currentTpl.label,
        duration_sec: durationSec,
        style_preset: presetId,
        props: propsObj,
        reveal,
        async: true,
      })
      const d = await pollBgTask(start)
      if (!d?.ok) {
        toast.error(d?.error || 'Render failed')
        return
      }
      setLastRendered(d.item)
      await loadHistory()
      toast.success(`Rendered ${d.item.filename} (${d.item.size_mb} MB in ${d.item.elapsed_sec}s)`)
    } catch (e) {
      toast.error(e?.message || 'Render failed')
    } finally {
      setRendering(false)
    }
  }

  const handleSendToRoughCut = async () => {
    if (!targetJobId) {
      toast.error('Select a Rough Cut video first')
      return
    }
    if (badSeries) return toast.error(seriesError)
    setSendingToRc(true)
    try {
      let item = lastRendered
      if (!item) {
        const start = await api('POST', '/api/motion/custom/render', {
          template: currentTpl.id,
          label: label.trim() || currentTpl.label,
          duration_sec: durationSec,
          style_preset: presetId,
          props: propsObj,
          reveal: false,
          async: true,
        })
        const rd = await pollBgTask(start)
        if (!rd?.ok) {
          toast.error(rd?.error || 'Render failed before timeline insert')
          return
        }
        item = rd.item
        setLastRendered(item)
        await loadHistory()
      }
      const sec = parseTimecodeToSec(targetTimecode)
      const res = await api('POST', '/api/motion/custom/send-to-roughcut', {
        job_id: targetJobId,
        item_id: item.id,
        start_sec: sec,
      })
      if (!res?.ok) {
        toast.error(res?.error || 'Could not add to Rough Cut')
        return
      }
      toast.success(`Added "${item.label}" to ${res.video_filename} at ${targetTimecode} (V3)`)
    } catch (e) {
      toast.error(e?.message || 'Could not add to Rough Cut')
    } finally {
      setSendingToRc(false)
    }
  }

  const handleReveal = async (filePath) => {
    try {
      await api('POST', '/api/motion/custom/reveal', { path: filePath || '' })
    } catch {}
  }

  const loadHistoryItem = (item) => {
    if (templateMap[item.template]) setTplId(item.template)
    const np = safeClone(item.props || {})
    setPropsObj(np)
    setLabel(item.label || '')
    setDurationSec(Number(item.duration_sec || 6.5))
    setPresetId(item.style_preset || 'active')
    setTickerInput(String(np.ticker || ''))
    setTimeframeInput(String(np.timeframe || '1Y'))
    setPointsCsv(Array.isArray(np.pricePoints) ? np.pricePoints.join(', ') : '')
    setDatesCsv(Array.isArray(np.dateLabels) ? np.dateLabels.join(', ') : '')
    setRawJsonDraft(JSON.stringify(np, null, 2))
    setLastRendered(null)
    toast.success(`Loaded "${item.label}" into editor`)
  }

  const deleteHistoryItem = async (itemId) => {
    try {
      await api('DELETE', `/api/motion/custom/history/${itemId}`)
      setHistory((prev) => prev.filter((x) => x.id !== itemId))
    } catch {}
  }

  // Extract editable fields from current propsObj + sample_props schema
  const editableFields = useMemo(() => {
    const sample = currentTpl?.sample_props || {}
    const keys = Array.from(new Set([...Object.keys(sample), ...Object.keys(propsObj || {})])).filter(
      (k) => !HIDDEN_FORM_KEYS.has(k)
    )
    return keys.map((k) => {
      const val = k in (propsObj || {}) ? propsObj[k] : emptyLike(sample[k])
      const sampleVal = sample[k]
      const type = Array.isArray(val) || Array.isArray(sampleVal)
        ? 'array'
        : typeof val === 'boolean'
          ? 'boolean'
          : typeof val === 'number' || typeof sampleVal === 'number'
            ? 'number'
            : typeof val === 'object' && val !== null
              ? 'object'
              : 'string'
      return { key: k, val, type }
    })
  }, [currentTpl, propsObj])

  // Pass preview-safe props (using base64 logoDataUri when freshly fetched so Player shows real logo)
  const previewProps = useMemo(() => {
    const p = safeClone(propsObj)
    if (p.logoDataUri) p.logoPath = p.logoDataUri
    if (p.imagePath && !p.imageUrl && editingCueTarget?.jobId) {
      p.imageUrl = `/api/roughcut/jobs/${editingCueTarget.jobId}/asset?path=${encodeURIComponent(p.imagePath)}`
    }
    if (previewLogos) p.logos = previewLogos
    return p
  }, [propsObj, previewLogos, editingCueTarget?.jobId])

  const maxSec = currentTpl?.max_duration_sec || 16
  const durFrames = Math.max(90, Math.round(durationSec * 30))

  return (
    <div className="grid min-h-0 flex-1 grid-cols-1 lg:grid-cols-[420px_1fr] xl:grid-cols-[460px_1fr] overflow-hidden">
      {/* Left Builder Controls Rail */}
      <div className="h-full overflow-y-auto border-r border-[var(--border)] bg-[var(--surface)] p-4 space-y-4">
        {/* 1. Template Picker + Duration */}
        <section className="space-y-2.5">
          <div className="flex items-center justify-between">
            <span className="text-[12px] font-semibold  text-[var(--ink-muted)]">
              1. Pick a graphic
            </span>
            {currentTpl && (
              <Tag tone={currentTpl.transparent ? 'ok' : 'neutral'}>
                {currentTpl.transparent ? 'Over your video' : 'Full screen'}
              </Tag>
            )}
          </div>
          <select
            value={tplId}
            onChange={(e) => selectTemplate(e.target.value)}
            className="w-full h-9 rounded-[8px] border border-[var(--border-strong)] bg-[var(--surface-subtle)] px-2.5 text-[13px] font-medium text-[var(--ink)] focus:outline-none focus:border-[var(--info)] cursor-pointer"
          >
            {templates.map((t) => (
              <option key={t.id} value={t.id}>
                {t.label}
              </option>
            ))}
          </select>

          {Array.isArray(currentTpl?.variants) && currentTpl.variants.length > 1 && (
            <div className="space-y-1">
              <label className="block text-[12px] font-medium text-[var(--ink-muted)]">
                Version
              </label>
              <div className="flex flex-wrap gap-1.5">
                {currentTpl.variants.map((v) => {
                  const active = String(propsObj?.variant || '') === v.id
                  return (
                    <button
                      key={v.id || 'default'}
                      type="button"
                      onClick={() => {
                        setPropsObj((prev) => {
                          const next = { ...prev }
                          if (v.id) next.variant = v.id
                          else delete next.variant
                          setRawJsonDraft(JSON.stringify(next, null, 2))
                          return next
                        })
                      }}
                      className={cn(
                        'rounded-[7px] border px-2 py-1 text-[12px] font-medium cursor-pointer transition-colors',
                        active
                          ? 'border-[var(--ink-secondary)] bg-[var(--surface-active)] text-[var(--ink)]'
                          : 'border-[var(--border-strong)] bg-[var(--surface-subtle)] text-[var(--ink-secondary)] hover:text-[var(--ink)]'
                      )}
                    >
                      {v.label}
                    </button>
                  )
                })}
              </div>
            </div>
          )}

          <div className="grid grid-cols-[1fr_92px] gap-2">
            <div>
              <label className="block text-[12px] font-medium text-[var(--ink-muted)] mb-1">
                Name
              </label>
              <Input
                value={label}
                onChange={(e) => setLabel(e.target.value)}
                placeholder="e.g. SpaceX Valuation Chart"
                className="h-8 text-[13px]"
              />
            </div>
            <div>
              <label className="block text-[12px] font-medium text-[var(--ink-muted)] mb-1">
                Seconds
              </label>
              <Input
                type="number"
                min={3.5}
                max={maxSec}
                step={0.5}
                value={durationSec}
                onChange={(e) => setDurationSec(Math.max(3, Math.min(maxSec, Number(e.target.value) || 6.5)))}
                className="h-8 text-[13px] font-mono-ui"
              />
            </div>
          </div>
        </section>

        {/* 2. Optional 1-Sentence AI Quick-Fill. Never for a receipt: those have to be his own words. */}
        {tplId !== 'call_receipt' && (
        <section className="rounded-[9px] border border-[var(--border)] bg-[var(--surface-subtle)] p-2.5 space-y-2">
          <div className="flex items-center gap-1.5 text-[12px] font-semibold text-[var(--ink)]">
            <Sparkles className="h-3.5 w-3.5" />
            <span>Fill it in with AI (optional)</span>
          </div>
          <div className="flex gap-1.5">
            <Input
              value={aiBrief}
              onChange={(e) => setAiBrief(e.target.value)}
              onKeyDown={(e) => e.key === 'Enter' && handleAiFill()}
              placeholder='e.g. "SpaceX valuation $100B to $350B" or "NVDA 1Y chart"'
              className="h-8 text-[13px] flex-1"
            />
            <Button
              variant="secondary"
              size="xs"
              onClick={handleAiFill}
              disabled={aiFilling || !aiBrief.trim()}
              className="shrink-0"
            >
              {aiFilling ? <Loader2 className="h-3 w-3 animate-spin" /> : <Sparkles className="h-3 w-3" />}
              <span>Fill</span>
            </Button>
          </div>
        </section>
        )}

        {tplId === 'call_receipt' && (
          <ReceiptFinder
            props={propsObj}
            onUse={(next) => {
              setPropsObj(next)
              setRawJsonDraft(JSON.stringify(next, null, 2))
              setLabel(`The receipt: ${next.companyName || next.ticker || ''}`)
            }}
          />
        )}

        {/* 3. Live Yahoo Finance Ticker + Private Custom Data Section (for chart templates) */}
        {isChartTpl && (
          <section className="rounded-[9px] border border-[var(--border-strong)] bg-[var(--surface-subtle)] p-3 space-y-2.5">
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-1.5 text-[12px] font-semibold  text-[var(--ink)]">
                <TrendingUp className="h-3.5 w-3.5 text-emerald-400" />
                <span>Price data</span>
              </div>
              <button
                type="button"
                onClick={loadSpaceXValuationPreset}
                className="text-[12px] font-medium text-[var(--ink-secondary)] hover:underline cursor-pointer"
                title="Load a ready-to-tweak SpaceX private valuation curve"
              >
                Use SpaceX example
              </button>
            </div>

            <div className="grid grid-cols-[1fr_76px_auto] gap-1.5">
              <Input
                value={tickerInput}
                onChange={(e) => {
                  const v = e.target.value.toUpperCase()
                  setTickerInput(v)
                  updateProp('ticker', v.replace(/^\$/, ''))
                }}
                onKeyDown={(e) => e.key === 'Enter' && handleFetchTicker()}
                placeholder="Ticker (TSLA, DXYZ, SPCX)"
                className="h-8 text-[13px] font-mono-ui uppercase"
              />
              <select
                value={timeframeInput}
                onChange={(e) => {
                  setTimeframeInput(e.target.value)
                  updateProp('timeframe', e.target.value)
                }}
                className="h-8 rounded-[7px] border border-[var(--border-strong)] bg-[var(--surface)] px-1.5 font-mono-ui text-[13px] text-[var(--ink)]"
              >
                {TIMEFRAMES.map((tf) => (
                  <option key={tf} value={tf}>
                    {tf}
                  </option>
                ))}
              </select>
              <Button
                variant="primary"
                size="xs"
                onClick={handleFetchTicker}
                disabled={fetchingTicker}
                className="h-8 px-2.5"
              >
                {fetchingTicker ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <RefreshCw className="h-3.5 w-3.5" />}
                <span>Get prices</span>
              </Button>
            </div>

            {tickerBadge && (
              <div className="flex items-center gap-1.5 text-[12px] font-mono-ui text-emerald-300">
                <Check className="h-3.5 w-3.5 shrink-0" />
                <span className="truncate">{tickerBadge}</span>
              </div>
            )}

            <button
              type="button"
              onClick={() => setShowCustomPoints((v) => !v)}
              className="flex items-center gap-1 text-[12px] text-[var(--ink-secondary)] hover:text-[var(--ink)] cursor-pointer"
            >
              {showCustomPoints ? <ChevronDown className="h-3.5 w-3.5" /> : <ChevronRight className="h-3.5 w-3.5" />}
              <span>Your own numbers, for private companies</span>
            </button>

            {badSeries && <p role="alert" className="text-xs text-amber-300">{seriesError}</p>}
            {showCustomPoints && (
              <div className="space-y-2 pt-1 border-t border-[var(--border)]">
                <div>
                  <label className="block text-[12px] text-[var(--ink-muted)] mb-1">
                    Values (comma-separated numbers, e.g. 74, 100, 127, 180, 210, 350)
                  </label>
                  <Input
                    value={pointsCsv}
                    onChange={(e) => applyCustomPoints(e.target.value, datesCsv)}
                    placeholder="74, 100, 127, 180, 210, 350"
                    className="h-8 font-mono-ui text-[13px]"
                  />
                </div>
                <div>
                  <label className="block text-[12px] text-[var(--ink-muted)] mb-1">
                    Dates (comma-separated, e.g. 2021, 2022, 2023, 2024, 2025)
                  </label>
                  <Input
                    value={datesCsv}
                    onChange={(e) => applyCustomPoints(pointsCsv, e.target.value)}
                    placeholder="2021, 2022, 2023, 2024, 2025"
                    className="h-8 font-mono-ui text-[13px]"
                  />
                </div>
              </div>
            )}
          </section>
        )}

        {/* The confirmed logos, drawn beside company names */}
        <section className="space-y-2">
          <button
            type="button"
            onClick={() => setShowLogoMgr((v) => !v)}
            className="flex items-center gap-1 text-[12px] text-[var(--ink-secondary)] hover:text-[var(--ink)] cursor-pointer"
          >
            {showLogoMgr ? <ChevronDown className="h-3.5 w-3.5" /> : <ChevronRight className="h-3.5 w-3.5" />}
            <span>Company logos ({customLogos.length})</span>
          </button>
          {showLogoMgr && (
            <div className="space-y-2">
              <div className="flex items-center gap-1.5">
                <Input
                  value={logoTicker}
                  onChange={(e) => setLogoTicker(e.target.value.toUpperCase())}
                  placeholder={tickerInput || 'Ticker or company'}
                  className="h-7 w-40 text-[12px]"
                />
                <label className="inline-flex h-7 items-center gap-1 rounded-[6px] border border-[var(--border-strong)] bg-[var(--surface)] px-2.5 text-[12px] font-medium text-[var(--ink)] hover:bg-amber-500/20 cursor-pointer">
                  {uploadingLogo ? <Loader2 className="h-3 w-3 animate-spin" /> : <Plus className="h-3 w-3" />}
                  <span>Add logo</span>
                  <input
                    type="file"
                    accept="image/*"
                    className="hidden"
                    onChange={(e) => {
                      handleUploadCustomLogo(e.target.files?.[0])
                      e.target.value = ''
                    }}
                  />
                </label>
              </div>
              {customLogos.length > 0 && (
                <div className="flex flex-wrap gap-1.5">
                  {customLogos.map((lg) => (
                    <div
                      key={lg.ticker}
                      className="inline-flex items-center gap-1.5 rounded-[6px] border border-[var(--border)] bg-[var(--surface)] px-2 py-1 text-[12px]"
                    >
                      <img src={lg.url} alt={lg.ticker} className="h-6 w-6 rounded-[5px] object-contain" />
                      <span className="font-mono-ui font-semibold text-[var(--ink)]">{lg.ticker}</span>
                      <button
                        type="button"
                        onClick={() => handleDeleteCustomLogo(lg)}
                        className="text-[var(--ink-muted)] hover:text-[var(--brand)] cursor-pointer"
                        title={`Remove the ${lg.ticker} logo`}
                        aria-label={`Remove the ${lg.ticker} logo`}
                      >
                        ×
                      </button>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}
        </section>

        {/* 4. Structured Editable Fields */}
        <section className="space-y-2.5 border-t border-[var(--border)] pt-3">
          <div className="flex items-center justify-between">
            <span className="text-[12px] font-semibold  text-[var(--ink-muted)]">
              2. Change the words and numbers
            </span>
            <button
              type="button"
              onClick={() => setShowRawJson((v) => !v)}
              className="inline-flex items-center gap-1 text-[12px] text-[var(--info)] hover:underline cursor-pointer"
            >
              <Code2 className="h-3 w-3" />
              <span>{showRawJson ? 'Hide raw data' : 'Raw data'}</span>
            </button>
          </div>

          <div className="space-y-2.5">
            {editableFields.map(({ key, val, type }) => {
              const rowSpec = GRAPHIC_ROWS[tplId]
              if (rowSpec?.key === key) {
                return <GraphicRows key={key} spec={rowSpec} value={val} onChange={(rows) => updateProp(key, rows)} />
              }
              if (type === 'boolean') {
                return (
                  <div key={key} className="pt-0.5">
                    <ToggleSwitch
                      checked={Boolean(val)}
                      onCheckedChange={(v) => updateProp(key, v)}
                      label={prettyFieldLabel(key)}
                    />
                  </div>
                )
              }
              if (key === 'sentiment') {
                return (
                  <div key={key}>
                    <label className="block text-[12px] font-medium text-[var(--ink-muted)] mb-1">
                      Color
                    </label>
                    <select
                      value={String(val || 'gold')}
                      onChange={(e) => updateProp(key, e.target.value)}
                      className="w-full h-8 rounded-[7px] border border-[var(--border-strong)] bg-[var(--surface-subtle)] px-2 text-[13px] text-[var(--ink)]"
                    >
                      <option value="gold">Gold</option>
                      <option value="bullish">Green</option>
                      <option value="bearish">Red</option>
                      <option value="neutral">Grey</option>
                    </select>
                  </div>
                )
              }
              if (type === 'number') {
                return (
                  <div key={key}>
                    <label className="block text-[12px] font-medium text-[var(--ink-muted)] mb-1">
                      {prettyFieldLabel(key)}
                    </label>
                    <Input
                      type="number"
                      step="any"
                      value={val ?? ''}
                      onChange={(e) => {
                        const n = parseFloat(e.target.value)
                        updateProp(key, Number.isFinite(n) ? n : 0)
                      }}
                      className="h-8 font-mono-ui text-[13px]"
                    />
                  </div>
                )
              }
              if (type === 'array' || type === 'object') {
                const isSimpleStringArr = Array.isArray(val) && val.every((x) => typeof x === 'string')
                if (isSimpleStringArr) {
                  return (
                    <div key={key}>
                      <label className="block text-[12px] font-medium text-[var(--ink-muted)] mb-1">
                        {prettyFieldLabel(key)} (one per line)
                      </label>
                      <textarea
                        rows={Math.max(2, Math.min(5, val.length + 1))}
                        value={val.join('\n')}
                        onChange={(e) =>
                          updateProp(
                            key,
                            e.target.value
                              .split('\n')
                              .map((x) => x.trim())
                              .filter(Boolean)
                          )
                        }
                        className="w-full rounded-[7px] border border-[var(--border-strong)] bg-[var(--bg)] p-2 text-[13px] text-[var(--ink)] focus:outline-none focus:border-[var(--info)]"
                      />
                    </div>
                  )
                }
                return (
                  <div key={key}>
                    <label className="block text-[12px] font-medium text-[var(--ink-muted)] mb-1">
                      {prettyFieldLabel(key)} (structured JSON)
                    </label>
                    <textarea
                      rows={4}
                      spellCheck={false}
                      defaultValue={JSON.stringify(val, null, 2)}
                      key={`${tplId}_${key}_${JSON.stringify(val).length}`}
                      onBlur={(e) => {
                        try {
                          updateProp(key, JSON.parse(e.target.value))
                        } catch {
                          toast.error(`Invalid JSON in ${key}`)
                        }
                      }}
                      className="w-full rounded-[7px] border border-[var(--border-strong)] bg-[var(--bg)] p-2 font-mono-ui text-[12px] text-[var(--ink)] focus:outline-none focus:border-[var(--info)]"
                    />
                  </div>
                )
              }
              const isLong = key === 'quote' || key === 'subline' || key === 'body' || String(val || '').length > 55
              return (
                <div key={key}>
                  <label className="block text-[12px] font-medium text-[var(--ink-muted)] mb-1">
                    {graphicLabel(tplId, key) || prettyFieldLabel(key)}
                  </label>
                  {isLong ? (
                    <textarea
                      rows={2}
                      value={String(val ?? '')}
                      onChange={(e) => updateProp(key, e.target.value)}
                      className="w-full rounded-[7px] border border-[var(--border-strong)] bg-[var(--bg)] p-2 text-[13px] text-[var(--ink)] focus:outline-none focus:border-[var(--info)]"
                    />
                  ) : (
                    <Input
                      value={String(val ?? '')}
                      onChange={(e) => updateProp(key, e.target.value)}
                      className="h-8 text-[13px]"
                    />
                  )}
                </div>
              )
            })}
          </div>

          {showRawJson && (
            <div className="space-y-1.5 pt-2 border-t border-[var(--border)]">
              <textarea
                rows={8}
                spellCheck={false}
                value={rawJsonDraft}
                onChange={(e) => {
                  setRawJsonDraft(e.target.value)
                  try {
                    const parsed = JSON.parse(e.target.value)
                    if (parsed && typeof parsed === 'object' && !Array.isArray(parsed)) {
                      setPropsObj(parsed)
                      setRawJsonErr('')
                    }
                  } catch (err) {
                    setRawJsonErr(err.message)
                  }
                }}
                className="w-full rounded-[8px] border border-[var(--border-strong)] bg-[var(--bg)] p-2.5 font-mono-ui text-[12px] text-[var(--ink)]"
              />
              {rawJsonErr && <div className="text-[12px] text-rose-400">{rawJsonErr}</div>}
            </div>
          )}
        </section>
      </div>

      {/* Right Live Preview, Render & Export Stage */}
      <div className="flex min-h-0 flex-1 flex-col overflow-y-auto bg-[var(--bg)] p-4 space-y-4">
        {editingCueTarget && (
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-[10px] border border-sky-500/40 bg-sky-500/12 px-3.5 py-2.5 text-[13px]">
            <div className="min-w-0">
              <div className="font-semibold text-sky-200">
                Editing Rough Cut Cue on {editingCueTarget.videoFilename}
              </div>
              <div className="font-mono-ui text-[12px] text-sky-300/80">
                @{Math.floor((editingCueTarget.startSec || 0) / 60)}:{String(Math.floor((editingCueTarget.startSec || 0) % 60)).padStart(2, '0')} · Updates &amp; re-renders ONLY this single cue
              </div>
            </div>
            <div className="flex items-center gap-2 shrink-0">
              <Button
                variant="primary"
                size="xs"
                onClick={handleUpdateExistingRoughCutCue}
                disabled={updatingCue}
              >
                {updatingCue ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Check className="h-3.5 w-3.5" />}
                <span>{updatingCue ? 'Updating…' : 'Save and update the video'}</span>
              </Button>
              {onReturnToRoughCut && (
                <Button
                  variant="secondary"
                  size="xs"
                  onClick={() => onReturnToRoughCut(editingCueTarget.jobId)}
                >
                  ← Back to Rough Cut
                </Button>
              )}
              {onClearEditingCue && (
                <Button variant="ghost" size="xs" onClick={onClearEditingCue}>
                  Cancel
                </Button>
              )}
            </div>
          </div>
        )}
        {/* Live 16:9 Remotion Preview */}
        <div className="shrink-0 rounded-[12px] border border-[var(--border)] bg-[var(--surface)] overflow-hidden">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--border)] px-3.5 py-2">
            <div className="flex items-center gap-2 min-w-0">
              <Film className="h-3.5 w-3.5 text-[var(--ink-muted)] shrink-0" />
              <span className="truncate text-[13px] font-semibold text-[var(--ink)]">
                Preview: {currentTpl?.label}
              </span>
            </div>
            <div className="flex items-center gap-2.5">
              <select
                value={presetId}
                onChange={(e) => setPresetId(e.target.value)}
                className="h-7 rounded-[6px] border border-[var(--border-strong)] bg-[var(--surface-subtle)] px-2 text-[12px] text-[var(--ink)]"
              >
                <option value="active">Your style</option>
                {presets.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name}
                  </option>
                ))}
              </select>
              {currentTpl?.transparent && (
                <ToggleSwitch checked={showChecker} onCheckedChange={setShowChecker} label="Alpha Grid" />
              )}
            </div>
          </div>

          <div
            className="relative aspect-video w-full max-h-[460px] mx-auto overflow-hidden"
            style={
              currentTpl?.transparent && showChecker
                ? CHECKER_BG
                : { background: effectiveStyle?.colors?.bgNavy || '#050B2F' }
            }
          >
            {currentTpl && (
              <Player
                key={`${currentTpl.id}_${presetId}_${durFrames}`}
                component={DynamicMotionClip}
                inputProps={{
                  template: currentTpl.id,
                  durationSec,
                  transparent: Boolean(currentTpl.transparent),
                  props: previewProps,
                  style: effectiveStyle,
                  look,
                  backdrop: look === 'clean' ? PLAIN_BACKDROP : null,
                }}
                durationInFrames={durFrames}
                compositionWidth={1920}
                compositionHeight={1080}
                fps={30}
                controls
                autoPlay
                loop
                acknowledgeRemotionLicense
                style={{ width: '100%', height: '100%' }}
              />
            )}
          </div>

          {/* Primary Export + Send to Rough Cut Bar */}
          <div className="flex flex-wrap items-center justify-between gap-3 border-t border-[var(--border)] bg-[var(--surface-subtle)] px-3.5 py-2.5">
            <div className="flex flex-wrap items-center gap-2">
              <Button
                variant="primary"
                size="sm"
                onClick={() => handleRender(true)}
                disabled={rendering}
              >
                {rendering ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Download className="h-3.5 w-3.5" />}
                <span>
                  {rendering
                    ? 'Making it, about 8 seconds…'
                    : 'Make and show the file'}
                </span>
              </Button>
              <Button
                variant="secondary"
                size="sm"
                onClick={() => handleReveal(lastRendered?.path || '')}
                title={`Open ${outDir} in Finder`}
              >
                <FolderOpen className="h-3.5 w-3.5" />
                <span>Open folder</span>
              </Button>
            </div>

            {/* Optional 1-Click Send to Rough Cut V3 */}
            {roughCuts.length > 0 && (
              <div className="flex flex-wrap items-center gap-1.5">
                <select
                  value={targetJobId}
                  onChange={(e) => setTargetJobId(e.target.value)}
                  className="h-8 max-w-[190px] rounded-[7px] border border-[var(--border-strong)] bg-[var(--surface)] px-2 text-[13px] text-[var(--ink)]"
                >
                  {roughCuts.map((j) => (
                    <option key={j.id} value={j.id}>
                      {j.video_filename || j.id}
                    </option>
                  ))}
                </select>
                <Input
                  value={targetTimecode}
                  onChange={(e) => setTargetTimecode(e.target.value)}
                  placeholder="mm:ss"
                  title="Timestamp on Rough Cut timeline (mm:ss)"
                  className="h-8 w-16 font-mono-ui text-[13px] text-center"
                />
                <Button
                  variant="secondary"
                  size="sm"
                  onClick={handleSendToRoughCut}
                  disabled={sendingToRc || rendering}
                  title="Render (if needed) and drop directly onto V3 of this Rough Cut"
                >
                  {sendingToRc ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Send className="h-3.5 w-3.5" />}
                  <span>Add to video</span>
                </Button>
              </div>
            )}
          </div>
        </div>

        {/* Recent Standalone Custom Graphics Library */}
        <div className="rounded-[12px] border border-[var(--border)] bg-[var(--surface)] p-3.5 space-y-2.5">
          <div className="flex items-center justify-between gap-2">
            <div>
              <div className="text-[13px] font-semibold text-[var(--ink)]">
                Graphics you made ({history.length})
              </div>
              <div className="font-mono-ui text-[12px] text-[var(--ink-muted)]">
                Saved to {outDir}. Drag them straight into Resolve.
              </div>
            </div>
          </div>

          {history.length === 0 ? (
            <div className="rounded-[8px] border border-dashed border-[var(--border)] py-6 text-center text-[13px] text-[var(--ink-muted)]">
              No custom renders yet — pick a ticker or template on the left and click <strong>Make and show the file</strong>.
            </div>
          ) : (
            <div className="space-y-1.5">
              {history.map((it) => (
                <div
                  key={it.id}
                  className="flex flex-wrap items-center justify-between gap-2 rounded-[8px] border border-[var(--border)] bg-[var(--surface-subtle)] px-3 py-2"
                >
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center gap-2">
                      <span className="truncate text-[13px] font-semibold text-[var(--ink)]">{it.label}</span>
                      {it.transparent && <Tag tone="neutral">Over your video</Tag>}
                      <span className="font-mono-ui text-[12px] text-[var(--ink-muted)]">
                        {it.duration_sec}s · {it.size_mb} MB · {it.created_at}
                      </span>
                    </div>
                    <div className="truncate font-mono-ui text-[12px] text-[var(--ink-muted)]">
                      {it.filename}
                    </div>
                  </div>
                  <div className="flex items-center gap-1.5 shrink-0">
                    <Button variant="ghost" size="xs" onClick={() => loadHistoryItem(it)}>
                      <Plus className="h-3 w-3" />
                      <span>Change it</span>
                    </Button>
                    <Button variant="secondary" size="xs" onClick={() => handleReveal(it.path)}>
                      <FolderOpen className="h-3 w-3" />
                      <span>Show file</span>
                    </Button>
                    <Button variant="ghost" size="icon-xs" onClick={() => deleteHistoryItem(it.id)} title="Remove from list">
                      <Trash2 className="h-3.5 w-3.5 text-[var(--ink-muted)]" />
                    </Button>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  )
}

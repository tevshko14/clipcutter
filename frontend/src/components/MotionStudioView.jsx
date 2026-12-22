import React, { useState, useEffect, useMemo, useRef, useCallback } from 'react'
import { Player, Thumbnail } from '@remotion/player'
import { DynamicMotionClip } from '@motion/DynamicMotionClip'
import {
  Check,
  ChevronDown,
  Code2,
  Eye,
  Film,
  Grid2x2,
  Layers,
  MapPin,
  Palette,
  Pause,
  Play,
  Plus,
  RotateCcw,
  Save,
  Search,
  Sliders,
  Sparkles,
  Trash2,
  Type,
  X,
} from 'lucide-react'
import { toast } from 'sonner'
import { api } from '@/lib/api'
import { cn } from '@/lib/utils'
import { Button, Input, SegmentedControl, Tag, ToggleSwitch } from '@/components/ui/primitives'
import { CustomMotionBuilder } from './CustomMotionBuilder'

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

const COLOR_FIELDS = [
  { key: 'bgNavy', label: 'Primary Canvas', hint: 'Main background surface' },
  { key: 'bgDeep', label: 'Deep Canvas', hint: 'Gradient shadow depth' },
  { key: 'gold', label: 'Primary Accent', hint: 'Borders, hairlines, pills' },
  { key: 'goldBright', label: 'Highlight Accent', hint: 'Badges, highlights, active arcs' },
  { key: 'bullish', label: 'Bullish / Up', hint: 'Positive bars, beats, gains' },
  { key: 'bearish', label: 'Bearish / Risk', hint: 'Drawdowns, alerts, risks' },
  { key: 'text', label: 'Primary Ink', hint: 'Headlines & card copy' },
  { key: 'textMuted', label: 'Muted Ink', hint: 'Subtitles, axis ticks, notes' },
]

const DEFAULT_STAGE_IDS = ['stat_hero', 'geo_map_story', 'stock_price_trace', 'lower_third_stat']

function safeJsonClone(obj) {
  try {
    return JSON.parse(JSON.stringify(obj))
  } catch {
    return obj
  }
}

function LazyThumbnailCard({
  tpl,
  styleTokens,
  look,
  selected,
  onSelect,
  onToggleEnabled,
}) {
  const hostRef = useRef(null)
  const [visible, setVisible] = useState(false)
  const [hovered, setHovered] = useState(false)

  useEffect(() => {
    const el = hostRef.current
    if (!el || typeof IntersectionObserver === 'undefined') {
      setVisible(true)
      return
    }
    const obs = new IntersectionObserver(
      (entries) => {
        if (entries.some((e) => e.isIntersecting)) {
          setVisible(true)
          obs.disconnect()
        }
      },
      { rootMargin: '180px' }
    )
    obs.observe(el)
    return () => obs.disconnect()
  }, [])

  const durationInFrames = Math.max(90, Math.round((tpl.default_duration_sec || 6.5) * 30))
  const heroFrame = Math.min(durationInFrames - 5, Math.max(15, Number(tpl.preview_frame || 72)))
  const inputProps = useMemo(
    () => ({
      template: tpl.id,
      durationSec: tpl.default_duration_sec || 6.5,
      transparent: Boolean(tpl.transparent),
      props: tpl.sample_props || {},
      style: styleTokens,
      look,
    }),
    [tpl.id, tpl.default_duration_sec, tpl.transparent, tpl.sample_props, styleTokens, look]
  )

  return (
    <div
      ref={hostRef}
      onMouseEnter={() => setHovered(true)}
      onMouseLeave={() => setHovered(false)}
      onClick={() => onSelect(tpl.id)}
      className={cn(
        'group flex flex-col overflow-hidden rounded-[11px] border bg-[var(--surface)] transition-all duration-150 cursor-pointer',
        selected
          ? 'border-[var(--info)] ring-2 ring-[var(--info)]/25'
          : 'border-[var(--border)] hover:border-[var(--border-strong)]',
        !tpl.enabled && 'opacity-60'
      )}
    >
      {/* 16:9 Live Vector Preview Frame */}
      <div
        role="button"
        tabIndex={0}
        aria-label={'Inspect ' + tpl.label}
        aria-expanded={selected}
        onKeyDown={(e) => {
          if (e.key === 'Enter' || e.key === ' ') {
            e.preventDefault()
            onSelect(tpl.id)
          }
        }}
        className="relative aspect-video w-full overflow-hidden border-b border-[var(--border)] focus-visible:outline-offset-[-3px]"
        style={tpl.transparent ? CHECKER_BG : { background: styleTokens?.colors?.bgNavy || '#050B2F' }}
      >
        {visible ? (
          hovered ? (
            <Player
              component={DynamicMotionClip}
              inputProps={inputProps}
              durationInFrames={durationInFrames}
              compositionWidth={1920}
              compositionHeight={1080}
              fps={30}
              autoPlay
              loop
              acknowledgeRemotionLicense
              style={{ width: '100%', height: '100%' }}
            />
          ) : (
            <Thumbnail
              component={DynamicMotionClip}
              inputProps={inputProps}
              compositionWidth={1920}
              compositionHeight={1080}
              durationInFrames={durationInFrames}
              fps={30}
              frameToDisplay={heroFrame}
              acknowledgeRemotionLicense
              style={{ width: '100%', height: '100%' }}
            />
          )
        ) : (
          <div className="flex h-full w-full items-center justify-center text-[11px] text-[var(--ink-muted)]">
            Loading preview…
          </div>
        )}

        <div className="pointer-events-none absolute bottom-2 right-2 opacity-0 transition-opacity group-hover:opacity-100">
          <span className="inline-flex items-center gap-1 rounded-[5px] bg-black/75 px-2 py-0.5 text-[10px] font-medium text-white">
            <Play className="h-2.5 w-2.5 fill-current" /> Live
          </span>
        </div>
      </div>

      {/* Card Meta Footer */}
      <div className="flex flex-1 flex-col justify-between gap-2 p-3">
        <div>
          <div className="flex items-start justify-between gap-2">
            <div className="min-w-0">
              <div className="truncate text-[13px] font-semibold text-[var(--ink)]">{tpl.label}</div>
              <div className="font-mono-ui text-[10.5px] text-[var(--ink-muted)]">{tpl.id}</div>
            </div>
            {tpl.director_selectable !== false && (
              <div
                onClick={(e) => e.stopPropagation()}
                title={tpl.enabled ? 'Enabled for AI Motion Director' : 'Disabled for AI Motion Director'}
              >
                <ToggleSwitch
                  ariaLabel={'Use ' + tpl.label + ' in AI Motion Director'}
                  checked={tpl.enabled}
                  onCheckedChange={(v) => onToggleEnabled(tpl.id, v)}
                />
              </div>
            )}
          </div>
          <p className="mt-1.5 line-clamp-2 text-[11.5px] leading-[1.4] text-[var(--ink-secondary)]">
            {tpl.when_ai_uses}
          </p>
        </div>

        <div className="flex items-center justify-between gap-2 border-t border-[var(--border)] pt-2">
          <div className="flex items-center gap-1.5 min-w-0">
            <Tag tone={tpl.transparent ? 'ok' : 'neutral'}>
              {tpl.transparent ? 'Alpha .mov' : 'Full .mp4'}
            </Tag>
            {tpl.category === 'editorial' && <Tag tone="danger">Vox Code</Tag>}
          </div>
          <div className="flex items-center gap-1.5 shrink-0">
            {tpl.max_per_video != null ? (
              <Tag tone="warn">Cap {tpl.max_per_video}/vid</Tag>
            ) : (
              <Tag tone="neutral">Unlimited</Tag>
            )}
          </div>
        </div>
      </div>
    </div>
  )
}

export function MotionStudioView({
  pendingCueEdit = null,
  onClearPendingCueEdit = null,
  onReturnToRoughCut = null,
}) {
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [mode, setMode] = useState('gallery') // 'gallery' | 'builder' | 'style'
  const [builderInitTpl, setBuilderInitTpl] = useState('stock_price_trace')
  const [builderInitProps, setBuilderInitProps] = useState(null)
  const [editingCueTarget, setEditingCueTarget] = useState(null)

  useEffect(() => {
    if (pendingCueEdit?.cue) {
      setBuilderInitTpl(pendingCueEdit.cue.template || 'stock_price_trace')
      setBuilderInitProps(pendingCueEdit.cue.props || {})
      setEditingCueTarget({
        jobId: pendingCueEdit.jobId,
        videoFilename: pendingCueEdit.videoFilename,
        cueId: pendingCueEdit.cue.id,
        template: pendingCueEdit.cue.template || 'stock_price_trace',
        label: pendingCueEdit.cue.label,
        durationSec: Number(pendingCueEdit.cue.duration_sec || 6.5),
        startSec: Number(pendingCueEdit.cue.start_sec || 0),
      })
      setMode('builder')
    }
  }, [pendingCueEdit?.ts])

  // Backend-hydrated Motion Studio state
  const [categories, setCategories] = useState([])
  const [templates, setTemplates] = useState([])
  const [style, setStyle] = useState(null)
  const [look, setLook] = useState('clean') // the look renders will use
  const [defaultStyle, setDefaultStyle] = useState(null)
  const [templateRules, setTemplateRules] = useState({})
  const [presets, setPresets] = useState([])
  const [customPresets, setCustomPresets] = useState([])
  const [fontPairings, setFontPairings] = useState([])
  const [springPresets, setSpringPresets] = useState([])
  const [dirty, setDirty] = useState(false)

  // Gallery filters & inspector state
  const [catFilter, setCatFilter] = useState('all')
  const [statusFilter, setStatusFilter] = useState('all') // 'all' | 'enabled' | 'disabled'
  const [search, setSearch] = useState('')
  const [selectedId, setSelectedId] = useState(null)
  const [inspectorChecker, setInspectorChecker] = useState(true)
  const [inspectorPresetId, setInspectorPresetId] = useState('active')
  const [propsDraft, setPropsDraft] = useState('')
  const [propsError, setPropsError] = useState('')
  const [propsOverride, setPropsOverride] = useState(null)

  // Style Studio live multi-template stage state
  const [stageSlots, setStageSlots] = useState(DEFAULT_STAGE_IDS)
  const [stagePlaying, setStagePlaying] = useState(true)
  const [stageFrame, setStageFrame] = useState(76)
  const [newPresetName, setNewPresetName] = useState('')
  const [showSavePreset, setShowSavePreset] = useState(false)

  const loadStudio = useCallback(async () => {
    setLoading(true)
    try {
      const d = await api('GET', '/api/motion/studio')
      if (d?.ok) {
        setCategories(d.categories || [])
        setTemplates(d.templates || [])
        setStyle(d.style)
        setDefaultStyle(d.default_style)
        setLook(d.look || 'clean')
        setTemplateRules(d.template_rules || {})
        setPresets(d.presets || [])
        setCustomPresets(d.custom_presets || [])
        setFontPairings(d.font_pairings || [])
        setSpringPresets(d.spring_presets || [])
        setDirty(false)
      }
    } catch (e) {
      toast.error('Failed to load Motion Studio config')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    loadStudio()
  }, [loadStudio])

  // Merge live templateRules onto templates list so toggles/caps update instantaneously
  const enrichedTemplates = useMemo(() => {
    return templates.map((t) => {
      const r = templateRules[t.id]
      return {
        ...t,
        enabled: r && typeof r.enabled === 'boolean' ? r.enabled : t.enabled !== false,
        max_per_video: r && 'max_per_video' in r ? r.max_per_video : t.default_cap ?? null,
      }
    })
  }, [templates, templateRules])

  const templateMap = useMemo(() => {
    const m = {}
    for (const t of enrichedTemplates) m[t.id] = t
    return m
  }, [enrichedTemplates])

  const selectedTemplate = selectedId ? templateMap[selectedId] || null : null

  // Sync propsDraft when selected template changes
  useEffect(() => {
    if (selectedTemplate) {
      setPropsDraft(JSON.stringify(selectedTemplate.sample_props || {}, null, 2))
      setPropsOverride(null)
      setPropsError('')
    }
  }, [selectedTemplate?.id])

  const filteredTemplates = useMemo(() => {
    const q = search.trim().toLowerCase()
    return enrichedTemplates.filter((t) => {
      if (catFilter !== 'all' && t.category !== catFilter) return false
      if (statusFilter === 'enabled' && !t.enabled) return false
      if (statusFilter === 'disabled' && t.enabled) return false
      if (!q) return true
      return (
        t.id.toLowerCase().includes(q) ||
        t.label.toLowerCase().includes(q) ||
        (t.when_ai_uses || '').toLowerCase().includes(q) ||
        (t.category_label || '').toLowerCase().includes(q)
      )
    })
  }, [enrichedTemplates, catFilter, statusFilter, search])

  const enabledCount = useMemo(
    () => enrichedTemplates.filter((t) => t.enabled).length,
    [enrichedTemplates]
  )

  const updateStyle = useCallback((patch) => {
    setStyle((prev) => {
      const cur = prev || defaultStyle || {}
      return {
        ...cur,
        ...patch,
        colors: patch.colors ? { ...(cur.colors || {}), ...patch.colors } : cur.colors,
      }
    })
    setDirty(true)
  }, [defaultStyle])

  const applyPreset = useCallback((preset) => {
    if (!preset?.style) return
    setStyle(safeJsonClone(preset.style))
    setDirty(true)
    toast.success(`Loaded "${preset.name}" — click Save Changes to lock as channel default`)
  }, [])

  const updateTemplateRule = useCallback((tid, patch) => {
    setTemplateRules((prev) => {
      const existing = prev[tid] || {
        enabled: templateMap[tid]?.enabled ?? true,
        max_per_video: templateMap[tid]?.default_cap ?? null,
      }
      return {
        ...prev,
        [tid]: { ...existing, ...patch },
      }
    })
    setDirty(true)
  }, [templateMap])

  const saveAll = useCallback(async () => {
    if (!style) return
    setSaving(true)
    try {
      const d = await api('PUT', '/api/motion/studio', {
        style,
        template_rules: templateRules,
        custom_presets: customPresets,
      })
      if (d?.ok) {
        setStyle(d.style)
        setTemplates(d.templates || [])
        setTemplateRules(d.template_rules || {})
        setPresets(d.presets || [])
        setCustomPresets(d.custom_presets || [])
        setDirty(false)
        toast.success('Motion Studio saved — applies to all future local renders & AI Director plans')
      } else {
        toast.error(d?.error || 'Could not save Motion Studio settings')
      }
    } catch {
      toast.error('Failed to save Motion Studio settings')
    } finally {
      setSaving(false)
    }
  }, [style, templateRules, customPresets])

  const resetDefaults = useCallback(async () => {
    setSaving(true)
    try {
      const d = await api('PUT', '/api/motion/studio', {
        reset_defaults: true,
        reset_rules: false,
      })
      if (d?.ok) {
        setStyle(d.style)
        setDirty(false)
        toast.success('Restored Official Royal Navy & Brushed Gold defaults')
      }
    } catch {
      toast.error('Reset failed')
    } finally {
      setSaving(false)
    }
  }, [])

  const saveAsCustomPreset = useCallback(() => {
    const nm = newPresetName.trim()
    if (!nm || !style) return
    const slug = nm.toLowerCase().replace(/[^a-z0-9_-]+/g, '_').replace(/^_|_$/g, '') || `custom_${Date.now()}`
    const nextPreset = {
      id: slug,
      name: nm,
      tagline: `${style.surface_mode === 'editorial_paper' ? 'Editorial Paper' : 'Glass'} · ${style.font_pairing}`,
      builtin: false,
      style: { ...safeJsonClone(style), preset_id: slug },
    }
    const nextCustoms = [...customPresets.filter((p) => p.id !== slug), nextPreset]
    setCustomPresets(nextCustoms)
    setPresets((prev) => [...prev.filter((p) => p.builtin), ...nextCustoms])
    setStyle(nextPreset.style)
    setNewPresetName('')
    setShowSavePreset(false)
    setDirty(true)
    toast.success(`Added preset "${nm}" — click Save Changes to persist`)
  }, [newPresetName, style, customPresets])

  const deleteCustomPreset = useCallback((pid) => {
    const nextCustoms = customPresets.filter((p) => p.id !== pid)
    setCustomPresets(nextCustoms)
    setPresets((prev) => prev.filter((p) => p.id !== pid))
    setDirty(true)
  }, [customPresets])

  // Resolve style for Inspector preview (either current live style or a quick comparison preset)
  const inspectorStyle = useMemo(() => {
    if (inspectorPresetId === 'active') return style
    const found = presets.find((p) => p.id === inspectorPresetId)
    return found?.style || style
  }, [inspectorPresetId, presets, style])

  const activePresetMeta = useMemo(() => {
    return presets.find((p) => p.id === style?.preset_id) || null
  }, [presets, style?.preset_id])

  const handlePropsDraftChange = (val) => {
    setPropsDraft(val)
    try {
      const parsed = JSON.parse(val)
      if (parsed && typeof parsed === 'object' && !Array.isArray(parsed)) {
        setPropsOverride(parsed)
        setPropsError('')
      } else {
        setPropsError('Props must be a JSON object { ... }')
      }
    } catch (e) {
      setPropsError(e.message)
    }
  }

  if (loading || !style) {
    return (
      <div className="flex h-full items-center justify-center text-[13px] text-[var(--ink-muted)]">
        Loading Motion Graphic Studio…
      </div>
    )
  }

  return (
    <div className="flex h-full min-h-0 flex-col bg-[var(--bg)] text-[var(--ink)]">
      {/* Top Studio Bar */}
      <header className="flex shrink-0 flex-wrap items-center justify-between gap-2.5 border-b border-[var(--border)] bg-[var(--surface)] px-4 py-2.5">
        <div className="flex items-center gap-3 min-w-0">
          <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-[8px] border border-amber-500/35 bg-amber-500/12 text-amber-400">
            <Layers className="h-4 w-4" />
          </div>
          <div className="min-w-0">
            <div className="flex items-center gap-2">
              <h1 className="truncate text-[14.5px] font-semibold tracking-[-0.02em] text-[var(--ink)]">
                Motion Studio
              </h1>
              <Tag tone="ok">{enabledCount}/{enrichedTemplates.length} active</Tag>
              {activePresetMeta && (
                <span className="hidden lg:inline-flex items-center gap-1.5 rounded-full border border-[var(--border)] bg-[var(--surface-subtle)] px-2 py-0.5 text-[11px] text-[var(--ink-secondary)]">
                  <span
                    className="h-2 w-2 rounded-full"
                    style={{ background: style.colors?.gold || '#E3AD5B' }}
                  />
                  {activePresetMeta.name}
                </span>
              )}
            </div>
            <p className="hidden sm:block truncate text-[11.5px] text-[var(--ink-muted)]">
              Live Remotion gallery, no-code brand tokens &amp; Vox-style pure-code templates
            </p>
          </div>
        </div>

        <div className="flex items-center gap-2">
          <SegmentedControl
            value={mode}
            onChange={setMode}
            options={[
              { value: 'gallery', label: `Template Gallery (${enrichedTemplates.length})` },
              { value: 'builder', label: '✨ Create Custom' },
              { value: 'style', label: 'Brand & Style Studio' },
            ]}
          />
          <Button
            variant="ghost"
            size="sm"
            onClick={resetDefaults}
            disabled={saving}
            title="Restore Official Royal Navy & Brushed Gold defaults"
          >
            <RotateCcw className="h-3.5 w-3.5" />
            <span className="hidden xl:inline">Reset</span>
          </Button>
          <Button
            variant={dirty ? 'brand' : 'primary'}
            size="sm"
            onClick={saveAll}
            disabled={saving}
          >
            <Save className="h-3.5 w-3.5" />
            <span>{saving ? 'Saving…' : dirty ? 'Save Changes' : 'Saved'}</span>
          </Button>
        </div>
      </header>

      {/* ══════════════════ TAB 1: TEMPLATE GALLERY ══════════════════ */}
      {mode === 'gallery' && (
        <div className="flex min-h-0 flex-1 overflow-hidden">
          {/* Left / Main Gallery Column */}
          <div className={cn('flex min-w-0 flex-1 flex-col overflow-hidden', selectedTemplate && 'max-lg:hidden')}>
            {/* Filter & Search Bar */}
            <div className="flex shrink-0 flex-wrap items-center justify-between gap-2 border-b border-[var(--border)] bg-[var(--surface-subtle)] px-4 py-2">
              <div className="flex flex-wrap items-center gap-1">
                {categories.map((cat) => {
                  const count =
                    cat.id === 'all'
                      ? enrichedTemplates.length
                      : enrichedTemplates.filter((t) => t.category === cat.id).length
                  const active = catFilter === cat.id
                  return (
                    <button
                      key={cat.id}
                      type="button"
                      onClick={() => setCatFilter(cat.id)}
                      className={cn(
                        'inline-flex items-center gap-1.5 rounded-[7px] px-2.5 py-1 text-[11.5px] font-medium cursor-pointer transition-colors',
                        active
                          ? 'bg-[var(--cta-bg)] text-[var(--cta-ink)]'
                          : 'text-[var(--ink-secondary)] hover:bg-[var(--surface-hover)] hover:text-[var(--ink)]'
                      )}
                    >
                      {cat.id === 'editorial' && <MapPin className="h-3 w-3" />}
                      <span>{cat.label}</span>
                      <span className="font-mono-ui text-[10px] opacity-70">{count}</span>
                    </button>
                  )
                })}
              </div>

              <div className="flex items-center gap-2">
                <div className="relative w-44 sm:w-52">
                  <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-[var(--ink-muted)]" />
                  <Input
                    value={search}
                    onChange={(e) => setSearch(e.target.value)}
                    placeholder="Filter templates…"
                    className="h-7 pl-8 text-[12px]"
                  />
                </div>
                <select
                  value={statusFilter}
                  onChange={(e) => setStatusFilter(e.target.value)}
                  className="h-7 rounded-[7px] border border-[var(--border-strong)] bg-[var(--surface)] px-2 text-[11.5px] text-[var(--ink)]"
                >
                  <option value="all">All Status</option>
                  <option value="enabled">Enabled Only</option>
                  <option value="disabled">Disabled Only</option>
                </select>
              </div>
            </div>

            {/* Responsive Template Grid */}
            <div className="flex-1 overflow-y-auto p-4">
              {filteredTemplates.length === 0 ? (
                <div className="flex h-48 flex-col items-center justify-center gap-1 text-center">
                  <div className="text-[13px] font-medium text-[var(--ink)]">No matching templates</div>
                  <div className="text-[12px] text-[var(--ink-muted)]">Try clearing your search or category filter.</div>
                </div>
              ) : (
                <div
                  className={cn(
                    'grid gap-3.5',
                    selectedTemplate
                      ? 'grid-cols-1 lg:grid-cols-2'
                      : 'grid-cols-1 sm:grid-cols-2 xl:grid-cols-3'
                  )}
                >
                  {filteredTemplates.map((tpl) => (
                    <LazyThumbnailCard
                      key={tpl.id}
                      tpl={tpl}
                      styleTokens={style}
                      look={look}
                      selected={selectedId === tpl.id}
                      onSelect={(id) => setSelectedId((cur) => (cur === id ? null : id))}
                      onToggleEnabled={(id, val) => updateTemplateRule(id, { enabled: val })}
                    />
                  ))}
                </div>
              )}
            </div>
          </div>

          {/* Right Live Inspector Drawer (opens when a card is selected) */}
          {selectedTemplate && (
            <aside aria-label="Template inspector" className="flex w-full lg:w-[380px] xl:w-[440px] shrink-0 flex-col border-l border-[var(--border)] bg-[var(--surface)] overflow-hidden">
              <div className="flex items-center justify-between gap-2 border-b border-[var(--border)] px-3.5 py-2.5">
                <div className="min-w-0">
                  <div className="truncate text-[13.5px] font-semibold text-[var(--ink)]">
                    {selectedTemplate.label}
                  </div>
                  <div className="font-mono-ui text-[11px] text-[var(--ink-muted)]">
                    {selectedTemplate.id} · {selectedTemplate.transparent ? 'HEVC Alpha .mov (+10s)' : 'H.264 .mp4 (+10s)'}
                  </div>
                </div>
                <Button variant="ghost" size="icon-xs" aria-label="Close inspector" onClick={() => setSelectedId(null)}>
                  <X className="h-4 w-4" />
                </Button>
              </div>

              <div className="flex-1 overflow-y-auto p-3.5 space-y-4">
                {/* Live Interactive Remotion Player */}
                <div className="space-y-2">
                  <div
                    className="relative aspect-video w-full overflow-hidden rounded-[9px] border border-[var(--border-strong)]"
                    style={
                      selectedTemplate.transparent && inspectorChecker
                        ? CHECKER_BG
                        : { background: inspectorStyle?.colors?.bgNavy || '#050B2F' }
                    }
                  >
                    <Player
                      key={`${selectedTemplate.id}_${inspectorPresetId}`}
                      component={DynamicMotionClip}
                      inputProps={{
                        template: selectedTemplate.id,
                        durationSec: selectedTemplate.default_duration_sec || 6.5,
                        transparent: Boolean(selectedTemplate.transparent),
                        props: propsOverride || selectedTemplate.sample_props || {},
                        style: inspectorStyle,
                        look,
                      }}
                      durationInFrames={Math.max(90, Math.round((selectedTemplate.default_duration_sec || 6.5) * 30))}
                      compositionWidth={1920}
                      compositionHeight={1080}
                      fps={30}
                      controls
                      autoPlay
                      loop
                      acknowledgeRemotionLicense
                      style={{ width: '100%', height: '100%' }}
                    />
                  </div>

                  {/* Quick Preview Controls */}
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-1.5">
                      <span className="text-[11px] text-[var(--ink-muted)]">Preview as:</span>
                      <select
                        value={inspectorPresetId}
                        onChange={(e) => setInspectorPresetId(e.target.value)}
                        className="h-7 rounded-[6px] border border-[var(--border-strong)] bg-[var(--surface-subtle)] px-2 text-[11.5px] text-[var(--ink)]"
                      >
                        <option value="active">Active Studio Style</option>
                        {presets.map((p) => (
                          <option key={p.id} value={p.id}>
                            {p.name}
                          </option>
                        ))}
                      </select>
                    </div>
                    {selectedTemplate.transparent && (
                      <ToggleSwitch
                        checked={inspectorChecker}
                        onCheckedChange={setInspectorChecker}
                        label="Alpha Grid"
                      />
                    )}
                  </div>

                  <Button
                    variant="brand"
                    size="sm"
                    className="w-full"
                    onClick={() => {
                      setBuilderInitTpl(selectedTemplate.id)
                      setBuilderInitProps(propsOverride || selectedTemplate.sample_props || null)
                      setMode('builder')
                    }}
                  >
                    <Sparkles className="h-3.5 w-3.5" />
                    <span>Customize &amp; Render This Template →</span>
                  </Button>
                </div>

                {/* AI Director Trigger & Governance */}
                <div className="rounded-[9px] border border-[var(--border)] bg-[var(--surface-subtle)] p-3 space-y-3">
                  <div>
                    <div className="text-[10.5px] font-semibold uppercase tracking-[0.06em] text-[var(--ink-muted)]">
                      When AI Motion Director Selects This
                    </div>
                    <p className="mt-1 text-[12px] leading-[1.45] text-[var(--ink-secondary)]">
                      {selectedTemplate.when_ai_uses}
                    </p>
                  </div>

                  {selectedTemplate.director_selectable !== false && (
                    <div className="flex items-center justify-between gap-3 border-t border-[var(--border)] pt-2.5">
                      <ToggleSwitch
                        checked={selectedTemplate.enabled}
                        onCheckedChange={(v) => updateTemplateRule(selectedTemplate.id, { enabled: v })}
                        label={selectedTemplate.enabled ? 'Enabled in AI Director' : 'Disabled in AI Director'}
                      />
                      <div className="flex items-center gap-1.5">
                        <span className="text-[11px] text-[var(--ink-muted)]">Max / vid</span>
                        <select
                          value={selectedTemplate.max_per_video == null ? '0' : String(selectedTemplate.max_per_video)}
                          onChange={(e) => {
                            const n = parseInt(e.target.value, 10)
                            updateTemplateRule(selectedTemplate.id, {
                              max_per_video: n > 0 ? n : null,
                            })
                          }}
                          className="h-7 rounded-[6px] border border-[var(--border-strong)] bg-[var(--surface)] px-2 font-mono-ui text-[11.5px] text-[var(--ink)]"
                        >
                          <option value="0">Unlimited</option>
                          {[1, 2, 3, 4, 5, 6, 8, 10].map((n) => (
                            <option key={n} value={String(n)}>
                              {n}×
                            </option>
                          ))}
                        </select>
                      </div>
                    </div>
                  )}
                </div>

                {/* Live Sample Props JSON Editor */}
                <div className="space-y-1.5">
                  <div className="flex items-center justify-between">
                    <div className="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-[0.06em] text-[var(--ink-muted)]">
                      <Code2 className="h-3.5 w-3.5" />
                      <span>Live Sample Props (JSON)</span>
                    </div>
                    {propsOverride && (
                      <button
                        type="button"
                        onClick={() => {
                          setPropsDraft(JSON.stringify(selectedTemplate.sample_props || {}, null, 2))
                          setPropsOverride(null)
                          setPropsError('')
                        }}
                        className="text-[11px] text-[var(--info)] hover:underline cursor-pointer"
                      >
                        Reset sample
                      </button>
                    )}
                  </div>
                  <textarea
                    value={propsDraft}
                    onChange={(e) => handlePropsDraftChange(e.target.value)}
                    spellCheck={false}
                    rows={10}
                    className="w-full rounded-[8px] border border-[var(--border-strong)] bg-[var(--bg)] p-2.5 font-mono-ui text-[11px] leading-[1.45] text-[var(--ink)] focus:outline-none focus:border-[var(--info)]"
                  />
                  {propsError && (
                    <div className="text-[11px] text-rose-400">JSON error: {propsError}</div>
                  )}
                </div>
              </div>
            </aside>
          )}
        </div>
      )}

      {/* ══════════════════ TAB 2: CUSTOM GRAPHIC BUILDER ══════════════════ */}
      {mode === 'builder' && (
        <CustomMotionBuilder
          templates={enrichedTemplates}
          style={style}
          presets={presets}
          initialTemplateId={builderInitTpl}
          initialProps={builderInitProps}
          editingCueTarget={editingCueTarget}
          onClearEditingCue={() => {
            setEditingCueTarget(null)
            if (onClearPendingCueEdit) onClearPendingCueEdit()
          }}
          onReturnToRoughCut={onReturnToRoughCut}
          look={look}
        />
      )}

      {/* ══════════════════ TAB 3: BRAND & STYLE STUDIO ══════════════════ */}
      {mode === 'style' && (
        <div className="grid min-h-0 flex-1 grid-cols-1 lg:grid-cols-[360px_1fr] xl:grid-cols-[400px_1fr] overflow-hidden">
          {/* Left No-Code Token Controls Rail */}
          <div className="h-full overflow-y-auto border-r border-[var(--border)] bg-[var(--surface)] p-4 space-y-5">
            {/* 1. Curated Presets */}
            <section className="space-y-2.5">
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-[0.07em] text-[var(--ink-muted)]">
                  <Sparkles className="h-3.5 w-3.5" />
                  <span>Style Presets</span>
                </div>
                <button
                  type="button"
                  onClick={() => setShowSavePreset((v) => !v)}
                  className="inline-flex items-center gap-1 text-[11px] font-medium text-[var(--info)] hover:underline cursor-pointer"
                >
                  <Plus className="h-3 w-3" /> Save Current
                </button>
              </div>

              {showSavePreset && (
                <div className="flex items-center gap-1.5 rounded-[8px] border border-[var(--border-strong)] bg-[var(--surface-subtle)] p-2">
                  <Input
                    value={newPresetName}
                    onChange={(e) => setNewPresetName(e.target.value)}
                    placeholder="Preset name (e.g. Macro Deep Dive)"
                    className="h-7 text-[12px]"
                    onKeyDown={(e) => {
                      if (e.key === 'Enter') saveAsCustomPreset()
                    }}
                  />
                  <Button variant="primary" size="xs" onClick={saveAsCustomPreset}>
                    Add
                  </Button>
                </div>
              )}

              <div className="grid grid-cols-1 gap-2">
                {presets.map((p) => {
                  const active = style.preset_id === p.id
                  const c = p.style?.colors || {}
                  return (
                    <div
                      key={p.id}
                      onClick={() => applyPreset(p)}
                      className={cn(
                        'flex items-center justify-between gap-2.5 rounded-[9px] border px-3 py-2 cursor-pointer transition-colors',
                        active
                          ? 'border-[var(--info)] bg-[var(--surface-subtle)]'
                          : 'border-[var(--border)] hover:border-[var(--border-strong)] hover:bg-[var(--surface-hover)]'
                      )}
                    >
                      <div className="flex items-center gap-2.5 min-w-0">
                        <div className="flex shrink-0 -space-x-1">
                          {[c.bgNavy, c.gold, c.bullish, c.bearish].map((sw, i) => (
                            <span
                              key={i}
                              className="h-4 w-4 rounded-full border border-black/30"
                              style={{ background: sw || '#333' }}
                            />
                          ))}
                        </div>
                        <div className="min-w-0">
                          <div className="truncate text-[12.5px] font-semibold text-[var(--ink)]">{p.name}</div>
                          <div className="truncate text-[10.5px] text-[var(--ink-muted)]">{p.tagline}</div>
                        </div>
                      </div>
                      <div className="flex items-center gap-1 shrink-0">
                        {active && <Check className="h-3.5 w-3.5 text-[var(--info)]" />}
                        {!p.builtin && (
                          <button
                            type="button"
                            onClick={(e) => {
                              e.stopPropagation()
                              deleteCustomPreset(p.id)
                            }}
                            className="p-1 text-[var(--ink-muted)] hover:text-rose-400 cursor-pointer"
                            title="Delete custom preset"
                          >
                            <Trash2 className="h-3.5 w-3.5" />
                          </button>
                        )}
                      </div>
                    </div>
                  )
                })}
              </div>
            </section>

            {/* 2. Typography Pairings */}
            <section className="space-y-2 border-t border-[var(--border)] pt-4">
              <div className="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-[0.07em] text-[var(--ink-muted)]">
                <Type className="h-3.5 w-3.5" />
                <span>Typography Class</span>
              </div>
              <div className="grid grid-cols-1 gap-1.5">
                {fontPairings.map((fp) => {
                  const active = style.font_pairing === fp.id
                  return (
                    <button
                      key={fp.id}
                      type="button"
                      onClick={() => updateStyle({ font_pairing: fp.id })}
                      className={cn(
                        'flex items-center justify-between rounded-[8px] border px-3 py-2 text-left cursor-pointer transition-colors',
                        active
                          ? 'border-[var(--info)] bg-[var(--surface-subtle)]'
                          : 'border-[var(--border)] hover:bg-[var(--surface-hover)]'
                      )}
                    >
                      <div className="min-w-0">
                        <div
                          className="text-[13px] font-bold text-[var(--ink)]"
                          style={{ fontFamily: fp.fontDisplay }}
                        >
                          {fp.name}
                        </div>
                        <div className="truncate text-[10.5px] text-[var(--ink-muted)]">{fp.subtitle}</div>
                      </div>
                      <span
                        className="ml-2 shrink-0 text-[15px] font-bold text-[var(--ink-secondary)]"
                        style={{ fontFamily: fp.fontDisplay }}
                      >
                        Aa
                      </span>
                    </button>
                  )
                })}
              </div>
            </section>

            {/* 3. Surface Mode & Motion Physics */}
            <section className="space-y-3 border-t border-[var(--border)] pt-4">
              <div className="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-[0.07em] text-[var(--ink-muted)]">
                <Sliders className="h-3.5 w-3.5" />
                <span>Surface &amp; Motion Feel</span>
              </div>

              <div className="space-y-1.5">
                <label className="text-[11.5px] font-medium text-[var(--ink-secondary)]">Surface Aesthetic</label>
                <div className="grid grid-cols-2 gap-1.5">
                  {[
                    { id: 'institutional_glass', label: 'Institutional Glass', sub: 'Glow + Hairlines' },
                    { id: 'editorial_paper', label: 'Vox Paper & Ink', sub: 'Halftone + Grain' },
                  ].map((s) => (
                    <button
                      key={s.id}
                      type="button"
                      onClick={() => updateStyle({ surface_mode: s.id })}
                      className={cn(
                        'rounded-[8px] border px-2.5 py-2 text-left cursor-pointer transition-colors',
                        style.surface_mode === s.id
                          ? 'border-[var(--info)] bg-[var(--surface-subtle)]'
                          : 'border-[var(--border)] hover:bg-[var(--surface-hover)]'
                      )}
                    >
                      <div className="text-[12px] font-semibold text-[var(--ink)]">{s.label}</div>
                      <div className="text-[10px] text-[var(--ink-muted)]">{s.sub}</div>
                    </button>
                  ))}
                </div>
              </div>

              <div className="space-y-1.5">
                <label className="text-[11.5px] font-medium text-[var(--ink-secondary)]">Spring Physics</label>
                <div className="grid grid-cols-3 gap-1.5">
                  {springPresets.map((sp) => (
                    <button
                      key={sp.id}
                      type="button"
                      onClick={() => updateStyle({ spring_preset: sp.id })}
                      className={cn(
                        'rounded-[7px] border px-2 py-1.5 text-center text-[11.5px] font-medium cursor-pointer transition-colors',
                        style.spring_preset === sp.id
                          ? 'border-[var(--info)] bg-[var(--surface-subtle)] text-[var(--ink)]'
                          : 'border-[var(--border)] text-[var(--ink-secondary)] hover:bg-[var(--surface-hover)]'
                      )}
                    >
                      {sp.name.split(' ')[0]}
                    </button>
                  ))}
                </div>
              </div>

              {/* Numeric Sliders */}
              <SliderRow
                label="Backdrop Glow"
                value={style.glow_intensity}
                min={0}
                max={0.7}
                step={0.02}
                display={`${Math.round((style.glow_intensity || 0) * 100)}%`}
                onChange={(v) => updateStyle({ glow_intensity: v })}
              />
              <SliderRow
                label="Paper Grain / Halftone"
                value={style.texture_intensity}
                min={0}
                max={1}
                step={0.05}
                display={`${Math.round((style.texture_intensity || 0) * 100)}%`}
                onChange={(v) => updateStyle({ texture_intensity: v })}
              />
              <SliderRow
                label="Border Weight"
                value={style.border_weight}
                min={1}
                max={3.5}
                step={0.25}
                display={`${Number(style.border_weight || 2).toFixed(2)}px`}
                onChange={(v) => updateStyle({ border_weight: v })}
              />
              <SliderRow
                label="Safe-Area Padding"
                value={style.safe_area_padding}
                min={0}
                max={48}
                step={4}
                display={`${style.safe_area_padding || 0}px`}
                onChange={(v) => updateStyle({ safe_area_padding: v })}
              />
              <SliderRow
                label="Default Clip Duration"
                value={style.default_duration_sec}
                min={4}
                max={11}
                step={0.5}
                display={`${Number(style.default_duration_sec || 6.5).toFixed(1)}s`}
                onChange={(v) => updateStyle({ default_duration_sec: v })}
              />

              <div className="pt-1">
                <ToggleSwitch
                  checked={style.ribbon_enabled}
                  onCheckedChange={(v) => updateStyle({ ribbon_enabled: v })}
                  label="Ambient Accent Ribbon Backdrop"
                />
              </div>
            </section>

            {/* 4. Brand Color Palette */}
            <section className="space-y-2.5 border-t border-[var(--border)] pt-4 pb-6">
              <div className="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-[0.07em] text-[var(--ink-muted)]">
                <Palette className="h-3.5 w-3.5" />
                <span>Brand Color Tokens</span>
              </div>
              <div className="grid grid-cols-2 gap-2">
                {COLOR_FIELDS.map((cf) => {
                  const val = style.colors?.[cf.key] || '#050B2F'
                  return (
                    <label
                      key={cf.key}
                      className="flex items-center gap-2 rounded-[8px] border border-[var(--border)] bg-[var(--surface-subtle)] px-2.5 py-1.5 cursor-pointer"
                    >
                      <input
                        type="color"
                        value={/^#[0-9a-fA-F]{6}$/.test(val) ? val : '#E3AD5B'}
                        onChange={(e) => updateStyle({ colors: { [cf.key]: e.target.value } })}
                        className="h-6 w-6 shrink-0 cursor-pointer rounded border-0 bg-transparent p-0"
                      />
                      <div className="min-w-0 flex-1">
                        <div className="truncate text-[11px] font-medium text-[var(--ink)]">{cf.label}</div>
                        <div className="font-mono-ui text-[10px] uppercase text-[var(--ink-muted)]">{val}</div>
                      </div>
                    </label>
                  )
                })}
              </div>
            </section>
          </div>

          {/* Right Live Multi-Template Preview Stage */}
          <div className="flex min-h-0 flex-1 flex-col overflow-hidden bg-[var(--bg)]">
            <div className="flex shrink-0 flex-wrap items-center justify-between gap-2 border-b border-[var(--border)] bg-[var(--surface-subtle)] px-4 py-2">
              <div className="flex items-center gap-2">
                <Grid2x2 className="h-3.5 w-3.5 text-[var(--ink-muted)]" />
                <span className="text-[12px] font-semibold text-[var(--ink)]">Live 4-Template Stage</span>
                <span className="hidden sm:inline text-[11px] text-[var(--ink-muted)]">
                  Every slider &amp; palette change updates live in Remotion
                </span>
              </div>
              <div className="flex items-center gap-2.5">
                <Button
                  variant="secondary"
                  size="xs"
                  onClick={() => setStagePlaying((p) => !p)}
                >
                  {stagePlaying ? <Pause className="h-3 w-3" /> : <Play className="h-3 w-3" />}
                  <span>{stagePlaying ? 'Pause All' : 'Play All'}</span>
                </Button>
                {!stagePlaying && (
                  <div className="flex items-center gap-2">
                    <span className="font-mono-ui text-[10.5px] text-[var(--ink-muted)]">
                      f{stageFrame}
                    </span>
                    <input
                      type="range"
                      min={0}
                      max={160}
                      value={stageFrame}
                      onChange={(e) => setStageFrame(Number(e.target.value))}
                      className="w-24 accent-[var(--info)]"
                    />
                  </div>
                )}
              </div>
            </div>

            <div className="flex-1 overflow-y-auto p-4">
              <div className="grid grid-cols-1 xl:grid-cols-2 gap-4">
                {stageSlots.map((slotId, idx) => {
                  const tpl = templateMap[slotId] || enrichedTemplates[idx]
                  if (!tpl) return null
                  const durFrames = Math.max(120, Math.round((tpl.default_duration_sec || 6.5) * 30))
                  const inputProps = {
                    template: tpl.id,
                    durationSec: tpl.default_duration_sec || 6.5,
                    transparent: Boolean(tpl.transparent),
                    props: tpl.sample_props || {},
                    style,
                    look,
                  }
                  return (
                    <div
                      key={`slot_${idx}`}
                      className="flex flex-col overflow-hidden rounded-[11px] border border-[var(--border)] bg-[var(--surface)]"
                    >
                      <div className="flex items-center justify-between gap-2 border-b border-[var(--border)] px-3 py-1.5">
                        <select
                          value={tpl.id}
                          onChange={(e) => {
                            const next = [...stageSlots]
                            next[idx] = e.target.value
                            setStageSlots(next)
                          }}
                          className="min-w-0 flex-1 bg-transparent text-[12px] font-semibold text-[var(--ink)] focus:outline-none cursor-pointer"
                        >
                          {enrichedTemplates.map((opt) => (
                            <option key={opt.id} value={opt.id}>
                              {opt.label} ({opt.id})
                            </option>
                          ))}
                        </select>
                        <Tag tone={tpl.transparent ? 'ok' : 'neutral'}>
                          {tpl.transparent ? 'Alpha' : 'Full'}
                        </Tag>
                      </div>
                      <div
                        className="relative aspect-video w-full overflow-hidden"
                        style={tpl.transparent ? CHECKER_BG : { background: style.colors?.bgNavy || '#050B2F' }}
                      >
                        {stagePlaying ? (
                          <Player
                            component={DynamicMotionClip}
                            inputProps={inputProps}
                            durationInFrames={durFrames}
                            compositionWidth={1920}
                            compositionHeight={1080}
                            fps={30}
                            autoPlay
                            loop
                            acknowledgeRemotionLicense
                            style={{ width: '100%', height: '100%' }}
                          />
                        ) : (
                          <Thumbnail
                            component={DynamicMotionClip}
                            inputProps={inputProps}
                            durationInFrames={durFrames}
                            compositionWidth={1920}
                            compositionHeight={1080}
                            fps={30}
                            frameToDisplay={Math.min(durFrames - 2, stageFrame)}
                            acknowledgeRemotionLicense
                            style={{ width: '100%', height: '100%' }}
                          />
                        )}
                      </div>
                    </div>
                  )
                })}
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}

function SliderRow({ label, value, min, max, step, display, onChange }) {
  return (
    <div className="space-y-1">
      <div className="flex items-center justify-between text-[11.5px]">
        <span className="font-medium text-[var(--ink-secondary)]">{label}</span>
        <span className="font-mono-ui text-[11px] text-[var(--ink-muted)]">{display}</span>
      </div>
      <input
        type="range"
        min={min}
        max={max}
        step={step}
        value={Number.isFinite(Number(value)) ? Number(value) : min}
        onChange={(e) => onChange(Number(e.target.value))}
        className="w-full accent-[var(--info)] cursor-pointer"
      />
    </div>
  )
}

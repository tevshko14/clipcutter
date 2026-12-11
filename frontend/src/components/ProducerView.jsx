import React, { useState, useEffect, useCallback, useRef } from 'react'
import {
  ArrowLeft,
  ArrowRight,
  Calendar,
  CalendarCheck,
  Check,
  ChevronDown,
  Copy,
  FileText,
  FolderOpen,
  HardDrive,
  Kanban,
  LayoutGrid,
  Loader2,
  Lock,
  MessageSquareText,
  Mic,
  Newspaper,
  Plus,
  RefreshCw,
  RotateCcw,
  Scissors,
  Smartphone,
  Sparkles,
  Trash2,
  Undo2,
  Upload,
  X,
} from 'lucide-react'
import { toast } from 'sonner'
import { api } from '@/lib/api'
import { cn } from '@/lib/utils'
import { Button, Input, Select, StatusDot, Tag, Textarea, ToggleSwitch } from '@/components/ui/primitives'
import { StagePillSelect } from '@/components/ui/StagePillSelect'
import { TickerBadge } from '@/components/ui/TickerBadge'
import { KalshiAdToggle } from '@/components/ui/KalshiAdBadge'
import { ThumbnailLab } from '@/components/ThumbnailLab'
import { TitleLabView } from '@/components/TitleLabView'
import { ALL_STAGE_OPTIONS, KanbanBoard, stageDisplayLabel } from '@/components/KanbanBoard'
import { formatPrettyDate } from '@/lib/stages'
import { WeeklyCalendarView, matchProjectToTier, TIER_COLORS, FALLBACK_TIERS } from '@/components/WeeklyCalendarView'
import { PlannerView } from '@/components/PlannerView'
import { StageChecklistBar } from '@/components/StageChecklistBar'

function inferBestStep(p) {
  // Always open cards on Step 0 (Checklist Home) so Tevis can Upload/Link OR Generate any stage!
  return 0
}

function statusTone(p) {
  if (p.busy || p.visuals_status === 'building') return { tone: 'info', pulse: true, label: 'Working' }
  if (p.status === 'published') return { tone: 'ok', pulse: false, label: 'Published' }
  if (p.status === 'error') return { tone: 'danger', pulse: false, label: 'Error' }
  if (p.status === 'ready_to_record') return { tone: 'ok', pulse: false, label: 'Ready' }
  if (p.status === 'cutting') return { tone: 'info', pulse: false, label: 'Rough Cut' }
  if (p.status === 'packaging') return { tone: 'warn', pulse: false, label: 'Publish Kit' }
  return { tone: 'warn', pulse: false, label: 'Pick Angle' }
}

export function ProducerView({
  selectedProjectId,
  initialStepHint,
  studioSubView = 'calendar',
  openCardNonce = 0,
  returnHomeNonce = 0,
  refreshNonce = 0,
  onStudioSubViewChange,
  onSelectProjectId,
  onOpenNewVideo,
  onOpenRoughcutJob,
  onOpenRoughcutStudio,
  onOpenTitleLab,
  onOpenThumbnailLab,
  onOpenShortsStudio,
  onOpenXThreads,
  onOpenTierSettings,
  onProjectsChange,
  externalDropEvent,
  externalCsvDrop,
  externalBriefDrop,
}) {
  const [projects, setProjects] = useState([])
  const [unlinkedRoughcuts, setUnlinkedRoughcuts] = useState([])
  const [dash, setDash] = useState(null)
  const [contentTiers, setContentTiers] = useState(null)
  const [prodRoot, setProdRoot] = useState('')
  const [current, setCurrent] = useState(null)
  const [step, setStep] = useState(0)
  const [loadingList, setLoadingList] = useState(true)
  const [viewMode, setViewMode] = useState(() => (initialStepHint !== null && initialStepHint !== undefined ? 'detail' : studioSubView || 'calendar')) // 'calendar' | 'board' | 'market_desk' | 'detail' | 'split'
  const [returnView, setReturnView] = useState('calendar')
  const [newTagText, setNewTagText] = useState('')
  const [cardTickerDraft, setCardTickerDraft] = useState('')
  const [cardTitleDraft, setCardTitleDraft] = useState('')
  const [cardNotesDraft, setCardNotesDraft] = useState('')
  const [savingMeta, setSavingMeta] = useState(false)
  const [confirmDeleteHeader, setConfirmDeleteHeader] = useState(false)
  const [openingPdfId, setOpeningPdfId] = useState('')
  const [startingRoughcut, setStartingRoughcut] = useState(false)

  // Pointer-based drag-and-drop between In Progress / Published (WKWebView-safe)
  const [railDrag, setRailDrag] = useState(null) // { proj, x, y }
  const [dropZone, setDropZone] = useState(null)
  const railPendingRef = useRef(null)
  const railActiveRef = useRef(null)
  const railJustDraggedRef = useRef(false)
  const railMoveRef = useRef(null)

  // Step 1 editable Packaging North Star
  const [selAngle, setSelAngle] = useState(0)
  const [lockTitle, setLockTitle] = useState('')
  const [lockThumb, setLockThumb] = useState('')
  const [lockHook, setLockHook] = useState('')
  const [tweakNote, setTweakNote] = useState('')

  // Step 2 script editor
  const [scriptDraft, setScriptDraft] = useState('')
  const [scriptDirty, setScriptDirty] = useState(false)
  const [customRewrite, setCustomRewrite] = useState('')

  // Step 3 Rough Cut & Voice Calibration
  const [videoPath, setVideoPath] = useState('')
  const [audioSyncMs, setAudioSyncMs] = useState('300')
  const [checkedRules, setCheckedRules] = useState({})

  // Step 4 Publish Kit (split cleanly into 3 focused sub-tabs: 'title' | 'description' | 'thumbnail')
  const [pkgTab, setPkgTab] = useState('title')
  const [selTitleIdx, setSelTitleIdx] = useState(0)
  const [descIntro, setDescIntro] = useState('')
  const [hashtags, setHashtags] = useState('')
  const [sponsors, setSponsors] = useState({ fiscal: true, kalshi: true, custom: '' })
  const [fullDescPreview, setFullDescPreview] = useState('')
  const [thumbRace, setThumbRace] = useState(null)
  const [thumbRaceStarting, setThumbRaceStarting] = useState(false)

  // Step 5 Distribute (2 focused sub-tabs: 'shorts' | 'xthread' — zero bloat in Packaging!)
  const [distTab, setDistTab] = useState('shorts')
  const [distShorts, setDistShorts] = useState([])
  const [distShortsLoading, setDistShortsLoading] = useState(false)
  const [distShortsMining, setDistShortsMining] = useState(false)
  const [distShortsTaskId, setDistShortsTaskId] = useState('')
  const [distXItem, setDistXItem] = useState(null)
  const [distXLoading, setDistXLoading] = useState(false)
  const [distXDrafting, setDistXDrafting] = useState(false)

  const loadList = useCallback(async (syncDisk = false) => {
    const d = await api('GET', `/api/producer/projects${syncDisk ? '?sync=1' : ''}`)
    setLoadingList(false)
    if (d.error) { toast.error(d.error); return [] }
    const list = d.projects || []
    setProjects(list)
    setProdRoot(d.production_root || '')
    onProjectsChange?.(list)
    // Also fetch unlinked Rough Cut jobs so standalone recordings appear on the Kanban board
    try {
      const tl = await api('GET', '/api/title-lab/status')
      if (tl?.ok) {
        const unlinked = (tl.roughcut_jobs || []).filter((r) => !r.linked_project_id && r.stage !== 'published' && r.stage !== 'archived')
        setUnlinkedRoughcuts(unlinked)
      }
    } catch {}
    if (!selectedProjectId && list.length > 0) {
      const firstActive = list.find((x) => x.stage !== 'published' && x.stage !== 'archived' && x.status !== 'published') || list[0]
      onSelectProjectId?.(firstActive.id)
    }
    return list
  }, [selectedProjectId, onSelectProjectId, onProjectsChange])

  const loadProject = useCallback(async (pid, resetDrafts = false) => {
    if (!pid) { setCurrent(null); return }
    const d = await api('GET', `/api/producer/projects/${pid}`)
    if (d.error) { toast.error(d.error); return }
    const p = d.project
    setCurrent(p)
    setProjects((prev) => {
      const exists = prev.some((x) => x.id === p.id)
      const next = exists ? prev.map((x) => (x.id === p.id ? { ...x, ...p } : x)) : [p, ...prev]
      onProjectsChange?.(next)
      return next
    })

    if (resetDrafts) {
      const nextStep = initialStepHint !== null && initialStepHint !== undefined ? initialStepHint : inferBestStep(p)
      setStep(nextStep)
      setCardTickerDraft(p.ticker || '')
      setCardTitleDraft(p.title || '')
      setCardNotesDraft(p.pitch_text || '')
      setConfirmDeleteHeader(false)
      const angles = p.angles || []
      const aIdx = p.selected_angle_idx >= 0 ? p.selected_angle_idx : (p.continuity?.recommended_idx || 0)
      setSelAngle(aIdx)
      if (angles[aIdx]) {
        setLockTitle(angles[aIdx].title || '')
        setLockThumb(angles[aIdx].thumbnail_hook || '')
        setLockHook(angles[aIdx].hook_30s || '')
      } else {
        setLockTitle(p.title || '')
        setLockThumb('')
        setLockHook('')
      }
      setTweakNote('')
      setScriptDraft(p.script_text || '')
      setScriptDirty(false)
      setVideoPath(p.checklist?.raw_video?.path_or_url || '')
      setSponsors({ fiscal: true, kalshi: true, custom: '', ...(p.sponsors || {}) })
      setSelTitleIdx(typeof p.packaging?.selected_title_idx === 'number' ? p.packaging.selected_title_idx : 0)
      setPkgTab('title')
      setThumbRace(null)
      setDistTab('shorts')
      setDistShorts([])
      setDistXItem(null)
      setDistShortsTaskId('')
      setDistShortsMining(false)
      setDescIntro(p.packaging?.desc_intro || '')
      setHashtags(p.packaging?.hashtags || '')
      const ruleMap = {}
      ;(p.voice_calibration?.proposed_rules || []).forEach((_, i) => { ruleMap[i] = true })
      setCheckedRules(ruleMap)
    } else {
      // Sync newly generated fields without overwriting active user edits
      if (!scriptDirty && p.script_text && p.script_text !== scriptDraft) {
        setScriptDraft(p.script_text)
      }
      if ((p.angles || []).length && !lockTitle) {
        const idx = p.continuity?.recommended_idx || 0
        setSelAngle(idx)
        setLockTitle(p.angles[idx]?.title || '')
        setLockThumb(p.angles[idx]?.thumbnail_hook || '')
        setLockHook(p.angles[idx]?.hook_30s || '')
      }
      if ((p.packaging?.titles || []).length && !descIntro && p.packaging?.desc_intro) {
        setDescIntro(p.packaging.desc_intro)
        setHashtags(p.packaging.hashtags || '')
        setSelTitleIdx(p.packaging.selected_title_idx || 0)
      }
      if ((p.voice_calibration?.proposed_rules || []).length && Object.keys(checkedRules).length === 0) {
        const rm = {}
        p.voice_calibration.proposed_rules.forEach((_, i) => { rm[i] = true })
        setCheckedRules(rm)
      }
    }
  }, [initialStepHint, scriptDirty, scriptDraft, lockTitle, descIntro, checkedRules])

  const loadDash = useCallback(async () => {
    try {
      const [d, cfg] = await Promise.all([
        api('GET', '/api/planner/dashboard'),
        api('GET', '/api/config'),
      ])
      if (d?.dashboard) setDash(d.dashboard)
      if (Array.isArray(cfg?.content_tiers) && cfg.content_tiers.length) {
        setContentTiers(cfg.content_tiers)
      } else if (Array.isArray(d?.dashboard?.content_tiers) && d.dashboard.content_tiers.length) {
        setContentTiers(d.dashboard.content_tiers)
      }
    } catch {}
  }, [])

  useEffect(() => {
    loadList(true)
    loadDash()
  }, [])

  // Sync external studioSubView changes (e.g. from Command Palette or sidebar)
  useEffect(() => {
    if (studioSubView && ['calendar', 'board', 'market_desk'].includes(studioSubView)) {
      setViewMode(studioSubView)
      if (studioSubView === 'calendar' || studioSubView === 'board') {
        setReturnView(studioSubView)
      }
    }
  }, [studioSubView, returnHomeNonce])

  // Open Card Detail explicitly when jumping to a card from Command Palette, New Video Modal, or Rough Cut handoff
  useEffect(() => {
    if (openCardNonce > 0 && selectedProjectId) {
      setViewMode('detail')
    }
  }, [openCardNonce, selectedProjectId])

  // Refresh KPIs when a CSV is dropped on Studio Calendar/Board
  useEffect(() => {
    if (!externalCsvDrop || viewMode === 'market_desk') return
    const path = String(externalCsvDrop).split('::')[0]
    ;(async () => {
      const d = await api('POST', '/api/planner/analytics/import-csv', { path })
      if (d.error) toast.error(d.error)
      else if (d.dashboard) {
        setDash(d.dashboard)
        toast.success('YouTube Analytics CSV refreshed')
      }
    })()
  }, [externalCsvDrop])

  useEffect(() => {
    if (!refreshNonce) return
    loadList(false)
    loadDash()
    if (selectedProjectId) loadProject(selectedProjectId, false)
  }, [refreshNonce])

  useEffect(() => {
    if (selectedProjectId) loadProject(selectedProjectId, true)
  }, [selectedProjectId])

  useEffect(() => {
    if (initialStepHint !== null && initialStepHint !== undefined) {
      setStep(initialStepHint)
      if (selectedProjectId) loadProject(selectedProjectId, false)
    }
  }, [initialStepHint])

  // Background poll when current project or any list item is busy
  useEffect(() => {
    const needsPoll =
      current?.busy ||
      current?.visuals_status === 'building' ||
      (current?.roughcut_job && !['ready', 'error'].includes(current.roughcut_job.status))
    if (!needsPoll || !selectedProjectId) return
    const t = setInterval(() => loadProject(selectedProjectId, false), 2600)
    return () => clearInterval(t)
  }, [current?.busy, current?.visuals_status, current?.roughcut_job?.status, selectedProjectId, loadProject])

  // Live description preview in Step 4
  useEffect(() => {
    if (!current || step !== 4) return
    let alive = true
    ;(async () => {
      const d = await api('POST', `/api/producer/projects/${current.id}/preview-description`, {
        desc_intro: descIntro,
        hashtags,
        fiscal: !!sponsors.fiscal,
        kalshi: !!sponsors.kalshi,
        custom: sponsors.custom || '',
      })
      if (alive && d.ok) setFullDescPreview(d.description || '')
    })()
    return () => { alive = false }
  }, [current?.id, step, descIntro, hashtags, sponsors])

  // Load & poll Distribute stage assets (Shorts + X Thread scoped strictly to this card)
  const loadDistributeData = useCallback(async (proj) => {
    if (!proj?.id) return
    setDistShortsLoading(true)
    setDistXLoading(true)
    try {
      const [shRes, xRes] = await Promise.all([
        api('GET', '/api/shorts/jobs?limit=60'),
        api('GET', `/api/x-threads/projects/${proj.id}`),
      ])
      if (shRes?.jobs) {
        const matched = shRes.jobs.filter((j) =>
          (j.project_id && j.project_id === proj.id) ||
          (proj.roughcut_job_id && j.source_id && j.source_id === proj.roughcut_job_id)
        )
        setDistShorts(matched)
      }
      if (xRes?.item) setDistXItem(xRes.item)
      else setDistXItem(null)
    } catch {}
    finally {
      setDistShortsLoading(false)
      setDistXLoading(false)
    }
  }, [])

  useEffect(() => {
    if (step === 5 && current?.id) {
      loadDistributeData(current)
    }
  }, [step, current?.id, loadDistributeData])

  // Poll Distribute stage while Shorts mining/rendering or X Thread synthesizing
  useEffect(() => {
    if (step !== 5 || !current?.id) return
    const anyShortBusy = distShortsMining || distShorts.some((s) => s.status === 'rendering' || s.status === 'mining')
    const xBusy = distXDrafting || distXItem?.status === 'running'
    if (!anyShortBusy && !xBusy) return
    const t = setInterval(async () => {
      if (distShortsTaskId) {
        const tk = await api('GET', `/api/shorts/mine-tasks/${distShortsTaskId}`)
        if (tk?.status === 'done' || tk?.status === 'error') {
          setDistShortsMining(false)
          setDistShortsTaskId('')
        }
      }
      const [shRes, xRes] = await Promise.all([
        api('GET', '/api/shorts/jobs?limit=60'),
        api('GET', `/api/x-threads/projects/${current.id}`),
      ])
      if (shRes?.jobs) {
        setDistShorts(shRes.jobs.filter((j) =>
          (j.project_id && j.project_id === current.id) ||
          (current.roughcut_job_id && j.source_id && j.source_id === current.roughcut_job_id)
        ))
      }
      if (xRes?.item) {
        setDistXItem(xRes.item)
        if (xRes.item.status !== 'running') setDistXDrafting(false)
      }
    }, 2800)
    return () => clearInterval(t)
  }, [step, current?.id, current?.roughcut_job_id, distShorts, distShortsMining, distShortsTaskId, distXItem?.status, distXDrafting])

  // Poll active Thumbnail Concept Race started from Packaging Step 01 -> 02 -> 03
  useEffect(() => {
    if (!thumbRace?.id) return
    const provs = Object.values(thumbRace.providers || {})
    const anyBusy =
      thumbRace.status === 'running' ||
      provs.some((p) => p?.status === 'running' || p?.gen?.status === 'rendering')
    if (!anyBusy) return
    const t = setInterval(async () => {
      const d = await api('GET', `/api/thumb-studio/concept-races/${thumbRace.id}`)
      if (d?.id) setThumbRace(d)
    }, 2500)
    return () => clearInterval(t)
  }, [thumbRace])

  async function handleLockTitleAndStartThumbnails(titleText) {
    if (!current) return
    const chosenTitle = (titleText || current.title || '').trim()
    if (!chosenTitle) {
      toast.error('Pick or enter a video title first')
      return
    }
    setThumbRaceStarting(true)
    try {
      // 1. Lock the title & persist full Title Creative Brief onto the card so Calendar, Packaging & Thumbnail Lab stay 100% synced
      const lockRes = await api('POST', '/api/thumb-studio/lock-title', {
        project_id: current.id,
        title: chosenTitle,
        thumbnail_hook: activeHook || '',
        source: 'packaging_lock',
      })
      if (lockRes?.project) {
        setCurrent(lockRes.project)
        setCardTitleDraft(lockRes.project.title || chosenTitle)
        setProjects((prev) => {
          const next = prev.map((x) => (x.id === current.id ? { ...x, ...lockRes.project } : x))
          onProjectsChange?.(next)
          return next
        })
      }
      // 2. Kick off Title-Locked 3-LLM Thumbnail Race in background (Full AI Studio Blend + Creative Brief) while Tevis reviews 02 Description
      const r = await api('POST', '/api/thumb-studio/concept-race', {
        project_id: current.id,
        ticker: current.ticker || '',
        title: chosenTitle,
        script_summary: current.script_text || current.pitch_text || '',
        title_brief: lockRes?.title_brief || undefined,
        auto_render_top_picks: true,
        face_mode: 'full_ai',
        render_engine: 'gemini',
      })
      if (r?.error) {
        toast.error(r.error)
      } else if (r?.id) {
        setThumbRace(r)
        toast.success('Title locked · 3-LLM Thumbnail Race running in background while you finish Description!')
      }
      setPkgTab('description')
    } finally {
      setThumbRaceStarting(false)
    }
  }

  async function handleMineDistributeShorts() {
    if (!current?.roughcut_job_id) {
      toast.error('Link or finish a Rough Cut first to mine Shorts from this video')
      return
    }
    setDistShortsMining(true)
    try {
      const d = await api('POST', `/api/shorts/mine/roughcut/${current.roughcut_job_id}`, {
        count: 2,
        use_llm: true,
        async: true,
      })
      if (d?.error) {
        toast.error(d.error)
        setDistShortsMining(false)
        return
      }
      if (d?.task_id) setDistShortsTaskId(d.task_id)
      toast.success('Mining 2 vertical Shorts from your clean cut transcript…')
    } catch {
      setDistShortsMining(false)
    }
  }

  async function handleToggleShortPosted(shortJob, field) {
    const nextVal = shortJob[field] ? 0 : 1
    const d = await api('PUT', `/api/shorts/jobs/${shortJob.id}`, { [field]: nextVal })
    if (d?.job) {
      setDistShorts((prev) => prev.map((s) => (s.id === shortJob.id ? d.job : s)))
    }
  }

  async function handleDraftDistributeXThread() {
    if (!current?.id) return
    setDistXDrafting(true)
    try {
      const d = await api('POST', `/api/x-threads/projects/${current.id}/synthesize`, {})
      if (d?.error) {
        toast.error(d.error)
        setDistXDrafting(false)
        return
      }
      if (d?.item) setDistXItem(d.item)
      toast.success('Drafting X Thread with your rendered slides…')
    } catch {
      setDistXDrafting(false)
    }
  }

  // Handle native Finder drops routed from App shell
  useEffect(() => {
    if (!externalDropEvent || !current) return
    const { kind, path } = externalDropEvent
    if (kind === 'image') {
      ;(async () => {
        const d = await api('POST', `/api/producer/projects/${current.id}/thumbnail`, { path })
        if (d.error) toast.error(d.error)
        else { setCurrent(d.project); setStep(4); toast.success('Thumbnail loaded into Thumbnail Lab') }
      })()
    } else if (kind === 'video') {
      ;(async () => {
        setVideoPath(path)
        const d = await api('POST', `/api/pipeline/projects/${current.id}/attach`, {
          key: 'raw_video',
          path_or_url: path,
          stage_only: true,
        })
        if (d.error) { toast.error(d.error); return }
        if (d.project) {
          setCurrent(d.project)
          setProjects((prev) => prev.map((x) => (x.id === d.project.id ? { ...x, ...d.project } : x)))
        }
        toast.success(d.message || 'Attached raw video — click Analyze & Build Rough Cut when ready')
      })()
    } else if (kind === 'doc') {
      ;(async () => {
        const d = await api('POST', '/api/producer/extract-doc', { path })
        if (d.error) toast.error(d.error)
        else if (d.text) {
          setScriptDraft(d.text)
          setStep(2)
          const saved = await api('PUT', `/api/producer/projects/${current.id}/script`, {
            script_text: d.text.trim(),
            open_pdf: false,
            rebuild_visuals: false,
          })
          if (saved.error) {
            setScriptDirty(true)
            toast.error(saved.error)
          } else {
            setCurrent(saved.project)
            setScriptDirty(false)
            toast.success(`Loaded ${d.filename} — click Generate Slides from Script`)
          }
        }
      })()
    }
  }, [externalDropEvent])

  function handleSelectAngleCard(idx) {
    setSelAngle(idx)
    const a = (current?.angles || [])[idx]
    if (a) {
      setLockTitle(a.title || '')
      setLockThumb(a.thumbnail_hook || '')
      setLockHook(a.hook_30s || '')
    }
  }

  async function handleMoveBucket(pid, bucket) {
    const d = await api('PUT', `/api/producer/projects/${pid}/status`, { bucket })
    if (d.error) { toast.error(d.error); return }
    setProjects((prev) => prev.map((x) => (x.id === pid ? { ...x, ...d.project } : x)))
    if (current?.id === pid) setCurrent(d.project)
    toast.success(bucket === 'published' ? 'Moved to Published' : 'Moved to In Progress')
  }

  useEffect(() => {
    if (!confirmDeleteHeader) return
    const t = setTimeout(() => setConfirmDeleteHeader(false), 5000)
    return () => clearTimeout(t)
  }, [confirmDeleteHeader])

  async function handleDeleteProject(pid, skipConfirm = false) {
    if (!skipConfirm && !window.confirm('Delete this card from Planner? (Your files in NeonProject/Production stay safe on disk.)')) return
    const d = await api('DELETE', `/api/producer/projects/${pid}`)
    if (d?.error) { toast.error(d.error); return }
    const next = projects.filter((x) => x.id !== pid)
    setProjects(next)
    onProjectsChange?.(next)
    setConfirmDeleteHeader(false)
    if (current?.id === pid) {
      setCurrent(null)
      if (viewMode === 'detail') {
        setViewMode(returnView || 'calendar')
      }
    }
    if (selectedProjectId === pid) {
      onSelectProjectId?.(next[0]?.id || null)
    }
    loadDash()
    toast.success('Card deleted')
  }

  function handleOpenFolder(path) {
    api('POST', '/api/open-folder', { path: path || prodRoot })
  }

  async function handleClearError(resetBusy = false) {
    if (!current) return
    if (resetBusy && !window.confirm('Reset this running task status so you can retry?')) return
    const d = await api('POST', `/api/producer/projects/${current.id}/clear-error`, { reset_busy: resetBusy })
    if (d.error) { toast.error(d.error); return }
    setCurrent(d.project)
  }

  async function handleRetryPitch() {
    if (!current) return
    const d = await api('POST', `/api/producer/projects/${current.id}/retry-pitch`, {})
    if (d.error) { toast.error(d.error); return }
    setCurrent(d.project)
    toast.success('Retrying research & 3 angles…')
  }

  async function handleApproveAngle() {
    if (!current) return
    const d = await api('POST', `/api/producer/projects/${current.id}/approve-angle`, {
      angle_idx: selAngle,
      tweak_note: tweakNote.trim(),
      locked_title: lockTitle.trim(),
      locked_thumbnail_hook: lockThumb.trim(),
      locked_hook_30s: lockHook.trim(),
    })
    if (d.error) { toast.error(d.error); return }
    setCurrent(d.project)
    setStep(2)
    toast.success('Locked hook → writing script, Screen-2 PDF & 1080p slides…')
  }

  async function handleSaveScript(rebuildVisuals = false) {
    if (!current || !scriptDraft.trim()) { toast.error('Script cannot be empty'); return }
    const d = await api('PUT', `/api/producer/projects/${current.id}/script`, {
      script_text: scriptDraft.trim(),
      open_pdf: true,
      rebuild_visuals: rebuildVisuals,
    })
    if (d.error) { toast.error(d.error); return }
    setCurrent(d.project)
    setScriptDirty(false)
    toast.success('Script saved & Screen-2 Recording PDF refreshed')
  }

  async function handleImportScriptFile() {
    if (!current) return
    const d = await api('POST', '/api/producer/pick-doc', {})
    if (d.error) { toast.error(d.error); return }
    if (d.text) {
      setScriptDraft(d.text)
      // Immediately persist imported script so word count & Generate Slides use this exact script right away
      const saved = await api('PUT', `/api/producer/projects/${current.id}/script`, {
        script_text: d.text.trim(),
        open_pdf: false,
        rebuild_visuals: false,
      })
      if (saved.error) {
        setScriptDirty(true)
        toast.error(saved.error)
      } else {
        setCurrent(saved.project)
        setScriptDirty(false)
        toast.success(`Loaded ${d.filename} — click Generate Slides from Script`)
      }
    }
  }

  async function handleOpenProjectPdf(pid, toggleDark = false) {
    if (!pid) return
    setOpeningPdfId(pid)
    try {
      const targetProj = projects.find((x) => x.id === pid) || (current?.id === pid ? current : null)
      const nextDark = toggleDark ? !targetProj?.pdf_dark : !!targetProj?.pdf_dark
      const d = await api('POST', `/api/producer/projects/${pid}/open-pdf`, { dark: nextDark, rebuild: toggleDark })
      if (d.error) { toast.error(d.error); return }
      if (d.url) {
        window.open(d.url, '_blank', 'noopener,noreferrer')
        toast.success('Opened linked script')
        return
      }
      if (d.project) {
        setProjects((prev) => prev.map((x) => (x.id === pid ? { ...x, ...d.project } : x)))
        if (current?.id === pid) {
          setCurrent(d.project)
          if (d.project.script_text && !scriptDirty) setScriptDraft(d.project.script_text)
        }
      } else if (current?.id === pid) {
        setCurrent({ ...current, pdf_dark: d.pdf_dark, pdf_path: d.pdf_path })
      }
      toast.success(toggleDark ? `Switched to ${nextDark ? 'Dark' : 'Light'} Script PDF` : 'Opened Script PDF in Preview')
    } finally {
      setOpeningPdfId('')
    }
  }

  async function handleOpenPdf(toggleDark = false) {
    if (!current) return
    return handleOpenProjectPdf(current.id, toggleDark)
  }

  async function handleRewrite(mode, customNote = '') {
    if (!current) return
    const d = await api('POST', `/api/producer/projects/${current.id}/rewrite`, { mode, custom_note: customNote })
    if (d.error) { toast.error(d.error); return }
    setCurrent(d.project)
    setCustomRewrite('')
    setScriptDirty(false)
    toast.success('Rewriting script & refreshing PDF + slides…')
  }

  async function handleRebuildVisuals() {
    if (!current) return
    const textToUse = (scriptDraft || current.script_text || '').trim()
    if (!textToUse) {
      toast.error('Import or paste a script first before generating slides')
      return
    }
    const d = await api('POST', `/api/producer/projects/${current.id}/rebuild-visuals`, {
      script_text: textToUse,
    })
    if (d.error) { toast.error(d.error); return }
    setCurrent(d.project)
    setScriptDirty(false)
    toast.success('Generating 1080p slides directly from your script…')
  }

  async function handlePickVideo() {
    const d = await api('POST', '/api/snipcut/pick-file', {})
    if (d.path) setVideoPath(d.path)
  }

  async function handleAttachVideo(pathOverride, syncOverride) {
    if (!current) return
    const target = (pathOverride || videoPath || current.checklist?.raw_video?.path_or_url || '').trim()
    if (!target) { toast.error('Browse or drop your recorded video file first'); return }
    const syncVal = syncOverride !== undefined ? parseInt(syncOverride, 10) : (parseInt(audioSyncMs, 10) || 300)
    setStartingRoughcut(true)
    try {
      const d = await api('POST', `/api/producer/projects/${current.id}/attach-video`, {
        video_path: target,
        audio_sync_ms: Number.isFinite(syncVal) ? syncVal : 300,
      })
      if (d.error) { toast.error(d.error); return }
      if (d.project) {
        setCurrent(d.project)
        setProjects((prev) => prev.map((x) => (x.id === d.project.id ? { ...x, ...d.project } : x)))
      }
      toast.success('Started Rough Cut with card Phase 3 folder · Stage → 4. Editing & Animations')
      onOpenRoughcutJob?.(d.job_id)
    } finally {
      setStartingRoughcut(false)
    }
  }

  async function handleVoiceCalibrate() {
    if (!current) return
    const d = await api('POST', `/api/producer/projects/${current.id}/voice-calibrate`, {})
    if (d.error) { toast.error(d.error); return }
    setCurrent(d.project)
    toast.success('Comparing your actual recording vs. script…')
  }

  async function handleApplyVoiceRules() {
    if (!current) return
    const rules = (current.voice_calibration?.proposed_rules || []).filter((_, i) => checkedRules[i])
    if (!rules.length) { toast.error('Select at least one rule'); return }
    const d = await api('POST', `/api/producer/projects/${current.id}/voice-calibrate/apply`, { rules })
    if (d.error) { toast.error(d.error); return }
    setCurrent(d.project)
    toast.success(`Saved ${d.added} rules to Tevis_Voice_Style.md`)
  }

  async function handleGeneratePublishKit() {
    if (!current) return
    const d = await api('POST', `/api/producer/projects/${current.id}/publish-kit`, {})
    if (d.error) { toast.error(d.error); return }
    setCurrent(d.project)
    toast.success('Generating YouTube Description & Hashtags (keeping stage in Packaging)…')
  }

  async function handleSavePackaging(targetStage = '') {
    if (!current) return
    const d = await api('POST', `/api/producer/projects/${current.id}/finalize`, {
      selected_title_idx: selTitleIdx,
      desc_intro: descIntro,
      hashtags,
      fiscal: !!sponsors.fiscal,
      kalshi: !!sponsors.kalshi,
      custom: sponsors.custom || '',
      target_stage: targetStage,
    })
    if (d.error) { toast.error(d.error); return }
    setCurrent(d.project)
    setProjects((prev) => prev.map((x) => (x.id === d.project.id ? { ...x, ...d.project } : x)))
    if (targetStage === 'scheduled') {
      toast.success('Scheduled on YouTube! Description copied & stage → 6. Scheduled')
    } else if (targetStage === 'published') {
      toast.success('Published! Description copied to clipboard & stage → 7. Published')
    } else {
      toast.success('Description copied & packaging saved (stage stays in Packaging)')
    }
  }

  const inProgress = projects.filter((p) => p.status !== 'published')
  const published = projects.filter((p) => p.status === 'published')

  const activeTitle =
    (current?.packaging?.titles || [])[selTitleIdx]?.title ||
    lockTitle ||
    current?.title ||
    ''
  const activeHook =
    (current?.packaging?.titles || [])[selTitleIdx]?.thumbnail_hook ||
    lockThumb ||
    ''

  railMoveRef.current = (proj, targetBucket) => {
    const isAlreadyPub = proj.status === 'published'
    if ((targetBucket === 'published' && isAlreadyPub) || (targetBucket === 'in_progress' && !isAlreadyPub)) return
    handleMoveBucket(proj.id, targetBucket)
  }

  useEffect(() => {
    const cancel = () => {
      railPendingRef.current = null
      railActiveRef.current = null
      setRailDrag(null)
      setDropZone(null)
    }
    const onMove = (e) => {
      if (railPendingRef.current && !railActiveRef.current) {
        if (Math.hypot(e.clientX - railPendingRef.current.startX, e.clientY - railPendingRef.current.startY) >= 6) {
          railActiveRef.current = railPendingRef.current.proj
          railPendingRef.current = null
          setRailDrag({ proj: railActiveRef.current, x: e.clientX, y: e.clientY })
        }
        return
      }
      if (!railActiveRef.current) return
      setRailDrag({ proj: railActiveRef.current, x: e.clientX, y: e.clientY })
      const hit = document.elementsFromPoint(e.clientX, e.clientY).find((el) => el.dataset?.dropBucket)
      setDropZone(hit ? hit.dataset.dropBucket : null)
    }
    const onUp = (e) => {
      const active = railActiveRef.current
      railPendingRef.current = null
      railActiveRef.current = null
      if (!active) return
      railJustDraggedRef.current = true
      setTimeout(() => { railJustDraggedRef.current = false }, 100)
      const hit = document.elementsFromPoint(e.clientX, e.clientY).find((el) => el.dataset?.dropBucket)
      const bucket = hit?.dataset?.dropBucket
      setRailDrag(null)
      setDropZone(null)
      if (bucket) railMoveRef.current?.(active, bucket)
    }
    window.addEventListener('pointermove', onMove)
    window.addEventListener('pointerup', onUp)
    window.addEventListener('blur', cancel)
    return () => {
      window.removeEventListener('pointermove', onMove)
      window.removeEventListener('pointerup', onUp)
      window.removeEventListener('blur', cancel)
    }
  }, [])

  const renderRailItem = (p, isPub) => {
    const selected = current?.id === p.id
    const st = statusTone(p)
    const isDraggingThis = railDrag?.proj?.id === p.id
    return (
      <div
        key={p.id}
        onPointerDown={(e) => {
          if (e.button !== 0 || e.target.closest('button, input, a')) return
          railPendingRef.current = { startX: e.clientX, startY: e.clientY, proj: p }
        }}
        onClick={() => { if (!railJustDraggedRef.current) onSelectProjectId?.(p.id) }}
        className={cn(
          'group px-3.5 py-2.5 border-b border-[var(--border)] cursor-grab active:cursor-grabbing transition-colors select-none touch-none',
          selected ? 'bg-[var(--surface-active)]' : 'hover:bg-[var(--surface-hover)]',
          isDraggingThis && 'opacity-30'
        )}
      >
        <div className="flex items-center justify-between gap-2 mb-1">
          <div className="flex items-center gap-1.5 min-w-0">
            <StatusDot tone={st.tone} pulse={st.pulse} />
            <span className="font-mono-ui text-[11px] font-semibold text-[var(--ink)]">{p.ticker || 'NEW'}</span>
            {p.kalshi_ad && (
              <KalshiAdToggle
                variant="chip"
                checked={true}
                onToggle={(v) => handleToggleKalshiAd(p.id, v)}
              />
            )}
            <span className="text-[10.5px] text-[var(--ink-muted)] truncate">{st.label}</span>
          </div>
          <div className="flex items-center gap-0.5 opacity-0 group-hover:opacity-100 transition-opacity">
            <button
              type="button"
              onClick={(e) => { e.stopPropagation(); handleMoveBucket(p.id, isPub ? 'in_progress' : 'published') }}
              title={isPub ? 'Move to In Progress' : 'Mark Published'}
              className="h-5 w-5 inline-flex items-center justify-center rounded hover:bg-[var(--surface-hover)] text-[var(--ink-secondary)] cursor-pointer"
            >
              {isPub ? <Undo2 className="h-3 w-3" /> : <Check className="h-3 w-3" />}
            </button>
            {p.folder_path && (
              <button
                type="button"
                onClick={(e) => { e.stopPropagation(); handleOpenFolder(p.folder_path) }}
                title="Open in Finder"
                className="h-5 w-5 inline-flex items-center justify-center rounded hover:bg-[var(--surface-hover)] text-[var(--ink-secondary)] cursor-pointer"
              >
                <FolderOpen className="h-3 w-3" />
              </button>
            )}
            <button
              type="button"
              onClick={(e) => { e.stopPropagation(); handleDeleteProject(p.id) }}
              title="Remove from list"
              className="h-5 w-5 inline-flex items-center justify-center rounded hover:bg-[var(--brand-soft)] text-[var(--ink-muted)] hover:text-[var(--brand)] cursor-pointer"
            >
              <Trash2 className="h-3 w-3" />
            </button>
          </div>
        </div>
        <div className={cn('text-[12.5px] leading-snug line-clamp-2', selected ? 'text-[var(--ink)] font-medium' : 'text-[var(--ink-secondary)]')}>
          {p.title || p.ticker || 'Untitled Video'}
        </div>
        {(p.script_stats?.word_count || p.visuals_summary?.rendered_count) ? (
          <div className="mt-1 font-mono-ui text-[10.5px] text-[var(--ink-muted)]">
            {p.script_stats?.word_count ? `${p.script_stats.word_count}w` : ''}
            {p.script_stats?.word_count && p.visuals_summary?.rendered_count ? ' · ' : ''}
            {p.visuals_summary?.rendered_count ? `${p.visuals_summary.rendered_count} slides` : ''}
          </div>
        ) : null}
      </div>
    )
  }

  // Jump into detail when an explicit stepHint is passed (e.g. Rough Cut -> Publish Kit handoff or New Card)
  useEffect(() => {
    if (initialStepHint !== null && initialStepHint !== undefined && selectedProjectId) {
      setViewMode('detail')
    }
  }, [initialStepHint, selectedProjectId])

  async function handleChangeStage(pid, nextStage) {
    const d = await api('PUT', `/api/pipeline/projects/${pid}`, { stage: nextStage })
    if (d.error) { toast.error(d.error); return }
    if (d.project) {
      setProjects((prev) => prev.map((x) => (x.id === pid ? { ...x, ...d.project } : x)))
      if (current?.id === pid) setCurrent(d.project)
    }
    loadDash()
    toast.success(`Moved to ${stageDisplayLabel(nextStage)}`)
  }

  async function handleChangeDate(pid, targetDate) {
    const d = await api('PUT', `/api/pipeline/projects/${pid}`, { target_date: targetDate || '' })
    if (d.error) { toast.error(d.error); return }
    if (d.project) {
      setProjects((prev) => prev.map((x) => (x.id === pid ? { ...x, ...d.project } : x)))
      if (current?.id === pid) setCurrent(d.project)
    }
    loadDash()
    toast.success(targetDate ? `Scheduled for ${targetDate}` : 'Moved to Unscheduled')
  }

  async function handleToggleKalshiAd(pid, nextVal) {
    const val = Boolean(nextVal)
    // Optimistic update so clicking K feels instant on every card
    setProjects((prev) => prev.map((x) => (x.id === pid ? { ...x, kalshi_ad: val } : x)))
    if (current?.id === pid) setCurrent((cur) => (cur ? { ...cur, kalshi_ad: val } : cur))
    const d = await api('PUT', `/api/pipeline/projects/${pid}`, { kalshi_ad: val })
    if (d.error) {
      // Revert on failure
      setProjects((prev) => prev.map((x) => (x.id === pid ? { ...x, kalshi_ad: !val } : x)))
      if (current?.id === pid) setCurrent((cur) => (cur ? { ...cur, kalshi_ad: !val } : cur))
      toast.error(d.error)
      return
    }
    if (d.project) {
      setProjects((prev) => prev.map((x) => (x.id === pid ? { ...x, ...d.project } : x)))
      if (current?.id === pid) setCurrent(d.project)
    }
    toast.success(val ? 'Marked Kalshi Ad included' : 'Removed Kalshi Ad mark')
  }

  async function handleQuickCreateCard({ ticker, title, target_date, stage = 'idea' }) {
    const d = await api('POST', '/api/pipeline/cards', { ticker, title, target_date, stage })
    if (d.error) { toast.error(d.error); return }
    if (d.project) {
      setProjects((prev) => {
        const next = [d.project, ...prev]
        onProjectsChange?.(next)
        return next
      })
      loadDash()
      toast.success(`Scheduled ${d.project.ticker} on ${target_date || 'Unscheduled'}`)
    }
  }

  async function handlePickCsv() {
    const d = await api('POST', '/api/planner/analytics/pick-csv', {})
    if (d.error) { toast.error(d.error); return }
    if (d.dashboard) {
      setDash(d.dashboard)
      toast.success('YouTube analytics CSV refreshed')
    }
  }

  function switchStudioView(nextView) {
    setViewMode(nextView)
    if (nextView === 'calendar' || nextView === 'board') {
      setReturnView(nextView)
    }
    onStudioSubViewChange?.(nextView)
  }

  async function handleSaveTags(pid, nextTags) {
    const d = await api('PUT', `/api/pipeline/projects/${pid}`, { tags: nextTags })
    if (d.error) { toast.error(d.error); return }
    if (d.project) {
      setProjects((prev) => prev.map((x) => (x.id === pid ? { ...x, ...d.project } : x)))
      if (current?.id === pid) setCurrent(d.project)
    }
  }

  async function handleSaveCardOverview() {
    if (!current) return
    const cleanTicker = cardTickerDraft.trim().toUpperCase().slice(0, 18) || current.ticker || 'VIDEO'
    const cleanTitle = cardTitleDraft.trim() || cleanTicker || 'Untitled Video'
    const cleanNotes = cardNotesDraft.trim()
    if (
      cleanTicker === (current.ticker || '').trim().toUpperCase() &&
      cleanTitle === (current.title || '').trim() &&
      cleanNotes === (current.pitch_text || '').trim()
    ) {
      return
    }
    setSavingMeta(true)
    try {
      const d = await api('PUT', `/api/pipeline/projects/${current.id}`, {
        ticker: cleanTicker,
        title: cleanTitle,
        pitch_text: cleanNotes,
      })
      if (d.error) { toast.error(d.error); return }
      if (d.project) {
        setCurrent(d.project)
        setCardTickerDraft(d.project.ticker || cleanTicker)
        setCardTitleDraft(d.project.title || cleanTitle)
        setCardNotesDraft(d.project.pitch_text || '')
        setProjects((prev) => {
          const next = prev.map((x) => (x.id === current.id ? { ...x, ...d.project } : x))
          onProjectsChange?.(next)
          return next
        })
        loadDash()
        toast.success('Card details saved')
      }
    } finally {
      setSavingMeta(false)
    }
  }

  async function handlePromoteRoughcut(rcId) {
    const d = await api('POST', `/api/pipeline/promote-roughcut/${rcId}`, {})
    if (d.error) { toast.error(d.error); return }
    if (d.project) {
      await loadList(false)
      onSelectProjectId?.(d.project.id)
      setCurrent(d.project)
      setViewMode('detail')
      toast.success(`Opened ${d.project.ticker || 'Video'} as a Kanban card`)
    }
  }

  async function handleRoughcutStage(rcId, stage) {
    const d = await api('PUT', `/api/roughcut/jobs/${rcId}/stage`, { stage })
    if (d.error) { toast.error(d.error); return }
    setUnlinkedRoughcuts((prev) => prev.filter((x) => x.id !== rcId))
    toast.success(`Marked recording as ${stageDisplayLabel(stage)}`)
  }

  async function handleFreeProjectCache(rcId, label) {
    if (!window.confirm(`Free ${label} of ClipCutter render cache? Your raw video, Phase 3 folder, and exported Resolve XML stay 100% untouched.`)) return
    const d = await api('POST', `/api/roughcut/jobs/${rcId}/free-space`, {})
    if (d.error) { toast.error(d.error); return }
    toast.success(`Freed ${d.freed_label || label} of disk space!`)
    loadList(false)
    if (current?.id) loadProject(current.id, false)
  }

  if (viewMode === 'calendar' || viewMode === 'board' || viewMode === 'market_desk') {
    const activeCount = projects.filter((p) => p.stage !== 'published' && p.stage !== 'archived').length
    return (
      <div className="flex h-full flex-col overflow-hidden bg-[var(--bg)]">
        {/* Unified Studio Top Bar: Calendar (Default) | Board (Kanban) | Market Desk */}
        <header className="flex h-[52px] shrink-0 items-center justify-between gap-2 border-b border-[var(--border)] bg-[var(--surface)] px-3.5 xl:px-5 min-w-0">
          <div className="flex items-center gap-2.5 min-w-0">
            <h1 className="hidden sm:block text-[14.5px] font-semibold tracking-[-0.015em] text-[var(--ink)] shrink-0">Studio</h1>
            <nav className="inline-flex items-center gap-0.5 rounded-[8px] border border-[var(--border)] bg-[var(--surface-subtle)] p-[3px] shrink-0">
              {[
                { id: 'calendar', label: 'Calendar', icon: Calendar },
                { id: 'board', label: 'Board', icon: Kanban },
                { id: 'market_desk', label: 'Market Desk', icon: Newspaper },
              ].map((tab) => {
                const Icon = tab.icon
                const active = viewMode === tab.id
                return (
                  <button
                    key={tab.id}
                    type="button"
                    onClick={() => switchStudioView(tab.id)}
                    className={cn(
                      'inline-flex items-center gap-1.5 rounded-[5px] px-2.5 py-1 text-[12px] cursor-pointer transition-colors whitespace-nowrap',
                      active
                        ? 'bg-[var(--surface)] text-[var(--ink)] font-medium shadow-xs'
                        : 'text-[var(--ink-secondary)] hover:text-[var(--ink)]'
                    )}
                  >
                    <Icon className="h-3.5 w-3.5" />
                    <span>{tab.label}</span>
                  </button>
                )
              })}
            </nav>
            <span className="hidden lg:inline font-mono-ui text-[11px] text-[var(--ink-muted)]">
              {activeCount} active
            </span>
          </div>

          <div className="flex items-center gap-1.5 shrink-0">
            <Button variant="ghost" size="icon-xs" onClick={() => handleOpenFolder('')} title="Open Production Folder">
              <FolderOpen className="h-3.5 w-3.5" />
            </Button>
            <Button
              variant="ghost"
              size="icon-xs"
              onClick={() => Promise.all([loadList(true), loadDash()]).then(() => toast.success('Synced Studio & Production folder'))}
              title="Sync Production Folder"
            >
              <RefreshCw className="h-3.5 w-3.5" />
            </Button>
            <Button variant="primary" size="xs" onClick={() => onOpenNewVideo('card')}>
              <Plus className="h-3.5 w-3.5" /> New Card
            </Button>
          </div>
        </header>

        {/* Active Studio Sub-View */}
        {viewMode === 'calendar' && (
          <WeeklyCalendarView
            projects={projects}
            unlinkedRoughcuts={unlinkedRoughcuts}
            dash={dash}
            contentTiers={contentTiers}
            onOpenTierSettings={onOpenTierSettings}
            onOpenCard={(pid) => {
              setReturnView('calendar')
              onSelectProjectId?.(pid)
              setViewMode('detail')
            }}
            onChangeStage={handleChangeStage}
            onChangeDate={handleChangeDate}
            onToggleKalshiAd={handleToggleKalshiAd}
            onQuickCreateCard={handleQuickCreateCard}
            onDeleteProject={handleDeleteProject}
            onPromoteRoughcut={handlePromoteRoughcut}
            onRoughcutStage={handleRoughcutStage}
            onOpenScriptPdf={(pid) => handleOpenProjectPdf(pid, false)}
            openingPdfId={openingPdfId}
            onPickCsv={handlePickCsv}
          />
        )}

        {viewMode === 'board' && (
          <KanbanBoard
            embeddedInStudio
            projects={projects}
            unlinkedRoughcuts={unlinkedRoughcuts}
            onOpenCard={(pid) => {
              setReturnView('board')
              onSelectProjectId?.(pid)
              setViewMode('detail')
            }}
            onChangeStage={handleChangeStage}
            onToggleKalshiAd={handleToggleKalshiAd}
            onDeleteProject={handleDeleteProject}
            onOpenNewVideo={onOpenNewVideo}
            onSyncDisk={() => loadList(true).then(() => toast.success('Synced Production folder'))}
            onOpenFolder={handleOpenFolder}
            onPromoteRoughcut={handlePromoteRoughcut}
            onRoughcutStage={handleRoughcutStage}
            onOpenScriptPdf={(pid) => handleOpenProjectPdf(pid, false)}
            openingPdfId={openingPdfId}
            onFreeCache={handleFreeProjectCache}
            onSwitchToSplit={() => setViewMode('split')}
          />
        )}

        {viewMode === 'market_desk' && (
          <PlannerView
            marketDeskOnly
            onOpenNewVideo={onOpenNewVideo}
            onJumpToProducer={(pid, initStep) => {
              setReturnView('calendar')
              onSelectProjectId?.(pid)
              if (initStep) setStep(initStep)
              setViewMode('detail')
            }}
            onCardsChanged={() => { loadList(false); loadDash() }}
            externalCsvDrop={externalCsvDrop}
            externalBriefDrop={externalBriefDrop}
          />
        )}
      </div>
    )
  }

  return (
    <div className={cn('grid h-full overflow-hidden bg-[var(--bg)]', viewMode === 'split' ? 'grid-cols-[268px_1fr]' : 'grid-cols-1')}>
      {/* LEFT MASTER RAIL (Shown in Split View) */}
      {viewMode === 'split' && (
      <aside className="flex flex-col border-r border-[var(--border)] bg-[var(--surface)] overflow-hidden">
        <div className="flex h-[52px] shrink-0 items-center justify-between px-3.5 border-b border-[var(--border)]">
          <span className="text-[13.5px] font-semibold tracking-[-0.015em] text-[var(--ink)]">Producer</span>
          <div className="flex items-center gap-1">
            <Button variant="ghost" size="icon-xs" onClick={() => setViewMode('board')} title="Kanban Board View">
              <LayoutGrid className="h-3.5 w-3.5" />
            </Button>
            <Button variant="ghost" size="icon-xs" onClick={() => handleOpenFolder('')} title="Open Production Folder">
              <FolderOpen className="h-3.5 w-3.5" />
            </Button>
            <Button variant="ghost" size="icon-xs" onClick={() => loadList(true).then(() => toast.success('Synced Production folder'))} title="Sync Production Folder">
              <RefreshCw className="h-3.5 w-3.5" />
            </Button>
            <Button variant="primary" size="xs" onClick={() => onOpenNewVideo('card')}>
              <Plus className="h-3 w-3" />
              New
            </Button>
          </div>
        </div>

        <div className="flex-1 overflow-y-auto">
          {/* In Progress Drop Zone */}
          <div
            data-drop-bucket="in_progress"
            className={cn('transition-colors', dropZone === 'in_progress' && 'bg-[var(--surface-active)] ring-1 ring-inset ring-[var(--ink)]')}
          >
            <div className="flex items-center justify-between px-3.5 py-2 text-[10.5px] font-semibold uppercase tracking-[0.07em] text-[var(--ink-muted)] border-b border-[var(--border)] bg-[var(--surface-subtle)]">
              <span>In Progress</span>
              <span className="font-mono-ui">{inProgress.length}</span>
            </div>
            {loadingList ? (
              <div className="p-4 text-[12px] text-[var(--ink-muted)]">Loading…</div>
            ) : inProgress.length === 0 ? (
              <div className="p-4 text-[12px] text-[var(--ink-muted)]">No active drafts. Click + New above.</div>
            ) : (
              inProgress.map((p) => renderRailItem(p, false))
            )}
          </div>

          {/* Published Drop Zone */}
          <div
            data-drop-bucket="published"
            className={cn('transition-colors min-h-[120px]', dropZone === 'published' && 'bg-[var(--surface-active)] ring-1 ring-inset ring-[var(--ink)]')}
          >
            <div className="flex items-center justify-between px-3.5 py-2 text-[10.5px] font-semibold uppercase tracking-[0.07em] text-[var(--ink-muted)] border-b border-[var(--border)] bg-[var(--surface-subtle)]">
              <span>Published</span>
              <span className="font-mono-ui">{published.length}</span>
            </div>
            {published.length === 0 ? (
              <div className="p-4 text-[11.5px] text-[var(--ink-muted)]">Drag finished cards here to archive.</div>
            ) : (
              published.map((p) => renderRailItem(p, true))
            )}
          </div>
        </div>
      </aside>
      )}

      {/* RIGHT FOCUSED DETAIL STUDIO */}
      <main className="flex flex-col overflow-hidden bg-[var(--bg)]">
        {!current ? (
          <div className="flex flex-1 flex-col items-center justify-center p-8 text-center">
            <h2 className="text-[16px] font-semibold text-[var(--ink)]">Start a video from any stage</h2>
            <p className="mt-1 text-[13px] text-[var(--ink-secondary)] max-w-md">
              Jump in with a voice pitch, pasted research notes, a finished script for instant PDF + slides, or Publish &amp; Thumbnail Lab.
            </p>
            <div className="mt-5 flex items-center gap-2 flex-wrap justify-center">
              <Button variant="primary" size="sm" onClick={() => onOpenNewVideo('pitch')}>Voice Pitch</Button>
              <Button variant="secondary" size="sm" onClick={() => onOpenNewVideo('research')}>From Research</Button>
              <Button variant="secondary" size="sm" onClick={() => onOpenNewVideo('script')}>Script → Slides</Button>
              <Button variant="secondary" size="sm" onClick={() => onOpenNewVideo('publish')}>Publish &amp; Thumb</Button>
            </div>
          </div>
        ) : (
          <>
            {/* Detail Top Bar (Back to Calendar/Board + Stage Tag + Target Date + Mark Published) */}
            <header className="flex min-h-[52px] shrink-0 items-center justify-between gap-3 border-b border-[var(--border)] px-5 py-2 bg-[var(--surface)] flex-wrap">
              <div className="flex items-center gap-2.5 min-w-0">
                <Button variant="secondary" size="xs" onClick={() => setViewMode(returnView || 'calendar')}>
                  <ArrowLeft className="h-3.5 w-3.5" /> {returnView === 'board' ? 'Board' : 'Calendar'}
                </Button>
                <TickerBadge ticker={current.ticker || 'VIDEO'} size="md" className="shrink-0" />
                <span className="text-[13.5px] font-medium text-[var(--ink)] truncate max-w-[260px]">{current.title || 'Untitled Video'}</span>
                <div className="inline-flex items-center gap-1.5 rounded-full border border-[var(--border)] bg-[var(--surface-subtle)] pl-2.5 pr-1 py-0.5 shrink-0">
                  <span className="text-[10px] font-semibold uppercase tracking-[0.06em] text-[var(--ink-muted)] select-none">Status</span>
                  <StagePillSelect
                    value={current.stage || 'idea'}
                    onChange={(nextStage) => handleChangeStage(current.id, nextStage)}
                    variant="header"
                    title="Manually change card status / stage"
                  />
                </div>
                <label
                  title="Scheduled publish date on Studio Calendar (click to change)"
                  className="relative inline-flex items-center gap-1.5 h-7 rounded-full border border-[var(--border)] bg-[var(--surface-subtle)] px-2.5 text-[11.5px] font-medium text-[var(--ink-secondary)] hover:border-[var(--border-strong)] hover:text-[var(--ink)] cursor-pointer transition-colors"
                >
                  <Calendar className="h-3 w-3 shrink-0 opacity-75" />
                  <span className="whitespace-nowrap leading-none">
                    {formatPrettyDate(current.target_date) || 'Set Date'}
                  </span>
                  <input
                    type="date"
                    value={(current.target_date || '').slice(0, 10)}
                    onChange={(e) => handleChangeDate(current.id, e.target.value)}
                    className="absolute inset-0 opacity-0 cursor-pointer w-full h-full"
                  />
                </label>
                <KalshiAdToggle
                  variant="header"
                  checked={Boolean(current.kalshi_ad)}
                  onToggle={(v) => handleToggleKalshiAd(current.id, v)}
                />
              </div>

              <div className="flex items-center gap-2 min-w-0 flex-wrap">
                <nav className="flex items-center gap-0.5 rounded-[8px] bg-[var(--surface-subtle)] p-[3px] border border-[var(--border)] overflow-x-auto">
                  {[
                    [0, 'Checklist'],
                    [1, '1. Angles'],
                    [2, '2. Script & Slides'],
                    [3, '3. Cut'],
                    [4, '4. Packaging'],
                    [5, '5. Distribute'],
                  ].map(([n, lbl]) => (
                    <button
                      key={n}
                      type="button"
                      onClick={() => setStep(n)}
                      className={cn(
                        'px-2 py-1 rounded-[5px] text-[11.5px] cursor-pointer transition-colors whitespace-nowrap',
                        step === n
                          ? 'bg-[var(--surface)] text-[var(--ink)] font-medium shadow-xs'
                          : 'text-[var(--ink-secondary)] hover:text-[var(--ink)]'
                      )}
                    >
                      {lbl}
                    </button>
                  ))}
                </nav>
                {current.stage === 'scheduled' && (
                  <Button variant="primary" size="xs" onClick={() => handleChangeStage(current.id, 'published')}>
                    <Check className="h-3 w-3" /> Mark Published
                  </Button>
                )}
                {current.stage === 'published' && (current.cache_bytes || 0) > 100 * 1024 * 1024 && current.roughcut_job_id && (
                  <Button variant="secondary" size="xs" onClick={() => handleFreeProjectCache(current.roughcut_job_id, current.cache_label)}>
                    <HardDrive className="h-3 w-3" /> Free {current.cache_label}
                  </Button>
                )}
                {current.folder_path && (
                  <Button variant="ghost" size="icon-xs" onClick={() => handleOpenFolder(current.folder_path)} title="Open folder in Finder">
                    <FolderOpen className="h-3.5 w-3.5" />
                  </Button>
                )}
                {(current.has_script_source || current.pdf_path || current.script_text || current.folder_path) && (
                  <Button
                    variant={current.stage === 'ready_to_record' ? 'primary' : 'secondary'}
                    size="xs"
                    disabled={openingPdfId === current.id}
                    onClick={() => handleOpenPdf(false)}
                    title="Open Recording Script PDF (auto-pulls from Phase 3 folder if needed)"
                  >
                    {openingPdfId === current.id ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <FileText className="h-3.5 w-3.5" />}
                    Open Script PDF
                  </Button>
                )}
                {confirmDeleteHeader ? (
                  <div className="inline-flex items-center gap-1 rounded-[7px] border border-rose-500/40 bg-rose-500/10 px-1.5 py-0.5 shrink-0">
                    <button
                      type="button"
                      onClick={() => handleDeleteProject(current.id, true)}
                      className="h-6 px-2 rounded-[5px] bg-rose-600 text-white text-[11px] font-semibold hover:bg-rose-500 cursor-pointer transition-colors whitespace-nowrap"
                    >
                      Confirm
                    </button>
                    <button
                      type="button"
                      onClick={() => setConfirmDeleteHeader(false)}
                      title="Cancel delete"
                      className="h-6 w-6 inline-flex items-center justify-center rounded-[5px] text-[var(--ink-secondary)] hover:text-[var(--ink)] cursor-pointer"
                    >
                      <X className="h-3.5 w-3.5" />
                    </button>
                  </div>
                ) : (
                  <Button
                    variant="ghost"
                    size="xs"
                    onClick={() => setConfirmDeleteHeader(true)}
                    title="Delete this card (keeps your files on disk safely)"
                    className="text-[var(--ink-muted)] hover:text-rose-400 hover:bg-rose-500/10"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                    Delete
                  </Button>
                )}
              </div>
            </header>

            {/* Tags Strip */}
            <div className="flex items-center gap-1.5 flex-wrap px-5 py-1.5 border-b border-[var(--border)] bg-[var(--surface-subtle)]/50 text-[11px]">
              <span className="text-[10.5px] uppercase tracking-[0.06em] text-[var(--ink-muted)] mr-1">Tags:</span>
              {(current.tags || []).map((tag) => (
                <span key={tag} className="inline-flex items-center gap-1 rounded-full border border-[var(--border)] bg-[var(--surface)] px-2 py-0.5 text-[11px] text-[var(--ink-secondary)]">
                  #{tag}
                  <button
                    type="button"
                    onClick={() => handleSaveTags(current.id, (current.tags || []).filter((x) => x !== tag))}
                    className="hover:text-rose-500 cursor-pointer"
                  >
                    ×
                  </button>
                </span>
              ))}
              {['ChatGPT Script', 'Fiscal Sponsor', 'Urgent'].filter((pr) => !(current.tags || []).includes(pr)).map((pr) => (
                <button
                  key={pr}
                  type="button"
                  onClick={() => handleSaveTags(current.id, [...(current.tags || []), pr])}
                  className="rounded-full border border-dashed border-[var(--border-strong)] px-2 py-0.5 text-[10.5px] text-[var(--ink-muted)] hover:text-[var(--ink)] cursor-pointer"
                >
                  + {pr}
                </button>
              ))}
              <input
                value={newTagText}
                onChange={(e) => setNewTagText(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' && newTagText.trim()) {
                    handleSaveTags(current.id, [...(current.tags || []), newTagText.trim()])
                    setNewTagText('')
                  }
                }}
                placeholder="+ Custom tag (Enter)"
                className="h-6 bg-transparent border-0 text-[11px] text-[var(--ink)] placeholder:text-[var(--ink-muted)] focus:outline-none w-[130px]"
              />
            </div>

            {/* Actionable Live Banner (Error or Running only — zero clutter when idle!) */}
            {current.error_text ? (
              <div className="flex items-center justify-between gap-3 border-b border-[var(--border)] bg-[var(--brand-soft)] px-6 py-2.5 text-[12.5px] text-[var(--brand)]">
                <div className="min-w-0 truncate">
                  <strong className="font-semibold">Error:</strong> {current.error_text}
                </div>
                <div className="flex items-center gap-1.5 shrink-0">
                  {!current.busy && current.script_text && current.visuals_status === 'error' && (
                    <Button variant="brand" size="xs" onClick={handleRebuildVisuals}>Retry Slides</Button>
                  )}
                  {!current.busy && !(current.angles || []).length && !current.script_text && (
                    <Button variant="brand" size="xs" onClick={handleRetryPitch}>Retry Research</Button>
                  )}
                  <Button variant="ghost" size="icon-xs" onClick={() => handleClearError(false)} aria-label="Dismiss error">
                    <X className="h-3.5 w-3.5" />
                  </Button>
                </div>
              </div>
            ) : (current.busy || current.visuals_status === 'building') ? (
              <div className="flex items-center justify-between gap-3 border-b border-[var(--border)] bg-[var(--surface-subtle)] px-6 py-2 text-[12.5px] text-[var(--ink-secondary)]">
                <div className="flex items-center gap-2 min-w-0">
                  <Loader2 className="h-3.5 w-3.5 animate-spin text-[var(--info)] shrink-0" />
                  <span className="truncate">{current.status_message || 'Antigravity working…'}</span>
                </div>
                <Button variant="ghost" size="xs" onClick={() => handleClearError(true)}>Reset</Button>
              </div>
            ) : null}

            {/* STEP CONTENT */}
            <div className="flex-1 overflow-y-auto">
              {/* Compact 1-line Checklist Progress Strip when inside Steps 1–4 */}
              {step !== 0 && (
                <StageChecklistBar
                  compact
                  project={current}
                  onProjectUpdated={(nextProj) => {
                    setCurrent(nextProj)
                    setProjects((prev) => prev.map((x) => (x.id === nextProj.id ? { ...x, ...nextProj } : x)))
                    if (nextProj.script_text && !scriptDirty) setScriptDraft(nextProj.script_text)
                  }}
                  onJumpStep={(targetStep) => setStep(targetStep)}
                />
              )}

              {/* ═══ STEP 0: CARD HOME — EDITABLE TICKER / TITLE / NOTES + PRE-PROD CHECKLIST + POST-RECORD PIPELINE ═══ */}
              {step === 0 && (() => {
                const activeTiers =
                  Array.isArray(contentTiers) && contentTiers.length
                    ? contentTiers
                    : Array.isArray(dash?.content_tiers) && dash.content_tiers.length
                      ? dash.content_tiers
                      : FALLBACK_TIERS
                const liveTier = matchProjectToTier(
                  { ...current, ticker: cardTickerDraft.trim().toUpperCase() || current.ticker },
                  activeTiers
                )
                const liveTierHex = TIER_COLORS[liveTier?.color] || '#64748B'
                const metaDirty =
                  cardTickerDraft.trim().toUpperCase() !== (current.ticker || '').trim().toUpperCase() ||
                  cardTitleDraft.trim() !== (current.title || '').trim() ||
                  cardNotesDraft.trim() !== (current.pitch_text || '').trim()
                return (
                <div className="max-w-[980px] mx-auto px-5 py-4 space-y-3.5">
                  {/* Always-visible editable Ticker, Title, and Notes / Description bar (syncs to Calendar & Benchmarks) */}
                  <div className="rounded-[10px] border border-[var(--border)] bg-[var(--surface)] px-4 py-3 space-y-2.5">
                    <div className="flex items-end gap-3 flex-wrap">
                      <div className="w-[155px] shrink-0 space-y-1">
                        <div className="flex items-center justify-between gap-1.5">
                          <label className="text-[10px] font-semibold uppercase tracking-[0.06em] text-[var(--ink-muted)]">
                            Ticker
                          </label>
                          {liveTier && (
                            <span
                              title={`Counts toward ${liveTier.name} weekly/monthly benchmark`}
                              className="inline-flex items-center gap-1 text-[9.5px] font-medium text-[var(--ink-secondary)] truncate max-w-[104px]"
                            >
                              <span
                                className="h-1.5 w-1.5 rounded-full shrink-0"
                                style={{ backgroundColor: liveTierHex }}
                              />
                              <span className="truncate">{liveTier.name.split('·')[0].trim()}</span>
                            </span>
                          )}
                        </div>
                        <Input
                          value={cardTickerDraft}
                          onChange={(e) => setCardTickerDraft(e.target.value.toUpperCase())}
                          onKeyDown={(e) => { if (e.key === 'Enter') handleSaveCardOverview() }}
                          onBlur={() => { if (metaDirty) handleSaveCardOverview() }}
                          placeholder="e.g. NBIS"
                          className="h-8 text-[12.5px] font-mono-ui font-semibold uppercase tracking-wide bg-[var(--surface-subtle)]"
                        />
                      </div>

                      <div className="flex-1 min-w-[240px] space-y-1">
                        <div className="flex items-center justify-between gap-2">
                          <label className="text-[10px] font-semibold uppercase tracking-[0.06em] text-[var(--ink-muted)]">
                            Title
                          </label>
                          <span className="text-[10px] text-[var(--ink-muted)]">
                            {savingMeta ? 'Saving…' : metaDirty ? 'Unsaved changes' : 'Synced to calendar & benchmarks'}
                          </span>
                        </div>
                        <div className="flex items-center gap-2">
                          <Input
                            value={cardTitleDraft}
                            onChange={(e) => setCardTitleDraft(e.target.value)}
                            onKeyDown={(e) => { if (e.key === 'Enter') handleSaveCardOverview() }}
                            onBlur={() => { if (metaDirty) handleSaveCardOverview() }}
                            placeholder="Working title or video topic…"
                            className="h-8 flex-1 text-[13px] font-semibold bg-[var(--surface-subtle)]"
                          />
                          {metaDirty && (
                            <Button variant="primary" size="xs" disabled={savingMeta} onClick={handleSaveCardOverview}>
                              {savingMeta ? 'Saving…' : 'Save'}
                            </Button>
                          )}
                        </div>
                      </div>
                    </div>

                    <div className="space-y-1">
                      <label className="text-[10px] font-semibold uppercase tracking-[0.06em] text-[var(--ink-muted)]">
                        Notes / Description
                      </label>
                      <Textarea
                        rows={2}
                        value={cardNotesDraft}
                        onChange={(e) => setCardNotesDraft(e.target.value)}
                        onKeyDown={(e) => {
                          if ((e.metaKey || e.ctrlKey) && e.key === 'Enter') handleSaveCardOverview()
                        }}
                        onBlur={() => { if (metaDirty) handleSaveCardOverview() }}
                        placeholder="Add video notes, angle summary, talking points, or description (shows on Calendar cards)…"
                        className="text-[12.5px] bg-[var(--surface-subtle)] resize-y min-h-[54px]"
                      />
                    </div>
                  </div>

                  {/* Pre-Production Checklist (Idea -> Ready to Record) + Post-Record Studio Pipeline */}
                  <StageChecklistBar
                    project={current}
                    onProjectUpdated={(nextProj) => {
                      setCurrent(nextProj)
                      setProjects((prev) => prev.map((x) => (x.id === nextProj.id ? { ...x, ...nextProj } : x)))
                      if (nextProj.script_text && !scriptDirty) setScriptDraft(nextProj.script_text)
                    }}
                    onJumpStep={(targetStep) => setStep(targetStep)}
                    onMarkScheduled={() => handleChangeStage(current.id, 'scheduled')}
                    onMarkPublished={() => handleChangeStage(current.id, 'published')}
                    onOpenScriptPdf={() => handleOpenPdf(false)}
                    openingPdf={openingPdfId === current.id}
                    onOpenRoughcutStudio={(proj) => onOpenRoughcutStudio?.(proj || current)}
                    onOpenRoughcutJob={onOpenRoughcutJob}
                    onStartRoughcut={(vidPath, syncMs) => handleAttachVideo(vidPath, syncMs)}
                    startingRoughcut={startingRoughcut}
                    onOpenTitleLab={onOpenTitleLab}
                  />
                </div>
                )
              })()}

              {/* ═══ STEP 1: ANGLES & PACKAGING NORTH STAR ═══ */}
              {step === 1 && (
                <div className="max-w-[1040px] mx-auto px-6 py-6 space-y-6">
                  {current.pitch_text && (
                    <div className="pb-4 border-b border-[var(--border)]">
                      <div className="text-[11px] font-semibold uppercase tracking-[0.07em] text-[var(--ink-muted)] mb-1">Input Brief</div>
                      <p className="text-[13px] text-[var(--ink-secondary)] leading-relaxed line-clamp-3">{current.pitch_text}</p>
                    </div>
                  )}

                  {((current.continuity?.fact_ledger || []).length > 0 || (current.continuity?.continuity_summary || []).length > 0) && (
                    <details className="rounded-[10px] border border-[var(--border)] bg-[var(--surface)] px-4 py-3">
                      <summary className="cursor-pointer text-[12.5px] font-medium text-[var(--ink)] select-none">
                        Research Fact Ledger &amp; Channel Continuity
                        {current.continuity?.growth_tier && (
                          <span className="ml-2 font-mono-ui text-[11px] text-[var(--ink-muted)]">· {current.continuity.growth_tier}</span>
                        )}
                      </summary>
                      <div className="mt-3 pt-3 border-t border-[var(--border)] grid grid-cols-1 md:grid-cols-2 gap-4 text-[12.5px]">
                        <div>
                          <div className="text-[11px] font-semibold uppercase tracking-[0.06em] text-[var(--ink-muted)] mb-1.5">Verified Facts</div>
                          <ul className="space-y-1.5 text-[var(--ink-secondary)]">
                            {(current.continuity?.fact_ledger || []).map((f, i) => (
                              <li key={i}><strong className="text-[var(--ink)] font-medium">{f.label}:</strong> {f.detail}</li>
                            ))}
                          </ul>
                        </div>
                        <div className="space-y-3">
                          {(current.continuity?.continuity_summary || []).length > 0 && (
                            <div>
                              <div className="text-[11px] font-semibold uppercase tracking-[0.06em] text-[var(--ink-muted)] mb-1.5">Prior Channel Continuity</div>
                              <ul className="space-y-1 list-disc pl-4 text-[var(--ink-secondary)]">
                                {current.continuity.continuity_summary.map((c, i) => <li key={i}>{c}</li>)}
                              </ul>
                            </div>
                          )}
                          {current.continuity?.counterargument && (
                            <div>
                              <div className="text-[11px] font-semibold uppercase tracking-[0.06em] text-[var(--warn)] mb-1">Strongest Counterargument</div>
                              <p className="text-[var(--ink-secondary)]">{current.continuity.counterargument}</p>
                            </div>
                          )}
                        </div>
                      </div>
                    </details>
                  )}

                  {(current.angles || []).length > 0 ? (
                    <>
                      <div>
                        <div className="flex items-center justify-between mb-3">
                          <h2 className="text-[13.5px] font-semibold text-[var(--ink)]">Choose Angle</h2>
                          {current.continuity?.recommendation && (
                            <span className="text-[12px] text-[var(--ink-secondary)] truncate max-w-[65%]">
                              {current.continuity.recommendation}
                            </span>
                          )}
                        </div>
                        <div className="grid grid-cols-1 lg:grid-cols-3 gap-3.5">
                          {current.angles.map((a, idx) => {
                            const selected = selAngle === idx
                            const rec = idx === (current.continuity?.recommended_idx ?? 0)
                            return (
                              <button
                                key={a.id || idx}
                                type="button"
                                onClick={() => handleSelectAngleCard(idx)}
                                className={cn(
                                  'text-left rounded-[12px] p-4 border flex flex-col gap-2 cursor-pointer transition-[border-color,background-color] duration-150',
                                  selected
                                    ? 'bg-[var(--surface)] border-[var(--ink)] shadow-xs'
                                    : 'bg-[var(--surface)] border-[var(--border)] hover:border-[var(--border-strong)]'
                                )}
                              >
                                <div className="flex items-center justify-between gap-2 w-full">
                                  <span className="font-mono-ui text-[11px] font-semibold text-[var(--ink-secondary)]">
                                    Option {a.id || idx + 1} · {a.label}
                                  </span>
                                  {rec && <Tag tone="ok">Recommended</Tag>}
                                </div>
                                <div className="text-[14px] font-semibold text-[var(--ink)] leading-snug">{a.title}</div>
                                <div className="font-mono-ui text-[11px] text-[var(--ink-muted)]">THUMB: {a.thumbnail_hook}</div>
                                <p className="text-[12px] text-[var(--ink-secondary)] italic leading-relaxed">&ldquo;{a.hook_30s}&rdquo;</p>
                                <ol className="list-decimal pl-4 space-y-0.5 text-[11.5px] text-[var(--ink-secondary)] mt-1">
                                  {(a.outline || []).map((o, oi) => <li key={oi}>{o}</li>)}
                                </ol>
                                <div className="mt-auto pt-2 border-t border-[var(--border)] text-[11.5px] text-[var(--ok)]">
                                  {a.payoff}
                                </div>
                              </button>
                            )
                          })}
                        </div>
                      </div>

                      {/* Packaging North Star */}
                      <div className="rounded-[12px] border border-[var(--border)] bg-[var(--surface)] p-5 space-y-3.5">
                        <div className="flex items-center justify-between">
                          <span className="text-[12px] font-semibold text-[var(--ink)]">Packaging North Star</span>
                          <span className="text-[11.5px] text-[var(--ink-muted)]">Shapes the opening hook &amp; narrative</span>
                        </div>
                        <div className="grid grid-cols-1 md:grid-cols-[1.6fr_0.8fr] gap-3">
                          <div>
                            <label className="block text-[11px] text-[var(--ink-secondary)] mb-1">Working Title</label>
                            <Input value={lockTitle} onChange={(e) => setLockTitle(e.target.value)} />
                          </div>
                          <div>
                            <label className="block text-[11px] text-[var(--ink-secondary)] mb-1">Thumbnail Hook (2–4 words)</label>
                            <Input value={lockThumb} onChange={(e) => setLockThumb(e.target.value)} className="font-mono-ui" />
                          </div>
                        </div>
                        <div>
                          <label className="block text-[11px] text-[var(--ink-secondary)] mb-1">Opening 30-Second Spoken Hook</label>
                          <Textarea rows={2} value={lockHook} onChange={(e) => setLockHook(e.target.value)} />
                        </div>
                        <div className="flex items-center gap-3 pt-1 flex-wrap">
                          <Input
                            value={tweakNote}
                            onChange={(e) => setTweakNote(e.target.value)}
                            placeholder="Optional steer (e.g. 'keep under 15 min, emphasize free cash flow')…"
                            className="flex-1 min-w-[240px]"
                          />
                          <Button variant="primary" size="md" onClick={handleApproveAngle} disabled={current.busy}>
                            Lock Hook &amp; Build Script, PDF &amp; Slides
                            <ArrowRight className="h-3.5 w-3.5" />
                          </Button>
                        </div>
                      </div>
                    </>
                  ) : !current.busy ? (
                    <div className="rounded-[12px] border border-[var(--border)] bg-[var(--surface)] p-6 text-center space-y-3">
                      <h3 className="text-[14px] font-semibold text-[var(--ink)]">No AI angles generated yet for {current.ticker || 'this card'}</h3>
                      <p className="text-[12.5px] text-[var(--ink-secondary)] max-w-lg mx-auto">
                        You can skip AI angles and upload/link your ChatGPT script or Phase 3 folder from the Checklist — or run ClipCutter AI research &amp; 3 packaging-first angles right now.
                      </p>
                      <div className="flex items-center justify-center gap-2 pt-1 flex-wrap">
                        <Button variant="secondary" size="sm" onClick={() => setStep(0)}>
                          <ArrowLeft className="h-3.5 w-3.5" /> Back to Checklist (Upload / Link)
                        </Button>
                        <Button variant="primary" size="sm" onClick={handleRetryPitch}>
                          <Sparkles className="h-3.5 w-3.5" /> Generate 3 Angles with ClipCutter AI
                        </Button>
                      </div>
                    </div>
                  ) : null}
                </div>
              )}

              {/* ═══ STEP 2: DOCUMENT-FIRST SCRIPT & SLIDES STUDIO (OPTION C LAYOUT!) ═══ */}
              {step === 2 && (
                <div className="grid h-full grid-cols-1 lg:grid-cols-[1fr_268px] overflow-hidden">
                  {/* Left: Clean Script Prose Workspace */}
                  <div className="flex flex-col overflow-hidden bg-[var(--surface)]">
                    <div className="flex items-center justify-between gap-2 px-5 py-2.5 border-b border-[var(--border)]">
                      <div className="flex items-center gap-2.5 font-mono-ui text-[11.5px] text-[var(--ink-secondary)] whitespace-nowrap min-w-0">
                        <span><strong className="text-[var(--ink)]">{current.script_stats?.word_count || 0}</strong>w</span>
                        <span>{current.script_stats?.est_range_min || '—'}</span>
                        {scriptDirty && <Tag tone="warn">Unsaved</Tag>}
                      </div>
                      <div className="flex items-center gap-1.5 shrink-0">
                        <Button variant="ghost" size="xs" onClick={handleImportScriptFile}>
                          <Upload className="h-3 w-3" />
                          Import
                        </Button>
                        <Button variant="ghost" size="xs" onClick={() => handleOpenPdf(true)}>
                          {current.pdf_dark ? 'Dark PDF' : 'Light PDF'}
                        </Button>
                        <Button variant="secondary" size="xs" onClick={() => handleSaveScript(false)}>
                          Save
                        </Button>
                        <Button variant="primary" size="xs" onClick={() => handleOpenPdf(false)}>
                          <FileText className="h-3 w-3" />
                          Open PDF
                        </Button>
                      </div>
                    </div>

                    <textarea
                      value={scriptDraft}
                      onChange={(e) => { setScriptDraft(e.target.value); setScriptDirty(true) }}
                      placeholder="Your voice-calibrated recording script appears here. You can also paste or drop a .txt / .md / .pdf script directly…"
                      className="flex-1 w-full resize-none bg-transparent px-8 py-6 text-[14.5px] leading-[1.72] text-[var(--ink)] placeholder:text-[var(--ink-muted)] focus:outline-none"
                    />
                  </div>

                  {/* Right Tool Rail: Voice Passes + Slides */}
                  <aside className="flex flex-col overflow-y-auto border-l border-[var(--border)] bg-[var(--bg)] p-4 space-y-5">
                    <div>
                      <div className="text-[11px] font-semibold uppercase tracking-[0.07em] text-[var(--ink-muted)] mb-2">
                        Quick Voice Passes
                      </div>
                      <div className="space-y-1.5">
                        {[
                          ['shorter', 'Shorter (-20% pacing)'],
                          ['less_ai', 'More Conversational (Less AI)'],
                          ['cut_fluff', 'Cut Fluff & Throat-Clearing'],
                          ['bullet_riff', 'Bullet-Riff Hybrid'],
                          ['deeper', 'Expand Deep Dive (18–22m)'],
                        ].map(([m, lbl]) => (
                          <button
                            key={m}
                            type="button"
                            disabled={current.busy}
                            onClick={() => handleRewrite(m)}
                            className="w-full text-left rounded-[7px] border border-[var(--border)] bg-[var(--surface)] px-3 py-2 text-[12px] text-[var(--ink)] hover:border-[var(--border-strong)] hover:bg-[var(--surface-hover)] disabled:opacity-45 cursor-pointer transition-colors"
                          >
                            {lbl}
                          </button>
                        ))}
                      </div>
                      <div className="mt-2.5 flex gap-1.5">
                        <Input
                          value={customRewrite}
                          onChange={(e) => setCustomRewrite(e.target.value)}
                          placeholder="Custom tweak…"
                          className="h-8 text-[12px]"
                          onKeyDown={(e) => e.key === 'Enter' && customRewrite.trim() && handleRewrite('custom', customRewrite.trim())}
                        />
                        <Button
                          variant="secondary"
                          size="xs"
                          disabled={current.busy || !customRewrite.trim()}
                          onClick={() => handleRewrite('custom', customRewrite.trim())}
                        >
                          Apply
                        </Button>
                      </div>
                    </div>

                    <div className="pt-4 border-t border-[var(--border)]">
                      <div className="flex items-center justify-between mb-2">
                        <span className="text-[11px] font-semibold uppercase tracking-[0.07em] text-[var(--ink-muted)]">
                          Phase 3 Slides
                        </span>
                        <span className="inline-flex items-center gap-1.5 font-mono-ui text-[11px] text-[var(--ink-secondary)]">
                          <StatusDot
                            tone={
                              current.visuals_status === 'ready'
                                ? 'ok'
                                : current.visuals_status === 'building'
                                ? 'info'
                                : current.visuals_status === 'error'
                                ? 'danger'
                                : 'muted'
                            }
                            pulse={current.visuals_status === 'building'}
                          />
                          {current.visuals_status === 'ready'
                            ? `${current.visuals_summary?.rendered_count || 0} ready`
                            : current.visuals_status === 'building'
                            ? 'Building'
                            : current.visuals_status === 'error'
                            ? 'Failed'
                            : 'Pending'}
                        </span>
                      </div>

                      {current.visuals_summary?.contact_sheet_path && (
                        <img
                          src={`/api/producer/projects/${current.id}/contact-sheet?v=${encodeURIComponent(current.updated_at || '1')}`}
                          alt="Slides Contact Sheet"
                          onClick={() => handleOpenFolder(`${current.folder_path}/04_Visual_Assets/PNGs`)}
                          className="w-full rounded-[8px] border border-[var(--border)] cursor-pointer hover:opacity-90 transition-opacity mb-2.5"
                          title="Click to open rendered PNGs in Finder"
                        />
                      )}

                      {(current.visuals_summary?.external_slots || []).length > 0 && (
                        <div className="mb-3 rounded-[8px] border border-[var(--border)] bg-[var(--surface)] p-2.5 text-[11.5px]">
                          <div className="font-medium text-[var(--ink)] mb-1">
                            {current.visuals_summary.external_slots.length} External Capture Slot(s)
                          </div>
                          <ul className="space-y-1 text-[var(--ink-secondary)]">
                            {current.visuals_summary.external_slots.map((s, i) => (
                              <li key={i} className="truncate" title={`${s.file} — ${s.note}`}>
                                <span className="font-mono-ui text-[10.5px] text-[var(--ink)]">{s.file}</span> · {s.note}
                              </li>
                            ))}
                          </ul>
                        </div>
                      )}

                      <div className="flex flex-col gap-1.5">
                        <Button
                          variant={current.visuals_status === 'ready' ? 'secondary' : 'primary'}
                          size="sm"
                          className="w-full"
                          disabled={current.busy || !scriptDraft.trim()}
                          onClick={handleRebuildVisuals}
                        >
                          <RefreshCw className="h-3.5 w-3.5" />
                          {current.visuals_status === 'ready' ? 'Regenerate Slides' : 'Generate Slides from Script'}
                        </Button>
                        <Button
                          variant={current.visuals_status === 'ready' ? 'primary' : 'secondary'}
                          size="sm"
                          className="w-full"
                          onClick={() => setStep(3)}
                        >
                          Next: Record &amp; Rough Cut
                          <ArrowRight className="h-3.5 w-3.5" />
                        </Button>
                      </div>
                    </div>
                  </aside>
                </div>
              )}

              {/* ═══ STEP 3: ZERO-UPLOAD ROUGH CUT + VOICE CALIBRATION ═══ */}
              {step === 3 && (
                <div className="max-w-[920px] mx-auto px-6 py-6 space-y-6">
                  <div className="rounded-[12px] border border-[var(--border)] bg-[var(--surface)] p-5 space-y-4">
                    <div>
                      <h2 className="text-[14.5px] font-semibold text-[var(--ink)]">Zero-Upload Rough Cut Handoff</h2>
                      <p className="text-[12.5px] text-[var(--ink-secondary)] mt-0.5">
                        Your script, Visual_Map.json, and all rendered slides attach automatically when you drop your recorded video.
                      </p>
                    </div>

                    <div className="flex items-center gap-4 text-[12px] text-[var(--ink-secondary)] flex-wrap pb-3 border-b border-[var(--border)]">
                      <span className="inline-flex items-center gap-1.5"><StatusDot tone={current.script_path ? 'ok' : 'muted'} /> Script</span>
                      <span className="inline-flex items-center gap-1.5"><StatusDot tone={current.pdf_path ? 'ok' : 'muted'} /> Screen-2 PDF</span>
                      <span className="inline-flex items-center gap-1.5"><StatusDot tone={current.visual_map_path ? 'ok' : 'muted'} /> Visual_Map.json</span>
                      <span className="inline-flex items-center gap-1.5">
                        <StatusDot tone={current.visuals_summary?.rendered_count ? 'ok' : 'muted'} />
                        {current.visuals_summary?.rendered_count || 0} Branded Slides
                      </span>
                    </div>

                    {current.roughcut_job && (
                      <div className="flex items-center justify-between gap-3 rounded-[9px] border border-[var(--border-strong)] bg-[var(--surface-subtle)] px-4 py-3 flex-wrap">
                        <div>
                          <div className="text-[13px] font-medium text-[var(--ink)]">
                            Linked Cut: {current.roughcut_job.video_filename || current.roughcut_job.id}
                          </div>
                          <div className="text-[12px] text-[var(--ink-secondary)]">
                            {current.roughcut_job.status} · {current.roughcut_job.status_message || ''}
                          </div>
                        </div>
                        <div className="flex items-center gap-2">
                          <Button variant="primary" size="sm" onClick={() => onOpenRoughcutJob?.(current.roughcut_job.id)}>
                            <Scissors className="h-3.5 w-3.5" />
                            Open Rough Cut Studio
                          </Button>
                          <Button variant="secondary" size="sm" onClick={() => setStep(4)}>
                            Packaging Studio
                            <ArrowRight className="h-3.5 w-3.5" />
                          </Button>
                        </div>
                      </div>
                    )}

                    <div className="rounded-[10px] border border-dashed border-[var(--border-strong)] bg-[var(--surface-subtle)] p-5 text-center space-y-3">
                      <div className="text-[13.5px] font-medium text-[var(--ink)]">Drop Recorded Video (.mp4 / .mov / .mkv)</div>
                      <div className="flex items-center gap-2 max-w-[560px] mx-auto">
                        <Input
                          value={videoPath}
                          onChange={(e) => setVideoPath(e.target.value)}
                          placeholder="/path/to/recorded_video.mp4"
                          className="font-mono-ui text-[12px]"
                        />
                        <Button variant="secondary" size="sm" onClick={handlePickVideo}>Browse…</Button>
                      </div>
                      <div className="flex items-center justify-center gap-3 flex-wrap">
                        <Select
                          value={audioSyncMs}
                          onChange={(e) => setAudioSyncMs(e.target.value)}
                          className="font-mono-ui text-[11.5px]"
                        >
                          <option value="300">Audio Sync: +300ms (StreamYard)</option>
                          <option value="333">Audio Sync: +333ms (+10f)</option>
                          <option value="267">Audio Sync: +267ms (+8f)</option>
                          <option value="0">Audio Sync: 0ms (No shift)</option>
                        </Select>
                        <Button variant="primary" size="sm" disabled={startingRoughcut} onClick={() => handleAttachVideo()}>
                          {startingRoughcut ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : null}
                          {startingRoughcut ? 'Starting Rough Cut…' : 'Analyze & Build Rough Cut'}
                          <ArrowRight className="h-3.5 w-3.5" />
                        </Button>
                      </div>
                    </div>
                  </div>

                  {/* Self-Learning Voice & Pacing Calibration */}
                  {current.roughcut_job && (
                    <div className="rounded-[12px] border border-[var(--border)] bg-[var(--surface)] p-5 space-y-4">
                      <div className="flex items-center justify-between gap-3 flex-wrap">
                        <div>
                          <h3 className="text-[14px] font-semibold text-[var(--ink)]">Voice &amp; Pacing Calibration</h3>
                          <p className="text-[12px] text-[var(--ink-secondary)] mt-0.5">
                            Compares your spoken Rough Cut transcript against the script to measure real WPM and refine Tevis_Voice_Style.md.
                          </p>
                        </div>
                        <Button variant="secondary" size="xs" disabled={current.busy} onClick={handleVoiceCalibrate}>
                          <Mic className="h-3.5 w-3.5" />
                          {current.voice_calibration?.metrics ? 'Re-Analyze Recording' : 'Calibrate Voice & Pacing'}
                        </Button>
                      </div>

                      {current.voice_calibration?.metrics && (() => {
                        const cal = current.voice_calibration
                        const m = cal.metrics
                        return (
                          <div className="space-y-4">
                            <div className="grid grid-cols-2 sm:grid-cols-4 border border-[var(--border)] rounded-[9px] divide-x divide-[var(--border)] bg-[var(--surface-subtle)]">
                              <div className="p-3">
                                <div className="text-[10.5px] uppercase tracking-[0.06em] text-[var(--ink-muted)]">Runtime</div>
                                <div className={cn('font-mono-ui text-[16px] font-semibold mt-0.5', m.under_20m ? 'text-[var(--ok)]' : 'text-[var(--warn)]')}>
                                  {m.actual_runtime_min}m
                                </div>
                              </div>
                              <div className="p-3">
                                <div className="text-[10.5px] uppercase tracking-[0.06em] text-[var(--ink-muted)]">Pace</div>
                                <div className="font-mono-ui text-[16px] font-semibold text-[var(--ink)] mt-0.5">{m.actual_wpm} WPM</div>
                              </div>
                              <div className="p-3">
                                <div className="text-[10.5px] uppercase tracking-[0.06em] text-[var(--ink-muted)]">Adherence</div>
                                <div className="font-mono-ui text-[16px] font-semibold text-[var(--ink)] mt-0.5">{m.adherence_pct}%</div>
                              </div>
                              <div className="p-3">
                                <div className="text-[10.5px] uppercase tracking-[0.06em] text-[var(--ink-muted)]">Length Delta</div>
                                <div className="font-mono-ui text-[16px] font-semibold text-[var(--ink)] mt-0.5">
                                  {m.word_delta_pct >= 0 ? '+' : ''}{m.word_delta_pct}%
                                </div>
                              </div>
                            </div>

                            {cal.summary && <p className="text-[12.5px] text-[var(--ink)] leading-relaxed">{cal.summary}</p>}

                            {(cal.proposed_rules || []).length > 0 && (
                              <div className="space-y-2 pt-2 border-t border-[var(--border)]">
                                <div className="text-[11px] font-semibold uppercase tracking-[0.06em] text-[var(--ink-muted)]">
                                  Proposed Updates to Tevis_Voice_Style.md
                                </div>
                                {cal.proposed_rules.map((r, i) => (
                                  <label key={i} className="flex items-start gap-2.5 text-[12.5px] text-[var(--ink)] cursor-pointer py-1">
                                    <input
                                      type="checkbox"
                                      checked={!!checkedRules[i]}
                                      onChange={(e) => setCheckedRules({ ...checkedRules, [i]: e.target.checked })}
                                      className="mt-0.5 h-3.5 w-3.5 accent-[var(--ink)]"
                                    />
                                    <span>{r}</span>
                                  </label>
                                ))}
                                <div className="flex items-center justify-end gap-2 pt-1">
                                  {cal.applied && <Tag tone="ok">Saved to Voice Guide</Tag>}
                                  <Button variant="primary" size="xs" onClick={handleApplyVoiceRules}>
                                    Save Selected to Voice Guide
                                  </Button>
                                </div>
                              </div>
                            )}
                          </div>
                        )
                      })()}
                    </div>
                  )}
                </div>
              )}

              {/* ═══ STEP 4: UNIFIED PACKAGING STUDIO — 3 CLEAN SUB-TABS (1. TITLE · 2. DESCRIPTION · 3. THUMBNAIL) ═══ */}
              {step === 4 && (
                <div className="max-w-[1040px] mx-auto px-5 py-5 space-y-4">
                  {/* Compact Packaging Stage Header */}
                  <div className="flex items-center justify-between gap-3 rounded-[12px] border border-rose-500/35 bg-rose-500/[0.05] px-4 py-3 flex-wrap">
                    <div className="min-w-0">
                      <div className="flex items-center gap-2 flex-wrap">
                        <span className="h-2 w-2 rounded-full bg-rose-500 shrink-0" />
                        <h2 className="text-[14px] font-semibold text-[var(--ink)]">4. Packaging Studio</h2>
                        <span className="font-mono-ui text-[10.5px] px-1.5 py-0.5 rounded bg-[var(--surface)] border border-[var(--border)] text-[var(--ink-secondary)]">
                          {current.ticker || 'VIDEO'}
                        </span>
                      </div>
                      {activeTitle ? (
                        <div className="mt-1 flex items-center gap-2 text-[12px] text-[var(--ink-secondary)] flex-wrap">
                          <span className="text-[10.5px] uppercase tracking-[0.06em] text-[var(--ink-muted)]">Active Title:</span>
                          <span className="font-medium text-[var(--ink)]">{activeTitle}</span>
                          {activeHook && (
                            <span className="font-mono-ui text-[10.5px] px-1.5 py-0.5 rounded bg-[var(--surface)] border border-[var(--border)] text-amber-400">
                              {activeHook}
                            </span>
                          )}
                        </div>
                      ) : (
                        <div className="mt-0.5 text-[11.5px] text-[var(--ink-muted)]">
                          Clean slate for this video — finish Title, Description, then Thumbnail.
                        </div>
                      )}
                    </div>
                    <div className="flex items-center gap-2 shrink-0">
                      <Button variant="secondary" size="xs" onClick={() => handleSavePackaging('')}>
                        <Copy className="h-3 w-3" /> Save &amp; Copy Desc
                      </Button>
                      <Button variant="primary" size="xs" onClick={() => handleSavePackaging('scheduled')}>
                        <CalendarCheck className="h-3 w-3" /> Continue → Scheduled
                      </Button>
                    </div>
                  </div>

                  {/* 3 Focused Packaging Sub-Tabs: Title · Description · Thumbnail */}
                  <div className="grid grid-cols-3 gap-2 rounded-[11px] border border-[var(--border)] bg-[var(--surface-subtle)] p-1.5">
                    {[
                      {
                        id: 'title',
                        num: '01',
                        label: 'Title',
                        done: Boolean((current.packaging?.titles || []).length && activeTitle),
                        hint: activeTitle ? 'Title locked' : 'Generate & pick winner',
                      },
                      {
                        id: 'description',
                        num: '02',
                        label: 'Description',
                        done: Boolean(descIntro.trim()),
                        hint: descIntro.trim() ? 'Intro ready' : 'Intro, sponsors & tags',
                      },
                      {
                        id: 'thumbnail',
                        num: '03',
                        label: 'Thumbnail',
                        done: Boolean(current.thumbnail_path),
                        hint: current.thumbnail_path ? 'Draft attached' : 'Generate & 168px audit',
                      },
                    ].map((t) => {
                      const active = pkgTab === t.id
                      return (
                        <button
                          key={t.id}
                          type="button"
                          onClick={() => setPkgTab(t.id)}
                          className={cn(
                            'flex items-center justify-between gap-2 rounded-[8px] px-3.5 py-2.5 text-left transition-all cursor-pointer border',
                            active
                              ? 'bg-[var(--surface)] border-rose-500/45 shadow-2xs'
                              : 'border-transparent hover:bg-[var(--surface-hover)]'
                          )}
                        >
                          <div className="flex items-center gap-2.5 min-w-0">
                            <span
                              className={cn(
                                'font-mono-ui text-[10.5px] font-bold px-1.5 py-0.5 rounded shrink-0',
                                active
                                  ? 'bg-rose-500/20 text-rose-400'
                                  : t.done
                                    ? 'bg-emerald-500/15 text-emerald-400'
                                    : 'bg-[var(--surface)] text-[var(--ink-muted)]'
                              )}
                            >
                              {t.num}
                            </span>
                            <div className="min-w-0">
                              <div className={cn('text-[13px] font-semibold truncate', active ? 'text-[var(--ink)]' : 'text-[var(--ink-secondary)]')}>
                                {t.label}
                              </div>
                              <div className="text-[10.5px] text-[var(--ink-muted)] truncate">{t.hint}</div>
                            </div>
                          </div>
                          {t.done && (
                            <span className="h-5 w-5 rounded-full bg-emerald-500/15 border border-emerald-500/40 text-emerald-400 inline-flex items-center justify-center shrink-0">
                              <Check className="h-3 w-3" />
                            </span>
                          )}
                        </button>
                      )
                    })}
                  </div>

                  {/* TAB 1: TITLE */}
                  {pkgTab === 'title' && (
                    <div className="rounded-[12px] border border-[var(--border)] bg-[var(--surface)] p-5 space-y-3">
                      <div className="flex items-center justify-between gap-2 pb-2 border-b border-[var(--border)] flex-wrap">
                        <div className="flex items-center gap-2">
                          <span className="font-mono-ui text-[11px] font-bold px-1.5 py-0.5 rounded bg-rose-500/15 text-rose-400">01</span>
                          <h3 className="text-[14px] font-semibold text-[var(--ink)]">Title Lab · Multi-LLM Title Race</h3>
                        </div>
                        <span className="text-[11.5px] text-[var(--ink-muted)]">Scoped strictly to this video card</span>
                      </div>
                      <TitleLabView
                        key={current.id}
                        embedded
                        project={current}
                        onApplyToProject={(nextProj) => {
                          setCurrent(nextProj)
                          setSelTitleIdx(nextProj.packaging?.selected_title_idx ?? 0)
                          setProjects((prev) => prev.map((x) => (x.id === nextProj.id ? { ...x, ...nextProj } : x)))
                        }}
                      />
                      <div className="flex items-center justify-between gap-2 pt-3 border-t border-[var(--border)] flex-wrap">
                        <span className="text-[11.5px] text-[var(--ink-muted)]">
                          Locking your title starts the 3-LLM Thumbnail Race in the background while you review Description.
                        </span>
                        <div className="flex items-center gap-2">
                          <Button variant="ghost" size="sm" onClick={() => setPkgTab('description')}>
                            Skip to Description
                          </Button>
                          <Button
                            variant="primary"
                            size="sm"
                            disabled={thumbRaceStarting}
                            onClick={() => handleLockTitleAndStartThumbnails(activeTitle || current.title)}
                          >
                            {thumbRaceStarting ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Sparkles className="h-3.5 w-3.5" />}
                            Lock Title &amp; Start Thumbnails
                            <ArrowRight className="h-3.5 w-3.5" />
                          </Button>
                        </div>
                      </div>
                    </div>
                  )}

                  {/* TAB 2: DESCRIPTION */}
                  {pkgTab === 'description' && (
                    <div className="rounded-[12px] border border-[var(--border)] bg-[var(--surface)] p-5 space-y-4">
                      <div className="flex items-center justify-between gap-3 flex-wrap pb-2 border-b border-[var(--border)]">
                        <div>
                          <div className="flex items-center gap-2">
                            <span className="font-mono-ui text-[11px] font-bold px-1.5 py-0.5 rounded bg-rose-500/15 text-rose-400">02</span>
                            <h3 className="text-[14px] font-semibold text-[var(--ink)]">YouTube Description Builder</h3>
                          </div>
                          <p className="text-[12px] text-[var(--ink-secondary)] mt-0.5">
                            2-paragraph intro + sponsor links (Kalshi &amp; Fiscal.ai) + live clipboard preview. Saving keeps your card in <strong>Packaging</strong>.
                          </p>
                        </div>
                        <Button variant="secondary" size="xs" disabled={current.busy} onClick={handleGeneratePublishKit}>
                          <Sparkles className="h-3.5 w-3.5" />
                          {descIntro.trim() ? 'Regenerate Description' : 'Generate Description'}
                        </Button>
                      </div>

                      {/* Sponsor Toggles */}
                      <div className="flex items-center gap-5 flex-wrap">
                        <ToggleSwitch
                          id="sp-fiscal"
                          checked={sponsors.fiscal}
                          onCheckedChange={(v) => setSponsors({ ...sponsors, fiscal: v })}
                          label="Fiscal AI (15% Off)"
                        />
                        <ToggleSwitch
                          id="sp-kalshi"
                          checked={sponsors.kalshi}
                          onCheckedChange={(v) => setSponsors({ ...sponsors, kalshi: v })}
                          label="Kalshi ($50 Bonus)"
                        />
                        <Input
                          value={sponsors.custom || ''}
                          onChange={(e) => setSponsors({ ...sponsors, custom: e.target.value })}
                          placeholder="Optional custom sponsor line…"
                          className="flex-1 min-w-[220px] h-8 text-[12px]"
                        />
                      </div>

                      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
                        <div className="space-y-3">
                          <div>
                            <label className="block text-[11.5px] text-[var(--ink-secondary)] mb-1">2-Paragraph Intro</label>
                            <Textarea
                              rows={7}
                              value={descIntro}
                              onChange={(e) => setDescIntro(e.target.value)}
                              placeholder="Click Generate Description above or write your 2-paragraph YouTube intro here…"
                            />
                          </div>
                          <div>
                            <label className="block text-[11.5px] text-[var(--ink-secondary)] mb-1">Hashtags (2–4)</label>
                            <Input
                              value={hashtags}
                              onChange={(e) => setHashtags(e.target.value)}
                              placeholder="#NVDA #AIStocks #Investing"
                              className="font-mono-ui text-[12px]"
                            />
                          </div>
                        </div>
                        <div>
                          <label className="block text-[11.5px] text-[var(--ink-secondary)] mb-1">Ready-to-Paste YouTube Description</label>
                          <pre className="h-[238px] overflow-auto whitespace-pre-wrap rounded-[8px] border border-[var(--border)] bg-[var(--surface-subtle)] p-3 font-mono-ui text-[11px] leading-relaxed text-[var(--ink-secondary)]">
                            {fullDescPreview}
                          </pre>
                        </div>
                      </div>

                      <div className="flex items-center justify-between gap-2 pt-3 border-t border-[var(--border)] flex-wrap">
                        <Button variant="ghost" size="sm" onClick={() => setPkgTab('title')}>
                          ← Back to Title
                        </Button>
                        <div className="flex items-center gap-2 flex-wrap">
                          {thumbRace && (() => {
                            const provs = Object.values(thumbRace.providers || {})
                            const doneCnt = provs.filter((p) => p?.gen?.status === 'done').length
                            const busy = thumbRace.status === 'running' || provs.some((p) => p?.status === 'running' || p?.gen?.status === 'rendering')
                            return (
                              <span className={cn(
                                'inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-[11px] font-medium border',
                                busy
                                  ? 'border-amber-400/40 bg-amber-500/10 text-amber-300'
                                  : 'border-emerald-500/40 bg-emerald-500/10 text-emerald-300'
                              )}>
                                {busy ? <Loader2 className="h-3 w-3 animate-spin" /> : <Check className="h-3 w-3" />}
                                {busy ? `Thumbnails rendering (${doneCnt}/3)…` : `${doneCnt} Thumbnails ready`}
                              </span>
                            )
                          })()}
                          <Button variant="secondary" size="sm" onClick={() => handleSavePackaging('')}>
                            <Copy className="h-3.5 w-3.5" />
                            Copy Description &amp; Save
                          </Button>
                          <Button variant="primary" size="sm" onClick={() => setPkgTab('thumbnail')}>
                            Next: Thumbnail
                            <ArrowRight className="h-3.5 w-3.5" />
                          </Button>
                        </div>
                      </div>
                    </div>
                  )}

                  {/* TAB 3: THUMBNAIL + FINAL STAGE HANDOFF */}
                  {pkgTab === 'thumbnail' && (
                    <div className="space-y-4">
                      {!(current.packaging?.title_locked || current.checklist?.title?.done || current.packaging?.title_brief?.locked_title) ? (
                        <div className="rounded-[12px] border border-amber-500/40 bg-amber-500/[0.06] p-6 text-center space-y-3">
                          <div className="inline-flex h-10 w-10 items-center justify-center rounded-full bg-amber-500/15 text-amber-400">
                            <Lock className="h-5 w-5" />
                          </div>
                          <div className="space-y-1 max-w-md mx-auto">
                            <h3 className="text-[14.5px] font-semibold text-[var(--ink)]">Lock Your Title First</h3>
                            <p className="text-[12.5px] text-[var(--ink-secondary)]">
                              The locked Title (plus its angle, open loop, and do-not-spoil brief) dictates the Thumbnail. Lock your Title in Step 01 first so Thumbnail Studio designs the exact complementary puzzle piece.
                            </p>
                          </div>
                          <div className="flex items-center justify-center gap-2 pt-1">
                            <Button variant="primary" size="sm" onClick={() => setPkgTab('title')}>
                              Go to 01 Title &amp; Lock Brief
                              <ArrowRight className="h-3.5 w-3.5" />
                            </Button>
                          </div>
                        </div>
                      ) : (
                      <div className="rounded-[12px] border border-[var(--border)] bg-[var(--surface)] p-5 space-y-3">
                        <div className="pb-2 border-b border-[var(--border)] flex items-start justify-between gap-3 flex-wrap">
                          <div>
                            <div className="flex items-center gap-2">
                              <span className="font-mono-ui text-[11px] font-bold px-1.5 py-0.5 rounded bg-rose-500/15 text-rose-400">03</span>
                              <h3 className="text-[14px] font-semibold text-[var(--ink)]">Thumbnail Lab &amp; CTR Review</h3>
                            </div>
                            <p className="text-[12px] text-[var(--ink-secondary)] mt-0.5">
                              Paired live with your locked Title &amp; Creative Brief. Open Full Thumbnail Lab to cycle the 5 components and race Nano Banana 3 vs. OpenAI GPT Image 2.6.
                            </p>
                          </div>
                          {onOpenThumbnailLab && (
                            <Button variant="primary" size="xs" onClick={() => onOpenThumbnailLab(current.id)}>
                              <Sparkles className="h-3.5 w-3.5" />
                              Open Full Thumbnail Lab
                              <ArrowRight className="h-3.5 w-3.5" />
                            </Button>
                          )}
                        </div>
                        {current.packaging?.title_brief?.locked_title && (
                          <div className="rounded-[8px] border border-emerald-500/25 bg-emerald-500/[0.04] px-3 py-2 text-[11.5px] flex items-center justify-between gap-3 flex-wrap">
                            <div className="space-y-0.5">
                              <div className="text-[var(--ink)] font-medium">
                                Locked Brief: <span className="text-emerald-300">&ldquo;{current.packaging.title_brief.locked_title}&rdquo;</span>
                              </div>
                              <div className="text-[10.5px] text-[var(--ink-muted)]">
                                {current.packaging.title_brief.emotional_driver}
                                {current.packaging.title_brief.thumbnail_hook ? ` · Hook seed: ${current.packaging.title_brief.thumbnail_hook}` : ''}
                                {current.packaging.title_brief.hide_ticker_branding ? ' · Mystery Mode (Hide Logo)' : ''}
                              </div>
                            </div>
                            <Button variant="ghost" size="xs" onClick={() => setPkgTab('title')}>
                              Change Title
                            </Button>
                          </div>
                        )}
                        {thumbRace && (
                          <div className="rounded-[10px] border border-amber-400/35 bg-amber-500/[0.04] p-3.5 space-y-2.5">
                            <div className="flex items-center justify-between gap-2 flex-wrap">
                              <div className="flex items-center gap-2">
                                <Sparkles className="h-3.5 w-3.5 text-amber-400" />
                                <span className="text-[12.5px] font-semibold text-[var(--ink)]">
                                  Title-Locked Concept Race (#1 Picks)
                                </span>
                                <span className="text-[11px] text-[var(--ink-muted)] truncate max-w-[320px]">
                                  &ldquo;{thumbRace.title || activeTitle}&rdquo;
                                </span>
                              </div>
                              {onOpenThumbnailLab && (
                                <Button variant="ghost" size="xs" onClick={() => onOpenThumbnailLab(current.id)}>
                                  Refine in Full Thumbnail Lab →
                                </Button>
                              )}
                            </div>
                            <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
                              {['claude', 'gemini', 'openai'].map((cid) => {
                                const ps = thumbRace.providers?.[cid] || {}
                                const gen = ps.gen || null
                                const cname = cid === 'claude' ? 'Claude' : cid === 'gemini' ? 'Gemini' : 'ChatGPT'
                                const topConcept = thumbRace.concepts?.[cid]?.concepts?.[0]
                                return (
                                  <div key={cid} className="rounded-[8px] border border-[var(--border)] bg-[var(--bg)] p-2 space-y-1.5">
                                    <div className="flex items-center justify-between text-[11px]">
                                      <span className="font-semibold text-[var(--ink)]">{cname}</span>
                                      <span className="font-mono-ui text-[10px] text-[var(--ink-muted)]">
                                        {gen?.status === 'done' ? 'Ready ✓' : (ps.status === 'running' || gen?.status === 'rendering') ? 'Rendering…' : (ps.status || 'idle')}
                                      </span>
                                    </div>
                                    <div className="aspect-video rounded-[6px] overflow-hidden border border-[var(--border)] bg-black/50 flex items-center justify-center">
                                      {gen?.status === 'done' && gen?.image_path ? (
                                        <img
                                          src={`/api/thumb-studio/file?path=${encodeURIComponent(gen.image_path)}`}
                                          alt={gen.overlay_text || cname}
                                          className="w-full h-full object-cover"
                                        />
                                      ) : gen?.status === 'error' || ps.status === 'error' ? (
                                        <span className="text-[10.5px] text-rose-400 px-2 text-center">
                                          {gen?.error_text || ps.error || 'Render failed'}
                                        </span>
                                      ) : (
                                        <div className="flex items-center gap-1.5 text-[11px] text-[var(--ink-muted)]">
                                          <Loader2 className="h-3.5 w-3.5 animate-spin" />
                                          {ps.status === 'running' ? 'Designing…' : 'Rendering…'}
                                        </div>
                                      )}
                                    </div>
                                    {topConcept && (
                                      <div className="text-[10.5px] text-[var(--ink-secondary)] truncate">
                                        <strong className="text-[var(--ink)]">{topConcept.overlay_line1} {topConcept.overlay_line2}</strong>
                                      </div>
                                    )}
                                  </div>
                                )
                              })}
                            </div>
                          </div>
                        )}
                        <ThumbnailLab
                          key={current.id}
                          project={current}
                          activeTitle={activeTitle}
                          activeHook={activeHook}
                          onProjectUpdated={(nextProj) => {
                            setCurrent(nextProj)
                            setProjects((prev) => prev.map((x) => (x.id === nextProj.id ? { ...x, ...nextProj } : x)))
                          }}
                        />
                        <div className="flex items-center justify-start pt-2 border-t border-[var(--border)]">
                          <Button variant="ghost" size="sm" onClick={() => setPkgTab('description')}>
                            ← Back to Description
                          </Button>
                        </div>
                      </div>
                      )}

                      {/* Explicit Manual Stage Transition Footer (Packaging -> Scheduled -> Distribute) */}
                      <div className="rounded-[12px] border border-teal-400/35 bg-teal-400/[0.06] p-4 flex items-center justify-between gap-4 flex-wrap">
                        <div className="min-w-0">
                          <div className="text-[13.5px] font-semibold text-[var(--ink)]">YouTube Package Ready?</div>
                          <div className="text-[12px] text-[var(--ink-secondary)] mt-0.5">
                            Schedule your YouTube upload, or continue directly to <strong>5. Distribute</strong> for your Shorts &amp; X Thread.
                          </div>
                        </div>
                        <div className="flex items-center gap-2 min-w-0 flex-wrap">
                          <Button variant="secondary" size="sm" onClick={() => handleSavePackaging('')}>
                            Save Packaging
                          </Button>
                          <Button variant="primary" size="sm" onClick={() => handleSavePackaging('scheduled')}>
                            <CalendarCheck className="h-3.5 w-3.5" />
                            Mark Scheduled
                          </Button>
                          <Button variant="secondary" size="sm" onClick={() => setStep(5)}>
                            Next: 5. Distribute
                            <ArrowRight className="h-3.5 w-3.5" />
                          </Button>
                          {current.stage !== 'published' && (
                            <Button variant="ghost" size="sm" onClick={() => handleSavePackaging('published')}>
                              <Check className="h-3.5 w-3.5" />
                              Mark Published
                            </Button>
                          )}
                        </div>
                      </div>
                    </div>
                  )}
                </div>
              )}

              {/* ═══ STEP 5: DISTRIBUTE — 2 FOCUSED SUB-TABS (01 SHORTS · 02 X THREAD) ═══ */}
              {step === 5 && (
                <div className="max-w-[1040px] mx-auto px-5 py-5 space-y-4">
                  {/* Compact Distribute Stage Header */}
                  <div className="flex items-center justify-between gap-3 rounded-[12px] border border-indigo-400/35 bg-indigo-500/[0.05] px-4 py-3 flex-wrap">
                    <div className="min-w-0">
                      <div className="flex items-center gap-2 flex-wrap">
                        <span className="h-2 w-2 rounded-full bg-indigo-400 shrink-0" />
                        <h2 className="text-[14px] font-semibold text-[var(--ink)]">5. Distribute · Shorts &amp; X Thread</h2>
                        <span className="font-mono-ui text-[10.5px] px-1.5 py-0.5 rounded bg-[var(--surface)] border border-[var(--border)] text-[var(--ink-secondary)]">
                          {current.ticker || 'VIDEO'}
                        </span>
                      </div>
                      <p className="mt-0.5 text-[11.5px] text-[var(--ink-muted)]">
                        Repurpose this finished video into vertical Shorts (YT / IG / TikTok) and a launch X Thread with your rendered slides — kept cleanly separate from Packaging.
                      </p>
                    </div>
                    <div className="flex items-center gap-2 shrink-0">
                      <Button variant="ghost" size="xs" onClick={() => setStep(4)}>
                        ← Back to Packaging
                      </Button>
                      <Button variant="secondary" size="xs" onClick={() => loadDistributeData(current)}>
                        <RefreshCw className="h-3 w-3" /> Refresh
                      </Button>
                    </div>
                  </div>

                  {/* 2 Clean Distribute Sub-Tabs: 01 Shorts · 02 X Thread */}
                  <div className="grid grid-cols-2 gap-2 rounded-[11px] border border-[var(--border)] bg-[var(--surface-subtle)] p-1.5">
                    {[
                      {
                        id: 'shorts',
                        num: '01',
                        label: 'Vertical Shorts',
                        done: distShorts.some((s) => s.status === 'ready'),
                        hint: distShortsMining
                          ? 'Mining Shorts from cut…'
                          : distShorts.length
                            ? `${distShorts.length} Short${distShorts.length > 1 ? 's' : ''} ready`
                            : 'Mine 2 Shorts from clean cut',
                      },
                      {
                        id: 'xthread',
                        num: '02',
                        label: 'X Launch Thread',
                        done: distXItem?.status === 'ready' && (distXItem?.strategy?.posts || []).length > 0,
                        hint: (distXDrafting || distXItem?.status === 'running')
                          ? 'Drafting thread…'
                          : distXItem?.status === 'ready'
                            ? `${(distXItem?.strategy?.posts || []).length} posts drafted`
                            : 'Draft launch thread + slides',
                      },
                    ].map((t) => {
                      const active = distTab === t.id
                      return (
                        <button
                          key={t.id}
                          type="button"
                          onClick={() => setDistTab(t.id)}
                          className={cn(
                            'flex items-center justify-between gap-2 rounded-[8px] px-3.5 py-2.5 text-left transition-all cursor-pointer border',
                            active
                              ? 'bg-[var(--surface)] border-indigo-400/50 shadow-2xs'
                              : 'border-transparent hover:bg-[var(--surface-hover)]'
                          )}
                        >
                          <div className="flex items-center gap-2.5 min-w-0">
                            <span
                              className={cn(
                                'font-mono-ui text-[10.5px] font-bold px-1.5 py-0.5 rounded shrink-0',
                                active
                                  ? 'bg-indigo-500/20 text-indigo-300'
                                  : t.done
                                    ? 'bg-emerald-500/15 text-emerald-400'
                                    : 'bg-[var(--surface)] text-[var(--ink-muted)]'
                              )}
                            >
                              {t.num}
                            </span>
                            <div className="min-w-0">
                              <div className={cn('text-[13px] font-semibold truncate', active ? 'text-[var(--ink)]' : 'text-[var(--ink-secondary)]')}>
                                {t.label}
                              </div>
                              <div className="text-[10.5px] text-[var(--ink-muted)] truncate">{t.hint}</div>
                            </div>
                          </div>
                          {t.done && (
                            <span className="h-5 w-5 rounded-full bg-emerald-500/15 border border-emerald-500/40 text-emerald-400 inline-flex items-center justify-center shrink-0">
                              <Check className="h-3 w-3" />
                            </span>
                          )}
                        </button>
                      )
                    })}
                  </div>

                  {/* DISTRIBUTE TAB 1: VERTICAL SHORTS */}
                  {distTab === 'shorts' && (
                    <div className="rounded-[12px] border border-[var(--border)] bg-[var(--surface)] p-5 space-y-4">
                      <div className="flex items-center justify-between gap-3 flex-wrap pb-2 border-b border-[var(--border)]">
                        <div>
                          <div className="flex items-center gap-2">
                            <Smartphone className="h-4 w-4 text-indigo-400" />
                            <h3 className="text-[14px] font-semibold text-[var(--ink)]">Shorts from This Video</h3>
                          </div>
                          <p className="text-[12px] text-[var(--ink-secondary)] mt-0.5">
                            Reuses your Rough Cut&apos;s clean WhisperX transcript (zero re-transcription, outtakes already stripped).
                          </p>
                        </div>
                        <div className="flex items-center gap-2 flex-wrap">
                          <Button
                            variant="primary"
                            size="xs"
                            disabled={distShortsMining || !current.roughcut_job_id}
                            onClick={handleMineDistributeShorts}
                          >
                            {distShortsMining ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Sparkles className="h-3.5 w-3.5" />}
                            {distShortsMining ? 'Mining Shorts…' : (distShorts.length ? 'Mine 2 More Shorts' : 'Mine 2 Shorts from Cut')}
                          </Button>
                          {onOpenShortsStudio && (
                            <Button variant="secondary" size="xs" onClick={onOpenShortsStudio}>
                              Open Full Shorts Studio →
                            </Button>
                          )}
                        </div>
                      </div>

                      {distShortsLoading && !distShorts.length ? (
                        <div className="py-10 flex items-center justify-center gap-2 text-[12.5px] text-[var(--ink-muted)]">
                          <Loader2 className="h-4 w-4 animate-spin" /> Loading Shorts…
                        </div>
                      ) : distShorts.length === 0 ? (
                        <div className="rounded-[10px] border border-dashed border-[var(--border-strong)] bg-[var(--surface-subtle)] p-6 text-center space-y-2">
                          <div className="text-[13px] font-medium text-[var(--ink)]">
                            {current.roughcut_job_id
                              ? 'No Shorts mined from this video yet'
                              : 'Link or finish a Rough Cut to mine Shorts from this video'}
                          </div>
                          <p className="text-[12px] text-[var(--ink-muted)] max-w-md mx-auto">
                            Click <strong>Mine 2 Shorts from Cut</strong> above (or leave <em>Mine 2 Shorts</em> checked on Resolve Export) to automatically extract, direct, and render standalone vertical clips.
                          </p>
                        </div>
                      ) : (
                        <div className="grid grid-cols-1 md:grid-cols-2 gap-3.5">
                          {distShorts.map((sh) => (
                            <div key={sh.id} className="rounded-[10px] border border-[var(--border)] bg-[var(--bg)] p-3.5 space-y-2.5">
                              <div className="flex items-start justify-between gap-2">
                                <div className="min-w-0">
                                  <div className="text-[13px] font-semibold text-[var(--ink)] leading-snug line-clamp-2">
                                    {sh.title || 'Untitled Short'}
                                  </div>
                                  <div className="mt-1 flex items-center gap-1.5 flex-wrap">
                                    <span className={cn(
                                      'font-mono-ui text-[10px] px-1.5 py-0.5 rounded border',
                                      sh.status === 'ready'
                                        ? 'border-emerald-500/40 bg-emerald-500/12 text-emerald-300'
                                        : sh.status === 'error'
                                          ? 'border-rose-500/40 bg-rose-500/12 text-rose-300'
                                          : 'border-amber-400/40 bg-amber-500/12 text-amber-300'
                                    )}>
                                      {sh.status === 'ready' ? 'Rendered ✓' : sh.status}
                                    </span>
                                    <span className="font-mono-ui text-[10px] text-[var(--ink-muted)]">{sh.layout || 'presenter_cutout'}</span>
                                  </div>
                                </div>
                                {onOpenShortsStudio && (
                                  <Button variant="ghost" size="xs" onClick={onOpenShortsStudio}>
                                    Edit →
                                  </Button>
                                )}
                              </div>
                              {sh.status === 'ready' && sh.output_mp4_path && (
                                <video
                                  controls
                                  preload="metadata"
                                  src={`/api/shorts/jobs/${sh.id}/video`}
                                  className="w-full max-h-[260px] rounded-[8px] bg-black border border-[var(--border)]"
                                />
                              )}
                              <div className="flex items-center justify-between gap-2 pt-1.5 border-t border-[var(--border)] text-[11px]">
                                <span className="text-[var(--ink-muted)]">Posted:</span>
                                <div className="flex items-center gap-2">
                                  {[
                                    ['posted_yt', 'YT'],
                                    ['posted_ig', 'IG'],
                                    ['posted_tt', 'TikTok'],
                                  ].map(([fld, lbl]) => (
                                    <button
                                      key={fld}
                                      type="button"
                                      onClick={() => handleToggleShortPosted(sh, fld)}
                                      className={cn(
                                        'px-2 py-0.5 rounded-full border text-[10.5px] font-medium cursor-pointer transition-colors',
                                        sh[fld]
                                          ? 'border-emerald-500/45 bg-emerald-500/15 text-emerald-300'
                                          : 'border-[var(--border)] bg-[var(--surface)] text-[var(--ink-muted)] hover:text-[var(--ink)]'
                                      )}
                                    >
                                      {sh[fld] ? `✓ ${lbl}` : lbl}
                                    </button>
                                  ))}
                                </div>
                              </div>
                            </div>
                          ))}
                        </div>
                      )}

                      <div className="flex items-center justify-end pt-2 border-t border-[var(--border)]">
                        <Button variant="primary" size="sm" onClick={() => setDistTab('xthread')}>
                          Next: 02 X Thread
                          <ArrowRight className="h-3.5 w-3.5" />
                        </Button>
                      </div>
                    </div>
                  )}

                  {/* DISTRIBUTE TAB 2: X LAUNCH THREAD */}
                  {distTab === 'xthread' && (
                    <div className="rounded-[12px] border border-[var(--border)] bg-[var(--surface)] p-5 space-y-4">
                      <div className="flex items-center justify-between gap-3 flex-wrap pb-2 border-b border-[var(--border)]">
                        <div>
                          <div className="flex items-center gap-2">
                            <MessageSquareText className="h-4 w-4 text-indigo-400" />
                            <h3 className="text-[14px] font-semibold text-[var(--ink)]">X Launch Thread &amp; Attached Slides</h3>
                          </div>
                          <p className="text-[12px] text-[var(--ink-secondary)] mt-0.5">
                            Companion thread paired with your rendered motion slides — ready to post when the YouTube video goes live.
                          </p>
                        </div>
                        <div className="flex items-center gap-2 flex-wrap">
                          <Button
                            variant="primary"
                            size="xs"
                            disabled={distXDrafting || distXItem?.status === 'running'}
                            onClick={handleDraftDistributeXThread}
                          >
                            {(distXDrafting || distXItem?.status === 'running')
                              ? <Loader2 className="h-3.5 w-3.5 animate-spin" />
                              : <Sparkles className="h-3.5 w-3.5" />}
                            {(distXDrafting || distXItem?.status === 'running')
                              ? 'Drafting Thread…'
                              : distXItem?.status === 'ready'
                                ? 'Regenerate Thread'
                                : 'Draft X Thread'}
                          </Button>
                          {onOpenXThreads && (
                            <Button variant="secondary" size="xs" onClick={onOpenXThreads}>
                              Open Full Thread Library →
                            </Button>
                          )}
                        </div>
                      </div>

                      {distXLoading && !distXItem ? (
                        <div className="py-10 flex items-center justify-center gap-2 text-[12.5px] text-[var(--ink-muted)]">
                          <Loader2 className="h-4 w-4 animate-spin" /> Loading X Thread…
                        </div>
                      ) : distXItem?.status === 'running' ? (
                        <div className="py-10 flex items-center justify-center gap-2 text-[12.5px] text-[var(--ink-secondary)]">
                          <Loader2 className="h-4 w-4 animate-spin text-indigo-400" /> Synthesizing X Thread &amp; matching best rendered slides…
                        </div>
                      ) : (distXItem?.strategy?.posts || []).length === 0 ? (
                        <div className="rounded-[10px] border border-dashed border-[var(--border-strong)] bg-[var(--surface-subtle)] p-6 text-center space-y-2">
                          <div className="text-[13px] font-medium text-[var(--ink)]">No X Thread drafted for this video yet</div>
                          <p className="text-[12px] text-[var(--ink-muted)] max-w-md mx-auto">
                            Click <strong>Draft X Thread</strong> above (or leave <em>Draft X Thread</em> checked on Resolve Export) to build a companion thread automatically once the card reaches Packaging.
                          </p>
                        </div>
                      ) : (
                        <div className="space-y-3">
                          <div className="flex items-center justify-between gap-2 flex-wrap">
                            <span className="text-[11.5px] text-[var(--ink-muted)]">
                              {(distXItem.strategy.posts || []).length} post{(distXItem.strategy.posts || []).length > 1 ? 's' : ''} ready
                              {distXItem.scheduled_for ? ` · Suggested: ${distXItem.scheduled_for}` : ''}
                            </span>
                            <Button
                              variant="secondary"
                              size="xs"
                              onClick={() => {
                                const allTxt = (distXItem.strategy.posts || [])
                                  .map((p, idx) => `${idx + 1}/ ${(p.text || p.body || '').trim()}`)
                                  .join('\n\n')
                                navigator.clipboard?.writeText(allTxt)
                                toast.success('Copied full X Thread to clipboard')
                              }}
                            >
                              <Copy className="h-3 w-3" /> Copy Full Thread
                            </Button>
                          </div>
                          {(distXItem.strategy.posts || []).map((post, idx) => {
                            const txt = (post.text || post.body || '').trim()
                            return (
                              <div key={idx} className="rounded-[9px] border border-[var(--border)] bg-[var(--bg)] p-3.5 space-y-2">
                                <div className="flex items-center justify-between gap-2">
                                  <span className="font-mono-ui text-[10.5px] font-semibold text-indigo-300">
                                    Post {idx + 1} / {(distXItem.strategy.posts || []).length}
                                  </span>
                                  <Button
                                    variant="ghost"
                                    size="xs"
                                    onClick={() => {
                                      navigator.clipboard?.writeText(txt)
                                      toast.success(`Copied Post ${idx + 1}`)
                                    }}
                                  >
                                    <Copy className="h-3 w-3" /> Copy
                                  </Button>
                                </div>
                                <div className="text-[12.5px] text-[var(--ink)] whitespace-pre-wrap leading-relaxed">{txt}</div>
                                {post.slide_filename && (
                                  <div className="pt-1">
                                    <img
                                      src={`/api/x-threads/projects/${current.id}/slide/${encodeURIComponent(post.slide_filename)}`}
                                      alt={post.slide_filename}
                                      className="max-h-[160px] rounded-[7px] border border-[var(--border)] object-contain bg-black"
                                    />
                                  </div>
                                )}
                              </div>
                            )
                          })}
                        </div>
                      )}

                      <div className="flex items-center justify-between gap-2 pt-2 border-t border-[var(--border)]">
                        <Button variant="ghost" size="sm" onClick={() => setDistTab('shorts')}>
                          ← Back to 01 Shorts
                        </Button>
                        {current.stage !== 'published' && (
                          <Button variant="primary" size="sm" onClick={() => handleSavePackaging('published')}>
                            <Check className="h-3.5 w-3.5" />
                            Mark Video Published
                          </Button>
                        )}
                      </div>
                    </div>
                  )}
                </div>
              )}
            </div>
          </>
        )}
      </main>

      {railDrag && (
        <div
          className="fixed z-50 pointer-events-none rounded-[8px] border border-[var(--ink)] bg-[var(--surface)] px-3 py-2 text-[11.5px] max-w-[220px]"
          style={{ left: railDrag.x + 12, top: railDrag.y + 12, boxShadow: 'var(--shadow-popover)' }}
        >
          <div className="font-mono-ui text-[10px] font-semibold text-[var(--ink)]">{railDrag.proj.ticker || 'VIDEO'}</div>
          <div className="text-[11px] text-[var(--ink-secondary)] truncate">{railDrag.proj.title || ''}</div>
        </div>
      )}
    </div>
  )
}

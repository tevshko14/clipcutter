import React, { useState, useEffect, useCallback, useRef } from 'react'
import {
  Archive,
  Award,
  Check,
  ChevronDown,
  ChevronUp,
  Clapperboard,
  ClipboardPaste,
  Copy,
  Eye,
  KeyRound,
  LayoutGrid,
  List,
  Loader2,
  PenLine,
  RefreshCw,
  Scissors,
  Sparkles,
  Star,
  Terminal,
  Trophy,
  Wand2,
  X,
  Zap,
} from 'lucide-react'
import { toast } from 'sonner'
import { api } from '@/lib/api'
import { cn } from '@/lib/utils'
import { realTicker } from '@/lib/ticker'
import { CompanyName, ExtraTitles, OnlyTicker, TitleResults } from '@/components/TitleResults'
import { isExtra } from '@/lib/titles'
import { Button, Input, Tag, Textarea } from '@/components/ui/primitives'

function scoreTone(score) {
  if (score >= 86) return 'ok'
  if (score >= 74) return 'warn'
  return 'danger'
}

function checkPillClass(status) {
  if (status === 'pass') return 'border-emerald-500/35 bg-emerald-500/10 text-emerald-600 dark:text-emerald-300'
  if (status === 'warn') return 'border-amber-500/35 bg-amber-500/10 text-amber-700 dark:text-amber-300'
  return 'border-rose-500/35 bg-rose-500/10 text-rose-700 dark:text-rose-300'
}

function contenderAccent(cid) {
  if (cid === 'claude') return { label: 'Claude', short: 'Claude', dot: 'bg-amber-500', ring: 'border-amber-500/30' }
  if (cid === 'gemini') return { label: 'Gemini', short: 'Gemini', dot: 'bg-sky-500', ring: 'border-sky-500/30' }
  if (cid === 'openai') return { label: 'ChatGPT', short: 'ChatGPT', dot: 'bg-emerald-500', ring: 'border-emerald-500/30' }
  if (cid === 'manual') return { label: 'Manual (Tevis)', short: 'Manual', dot: 'bg-rose-400', ring: 'border-rose-400/35' }
  return { label: 'Hybrid', short: 'Hybrid', dot: 'bg-violet-500', ring: 'border-violet-500/30' }
}

export function TitleLabView({
  embedded = false,
  project = null,
  onApplyToProject = null,
}) {
  // Inputs
  const [ticker, setTicker] = useState('')
  const [topic, setTopic] = useState('')
  const [angleHint, setAngleHint] = useState('')
  const [hookExcerpt, setHookExcerpt] = useState('')
  const [scriptExcerpt, setScriptExcerpt] = useState('')
  const [runtimeMin, setRuntimeMin] = useState(0)
  const [sourceLabel, setSourceLabel] = useState('')
  const [showScript, setShowScript] = useState(false)
  const [pickerTab, setPickerTab] = useState('roughcut') // 'roughcut' | 'producer'
  const [stageFilter, setStageFilter] = useState('active') // 'active' (default hides Published/Archived) | 'published' | 'archived' | 'all'
  const [activeRoughcutId, setActiveRoughcutId] = useState('')
  const [loadingSourceId, setLoadingSourceId] = useState('')
  const [promptPreview, setPromptPreview] = useState('')
  const [showPromptPreview, setShowPromptPreview] = useState(false)
  const [selectedContenders, setSelectedContenders] = useState({ claude: true, gemini: true, openai: true })

  // Status & Analytics
  const [contenderStatuses, setContenderStatuses] = useState([])
  const [philosophies, setPhilosophies] = useState([])
  const [defaultPhilosophyId, setDefaultPhilosophyId] = useState('')
  const [philosophyId, setPhilosophyId] = useState('')
  const [philosophyStats, setPhilosophyStats] = useState({})
  const [analytics, setAnalytics] = useState(null)
  const [fromResults, setFromResults] = useState(() => localStorage.getItem('titles.fromResults') !== 'off')
  const [withName, setWithName] = useState(() => localStorage.getItem('titles.companyName') !== 'off')
  const [company, setCompany] = useState(null) // when the ticker isn't the company's name
  const [leaderboard, setLeaderboard] = useState({ counts: { claude: 0, gemini: 0, openai: 0, hybrid: 0, manual: 0 }, total_picked: 0 })
  const [recentRaces, setRecentRaces] = useState([])
  const [projects, setProjects] = useState([])
  const [roughcutJobs, setRoughcutJobs] = useState([])
  const [keysSet, setKeysSet] = useState({ gemini: false, claude: false, openai: false })
  const [activeProjectId, setActiveProjectId] = useState('')

  // Active Race State
  const [raceId, setRaceId] = useState('')
  const [race, setRace] = useState(null)
  const [synthesis, setSynthesis] = useState(null)
  const [winnerTitle, setWinnerTitle] = useState('')
  const [winnerContender, setWinnerContender] = useState('')
  const [racing, setRacing] = useState(false)
  const [synthesizing, setSynthesizing] = useState(false)

  // Manual Paste, Linked LLMs & Layout UI
  const [pasteOpen, setPasteOpen] = useState({})
  const [pasteText, setPasteText] = useState({})
  const [showKeys, setShowKeys] = useState(false)
  const [userToggledKeys, setUserToggledKeys] = useState(false)
  const [testingConns, setTestingConns] = useState(false)
  const [connTests, setConnTests] = useState({})
  const [resultsLayout, setResultsLayout] = useState('list') // 'list' (default per user request) | 'grid'
  const [keyDrafts, setKeyDrafts] = useState({
    title_lab_openai_api_key: '',
    title_lab_anthropic_api_key: '',
    title_lab_gemini_api_key: '',
  })
  const [savingKeys, setSavingKeys] = useState(false)
  const [showHistory, setShowHistory] = useState(false)
  const [showPastTitles, setShowPastTitles] = useState(false)
  const [showOtherOptions, setShowOtherOptions] = useState(false)

  // Live Custom / Manual Title Scratchpad Scorer
  const [customTitle, setCustomTitle] = useState('')
  const [customHook, setCustomHook] = useState('')
  const [customTweakedFrom, setCustomTweakedFrom] = useState('')
  const [customScore, setCustomScore] = useState(null)
  const [tweakPulse, setTweakPulse] = useState(false)
  const manualCardRef = useRef(null)
  const manualInputRef = useRef(null)
  const tweakTimerRef = useRef(null)

  const handleTweakTitle = useCallback((titleText, thumbHook = '', sourceLaneId = '') => {
    const clean = String(titleText || '').trim()
    if (!clean) return
    setCustomTitle(clean)
    setCustomHook(String(thumbHook || '').trim())
    setCustomTweakedFrom(sourceLaneId || '')
    setTweakPulse(true)
    if (tweakTimerRef.current) clearTimeout(tweakTimerRef.current)
    tweakTimerRef.current = setTimeout(() => setTweakPulse(false), 1800)
    toast.info(`Loaded into Title Editor — tweak & save below`)
    requestAnimationFrame(() => {
      manualCardRef.current?.scrollIntoView({ behavior: 'smooth', block: 'center' })
      setTimeout(() => {
        const el = manualInputRef.current || manualCardRef.current?.querySelector('input')
        if (el && typeof el.focus === 'function') {
          el.focus({ preventScroll: true })
          try {
            const len = clean.length
            el.setSelectionRange(len, len)
          } catch {}
        }
      }, 120)
    })
  }, [])

  useEffect(() => () => {
    if (tweakTimerRef.current) clearTimeout(tweakTimerRef.current)
  }, [])

  const loadStatus = useCallback(async (notify = false) => {
    try {
      const d = await api('GET', '/api/title-lab/status')
      if (d.ok) {
        const list = d.contenders || []
        setContenderStatuses(list)
        if (notify) {
          const readyCnt = list.filter((c) => c.ready).length
          toast.success(`AI status refreshed (${readyCnt}/${list.length} ready)`)
        }
        if (Array.isArray(d.philosophies) && d.philosophies.length) {
          setPhilosophies(d.philosophies)
          const defId = d.default_philosophy_id || d.philosophies[0].id
          setDefaultPhilosophyId(defId)
          setPhilosophyId((prev) => prev || defId)
        }
        if (d.philosophy_stats) setPhilosophyStats(d.philosophy_stats)
        setLeaderboard(d.leaderboard || { counts: {}, total_picked: 0 })
        setRecentRaces(d.recent_races || [])
        setProjects(d.projects || [])
        setRoughcutJobs(d.roughcut_jobs || [])
        setKeysSet(d.keys_set || {})
        if (!analytics && d.analytics) setAnalytics(d.analytics)
        // Auto-show the Linked LLMs strip in standalone mode if Claude or ChatGPT isn't connected yet
        if (!embedded && !userToggledKeys && list.some((c) => !c.ready)) {
          setShowKeys(true)
        }
      }
    } catch {}
  }, [analytics])

  useEffect(() => {
    loadStatus()
  }, []) // eslint-disable-line react-hooks/exhaustive-deps

  // Sync from embedded Producer Step 4 project (and auto-pull spoken hook if linked to Rough Cut!)
  // Strict per-project clean slate: cancels any in-flight load from a previous card and NEVER inherits another video's race!
  useEffect(() => {
    if (!embedded || !project?.id) return
    let cancelled = false
    setActiveProjectId(project.id || '')
    setActiveRoughcutId(project.roughcut_job_id || '')
    setTicker(project.ticker || '')
    setTopic('')
    setAngleHint('')
    setHookExcerpt('')
    setScriptExcerpt((project.script_text || project.pitch_text || '').slice(0, 4500))
    setShowPromptPreview(false)
    setPromptPreview('')
    setRaceId('')
    setRace(null)
    setSynthesis(null)
    setWinnerTitle('')
    setWinnerContender('')
    setCustomTitle('')
    setCustomHook('')
    setCustomTweakedFrom('')
    setCustomScore(null)
    setShowOtherOptions(false)
    setPasteOpen({})
    setPasteText({})
    setRacing(false)
    if (defaultPhilosophyId) setPhilosophyId(defaultPhilosophyId)
    ;(async () => {
      try {
        const d = await api('POST', '/api/title-lab/load-source', { project_id: project.id })
        if (cancelled || !d?.ok) return
        setTopic(d.topic || '')
        if (d.hook_excerpt) setHookExcerpt(d.hook_excerpt)
        if (d.script_excerpt) setScriptExcerpt(d.script_excerpt)
        if (d.runtime_min) setRuntimeMin(d.runtime_min)
        if (d.analytics) setAnalytics(d.analytics)
        if (d.latest_race) {
          setRaceId(d.latest_race.race_id || '')
          setRace(d.latest_race.race || null)
          setWinnerTitle(d.latest_race.winner_title || '')
          setWinnerContender(d.latest_race.winner_contender || '')
          if (d.latest_race.winner_contender === 'manual' && d.latest_race.winner_title) {
            setCustomTitle(d.latest_race.winner_title)
            setCustomHook(d.latest_race.winner_hook || '')
          }
          setRacing(!!d.latest_race.running)
        }
      } catch {}
    })()
    return () => { cancelled = true }
  }, [embedded, project?.id]) // eslint-disable-line react-hooks/exhaustive-deps

  // Live poll active async Title Race so each LLM's titles pop in the instant it finishes (zero WKWebView 60s timeout!)
  useEffect(() => {
    if (!racing || !raceId) return
    let cancelled = false
    const timer = setInterval(async () => {
      try {
        const d = await api('GET', `/api/title-lab/races/${raceId}`)
        if (cancelled || !d?.ok) return
        if (d.race) setRace(d.race)
        if (d.leaderboard) setLeaderboard(d.leaderboard)
        if (d.recent_races) setRecentRaces(d.recent_races)
        if (!d.running) {
          setRacing(false)
          const conts = d.race?.contenders || []
          const okCount = conts.filter((c) => c.status === 'ok').length
          toast.success(`Race finished! ${okCount}/${conts.length} AI${okCount === 1 ? '' : 's'} returned scored titles`)
        }
      } catch {}
    }, 1200)
    return () => {
      cancelled = true
      clearInterval(timer)
    }
  }, [racing, raceId])

  // Live ticker triage lookup (debounced)
  useEffect(() => {
    if (!ticker && !topic) return
    const t = setTimeout(async () => {
      try {
        const d = await api('POST', '/api/title-lab/analytics', { ticker, topic })
        if (d.ok && d.analytics) setAnalytics(d.analytics)
      } catch {}
    }, 320)
    return () => clearTimeout(t)
  }, [ticker, topic])

  const shownCompany = withName ? company : null

  // Live scratchpad scorer (debounced)
  useEffect(() => {
    if (!customTitle.trim()) {
      setCustomScore(null)
      return
    }
    const t = setTimeout(async () => {
      try {
        const d = await api('POST', '/api/title-lab/score', { title: customTitle, ticker })
        if (d.ok) setCustomScore(d.score)
      } catch {}
    }, 200)
    return () => clearTimeout(t)
  }, [customTitle, ticker])

  async function handleUpdateVideoStage(kind, id, nextStage) {
    try {
      const url = kind === 'roughcut' ? `/api/roughcut/jobs/${id}/stage` : `/api/pipeline/projects/${id}`
      const d = await api('PUT', url, { stage: nextStage })
      if (d.error) { toast.error(d.error); return }
      toast.success(`Marked as ${nextStage.replace(/_/g, ' ')}`)
      loadStatus()
    } catch (e) {
      toast.error(String(e))
    }
  }

  async function handleLoadSource(kind, id) {
    if (!id) return
    setLoadingSourceId(id)
    // Clean slate immediately when clicking a different video card so old titles never linger!
    setRaceId('')
    setRace(null)
    setSynthesis(null)
    setWinnerTitle('')
    setWinnerContender('')
    setRacing(false)
    setCustomTitle('')
    setCustomHook('')
    setCustomTweakedFrom('')
    setCustomScore(null)
    setAngleHint('')
    setShowOtherOptions(false)
    setPasteOpen({})
    setPasteText({})
    setPromptPreview('')
    setShowPromptPreview(false)
    try {
      const payload = kind === 'project' ? { project_id: id } : { roughcut_id: id }
      const d = await api('POST', '/api/title-lab/load-source', payload)
      if (d.error) { toast.error(d.error); return }
      setActiveProjectId(d.project_id || '')
      setActiveRoughcutId(d.roughcut_id || (kind === 'roughcut' ? id : ''))
      setSourceLabel(d.source_label || '')
      setTicker(d.ticker || '')
      setTopic(d.topic || '')
      setHookExcerpt(d.hook_excerpt || '')
      setScriptExcerpt(d.script_excerpt || '')
      setRuntimeMin(d.runtime_min || 0)
      if (d.analytics) setAnalytics(d.analytics)
      if (d.latest_race) {
        setRaceId(d.latest_race.race_id || '')
        setRace(d.latest_race.race || null)
        setWinnerTitle(d.latest_race.winner_title || '')
        setWinnerContender(d.latest_race.winner_contender || '')
        if (d.latest_race.winner_contender === 'manual' && d.latest_race.winner_title) {
          setCustomTitle(d.latest_race.winner_title)
          setCustomHook(d.latest_race.winner_hook || '')
        }
        setRacing(!!d.latest_race.running)
      }
      toast.success(`Loaded ${d.ticker || d.source_label} — clean slate ready to race!`)
    } catch (e) {
      toast.error(String(e))
    } finally {
      setLoadingSourceId('')
    }
  }

  async function handlePreviewPrompt() {
    if (showPromptPreview) {
      setShowPromptPreview(false)
      return
    }
    try {
      const d = await api('POST', '/api/title-lab/preview-prompt', {
        topic: topic.trim(),
        ticker: ticker.trim(),
        hook_excerpt: hookExcerpt.trim(),
        script_excerpt: scriptExcerpt.trim(),
        angle_hint: angleHint.trim(),
        runtime_min: runtimeMin || 0,
        philosophy_id: philosophyId || defaultPhilosophyId || '',
        from_results: fromResults,
        company_name: withName,
      })
      if (d.error) { toast.error(d.error); return }
      setPromptPreview(d.prompt || '')
      setShowPromptPreview(true)
    } catch (e) {
      toast.error(String(e))
    }
  }

  async function handleRace(overridePhilosophyId = '') {
    const activeIds = Object.entries(selectedContenders).filter(([, v]) => v).map(([k]) => k)
    if (!activeIds.length) { toast.error('Select at least 1 AI contender'); return }
    if (!topic.trim() && !ticker.trim() && !scriptExcerpt.trim() && !hookExcerpt.trim()) {
      toast.error('Select a Rough Cut video or enter a ticker/topic first')
      return
    }
    const usePhilId = (typeof overridePhilosophyId === 'string' && overridePhilosophyId)
      ? overridePhilosophyId
      : (philosophyId || defaultPhilosophyId || '')
    if (typeof overridePhilosophyId === 'string' && overridePhilosophyId) {
      setPhilosophyId(overridePhilosophyId)
    }
    setRacing(true)
    setSynthesis(null)
    try {
      const d = await api('POST', '/api/title-lab/race', {
        topic: topic.trim(),
        ticker: ticker.trim(),
        hook_excerpt: hookExcerpt.trim(),
        script_excerpt: scriptExcerpt.trim(),
        angle_hint: angleHint.trim(),
        runtime_min: runtimeMin || 0,
        project_id: activeProjectId || project?.id || '',
        contenders: activeIds,
        count: 5,
        philosophy_id: usePhilId,
        from_results: fromResults,
        company_name: withName,
      })
      if (d.error) { toast.error(d.error); setRacing(false); return }
      setRaceId(d.race_id || '')
      setRace(d.race || null)
      setWinnerTitle('')
      setWinnerContender('')
      if (d.race?.analytics) setAnalytics(d.race.analytics)
      if (d.leaderboard) setLeaderboard(d.leaderboard)
      if (d.recent_races) setRecentRaces(d.recent_races)
      if (d.running) {
        toast.info(`Racing ${activeIds.length} AIs live — titles appear as each finishes…`)
      } else {
        setRacing(false)
        const okCount = (d.race?.contenders || []).filter((c) => c.status === 'ok').length
        toast.success(`Race finished! ${okCount}/${activeIds.length} AI${okCount === 1 ? '' : 's'} returned scored titles`)
      }
    } catch (e) {
      toast.error(`Title race failed: ${e}`)
      setRacing(false)
    }
  }

  async function handleSynthesize() {
    if (!race) return
    setSynthesizing(true)
    try {
      const d = await api('POST', '/api/title-lab/synthesize', {
        race_id: raceId,
        topic: race.topic || topic,
        ticker: race.ticker || ticker,
        contenders: race.contenders || [],
      })
      if (d.error) { toast.error(d.error); return }
      setSynthesis(d.synthesis)
      toast.success('Three combined titles are ready')
    } catch (e) {
      toast.error(`Could not combine them: ${e}`)
    } finally {
      setSynthesizing(false)
    }
  }

  async function handlePasteImport(cid) {
    const raw = (pasteText[cid] || '').trim()
    if (!raw) { toast.error('Paste the AI output first'); return }
    try {
      const d = await api('POST', '/api/title-lab/paste', {
        race_id: raceId,
        contender_id: cid,
        raw_text: raw,
        ticker: race?.ticker || ticker,
        topic: race?.topic || topic,
      })
      if (d.error) { toast.error(d.error); return }
      setRace((prev) => {
        if (!prev) return prev
        const lanes = (prev.contenders || []).map((ln) => (ln.id === cid ? d.contender : ln))
        return { ...prev, contenders: lanes }
      })
      setPasteOpen((p) => ({ ...p, [cid]: false }))
      setPasteText((p) => ({ ...p, [cid]: '' }))
      toast.success(`Imported & scored ${d.contender.titles.length} titles for ${d.contender.name}`)
    } catch (e) {
      toast.error(String(e))
    }
  }

  async function handlePickWinner(item, contenderId, applyToPublish = false) {
    const pid = applyToPublish ? (project?.id || activeProjectId) : ''
    try {
      const d = await api('POST', '/api/title-lab/pick-winner', {
        race_id: raceId,
        contender: contenderId,
        title: item.title,
        thumbnail_hook: item.thumbnail_hook || '',
        mechanism: item.mechanism || '',
        archetype: item.archetype || item.mechanism || '',
        emotional_driver: item.emotional_driver || '',
        open_loop: item.open_loop || item.curiosity_gap || '',
        why_it_works: item.why_it_works || item.why_tevis || item.why_winner || '',
        project_id: pid,
        ticker: (race?.ticker || ticker || '').trim(),
        topic: (race?.topic || topic || '').trim(),
        copy: true,
      })
      if (d.error) { toast.error(d.error); return }
      if (d.race_id && !raceId) setRaceId(d.race_id)
      setWinnerTitle(item.title)
      setWinnerContender(contenderId)
      if (d.leaderboard) setLeaderboard(d.leaderboard)
      if (d.recent_races) setRecentRaces(d.recent_races)
      if (d.project && onApplyToProject) {
        onApplyToProject(d.project)
        toast.success(`Applied ${contenderAccent(contenderId).short} title to Publish Kit & copied!`)
      } else {
        toast.success(`Winner saved (${contenderAccent(contenderId).label}) & copied to clipboard!`)
      }
    } catch (e) {
      toast.error(String(e))
    }
  }

  async function handleCopyText(txt, msg = 'Copied to clipboard') {
    try {
      const d = await api('POST', '/api/clipboard', { text: txt })
      if (!d.ok && navigator.clipboard) await navigator.clipboard.writeText(txt)
      toast.success(msg)
    } catch {
      try {
        await navigator.clipboard.writeText(txt)
        toast.success(msg)
      } catch {
        toast.error('Clipboard copy failed')
      }
    }
  }

  async function handleOpenCliLogin(action) {
    try {
      const d = await api('POST', '/api/title-lab/open-cli-login', { action })
      if (d.error) { toast.error(d.error); return }
      toast.success(`Opened Terminal → complete sign-in, then click Refresh Status`)
    } catch (e) {
      toast.error(String(e))
    }
  }

  async function handleTestConnections(singleCid = null) {
    setTestingConns(true)
    try {
      const payload = singleCid ? { contender: singleCid } : { contenders: ['claude', 'gemini', 'openai'] }
      const d = await api('POST', '/api/title-lab/test-connection', payload)
      if (d.error) { toast.error(d.error); return }
      if (d.contenders) setContenderStatuses(d.contenders)
      const nextMap = { ...connTests }
      ;(d.results || []).forEach((r) => { nextMap[r.id] = r })
      setConnTests(nextMap)
      const okCnt = (d.results || []).filter((r) => r.ok).length
      const tot = (d.results || []).length
      if (okCnt === tot) toast.success(`All ${tot} tested AI${tot === 1 ? '' : 's'} verified live!`)
      else toast.warning(`${okCnt}/${tot} AI${tot === 1 ? '' : 's'} connected — check setup card for details`)
    } catch (e) {
      toast.error(`Connection test failed: ${e}`)
    } finally {
      setTestingConns(false)
    }
  }

  async function handleSaveKeys() {
    setSavingKeys(true)
    try {
      const payload = {}
      Object.entries(keyDrafts).forEach(([k, v]) => {
        if (v.trim()) payload[k] = v.trim()
      })
      const d = await api('POST', '/api/title-lab/keys', payload)
      if (d.error) { toast.error(d.error); return }
      setContenderStatuses(d.contenders || [])
      setKeysSet(d.keys_set || {})
      setKeyDrafts({ title_lab_openai_api_key: '', title_lab_anthropic_api_key: '', title_lab_gemini_api_key: '' })
      toast.success('Keys saved. Choose Test all three to check them.')
    } catch (e) {
      toast.error(String(e))
    } finally {
      setSavingKeys(false)
    }
  }

  async function handleLoadPastRace(rid) {
    try {
      const d = await api('GET', `/api/title-lab/races/${rid}`)
      if (d.error) { toast.error(d.error); return }
      setRaceId(d.race_id)
      setRace((d.race && (d.race.contenders || []).length > 0) ? d.race : null)
      setSynthesis(d.synthesis || null)
      setWinnerTitle(d.winner_title || '')
      setWinnerContender(d.winner_contender || '')
      if (d.winner_contender === 'manual' && d.winner_title) {
        setCustomTitle(d.winner_title)
        setCustomHook(d.winner_hook || '')
      }
      setTicker(d.race?.ticker || '')
      setTopic(d.race?.topic || '')
      if (d.race?.analytics) setAnalytics(d.race.analytics)
      setShowHistory(false)
    } catch (e) {
      toast.error(String(e))
    }
  }

  const ti = analytics?.tier_info
  const bm = analytics?.benchmarks
  const th = analytics?.ticker_history
  const anyOkLane = (race?.contenders || []).some((c) => c.status === 'ok')

  return (
    <div className={cn(embedded ? 'space-y-4' : 'h-full overflow-y-auto px-6 py-5')}>
      <div className={cn(embedded ? 'space-y-4' : 'max-w-[1320px] mx-auto space-y-5')}>
        {/* Header Bar */}
        <div className="flex items-start justify-between gap-4 flex-wrap">
          <div>
            <div className="flex items-center gap-2.5">
              <h1 className={cn('font-semibold tracking-[-0.02em] text-[var(--ink)]', embedded ? 'text-[16px]' : 'text-[20px]')}>
                {embedded ? 'Ideas from Claude, Gemini and ChatGPT' : 'Title Lab'}
              </h1>
              {bm?.csv_loaded && (
                <Tag tone="ok">{bm.total_videos_analyzed.toLocaleString()} uploads · typical views {Math.round(bm.median_views / 100) / 10}k</Tag>
              )}
              <span
                title="Channel scorecard: Thu / Sat / Sun uploads drive +106.5% median views vs Mon/Wed; 2027 study: 18–35m+ thrives on TV while 6–10m sits in no-man's land"
                className={cn(
                  'hidden sm:inline-flex items-center gap-1 rounded-[6px] border px-2 py-0.5 font-mono-ui text-[12px]',
                  runtimeMin >= 6 && runtimeMin <= 10.5
                    ? 'border-amber-500/40 bg-amber-500/12 text-amber-300'
                    : runtimeMin >= 18
                      ? 'border-emerald-500/35 bg-emerald-500/10 text-emerald-300'
                      : 'border-[var(--border)] bg-[var(--surface)] text-[var(--ink-muted)]'
                )}
              >
                {runtimeMin >= 6 && runtimeMin <= 10.5
                  ? `⚠️ ${runtimeMin}m Dead Zone (expand 18m+ or cut <3m Short) · Prime: Thu/Sat/Sun`
                  : runtimeMin >= 18
                    ? `✓ ${runtimeMin}m TV-Ready Deep Dive · Prime: Thu/Sat/Sun (+106%)`
                    : 'Best days: Thu, Sat, Sun'}
              </span>
            </div>
            <p className="text-[13px] text-[var(--ink-secondary)] mt-0.5">
              Written using your channel&apos;s numbers and your best titles so far.
            </p>
          </div>

          <div className="flex items-center gap-2 flex-wrap">
            {/* Win-Rate Scoreboard Pill */}
            {leaderboard.total_picked > 0 && (
              <div
                className="flex items-center gap-2 rounded-[8px] border border-[var(--border)] bg-[var(--surface)] px-2.5 py-1 text-[12px] font-mono-ui text-[var(--ink-secondary)]"
                title={`Total picked winners: ${leaderboard.total_picked} (Claude vs Gemini vs ChatGPT vs Hybrid vs Manual)`}
              >
                <Trophy className="h-3.5 w-3.5 text-amber-500" />
                <span>Claude {leaderboard.counts?.claude || 0}</span>
                <span>·</span>
                <span>Gemini {leaderboard.counts?.gemini || 0}</span>
                <span>·</span>
                <span>ChatGPT {leaderboard.counts?.openai || 0}</span>
                {(leaderboard.counts?.hybrid || 0) > 0 && (
                  <>
                    <span>·</span>
                    <span>Combined {leaderboard.counts.hybrid}</span>
                  </>
                )}
                <span>·</span>
                <span className={cn((leaderboard.counts?.manual || 0) > 0 ? 'text-rose-400 font-semibold' : '')}>
                  Manual {leaderboard.counts?.manual || 0}
                </span>
              </div>
            )}
            {!embedded && recentRaces.length > 0 && (
              <Button variant="secondary" size="xs" onClick={() => setShowHistory((v) => !v)}>
                History ({recentRaces.length})
              </Button>
            )}
            <Button
              variant={contenderStatuses.some((c) => !c.ready) ? 'primary' : 'secondary'}
              size="xs"
              onClick={() => { setUserToggledKeys(true); setShowKeys((v) => !v) }}
            >
              <KeyRound className="h-3.5 w-3.5" />
              AI accounts ({contenderStatuses.filter((c) => c.ready).length} of 3)
            </Button>
            <Button variant="ghost" size="icon-xs" onClick={() => loadStatus(true)} title="Refresh AI Status">
              <RefreshCw className="h-3.5 w-3.5" />
            </Button>
          </div>
        </div>

        {/* Linked LLMs Panel (Auto-shown whenever Claude or ChatGPT needs linking; collapsible anytime) */}
        {showKeys && (
          <div className="rounded-[12px] border border-[var(--border)] bg-[var(--surface)] p-4 space-y-3">
            <div className="flex items-center justify-between gap-2 flex-wrap">
              <div>
                <div className="text-[13px] font-semibold text-[var(--ink)]">
                  AI accounts ({contenderStatuses.filter((c) => c.ready).length} of 3 connected)
                </div>
                <div className="text-[13px] text-[var(--ink-secondary)]">
                  Sign in with your Claude or ChatGPT plan at no extra cost, or paste a key. Each one you connect writes titles too.
                </div>
              </div>
              <div className="flex items-center gap-2">
                <Button variant="secondary" size="xs" disabled={testingConns} onClick={() => handleTestConnections()}>
                  {testingConns ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Zap className="h-3.5 w-3.5" />}
                  {testingConns ? 'Testing…' : 'Test all three'}
                </Button>
                <Button variant="ghost" size="xs" onClick={() => { setUserToggledKeys(true); setShowKeys(false) }}>Hide</Button>
              </div>
            </div>

            <div className="grid grid-cols-1 xl:grid-cols-3 gap-3 text-[13px]">
              {/* Claude */}
              {(() => {
                const st = contenderStatuses.find((c) => c.id === 'claude') || {}
                const tr = connTests.claude
                return (
                  <div className={cn('rounded-[9px] border bg-[var(--surface-subtle)] p-3 space-y-2', 'border-[var(--border)]')}>
                    <div className="flex items-center justify-between gap-2">
                      <span className="flex items-center gap-1.5 font-semibold text-[var(--ink)]">
                        <span className="h-2 w-2 rounded-full bg-amber-500" /> Claude
                      </span>
                      <Tag tone={st.ready ? 'ok' : 'warn'}>{st.badge || 'Sign in needed'}</Tag>
                    </div>
                    <div className="text-[12px] text-[var(--ink-secondary)]">{st.detail || 'Sign in with your Claude plan, or paste a key.'}</div>
                    <Button variant={st.ready ? 'secondary' : 'primary'} size="xs" className="w-full" onClick={() => handleOpenCliLogin('claude_login')}>
                      <Terminal className="h-3.5 w-3.5" /> {st.ready ? 'Sign in again' : 'Sign in with your Claude plan'}
                    </Button>
                    <Input
                      type="password"
                      value={keyDrafts.title_lab_anthropic_api_key}
                      onChange={(e) => setKeyDrafts({ ...keyDrafts, title_lab_anthropic_api_key: e.target.value })}
                      placeholder={keysSet.claude ? 'Key saved. Type to replace it.' : 'Or paste a key'}
                      className="h-7 text-[13px] font-mono-ui"
                    />
                    {tr && (
                      <div className={cn('text-[12px] font-mono-ui', tr.ok ? 'text-emerald-500' : 'text-amber-500')}>
                        {tr.ok ? `✓ ${tr.message} (${tr.elapsed_sec}s)` : `✗ ${tr.message}`}
                      </div>
                    )}
                  </div>
                )
              })()}

              {/* Gemini */}
              {(() => {
                const st = contenderStatuses.find((c) => c.id === 'gemini') || {}
                const tr = connTests.gemini
                return (
                  <div className={cn('rounded-[9px] border bg-[var(--surface-subtle)] p-3 space-y-2', 'border-[var(--border)]')}>
                    <div className="flex items-center justify-between gap-2">
                      <span className="flex items-center gap-1.5 font-semibold text-[var(--ink)]">
                        <span className="h-2 w-2 rounded-full bg-sky-500" /> Gemini
                      </span>
                      <Tag tone={st.ready ? 'ok' : 'warn'}>{st.badge || 'Connected'}</Tag>
                    </div>
                    <div className="text-[12px] text-[var(--ink-secondary)]">
                      {st.detail || 'Uses your saved Gemini key, or the free Antigravity app.'}
                    </div>
                    <Button variant="secondary" size="xs" className="w-full" disabled={testingConns} onClick={() => handleTestConnections('gemini')}>
                      <Zap className="h-3.5 w-3.5" /> Test Gemini
                    </Button>
                    <Input
                      type="password"
                      value={keyDrafts.title_lab_gemini_api_key}
                      onChange={(e) => setKeyDrafts({ ...keyDrafts, title_lab_gemini_api_key: e.target.value })}
                      placeholder={keysSet.gemini ? 'Key saved. Type to replace it.' : 'Or paste a key'}
                      className="h-7 text-[13px] font-mono-ui"
                    />
                    {tr && (
                      <div className={cn('text-[12px] font-mono-ui', tr.ok ? 'text-emerald-500' : 'text-amber-500')}>
                        {tr.ok ? `✓ ${tr.message} (${tr.elapsed_sec}s)` : `✗ ${tr.message}`}
                      </div>
                    )}
                  </div>
                )
              })()}

              {/* ChatGPT */}
              {(() => {
                const st = contenderStatuses.find((c) => c.id === 'openai') || {}
                const tr = connTests.openai
                return (
                  <div className={cn('rounded-[9px] border bg-[var(--surface-subtle)] p-3 space-y-2', 'border-[var(--border)]')}>
                    <div className="flex items-center justify-between gap-2">
                      <span className="flex items-center gap-1.5 font-semibold text-[var(--ink)]">
                        <span className="h-2 w-2 rounded-full bg-emerald-500" /> ChatGPT
                      </span>
                      <Tag tone={st.ready ? 'ok' : 'warn'}>{st.badge || 'Not connected'}</Tag>
                    </div>
                    <div className="text-[12px] text-[var(--ink-secondary)]">{st.detail || 'Sign in with your ChatGPT plan, or paste a key.'}</div>
                    <Button variant={st.ready ? 'secondary' : 'primary'} size="xs" className="w-full" onClick={() => handleOpenCliLogin(st.auth_action || 'openai_setup')}>
                      <Terminal className="h-3.5 w-3.5 shrink-0" />
                      <span className="truncate">{st.ready ? 'Sign in again' : 'Sign in with your ChatGPT plan'}</span>
                    </Button>
                    <Input
                      type="password"
                      value={keyDrafts.title_lab_openai_api_key}
                      onChange={(e) => setKeyDrafts({ ...keyDrafts, title_lab_openai_api_key: e.target.value })}
                      placeholder={keysSet.openai ? 'Key saved. Type to replace it.' : 'Or paste a key'}
                      className="h-7 text-[13px] font-mono-ui"
                    />
                    {tr && (
                      <div className={cn('text-[12px] font-mono-ui', tr.ok ? 'text-emerald-500' : 'text-amber-500')}>
                        {tr.ok ? `✓ ${tr.message} (${tr.elapsed_sec}s)` : `✗ ${tr.message}`}
                      </div>
                    )}
                  </div>
                )
              })()}
            </div>

            <div className="flex items-center justify-between gap-2 pt-1">
              <span className="text-[12px] text-[var(--ink-muted)]">
                After you sign in, choose <strong>Test all three</strong>. These are in <strong>Settings</strong> too.
              </span>
              <Button variant="primary" size="xs" disabled={savingKeys} onClick={handleSaveKeys}>
                {savingKeys ? 'Saving…' : 'Save keys'}
              </Button>
            </div>
          </div>
        )}

        {/* Recent Races Drawer */}
        {showHistory && recentRaces.length > 0 && (
          <div className="rounded-[10px] border border-[var(--border)] bg-[var(--surface)] p-3 space-y-2">
            <div className="flex items-center justify-between gap-2 flex-wrap px-1">
              <span className="text-[12px] font-semibold  text-[var(--ink-muted)]">Recent titles</span>
              {Object.keys(philosophyStats || {}).length > 0 && (
                <div className="flex items-center gap-1.5 flex-wrap">
                  {Object.values(philosophyStats).map((ps) => (
                    <span key={ps.id} className="font-mono-ui text-[12px] px-2 py-0.5 rounded-full border border-[var(--border)] bg-[var(--surface-subtle)] text-[var(--ink-secondary)]">
                      {ps.label}: {ps.wins} won / {ps.races} run{ps.races === 1 ? '' : 's'}
                    </span>
                  ))}
                </div>
              )}
            </div>
            <div className="grid grid-cols-1 md:grid-cols-2 gap-1.5 max-h-[200px] overflow-y-auto">
              {recentRaces.map((r) => (
                <button
                  key={r.id}
                  type="button"
                  onClick={() => handleLoadPastRace(r.id)}
                  className="text-left rounded-[7px] border border-[var(--border)] px-3 py-2 hover:bg-[var(--surface-hover)] transition-colors cursor-pointer"
                >
                  <div className="flex items-center justify-between gap-2">
                    <div className="flex items-center gap-1.5 min-w-0">
                      <span className="font-mono-ui text-[12px] font-semibold text-[var(--ink)]">{r.ticker || 'MACRO'}</span>
                      {r.philosophy_label && (
                        <span className={cn(
                          'font-mono-ui text-[11px] px-1.5 py-0.2 rounded border',
                          (r.philosophy_id || '').startsWith('expanded')
                            ? 'border-indigo-400/40 bg-indigo-500/12 text-indigo-300'
                            : 'border-[var(--border)] bg-[var(--surface-subtle)] text-[var(--ink-muted)]'
                        )}>
                          {r.philosophy_label}
                        </span>
                      )}
                    </div>
                    {r.winner_contender && (
                      <Tag tone={r.winner_contender === 'manual' ? 'warn' : 'ok'}>
                        Won: {contenderAccent(r.winner_contender).short}
                      </Tag>
                    )}
                  </div>
                  <div className="text-[13px] text-[var(--ink-secondary)] truncate mt-0.5">{r.winner_title || r.topic}</div>
                  {r.did && (
                    <div className="mt-1 text-[12px] tabular-nums text-[var(--ink-secondary)]" title={r.did.title}>
                      {r.did.times ? <><b className={cn('font-semibold', r.did.times >= 1.1 ? 'text-[var(--ok)]' : r.did.times <= 0.9 ? 'text-[var(--warn)]' : 'text-[var(--ink)]')}>{r.did.times.toFixed(1)}x</b> your usual clicks, {r.did.ctr.toFixed(1)}% clicked</> : 'Clicks come with your next export'}
                    </div>
                  )}
                </button>
              ))}
            </div>
          </div>
        )}

        {/* Recent Videos Card Selector (Standalone Mode — Auto-Hides Published/Archived by Default!) */}
        {!embedded && (roughcutJobs.length > 0 || projects.length > 0) && (() => {
          const matchesStage = (st) => {
            const s = (st || 'editing').toLowerCase()
            if (stageFilter === 'all') return true
            if (stageFilter === 'published') return s === 'published' || s === 'scheduled'
            if (stageFilter === 'archived') return s === 'archived'
            return s !== 'published' && s !== 'scheduled' && s !== 'archived'
          }
          const visRoughcuts = roughcutJobs.filter((j) => matchesStage(j.stage))
          const visProjects = projects.filter((p) => matchesStage(p.stage || p.status))
          const activeRcCount = roughcutJobs.filter((j) => j.stage !== 'published' && j.stage !== 'scheduled' && j.stage !== 'archived').length
          const pubRcCount = roughcutJobs.filter((j) => j.stage === 'published' || j.stage === 'scheduled').length
          const archRcCount = roughcutJobs.filter((j) => j.stage === 'archived').length
          return (
          <div className="rounded-[12px] border border-[var(--border)] bg-[var(--surface)] p-4 space-y-3">
            <div className="flex items-center justify-between gap-3 flex-wrap">
              <div className="flex items-center gap-2 flex-wrap">
                <span className="text-[13px] font-semibold text-[var(--ink)]">Pick a video</span>
                {/* Stage Filter Pills */}
                <div className="inline-flex rounded-[7px] border border-[var(--border)] bg-[var(--surface-subtle)] p-0.5 text-[12px]">
                  {[
                    ['active', `Active (${activeRcCount})`],
                    ['published', `Published (${pubRcCount})`],
                    ['archived', `Archived (${archRcCount})`],
                    ['all', 'All'],
                  ].map(([k, lbl]) => (
                    <button
                      key={k}
                      type="button"
                      onClick={() => setStageFilter(k)}
                      className={cn(
                        'px-2 py-0.5 rounded-[7px] cursor-pointer transition-colors',
                        stageFilter === k ? 'bg-[var(--surface)] text-[var(--ink)] font-medium shadow-2xs' : 'text-[var(--ink-muted)] hover:text-[var(--ink)]'
                      )}
                    >
                      {lbl}
                    </button>
                  ))}
                </div>
              </div>
              <div className="inline-flex rounded-[8px] border border-[var(--border)] bg-[var(--surface-subtle)] p-0.5 text-[13px]">
                <button
                  type="button"
                  onClick={() => setPickerTab('roughcut')}
                  className={cn(
                    'flex items-center gap-1.5 px-2.5 py-1 rounded-[7px] cursor-pointer transition-colors',
                    pickerTab === 'roughcut' ? 'bg-[var(--surface)] text-[var(--ink)] font-medium shadow-2xs' : 'text-[var(--ink-secondary)] hover:text-[var(--ink)]'
                  )}
                >
                  <Scissors className="h-3 w-3" />
                  Rough cuts ({visRoughcuts.length})
                </button>
                <button
                  type="button"
                  onClick={() => setPickerTab('producer')}
                  className={cn(
                    'flex items-center gap-1.5 px-2.5 py-1 rounded-[7px] cursor-pointer transition-colors',
                    pickerTab === 'producer' ? 'bg-[var(--surface)] text-[var(--ink)] font-medium shadow-2xs' : 'text-[var(--ink-secondary)] hover:text-[var(--ink)]'
                  )}
                >
                  <Clapperboard className="h-3 w-3" />
                  Videos ({visProjects.length})
                </button>
              </div>
            </div>

            {pickerTab === 'roughcut' ? (
              visRoughcuts.length > 0 ? (
                <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 gap-2.5">
                  {visRoughcuts.map((j) => {
                    const isSelected = activeRoughcutId === j.id
                    const isLoading = loadingSourceId === j.id
                    return (
                      <div
                        key={j.id}
                        role="button"
                        tabIndex={0}
                        onClick={() => handleLoadSource('roughcut', j.id)}
                        onKeyDown={(e) => { if (e.key === 'Enter') handleLoadSource('roughcut', j.id) }}
                        className={cn(
                          'group text-left rounded-[9px] border p-3 space-y-1.5 cursor-pointer transition-all',
                          isSelected
                            ? 'border-[var(--ink)] bg-[var(--surface-active)] ring-1 ring-[var(--ink)]/25'
                            : 'border-[var(--border)] bg-[var(--surface-subtle)] hover:bg-[var(--surface-hover)] hover:border-[var(--border-strong)]'
                        )}
                      >
                        <div className="flex items-center justify-between gap-1.5">
                          <div className="flex items-center gap-1.5 min-w-0">
                            <Tag tone={j.strategy_code === 'hide_ticker_wrapper' ? 'danger' : j.strategy_code === 'solo_ticker' ? 'ok' : 'warn'}>
                              {j.ticker || 'MACRO'}
                            </Tag>
                            <span className="text-[12px] capitalize px-1 py-0.5 rounded bg-[var(--surface)] border border-[var(--border)] text-[var(--ink-muted)]">
                              {(j.stage || 'editing').replace(/_/g, ' ')}
                            </span>
                            {j.runtime_min > 0 && (
                              <span className="font-mono-ui text-[12px] text-[var(--ink-muted)]">{j.runtime_min}m</span>
                            )}
                          </div>
                          <div className="flex items-center gap-1 shrink-0" onClick={(e) => e.stopPropagation()}>
                            {j.stage !== 'published' && (
                              <button
                                type="button"
                                onClick={() => handleUpdateVideoStage('roughcut', j.id, 'published')}
                                title="Mark Published (hide from active Title Lab)"
                                className="h-5 w-5 inline-flex items-center justify-center rounded hover:bg-[var(--surface-hover)] text-[var(--ink-muted)] hover:text-[var(--ink)] cursor-pointer"
                              >
                                <Check className="h-3 w-3" />
                              </button>
                            )}
                            {j.stage !== 'archived' && (
                              <button
                                type="button"
                                onClick={() => handleUpdateVideoStage('roughcut', j.id, 'archived')}
                                title="Archive (hide old/test recording)"
                                className="h-5 w-5 inline-flex items-center justify-center rounded hover:bg-[var(--surface-hover)] text-[var(--ink-muted)] hover:text-[var(--ink)] cursor-pointer"
                              >
                                <Archive className="h-3 w-3" />
                              </button>
                            )}
                            {isLoading && <Loader2 className="h-3.5 w-3.5 animate-spin text-[var(--ink-muted)]" />}
                          </div>
                        </div>
                        <div className="text-[13px] font-medium text-[var(--ink)] truncate" title={j.filename}>
                          {j.filename}
                        </div>
                        {j.hook_preview && (
                          <div className="text-[12px] text-[var(--ink-secondary)] line-clamp-2 leading-snug">
                            “{j.hook_preview}”
                          </div>
                        )}
                      </div>
                    )
                  })}
                </div>
              ) : (
                <div className="text-[13px] text-[var(--ink-muted)] py-2 flex items-center justify-between gap-2 flex-wrap">
                  <span>
                    {stageFilter === 'active'
                      ? 'All Rough Cut videos are Published or Archived! Type a fresh video topic below or switch filter to Published.'
                      : `No ${stageFilter} Rough Cut videos found.`}
                  </span>
                  {stageFilter === 'active' && pubRcCount > 0 && (
                    <Button variant="ghost" size="xs" onClick={() => setStageFilter('published')}>View Published ({pubRcCount})</Button>
                  )}
                </div>
              )
            ) : (
              visProjects.length > 0 ? (
                <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 gap-2.5">
                  {visProjects.map((p) => {
                    const isSelected = activeProjectId === p.id && !activeRoughcutId
                    const isLoading = loadingSourceId === p.id
                    return (
                      <div
                        key={p.id}
                        role="button"
                        tabIndex={0}
                        onClick={() => handleLoadSource('project', p.id)}
                        onKeyDown={(e) => { if (e.key === 'Enter') handleLoadSource('project', p.id) }}
                        className={cn(
                          'text-left rounded-[9px] border p-3 space-y-1.5 cursor-pointer transition-all',
                          isSelected
                            ? 'border-[var(--ink)] bg-[var(--surface-active)] ring-1 ring-[var(--ink)]/25'
                            : 'border-[var(--border)] bg-[var(--surface-subtle)] hover:bg-[var(--surface-hover)] hover:border-[var(--border-strong)]'
                        )}
                      >
                        <div className="flex items-center justify-between gap-2">
                          <div className="flex items-center gap-1.5">
                            <Tag tone="info">{realTicker(p.ticker) || 'No ticker'}</Tag>
                            <span className="text-[12px] capitalize text-[var(--ink-muted)]">
                              {(p.stage || p.status || 'idea').replace(/_/g, ' ')}
                            </span>
                          </div>
                          <div className="flex items-center gap-1" onClick={(e) => e.stopPropagation()}>
                            {p.stage !== 'published' && (
                              <button
                                type="button"
                                onClick={() => handleUpdateVideoStage('project', p.id, 'published')}
                                title="Mark Published"
                                className="h-5 w-5 inline-flex items-center justify-center rounded hover:bg-[var(--surface-hover)] text-[var(--ink-muted)] hover:text-[var(--ink)] cursor-pointer"
                              >
                                <Check className="h-3 w-3" />
                              </button>
                            )}
                            {isLoading && <Loader2 className="h-3.5 w-3.5 animate-spin text-[var(--ink-muted)]" />}
                          </div>
                        </div>
                        <div className="text-[13px] font-medium text-[var(--ink)] line-clamp-2 leading-snug">
                          {p.title || p.ticker || 'Untitled Video'}
                        </div>
                      </div>
                    )
                  })}
                </div>
              ) : (
                <div className="text-[13px] text-[var(--ink-muted)] py-2">
                  No {stageFilter === 'active' ? 'active' : stageFilter} Producer cards right now.
                </div>
              )
            )}
          </div>
          )
        })()}

        {/* Video Input & Live Channel Analytics Triage Panel */}
        <div className="rounded-[12px] border border-[var(--border)] bg-[var(--surface)] p-4 space-y-3.5">
          {sourceLabel && !embedded && (
            <div className="flex items-center justify-between gap-2 pb-2 border-b border-[var(--border)] text-[13px]">
              <div className="flex items-center gap-2 flex-wrap">
                <Tag tone="ok">Loaded: {sourceLabel}</Tag>
                {runtimeMin > 0 && <span className="font-mono-ui text-[var(--ink-muted)]">{runtimeMin}m edited cut</span>}
                {hookExcerpt && <span className="text-emerald-600 dark:text-emerald-400">✓ Spoken Hook</span>}
                {scriptExcerpt && <span className="text-emerald-600 dark:text-emerald-400">✓ Full Cut Arc ({scriptExcerpt.length.toLocaleString()} ch)</span>}
              </div>
              <button
                type="button"
                onClick={() => { setActiveRoughcutId(''); setActiveProjectId(''); setSourceLabel(''); setHookExcerpt(''); setScriptExcerpt(''); setRuntimeMin(0) }}
                className="text-[12px] text-[var(--ink-muted)] hover:text-[var(--ink)] cursor-pointer"
              >
                Clear Video
              </button>
            </div>
          )}

          {/* Core Brief Inputs */}
          <div className="grid grid-cols-1 md:grid-cols-[140px_1fr_240px] gap-2.5">
            <div>
              <label className="block text-[12px] text-[var(--ink-muted)] mb-1">Ticker</label>
              <Input
                value={ticker}
                onChange={(e) => setTicker(e.target.value.toUpperCase())}
                placeholder="SOFI, NVDA, META…"
                className="font-mono-ui text-[13px] uppercase"
              />
            </div>
            <div>
              <label className="flex items-center justify-between gap-1 text-[12px] text-[var(--ink-muted)] mb-1">
                <span>Topic (optional)</span>
                {(hookExcerpt || scriptExcerpt) && (
                  <span className="text-[12px] text-emerald-600 dark:text-emerald-400">Leave blank to use the script</span>
                )}
              </label>
              <Input
                value={topic}
                onChange={(e) => setTopic(e.target.value)}
                placeholder={(hookExcerpt || scriptExcerpt) ? 'Leave blank to use your script' : 'What the video is about'}
                className="text-[13px]"
              />
            </div>
            <div>
              <label className="block text-[12px] text-[var(--ink-muted)] mb-1">Angle (optional)</label>
              <Input
                value={angleHint}
                onChange={(e) => setAngleHint(e.target.value)}
                placeholder="e.g. Mention I bought $50K"
                className="text-[13px]"
              />
              <div className="mt-1.5 flex items-center gap-1 flex-wrap">
                {[
                  ['Open Split', 'Make an ultra-tight ambiguous title (24-40 chars) that withholds the specific catalyst so the Thumbnail finishes the story (e.g. "Nebius Investors Are WRONG..." + Thumb "DILUTION FEARS")'],
                  ['Contradiction Twist', 'Use the Contradiction Hook: pair an extreme positive/milestone with an unexpected negative or refusal so viewers immediately ask "Wait, why?!" (keep <= 50 chars for mobile, e.g. "Record $20B Backlog — So Why Is Nobody Buying?")'],
                  ['Sentiment ?!', 'Challenge investor sentiment with a sharp emotional premise question (?!) without giving away the answer (e.g. "Nebius Dilution Panic MISGUIDED?!")'],
                  ['WILL / HOW / WHEN', 'Pose an open-ended forward mechanism loop using WILL, WHEN, HOW, or WHY (e.g. "WILL Nebius Dilute Again...")'],
                  ['My Move / Fear', 'Lead with either my personal investor move ("What I am Doing With My Position WHEN...") OR a raw news/fear callout ("...?! NOT GOOD")'],
                ].map(([lbl, steer]) => {
                  const active = angleHint === steer
                  return (
                    <button
                      key={lbl}
                      type="button"
                      onClick={() => setAngleHint(active ? '' : steer)}
                      className={cn(
                        'rounded-full border px-2 py-0.5 text-[12px] cursor-pointer transition-colors',
                        active
                          ? 'border-[var(--ink-secondary)] bg-[var(--surface-active)] text-[var(--ink)] font-medium'
                          : 'border-[var(--border)] bg-[var(--surface-subtle)] text-[var(--ink-muted)] hover:text-[var(--ink)]'
                      )}
                    >
                      + {lbl}
                    </button>
                  )
                })}
              </div>
            </div>
          </div>

          {/* Spoken Opening Hook (Auto-pulled from Rough Cut / Script) */}
          {(hookExcerpt || !embedded) && (
            <div>
              <label className="block text-[12px] text-[var(--ink-muted)] mb-1">
                Your opening (about the first 60 seconds)
              </label>
              <Textarea
                rows={2}
                value={hookExcerpt}
                onChange={(e) => setHookExcerpt(e.target.value)}
                placeholder="Pick a video above to fill this in, or paste it here"
                className="text-[13px]"
              />
            </div>
          )}

          {/* Collapsible Full Edited Script / Narrative Arc */}
          <div>
            <button
              type="button"
              onClick={() => setShowScript((v) => !v)}
              className="flex items-center gap-1.5 text-[13px] text-[var(--ink-secondary)] hover:text-[var(--ink)] cursor-pointer"
            >
              {showScript ? <ChevronUp className="h-3.5 w-3.5" /> : <ChevronDown className="h-3.5 w-3.5" />}
              <span>
                {scriptExcerpt
                  ? 'Script attached'
                  : 'Add the script (optional)'}
              </span>
            </button>
            {showScript && (
              <Textarea
                rows={5}
                value={scriptExcerpt}
                onChange={(e) => setScriptExcerpt(e.target.value)}
                placeholder="Opening, middle numbers, and closing verdict …"
                className="mt-2 text-[13px]"
              />
            )}
          </div>

          {/* Live Analytics Ticker Strategy Banner */}
          {ti && (
            <div className="rounded-[9px] border border-[var(--border)] bg-[var(--surface-subtle)] px-3.5 py-2.5 space-y-1.5">
              <div className="flex items-center justify-between gap-2 flex-wrap">
                <div className="flex items-center gap-2 flex-wrap">
                  <Tag tone={ti.strategy_code === 'hide_ticker_wrapper' ? 'danger' : ti.strategy_code === 'solo_ticker' ? 'ok' : 'warn'}>
                    {ti.tier}
                  </Tag>
                  <span className="text-[13px] font-semibold text-[var(--ink)]">{ti.headline_rule}</span>
                </div>
                {th && th.all_time_count > 0 && (
                  <button
                    type="button"
                    onClick={() => setShowPastTitles((v) => !v)}
                    className="font-mono-ui text-[12px] text-[var(--ink-secondary)] hover:text-[var(--ink)] cursor-pointer"
                  >
                    {th.ticker} History: {th.avg_views.toLocaleString()} avg views · {th.avg_ctr}% click rate ({th.all_time_count} vids) {showPastTitles ? '▲' : '▼'}
                  </button>
                )}
              </div>
              <p className="text-[13px] text-[var(--ink-secondary)] leading-relaxed">{ti.guidance}</p>
              {showPastTitles && (th?.top_titles || []).length > 0 && (
                <div className="pt-1.5 mt-1 border-t border-[var(--border)] space-y-1">
                  <div className="text-[12px] font-semibold  text-[var(--ink-muted)]">
                    Your Past Top Titles for {th.ticker}
                  </div>
                  {th.top_titles.map((pt, idx) => (
                    <div key={idx} className="flex items-center justify-between gap-2 text-[13px]">
                      <span className="text-[var(--ink)] truncate">{pt.title}</span>
                      <span className="font-mono-ui text-[12px] text-[var(--ink-muted)] shrink-0">
                        {pt.views.toLocaleString()} views · {pt.ctr}% click rate
                      </span>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}

          <TitleResults ticker={th?.ticker || ticker} extra={fromResults} onExtra={(on) => { setFromResults(on); localStorage.setItem('titles.fromResults', on ? 'on' : 'off'); setShowPromptPreview(false) }} />
          <CompanyName ticker={th?.ticker || ticker} company={company} onCompany={setCompany} on={withName} onOn={(on) => { setWithName(on); localStorage.setItem('titles.companyName', on ? 'on' : 'off'); setShowPromptPreview(false) }} />

          {/* Title Philosophy Playbook Selector (Default: Expanded Playbook v1.0 · Fallback: Concise) */}
          {philosophies.length > 0 && (() => {
            const activePhil = philosophies.find((p) => p.id === philosophyId) || philosophies[0]
            return (
              <div className="flex items-center justify-between gap-3 flex-wrap rounded-[9px] border border-[var(--border)] bg-[var(--surface-subtle)] px-3 py-2">
                <div className="flex items-center gap-2.5 min-w-0 flex-wrap">
                  <span className="text-[12px] font-semibold  text-[var(--ink-muted)] shrink-0">
                    Title style
                  </span>
                  <select
                    value={activePhil?.id || ''}
                    onChange={(e) => { setPhilosophyId(e.target.value); setShowPromptPreview(false) }}
                    className="h-7 rounded-[6px] border border-[var(--border-strong)] bg-[var(--surface)] px-2.5 text-[13px] font-medium text-[var(--ink)] outline-none cursor-pointer"
                    title="Choose which Tevis Title Philosophy playbook governs this race"
                  >
                    {philosophies.map((ph) => (
                      <option key={ph.id} value={ph.id}>
                        {ph.label}{ph.is_default ? ' (Default)' : ''}
                      </option>
                    ))}
                  </select>
                </div>
                {activePhil?.description && (
                  <span className="text-[12px] text-[var(--ink-muted)] truncate max-w-[460px]">
                    {activePhil.description}
                  </span>
                )}
              </div>
            )
          })()}

          {/* Contender Toggles + Race CTA */}
          <div className="flex items-center justify-between gap-3 flex-wrap pt-1">
            <div className="flex items-center gap-2 flex-wrap">
              {(contenderStatuses.length ? contenderStatuses : [
                { id: 'claude', name: 'Claude', ready: true, badge: '' },
                { id: 'gemini', name: 'Gemini', ready: true, badge: '' },
                { id: 'openai', name: 'ChatGPT', ready: false, badge: 'Not connected' },
              ]).map((cs) => {
                const active = !!selectedContenders[cs.id]
                const acc = contenderAccent(cs.id)
                return (
                  <button
                    key={cs.id}
                    type="button"
                    onClick={() => setSelectedContenders((p) => ({ ...p, [cs.id]: !p[cs.id] }))}
                    className={cn(
                      'flex items-center gap-2 rounded-[7px] border px-2.5 py-1.5 text-[13px] cursor-pointer transition-all',
                      active
                        ? 'border-[var(--ink)] bg-[var(--surface-active)] text-[var(--ink)] font-medium'
                        : 'border-[var(--border)] bg-[var(--surface-subtle)] text-[var(--ink-muted)] opacity-70'
                    )}
                  >
                    <span className={cn('h-2 w-2 rounded-full', acc.dot)} />
                    <span>{cs.name}</span>
                    <span className="font-mono-ui text-[12px] text-[var(--ink-muted)]">{cs.badge}</span>
                  </button>
                )
              })}
            </div>

            <div className="flex items-center gap-2">
              <Button variant="ghost" size="xs" onClick={handlePreviewPrompt} title="Inspect full analytics + hook + script prompt sent to AIs">
                <Eye className="h-3.5 w-3.5" />
                {showPromptPreview ? 'Hide prompt' : 'See the prompt'}
              </Button>
              {anyOkLane && (
                <Button variant="secondary" size="sm" disabled={synthesizing || racing} onClick={handleSynthesize}>
                  {synthesizing ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Wand2 className="h-3.5 w-3.5" />}
                  {synthesizing ? 'Combining…' : 'Combine the best'}
                </Button>
              )}
              <Button variant="primary" size="sm" disabled={racing} onClick={() => handleRace()}>
                {racing ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Zap className="h-3.5 w-3.5" />}
                {racing ? 'Writing titles…' : 'Get titles'}
              </Button>
            </div>
          </div>

          {showPromptPreview && promptPreview && (
            <div className="rounded-[9px] border border-[var(--border)] bg-[var(--surface-subtle)] p-3 space-y-2">
              <div className="flex items-center justify-between gap-2">
                <span className="text-[12px] font-semibold  text-[var(--ink-muted)]">
                  What each AI is given ({promptPreview.length.toLocaleString()} chars)
                </span>
                <Button variant="secondary" size="xs" onClick={() => handleCopyText(promptPreview, 'Full analytics prompt copied!')}>
                  <Copy className="h-3 w-3" /> Copy prompt
                </Button>
              </div>
              <pre className="max-h-[260px] overflow-auto whitespace-pre-wrap font-mono-ui text-[12px] leading-relaxed text-[var(--ink-secondary)]">
                {promptPreview}
              </pre>
            </div>
          )}
        </div>

        {/* Synthesized Top 3 Ultimate Hybrid Winners Panel */}
        {synthesis && (synthesis.winners || []).length > 0 && (
          <div className="rounded-[12px] border border-[var(--border)] bg-[var(--surface)] p-4 space-y-3">
            <div className="flex items-center justify-between gap-3 flex-wrap">
              <div className="flex items-center gap-2">
                <Award className="h-4 w-4 text-amber-500" />
                <h2 className="text-[14px] font-semibold text-[var(--ink)]">The best three, combined</h2>
                <Tag tone="ok">{synthesis.synthesized_by}</Tag>
              </div>
              {synthesis.verdict_summary && (
                <p className="text-[13px] text-[var(--ink-secondary)] w-full">{synthesis.verdict_summary}</p>
              )}
            </div>

            <div className="grid grid-cols-1 lg:grid-cols-3 gap-3">
              {synthesis.winners.map((w, idx) => {
                const isWinner = winnerTitle === w.title
                return (
                  <div
                    key={idx}
                    className={cn(
                      'rounded-[10px] border bg-[var(--surface)] p-3.5 flex flex-col justify-between gap-2.5',
                      isWinner ? 'border-emerald-500 ring-1 ring-emerald-500/40' : 'border-[var(--border-strong)]'
                    )}
                  >
                    <div className="space-y-2">
                      <div className="flex items-center justify-between gap-2">
                        <span className="text-[12px] capitalize text-amber-600 dark:text-amber-400 font-semibold">
                          #{idx + 1} · {w.angle_type || 'Hybrid'} · {w.inspired_by}
                        </span>
                        <Tag tone={scoreTone(w.score)}>{w.score}/100 ({w.grade})</Tag>
                      </div>
                      <div className="text-[14px] font-semibold text-[var(--ink)] leading-snug">{w.title}</div>
                      <OnlyTicker title={w.title} company={shownCompany} />
                      {w.thumbnail_hook && (
                        <div className="text-[12px] font-mono-ui text-[var(--ink-muted)]">Thumb: {w.thumbnail_hook}</div>
                      )}
                      {w.why_winner && <div className="text-[13px] text-[var(--ink-secondary)]">{w.why_winner}</div>}
                      <div className="flex flex-wrap gap-1 pt-0.5">
                        {(w.checks || []).slice(0, 4).map((ck, ci) => (
                          <span key={ci} className={cn('text-[12px] px-1.5 py-0.5 rounded border', checkPillClass(ck.status))} title={ck.detail}>
                            {ck.label}
                          </span>
                        ))}
                      </div>
                    </div>
                    <div className="flex items-center gap-1.5 pt-2 border-t border-[var(--border)]">
                      <Button variant="secondary" size="xs" onClick={() => handleCopyText(w.title, 'Title copied!')}>
                        <Copy className="h-3 w-3" /> Copy
                      </Button>
                      <Button variant="ghost" size="xs" onClick={() => handleTweakTitle(w.title, w.thumbnail_hook || '', 'hybrid')}>
                        <PenLine className="h-3 w-3" /> Tweak
                      </Button>
                      <Button
                        variant={isWinner ? 'secondary' : 'primary'}
                        size="xs"
                        className="flex-1"
                        onClick={() => handlePickWinner(w, 'hybrid', !!(embedded && project))}
                      >
                        {isWinner ? <Check className="h-3 w-3" /> : <Trophy className="h-3 w-3" />}
                        {embedded && project ? (isWinner ? 'Added to the video' : 'Use this title') : (isWinner ? 'Picked' : 'Pick this one')}
                      </Button>
                    </div>
                  </div>
                )
              })}
            </div>
          </div>
        )}

        {/* Best pick Hero + Default-Closed Accordion for All Other Options */}
        {race && (race.contenders || []).length > 0 && (() => {
          // The extra titles get their own block, so these lists stay what the playbook made
          const lanes = race.contenders.map((c) => ({ ...c, titles: (c.titles || []).filter((t) => !isExtra(t)) }))
          const okLanes = lanes.filter((c) => c.status === 'ok' && (c.recommended_title || c.titles.length > 0))
          const runningLanes = race.contenders.filter((c) => c.status === 'running')
          // Pick the single #1 Top Recommended Title (preferring synthesis #1 if run, else highest-scoring LLM #1 pick)
          let topPick = null
          if (synthesis?.winners?.length) {
            const w0 = synthesis.winners[0]
            topPick = {
              item: w0,
              laneId: 'hybrid',
              sourceName: `Hybrid #1 (${synthesis.synthesized_by || 'AI'})`,
              dot: 'bg-violet-500',
            }
          } else if (okLanes.length > 0) {
            // Rank across each contender's top 2 picks (small +2 tiebreaker for the LLM's own #1 pick)
            // so the cleanest, cliché-free, highest-scoring Tevis-voice title wins Best pick!
            const ranked = okLanes
              .flatMap((lane) => {
                const list = (lane.titles || []).slice(0, 2)
                return list.map((item, idx) => ({
                  item,
                  laneId: lane.id,
                  sourceName: idx === 0 ? `${lane.name}'s #1 Pick` : `${lane.name}'s Pick #2`,
                  dot: contenderAccent(lane.id).dot,
                  effScore: Number(item?.score || 0) + (idx === 0 ? 2 : 0),
                }))
              })
              .filter((x) => x.item)
              .sort((a, b) => b.effScore - a.effScore)
            topPick = ranked[0] || null
          }
          const totalCandidates = okLanes.reduce((sum, l) => sum + (l.titles || []).length, 0)
          const otherCount = Math.max(0, totalCandidates - (topPick ? 1 : 0))
          const hasOnlyErrors = okLanes.length === 0 && runningLanes.length === 0
          const accordionOpen = showOtherOptions || hasOnlyErrors

          return (
          <div className="space-y-3">
            {/* Live Racing Banner when still running and no winner yet */}
            {runningLanes.length > 0 && !topPick && (
              <div className="rounded-[12px] border border-[var(--border)] bg-[var(--surface)] px-4 py-3.5 flex items-center gap-3 text-[13px] text-[var(--ink-secondary)]">
                <Loader2 className="h-4 w-4 animate-spin text-amber-400 shrink-0" />
                <span>Racing {runningLanes.map((l) => l.name).join(', ')} for your top Playbook-scored title…</span>
              </div>
            )}

            {/* SINGLE #1 TOP RECOMMENDATION HERO CARD */}
            {topPick && (() => {
              const rec = topPick.item
              const isWinner = winnerTitle === rec.title
              return (
                <div className={cn(
                  'rounded-[12px] border p-4 space-y-3',
                  isWinner
                    ? 'border-emerald-500/55 bg-emerald-500/[0.07]'
                    : 'border-[var(--border-strong)] bg-[var(--surface)]'
                )}>
                  <div className="flex items-center justify-between gap-2 flex-wrap">
                    <div className="flex items-center gap-2 flex-wrap">
                      <span className="inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[12px] font-bold  bg-[var(--surface-active)] text-[var(--ink)] border border-[var(--border-strong)]">
                        <Star className="h-3 w-3 fill-current" /> Best pick
                      </span>
                      <span className="inline-flex items-center gap-1.5 text-[13px] text-[var(--ink-secondary)]">
                        <span className={cn('h-2 w-2 rounded-full', topPick.dot)} />
                        {topPick.sourceName}
                      </span>
                      {race?.philosophy_label && (
                        <span className={cn(
                          'font-mono-ui text-[12px] px-1.5 py-0.5 rounded border',
                          (race.philosophy_id || '').startsWith('expanded')
                            ? 'border-indigo-400/40 bg-indigo-500/12 text-indigo-300'
                            : 'border-[var(--border)] bg-[var(--surface-subtle)] text-[var(--ink-muted)]'
                        )}>
                          {race.philosophy_label}
                        </span>
                      )}
                      {runningLanes.length > 0 && (
                        <span className="inline-flex items-center gap-1 font-mono-ui text-[12px] text-amber-400">
                          <Loader2 className="h-3 w-3 animate-spin" /> {runningLanes.length} still racing…
                        </span>
                      )}
                    </div>
                    <div className="flex items-center gap-2">
                      {rec.word_count ? (
                        <span className={cn(
                          'font-mono-ui text-[12px] px-1.5 py-0.5 rounded border',
                          rec.word_count >= 5 && rec.word_count <= 9
                            ? 'bg-emerald-500/10 border-emerald-500/30 text-emerald-300'
                            : rec.word_count >= 12
                              ? 'bg-amber-500/10 border-amber-500/30 text-amber-300'
                              : 'bg-[var(--surface-subtle)] border-[var(--border)] text-[var(--ink-muted)]'
                        )} title="2027 Finance outlier sweet spot: 6–9 words">
                          {rec.word_count}w
                        </span>
                      ) : null}
                      {rec.char_len && <span className="font-mono-ui text-[12px] text-[var(--ink-muted)]">{rec.char_len}ch</span>}
                      <Tag tone={scoreTone(rec.score)}>{rec.score}/100 ({rec.grade})</Tag>
                    </div>
                  </div>

                  <div className="text-[16px] font-semibold text-[var(--ink)] leading-snug">{rec.title}</div>
                  <OnlyTicker title={rec.title} company={shownCompany} />

                  {(rec.thumbnail_hook || rec.why_tevis || rec.why_winner) && (
                    <div className="space-y-1">
                      {rec.thumbnail_hook && (
                        <div className="inline-flex items-center gap-1.5 font-mono-ui text-[12px] px-2 py-0.5 rounded bg-[var(--surface-subtle)] border border-[var(--border)] text-amber-300">
                          Thumb Hook: {rec.thumbnail_hook}
                        </div>
                      )}
                      {(rec.why_tevis || rec.why_winner) && (
                        <p className="text-[13px] text-[var(--ink-secondary)] leading-relaxed">{rec.why_tevis || rec.why_winner}</p>
                      )}
                    </div>
                  )}

                  {(rec.checks || []).length > 0 && (
                    <div className="flex flex-wrap gap-1">
                      {rec.checks.map((ck, ci) => (
                        <span key={ci} className={cn('text-[12px] px-1.5 py-0.5 rounded border', checkPillClass(ck.status))} title={ck.detail}>
                          {ck.label}
                        </span>
                      ))}
                    </div>
                  )}

                  <div className="flex items-center justify-between gap-2 pt-2 border-t border-[var(--border)] flex-wrap">
                    <div className="flex items-center gap-1.5 flex-wrap">
                      <Button variant="secondary" size="xs" onClick={() => handleCopyText(rec.title, 'Copied title!')}>
                        <Copy className="h-3 w-3" /> Copy
                      </Button>
                      <Button
                        variant="ghost"
                        size="xs"
                        onClick={() => handleTweakTitle(rec.title, rec.thumbnail_hook || '', topPick.laneId)}
                      >
                        <PenLine className="h-3 w-3" /> Tweak
                      </Button>
                      {(race?.philosophy_id || '').startsWith('expanded') && !racing && (
                        <Button
                          variant="ghost"
                          size="xs"
                          onClick={() => handleRace('concise')}
                          title="Not loving these? Re-run this exact video using the pared-down Concise Philosophy"
                          className="text-[var(--ink)] hover:text-[var(--ink)]"
                        >
                          <RefreshCw className="h-3 w-3" /> Try shorter titles
                        </Button>
                      )}
                    </div>
                    <Button
                      variant={isWinner ? 'secondary' : 'primary'}
                      size="sm"
                      onClick={() => handlePickWinner(rec, topPick.laneId, !!(embedded && project))}
                    >
                      {isWinner ? <Check className="h-3.5 w-3.5" /> : <Trophy className="h-3.5 w-3.5" />}
                      {embedded && project ? (isWinner ? 'Added to the video' : 'Use this title') : (isWinner ? 'Picked' : 'Pick this one')}
                    </Button>
                  </div>
                </div>
              )
            })()}

            <ExtraTitles lanes={race.contenders} picked={winnerTitle} useLabel={embedded && project ? 'Use this title' : 'Pick this one'} usedLabel={embedded && project ? 'Added to the video' : 'Picked'}
              onPick={(t, id) => handlePickWinner(t, id, !!(embedded && project))} onCopy={(t) => handleCopyText(t, 'Copied title!')} onTweak={handleTweakTitle} />

            {/* DEFAULT-CLOSED ACCORDION FOR ALL OTHER OPTIONS */}
            <div className="rounded-[11px] border border-[var(--border)] bg-[var(--surface)] overflow-hidden">
              <button
                type="button"
                onClick={() => setShowOtherOptions((v) => !v)}
                className="w-full px-4 py-2.5 flex items-center justify-between gap-2 text-left hover:bg-[var(--surface-hover)] transition-colors cursor-pointer"
              >
                <div className="flex items-center gap-2 min-w-0">
                  <span className="text-[13px] font-semibold text-[var(--ink)]">
                    Other titles
                  </span>
                  <span className="font-mono-ui text-[12px] px-1.5 py-0.5 rounded bg-[var(--surface-subtle)] border border-[var(--border)] text-[var(--ink-muted)]">
                    {otherCount > 0 ? `${otherCount} more across ${okLanes.length} AI${okLanes.length === 1 ? '' : 's'}` : `${race.contenders.length} contender${race.contenders.length === 1 ? '' : 's'}`}
                  </span>
                </div>
                <span className="inline-flex items-center gap-1 text-[13px] text-[var(--ink-secondary)] shrink-0">
                  {accordionOpen ? 'Hide' : 'Show'}
                  {accordionOpen ? <ChevronUp className="h-4 w-4" /> : <ChevronDown className="h-4 w-4" />}
                </span>
              </button>

              {accordionOpen && (
                <div className="p-4 pt-3 border-t border-[var(--border)] space-y-4">
                  {/* Layout Switcher */}
                  {okLanes.length > 0 && (
                    <div className="flex items-center justify-between gap-2 flex-wrap">
                      <span className="text-[13px] text-[var(--ink-muted)]">Every title from each AI, with scores</span>
                      <div className="inline-flex rounded-[7px] border border-[var(--border)] bg-[var(--surface-subtle)] p-0.5 text-[12px]">
                        <button
                          type="button"
                          onClick={() => setResultsLayout('list')}
                          className={cn(
                            'flex items-center gap-1 px-2 py-0.5 rounded-[7px] cursor-pointer transition-colors',
                            resultsLayout === 'list' ? 'bg-[var(--surface)] text-[var(--ink)] font-medium' : 'text-[var(--ink-muted)]'
                          )}
                        >
                          <List className="h-3 w-3" /> List View
                        </button>
                        <button
                          type="button"
                          onClick={() => setResultsLayout('grid')}
                          className={cn(
                            'flex items-center gap-1 px-2 py-0.5 rounded-[7px] cursor-pointer transition-colors',
                            resultsLayout === 'grid' ? 'bg-[var(--surface)] text-[var(--ink)] font-medium' : 'text-[var(--ink-muted)]'
                          )}
                        >
                          <LayoutGrid className="h-3 w-3" /> Columns
                        </button>
                      </div>
                    </div>
                  )}

                  {/* Full Response Lists per LLM */}
                  <div className={cn(
                    resultsLayout === 'list'
                      ? 'space-y-4'
                      : cn('grid gap-4', race.contenders.length === 1 ? 'grid-cols-1' : race.contenders.length === 2 ? 'grid-cols-1 lg:grid-cols-2' : 'grid-cols-1 xl:grid-cols-3')
                  )}>
                    {lanes.map((lane) => {
                      const acc = contenderAccent(lane.id)
                      return (
                        <div key={lane.id} className={cn('rounded-[10px] border bg-[var(--surface)] flex flex-col overflow-hidden', acc.ring)}>
                          {/* Contender Header */}
                          <div className="px-4 py-2.5 border-b border-[var(--border)] bg-[var(--surface-subtle)] flex items-center justify-between gap-2">
                            <div className="min-w-0">
                              <div className="flex items-center gap-2">
                                <span className={cn('h-2.5 w-2.5 rounded-full shrink-0', acc.dot)} />
                                <span className="text-[13px] font-semibold text-[var(--ink)]">{lane.name}</span>
                                {lane.elapsed_sec > 0 && (
                                  <span className="font-mono-ui text-[12px] text-[var(--ink-muted)]">{lane.elapsed_sec}s</span>
                                )}
                              </div>
                              {lane.model_label && (
                                <div className="text-[12px] font-mono-ui text-[var(--ink-muted)] truncate mt-0.5">{lane.model_label}</div>
                              )}
                            </div>
                            {lane.status === 'ok' ? (
                              <div className="text-right shrink-0 flex items-center gap-2">
                                <span className="font-mono-ui text-[12px] text-[var(--ink-muted)]">Avg {lane.avg_score}</span>
                                <Tag tone={scoreTone(lane.top_score)}>Top {lane.top_score}/100</Tag>
                              </div>
                            ) : lane.status === 'running' ? (
                              <span className="inline-flex items-center gap-1.5 font-mono-ui text-[12px] text-amber-400">
                                <Loader2 className="h-3 w-3 animate-spin" /> Racing…
                              </span>
                            ) : (
                              <Tag tone="warn">{lane.status === 'needs_auth' ? 'Sign In Needed' : lane.status === 'needs_setup' ? 'Not Linked Yet' : 'Error'}</Tag>
                            )}
                          </div>

                          {/* Contender Body */}
                          {lane.status === 'running' ? (
                            <div className="p-4 flex items-center gap-2.5 text-[13px] text-[var(--ink-muted)]">
                              <Loader2 className="h-4 w-4 animate-spin text-amber-400 shrink-0" />
                              <span>{lane.name} is drafting 5 Playbook-scored titles from your video hook…</span>
                            </div>
                          ) : lane.status === 'ok' ? (
                            <div className="divide-y divide-[var(--border)] flex-1">
                              {lane.strategy_note && (
                                <div className="px-4 py-2 text-[13px] text-[var(--ink-secondary)] bg-[var(--surface-subtle)]/50 italic">
                                  Strategy: “{lane.strategy_note}”
                                </div>
                              )}
                              {(lane.titles || []).map((t, idx) => {
                                const isWinner = winnerTitle === t.title
                                const isRec = !!t.recommended || idx === 0
                                return (
                                  <div
                                    key={idx}
                                    className={cn(
                                      'px-4 py-3 space-y-2 transition-colors',
                                      isWinner
                                        ? 'bg-emerald-500/10'
                                        : isRec
                                          ? 'bg-amber-500/8'
                                          : 'hover:bg-[var(--surface-hover)]/60'
                                    )}
                                  >
                                    <div className="flex items-start justify-between gap-3">
                                      <div className="min-w-0 flex-1 space-y-1">
                                        <div className="flex items-center gap-2 flex-wrap">
                                          <span className="font-mono-ui text-[12px] font-semibold text-[var(--ink-muted)]">#{idx + 1}</span>
                                          {isRec && (
                                            <span className="inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-[12px] font-semibold  bg-[var(--surface-active)] text-[var(--ink)] border border-[var(--border-strong)]">
                                              <Star className="h-2.5 w-2.5 fill-current" /> Recommended
                                            </span>
                                          )}
                                          {t.thumbnail_hook && (
                                            <span className="font-mono-ui text-[12px] px-1.5 py-0.5 rounded bg-[var(--surface-subtle)] border border-[var(--border)] text-[var(--ink-muted)]">
                                              Thumb: {t.thumbnail_hook}
                                            </span>
                                          )}
                                          <span
                                            title={
                                              (t.char_len || 0) <= 50
                                                ? 'Mobile-safe length (<=50 chars — zero feed truncation)'
                                                : (t.char_len || 0) <= 62
                                                  ? 'Slightly long (51–62 chars — may trim last word on narrow mobile screens)'
                                                  : 'Over 62 chars — likely truncated on mobile feeds; tighten if possible'
                                            }
                                            className={cn(
                                              'font-mono-ui text-[12px] px-1.5 py-0.5 rounded border',
                                              (t.char_len || 0) <= 50
                                                ? 'bg-emerald-500/12 border-emerald-500/35 text-emerald-300'
                                                : (t.char_len || 0) <= 62
                                                  ? 'bg-amber-500/12 border-amber-500/35 text-amber-300'
                                                  : 'bg-red-500/12 border-red-500/35 text-red-300'
                                            )}
                                          >
                                            {t.char_len}ch {(t.char_len || 0) <= 50 ? '· Mobile OK' : (t.char_len || 0) <= 62 ? '· Tight' : '· Long'}
                                          </span>
                                          {(() => {
                                            const wc = t.word_count || (t.title || '').trim().split(/\s+/).filter(Boolean).length
                                            if (!wc) return null
                                            return (
                                              <span
                                                title="2027 Finance outlier word-count sweet spot: 6–9 words"
                                                className={cn(
                                                  'font-mono-ui text-[12px] px-1.5 py-0.5 rounded border',
                                                  wc >= 5 && wc <= 9
                                                    ? 'bg-emerald-500/10 border-emerald-500/30 text-emerald-300'
                                                    : wc >= 12
                                                      ? 'bg-amber-500/10 border-amber-500/30 text-amber-300'
                                                      : 'bg-[var(--surface-subtle)] border-[var(--border)] text-[var(--ink-muted)]'
                                                )}
                                              >
                                                {wc}w
                                              </span>
                                            )
                                          })()}
                                        </div>
                                        <div className={cn('text-[14px] leading-snug text-[var(--ink)]', isRec ? 'font-semibold' : 'font-medium')}>
                                          {t.title}
                                        </div>
                                        <OnlyTicker title={t.title} company={shownCompany} />
                                        {t.why_tevis && (
                                          <div className="text-[13px] text-[var(--ink-secondary)]">{t.why_tevis}</div>
                                        )}
                                      </div>
                                      <Tag tone={scoreTone(t.score)} className="shrink-0">{t.score}/100</Tag>
                                    </div>
                                    <div className="flex items-center justify-between gap-2 flex-wrap pt-0.5">
                                      <div className="flex flex-wrap gap-1">
                                        {(t.checks || []).map((ck, ci) => (
                                          <span key={ci} className={cn('text-[12px] px-1.5 py-0.5 rounded border', checkPillClass(ck.status))} title={ck.detail}>
                                            {ck.label}
                                          </span>
                                        ))}
                                      </div>
                                      <div className="flex items-center gap-1.5 shrink-0">
                                        <Button variant="ghost" size="xs" onClick={() => handleCopyText(t.title, 'Copied title!')}>
                                          <Copy className="h-3 w-3" /> Copy
                                        </Button>
                                        <Button
                                          variant="ghost"
                                          size="xs"
                                          onClick={() => handleTweakTitle(t.title, t.thumbnail_hook || '', lane.id)}
                                        >
                                          <PenLine className="h-3 w-3" /> Tweak
                                        </Button>
                                        <Button
                                          variant={isWinner ? 'secondary' : 'primary'}
                                          size="xs"
                                          onClick={() => handlePickWinner(t, lane.id, !!(embedded && project))}
                                        >
                                          {isWinner ? <Check className="h-3 w-3" /> : <Trophy className="h-3 w-3" />}
                                          {embedded && project ? (isWinner ? 'Applied' : 'Use Title') : (isWinner ? 'Winner' : 'Pick this one')}
                                        </Button>
                                      </div>
                                    </div>
                                  </div>
                                )
                              })}
                            </div>
                          ) : (
                            <div className="p-4 space-y-3 text-[13px] text-[var(--ink-secondary)]">
                              <p className="leading-relaxed">{lane.error}</p>
                              <div className="flex flex-wrap gap-2">
                                {lane.auth_action && (
                                  <Button variant="primary" size="xs" onClick={() => handleOpenCliLogin(lane.auth_action)}>
                                    <Terminal className="h-3.5 w-3.5" />
                                    {lane.auth_action === 'claude_login' ? 'Sign in with your Claude plan' : 'Install and sign in with your ChatGPT plan'}
                                  </Button>
                                )}
                                <Button variant="secondary" size="xs" onClick={() => { setUserToggledKeys(true); setShowKeys(true) }}>
                                  <KeyRound className="h-3.5 w-3.5" /> Add a key
                                </Button>
                                <Button
                                  variant="secondary"
                                  size="xs"
                                  onClick={() => handleCopyText(race.prompt || '', `Copied analytics prompt — paste into ${lane.name} app!`)}
                                >
                                  <Copy className="h-3.5 w-3.5" /> Copy Prompt
                                </Button>
                                <Button
                                  variant="secondary"
                                  size="xs"
                                  onClick={() => setPasteOpen((p) => ({ ...p, [lane.id]: !p[lane.id] }))}
                                >
                                  <ClipboardPaste className="h-3.5 w-3.5" /> Paste the reply
                                </Button>
                              </div>
                              {pasteOpen[lane.id] && (
                                <div className="space-y-2 pt-2 border-t border-[var(--border)]">
                                  <Textarea
                                    rows={4}
                                    value={pasteText[lane.id] || ''}
                                    onChange={(e) => setPasteText((p) => ({ ...p, [lane.id]: e.target.value }))}
                                    placeholder={`Paste JSON or bullet list from ${lane.name} here to score against your Playbook & join the race…`}
                                    className="text-[13px]"
                                  />
                                  <Button variant="primary" size="xs" onClick={() => handlePasteImport(lane.id)}>
                                    Add and score
                                  </Button>
                                </div>
                              )}
                            </div>
                          )}
                        </div>
                      )
                    })}
                  </div>
                </div>
              )}
            </div>
          </div>
          )
        })()}

        {/* Manual Title & Live Playbook Scorer (tracks Manual wins vs Claude / Gemini / ChatGPT / Hybrid) */}
        {(() => {
          const trimmedManual = customTitle.trim()
          const isManualWinner = Boolean(trimmedManual && winnerTitle === trimmedManual && winnerContender === 'manual')
          const isHybridWinner = Boolean(trimmedManual && winnerTitle === trimmedManual && winnerContender === 'hybrid')
          const charLen = trimmedManual.length
          return (
            <div
              ref={manualCardRef}
              className={cn(
                'rounded-[12px] border p-4 space-y-3 transition-all duration-300',
                tweakPulse
                  ? 'border-[var(--ink-secondary)] bg-[var(--surface-active)]'
                  : isManualWinner
                    ? 'border-rose-400/50 bg-rose-500/[0.06]'
                    : 'border-[var(--border)] bg-[var(--surface)]'
              )}
            >
              <div className="flex items-center justify-between gap-2 flex-wrap">
                <div className="flex items-center gap-2 flex-wrap">
                  <PenLine className={cn('h-3.5 w-3.5', tweakPulse ? 'text-amber-300' : 'text-rose-400')} />
                  <span className="text-[13px] font-semibold text-[var(--ink)]">
                    {customTweakedFrom && trimmedManual
                      ? `Tweaking ${contenderAccent(customTweakedFrom).short} Title`
                      : 'Write your own title'}
                  </span>
                  <span className="text-[13px] text-[var(--ink-muted)]">
                    {customTweakedFrom && trimmedManual
                      ? 'Edit it below. The score updates as you type.'
                      : 'Type your own title to see its score, then pick it.'}
                  </span>
                  {isManualWinner && (
                    <Tag tone="ok">Your title is picked</Tag>
                  )}
                </div>
                {trimmedManual && (
                  <div className="flex items-center gap-1.5 flex-wrap">
                    <button
                      type="button"
                      onClick={() => { setCustomTitle(''); setCustomHook(''); setCustomTweakedFrom(''); setCustomScore(null) }}
                      title="Clear title editor"
                      className="inline-flex items-center gap-0.5 text-[12px] text-[var(--ink-muted)] hover:text-[var(--ink)] px-1.5 py-0.5 rounded border border-[var(--border)] cursor-pointer"
                    >
                      <X className="h-3 w-3" /> Clear
                    </button>
                    <span
                      className={cn(
                        'font-mono-ui text-[12px] px-1.5 py-0.5 rounded border',
                        charLen <= 50
                          ? 'bg-emerald-500/12 border-emerald-500/35 text-emerald-300'
                          : charLen <= 62
                            ? 'bg-amber-500/12 border-amber-500/35 text-amber-300'
                            : 'bg-red-500/12 border-red-500/35 text-red-300'
                      )}
                    >
                      {charLen}ch {charLen <= 50 ? '· Mobile OK' : charLen <= 62 ? '· Tight' : '· Long'}
                    </span>
                    {(() => {
                      const wc = customTitle.trim().split(/\s+/).filter((w) => /[A-Za-z0-9]/.test(w)).length
                      return (
                        <span
                          title="2027 Finance outlier word-count sweet spot: 6–9 words"
                          className={cn(
                            'font-mono-ui text-[12px] px-1.5 py-0.5 rounded border',
                            wc >= 5 && wc <= 9
                              ? 'bg-emerald-500/10 border-emerald-500/30 text-emerald-300'
                              : wc >= 12
                                ? 'bg-amber-500/10 border-amber-500/30 text-amber-300'
                                : 'bg-[var(--surface-subtle)] border-[var(--border)] text-[var(--ink-muted)]'
                          )}
                        >
                          {wc}w {wc >= 5 && wc <= 9 ? '· Sweet Spot' : wc >= 12 ? '· Wordy' : ''}
                        </span>
                      )
                    })()}
                    {customScore && (
                      <Tag tone={scoreTone(customScore.score)}>{customScore.score}/100 ({customScore.grade})</Tag>
                    )}
                  </div>
                )}
              </div>

              <div className="grid grid-cols-1 md:grid-cols-[1fr_220px] gap-2">
                <Input
                  ref={manualInputRef}
                  value={customTitle}
                  onChange={(e) => {
                    const val = e.target.value
                    setCustomTitle(val)
                    if (!val.trim()) setCustomTweakedFrom('')
                  }}
                  placeholder="Write your own manual title here (or click 'Tweak' on any AI pick above)…"
                  className="text-[13px]"
                />
                <Input
                  value={customHook}
                  onChange={(e) => setCustomHook(e.target.value)}
                  placeholder="Optional thumb hook (2–3 words)"
                  className="text-[13px] font-mono-ui"
                />
              </div>

              <div className="flex items-center justify-between gap-2 flex-wrap">
                <div className="flex flex-wrap gap-1.5 items-center min-w-0">
                  {customScore && (customScore.checks || []).map((ck, ci) => (
                    <span key={ci} className={cn('text-[12px] px-2 py-0.5 rounded border', checkPillClass(ck.status))} title={ck.detail}>
                      {ck.label}
                    </span>
                  ))}
                  {customTweakedFrom && trimmedManual && (
                    <span className="text-[12px] text-[var(--ink-muted)] italic">
                      Tweaked from {contenderAccent(customTweakedFrom).short}
                    </span>
                  )}
                  <OnlyTicker title={trimmedManual} company={shownCompany} />
                </div>

                {trimmedManual && (
                  <div className="flex items-center gap-1.5 shrink-0 flex-wrap">
                    <Button variant="secondary" size="xs" onClick={() => handleCopyText(trimmedManual, 'Copied manual title!')}>
                      <Copy className="h-3 w-3" /> Copy
                    </Button>
                    {customTweakedFrom && (
                      <Button
                        variant={isHybridWinner ? 'secondary' : 'ghost'}
                        size="xs"
                        onClick={() => handlePickWinner(
                          { title: trimmedManual, thumbnail_hook: customHook.trim(), mechanism: `Tweaked from ${contenderAccent(customTweakedFrom).short}` },
                          'hybrid',
                          !!(embedded && project)
                        )}
                      >
                        {isHybridWinner ? <Check className="h-3 w-3" /> : <Sparkles className="h-3 w-3" />}
                        {isHybridWinner ? 'Picked' : 'Pick as combined'}
                      </Button>
                    )}
                    <Button
                      variant={isManualWinner ? 'secondary' : 'primary'}
                      size="xs"
                      onClick={() => handlePickWinner(
                        { title: trimmedManual, thumbnail_hook: customHook.trim(), mechanism: 'Manual Title (Tevis)' },
                        'manual',
                        !!(embedded && project)
                      )}
                    >
                      {isManualWinner ? <Check className="h-3 w-3" /> : <Trophy className="h-3 w-3" />}
                      {embedded && project
                        ? (isManualWinner ? 'Added to the video' : 'Use my title')
                        : (isManualWinner ? 'Your title is picked' : 'Pick my title')}
                    </Button>
                  </div>
                )}
              </div>
            </div>
          )
        })()}
      </div>
    </div>
  )
}

import React, { useState, useEffect, useRef, useCallback } from 'react'
import { Toaster, toast } from 'sonner'
import { ArrowLeft, ChartColumn, Clapperboard, Layers, Moon, Newspaper, Radio, Scissors, Search, Settings, Smartphone, Sun, ChevronLeft, ChevronRight } from 'lucide-react'
import { cn } from '@/lib/utils'
import { api } from '@/lib/api'
import { ProducerView } from '@/components/ProducerView'
import { TitleLabView } from '@/components/TitleLabView'
import { MotionStudioView } from '@/components/MotionStudioView'
import { ThumbnailStudioView } from '@/components/ThumbnailStudioView'
import { ShortsStudioView } from '@/components/ShortsStudioView'
import { XThreadsView } from '@/components/XThreadsView'
import { ChannelView } from '@/components/ChannelView'
import { MarketNews } from '@/components/MarketNews'
import { NewVideoModal } from '@/components/NewVideoModal'
import { CommandPalette } from '@/components/CommandPalette'
import { ChangeLog } from '@/components/ChangeLog'
import { LiveBar, LiveProvider, useLive } from '@/components/LiveBar'
import { SegmentedControl } from '@/components/ui/primitives'

// `views` are the screens that keep the item lit. Title Lab, Thumbnail Lab, X threads and Rough Cut open from a video or the Tools menu on Videos.
const MENU = [
  { label: 'Videos', icon: Clapperboard, to: 'studio', views: ['studio', 'roughcut', 'titlelab', 'thumblab', 'xthreads'] },
  { label: 'Shorts', icon: Smartphone, to: 'shorts', views: ['shorts'] },
  { label: 'Livestreams', icon: Radio, to: 'live', views: ['live', 'clips', 'history'] },
  { label: 'Market Desk', icon: Newspaper, to: 'market', views: ['market'] },
  { label: 'Graphics', icon: Layers, to: 'motionstudio', views: ['motionstudio'] },
  { label: 'Channel', icon: ChartColumn, to: 'channel', views: ['channel'] },
]

// Older screens that share one menu item get tabs across the top.
const LEGACY_TABS = [
  { title: 'Livestreams', tabs: [['live', 'Shows'], ['clips', 'Clips'], ['history', 'History']] },
  { title: 'Settings', tabs: [['settings', 'Settings'], ['snipcut', 'Convert a video']] },
]

const TOOL_NAMES = { roughcut: 'Rough cuts', titlelab: 'Title Lab', thumblab: 'Thumbnail Lab', xthreads: 'X threads' }

const LEGACY_VIEWS = new Set(['live', 'clips', 'history', 'roughcut', 'snipcut', 'settings'])

export default function App() {
  const [view, setView] = useState('studio')
  const [studioSubView, setStudioSubView] = useState('calendar') // 'calendar' | 'board' | 'ideas'
  const [openCardNonce, setOpenCardNonce] = useState(0)
  const [returnHomeNonce, setReturnHomeNonce] = useState(0)
  const [studioRefreshNonce, setStudioRefreshNonce] = useState(0)
  const [theme, setTheme] = useState(() => localStorage.getItem('cc_theme') || 'dark')
  const [cmdOpen, setCmdOpen] = useState(false)
  const [slim, setSlim] = useState(() => localStorage.getItem('cc_menu_slim') === '1') // side menu folded to icons

  // New Video Modal state
  const [newVideoOpen, setNewVideoOpen] = useState(false)
  const [newVideoMode, setNewVideoMode] = useState('card')
  const [newVideoSeed, setNewVideoSeed] = useState(null)

  // Shared Producer state for Command Palette + Planner handoffs
  const [projects, setProjects] = useState([])
  const [selectedProjectId, setSelectedProjectId] = useState(null)
  const [thumbLabProjectId, setThumbLabProjectId] = useState(null)
  const [stepHint, setStepHint] = useState(null)
  const [toolFrom, setToolFrom] = useState(null) // { pid, step } when a tool was opened from a video
  const [cardFromMarket, setCardFromMarket] = useState(false) // the open video came from Market Desk, so its Back button goes there

  // Shorts section state
  const [shortsSubView, setShortsSubView] = useState('studio') // 'create' | 'ideas' | 'studio' | 'library'
  const [shortToOpen, setShortToOpen] = useState('') // a Short another screen asked for
  const [ideasCount, setIdeasCount] = useState(0)

  // Channel section state
  const [channelTab, setChannelTab] = useState('overview') // 'overview' | 'insights' | 'videos' | 'check'
  const [numbersWaiting, setNumbersWaiting] = useState(0)
  const [numbersFile, setNumbersFile] = useState(null) // a dropped YouTube export

  const [pendingClipConvert, setPendingClipConvert] = useState(null)
  const [pendingMotionCueEdit, setPendingMotionCueEdit] = useState(null)

  // Native Finder drag-and-drop bridge events
  const [producerDropEvt, setProducerDropEvt] = useState(null)

  // Legacy iframe bridge (for Live Show, Clips, History, Rough Cut, CFR Convert, Settings)
  const [legacyMounted, setLegacyMounted] = useState(false)
  const legacyInitSrc = useRef(null)
  const legacyRef = useRef(null)
  const legacyReadyRef = useRef(false)
  const pendingLegacyMsg = useRef(null)

  useEffect(() => {
    document.documentElement.classList.toggle('dark', theme === 'dark')
    localStorage.setItem('cc_theme', theme)
    if (legacyRef.current?.contentWindow) {
      legacyRef.current.contentWindow.postMessage({ source: 'cc-shell', action: 'setTheme', theme }, window.location.origin)
    }
  }, [theme])

  // Ideas can arrive on their own after a Rough Cut export, so the sidebar number checks now and then.
  useEffect(() => {
    const check = async () => {
      const res = await api('GET', '/api/shorts/ideas?count=1')
      if (res?.ok) setIdeasCount(res.waiting)
      const numbers = await api('GET', '/api/channel?count=1')
      if (numbers?.ok) setNumbersWaiting(numbers.waiting)
    }
    void check()
    const timer = setInterval(check, 60_000)
    return () => clearInterval(timer)
  }, [view])

  const sendLegacy = useCallback((msg) => {
    const win = legacyRef.current?.contentWindow
    if (win && legacyReadyRef.current) {
      win.postMessage({ source: 'cc-shell', ...msg }, window.location.origin)
    } else {
      pendingLegacyMsg.current = msg
    }
  }, [])

  const navigate = useCallback((nextView, extraMsg = null) => {
    setToolFrom(null)
    setCardFromMarket(false)
    if (nextView.startsWith('studio') || nextView === 'planner' || nextView === 'producer') { setOpenCardNonce(0); setStepHint(null) } // the page, not the video opened last
    if (nextView === 'studio' || nextView === 'planner' || nextView === 'producer') {
      setView('studio')
      if (nextView === 'planner') setStudioSubView('calendar')
      else if (nextView === 'producer') setStudioSubView('board')
      setReturnHomeNonce((n) => n + 1)
      return
    }
    if (nextView.startsWith('studio:')) {
      const sub = nextView.split(':')[1] || 'calendar'
      setStudioSubView(sub)
      setView('studio')
      setReturnHomeNonce((n) => n + 1)
      return
    }
    if (nextView === 'shorts' || nextView.startsWith('shorts:')) {
      const sub = nextView.includes(':') ? nextView.split(':')[1] : 'studio'
      setShortsSubView(['library', 'create', 'ideas'].includes(sub) ? sub : 'studio')
      setView('shorts')
      return
    }
    if (nextView === 'channel' || nextView.startsWith('channel:')) {
      setChannelTab(nextView.split(':')[1] || 'overview')
      setView('channel')
      return
    }
    if (nextView === 'xthreads' || nextView.startsWith('xthreads:')) {
      setView('xthreads')
      return
    }
    setView(nextView)
    if (LEGACY_VIEWS.has(nextView)) {
      if (!legacyInitSrc.current) {
        legacyInitSrc.current = `/legacy?embed=1&theme=${theme}&view=${encodeURIComponent(nextView)}`
      }
      setLegacyMounted(true)
      const msg = extraMsg || { action: 'switchView', view: nextView }
      setTimeout(() => sendLegacy(msg), 60)
    }
  }, [sendLegacy, theme])

  const clearNumbersFile = useCallback(() => setNumbersFile(null), [])
  const openLive = useCallback(() => navigate('live'), [navigate])

  const openNewVideo = useCallback((mode = 'card', seedObj = null) => {
    setNewVideoMode(mode)
    setNewVideoSeed(seedObj)
    setNewVideoOpen(true)
  }, [])

  const jumpToProducer = useCallback((pid, step = null) => {
    setSelectedProjectId(pid)
    setStepHint(step)
    setCardFromMarket(false)
    setView('studio')
    setOpenCardNonce((n) => n + 1)
  }, [])

  const openRoughcutJob = useCallback((jobId) => {
    navigate('roughcut', { action: 'openRoughcutJob', jobId })
  }, [navigate])

  // Open a tool from a video, so its Back button returns to the same step of that video.
  const fromVideo = (open, step) => {
    open()
    setToolFrom({ pid: selectedProjectId, step })
  }

  const openRoughcutForCard = useCallback((proj) => {
    if (!proj || !proj.id) {
      navigate('roughcut')
      return
    }
    const visRef = proj.checklist?.visuals?.path_or_url || ''
    const packageDir = proj.folder_path || (/^https?:\/\//i.test(visRef) ? '' : visRef)
    const scriptRef = proj.checklist?.script?.path_or_url || ''
    const scriptPath = proj.script_path || (/^https?:\/\//i.test(scriptRef) ? '' : scriptRef)
    const videoPath = proj.checklist?.raw_video?.path_or_url || ''
    navigate('roughcut', {
      action: 'prefillRoughcutFromCard',
      projectId: proj.id,
      ticker: proj.ticker || '',
      title: proj.title || '',
      packageDir,
      scriptPath,
      videoPath,
    })
  }, [navigate])

  // Listen for Rough Cut -> Studio card handoff & live status sync messages from legacy iframe
  useEffect(() => {
    const onMsg = (ev) => {
      const m = ev.data || {}
      if (ev.origin !== window.location.origin || !legacyRef.current ||
          ev.source !== legacyRef.current.contentWindow || m.source !== 'cc-legacy') return
      if (m.action === 'viewChanged') {
        setView((v) => (LEGACY_VIEWS.has(v) && LEGACY_VIEWS.has(m.view) ? m.view : v))
      } else if (m.action === 'openProducerPublish' && m.projectId) {
        setStudioRefreshNonce((n) => n + 1)
        jumpToProducer(m.projectId, 4)
        const bgJobs = []
        if (m.publishKitStarted) bgJobs.push('Titles & Description')
        if (m.shortsStarted) bgJobs.push('2 Shorts')
        if (m.xThreadStarted) bgJobs.push('X Thread')
        toast.success(m.resolveMsg || 'Exported timeline to DaVinci Resolve', {
          description: bgJobs.length
            ? `Next: title, description and thumbnail. Also working on: ${bgJobs.join(', ')}`
            : 'Next: title, description and thumbnail',
        })
      } else if (m.action === 'openStudioCard' && m.projectId) {
        setStudioRefreshNonce((n) => n + 1)
        jumpToProducer(m.projectId, 0)
      } else if (m.action === 'cardUpdated') {
        setStudioRefreshNonce((n) => n + 1)
        if (m.message) toast.success(m.message)
      } else if (m.action === 'configUpdated') {
        setStudioRefreshNonce((n) => n + 1)
        if (m.message) toast.success(m.message)
      } else if (m.action === 'openMotionStudio') {
        setView('motionstudio')
      } else if (m.action === 'editMotionCueInBuilder' && m.cue) {
        setPendingMotionCueEdit({
          jobId: m.jobId,
          videoFilename: m.videoFilename || m.jobId,
          cue: m.cue,
          ts: Date.now(),
        })
        setView('motionstudio')
      } else if (m.action === 'openShortIdeas') {
        setShortsSubView('ideas')
        setView('shorts')
      } else if (m.action === 'openShort' && m.shortId) {
        setShortsSubView('studio')
        setView('shorts')
        setShortToOpen(m.shortId)
      } else if (m.action === 'sendClipToShorts' && m.clipId) {
        setShortsSubView('studio')
        setView('shorts')
        setPendingClipConvert({ clipId: m.clipId, note: m.note || '', ts: Date.now() })
      } else if (m.action === 'sendClipsToShorts' && Array.isArray(m.clips) && m.clips.length > 0) {
        setShortsSubView('studio')
        setView('shorts')
        setPendingClipConvert({ clips: m.clips, ts: Date.now() })
        const n = m.clips.length
        toast.success(`Sent ${n} livestream clip${n === 1 ? '' : 's'} to Shorts`, {
          description: 'Mining vertical Shorts automatically…',
        })
      }
    }
    window.addEventListener('message', onMsg)
    return () => window.removeEventListener('message', onMsg)
  }, [jumpToProducer])

  // Global pure-JS file-dragover prevention (zero Python IPC!) + non-blocking native drop handler
  useEffect(() => {
    const onDragOver = (e) => {
      if (e.dataTransfer?.types && Array.from(e.dataTransfer.types).includes('Files')) {
        e.preventDefault()
        e.dataTransfer.dropEffect = 'copy'
      }
    }
    const onDrop = (e) => {
      if (e.dataTransfer?.types && Array.from(e.dataTransfer.types).includes('Files')) {
        e.preventDefault()
        // The page reads an export itself, so ClipCutter needs no access to the folder it came from.
        const table = view === 'channel' ? /\.(csv|zip)$/i : view === 'studio' || view === 'market' ? /\.csv$/i : null
        const file = table && Array.from(e.dataTransfer.files || []).find((f) => table.test(f.name))
        if (file) { setNumbersFile(file); navigate('channel:check') }
        else if (view === 'channel') toast('Drop the CSV or zip file from YouTube Studio')
      }
    }
    window.addEventListener('dragover', onDragOver)
    window.addEventListener('drop', onDrop)

    window.ccHandleNativeDrop = (items, clientX, clientY) => {
      if (!Array.isArray(items) || !items.length) return true
      void (async () => {
        const videoExts = ['.mp4', '.mkv', '.mov', '.webm', '.avi', '.ts', '.mts', '.flv', '.m4v', '.wmv']
        const docExts = ['.pdf', '.txt', '.md', '.srt']
        const imgExts = ['.png', '.jpg', '.jpeg', '.webp']

        if (view === 'studio' || view === 'market') {
          if (items.some((it) => !it.is_dir && it.path.toLowerCase().endsWith('.csv'))) return // onDrop has it

          const openCard = view === 'studio' && selectedProjectId && studioSubView !== 'ideas'
          const docIt = items.find((it) => !it.is_dir && docExts.some((e) => it.path.toLowerCase().endsWith(e)))
          if (docIt) {
            if (openCard) {
              setProducerDropEvt({ kind: 'doc', path: docIt.path, ts: Date.now() })
            } else {
              const d = await api('POST', '/api/producer/extract-doc', { path: docIt.path })
              if (d.text) openNewVideo('research', { text: d.text, filename: d.filename })
            }
            return
          }
          const imgIt = items.find((it) => !it.is_dir && imgExts.some((e) => it.path.toLowerCase().endsWith(e)))
          if (imgIt && view === 'studio' && selectedProjectId) {
            setProducerDropEvt({ kind: 'image', path: imgIt.path, ts: Date.now() })
            return
          }
          const vidIt = items.find((it) => !it.is_dir && videoExts.some((e) => it.path.toLowerCase().endsWith(e)))
          if (vidIt && view === 'studio' && selectedProjectId) {
            setProducerDropEvt({ kind: 'video', path: vidIt.path, ts: Date.now() })
            return
          }
          toast('Drop a YouTube .csv, Market Brief/script (.pdf/.txt/.md), thumbnail (.png/.jpg), or video (.mp4/.mov)')
          return
        }

        if (LEGACY_VIEWS.has(view)) {
          let localX = clientX
          let localY = clientY
          const rect = legacyRef.current?.getBoundingClientRect?.()
          if (rect && typeof clientX === 'number' && clientX >= 0) {
            localX = clientX - rect.left
            localY = clientY - rect.top
          }
          sendLegacy({ action: 'nativeDrop', items, clientX: localX, clientY: localY })
        }
      })()
      return true
    }
    return () => {
      window.removeEventListener('dragover', onDragOver)
      window.removeEventListener('drop', onDrop)
      delete window.ccHandleNativeDrop
    }
  }, [view, studioSubView, selectedProjectId, openNewVideo, sendLegacy, navigate])

  // Check pending Open-With file on launch
  useEffect(() => {
    ;(async () => {
      try {
        const p = await api('GET', '/api/snipcut/pending-file')
        if (p?.path) navigate('snipcut')
      } catch {}
    })()
  }, [navigate])

  function foldMenu() {
    localStorage.setItem('cc_menu_slim', slim ? '0' : '1')
    setSlim(!slim)
  }

  // A double-click on an empty spot of the menu folds it. Windows opened from the menu also report here, so those are left out.
  function foldOnEmpty(e) {
    if (e.currentTarget.contains(e.target) && !e.target.closest('button, a, input, [data-brand]')) foldMenu()
  }

  const legacyTabs = LEGACY_TABS.find((g) => g.tabs.some(([id]) => id === view))

  return (
    <LiveProvider view={view} onOpenShow={openLive}>
      <div className={cn('fixed inset-0 grid grid-rows-[minmax(0,1fr)] overflow-hidden bg-[var(--bg)] text-[var(--ink)]', slim ? 'grid-cols-[56px_minmax(0,1fr)]' : 'grid-cols-[180px_minmax(0,1fr)] xl:grid-cols-[216px_minmax(0,1fr)]')}>
        {/* Unified Left Sidebar */}
        <aside onDoubleClick={foldOnEmpty} className={cn('flex h-full min-h-0 min-w-0 flex-col justify-between overflow-y-auto border-r border-[var(--border)] bg-[var(--sidebar)] py-3.5 select-none', slim ? 'px-2' : 'px-2.5 xl:px-3')}>
        <div className="space-y-5">
          {/* Brand + Command Palette trigger */}
          {slim ? (
            <NavBtn slim icon={Search} label="Command Palette (⌘K)" onClick={() => setCmdOpen(true)} />
          ) : (
          <div className="flex items-center justify-between px-2">
            <div data-brand className="flex items-center gap-2.5">
              <div className="flex h-6 w-6 items-center justify-center rounded-[6px] bg-[var(--brand)] text-white shadow-xs">
                <Scissors className="h-3.5 w-3.5" />
              </div>
              <span className="text-[14px] font-semibold tracking-[-0.02em] text-[var(--ink)]">ClipCutter</span>
            </div>
            <button
              type="button"
              onClick={() => setCmdOpen(true)}
              title="Command Palette (⌘K)"
              className="font-mono-ui text-[12px] text-[var(--ink-muted)] hover:text-[var(--ink)] border border-[var(--border-strong)] rounded-[7px] px-1.5 py-0.5 cursor-pointer transition-colors"
            >
              ⌘K
            </button>
          </div>
          )}

          <nav className="space-y-1">
            {MENU.map(({ label, icon, to, views }) => (
              <NavBtn
                key={label}
                slim={slim}
                icon={icon}
                label={label}
                badge={String((label === 'Shorts' && ideasCount) || (label === 'Channel' && numbersWaiting) || '') || null}
                active={views.includes(view)}
                onClick={() => navigate(to)}
              />
            ))}
          </nav>
        </div>

        {/* Footer Utilities + Light/Dark Adaptive Toggle */}
        <div className="space-y-1 pt-3 border-t border-[var(--border)]">
          <NavBtn slim={slim} icon={Settings} label="Settings" active={view === 'settings' || view === 'snipcut'} onClick={() => navigate('settings')} />
          <NavBtn slim={slim} icon={theme === 'dark' ? Sun : Moon} label={theme === 'dark' ? 'Light mode' : 'Dark mode'} onClick={() => setTheme((t) => (t === 'dark' ? 'light' : 'dark'))} />
          {!slim && <ChangeLog />}
        </div>
      </aside>
        <button type="button" onClick={foldMenu} aria-label={slim ? 'Show the menu' : 'Fold the menu'}
          title={`${slim ? 'Show' : 'Fold'} the menu. Double-clicking an empty spot in it does the same.`}
          className={cn('absolute top-1/2 z-30 flex h-7 w-7 -translate-x-1/2 -translate-y-1/2 cursor-pointer items-center justify-center rounded-full border border-[var(--border-strong)] bg-[var(--surface)] text-[var(--ink)] shadow-md transition-colors hover:bg-[var(--surface-active)]', slim ? 'left-[56px]' : 'left-[180px] xl:left-[216px]')}>
          {slim ? <ChevronRight className="h-4 w-4" /> : <ChevronLeft className="h-4 w-4" />}
        </button>

        {/* Main Content Canvas */}
        <div className="relative flex h-full w-full min-h-0 min-w-0 flex-col overflow-hidden">
          {TOOL_NAMES[view] && (
            <div className="flex h-10 shrink-0 items-center gap-2 border-b border-[var(--border)] bg-[var(--surface)] px-3.5 text-[13px]">
              <button
                type="button"
                onClick={() => (toolFrom?.pid ? jumpToProducer(toolFrom.pid, toolFrom.step) : navigate('studio'))}
                className="inline-flex min-w-0 cursor-pointer items-center gap-1.5 rounded-[7px] px-2 py-1 text-[var(--ink-secondary)] hover:bg-[var(--surface-hover)] hover:text-[var(--ink)]"
              >
                <ArrowLeft className="h-3.5 w-3.5 shrink-0" />
                <span className="truncate">{toolFrom?.pid ? projects.find((p) => p.id === toolFrom.pid)?.title || 'Back to the video' : 'Videos'}</span>
              </button>
              <span className="text-[var(--ink-muted)]">/</span>
              <span className="shrink-0 font-medium">{TOOL_NAMES[view]}</span>
            </div>
          )}
          <div className="min-h-0 flex-1">
          {view === 'studio' && (
            <ProducerView
              selectedProjectId={selectedProjectId}
              initialStepHint={stepHint}
              studioSubView={studioSubView}
              openCardNonce={openCardNonce}
              returnHomeNonce={returnHomeNonce}
              refreshNonce={studioRefreshNonce}
              onStudioSubViewChange={setStudioSubView}
              onBackToMarket={cardFromMarket ? () => navigate('market') : null}
              onSelectProjectId={(pid) => { setSelectedProjectId(pid); setStepHint(null) }}
              onOpenNewVideo={openNewVideo}
              onOpenRoughcutJob={(jobId, step) => fromVideo(() => openRoughcutJob(jobId), step)}
              onOpenRoughcutStudio={(proj, step) => fromVideo(() => openRoughcutForCard(proj), step)}
              onOpenTitleLab={(step) => fromVideo(() => navigate('titlelab'), step)}
              onOpenThumbnailLab={(pid, step) => fromVideo(() => { setThumbLabProjectId(pid || selectedProjectId || ''); navigate('thumblab') }, step)}
              onOpenShortsStudio={() => { setShortsSubView('studio'); navigate('shorts') }}
              onOpenShortIdeas={() => navigate('shorts:ideas')}
              onOpenXThreads={(step) => fromVideo(() => navigate('xthreads'), step)}
              onOpenTool={navigate}
              onOpenTierSettings={() => navigate('settings', { action: 'switchView', view: 'settings', focusSection: 'tiers' })}
              onProjectsChange={setProjects}
              externalDropEvent={producerDropEvt}
              onUpdateNumbers={() => navigate('channel:check')}
            />
          )}

          {view === 'market' && (
            <div className="flex h-full flex-col bg-[var(--bg)]">
              <header className="flex h-[52px] shrink-0 items-center border-b border-[var(--border)] bg-[var(--surface)] px-5">
                <h1 className="text-[16px] font-semibold tracking-[-0.015em]">Market Desk</h1>
              </header>
              <div className="min-h-0 flex-1 overflow-y-auto">
                <MarketNews onOpenCard={(pid) => { jumpToProducer(pid); setCardFromMarket(true) }} />
              </div>
            </div>
          )}

          {view === 'titlelab' && <TitleLabView />}

          {view === 'thumblab' && (
            <ThumbnailStudioView
              projects={projects}
              initialProjectId={thumbLabProjectId || selectedProjectId || ''}
              onProjectUpdated={() => setStudioRefreshNonce((n) => n + 1)}
              onOpenTitleLab={() => navigate('titlelab')}
            />
          )}

          {view === 'motionstudio' && (
            <MotionStudioView
              pendingCueEdit={pendingMotionCueEdit}
              onClearPendingCueEdit={() => setPendingMotionCueEdit(null)}
              onReturnToRoughCut={(jobId) => {
                setPendingMotionCueEdit(null)
                if (jobId) openRoughcutJob(jobId)
                else navigate('roughcut')
              }}
            />
          )}

          {view === 'shorts' && (
            <ShortsStudioView
              subView={shortsSubView}
              onSubViewChange={setShortsSubView}
              shortToOpen={shortToOpen}
              onShortOpened={() => setShortToOpen('')}
              pendingClipConvert={pendingClipConvert}
              onPendingClipHandled={() => setPendingClipConvert(null)}
              ideasCount={ideasCount}
              onIdeasCountChange={setIdeasCount}
            />
          )}

          {view === 'channel' && (
            <ChannelView tab={channelTab} onTabChange={setChannelTab} dropped={numbersFile} onDroppedHandled={clearNumbersFile} onWaitingChange={setNumbersWaiting} onMake={(seed) => openNewVideo('card', seed)} onOpenCard={jumpToProducer} />
          )}

          {view === 'xthreads' && (
            <XThreadsView
              onOpenInStudio={(pid) => jumpToProducer(pid, 4)}
            />
          )}

          {legacyMounted && (
            <div className={cn('h-full w-full flex-col', LEGACY_VIEWS.has(view) ? 'flex' : 'hidden')}>
            {legacyTabs && (
              <header className="flex h-[52px] shrink-0 items-center gap-3 border-b border-[var(--border)] bg-[var(--surface)] px-5">
                <h1 className="text-[16px] font-semibold tracking-[-0.015em]">{legacyTabs.title}</h1>
                <SegmentedControl options={legacyTabs.tabs.map(([value, label]) => ({ value, label }))} value={view} onChange={navigate} />
              </header>
            )}
            <iframe
              ref={legacyRef}
              src={legacyInitSrc.current || `/legacy?embed=1&theme=${theme}&view=roughcut`}
              title="ClipCutter Workspace"
              onLoad={() => {
                legacyReadyRef.current = true
                sendLegacy({ action: 'setTheme', theme })
                if (pendingLegacyMsg.current) {
                  sendLegacy(pendingLegacyMsg.current)
                  pendingLegacyMsg.current = null
                }
              }}
              className="block min-h-0 w-full flex-1 border-0 bg-[var(--bg)]"
            />
            </div>
          )}
          </div>
          <LiveBar hidden={view === 'live'} />
        </div>
      </div>

      {/* Focused Modals & Sonner Toasts — rendered outside the CSS grid so Toaster never creates a 2nd row */}
      <NewVideoModal
        open={newVideoOpen}
        onOpenChange={setNewVideoOpen}
        initialMode={newVideoMode}
        initialSeed={newVideoSeed}
        onCreated={(pid, initStep) => jumpToProducer(pid, initStep)}
      />

      <CommandPalette
        open={cmdOpen}
        onOpenChange={setCmdOpen}
        projects={projects}
        theme={theme}
        onToggleTheme={() => setTheme((t) => (t === 'dark' ? 'light' : 'dark'))}
        onNavigate={navigate}
        onOpenNewVideo={openNewVideo}
        onSelectProject={(pid) => jumpToProducer(pid)}
      />

      <Toasts theme={theme} view={view} />
    </LiveProvider>
  )
}

// Messages stay clear of the live bar.
function Toasts({ theme, view }) {
  const { show, panel } = useLive()
  const above = show && !panel && view !== 'live'
  return <Toaster theme={theme} position="bottom-right" richColors={false} closeButton offset={above ? { bottom: 68, right: 24 } : undefined} />
}

function NavBtn({ icon: Icon, label, badge, active, slim = false, onClick }) {
  return (
    <button
      type="button"
      onClick={onClick}
      title={slim ? label : undefined}
      aria-label={slim ? label : undefined}
      className={cn(
        'relative flex w-full items-center rounded-[7px] px-2.5 py-2 text-[14px] cursor-pointer transition-colors',
        slim ? 'justify-center' : 'justify-between',
        active
          ? 'bg-[var(--surface-active)] text-[var(--ink)] font-medium shadow-2xs'
          : 'text-[var(--ink-secondary)] hover:bg-[var(--surface-hover)] hover:text-[var(--ink)]'
      )}
    >
      <span className="flex items-center gap-2.5 min-w-0">
        <Icon className={cn('h-4 w-4 shrink-0', active ? 'text-[var(--ink)]' : 'opacity-75')} />
        {!slim && <span className="truncate">{label}</span>}
      </span>
      {badge && (
        <span className={cn('font-mono-ui text-[var(--ink-muted)]', slim ? 'absolute right-0.5 top-0 text-[10px]' : 'text-[12px]')}>{badge}</span>
      )}
    </button>
  )
}

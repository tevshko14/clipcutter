import React, { useState, useEffect, useRef, useCallback } from 'react'
import { Toaster, toast } from 'sonner'
import {
  Clapperboard,
  Film,
  History,
  Image as ImageIcon,
  Layers,
  Library,
  Lightbulb,
  MessageSquareText,
  Moon,
  Radio,
  RefreshCw,
  Scissors,
  Settings,
  Smartphone,
  Sparkles,
  Sun,
  Upload,
} from 'lucide-react'
import { cn } from '@/lib/utils'
import { api } from '@/lib/api'
import { ProducerView } from '@/components/ProducerView'
import { TitleLabView } from '@/components/TitleLabView'
import { MotionStudioView } from '@/components/MotionStudioView'
import { ThumbnailStudioView } from '@/components/ThumbnailStudioView'
import { ShortsStudioView } from '@/components/ShortsStudioView'
import { XThreadsView } from '@/components/XThreadsView'
import { NewVideoModal } from '@/components/NewVideoModal'
import { CommandPalette } from '@/components/CommandPalette'
import { ChangeLog } from '@/components/ChangeLog'

const LEGACY_VIEWS = new Set(['live', 'clips', 'history', 'roughcut', 'snipcut', 'settings'])

export default function App() {
  const [view, setView] = useState('studio')
  const [studioSubView, setStudioSubView] = useState('calendar') // 'calendar' | 'board' | 'market_desk'
  const [openCardNonce, setOpenCardNonce] = useState(0)
  const [returnHomeNonce, setReturnHomeNonce] = useState(0)
  const [studioRefreshNonce, setStudioRefreshNonce] = useState(0)
  const [theme, setTheme] = useState(() => localStorage.getItem('cc_theme') || 'dark')
  const [cmdOpen, setCmdOpen] = useState(false)

  // New Video Modal state
  const [newVideoOpen, setNewVideoOpen] = useState(false)
  const [newVideoMode, setNewVideoMode] = useState('card')
  const [newVideoSeed, setNewVideoSeed] = useState(null)

  // Shared Producer state for Command Palette + Planner handoffs
  const [projects, setProjects] = useState([])
  const [selectedProjectId, setSelectedProjectId] = useState(null)
  const [thumbLabProjectId, setThumbLabProjectId] = useState(null)
  const [stepHint, setStepHint] = useState(null)

  // Shorts section state (Shorts Studio vs Clips Library + legacy handoff)
  const [shortsSubView, setShortsSubView] = useState('studio') // 'create' | 'ideas' | 'studio' | 'library'
  const [shortsCount, setShortsCount] = useState(0)
  const [ideasCount, setIdeasCount] = useState(0)
  const [pendingClipConvert, setPendingClipConvert] = useState(null)
  const [pendingMotionCueEdit, setPendingMotionCueEdit] = useState(null)

  // X Threads section state
  const [xEligibleCount, setXEligibleCount] = useState(null)

  // Native Finder drag-and-drop bridge events
  const [plannerCsvDrop, setPlannerCsvDrop] = useState(null)
  const [plannerBriefDrop, setPlannerBriefDrop] = useState(null)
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

  const openNewVideo = useCallback((mode = 'card', seedObj = null) => {
    setNewVideoMode(mode)
    setNewVideoSeed(seedObj)
    setNewVideoOpen(true)
  }, [])

  const jumpToProducer = useCallback((pid, step = null) => {
    setSelectedProjectId(pid)
    setStepHint(step)
    setView('studio')
    setOpenCardNonce((n) => n + 1)
  }, [])

  const openRoughcutJob = useCallback((jobId) => {
    navigate('roughcut', { action: 'openRoughcutJob', jobId })
  }, [navigate])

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
      if (m.action === 'openProducerPublish' && m.projectId) {
        setStudioRefreshNonce((n) => n + 1)
        jumpToProducer(m.projectId, 4)
        const bgJobs = []
        if (m.publishKitStarted) bgJobs.push('Titles & Description')
        if (m.shortsStarted) bgJobs.push('2 Shorts')
        if (m.xThreadStarted) bgJobs.push('X Thread')
        toast.success(m.resolveMsg || 'Exported timeline to DaVinci Resolve', {
          description: bgJobs.length
            ? `Advanced to 4. Packaging · Running in background: ${bgJobs.join(' + ')}`
            : 'Advanced to 4. Packaging (01 Title → 02 Description → 03 Thumbnail)',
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
      } else if (m.action === 'sendClipToShorts' && m.clipId) {
        setShortsSubView('studio')
        setView('shorts')
        setPendingClipConvert({ clipId: m.clipId, note: m.note || '', ts: Date.now() })
      } else if (m.action === 'sendClipsToShorts' && Array.isArray(m.clips) && m.clips.length > 0) {
        setShortsSubView('studio')
        setView('shorts')
        setPendingClipConvert({ clips: m.clips, ts: Date.now() })
        const n = m.clips.length
        toast.success(`Sent ${n} livestream clip${n === 1 ? '' : 's'} to Shorts Studio`, {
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

        if (view === 'studio') {
          const csvIt = items.find((it) => !it.is_dir && it.path.toLowerCase().endsWith('.csv'))
          if (csvIt) { setPlannerCsvDrop(`${csvIt.path}::${Date.now()}`); return }

          const docIt = items.find((it) => !it.is_dir && docExts.some((e) => it.path.toLowerCase().endsWith(e)))
          if (docIt) {
            if (studioSubView === 'market_desk') {
              setPlannerBriefDrop(`${docIt.path}::${Date.now()}`)
            } else if (selectedProjectId) {
              setProducerDropEvt({ kind: 'doc', path: docIt.path, ts: Date.now() })
            } else {
              const d = await api('POST', '/api/producer/extract-doc', { path: docIt.path })
              if (d.text) openNewVideo('research', { text: d.text, filename: d.filename })
            }
            return
          }
          const imgIt = items.find((it) => !it.is_dir && imgExts.some((e) => it.path.toLowerCase().endsWith(e)))
          if (imgIt && selectedProjectId) {
            setProducerDropEvt({ kind: 'image', path: imgIt.path, ts: Date.now() })
            return
          }
          const vidIt = items.find((it) => !it.is_dir && videoExts.some((e) => it.path.toLowerCase().endsWith(e)))
          if (vidIt && selectedProjectId) {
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
  }, [view, studioSubView, selectedProjectId, openNewVideo, sendLegacy])

  // Check pending Open-With file on launch
  useEffect(() => {
    ;(async () => {
      try {
        const p = await api('GET', '/api/snipcut/pending-file')
        if (p?.path) navigate('snipcut')
      } catch {}
    })()
  }, [navigate])

  const activeProjectsCount = projects.filter((p) => p.stage !== 'published' && p.stage !== 'archived' && p.status !== 'published').length
  const eligibleXCount = xEligibleCount !== null
    ? xEligibleCount
    : projects.filter((p) => p.stage === 'packaging' || p.stage === 'scheduled' || p.stage === 'published').length

  return (
    <>
      <div className="fixed inset-0 grid grid-cols-[180px_minmax(0,1fr)] xl:grid-cols-[216px_minmax(0,1fr)] grid-rows-[minmax(0,1fr)] overflow-hidden bg-[var(--bg)] text-[var(--ink)]">
        {/* Unified Left Sidebar */}
        <aside className="flex h-full min-h-0 min-w-0 flex-col justify-between overflow-y-auto border-r border-[var(--border)] bg-[var(--sidebar)] px-2.5 xl:px-3 py-3.5 select-none">
        <div className="space-y-5">
          {/* Brand + Command Palette trigger */}
          <div className="flex items-center justify-between px-2">
            <div className="flex items-center gap-2.5">
              <div className="flex h-6 w-6 items-center justify-center rounded-[6px] bg-[var(--brand)] text-white shadow-xs">
                <Scissors className="h-3.5 w-3.5" />
              </div>
              <span className="text-[14px] font-semibold tracking-[-0.02em] text-[var(--ink)]">ClipCutter</span>
            </div>
            <button
              type="button"
              onClick={() => setCmdOpen(true)}
              title="Command Palette (⌘K)"
              className="font-mono-ui text-[10px] text-[var(--ink-muted)] hover:text-[var(--ink)] border border-[var(--border-strong)] rounded-[5px] px-1.5 py-0.5 cursor-pointer transition-colors"
            >
              ⌘K
            </button>
          </div>

          <NavGroup label="Video Studio">
            <NavBtn
              icon={Clapperboard}
              label="Planner"
              badge={activeProjectsCount > 0 ? String(activeProjectsCount) : null}
              active={view === 'studio'}
              onClick={() => navigate('studio')}
            />
            <NavBtn icon={Scissors} label="Rough Cut" active={view === 'roughcut'} onClick={() => navigate('roughcut')} />
            <NavBtn icon={Layers} label="Motion Studio" active={view === 'motionstudio'} onClick={() => navigate('motionstudio')} />
            <NavBtn icon={Sparkles} label="Title Lab" active={view === 'titlelab'} onClick={() => navigate('titlelab')} />
            <NavBtn icon={ImageIcon} label="Thumbnail Lab" active={view === 'thumblab'} onClick={() => navigate('thumblab')} />
          </NavGroup>

          <NavGroup label="Shorts">
            <NavBtn
              icon={Upload}
              label="Create Short"
              active={view === 'shorts' && shortsSubView === 'create'}
              onClick={() => navigate('shorts:create')}
            />
            <NavBtn
              icon={Lightbulb}
              label="Ideas"
              badge={ideasCount > 0 ? String(ideasCount) : null}
              active={view === 'shorts' && shortsSubView === 'ideas'}
              onClick={() => navigate('shorts:ideas')}
            />
            <NavBtn
              icon={Smartphone}
              label="Shorts Studio"
              badge={shortsCount > 0 ? String(shortsCount) : null}
              active={view === 'shorts' && shortsSubView === 'studio'}
              onClick={() => navigate('shorts:studio')}
            />
            <NavBtn
              icon={Library}
              label="Clips Library"
              active={view === 'shorts' && shortsSubView === 'library'}
              onClick={() => navigate('shorts:library')}
            />
          </NavGroup>

          <NavGroup label="Livestreams">
            <NavBtn icon={Radio} label="Live Show" active={view === 'live'} onClick={() => navigate('live')} />
            <NavBtn icon={Film} label="Clips" active={view === 'clips'} onClick={() => navigate('clips')} />
            <NavBtn icon={History} label="History" active={view === 'history'} onClick={() => navigate('history')} />
          </NavGroup>

          <NavGroup label="X Threads">
            <NavBtn
              icon={MessageSquareText}
              label="Thread Library"
              badge={eligibleXCount > 0 ? String(eligibleXCount) : null}
              active={view === 'xthreads'}
              onClick={() => navigate('xthreads')}
            />
          </NavGroup>
        </div>

        {/* Footer Utilities + Light/Dark Adaptive Toggle */}
        <div className="space-y-1 pt-3 border-t border-[var(--border)]">
          <NavBtn icon={RefreshCw} label="CFR Convert" active={view === 'snipcut'} onClick={() => navigate('snipcut')} />
          <NavBtn icon={Settings} label="Settings" active={view === 'settings'} onClick={() => navigate('settings')} />
          <button
            type="button"
            onClick={() => setTheme((t) => (t === 'dark' ? 'light' : 'dark'))}
            className="flex w-full items-center justify-between rounded-[7px] px-2.5 py-1.5 text-[12.5px] text-[var(--ink-secondary)] hover:bg-[var(--surface-hover)] hover:text-[var(--ink)] cursor-pointer transition-colors"
          >
            <span className="flex items-center gap-2.5">
              {theme === 'dark' ? <Sun className="h-3.5 w-3.5" /> : <Moon className="h-3.5 w-3.5" />}
              <span>{theme === 'dark' ? 'Light Mode' : 'Dark Mode'}</span>
            </span>
          </button>
          <ChangeLog />
        </div>
      </aside>

        {/* Main Content Canvas */}
        <div className="relative h-full w-full min-h-0 min-w-0 overflow-hidden">
          {view === 'studio' && (
            <ProducerView
              selectedProjectId={selectedProjectId}
              initialStepHint={stepHint}
              studioSubView={studioSubView}
              openCardNonce={openCardNonce}
              returnHomeNonce={returnHomeNonce}
              refreshNonce={studioRefreshNonce}
              onStudioSubViewChange={setStudioSubView}
              onSelectProjectId={(pid) => { setSelectedProjectId(pid); setStepHint(null) }}
              onOpenNewVideo={openNewVideo}
              onOpenRoughcutJob={openRoughcutJob}
              onOpenRoughcutStudio={openRoughcutForCard}
              onOpenTitleLab={() => navigate('titlelab')}
              onOpenThumbnailLab={(pid) => { setThumbLabProjectId(pid || selectedProjectId || ''); navigate('thumblab') }}
              onOpenShortsStudio={() => { setShortsSubView('studio'); navigate('shorts') }}
              onOpenShortIdeas={() => navigate('shorts:ideas')}
              onOpenXThreads={() => navigate('xthreads')}
              onOpenTierSettings={() => navigate('settings', { action: 'switchView', view: 'settings', focusSection: 'tiers' })}
              onProjectsChange={setProjects}
              externalDropEvent={producerDropEvt}
              externalCsvDrop={plannerCsvDrop}
              externalBriefDrop={plannerBriefDrop}
            />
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
              pendingClipConvert={pendingClipConvert}
              onPendingClipHandled={() => setPendingClipConvert(null)}
              onJobsCountChange={setShortsCount}
              ideasCount={ideasCount}
              onIdeasCountChange={setIdeasCount}
            />
          )}

          {view === 'xthreads' && (
            <XThreadsView
              onOpenInStudio={(pid) => jumpToProducer(pid, 4)}
              onCountsChange={(c) => {
                if (c && typeof c.total === 'number') setXEligibleCount(c.total)
              }}
            />
          )}

          {legacyMounted && (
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
              className={cn(
                'block h-full w-full border-0 bg-[var(--bg)]',
                LEGACY_VIEWS.has(view) ? 'block' : 'hidden'
              )}
            />
          )}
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
        onGenerateBrief={async () => {
          navigate('studio:market_desk')
          const d = await api('POST', '/api/planner/brief/generate', {})
          if (d.error) toast.error(d.error)
          else toast.success("Scanning today's market news…")
        }}
      />

      <Toaster theme={theme} position="bottom-right" richColors={false} closeButton />
    </>
  )
}

function NavGroup({ label, children }) {
  return (
    <div>
      <div className="px-2.5 pb-1.5 text-[10.5px] font-semibold uppercase tracking-[0.07em] text-[var(--ink-muted)]">
        {label}
      </div>
      <nav className="space-y-0.5">{children}</nav>
    </div>
  )
}

function NavBtn({ icon: Icon, label, badge, active, onClick }) {
  return (
    <button
      type="button"
      onClick={onClick}
      className={cn(
        'flex w-full items-center justify-between rounded-[7px] px-2.5 py-1.5 text-[13px] cursor-pointer transition-colors',
        active
          ? 'bg-[var(--surface-active)] text-[var(--ink)] font-medium shadow-2xs'
          : 'text-[var(--ink-secondary)] hover:bg-[var(--surface-hover)] hover:text-[var(--ink)]'
      )}
    >
      <span className="flex items-center gap-2.5 min-w-0">
        <Icon className={cn('h-3.5 w-3.5 shrink-0', active ? 'text-[var(--ink)]' : 'opacity-75')} />
        <span className="truncate">{label}</span>
      </span>
      {badge && (
        <span className="font-mono-ui text-[10.5px] text-[var(--ink-muted)]">{badge}</span>
      )}
    </button>
  )
}

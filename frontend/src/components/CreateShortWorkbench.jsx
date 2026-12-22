import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { toast } from 'sonner'
import {
  Check,
  FileText,
  Film,
  FolderOpen,
  ImagePlus,
  Loader2,
  Pause,
  Play,
  RotateCcw,
  Scissors,
  Sliders,
  Sparkles,
  Subtitles,
  Trash2,
  Upload,
  Video,
  Wand2,
  X,
} from 'lucide-react'
import { api, apiUpload, pollBgTask } from '../lib/api'
import { cn } from '../lib/utils'

export const CAPTION_STYLE_PRESETS = [
  {
    id: 'word_cut',
    name: 'Word Cut',
    desc: 'Crisp 1–2 word pop · clean & spacious',
    defaultWords: 1,
    defaultSize: 70,
    defaultGap: 26,
    defaultTracking: 0.025,
    sample: ['Earnings', 'Beat'],
  },
  {
    id: 'clean_bold',
    name: 'Clean Bold',
    desc: 'Spacious white + gold/green/red accents',
    defaultWords: 3,
    defaultSize: 60,
    defaultGap: 26,
    defaultTracking: 0.025,
    sample: ['THIS', 'STOCK', 'SURGED'],
  },
  {
    id: 'marker_sweep',
    name: 'Marker Sweep',
    desc: 'Solid highlight pill behind active word',
    defaultWords: 3,
    defaultSize: 58,
    defaultGap: 24,
    defaultTracking: 0.02,
    sample: ['TO', 'GET', 'STARTED'],
  },
  {
    id: 'karaoke',
    name: 'Karaoke',
    desc: 'Bold outline + vivid green word pop',
    defaultWords: 3,
    defaultSize: 60,
    defaultGap: 24,
    defaultTracking: 0.02,
    sample: ['TO', 'GET', 'STARTED'],
  },
  {
    id: 'gold_box',
    name: 'Royal Gold Box',
    desc: 'Dark navy pill + brushed gold highlight',
    defaultWords: 3,
    defaultSize: 58,
    defaultGap: 24,
    defaultTracking: 0.02,
    sample: ['RECORD', 'FREE', 'CASH'],
  },
]

const LAYOUT_OPTIONS = [
  {
    id: 'floating_card',
    shortName: 'Floating Card',
    name: '9:16 Reframe + Motion Cards',
    desc: 'Full 9:16 vertical crop of your clip with floating motion graphics on top',
    defaultCaptionYPct: 72,
  },
  {
    id: 'presenter_cutout',
    shortName: 'Virtual Green',
    name: 'Virtual Green Screen + Slides',
    desc: 'RVM presenter cutout over full 9:16 animated slides & charts',
    defaultCaptionYPct: 58,
  },
  {
    id: 'split_media_top',
    shortName: 'Split Top',
    name: 'Split Screen (Media Top)',
    desc: 'Motion graphics on top half, presenter camera on bottom half',
    defaultCaptionYPct: 53,
  },
  {
    id: 'full_bleed_cutaway',
    shortName: 'Cutaway',
    name: 'Full-Bleed Cutaways',
    desc: 'Full 9:16 camera with full-screen motion graphic cutaways',
    defaultCaptionYPct: 72,
  },
  {
    id: 'dual_host_stack',
    shortName: 'Dual Host',
    name: 'Dual-Host Stack',
    desc: 'Top host + bottom host stack for 2-person livestreams',
    defaultCaptionYPct: 47,
  },
]

const DEFAULT_CAPTION_Y_BY_LAYOUT = Object.fromEntries(
  LAYOUT_OPTIONS.map((o) => [o.id, o.defaultCaptionYPct])
)

const PREVIEW_SAMPLE_PHRASES = [
  ['Wall', 'Street', 'missed', 'this'],
  ['Revenue', 'jumped', 'forty', 'percent'],
  ['Look', 'at', 'the', 'margins'],
  ['Here', 'is', 'why', 'now'],
]

function fmtClock(sec) {
  const s = Math.max(0, Number(sec || 0))
  const m = Math.floor(s / 60)
  const r = Math.floor(s % 60)
  const tenths = Math.floor((s - Math.floor(s)) * 10)
  return `${m}:${String(r).padStart(2, '0')}.${tenths}`
}

function fmtHMS(sec) {
  const s = Math.max(0, Math.floor(Number(sec || 0)))
  const h = Math.floor(s / 3600)
  const m = Math.floor((s % 3600) / 60)
  const r = s % 60
  return `${h}:${String(m).padStart(2, '0')}:${String(r).padStart(2, '0')}`
}

function guessTitleAndTicker(filename) {
  const stem = String(filename || '')
    .replace(/\.[^.]+$/, '')
    .replace(/^shorts?[-_\s]+/i, '')
    .replace(/[_-]+/g, ' ')
    .trim()
  const knownTickers = ['MU', 'NVDA', 'SOFI', 'NBIS', 'BMNR', 'GOOGL', 'META', 'AAPL', 'MSFT', 'AMZN', 'TSLA', 'PLTR', 'AMD', 'AVGO', 'HOOD', 'RKLB', 'ONDS', 'CRDO', 'TTWO', 'NOW', 'BTC', 'ETH']
  const upperWords = stem.toUpperCase().split(/\s+/)
  const foundTicker = upperWords.find((w) => knownTickers.includes(w)) || ''
  const title = stem
    ? stem.replace(/\b\w/g, (c) => c.toUpperCase()).slice(0, 80)
    : 'Untitled Short'
  return { title, ticker: foundTicker }
}

/**
 * Compute kept [start, end] segments from rangeStart..rangeEnd minus any cutRanges.
 */
function computeKeptSegments(rangeStart, rangeEnd, cutRanges) {
  const r0 = Math.max(0, Number(rangeStart || 0))
  const r1 = Math.max(r0, Number(rangeEnd || 0))
  if (r1 - r0 < 0.25) return []
  const cuts = (cutRanges || [])
    .map((c) => ({
      start: Math.max(r0, Math.min(r1, Number(c.start))),
      end: Math.max(r0, Math.min(r1, Number(c.end))),
    }))
    .filter((c) => c.end - c.start >= 0.15)
    .sort((a, b) => a.start - b.start)

  // Merge overlapping cuts
  const mergedCuts = []
  for (const c of cuts) {
    if (!mergedCuts.length || c.start > mergedCuts[mergedCuts.length - 1].end) {
      mergedCuts.push({ ...c })
    } else {
      mergedCuts[mergedCuts.length - 1].end = Math.max(mergedCuts[mergedCuts.length - 1].end, c.end)
    }
  }

  const kept = []
  let cursor = r0
  for (const c of mergedCuts) {
    if (c.start - cursor >= 0.25) {
      kept.push({ start: Number(cursor.toFixed(2)), end: Number(c.start.toFixed(2)), role: 'story' })
    }
    cursor = Math.max(cursor, c.end)
  }
  if (r1 - cursor >= 0.25) {
    kept.push({ start: Number(cursor.toFixed(2)), end: Number(r1.toFixed(2)), role: 'story' })
  }
  return kept
}

export default function CreateShortWorkbench({
  projects = [],
  onCreated,
  pollMineTask,
}) {
  const [media, setMedia] = useState(null) // { video_path, filename, width, height, duration, fps, size_mb, is_horizontal, preview_url, filmstrip_url }
  const [probing, setProbing] = useState(false)
  const [dragOver, setDragOver] = useState(false)

  // Step 2: Cut mode ('as_is' | 'manual' | 'ai')
  const [cutMode, setCutMode] = useState('as_is')
  const [rangeStart, setRangeStart] = useState(0)
  const [rangeEnd, setRangeEnd] = useState(0)
  const [cutRanges, setCutRanges] = useState([]) // [{ id, start, end }]
  const [pendingCutStart, setPendingCutStart] = useState(null)

  // Step 3: Captions
  const [captionsEnabled, setCaptionsEnabled] = useState(true)
  const [captionStyle, setCaptionStyle] = useState('word_cut')
  const [captionFontSize, setCaptionFontSize] = useState(70)
  const [captionWordGap, setCaptionWordGap] = useState(26)
  const [captionTracking, setCaptionTracking] = useState(0.025)
  const [maxWordsPerLine, setMaxWordsPerLine] = useState(1)
  const [captionYByLayout, setCaptionYByLayout] = useState(() => ({ ...DEFAULT_CAPTION_Y_BY_LAYOUT }))

  // Step 4: Layout, Motion Graphics, Metadata
  const [layout, setLayout] = useState('floating_card')
  const captionYPct = captionYByLayout[layout] ?? DEFAULT_CAPTION_Y_BY_LAYOUT[layout] ?? 72
  const setCaptionYPct = useCallback((nextPct) => {
    const clamped = Math.max(20, Math.min(88, Math.round(Number(nextPct || 72))))
    setCaptionYByLayout((prev) => ({ ...prev, [layout]: clamped }))
  }, [layout])
  const selectLayout = useCallback((nextLayout) => {
    setLayout(nextLayout)
  }, [])
  const [addMotionGraphics, setAddMotionGraphics] = useState(true)
  const [motionDensity, setMotionDensity] = useState('high')
  const [speakerFocus, setSpeakerFocus] = useState('auto') // 'auto' | 'left' | 'right'
  const [panX, setPanX] = useState(50) // 0..100% horizontal object-position for 16:9 -> 9:16 preview
  const selectSpeakerFocus = useCallback((nextFocus) => {
    setSpeakerFocus(nextFocus)
    if (nextFocus === 'left') setPanX(25)
    else if (nextFocus === 'right') setPanX(75)
    else setPanX(50)
  }, [])
  const [title, setTitle] = useState('')
  const [ticker, setTicker] = useState('')
  const [projectId, setProjectId] = useState('')

  // Step 5: Optional Custom Visual Assets (DaVinci MGs, charts, screenshots) & Research / Exact Script Notes
  const [customAssets, setCustomAssets] = useState([])
  const [uploadingAsset, setUploadingAsset] = useState(false)
  const [assetDragOver, setAssetDragOver] = useState(false)
  const [researchNotes, setResearchNotes] = useState('')

  // Video preview player state
  const videoRef = useRef(null)
  const fileInputRef = useRef(null)
  const assetInputRef = useRef(null)
  const filmstripRef = useRef(null)
  const [isPlaying, setIsPlaying] = useState(false)
  const [currentTime, setCurrentTime] = useState(0)
  const [previewTick, setPreviewTick] = useState(0)

  // Create submission state
  const [creating, setCreating] = useState(false)
  const [createStatus, setCreateStatus] = useState('')

  // Gentle animation tick so the live caption preview cycles words even while paused
  useEffect(() => {
    const id = setInterval(() => setPreviewTick((n) => n + 1), 650)
    return () => clearInterval(id)
  }, [])

  const applyProbeResult = useCallback((res) => {
    setMedia(res)
    const dur = Number(res.duration || 0)
    setRangeStart(0)
    setRangeEnd(dur)
    setCutRanges([])
    setPendingCutStart(null)
    setCurrentTime(0)
    setIsPlaying(false)
    setPanX(50)
    const guessed = guessTitleAndTicker(res.filename)
    setTitle(guessed.title)
    setTicker(guessed.ticker)
    // Default to As-Is for pre-cut clips (<= 4 min), AI Auto-Cut for longer recordings
    setCutMode(dur > 240 ? 'ai' : 'as_is')
    // Floating Card keeps full-screen 9:16 framing for horizontal DaVinci exports
    setLayout(res.is_horizontal ? 'floating_card' : 'floating_card')
  }, [])

  const probeLocalPath = useCallback(async (videoPath) => {
    if (!videoPath) return
    setProbing(true)
    try {
      const res = await api('POST', '/api/shorts/probe-upload', { video_path: videoPath })
      if (res.error) {
        toast.error(res.error)
        return
      }
      applyProbeResult(res)
      toast.success(`Loaded ${res.filename} (${res.is_horizontal ? '16:9 → 9:16 preview ready' : '9:16 vertical'})`)
    } catch (err) {
      toast.error(err?.message || 'Could not load video')
    } finally {
      setProbing(false)
    }
  }, [applyProbeResult])

  const uploadBrowserFile = useCallback(async (file) => {
    if (!file) return
    setProbing(true)
    try {
      const fd = new FormData()
      fd.append('file', file)
      const res = await apiUpload('/api/shorts/probe-upload', fd)
      if (res.error) {
        toast.error(res.error || 'Upload failed')
        return
      }
      applyProbeResult(res)
      toast.success(`Loaded ${res.filename}`)
    } catch (err) {
      toast.error(err?.message || 'Failed to upload video')
    } finally {
      setProbing(false)
    }
  }, [applyProbeResult])

  const uploadCustomAssetFiles = useCallback(async (fileList) => {
    const files = Array.from(fileList || []).filter(Boolean)
    if (!files.length) return
    setUploadingAsset(true)
    let added = 0
    try {
      for (const file of files) {
        const fd = new FormData()
        fd.append('file', file)
        const res = await apiUpload('/api/shorts/upload-asset', fd)
        if (!res || res.error) {
          toast.error(`${file.name}: ${res?.error || 'Upload failed'}`)
          continue
        }
        setCustomAssets((prev) => [
          ...prev,
          {
            id: res.id,
            kind: res.kind || 'image',
            filename: res.filename || file.name,
            path: res.path,
            size_mb: res.size_mb || 0,
            duration: res.duration || 0,
            preview_url: res.preview_url || '',
            note: '',
            fit: 'contain',
            audio_mode: 'broll_muted',
          },
        ])
        added += 1
      }
      if (added > 0) {
        toast.success(`Attached ${added} visual asset${added === 1 ? '' : 's'} — AI Director will place ${added === 1 ? 'it' : 'them'} automatically!`)
      }
    } catch (err) {
      toast.error(err?.message || 'Could not upload visual asset')
    } finally {
      setUploadingAsset(false)
    }
  }, [])

  const updateCustomAsset = useCallback((assetId, patch) => {
    setCustomAssets((prev) => prev.map((a) => (a.id === assetId ? { ...a, ...patch } : a)))
  }, [])

  const removeCustomAsset = useCallback((assetId) => {
    setCustomAssets((prev) => prev.filter((a) => a.id !== assetId))
  }, [])

  const pickMacFile = async () => {
    try {
      const res = await api('POST', '/api/snipcut/pick-file')
      if (res?.fallback || res?.error) {
        fileInputRef.current?.click()
        return
      }
      if (!res?.cancelled && res?.path) {
        await probeLocalPath(res.path)
      }
    } catch {
      fileInputRef.current?.click()
    }
  }

  // Handle native Finder drop on the Create Short workbench
  useEffect(() => {
    const prev = window.ccHandleNativeDrop
    window.ccHandleNativeDrop = (items) => {
      if (Array.isArray(items) && items.length > 0) {
        const first = items.find((it) => !it.is_dir && /\.(mp4|mov|mkv|webm|m4v)$/i.test(it.path || ''))
        if (first?.path) {
          probeLocalPath(first.path)
          return
        }
      }
      if (typeof prev === 'function') prev(items)
    }
    return () => {
      window.ccHandleNativeDrop = prev
    }
  }, [probeLocalPath])

  const selectCaptionPreset = (presetId) => {
    const p = CAPTION_STYLE_PRESETS.find((x) => x.id === presetId)
    if (!p) return
    setCaptionsEnabled(true)
    setCaptionStyle(p.id)
    setMaxWordsPerLine(p.defaultWords)
    setCaptionFontSize(p.defaultSize)
    setCaptionWordGap(p.defaultGap)
    setCaptionTracking(p.defaultTracking)
  }

  const keptSegments = useMemo(() => {
    if (!media) return []
    if (cutMode !== 'manual') {
      return [{ start: 0, end: Number(media.duration || 0), role: 'story' }]
    }
    return computeKeptSegments(rangeStart, rangeEnd, cutRanges)
  }, [media, cutMode, rangeStart, rangeEnd, cutRanges])

  const keptDuration = useMemo(
    () => keptSegments.reduce((acc, s) => acc + Math.max(0, s.end - s.start), 0),
    [keptSegments]
  )

  const seekTo = useCallback((sec) => {
    const dur = Number(media?.duration || 0)
    const clamped = Math.max(0, Math.min(dur, Number(sec || 0)))
    setCurrentTime(clamped)
    if (videoRef.current && Math.abs(videoRef.current.currentTime - clamped) > 0.05) {
      videoRef.current.currentTime = clamped
    }
  }, [media])

  const togglePlay = () => {
    const v = videoRef.current
    if (!v || !media) return
    if (v.paused) {
      if (cutMode === 'manual' && (v.currentTime < rangeStart || v.currentTime >= rangeEnd - 0.1)) {
        v.currentTime = rangeStart
      }
      v.play().catch(() => {})
    } else {
      v.pause()
    }
  }

  // Skip cut-out middle ranges & clamp to rangeStart..rangeEnd during manual playback
  const handleTimeUpdate = () => {
    const v = videoRef.current
    if (!v) return
    const t = v.currentTime
    if (cutMode === 'manual') {
      if (t >= rangeEnd - 0.05 && rangeEnd > 0) {
        v.pause()
        v.currentTime = rangeStart
        setCurrentTime(rangeStart)
        setIsPlaying(false)
        return
      }
      for (const c of cutRanges) {
        if (t >= c.start && t < c.end - 0.05) {
          v.currentTime = c.end
          setCurrentTime(c.end)
          return
        }
      }
    }
    setCurrentTime(t)
  }

  const handleFilmstripClick = (e) => {
    if (!filmstripRef.current || !media?.duration) return
    const rect = filmstripRef.current.getBoundingClientRect()
    const frac = Math.max(0, Math.min(1, (e.clientX - rect.left) / rect.width))
    seekTo(frac * media.duration)
  }

  const markCutAction = () => {
    if (!media) return
    if (pendingCutStart === null) {
      setPendingCutStart(Number(currentTime.toFixed(2)))
      toast.info(`Cut start marked at ${fmtClock(currentTime)} — scrub to cut end and click Cut Out`)
      return
    }
    const a = Math.min(pendingCutStart, currentTime)
    const b = Math.max(pendingCutStart, currentTime)
    if (b - a < 0.25) {
      toast.error('Move playhead at least 0.3s away to cut a section')
      return
    }
    setCutRanges((prev) => [...prev, { id: `${Date.now()}`, start: Number(a.toFixed(2)), end: Number(b.toFixed(2)) }])
    setPendingCutStart(null)
    toast.success(`Cut out ${fmtClock(a)} → ${fmtClock(b)}`)
  }

  // Live animated sample caption words on the 9:16 preview
  const livePreviewCaption = useMemo(() => {
    const phrase = PREVIEW_SAMPLE_PHRASES[Math.floor(previewTick / 4) % PREVIEW_SAMPLE_PHRASES.length]
    const n = Math.max(1, Math.min(4, maxWordsPerLine))
    const slice = phrase.slice(0, n)
    const activeIdx = previewTick % slice.length
    return { words: slice, activeIdx }
  }, [previewTick, maxWordsPerLine])

  const handleCreate = async () => {
    if (!media?.video_path) {
      toast.error('Upload or select a video file first')
      return
    }
    if (cutMode === 'manual' && keptDuration < 1.0) {
      toast.error('Keep at least 1 second of video before creating')
      return
    }

    const effectiveCaptionStyle = captionsEnabled ? captionStyle : 'off'
    const captionY1920 = Math.round((captionYPct / 100) * 1920)
    const cleanTitle = (title || '').trim()
    const cleanTicker = (ticker || '').trim().toUpperCase()

    setCreating(true)
    setCreateStatus(
      cutMode === 'ai' && media.duration > 240
        ? 'Scanning full video on M4 GPU & mining Shorts…'
        : 'Aligning 20ms WhisperX captions & adding motion graphics…'
    )

    try {
      // Long video (>4 min) in AI mode -> run full AI Shorts Miner
      if (cutMode === 'ai' && media.duration > 240) {
        const start = await api('POST', '/api/shorts/mine/video', {
          video_path: media.video_path,
          project_id: projectId,
          ticker: cleanTicker,
          title: cleanTitle,
          count: 0,
          use_llm: true,
          async: true,
        })
        if (start.error) throw new Error(start.error)
        const res = start.task_id && pollMineTask
          ? await pollMineTask(start.task_id, 'create_workbench', 'Mining Shorts')
          : start
        if (res.error) throw new Error(res.error)
        const firstId = res.jobs?.[0]?.id
        // Apply selected caption style & layout to newly mined Short(s)
        if (Array.isArray(res.jobs)) {
          let failed = 0
          for (const j of res.jobs) {
            const saved = await api('PUT', `/api/shorts/jobs/${j.id}`, {
              layout,
              spec: {
                layout_chosen: true,
                caption_style: effectiveCaptionStyle,
                caption_font_size: captionFontSize,
                caption_word_gap: captionWordGap,
                caption_letter_spacing: captionTracking,
                max_words_per_line: maxWordsPerLine,
                caption_y: captionY1920,
                speaker_focus: speakerFocus,
                motion_density: motionDensity,
                research_notes: researchNotes.trim(),
                ...(customAssets.length ? { custom_assets: customAssets } : {}),
              },
            })
            if (saved.error) failed += 1
          }
          if (failed) toast.error(`Could not apply your style to ${failed} Short(s)`)
          if (customAssets.length || researchNotes.trim()) {
            toast.info('Your visuals and notes are attached, and get used in the ones you say yes to.')
          }
        }
        toast.success(`Found ${res.jobs?.length || 0} idea${res.jobs?.length === 1 ? '' : 's'} for you to pick from`)
        if (onCreated) await onCreated(firstId, true)
        return
      }

      // As-Is, Manual Trim/Cut, or AI Tightening on a Short clip -> direct import + motion graphics + render!
      const payload = {
        video_path: media.video_path,
        project_id: projectId,
        ticker: cleanTicker,
        title: cleanTitle,
        layout,
        allow_ai_cuts: cutMode === 'ai',
        auto_direct: addMotionGraphics,
        auto_render: true,
        use_llm: true,
        async: true,
        caption_style: effectiveCaptionStyle,
        caption_font_size: captionFontSize,
        caption_word_gap: captionWordGap,
        caption_letter_spacing: captionTracking,
        max_words_per_line: maxWordsPerLine,
        caption_y: captionY1920,
        motion_density: motionDensity,
        speaker_focus: speakerFocus,
        custom_assets: customAssets,
        research_notes: researchNotes.trim(),
        ...(cutMode === 'manual' ? { segments: keptSegments } : {}),
      }

      const start = await api('POST', '/api/shorts/import-edited', payload)
      if (start.error) throw new Error(start.error)

      const result = start.task_id
        ? await pollBgTask(start, (st) => {
            if (st?.message) setCreateStatus(st.message)
          })
        : start
      if (result?.error) throw new Error(result.error)

      const newJobId = result?.job?.id
      toast.success(result?.message || 'Short created — rendering 9:16 with motion graphics!')
      if (onCreated) await onCreated(newJobId)
    } catch (err) {
      toast.error(err?.message || 'Could not create Short')
    } finally {
      setCreating(false)
      setCreateStatus('')
    }
  }

  const activePresetMeta = CAPTION_STYLE_PRESETS.find((p) => p.id === captionStyle) || CAPTION_STYLE_PRESETS[0]
  const dur = Number(media?.duration || 0)

  return (
    <div className="flex-1 min-h-0 overflow-y-auto px-5 py-5">
      <input
        ref={fileInputRef}
        type="file"
        accept=".mp4,.mov,.mkv,.webm,.m4v"
        className="hidden"
        onChange={(e) => {
          const f = e.target.files?.[0]
          if (f) uploadBrowserFile(f)
          e.target.value = ''
        }}
      />
      <input
        ref={assetInputRef}
        type="file"
        multiple
        accept=".png,.jpg,.jpeg,.webp,.mp4,.mov,.m4v,.webm,.mkv"
        className="hidden"
        onChange={(e) => {
          if (e.target.files?.length) uploadCustomAssetFiles(e.target.files)
          e.target.value = ''
        }}
      />

      <div className="mx-auto max-w-6xl grid grid-cols-1 lg:grid-cols-[minmax(0,1fr)_340px] gap-6 items-start">
        {/* ==================== LEFT COLUMN: OPUSCLIP-STYLE CONTROLS ==================== */}
        <div className="space-y-4">
          {/* 1. UPLOAD / SOURCE FILE CARD */}
          {!media ? (
            <div
              onDragOver={(e) => { e.preventDefault(); setDragOver(true) }}
              onDragLeave={() => setDragOver(false)}
              onDrop={(e) => {
                e.preventDefault()
                setDragOver(false)
                const f = e.dataTransfer?.files?.[0]
                if (f) uploadBrowserFile(f)
              }}
              className={cn(
                'surface-card rounded-[14px] border-2 border-dashed p-10 text-center transition-colors',
                dragOver ? 'border-amber-400 bg-amber-500/8' : 'border-[var(--border-strong)]'
              )}
            >
              <div className="mx-auto mb-3 flex h-12 w-12 items-center justify-center rounded-full bg-amber-500/12 text-amber-300">
                {probing ? <Loader2 className="h-6 w-6 animate-spin" /> : <Upload className="h-6 w-6" />}
              </div>
              <h2 className="text-[16px] font-semibold">Upload a Horizontal or Vertical Video</h2>
              <p className="mt-1 text-[12.5px] text-[var(--ink-secondary)] max-w-md mx-auto">
                Drop a pre-cut DaVinci Resolve export (16:9 horizontal or 9:16 vertical) or a longer clip — preview in 9:16, pick your caption style, cut or keep as-is, and render with motion graphics.
              </p>
              <div className="mt-5 flex items-center justify-center gap-2.5">
                <button
                  type="button"
                  disabled={probing}
                  onClick={pickMacFile}
                  className="flex h-9 items-center gap-2 rounded-[9px] bg-[var(--ink)] px-4 text-[13px] font-semibold text-[var(--surface)] hover:opacity-90 cursor-pointer disabled:opacity-50"
                >
                  <FolderOpen className="h-4 w-4" />
                  <span>{probing ? 'Loading video…' : 'Choose Video File'}</span>
                </button>
              </div>
              <div className="mt-2.5 text-[11px] text-[var(--ink-muted)]">
                Supports .mp4 · .mov · .mkv · 100% local on M4 Max
              </div>
            </div>
          ) : (
            <div className="surface-card rounded-[14px] p-4 space-y-3">
              <div className="flex items-center justify-between gap-3">
                <div className="flex items-center gap-2.5 min-w-0">
                  <span className="rounded-[6px] bg-[var(--surface-active)] px-2 py-0.5 font-mono-ui text-[11px] font-semibold text-[var(--ink)]">
                    {media.height >= 2000 ? '4K' : `${media.height}p`}
                  </span>
                  <span className="truncate text-[13.5px] font-medium">{media.filename}</span>
                  <span className="shrink-0 rounded-full border border-sky-500/35 bg-sky-500/10 px-2 py-0.5 font-mono-ui text-[10.5px] text-sky-300">
                    {media.is_horizontal ? '16:9 → 9:16' : '9:16'}
                  </span>
                  <span className="shrink-0 font-mono-ui text-[11px] text-[var(--ink-muted)]">
                    {fmtHMS(dur)} · {media.size_mb} MB
                  </span>
                </div>
                <button
                  type="button"
                  onClick={() => { setMedia(null); setCutRanges([]); setPendingCutStart(null) }}
                  title="Replace video"
                  className="flex h-8 w-8 shrink-0 items-center justify-center rounded-[8px] border border-[var(--border-strong)] bg-[var(--surface-subtle)] text-[var(--ink-secondary)] hover:text-rose-400 cursor-pointer"
                >
                  <Trash2 className="h-3.5 w-3.5" />
                </button>
              </div>

              {/* 2. CUT MODE SELECTOR */}
              <div className="pt-1">
                <div className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-muted)] mb-2">
                  1. Cutting Mode
                </div>
                <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
                  {[
                    {
                      id: 'as_is',
                      label: 'As-Is (No Cuts)',
                      desc: 'Keep your exact DaVinci cut untouched',
                      icon: Check,
                    },
                    {
                      id: 'manual',
                      label: 'Manual Cut / Trim',
                      desc: 'Scrub timeline, trim ends & cut middle parts',
                      icon: Scissors,
                    },
                    {
                      id: 'ai',
                      label: 'AI Auto-Cut',
                      desc: dur > 240 ? 'Mine best 50s–2m45s Shorts from full video' : 'AI tightens dead air & filler pauses',
                      icon: Sparkles,
                    },
                  ].map((m) => {
                    const Icon = m.icon
                    const active = cutMode === m.id
                    return (
                      <button
                        key={m.id}
                        type="button"
                        onClick={() => setCutMode(m.id)}
                        className={cn(
                          'flex flex-col items-start rounded-[10px] border p-3 text-left transition-colors cursor-pointer',
                          active
                            ? 'border-amber-400/70 bg-amber-500/10'
                            : 'border-[var(--border-strong)] bg-[var(--surface-subtle)] hover:bg-[var(--surface-hover)]'
                        )}
                      >
                        <div className="flex items-center gap-1.5 text-[12.5px] font-semibold">
                          <Icon className={cn('h-3.5 w-3.5', active ? 'text-amber-300' : 'text-[var(--ink-muted)]')} />
                          <span>{m.label}</span>
                        </div>
                        <div className="mt-1 text-[11px] text-[var(--ink-secondary)] leading-snug">{m.desc}</div>
                      </button>
                    )
                  })}
                </div>
              </div>

              {/* FILMSTRIP SCRUBBER & MANUAL CUT TIMELINE */}
              {cutMode === 'manual' && dur > 0 && (
                <div className="rounded-[10px] border border-[var(--border-strong)] bg-[var(--surface-subtle)] p-3.5 space-y-3">
                  <div className="flex items-center justify-between text-[11.5px]">
                    <span className="font-medium text-[var(--ink)]">Adjust range &amp; cut sections</span>
                    <span className="font-mono-ui text-amber-300">
                      Kept: {fmtClock(keptDuration)} / {fmtClock(dur)} ({keptSegments.length} part{keptSegments.length === 1 ? '' : 's'})
                    </span>
                  </div>

                  {/* Interactive Filmstrip Track */}
                  <div
                    ref={filmstripRef}
                    onClick={handleFilmstripClick}
                    className="relative h-14 w-full overflow-hidden rounded-[8px] border border-[var(--border-strong)] bg-black cursor-pointer select-none"
                  >
                    {media.filmstrip_url ? (
                      <img
                        src={media.filmstrip_url}
                        alt="Timeline filmstrip"
                        draggable={false}
                        className="h-full w-full object-cover opacity-85 pointer-events-none"
                      />
                    ) : (
                      <div className="h-full w-full bg-gradient-to-r from-slate-900 via-slate-800 to-slate-900" />
                    )}

                    {/* Dimmed trimmed-out head & tail */}
                    <div
                      className="absolute inset-y-0 left-0 bg-black/75 border-r-2 border-amber-400 pointer-events-none"
                      style={{ width: `${(rangeStart / dur) * 100}%` }}
                    />
                    <div
                      className="absolute inset-y-0 right-0 bg-black/75 border-l-2 border-amber-400 pointer-events-none"
                      style={{ width: `${Math.max(0, (1 - rangeEnd / dur) * 100)}%` }}
                    />

                    {/* Red cut-out middle sections */}
                    {cutRanges.map((c) => (
                      <div
                        key={c.id}
                        className="absolute inset-y-0 bg-rose-500/55 border-x border-rose-300/90 pointer-events-none"
                        style={{
                          left: `${(c.start / dur) * 100}%`,
                          width: `${Math.max(0.6, ((c.end - c.start) / dur) * 100)}%`,
                        }}
                      />
                    ))}

                    {/* Pending cut start marker */}
                    {pendingCutStart !== null && (
                      <div
                        className="absolute inset-y-0 w-0.5 bg-rose-400 pointer-events-none"
                        style={{ left: `${(pendingCutStart / dur) * 100}%` }}
                      />
                    )}

                    {/* Live playhead */}
                    <div
                      className="absolute inset-y-0 w-0.5 bg-white shadow-[0_0_8px_#fff] pointer-events-none"
                      style={{ left: `${(currentTime / dur) * 100}%` }}
                    />
                  </div>

                  {/* Trim Start / Playhead / Trim End Controls */}
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-[11.5px]">
                    <div className="space-y-1">
                      <div className="flex items-center justify-between">
                        <span className="text-[var(--ink-secondary)]">Start: <strong className="font-mono-ui text-[var(--ink)]">{fmtClock(rangeStart)}</strong></span>
                        <button
                          type="button"
                          onClick={() => setRangeStart(Math.min(currentTime, Math.max(0, rangeEnd - 0.5)))}
                          className="text-[11px] text-sky-300 hover:underline cursor-pointer"
                        >
                          Set to playhead
                        </button>
                      </div>
                      <input
                        type="range"
                        min={0}
                        max={Math.max(0.5, rangeEnd - 0.5)}
                        step={0.1}
                        value={rangeStart}
                        onChange={(e) => {
                          const v = Number(e.target.value)
                          setRangeStart(v)
                          seekTo(v)
                        }}
                        className="w-full accent-amber-400"
                      />
                    </div>
                    <div className="space-y-1">
                      <div className="flex items-center justify-between">
                        <span className="text-[var(--ink-secondary)]">End: <strong className="font-mono-ui text-[var(--ink)]">{fmtClock(rangeEnd)}</strong></span>
                        <button
                          type="button"
                          onClick={() => setRangeEnd(Math.max(currentTime, Math.min(dur, rangeStart + 0.5)))}
                          className="text-[11px] text-sky-300 hover:underline cursor-pointer"
                        >
                          Set to playhead
                        </button>
                      </div>
                      <input
                        type="range"
                        min={Math.min(dur, rangeStart + 0.5)}
                        max={dur}
                        step={0.1}
                        value={rangeEnd}
                        onChange={(e) => {
                          const v = Number(e.target.value)
                          setRangeEnd(v)
                          seekTo(v)
                        }}
                        className="w-full accent-amber-400"
                      />
                    </div>
                  </div>

                  {/* Cut Middle Section Toolbar */}
                  <div className="flex flex-wrap items-center gap-2 pt-1 border-t border-[var(--border)]">
                    <button
                      type="button"
                      onClick={markCutAction}
                      className={cn(
                        'flex h-7 items-center gap-1.5 rounded-[7px] border px-2.5 text-[11.5px] font-medium cursor-pointer',
                        pendingCutStart !== null
                          ? 'border-rose-400 bg-rose-500/20 text-rose-200'
                          : 'border-[var(--border-strong)] bg-[var(--surface)] text-[var(--ink)] hover:bg-[var(--surface-hover)]'
                      )}
                    >
                      <Scissors className="h-3.5 w-3.5" />
                      <span>
                        {pendingCutStart !== null
                          ? `Cut Out (${fmtClock(pendingCutStart)} → ${fmtClock(currentTime)})`
                          : `Mark Cut Start @ ${fmtClock(currentTime)}`}
                      </span>
                    </button>
                    {pendingCutStart !== null && (
                      <button
                        type="button"
                        onClick={() => setPendingCutStart(null)}
                        className="h-7 rounded-[7px] border border-[var(--border-strong)] px-2 text-[11px] text-[var(--ink-secondary)] hover:text-[var(--ink)] cursor-pointer"
                      >
                        Cancel
                      </button>
                    )}
                    {(cutRanges.length > 0 || rangeStart > 0 || rangeEnd < dur) && (
                      <button
                        type="button"
                        onClick={() => { setRangeStart(0); setRangeEnd(dur); setCutRanges([]); setPendingCutStart(null) }}
                        className="ml-auto flex h-7 items-center gap-1 rounded-[7px] border border-[var(--border-strong)] px-2 text-[11px] text-[var(--ink-secondary)] hover:text-[var(--ink)] cursor-pointer"
                      >
                        <RotateCcw className="h-3 w-3" />
                        <span>Reset cuts</span>
                      </button>
                    )}
                  </div>

                  {cutRanges.length > 0 && (
                    <div className="flex flex-wrap gap-1.5">
                      {cutRanges.map((c) => (
                        <span
                          key={c.id}
                          className="inline-flex items-center gap-1.5 rounded-full border border-rose-500/40 bg-rose-500/12 px-2.5 py-0.5 font-mono-ui text-[11px] text-rose-200"
                        >
                          <span>Cut {fmtClock(c.start)}–{fmtClock(c.end)}</span>
                          <button
                            type="button"
                            onClick={() => setCutRanges((prev) => prev.filter((x) => x.id !== c.id))}
                            className="hover:text-white cursor-pointer"
                          >
                            <X className="h-3 w-3" />
                          </button>
                        </span>
                      ))}
                    </div>
                  )}
                </div>
              )}
            </div>
          )}

          {/* 3. CAPTIONS STYLE & SPACING CARD (OPUSCLIP STYLE) */}
          <div className="surface-card rounded-[14px] p-4 space-y-3.5">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <Subtitles className="h-4 w-4 text-amber-300" />
                <span className="text-[13.5px] font-semibold">Captions</span>
                <span className="text-[11px] text-[var(--ink-muted)]">WhisperX 20ms word sync</span>
              </div>
              <button
                type="button"
                onClick={() => setCaptionsEnabled((v) => !v)}
                className={cn(
                  'relative h-6 w-11 rounded-full transition-colors cursor-pointer',
                  captionsEnabled ? 'bg-emerald-500' : 'bg-[var(--border-strong)]'
                )}
                aria-label="Toggle captions"
              >
                <span
                  className={cn(
                    'absolute top-0.5 left-0.5 h-5 w-5 rounded-full bg-white transition-transform',
                    captionsEnabled && 'translate-x-5'
                  )}
                />
              </button>
            </div>

            {captionsEnabled && (
              <>
                {/* Visual Preset Cards */}
                <div className="grid grid-cols-2 sm:grid-cols-5 gap-2">
                  {CAPTION_STYLE_PRESETS.map((p) => {
                    const selected = captionStyle === p.id
                    return (
                      <button
                        key={p.id}
                        type="button"
                        onClick={() => selectCaptionPreset(p.id)}
                        className={cn(
                          'flex flex-col items-center rounded-[11px] border p-2.5 text-center transition-all cursor-pointer',
                          selected
                            ? 'border-white bg-white/10 ring-1 ring-white/40'
                            : 'border-[var(--border-strong)] bg-[var(--surface-subtle)] hover:bg-[var(--surface-hover)]'
                        )}
                      >
                        <div className="flex h-14 w-full items-center justify-center rounded-[7px] bg-[#1b1c22] px-1.5 overflow-hidden">
                          {p.id === 'word_cut' && (
                            <span className="text-[15px] font-extrabold tracking-wide text-white drop-shadow">
                              Earnings
                            </span>
                          )}
                          {p.id === 'clean_bold' && (
                            <span className="text-[11px] font-black tracking-wider uppercase text-white leading-tight">
                              STOCK <span className="text-[#F3CC7E]">SURGED</span>
                            </span>
                          )}
                          {p.id === 'marker_sweep' && (
                            <span className="text-[10.5px] font-black tracking-wider uppercase text-white leading-tight">
                              TO <span className="rounded bg-[#A78BFA] px-1 py-0.5 text-[#070B1E]">START</span>
                            </span>
                          )}
                          {p.id === 'karaoke' && (
                            <span className="text-[11px] font-black tracking-wider uppercase text-white leading-tight drop-shadow-[0_2px_0_#000]">
                              <span className="text-[#22C55E]">TO</span> GET
                            </span>
                          )}
                          {p.id === 'gold_box' && (
                            <span className="rounded-md border border-amber-400/50 bg-[#050920] px-1.5 py-0.5 text-[10px] font-black tracking-wider uppercase text-white">
                              FREE <span className="rounded bg-[#F3CC7E] px-1 text-[#050B2F]">CASH</span>
                            </span>
                          )}
                        </div>
                        <span className="mt-2 text-[11.5px] font-medium leading-tight">{p.name}</span>
                      </button>
                    )
                  })}
                </div>

                {/* Spacing & Layout Fine-Tune Controls (prevents squished captions!) */}
                <div className="grid grid-cols-2 sm:grid-cols-5 gap-3 rounded-[10px] border border-[var(--border)] bg-[var(--surface-subtle)] p-3 text-[11px]">
                  <div>
                    <div className="flex justify-between text-[var(--ink-secondary)] mb-1">
                      <span>Word Spacing</span>
                      <span className="font-mono-ui text-[var(--ink)]">{captionWordGap}px</span>
                    </div>
                    <input
                      type="range" min={14} max={44} step={2}
                      value={captionWordGap}
                      onChange={(e) => setCaptionWordGap(Number(e.target.value))}
                      className="w-full accent-amber-400"
                    />
                  </div>
                  <div>
                    <div className="flex justify-between text-[var(--ink-secondary)] mb-1">
                      <span>Letter Track</span>
                      <span className="font-mono-ui text-[var(--ink)]">{(captionTracking * 100).toFixed(1)}%</span>
                    </div>
                    <input
                      type="range" min={0} max={0.08} step={0.005}
                      value={captionTracking}
                      onChange={(e) => setCaptionTracking(Number(e.target.value))}
                      className="w-full accent-amber-400"
                    />
                  </div>
                  <div>
                    <div className="flex justify-between text-[var(--ink-secondary)] mb-1">
                      <span>Font Size</span>
                      <span className="font-mono-ui text-[var(--ink)]">{captionFontSize}px</span>
                    </div>
                    <input
                      type="range" min={42} max={84} step={2}
                      value={captionFontSize}
                      onChange={(e) => setCaptionFontSize(Number(e.target.value))}
                      className="w-full accent-amber-400"
                    />
                  </div>
                  <div>
                    <div className="flex justify-between text-[var(--ink-secondary)] mb-1">
                      <span>Vertical Y</span>
                      <span className="font-mono-ui text-[var(--ink)]">{captionYPct}%</span>
                    </div>
                    <input
                      type="range" min={20} max={88} step={1}
                      value={captionYPct}
                      onChange={(e) => setCaptionYPct(Number(e.target.value))}
                      className="w-full accent-amber-400"
                    />
                    <div className="mt-1 flex items-center gap-1">
                      {[
                        { label: 'Top', pct: 28 },
                        { label: 'Mid', pct: 50 },
                        layout === 'presenter_cutout' ? { label: 'Above Head', pct: 58 } : { label: 'Below Face', pct: 75 },
                        { label: 'Low', pct: 83 },
                      ].map((pos) => (
                        <button
                          key={pos.label}
                          type="button"
                          onClick={() => setCaptionYPct(pos.pct)}
                          className={cn(
                            'rounded px-1.5 py-0.5 text-[9.5px] border cursor-pointer transition-colors',
                            Math.abs(captionYPct - pos.pct) <= 2
                              ? 'border-amber-400 bg-amber-500/20 text-amber-200 font-semibold'
                              : 'border-[var(--border-strong)] bg-[var(--surface)] text-[var(--ink-muted)] hover:text-[var(--ink)]'
                          )}
                        >
                          {pos.label}
                        </button>
                      ))}
                    </div>
                  </div>
                  <div>
                    <div className="text-[var(--ink-secondary)] mb-1">Words / Line</div>
                    <div className="flex gap-1">
                      {[1, 2, 3, 4].map((n) => (
                        <button
                          key={n}
                          type="button"
                          onClick={() => setMaxWordsPerLine(n)}
                          className={cn(
                            'flex-1 h-6 rounded-[5px] border font-mono-ui text-[11px] cursor-pointer',
                            maxWordsPerLine === n
                              ? 'border-amber-400 bg-amber-500/20 text-amber-200 font-semibold'
                              : 'border-[var(--border-strong)] bg-[var(--surface)] text-[var(--ink-secondary)]'
                          )}
                        >
                          {n}
                        </button>
                      ))}
                    </div>
                  </div>
                </div>
              </>
            )}
          </div>

          {/* 4. LAYOUT, MOTION GRAPHICS & METADATA CARD */}
          <div className="surface-card rounded-[14px] p-4 space-y-3">
            <div className="flex items-center justify-between gap-3 flex-wrap">
              <div className="flex items-center gap-2">
                <Sliders className="h-4 w-4 text-sky-300" />
                <span className="text-[13.5px] font-semibold">9:16 Layout &amp; Motion Graphics</span>
              </div>
              <div className="flex items-center gap-2.5 flex-wrap">
                <label className="flex items-center gap-2 text-[12px] cursor-pointer select-none">
                  <input
                    type="checkbox"
                    checked={addMotionGraphics}
                    onChange={(e) => setAddMotionGraphics(e.target.checked)}
                    className="accent-amber-400 cursor-pointer"
                  />
                  <Wand2 className="h-3.5 w-3.5 text-amber-300" />
                  <span>Add AI Motion Graphics</span>
                </label>
                {addMotionGraphics ? (
                  <select
                    value={motionDensity}
                    onChange={(e) => setMotionDensity(e.target.value)}
                    title="Motion Graphics Volume"
                    className="h-7 rounded-[6px] border border-[var(--border-strong)] bg-[var(--surface-subtle)] px-2 text-[11.5px]"
                  >
                    <option value="light">Light (Sparse)</option>
                    <option value="balanced">Balanced</option>
                    <option value="high">High (Fast)</option>
                    <option value="every_stat">Every Stat (Max)</option>
                  </select>
                ) : customAssets.length > 0 ? (
                  <span className="rounded-full border border-emerald-500/40 bg-emerald-500/12 px-2.5 py-0.5 text-[10.5px] font-medium text-emerald-300">
                    Placing ONLY your {customAssets.length} uploaded graphic{customAssets.length === 1 ? '' : 's'}
                  </span>
                ) : null}
              </div>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div>
                <label className="block text-[11px] font-medium text-[var(--ink-secondary)] mb-1">
                  Vertical Layout
                </label>
                <select
                  value={layout}
                  onChange={(e) => selectLayout(e.target.value)}
                  className="h-9 w-full rounded-[8px] border border-[var(--border-strong)] bg-[var(--surface-subtle)] px-2.5 text-[12px]"
                >
                  {LAYOUT_OPTIONS.map((opt) => (
                    <option key={opt.id} value={opt.id}>{opt.name}</option>
                  ))}
                </select>
              </div>
              <div>
                <label className="block text-[11px] font-medium text-[var(--ink-secondary)] mb-1">
                  Link Producer Project (Optional)
                </label>
                <select
                  value={projectId}
                  onChange={(e) => {
                    const pid = e.target.value
                    setProjectId(pid)
                    const p = projects.find((x) => x.id === pid)
                    if (p?.ticker && !ticker) setTicker(p.ticker)
                  }}
                  className="h-9 w-full rounded-[8px] border border-[var(--border-strong)] bg-[var(--surface-subtle)] px-2.5 text-[12px]"
                >
                  <option value="">Standalone Short</option>
                  {projects.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.ticker ? `[${p.ticker}] ` : ''}{p.title}
                    </option>
                  ))}
                </select>
              </div>
            </div>

            {/* Co-Host Split-Screen Focus (Auto Active-Speaker Pivot vs Lock Left / Right Host) */}
            {layout !== 'dual_host_stack' && (
              <div className="flex flex-wrap items-center justify-between gap-2 rounded-[9px] border border-[var(--border)] bg-[var(--surface-subtle)] px-3 py-2">
                <div>
                  <div className="text-[11.5px] font-medium text-[var(--ink)]">Co-Host Split-Screen Focus</div>
                  <div className="text-[10.5px] text-[var(--ink-muted)]">
                    Auto-pivot between speakers, or lock strictly onto your half so your co-host never appears.
                  </div>
                </div>
                <div className="flex items-center gap-1">
                  {[
                    { id: 'auto', label: 'Auto Pivot' },
                    { id: 'left', label: 'Left Host Only' },
                    { id: 'right', label: 'Right Host Only' },
                  ].map((opt) => (
                    <button
                      key={opt.id}
                      type="button"
                      onClick={() => selectSpeakerFocus(opt.id)}
                      className={cn(
                        'h-7 rounded-[6px] border px-2 text-[11px] font-medium cursor-pointer transition-colors',
                        speakerFocus === opt.id
                          ? 'border-amber-400 bg-amber-500/20 text-amber-200 font-semibold'
                          : 'border-[var(--border-strong)] bg-[var(--surface)] text-[var(--ink-secondary)] hover:text-[var(--ink)]'
                      )}
                    >
                      {opt.label}
                    </button>
                  ))}
                </div>
              </div>
            )}

            <div className="grid grid-cols-1 sm:grid-cols-[120px_minmax(0,1fr)] gap-3">
              <div>
                <label className="block text-[11px] font-medium text-[var(--ink-secondary)] mb-1">
                  Ticker
                </label>
                <input
                  value={ticker}
                  onChange={(e) => setTicker(e.target.value.toUpperCase())}
                  placeholder="MU"
                  className="h-9 w-full rounded-[8px] border border-[var(--border-strong)] bg-[var(--surface-subtle)] px-3 font-mono-ui text-[12px]"
                />
              </div>
              <div>
                <label className="block text-[11px] font-medium text-[var(--ink-secondary)] mb-1">
                  Short Title
                </label>
                <input
                  value={title}
                  onChange={(e) => setTitle(e.target.value)}
                  placeholder="MU Earnings Breakdown"
                  className="h-9 w-full rounded-[8px] border border-[var(--border-strong)] bg-[var(--surface-subtle)] px-3 text-[12.5px]"
                />
              </div>
            </div>
          </div>

          {/* 5. CUSTOM VISUAL ASSETS & RESEARCH NOTES (OPTIONAL) */}
          <div className="surface-card rounded-[14px] p-4 space-y-3">
            <div className="flex items-center justify-between gap-2 flex-wrap">
              <div className="flex items-center gap-2">
                <ImagePlus className="h-4 w-4 text-emerald-300" />
                <span className="text-[13.5px] font-semibold">Custom Visual Assets &amp; Research Notes</span>
                <span className="rounded-full border border-[var(--border-strong)] bg-[var(--surface-subtle)] px-2 py-0.5 text-[10px] text-[var(--ink-muted)]">
                  Optional
                </span>
              </div>
              <button
                type="button"
                disabled={uploadingAsset}
                onClick={() => assetInputRef.current?.click()}
                className="flex h-7 items-center gap-1.5 rounded-[7px] border border-emerald-500/40 bg-emerald-500/12 px-2.5 text-[11.5px] font-medium text-emerald-200 hover:bg-emerald-500/20 cursor-pointer disabled:opacity-50"
              >
                {uploadingAsset ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <ImagePlus className="h-3.5 w-3.5" />}
                <span>{uploadingAsset ? 'Uploading…' : '+ Add Charts / DaVinci Graphics'}</span>
              </button>
            </div>

            <p className="text-[11.5px] text-[var(--ink-secondary)] leading-snug">
              Attach your own pre-rendered DaVinci motion graphics (`.mp4`/`.mov`) or chart/filing screenshots (`.png`/`.jpg`). AI Director automatically places each asset at the exact spoken moment and flags extra spots where visual aids would boost retention.
            </p>

            {/* Drop zone / Attached assets list */}
            <div
              onDragOver={(e) => { e.preventDefault(); setAssetDragOver(true) }}
              onDragLeave={() => setAssetDragOver(false)}
              onDrop={(e) => {
                e.preventDefault()
                setAssetDragOver(false)
                if (e.dataTransfer?.files?.length) uploadCustomAssetFiles(e.dataTransfer.files)
              }}
              className={cn(
                'rounded-[10px] border border-dashed p-3 transition-colors',
                assetDragOver ? 'border-emerald-400 bg-emerald-500/10' : 'border-[var(--border-strong)] bg-[var(--surface-subtle)]'
              )}
            >
              {customAssets.length === 0 ? (
                <button
                  type="button"
                  onClick={() => assetInputRef.current?.click()}
                  className="flex w-full items-center justify-center gap-2 py-2 text-[11.5px] text-[var(--ink-muted)] hover:text-[var(--ink)] cursor-pointer"
                >
                  <Upload className="h-3.5 w-3.5" />
                  <span>Drop charts, screenshots, or DaVinci motion clips here (or click to browse)</span>
                </button>
              ) : (
                <div className="space-y-2">
                  {customAssets.map((asset) => (
                    <div
                      key={asset.id}
                      className="flex flex-wrap items-center gap-2.5 rounded-[8px] border border-[var(--border-strong)] bg-[var(--surface)] p-2"
                    >
                      {asset.kind === 'image' && asset.preview_url ? (
                        <img
                          src={asset.preview_url}
                          alt={asset.filename}
                          className="h-10 w-10 shrink-0 rounded-[6px] border border-[var(--border)] bg-[#050B2F] object-cover"
                        />
                      ) : (
                        <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-[6px] border border-sky-500/35 bg-sky-500/12 text-sky-300">
                          <Video className="h-4 w-4" />
                        </div>
                      )}

                      <div className="min-w-0 flex-1 space-y-1">
                        <div className="flex items-center gap-1.5 text-[11.5px]">
                          <span className="truncate font-medium text-[var(--ink)]">{asset.filename}</span>
                          <span className="shrink-0 rounded bg-[var(--surface-active)] px-1.5 py-0.5 font-mono-ui text-[9.5px] uppercase text-[var(--ink-secondary)]">
                            {asset.kind === 'video' ? `Video${asset.duration ? ` · ${asset.duration.toFixed(1)}s` : ''}` : 'Image'}
                          </span>
                        </div>
                        <input
                          value={asset.note}
                          onChange={(e) => updateCustomAsset(asset.id, { note: e.target.value })}
                          placeholder="Optional cue hint (e.g. 'Show when mentioning gross margins' — leave blank for AI auto-match)"
                          className="h-7 w-full rounded-[6px] border border-[var(--border)] bg-[var(--surface-subtle)] px-2 text-[11px] text-[var(--ink)] placeholder:text-[var(--ink-muted)]"
                        />
                      </div>

                      <div className="flex items-center gap-1.5">
                        <select
                          value={asset.fit || 'contain'}
                          onChange={(e) => updateCustomAsset(asset.id, { fit: e.target.value })}
                          title="Frame fit"
                          className="h-7 rounded-[6px] border border-[var(--border-strong)] bg-[var(--surface-subtle)] px-1.5 text-[10.5px]"
                        >
                          <option value="contain">Fit (Contain)</option>
                          <option value="cover">Fill (Cover)</option>
                        </select>
                        {asset.kind === 'video' && (
                          <select
                            value={asset.audio_mode || 'broll_muted'}
                            onChange={(e) => updateCustomAsset(asset.id, { audio_mode: e.target.value })}
                            title="Clip audio"
                            className="h-7 rounded-[6px] border border-[var(--border-strong)] bg-[var(--surface-subtle)] px-1.5 text-[10.5px]"
                          >
                            <option value="broll_muted">Muted B-Roll</option>
                            <option value="ducked">Ducked Audio</option>
                            <option value="featured_clip">Featured Audio</option>
                          </select>
                        )}
                        <button
                          type="button"
                          onClick={() => removeCustomAsset(asset.id)}
                          title="Remove asset"
                          className="flex h-7 w-7 items-center justify-center rounded-[6px] border border-[var(--border-strong)] text-[var(--ink-muted)] hover:text-rose-400 cursor-pointer"
                        >
                          <X className="h-3.5 w-3.5" />
                        </button>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>

            {/* Optional Research / Exact Script Notes */}
            <div>
              <label className="flex items-center gap-1.5 text-[11px] font-medium text-[var(--ink-secondary)] mb-1">
                <FileText className="h-3.5 w-3.5 text-amber-300" />
                <span>Research / Exact Script Notes (keeps unrounded stats exact if you round on camera)</span>
              </label>
              <textarea
                rows={2}
                value={researchNotes}
                onChange={(e) => setResearchNotes(e.target.value)}
                placeholder="Optional: paste exact numbers (e.g. 'Gross margin 5.8%, FY26 rev $14.2B'), script lines, or research context..."
                className="w-full rounded-[8px] border border-[var(--border-strong)] bg-[var(--surface-subtle)] px-3 py-2 text-[11.5px] leading-relaxed placeholder:text-[var(--ink-muted)] resize-y"
              />
            </div>
          </div>
        </div>

        {/* ==================== RIGHT COLUMN: STICKY 9:16 VERTICAL PREVIEW + CREATE ==================== */}
        <div className="lg:sticky lg:top-4 space-y-3">
          <div className="flex items-center justify-between">
            <span className="text-[13px] font-semibold">Live Layout Preview</span>
            <span className="rounded-full border border-[var(--border-strong)] bg-[var(--surface-subtle)] px-2.5 py-0.5 font-mono-ui text-[10.5px] text-[var(--ink-secondary)]">
              9:16{media?.is_horizontal ? ' · Auto-Crop' : ''}
            </span>
          </div>

          {/* Instant Layout Toggle Pills right above the 9:16 preview (remembers Caption Y per layout!) */}
          <div className="mx-auto max-w-[300px] flex flex-wrap items-center justify-center gap-1">
            {LAYOUT_OPTIONS.map((opt) => {
              const active = layout === opt.id
              return (
                <button
                  key={opt.id}
                  type="button"
                  onClick={() => selectLayout(opt.id)}
                  title={`${opt.name} — ${opt.desc}`}
                  className={cn(
                    'rounded-full border px-2 py-0.5 text-[10px] font-medium cursor-pointer transition-colors',
                    active
                      ? 'border-amber-400 bg-amber-500/20 text-amber-200 font-semibold'
                      : 'border-[var(--border-strong)] bg-[var(--surface-subtle)] text-[var(--ink-muted)] hover:text-[var(--ink)]'
                  )}
                >
                  {opt.shortName}
                </button>
              )
            })}
          </div>

          {/* 9:16 Phone Preview Frame — dynamically simulates the exact chosen layout geometry */}
          <div className="relative mx-auto w-full max-w-[300px] aspect-[9/16] overflow-hidden rounded-[20px] border border-[var(--border-strong)] bg-[#050B2F] shadow-2xl">
            {/* Background stage for Virtual Green Screen & Split Top */}
            {(layout === 'presenter_cutout' || layout === 'split_media_top') && (
              <div
                className="pointer-events-none absolute inset-0"
                style={{
                  background: 'radial-gradient(circle at 50% 24%, #101D5E 0%, #050B2F 64%, #03061C 100%)',
                }}
              />
            )}

            {/* Simulated Motion Graphic Stage (Top Slide for Virtual Green Screen / Split Top / Floating Card) */}
            {addMotionGraphics && (layout === 'presenter_cutout' || layout === 'split_media_top') && (
              <div
                className="pointer-events-none absolute inset-x-3 flex flex-col justify-between rounded-[12px] border border-amber-400/45 bg-[#09123B]/92 p-3 shadow-lg"
                style={{
                  top: '7%',
                  height: layout === 'split_media_top' ? '42%' : '43%',
                }}
              >
                <div className="flex items-center justify-between gap-1">
                  <span className="rounded bg-amber-400 px-1.5 py-0.5 font-mono-ui text-[9px] font-extrabold text-[#050B2F]">
                    ${ticker || 'TICKER'}
                  </span>
                  <span className="font-mono-ui text-[8.5px] uppercase tracking-wider text-amber-300/90">
                    MOTION GRAPHIC STAGE
                  </span>
                </div>
                <div className="my-auto text-center">
                  <div className="font-mono-ui text-[26px] font-black tracking-tight text-amber-300 leading-none">
                    +42.8%
                  </div>
                  <div className="mt-1 text-[10px] font-semibold text-white/90 truncate">
                    {title || 'Key Metric & Chart Zone'}
                  </div>
                </div>
                <div className="flex items-end justify-center gap-1.5 h-8 px-3">
                  {[38, 52, 64, 78, 100].map((h, i) => (
                    <div
                      key={i}
                      className="flex-1 rounded-t"
                      style={{
                        height: `${h}%`,
                        background: i === 4 ? '#F3CC7E' : 'rgba(227, 173, 91, 0.35)',
                      }}
                    />
                  ))}
                </div>
              </div>
            )}

            {addMotionGraphics && layout === 'floating_card' && (
              <div
                className="pointer-events-none absolute inset-x-3 z-10 rounded-[11px] border border-amber-400/45 bg-[#050B2F]/88 px-2.5 py-2 shadow-lg backdrop-blur-xs"
                style={{ top: '8%' }}
              >
                <div className="flex items-center justify-between gap-1">
                  <span className="rounded bg-amber-400 px-1.5 py-0.5 font-mono-ui text-[8.5px] font-extrabold text-[#050B2F]">
                    ${ticker || 'PROOF'}
                  </span>
                  <span className="font-mono-ui text-[8px] uppercase tracking-wider text-amber-300">
                    FLOATING CARD ZONE
                  </span>
                </div>
                <div className="mt-1 flex items-baseline justify-between gap-2">
                  <span className="text-[10.5px] font-bold text-white truncate">{title || 'Headline Stat Card'}</span>
                  <span className="font-mono-ui text-[13px] font-black text-emerald-400 shrink-0">+42%</span>
                </div>
              </div>
            )}

            {/* Gold divider seam for Split Top */}
            {layout === 'split_media_top' && (
              <div
                className="pointer-events-none absolute inset-x-0 z-10 h-[2px] bg-gradient-to-r from-amber-500/30 via-amber-300 to-amber-500/30 shadow"
                style={{ top: '53%' }}
              />
            )}

            {/* LIVE VIDEO ELEMENT — positioned identically to cc_short_video.py for each layout! */}
            {media?.preview_url ? (
              layout === 'presenter_cutout' ? (
                /* Virtual Green Screen: bottom-anchored 44% head-and-shoulders cutout simulation */
                <div
                  className="absolute bottom-0 left-1/2 -translate-x-1/2 overflow-hidden z-10"
                  style={{
                    width: '78%',
                    height: '44%',
                    borderTopLeftRadius: '44% 34%',
                    borderTopRightRadius: '44% 34%',
                    boxShadow: '0 -10px 26px rgba(5,11,47,0.85)',
                    borderTop: '1.5px solid rgba(243,204,126,0.35)',
                  }}
                >
                  <video
                    ref={videoRef}
                    src={media.preview_url}
                    playsInline
                    onTimeUpdate={handleTimeUpdate}
                    onPlay={() => setIsPlaying(true)}
                    onPause={() => setIsPlaying(false)}
                    onClick={togglePlay}
                    style={{ objectPosition: `${panX}% 28%` }}
                    className="h-full w-full object-cover cursor-pointer"
                  />
                  <div className="pointer-events-none absolute top-1.5 inset-x-0 text-center">
                    <span className="rounded-full bg-black/65 px-2 py-0.5 font-mono-ui text-[8px] font-semibold text-amber-300">
                      VIRTUAL GREEN CUTOUT
                    </span>
                  </div>
                </div>
              ) : layout === 'split_media_top' ? (
                /* Split Screen: bottom 47% presenter camera */
                <div className="absolute inset-x-0 bottom-0 overflow-hidden" style={{ height: '47%' }}>
                  <video
                    ref={videoRef}
                    src={media.preview_url}
                    playsInline
                    onTimeUpdate={handleTimeUpdate}
                    onPlay={() => setIsPlaying(true)}
                    onPause={() => setIsPlaying(false)}
                    onClick={togglePlay}
                    style={{ objectPosition: `${panX}% 32%` }}
                    className="h-full w-full object-cover cursor-pointer"
                  />
                </div>
              ) : layout === 'dual_host_stack' ? (
                /* Dual Host Stack: 50/50 vertical split preview */
                <div className="absolute inset-0 flex flex-col">
                  <div className="relative h-1/2 w-full overflow-hidden border-b border-amber-400/50">
                    <video
                      ref={videoRef}
                      src={media.preview_url}
                      playsInline
                      onTimeUpdate={handleTimeUpdate}
                      onPlay={() => setIsPlaying(true)}
                      onPause={() => setIsPlaying(false)}
                      onClick={togglePlay}
                      style={{ objectPosition: '25% 35%' }}
                      className="h-full w-full object-cover cursor-pointer"
                    />
                    <span className="pointer-events-none absolute top-2 left-2 rounded bg-black/65 px-1.5 py-0.5 font-mono-ui text-[8px] text-amber-300">HOST 1</span>
                  </div>
                  <div className="relative h-1/2 w-full overflow-hidden bg-[#081036] flex items-center justify-center text-[10px] text-[var(--ink-muted)]">
                    <span>Host 2 Crop (Bottom 50%)</span>
                  </div>
                </div>
              ) : (
                /* Floating Card & Full-Bleed Cutaway: full 9:16 live camera */
                <video
                  ref={videoRef}
                  src={media.preview_url}
                  playsInline
                  onTimeUpdate={handleTimeUpdate}
                  onPlay={() => setIsPlaying(true)}
                  onPause={() => setIsPlaying(false)}
                  onClick={togglePlay}
                  style={{ objectPosition: `${panX}% 50%` }}
                  className="h-full w-full object-cover cursor-pointer"
                />
              )
            ) : (
              <div className="flex h-full w-full flex-col items-center justify-center px-6 text-center text-[var(--ink-muted)]">
                <Film className="h-8 w-8 mb-2 opacity-60" />
                <div className="text-[12.5px] font-medium text-[var(--ink-secondary)]">9:16 Vertical Preview</div>
                <div className="mt-1 text-[11px]">Upload a horizontal or vertical clip to preview framing, layouts &amp; captions live.</div>
              </div>
            )}

            {/* LIVE CAPTION OVERLAY PREVIEW (mirrors Remotion ShortCaptionsLayerTemplate) */}
            {captionsEnabled && (
              <div
                className="pointer-events-none absolute inset-x-3 flex justify-center z-20"
                style={{ top: `${captionYPct}%`, transform: 'translateY(-50%)' }}
              >
                <div
                  style={{
                    display: 'inline-flex',
                    flexWrap: 'wrap',
                    justifyContent: 'center',
                    alignItems: 'center',
                    columnGap: `${Math.round(captionWordGap * 0.28)}px`,
                    rowGap: `${Math.round(captionWordGap * 0.16)}px`,
                    padding: captionStyle === 'gold_box' ? '6px 10px' : '2px 6px',
                    borderRadius: 10,
                    background: captionStyle === 'gold_box' ? 'rgba(5, 9, 32, 0.80)' : 'transparent',
                    border: captionStyle === 'gold_box' ? '1px solid rgba(227, 173, 91, 0.45)' : 'none',
                  }}
                >
                  {livePreviewCaption.words.map((word, idx) => {
                    const isActive = idx === livePreviewCaption.activeIdx
                    const isWordCut = captionStyle === 'word_cut'
                    const isMarker = captionStyle === 'marker_sweep'
                    const isKaraoke = captionStyle === 'karaoke'
                    const isGoldBox = captionStyle === 'gold_box'
                    const hasPill = isActive && (isMarker || isGoldBox)
                    const scaledPx = Math.round(captionFontSize * 0.29)
                    return (
                      <span
                        key={`${word}_${idx}`}
                        style={{
                          fontSize: `${scaledPx}px`,
                          fontWeight: isWordCut ? 800 : 900,
                          textTransform: isWordCut ? 'none' : 'uppercase',
                          letterSpacing: `${captionTracking}em`,
                          lineHeight: 1.24,
                          padding: hasPill ? '1px 6px' : '0 1px',
                          borderRadius: isMarker ? 4 : 6,
                          background: hasPill ? (isMarker ? '#A78BFA' : '#F3CC7E') : 'transparent',
                          color: hasPill
                            ? '#070B1E'
                            : isWordCut
                            ? '#FFFFFF'
                            : isActive
                            ? (isKaraoke ? '#22C55E' : '#F3CC7E')
                            : '#FFFFFF',
                          textShadow: hasPill
                            ? 'none'
                            : isWordCut
                            ? '0 2px 8px rgba(0,0,0,0.92)'
                            : '0 2px 0 #000, -1px -1px 0 #000, 1px -1px 0 #000, -1px 1px 0 #000, 1px 1px 0 #000',
                          transform: isActive ? 'scale(1.06)' : 'scale(1)',
                          transition: 'transform 120ms ease',
                        }}
                      >
                        {word}
                      </span>
                    )
                  })}
                </div>
              </div>
            )}

            {/* Channel Brand Watermark Preview */}
            <div className="pointer-events-none absolute bottom-2.5 inset-x-0 z-20 text-center font-mono-ui text-[9px] font-bold tracking-wider text-white/75 drop-shadow">
              @FUNOFINVESTING
            </div>
          </div>

          {/* Quick Caption Y Position Nudger right under the preview (saved per layout!) */}
          {captionsEnabled && (
            <div className="mx-auto max-w-[300px] flex items-center gap-1.5 rounded-[9px] border border-[var(--border)] bg-[var(--surface-subtle)] px-2.5 py-1.5 text-[10.5px]">
              <span className="text-[var(--ink-muted)] shrink-0">Captions Y</span>
              <button
                type="button"
                onClick={() => setCaptionYPct(captionYPct - 3)}
                className="h-6 rounded border border-[var(--border-strong)] bg-[var(--surface)] px-1.5 text-[10px] hover:bg-[var(--surface-hover)] cursor-pointer"
                title="Move captions higher for this layout"
              >
                ▲
              </button>
              <input
                type="range" min={20} max={88} step={1}
                value={captionYPct}
                onChange={(e) => setCaptionYPct(Number(e.target.value))}
                className="flex-1 accent-amber-400 cursor-pointer"
              />
              <button
                type="button"
                onClick={() => setCaptionYPct(captionYPct + 3)}
                className="h-6 rounded border border-[var(--border-strong)] bg-[var(--surface)] px-1.5 text-[10px] hover:bg-[var(--surface-hover)] cursor-pointer"
                title="Move captions lower for this layout"
              >
                ▼
              </button>
              <span className="font-mono-ui text-amber-300 w-7 text-right">{captionYPct}%</span>
            </div>
          )}

          {/* Playback & Horizontal Reframe Pan Controls */}
          {media && (
            <div className="mx-auto max-w-[300px] space-y-2">
              <div className="flex items-center justify-between gap-2">
                <button
                  type="button"
                  onClick={togglePlay}
                  className="flex h-8 items-center gap-1.5 rounded-[8px] border border-[var(--border-strong)] bg-[var(--surface)] px-3 text-[12px] font-medium hover:bg-[var(--surface-hover)] cursor-pointer"
                >
                  {isPlaying ? <Pause className="h-3.5 w-3.5" /> : <Play className="h-3.5 w-3.5" />}
                  <span>{isPlaying ? 'Pause' : 'Play'}</span>
                </button>
                <span className="font-mono-ui text-[11px] text-[var(--ink-secondary)]">
                  {fmtClock(currentTime)} / {fmtClock(dur)}
                </span>
              </div>

              {media.is_horizontal && (
                <div className="flex items-center gap-2 text-[11px] text-[var(--ink-secondary)]">
                  <span className="shrink-0">9:16 Pan</span>
                  <input
                    type="range" min={15} max={85} step={1}
                    value={panX}
                    onChange={(e) => setPanX(Number(e.target.value))}
                    className="flex-1 accent-sky-400"
                  />
                  <span className="font-mono-ui w-8 text-right">{panX}%</span>
                </div>
              )}
            </div>
          )}

          {/* Summary + Big White CREATE Button */}
          <div className="mx-auto max-w-[300px] space-y-2 pt-1">
            <div className="rounded-[9px] border border-[var(--border)] bg-[var(--surface-subtle)] px-3 py-2 text-[11px] text-[var(--ink-secondary)] leading-relaxed">
              <strong className="text-amber-300">
                {LAYOUT_OPTIONS.find((o) => o.id === layout)?.shortName || layout}
              </strong>
              {' · '}
              <strong className="text-[var(--ink)]">
                {cutMode === 'as_is' ? 'As-Is' : cutMode === 'manual' ? `Manual (${keptSegments.length} kept)` : 'AI Cut'}
              </strong>
              {' · '}
              {captionsEnabled ? `${activePresetMeta.name} @ ${captionYPct}%` : 'No Captions'}
              {' · '}
              {addMotionGraphics
                ? '+ AI Motion Graphics'
                : customAssets.length > 0
                  ? 'Your Uploaded Graphics Only'
                  : 'No Graphics'}
              {speakerFocus !== 'auto' && layout !== 'dual_host_stack' && (
                <>
                  {' · '}
                  <strong className="text-amber-300">
                    {speakerFocus === 'left' ? 'Left Host Lock' : 'Right Host Lock'}
                  </strong>
                </>
              )}
              {customAssets.length > 0 && (
                <>
                  {' · '}
                  <strong className="text-emerald-300">
                    +{customAssets.length} custom asset{customAssets.length === 1 ? '' : 's'}
                  </strong>
                </>
              )}
              {researchNotes.trim() && (
                <>
                  {' · '}
                  <strong className="text-sky-300">+ Notes</strong>
                </>
              )}
            </div>

            <button
              type="button"
              disabled={!media || creating}
              onClick={handleCreate}
              className="flex h-11 w-full items-center justify-center gap-2 rounded-[11px] bg-white text-[14px] font-semibold text-black shadow-md hover:bg-neutral-100 transition-colors cursor-pointer disabled:opacity-45 disabled:cursor-not-allowed"
            >
              {creating ? (
                <>
                  <Loader2 className="h-4 w-4 animate-spin" />
                  <span className="truncate text-[12.5px]">{createStatus || 'Creating Short…'}</span>
                </>
              ) : (
                <span>Create</span>
              )}
            </button>
          </div>
        </div>
      </div>
    </div>
  )
}

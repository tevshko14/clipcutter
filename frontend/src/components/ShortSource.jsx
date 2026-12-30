import React, { useCallback, useEffect, useRef, useState } from 'react'
import { AlertTriangle, Clapperboard, Clock, Film, Loader2, Radio, X } from 'lucide-react'
import { toast } from 'sonner'
import { api } from '@/lib/api'
import { sourceText } from '@/lib/shortReview'
import { Button, ToggleSwitch } from './ui/primitives'

const ICONS = { video: Clapperboard, stream: Radio, file: Film }

/** Which video or livestream a Short was cut from. `places` adds where in it. */
export function SourceLine({ source, places = false, className = '' }) {
  if (!source) return null
  const Icon = ICONS[source.kind] || Film
  const { lead, name, at } = sourceText(source)
  return (
    <span className={`flex min-w-0 items-start gap-1.5 text-[13px] text-[var(--ink-secondary)] ${className}`}
      title={places && at ? (source.kind === 'video' ? 'Counted in your rough cut, so it can be a few seconds off on YouTube.' : undefined) : name}>
      <Icon className="mt-0.5 h-3.5 w-3.5 shrink-0" />
      {places ? <span>{lead} <span className="font-medium text-[var(--ink)]">{name}</span>{at && `, ${at}`}</span> : <span className="truncate">{name}</span>}
    </span>
  )
}

/** Shorts that start by themselves when a video is published. `onChange` runs when one was picked or finished being looked for. */
export function usePublished(onChange) {
  const [state, setState] = useState({ on: false, lines: [], made: null })
  const last = useRef(null)
  const took = useCallback((res) => {
    if (!res?.ok) return
    setState({ on: res.on, lines: res.lines, made: res.made })
    if (last.current !== null && last.current !== res.made) onChange?.()
    last.current = res.made
  }, [onChange])
  const load = useCallback(async () => took(await api('GET', '/api/shorts/published')), [took])
  useEffect(() => {
    void load()
    const timer = setInterval(load, 10_000)
    return () => clearInterval(timer)
  }, [load])
  const send = async (body) => {
    const res = await api('POST', '/api/shorts/published', body)
    if (res?.error) toast.error(res.error)
    took(res)
    return res
  }
  return { ...state, send }
}

/** The top of To decide: videos it is still looking through, and ones that gave no Short. */
export function PublishedLines({ published }) {
  if (!published.lines.length) return null
  return (
    <ul aria-label="Shorts from published videos" className="space-y-2.5 border-b border-[var(--border)] p-3 text-[13px]">
      {published.lines.map((l) => {
        const Icon = l.state === 'finding' ? Loader2 : l.state === 'failed' ? AlertTriangle : Clock
        return (
          <li key={l.card} className="flex items-start gap-2">
            <Icon className={`mt-0.5 h-4 w-4 shrink-0 text-[var(--ink-muted)] ${l.state === 'finding' ? 'animate-spin' : ''}`} />
            <div className="min-w-0 flex-1">
              <p className="line-clamp-2 font-medium leading-snug">{l.state === 'failed' ? 'No Short from ' : 'Finding a Short in '}{l.title}</p>
              {l.note && <p className="mt-0.5 text-[var(--ink-secondary)]">{l.note}</p>}
              {l.state === 'failed' && <Button size="sm" className="mt-1.5" onClick={() => published.send({ again: l.card })}>Try again</Button>}
            </div>
            {l.state === 'failed' && (
              <button type="button" aria-label="Take this line away" onClick={() => published.send({ close: l.card })} className="cursor-pointer rounded p-0.5 text-[var(--ink-muted)] hover:text-[var(--ink)]"><X className="h-4 w-4" /></button>
            )}
          </li>
        )
      })}
    </ul>
  )
}

export function PublishedSwitch({ published }) {
  const turn = async (on) => {
    const res = await published.send({ on })
    if (res?.ok) toast.success(on ? 'Every video you publish gets a Short' : 'Shorts only get made when you say yes')
  }
  return <ToggleSwitch id="shorts-on-publish" checked={published.on} onCheckedChange={turn} label="Make the best one when I publish a video" />
}

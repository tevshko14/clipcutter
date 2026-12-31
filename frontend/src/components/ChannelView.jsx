import React, { useCallback, useEffect, useRef, useState } from 'react'
import { Download, Loader2, Upload } from 'lucide-react'
import { toast } from 'sonner'
import { api, apiUpload } from '@/lib/api'
import { day, many, sort } from '@/lib/channel'
import { ChannelCheck } from '@/components/ChannelCheck'
import { ChannelInsights } from '@/components/ChannelInsights'
import { ChannelOverview } from '@/components/ChannelOverview'
import { ChannelVideos } from '@/components/ChannelVideos'
import { Button, SegmentedControl } from '@/components/ui/primitives'

/** The channel's numbers: the charts, every video, and what an export brought that still needs an OK. */
export function ChannelView({ tab, onTabChange, dropped, onDroppedHandled, onWaitingChange, onMake, onOpenCard }) {
  const [data, setData] = useState(null)
  const [error, setError] = useState('')
  const [reading, setReading] = useState(false)
  const pick = useRef(null)

  const load = useCallback(async () => {
    const d = await api('GET', '/api/channel')
    if (d.error) setError(d.error)
    else { setData(d); setError('') }
  }, [])
  useEffect(() => { void load() }, [load])
  useEffect(() => { if (data) onWaitingChange?.(data.waiting) }, [data, onWaitingChange])

  const read = useCallback(async (file) => {
    if (!file) return
    onTabChange('check')
    setReading(true)
    const form = new FormData()
    form.append('file', file)
    const d = await apiUpload('/api/channel/import', form)
    setReading(false)
    if (d.error) { toast.error(d.error, { duration: 12000 }); return }
    setData((old) => ({ ...old, ...d }))
  }, [onTabChange])

  useEffect(() => {
    if (!dropped) return
    onDroppedHandled()
    void read(dropped)
  }, [dropped, onDroppedHandled, read])

  /** Answers, saves and undoes all come back with what still waits. A save or undo changes the charts too. */
  async function act(method, url, body) {
    const d = await api(method, url, body)
    if (d.error) { toast.error(d.error); return null }
    setData((old) => ({ ...old, ...d }))
    if (method === 'POST') await load()
    return d
  }

  async function copy() {
    const d = await api('POST', '/api/channel/copy', {})
    if (d.error) toast.error(d.error)
    else if (d.path) toast.success('Copy saved', { description: d.path })
  }

  if (!data) {
    return error
      ? <div className="py-20 text-center text-[14px] text-[var(--ink-secondary)]">{error} <Button size="xs" className="ml-2" onClick={load}>Try again</Button></div>
      : <div className="flex justify-center py-20"><Loader2 className="h-5 w-5 animate-spin text-[var(--ink-muted)]" /></div>
  }
  return (
    <div className="flex h-full flex-col bg-[var(--surface)] text-[var(--ink)]">
      <header className="flex min-h-[52px] shrink-0 flex-wrap items-center gap-x-4 gap-y-2 border-b border-[var(--border)] px-5 py-2">
        <h1 className="text-[16px] font-semibold tracking-[-0.015em]">Channel</h1>
        <SegmentedControl value={tab} onChange={onTabChange} options={[
          { value: 'overview', label: 'Overview' }, { value: 'insights', label: 'Insights' }, { value: 'videos', label: 'Videos' }, { value: 'check', label: data.waiting ? `To check (${data.waiting})` : 'To check' },
        ]} />
        <div className="ml-auto flex items-center gap-2 text-[13px] text-[var(--ink-secondary)]">
          {data.draft && tab !== 'check' && sort(data.draft).canSave && <Button size="sm" variant="ghost" className="text-[var(--warn)]" onClick={() => onTabChange('check')}>{data.draft.auto ? 'New videos to check' : 'Export not saved yet'}</Button>}
          {data.signed_out && tab !== 'check' && <Button size="sm" variant="ghost" className="text-[var(--warn)]" onClick={() => onTabChange('check')} title={`Your YouTube sign-in ended, so watch hours, revenue and click rates stop at ${day(data.read)}. Views keep updating.`}>Sign in to YouTube again</Button>}
          <span className="mr-1 whitespace-nowrap">{data.videos ? `${many(data.videos, 'video')}, through ${day(data.through)}` : 'No numbers yet'}</span>
          <Button size="sm" variant="ghost" onClick={copy} disabled={!data.videos} title="Save all numbers as a file in your sheet's format"><Download className="h-3.5 w-3.5" />Save a copy</Button>
          <Button size="sm" disabled={reading} onClick={() => pick.current?.click()} title="Pick the file you downloaded from YouTube Studio">
            {reading ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Upload className="h-3.5 w-3.5" />}{reading ? 'Checking' : 'Add an export'}
          </Button>
          <input ref={pick} type="file" accept=".csv,.zip" aria-label="YouTube Studio export" className="hidden" onChange={(e) => { void read(e.target.files?.[0]); e.target.value = '' }} />
        </div>
      </header>
      <div className="min-h-0 flex-1 overflow-y-auto">
        {tab === 'videos' && <ChannelVideos labels={data.labels} through={data.through} since={data.since} onChanged={load} />}
        {tab === 'check' && <ChannelCheck draft={data.draft} last={data.last} labels={data.labels} reading={reading} membersOut={data.members_out} onPick={() => pick.current?.click()} onRead={load} act={act} />}
        {tab === 'insights' && <ChannelInsights onMake={onMake} onOpenCard={onOpenCard} />}
        {tab === 'overview' && <ChannelOverview data={data} />}
      </div>
    </div>
  )
}

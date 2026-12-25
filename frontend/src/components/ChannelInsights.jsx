import React, { useState } from 'react'
import { ChannelAdvice } from '@/components/ChannelAdvice'
import { NewUploads } from '@/components/NewUploads'
import { SegmentedControl } from '@/components/ui/primitives'

/** What the numbers say to do: how the newest uploads are going, and what to make more and less of. */
export function ChannelInsights() {
  const [part, setPart] = useState('new')
  return (
    <div className="mx-auto max-w-[1180px] px-6 py-6">
      <SegmentedControl value={part} onChange={setPart} options={[{ value: 'new', label: 'New uploads' }, { value: 'Video', label: 'Videos by stock' }, { value: 'Livestream', label: 'Livestreams by show' }]} />
      {part === 'new' ? <NewUploads /> : <ChannelAdvice key={part} kind={part} />}
    </div>
  )
}

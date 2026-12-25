import React, { useState } from 'react'
import { ChannelAdvice } from '@/components/ChannelAdvice'
import { NextMoves, movesOff } from '@/components/NextMoves'
import { NewUploads } from '@/components/NewUploads'
import { WhereTheyLeave } from '@/components/WhereTheyLeave'
import { VideoReview } from '@/components/VideoReview'
import { SegmentedControl } from '@/components/ui/primitives'

/** What the numbers say to do: the next moves, how the newest uploads are going, why each video did what it did, and what to make more and less of. */
export function ChannelInsights({ onMake, onOpenCard }) {
  const [part, setPart] = useState(() => (movesOff() ? 'new' : 'moves'))
  return (
    <div className="mx-auto max-w-[1180px] px-6 py-6">
      <SegmentedControl value={part} onChange={setPart} options={[{ value: 'moves', label: 'Next moves' }, { value: 'new', label: 'New uploads' }, { value: 'review', label: 'One by one' }, { value: 'leave', label: 'Where they leave' }, { value: 'Video', label: 'Videos by stock' }, { value: 'Livestream', label: 'Livestreams by show' }]} />
      {part === 'moves' ? <NextMoves onMake={onMake} onOpenCard={onOpenCard} /> : part === 'new' ? <NewUploads /> : part === 'review' ? <VideoReview /> : part === 'leave' ? <WhereTheyLeave /> : <ChannelAdvice key={part} kind={part} />}
    </div>
  )
}

import React from 'react'
import { ArrowDownRight, ArrowRight, ArrowUpRight } from 'lucide-react'
import { WAYS } from '@/lib/nextMoves'
import { Tag } from '@/components/ui/primitives'

const ARROWS = { rising: ArrowUpRight, cooling: ArrowDownRight, steady: ArrowRight, quiet: ArrowRight }

/** Rising, steady or cooling. */
export function Way({ way }) {
  if (!WAYS[way]) return null
  const Arrow = ARROWS[way]
  return <Tag tone={WAYS[way][1]}><Arrow className="h-3 w-3" />{WAYS[way][0]}</Tag>
}

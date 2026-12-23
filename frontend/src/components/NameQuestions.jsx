import React, { useState } from 'react'
import { Loader2, SpellCheck } from 'lucide-react'
import { Button, Input } from './ui/primitives'

const WHERE = { captions: 'You said', graphic: 'On a graphic', title: 'In the title' }

/** Names that look misspelled and only he can settle. `onAnswer(word, right)` resolves once it's saved. */
export function NameQuestions({ names, onAnswer }) {
  const [typed, setTyped] = useState({})
  const [saving, setSaving] = useState('')
  if (!names?.length) return null
  const answer = async (word, right) => {
    setSaving(word)
    try { await onAnswer(word, right) } finally { setSaving('') }
  }
  return (
    <section aria-label="Names to check" className="surface-card space-y-3 rounded-[11px] p-4">
      <div>
        <h3 className="flex items-center gap-1.5 text-[13px] font-semibold"><SpellCheck className="h-4 w-4 text-amber-300" />{names.length === 1 ? 'Is this name right?' : `Are these ${names.length} names right?`}</h3>
        <p className="mt-0.5 text-[13px] text-[var(--ink-muted)]">Your answer is remembered for your next videos.</p>
      </div>
      {names.map((n) => {
        const right = (typed[n.word] ?? n.guess).trim()
        return (
          <form key={n.word} className="space-y-1.5" onSubmit={(e) => { e.preventDefault(); if (right && right !== n.word) void answer(n.word, right) }}>
            <p className="text-[13px]"><span className="font-semibold">{n.word}</span> <span className="text-[var(--ink-muted)]">{WHERE[n.where]}: “{n.around}”</span></p>
            <div className="flex flex-wrap items-center gap-1.5">
              <Input value={typed[n.word] ?? n.guess} onChange={(e) => setTyped((t) => ({ ...t, [n.word]: e.target.value }))} placeholder="Right spelling" aria-label={`Right spelling of ${n.word}`} className="min-w-[140px] flex-1" />
              <Button type="submit" disabled={!!saving || !right || right === n.word}>{saving === n.word ? <Loader2 className="h-4 w-4 animate-spin" /> : null}Change it</Button>
              <Button type="button" disabled={!!saving} onClick={() => void answer(n.word, n.word)}>It's right</Button>
            </div>
          </form>
        )
      })}
    </section>
  )
}

import React, { useState } from 'react'
import { createPortal } from 'react-dom'

/** A short explanation on hover or focus. It floats over everything, so a table can't cut it off. */
export function Tip({ text, children }) {
  const [at, setAt] = useState(null)
  const show = (e) => {
    const r = e.currentTarget.getBoundingClientRect()
    setAt({ left: Math.min(Math.max(r.left + r.width / 2, 140), window.innerWidth - 140), top: r.top - 6 })
  }
  const hide = () => setAt(null)
  return (
    <span tabIndex={0} aria-label={text} className="inline-flex cursor-help rounded-[6px]" onMouseEnter={show} onMouseLeave={hide} onFocus={show} onBlur={hide}>
      {children}
      {at && createPortal(
        <span role="tooltip" className="pointer-events-none fixed z-50 w-max max-w-[260px] -translate-x-1/2 -translate-y-full rounded-[8px] border border-[var(--border-strong)] bg-[var(--surface)] px-2.5 py-1.5 text-[12px] leading-snug text-[var(--ink)] shadow-md" style={at}>{text}</span>,
        document.body)}
    </span>
  )
}

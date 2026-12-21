const SCALE = { billion: 'B', million: 'M', trillion: 'T', thousand: 'K', percent: '%' }

// First real figure in the text, skipping bare years and form names such as "10-Q".
function firstFigure(text) {
  const re = /(\$)?(\d[\d,]*(?:\.\d+)?)\s*(%|percent\b|billion\b|million\b|trillion\b|thousand\b|[KMBTx]\b)?(?!\d|-?[A-Za-z])/gi
  for (const m of text.matchAll(re)) {
    const n = Number(m[2].replace(/,/g, ''))
    if (!Number.isFinite(n)) continue
    if (!m[1] && !m[3] && /^(19|20)\d\d$/.test(m[2])) continue
    const unit = (m[3] || '').toLowerCase()
    return { prefix: m[1] || '', statNumber: n, suffix: SCALE[unit] || (unit === 'x' ? 'x' : unit.toUpperCase()) }
  }
  return null
}

/**
 * Pick a template and props for "add graphic" on a suggested slot.
 * A slot carries only words, so use the figure those words contain; without one, quote the line
 * instead of rendering an empty stat card.
 */
export function slotToGraphic(slot, ticker = '') {
  const title = slot.title || 'Key Takeaway'
  const base = { ticker, kicker: (ticker || 'KEY PROOF').toUpperCase(), headline: title, sentiment: 'gold' }
  if (slot.suggested_template === 'short_drawdown_chart' && ticker) {
    return { template: 'short_drawdown_chart', props: base }
  }
  const figure = firstFigure(`${slot.trigger_phrase || ''} | ${title}`)
  if (figure) return { template: 'short_stat_punch', props: { ...base, ...figure, statUnit: title } }
  return { template: 'short_quote_card', props: { ...base, quote: slot.trigger_phrase || title } }
}

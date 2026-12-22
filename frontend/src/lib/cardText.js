// Read and edit what a graphic shows, by the field names the fact check reports.

const SCALE = { thousand: 'K', million: 'M', billion: 'B', trillion: 'T', percent: '%' }

function numberField(props) {
  return ['toValue', 'statNumber'].find((k) => props?.[k] !== undefined && props[k] !== null && props[k] !== '')
}

/** The big number on a stat card as the viewer sees it, e.g. "$1.6T". */
export function cardMetric(props = {}) {
  const key = numberField(props)
  return key ? `${props.prefix || ''}${props[key]}${props.suffix || ''}` : String(props.value ?? '')
}

/** Stat cards draw prefix + number + suffix, so split typed text into those fields. */
export function withMetric(props = {}, text = '') {
  const m = String(text).trim().match(/^([^\d.]*?)(-?)(\d[\d,]*(?:\.\d+)?|\.\d+)\s*(.*)$/)
  const next = { ...props }
  const key = numberField(props) || 'statNumber'
  delete next.value
  if (!m) {
    // Mid-typing ("$") or cleared: keep the text in the box; the card shows no number yet.
    delete next[key]
    return { ...next, value: text }
  }
  const digits = m[3].replace(/,/g, '')
  const suffix = SCALE[m[4].toLowerCase()] || m[4]
  next[key] = Number(digits)
  next.prefix = m[1] + m[2]
  next.suffix = suffix
  next.decimals = (digits.split('.')[1] || '').length
  return next
}

const steps = (path) => path.match(/[^.[\]]+/g) || []

export function fieldText(props, path) {
  if (path === 'statNumber' || path === 'toValue') return cardMetric(props)
  const v = steps(path).reduce((node, k) => node?.[k], props)
  return v === undefined || v === null ? '' : String(v)
}

/** Copy of `props` with the text at `path` ("items[0].metric") replaced. */
export function withFieldText(props, path, text) {
  if (path === 'statNumber' || path === 'toValue') return withMetric(props, text)
  const keys = steps(path)
  const set = (node, i) => {
    if (i === keys.length) return typeof node === 'number' && Number.isFinite(Number(text)) ? Number(text) : text
    const copy = Array.isArray(node) ? [...node] : { ...node }
    copy[keys[i]] = set(copy[keys[i]], i + 1)
    return copy
  }
  return set(props, 0)
}

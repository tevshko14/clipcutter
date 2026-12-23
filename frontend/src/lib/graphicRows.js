// Form fields for the two graphics that are lists of facts: who pays whom, and price target cases.
// [field, label, kind]. Field names match cc_motion_registry.py.
export const GRAPHIC_ROWS = {
  money_flow: {
    key: 'parties',
    one: 'Company',
    fields: [
      ['name', 'Company'],
      ['gives', 'What it gets'],
      ['note', 'Short note, like Reported'],
      ['sub', 'Small line under the name'],
      ['planned', 'Planned, nothing paid yet', 'yes/no'],
      ['returns', 'The money comes back', 'yes/no'],
    ],
  },
  price_math: {
    key: 'cases',
    one: 'Case',
    fields: [
      ['name', 'Name'],
      ['price', 'Price you say'],
      ['revenue', 'Revenue'],
      ['margin', 'Profit margin'],
      ['eps', 'Earnings per share'],
      ['multiple', 'Earnings multiple'],
    ],
  },
}

export const ROW_LIMIT = 3

const LABELS = {
  money_flow: { title: 'Headline', turn: 'Closing headline, once the money comes back', hub: 'Main company', hubNote: 'Small line under it' },
  beat_bar: { title: 'Headline', label: 'What is measured', expected: 'What was expected', actual: 'What came in', expectedLabel: 'Whose expectation', actualLabel: 'Word above the result' },
  company_slice: { title: 'Headline', sharesBefore: 'Shares before', sharesAfter: 'Shares now', beforeLabel: 'When, before', afterLabel: 'When, now', change: 'Or: share count changed by (like 35%)', direction: 'more or fewer shares' },
  call_receipt: { title: 'Headline (optional)', quote: 'Your words', companyName: 'Company' },
  price_math: { title: 'Headline', today: 'Share price today', shares: 'Share count (only if there is no earnings per share)' },
}

export function graphicLabel(template, key) {
  return LABELS[template]?.[key] || ''
}

/** Rows to show: at least one, and only real rows. */
export function readRows(value) {
  const rows = (Array.isArray(value) ? value : []).filter((r) => r && typeof r === 'object' && !Array.isArray(r))
  return rows.length ? rows : [{}]
}

export function setRow(value, index, field, next) {
  return readRows(value).map((r, i) => (i === index ? { ...r, [field]: next } : r))
}

/** What a field the graphic doesn't have should show: empty, never the sample's figure. */
export function emptyLike(sample) {
  if (Array.isArray(sample)) return []
  if (typeof sample === 'boolean') return false
  return typeof sample === 'string' ? '' : undefined
}

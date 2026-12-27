/** Whether a title only has the ticker (NBIS), not the company's name (Nebius). company: {ticker, name, strict}; strict tickers are also plain words, like NOW. */
export function onlyTicker(title, company) {
  if (!title || !company) return false
  const t = company.ticker, name = company.name.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
  if (new RegExp(`(^|[^\\w])${name}(?!\\w)`, 'i').test(title)) return false
  return new RegExp(company.strict ? `\\$${t}\\b|\\(${t}\\)` : `\\b${t}\\b`).test(title)
}

/** The titles made next to an AI's own ones. */
export const isExtra = (t) => Boolean(t.from_results || t.from_name)

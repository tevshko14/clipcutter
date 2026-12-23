// Keeps bar heights honest: what a bar's label says and how tall it is must agree.

export type Labeled = { value: number; display: string };

const SCALE: Record<string, number> = { K: 1e3, M: 1e6, B: 1e9, T: 1e12 };
const SHOWN = /^[^\d$€£¥+\-−–.]*[+\-−–]?\s*([$€£¥]?)\s*[+\-−–]?((?:\d[\d,]*)?\.?\d+)\s*([KMBT])?(?![a-z])\s*(%|x(?![a-z]))?\s*(\/\s*[a-z]+)?/i;

function readShown(display: string) {
  const m = String(display).match(SHOWN);
  if (!m) return null;
  const size = Number(m[2].replace(/,/g, '')) * (m[3] ? SCALE[m[3].toUpperCase()] : 1);
  return { size, unit: `${m[1]}|${(m[4] || '').toLowerCase()}|${(m[5] || '').replace(/\s/g, '').toLowerCase()}` };
}

/** The values to draw, or null when the labels measure different things ("$80" next to "$9.50/yr"). */
export function comparableValues(rows: Labeled[]): number[] | null {
  const plain = rows.map((r) => r.value);
  const shown = rows.map((r) => readShown(r.display));
  const read = shown.filter((s): s is { size: number; unit: string } => Boolean(s));
  if (new Set(read.map((s) => s.unit)).size > 1) return null;
  const ratios = shown.flatMap((s, i) => (s && s.size && plain[i] ? [s.size / Math.abs(plain[i])] : []));
  if (ratios.length < 2 || Math.max(...ratios) / Math.min(...ratios) < 1.15) return plain;
  // "$900M" typed as 900 beside "$1.2B" typed as 1.2: trust the labels.
  if (read.length !== rows.length) return null;
  return shown.map((s, i) => (s as { size: number }).size * (plain[i] < 0 ? -1 : 1));
}

/** Pixels each bar rises above or falls below one shared zero line. */
export function signedBars(values: number[], height: number): { below: number; bars: number[] } {
  const up = Math.max(0, ...values);
  const down = Math.max(0, ...values.map((v) => -v));
  const span = up + down || 1;
  return { below: (down / span) * height, bars: values.map((v) => (v / span) * height) };
}

/** Splits a note at its first comma, never inside a number such as 7,400. */
export function splitNote(note: string): string[] {
  const parts = note.split(/,(?!\d)\s*(?=.)/);
  return parts.length > 1 ? [`${parts[0]},`, parts.slice(1).join(', ')] : parts;
}

export function isNegative(value: string): boolean {
  return /^\s*[-−–]\s*[$€£¥]?\d/.test(value);
}

const WORDS: Record<string, string> = { thousand: 'K', million: 'M', billion: 'B', trillion: 'T' };
const AMOUNT = /^([~≈])?\s*([+\-−–])?\s*([$€£¥])?\s*([+\-−–])?\s*(\d[\d,]*(?:\.\d+)?)\s*(thousand|million|billion|trillion|[KMBT](?![a-z]))?\s*(%|[a-z]{1,8}(?:\/[a-z]{1,6})?|\/\s*[a-z]{1,6})?$/i;

export type Amount = { value: number; shown: number; decimals: number; currency: string; scale: string; unit: string; about: boolean };

/** Reads a label that is one plain amount ("$359M", "−1.3 billion", "45 Days"). Null for anything else, including years. */
export function readAmount(label: unknown): Amount | null {
  const m = String(label ?? '').trim().match(AMOUNT);
  if (!m) return null;
  const digits = m[5].replace(/,/g, '');
  const scale = m[6] ? WORDS[m[6].toLowerCase()] || m[6].toUpperCase() : '';
  const unit = (m[7] || '').replace(/\s/g, '').toLowerCase().replace(/([a-z]{3,})s$/, '$1');
  if (!m[3] && !scale && !unit && /^(19|20)\d\d$/.test(digits)) return null;
  const shown = Number(digits) * (/[-−–]/.test(`${m[2] || ''}${m[4] || ''}`) ? -1 : 1);
  return { value: shown * (scale ? SCALE[scale] : 1), shown, decimals: (digits.split('.')[1] || '').length, currency: m[3] || '', scale, unit, about: Boolean(m[1]) };
}

export const sameUnit = (a: Amount | null, b: Amount | null): boolean => Boolean(a && b && a.currency === b.currency && a.unit === b.unit);

const TIME = 'ago|prior|previous|original|initial|last|then|before|early|current|today|now|target|after|guided|guidance|actual|heading|new|expanded';
const WHEN = new RegExp(`\\b(19|20)\\d\\d\\b|\\bq[1-4]\\b|\\bfy ?\\d|\\b(${TIME})\\b|\\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\\b`, 'gi');
const FILLER = /\b(weeks?|days?|months?|years?|quarters?|into|of|the|this|by|first|end)\b|[^a-z\s]/gi;

/**
 * True when the two labels name one thing at two times ("2 Weeks Ago", "Current Cash"). "2027 Planned CapEx" and
 * "Current Market Cap" both name a time but measure different things, so their difference means nothing.
 */
export function isBeforeAfter(left: unknown, right: unknown): boolean {
  const labels = [String(left ?? ''), String(right ?? '')];
  if (!labels.every((l) => l.search(WHEN) >= 0)) return false;
  const [a, b] = labels.map((l) => l.replace(WHEN, ' ').replace(FILLER, ' ').toLowerCase().split(/\s+/).filter(Boolean));
  return a.every((w) => b.includes(w)) || b.every((w) => a.includes(w));
}

/** "−$148M" for $359M then $211M. Empty when the subtraction can't be shown in one unit. */
export function changeLabel(a: Amount, b: Amount): string {
  if (!sameUnit(a, b) || a.scale !== b.scale || a.about || b.about) return '';
  const diff = b.shown - a.shown;
  const size = Math.abs(diff).toLocaleString('en-US', { maximumFractionDigits: Math.max(a.decimals, b.decimals) });
  const unit = a.unit === '%' ? ' pts' : a.unit ? ` ${a.unit}` : '';
  return `${diff < 0 ? '−' : '+'}${a.currency}${size}${a.scale}${unit}`;
}

/** 20 for 5%: only when a percentage is exactly one in a whole number. */
export function oneIn(percent: number): number | null {
  const n = 100 / percent;
  return percent > 0 && n >= 2 && n <= 40 && Math.abs(n - Math.round(n)) < 1e-6 ? Math.round(n) : null;
}

/** Round gridline values between lo and hi: three or more where the range allows it. */
export function roundTicks(lo: number, hi: number): number[] {
  const span = hi - lo || Math.abs(hi) || 1;
  const base = 10 ** Math.floor(Math.log10(span));
  const at = (step: number) => {
    const out: number[] = [];
    for (let i = Math.ceil(lo / step); i * step <= hi + step * 1e-6; i++) out.push(Number((i * step).toPrecision(12)));
    return out;
  };
  const tries = [5, 2.5, 2, 1, 0.5, 0.25, 0.2, 0.1].map((k) => at(k * base));
  return tries.find((t) => t.length >= 3) || tries[tries.length - 1];
}

/** "$121M Common Stock Buyback" becomes ["$121M", "Common Stock Buyback"]. No leading amount, or a year: ["", all]. */
export function leadingAmount(text: unknown): [string, string] {
  const all = String(text ?? '').trim();
  const m = all.match(/^([~<>+\-−–]?\s?[$€£¥]?[+\-−–]?\d[\d,]*(?:\.\d+)?\s?(?:(?:thousand|million|billion|trillion|[KMBT])(?![a-z]))?(?:%|x(?![a-z])|\s?bps(?![a-z]))?\+?)\s+(\S.*)$/i);
  return m && !/^(19|20)\d\d$/.test(m[1]) && !/^([–—/-]|(to|or|and|of|out of)\s+[$€£¥]?\d)/i.test(m[2]) ? [m[1].trim(), m[2]] : ['', all];
}

/** Splits "Inflows: only 1.4% of outflows" or "ETF outflows ($3.4B)" into a point and its detail. */
export function splitPoint(text: unknown): [string, string] {
  const all = String(text ?? '').trim();
  const m = all.match(/^(.{3,60}?)(?::\s+|\s+[–—]\s+)(\S.*)$/) || all.match(/^(.{3,60}?)\s+\(([^()]+)\)$/);
  return m ? [m[1], m[2]] : [all, ''];
}

const ACRONYM = /^(AI|NBIS|US|USA|UK|EU|EV|ETF|ETFS|IPO|SEC|EPS|FCF|NAV|ETH|BTC|HBM|GPU|GPUS|CPU|CEO|CFO|ROI|ROE|YOY|QOQ|M&A|API|GAAP|EBITDA|SAAS|ARR|TAM|DRAM|NAND|NYSE|ATM|AEC|DSP|ASIC|LLM|KPI|CAGR|P\/E|S&P|GW|MW|FY\d*|Q[1-4]|YTD|ATH|APY|ARPU|ROAS|SOTP|CPI|PPI|GDP|FOMC|FDA|FBI|DOJ|FTC|DOE|NASA|MENA|UAE|USD|VC|UX|UBS|FUD|PE|AMD|AMZN|AAPL|NVDA|TSLA|GOOGL|INTC|ORCL|APLD|IREN|II|III|OG|AOC|KYC|PA|CA|GA|VA|WA|IA|AR|AZ|AK|UT|MA|MI|LA|RI|[A-Z]*\d[A-Z\d.-]*)$/;

// Names that aren't plain title case, for when the graphic's other text doesn't spell them.
const NAMES = new Map(['SpaceX', 'SoFi', 'ByteDance', 'mNAV', 'GPUs', 'TPUs', 'Nscale', 'OpenAI', 'xAI', 'ClickHouse', 'CoreWeave', 'BitMine', 'BlackRock', 'CrowdStrike', 'MicroStrategy', 'BofA', 'CapEx', 'OpEx', 'SaaS', 'YoY', 'QoQ', 'MoM'].map((n) => [n.toUpperCase(), n]));

const SMALL = /^(a|an|and|as|at|but|by|for|from|in|into|of|on|or|the|to|vs\.?|with)$/;

/**
 * Turns a shouted label into title case. Short forms stay as they are, and a name is written the way the
 * graphic's other text writes it ("CLICKHOUSE" becomes "ClickHouse").
 */
export function calmCase(text: unknown, others?: unknown): string {
  const s = String(text ?? '').trim();
  if (!s || s !== s.toUpperCase() || !/[A-Z]{2}/.test(s)) return s;
  const known = new Map<string, string>();
  const read = (v: unknown): void => {
    if (typeof v === 'string' && v !== v.toUpperCase()) (v.match(/[A-Za-z][A-Za-z\d&-]*/g) || []).forEach((w) => /[A-Z]/.test(w.slice(1)) && known.set(w.toUpperCase(), w));
    else if (v && typeof v === 'object') Object.entries(v).forEach(([k, x]) => (k === 'ticker' && x ? known.set(String(x).replace(/^\$/, '').toUpperCase(), String(x).replace(/^\$/, '')) : read(x)));
  };
  read(others);
  let first = true;
  const parts = s.split(/([^A-Z\d&'’.\/-]+)/), last = parts.reduce((at, w, i) => (/[A-Z]/.test(w) ? i : at), 0);
  return parts.map((w, i) => {
    if (!/[A-Z]/.test(w)) return w;
    const start = first;
    first = false;
    const bare = w.replace(/\.$/, '');
    const owner = bare.match(/^([A-Z&]+)(['’])S$/);  // NVDA'S: the name keeps its capitals
    if (owner && (known.has(owner[1]) || NAMES.has(owner[1]))) return `${known.get(owner[1]) || NAMES.get(owner[1])}${owner[2]}s`;
    if (known.has(bare)) return known.get(bare) as string;
    if (NAMES.has(bare)) return NAMES.get(bare) as string;
    // No vowel means a ticker or a short form (BMNP), apart from "vs".
    if (ACRONYM.test(bare) || (/^[B-DF-HJ-NP-TV-XZ]{2,5}$/.test(bare) && bare !== 'VS')) return w;
    const low = w.toLowerCase();
    return !start && i !== last && SMALL.test(low) ? low : low.replace(/(^|[-/])([a-z])/g, (_, a, b) => a + b.toUpperCase());
  }).join('');
}

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

/** "2025-12-22" becomes "Dec 22, 2025", also inside a longer label. */
export const prettyDate = (text: string): string =>
  text.replace(/(?<![\w-])((?:19|20)\d\d)-(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])(?:T[\d:.]+Z?)?(?![\w-])/g, (_, y, m, d) => `${MONTHS[Number(m) - 1]} ${Number(d)}, ${y}`);

/** Axis labels: "Dec '25" becomes "Dec 2025" and "Dec 02" becomes "Dec 2". */
const axisDate = (text: unknown): string => prettyDate(String(text ?? '')).replace(/^([A-Z][a-z]{2}) '(\d\d)$/, '$1 20$2').replace(/^([A-Z][a-z]{2}) 0(\d)$/, '$1 $2');

/** The same props with every date written for a viewer. File paths and links are left alone. */
export function prettyDates<T>(props: T): T {
  if (typeof props === 'string') return prettyDate(props) as unknown as T;
  if (Array.isArray(props)) return props.map((v) => prettyDates(v)) as unknown as T;
  if (!props || typeof props !== 'object') return props;
  return Object.fromEntries(Object.entries(props).map(([k, v]) => [k, /path|url|uri|src|file/i.test(k) ? v : k === 'dateLabels' && Array.isArray(v) ? v.map(axisDate) : prettyDates(v)])) as T;
}

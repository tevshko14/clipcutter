import React, { useEffect, useState } from 'react'
import { Check, ChevronDown, Loader2, Undo2, Upload } from 'lucide-react'
import { toast } from 'sonner'
import { api } from '@/lib/api'
import { cn } from '@/lib/utils'
import { count, day, length, many, money, percent, sort } from '@/lib/channel'
import { AutoNumbers } from '@/components/AutoNumbers'
import { Label, LabelForm } from '@/components/ChannelLabel'
import { Button, ToggleSwitch } from '@/components/ui/primitives'

const WHY = {
  short: '3 minutes or less', live: "Show's name in the title", video: 'Under 30 minutes, no show named', long: 'Long, but no show named', brief_show: 'Show named, but very short',
  show: "Show's name in the title", card: 'From its card in ClipCutter', five: 'Five stocks in the title', dollar: '$TICKER in the title', one: 'One company in the title',
  ending: 'Ends like your earlier shows', card_like: 'From a card with a similar title', several: 'Several companies in the title', none: 'No show or company in the title', his: 'From your sheet',
}
const NUMBERS = [
  ['views', 'Views', count], ['watch', 'Watch hours', (n) => (n === null ? '–' : n.toFixed(1))], ['subs', 'Subscribers', count],
  ['rev', 'Revenue', money], ['imp', 'Impressions', count], ['ctr', 'Click rate', percent], ['engaged', 'Engaged views', count],
]

export function ChannelCheck({ draft, last, labels, reading, membersOut, onPick, onRead, act }) {
  const [busy, setBusy] = useState(false)

  async function run(method, url, body) {
    setBusy(true)
    const d = await act(method, url, body)
    setBusy(false)
    return d
  }
  const answer = (items) => run('PUT', '/api/channel/check', { items })
  const members = <Members out={membersOut} onChange={(out) => run('PUT', '/api/channel/members', { out })} />

  async function save() {
    const d = await run('POST', '/api/channel/save', {})
    if (!d) return
    const { added, updated, waiting } = d.saved
    toast.success(`${many(added, 'video')} added, ${count(updated)} updated`, {
      description: waiting ? `${many(waiting, 'video')} still ${waiting === 1 ? 'waits' : 'wait'} for you.` : undefined,
      duration: 10000,
      action: { label: 'Undo', onClick: undo },
    })
  }
  async function undo() {
    if (await run('POST', '/api/channel/undo', {})) toast.success('Your numbers are back to how they were')
  }

  if (reading) {
    return <div className="py-24 text-center text-[14px] text-[var(--ink-secondary)]"><Loader2 className="mx-auto mb-3 h-5 w-5 animate-spin" />Checking every video in the export</div>
  }
  if (!draft) {
    return (
      <div className="mx-auto max-w-[760px] px-6 py-8">
        <AutoNumbers act={act} onRead={onRead} />
        <button type="button" onClick={onPick} className="flex w-full cursor-pointer flex-col items-center rounded-[14px] border border-dashed border-[var(--border-strong)] px-6 py-12 text-center transition-colors hover:bg-[var(--surface-hover)]">
          <Upload className="mb-3 h-5 w-5 text-[var(--ink-secondary)]" />
          <span className="text-[17px] font-semibold tracking-[-0.015em]">Drop your YouTube Studio export here</span>
          <span className="mt-1 text-[14px] text-[var(--ink-secondary)]">Or click to pick it. Nothing changes in your numbers until you press Save.</span>
        </button>
        <p className="mt-5 text-[14px] leading-relaxed text-[var(--ink-secondary)]">
          In YouTube Studio, open Analytics, then Advanced mode. Set the dates to <b className="font-semibold text-[var(--ink)]">Lifetime</b> and download it as a CSV. The zip file it gives you works as it is.
        </p>
        <p className="mt-2 text-[14px] leading-relaxed text-[var(--ink-secondary)]">
          If you can, add the <b className="font-semibold text-[var(--ink)]">Engaged views</b> column first, with the plus next to the columns. That's YouTube's stricter count: only people who stayed past the first seconds. ClipCutter keeps it when it's in the file.
        </p>
        <LastSave last={last} busy={busy} onUndo={undo} />
        <Rules members={members} />
      </div>
    )
  }

  const s = sort(draft)
  return (
    <div className="mx-auto max-w-[1080px] px-6 pb-10">
      <div className="sticky top-0 z-10 -mx-6 flex flex-wrap items-center justify-between gap-3 border-b border-[var(--border)] bg-[var(--surface)] px-6 py-4">
        <div>
          <h2 className="text-[18px] font-semibold tracking-[-0.02em]">{s.waiting ? `${many(s.waiting, 'video')} to check` : s.canSave ? 'All checked. Press Save to finish' : 'Everything is checked'}</h2>
          <p className="mt-0.5 text-[13px] text-[var(--ink-secondary)]">
            Ready to save: {many(s.add, 'new video')} and {many(s.update, 'update')}.{s.waiting > 0 ? ' What you leave open keeps waiting here.' : s.canSave && " Your charts don't have them yet."}
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Discard busy={busy} onDiscard={() => run('DELETE', '/api/channel/check')} />
          <Button variant="primary" disabled={busy || !s.canSave} onClick={save}>{busy && <Loader2 className="h-3.5 w-3.5 animate-spin" />}{s.add + s.update ? `Save ${count(s.add + s.update)}` : 'Save'}</Button>
        </div>
      </div>

      {draft.starts && (
        <p className="mt-5 border-l-2 border-[var(--warn)] pl-3 text-[14px] leading-relaxed">
          This export only counts views from about {day(draft.starts)}. {many(draft.left.length, 'older video')} {draft.left.length === 1 ? 'keeps its' : 'keep their'} saved numbers
          {draft.missed.length > 0 && `, and ${count(draft.missed.length)} not in your numbers yet ${draft.missed.length === 1 ? 'was' : 'were'} left out`}. Set the dates to Lifetime next time and everything updates.
        </p>
      )}

      {s.ask.length > 0 && (
        <Section title="Needs your OK" note="Fix the kind or the label if it's wrong, then approve."
          action={s.suggested.length > 1 && <Button size="sm" disabled={busy} onClick={() => answer(s.suggested.map((n) => ({ id: n.id, ok: true })))}><Check className="h-3.5 w-3.5" />Approve all {s.suggested.length} suggestions</Button>}>
          {s.ask.map((n) => <Ask key={draft.id + n.id} n={n} labels={labels} busy={busy} answer={answer} />)}
        </Section>
      )}

      {draft.held.length > 0 && (
        <Section title="Numbers held back" note="These don't look right next to what you have. Until you choose, the old ones stay."
          action={draft.held.length > 2 && (
            <span className="flex gap-2">
              <Button size="sm" variant="ghost" disabled={busy} onClick={() => answer(draft.held.map((h) => ({ id: h.id, use: false })))}>Keep all old</Button>
              <Button size="sm" variant="ghost" disabled={busy} onClick={() => answer(draft.held.map((h) => ({ id: h.id, use: true })))}>Use all new</Button>
            </span>
          )}>
          {draft.held.map((h) => <Held key={h.id} h={h} busy={busy} answer={answer} />)}
        </Section>
      )}

      <div className="mt-8 border-t border-[var(--border)]">
        {s.auto.length > 0 && (
          <Fold title={`${many(s.auto.length, 'new video')} filled in without you`}>
            {s.auto.map((n) => <Auto key={n.id} n={n} labels={labels} busy={busy} answer={answer} />)}
          </Fold>
        )}
        {draft.changed.length > 0 && (
          <Fold title={`${many(draft.changed.length, 'saved video')} with new numbers`}>
            <Changed items={draft.changed} />
          </Fold>
        )}
        {draft.members?.length > 0 && (
          <Fold title={`${many(draft.members.length, 'members-only video')} left out`}>
            <p className="max-w-[70ch] pb-2 text-[13px] leading-relaxed text-[var(--ink-secondary)]">Only members can watch these, so their few views would pull your averages down. They come from YouTube's own list. The switch is under How ClipCutter decides.</p>
            <ul className="text-[13px] tabular-nums">
              {draft.members.map((n) => <li key={n.id} className="flex gap-4 border-b border-[var(--border)] py-1.5 last:border-0"><span className="min-w-0 flex-1 truncate" title={n.title}>{n.title}</span><span className="text-[var(--ink-secondary)]">{day(n.date, true)}</span><span className="w-[90px] text-right">{many(n.views, 'view')}</span></li>)}
            </ul>
          </Fold>
        )}
        <p className="py-3 text-[13px] text-[var(--ink-secondary)]">
          {draft.file}, {many(draft.seen, 'video')}, newest from {day(draft.newest)}.{' '}
          {draft.public === null && "YouTube's public view counts couldn't be reached, so that check was skipped."}
          {draft.public > 0 && `${many(draft.public, 'long video')} also checked against YouTube's public view count.`}
          {!draft.auto && draft.engaged === false && ' It has no Engaged views column.'}
        </p>
      </div>
      <div className="mt-8 [&>section]:mb-0 [&>section]:border-0 [&>section]:pb-0"><AutoNumbers act={act} onRead={onRead} /></div>
      <LastSave last={last} busy={busy} onUndo={undo} />
      <Rules members={members} />
    </div>
  )
}

function Section({ title, note, action, children }) {
  return (
    <section className="mt-7">
      <div className="flex flex-wrap items-end justify-between gap-3 border-b border-[var(--border)] pb-3">
        <div><h3 className="text-[16px] font-semibold tracking-[-0.015em]">{title}</h3><p className="mt-0.5 text-[13px] text-[var(--ink-secondary)]">{note}</p></div>
        {action}
      </div>
      {children}
    </section>
  )
}

function Fold({ title, children }) {
  const [open, setOpen] = useState(false)
  return (
    <div className="border-b border-[var(--border)]">
      <button type="button" aria-expanded={open} onClick={() => setOpen(!open)} className="flex w-full cursor-pointer items-center gap-1.5 py-3 text-left text-[14px] font-medium hover:text-[var(--ink-secondary)]">
        {title}<ChevronDown className={cn('h-4 w-4 text-[var(--ink-muted)] transition-transform', open && 'rotate-180')} />
      </button>
      {open && <div className="pb-4">{children}</div>}
    </div>
  )
}

/** The biggest jumps first. */
function Changed({ items }) {
  const gain = (c) => c.new.views - (c.old.views || 0)
  return (
    <table className="w-full table-fixed text-[13px] tabular-nums">
      <colgroup><col /><col className="w-[80px]" /><col className="w-[110px]" /><col className="w-[110px]" /></colgroup>
      <thead><tr className="border-b border-[var(--border)] text-right text-[12px] text-[var(--ink-muted)]"><th className="py-1.5 text-left font-medium">Video</th><th className="font-medium">Published</th><th className="font-medium">Views before</th><th className="font-medium">Views now</th></tr></thead>
      <tbody>
        {[...items].sort((a, b) => gain(b) - gain(a)).map((c) => (
          <tr key={c.id} className="border-b border-[var(--border)] text-right last:border-0">
            <td className="truncate py-2 pr-4 text-left" title={c.new.title}>{c.new.title}</td>
            <td className="text-[var(--ink-secondary)]">{day(c.new.date)}</td>
            <td className="text-[var(--ink-secondary)]">{count(c.old.views)}</td>
            <td className="font-medium">{count(c.new.views)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  )
}

const About = ({ n, children }) => (
  <div className="min-w-[260px] flex-1">
    <p className="text-[14px] font-medium leading-snug">{n.title}</p>
    <p className="mt-0.5 text-[12px] text-[var(--ink-secondary)] tabular-nums">{day(n.date)}, {length(n.sec)} long, {count(n.views)} views{children}</p>
  </div>
)

function Ask({ n, labels, busy, answer }) {
  if (n.use === false) {
    return <Row><About n={n} /><Settled busy={busy} onBack={() => answer([{ id: n.id, use: null }])}>Left out</Settled></Row>
  }
  const labeled = n.ok || (n.sure.type && n.sure.ticker)
  return (
    <Row>
      <About n={n}>{!labeled && `. ${WHY[n.sure.ticker ? n.rule.type : n.rule.ticker]}`}</About>
      <div className="flex flex-col items-end gap-2">
        {labeled
          ? <Settled busy={busy} onBack={n.ok ? () => answer([{ id: n.id, ok: false }]) : null}>{n.type} <Label ticker={n.ticker} /></Settled>
          : <LabelForm type={n.type} ticker={n.ticker} labels={labels} button="Approve" busy={busy} onSubmit={(type, ticker) => answer([{ id: n.id, type, ticker }])} />}
        {n.why && (n.use === true
          ? <Settled busy={busy} onBack={() => answer([{ id: n.id, use: null }])}>Numbers accepted</Settled>
          : (
            <span className="flex items-center gap-2 text-[13px] text-[var(--warn)]">{n.why}
              <Button size="xs" disabled={busy} onClick={() => answer([{ id: n.id, use: true }])}>Add it anyway</Button>
              <Button size="xs" variant="ghost" disabled={busy} onClick={() => answer([{ id: n.id, use: false }])}>Leave out</Button>
            </span>
          ))}
      </div>
    </Row>
  )
}

function Auto({ n, labels, busy, answer }) {
  const [edit, setEdit] = useState(false)
  return (
    <Row>
      <About n={n}>{`. ${WHY[n.rule.ticker]}`}</About>
      {edit
        ? <LabelForm type={n.type} ticker={n.ticker} labels={labels} button="Use this" busy={busy} onCancel={() => setEdit(false)} onSubmit={(type, ticker) => { setEdit(false); void answer([{ id: n.id, type, ticker }]) }} />
        : <span className="flex shrink-0 items-center gap-3 text-[13px]">{n.type} <Label ticker={n.ticker} /><Button size="xs" variant="ghost" onClick={() => setEdit(true)}>Change</Button></span>}
    </Row>
  )
}

function Held({ h, busy, answer }) {
  return (
    <div className="border-b border-[var(--border)] py-3.5">
      <div className="flex items-start justify-between gap-6">
        <About n={h.new}>. <span className="text-[var(--warn)]">{h.why}</span></About>
        <div className="flex shrink-0 gap-2" role="group" aria-label={`Numbers for ${h.new.title}`}>
          {[[false, 'Keep old'], [true, 'Use new']].map(([use, label]) => (
            <Button key={label} size="sm" disabled={busy} aria-pressed={h.use === use} variant={h.use === use ? 'primary' : 'secondary'} onClick={() => answer([{ id: h.id, use: h.use === use ? null : use }])}>{label}</Button>
          ))}
        </div>
      </div>
      <dl className="mt-2.5 grid grid-cols-3 gap-x-6 gap-y-2 text-[13px] tabular-nums sm:grid-cols-6">
        {NUMBERS.filter(([key]) => key !== 'engaged' || (h.new.engaged ?? null) !== null).map(([key, name, show]) => (
          <div key={key}>
            <dt className="text-[12px] text-[var(--ink-muted)]">{name}</dt>
            <dd>{show(h.old[key]) !== show(h.new[key]) && <span className="text-[var(--ink-secondary)]">{show(h.old[key])} to </span>}<b className="font-semibold">{show(h.new[key])}</b></dd>
          </div>
        ))}
      </dl>
    </div>
  )
}

const Row = ({ children }) => <div className="flex flex-wrap items-center justify-between gap-x-6 gap-y-2 border-b border-[var(--border)] py-3 last:border-0">{children}</div>

const Settled = ({ children, busy, onBack }) => (
  <span className="flex h-8 shrink-0 items-center gap-2 text-[13px]">
    <Check className="h-3.5 w-3.5 text-[var(--ok)]" />{children}
    {onBack && <Button size="xs" variant="ghost" disabled={busy} onClick={onBack}>Change</Button>}
  </span>
)

function Discard({ busy, onDiscard }) {
  const [sure, setSure] = useState(false)
  return sure
    ? <><Button variant="brand" disabled={busy} onClick={onDiscard}>Throw it away</Button><Button variant="ghost" onClick={() => setSure(false)}>Keep it</Button></>
    : <Button variant="ghost" disabled={busy} onClick={() => setSure(true)} title="Your saved numbers stay as they are">Discard</Button>
}

function LastSave({ last, busy, onUndo }) {
  if (!last) return null
  return (
    <div className="mt-8 flex items-center justify-between gap-4 border-t border-[var(--border)] pt-4 text-[14px]">
      <p>Last saved {new Date(last.at * 1000).toLocaleDateString('en-US', { month: 'short', day: 'numeric' })}<span className="text-[var(--ink-secondary)]">: {many(last.added, 'video')} added, {count(last.updated)} updated</span></p>
      {last.undo && <Button size="sm" disabled={busy} onClick={onUndo}><Undo2 className="h-3.5 w-3.5" />Undo</Button>}
    </div>
  )
}

/** Which rules fill in by themselves, and how often each agrees with the labels already there. */
const Members = ({ out, onChange }) => <div className="pb-4"><ToggleSwitch id="members-out" checked={out} onCheckedChange={onChange} label="Leave out members-only videos" /></div>

function Rules({ members }) {
  const [open, setOpen] = useState(false)
  const [data, setData] = useState(null)
  useEffect(() => {
    if (!open || data) return
    void api('GET', '/api/channel/rules').then((d) => (d.error ? toast.error(d.error) : setData(d)))
  }, [open, data])
  return (
    <div className="mt-8 border-t border-[var(--border)] text-[14px]">
      <button type="button" aria-expanded={open} onClick={() => setOpen(!open)} className="flex cursor-pointer items-center gap-1.5 py-3 font-medium hover:text-[var(--ink-secondary)]">
        How ClipCutter decides<ChevronDown className={cn('h-4 w-4 text-[var(--ink-muted)] transition-transform', open && 'rotate-180')} />
      </button>
      {open && members}
      {open && !data && <Loader2 className="h-4 w-4 animate-spin text-[var(--ink-muted)]" />}
      {open && data && (
        <>
          <p className="max-w-[70ch] pb-3 text-[13px] leading-relaxed text-[var(--ink-secondary)]">
            A rule that asks starts filling in by itself after you approved it {data.earned} times in a row. One correction, also later in Videos, and it asks again. The counts compare each rule with your own labels of the last year.
          </p>
          <table className="w-full text-[13px] tabular-nums">
            <thead><tr className="border-b border-[var(--border)] text-left text-[12px] text-[var(--ink-muted)]"><th className="py-2 font-medium">What it reads</th><th className="font-medium">Decides</th><th className="text-right font-medium">Agreed with you</th><th className="pl-6 font-medium">Now</th></tr></thead>
            <tbody>
              {data.rules.map((r) => (
                <tr key={r.rule} className="border-b border-[var(--border)] last:border-0">
                  <td className="py-2 pr-4">{r.says}</td><td className="pr-4 text-[var(--ink-secondary)]">{r.part === 'type' ? 'Kind' : 'Label'}</td>
                  <td className="text-right">{r.rule === 'none' || !r.of ? '–' : `${count(r.right)} of ${count(r.of)}`}</td>
                  <td className="pl-6">{r.auto ? <span className="text-[var(--ok)]">Fills in</span> : 'Asks you'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </>
      )}
    </div>
  )
}

/**
 * Visual Beat timeline sorting & magnetic drag-and-drop timestamp snapping for Shorts Studio.
 *
 * Core invariant when dropping a beat between `prev` and `next`:
 *   - `moved.start === prev.end`
 *   - `moved.end === next.start`
 * while keeping every beat >= 0.8s and leaving unrelated beats' WhisperX spoken timestamps intact.
 */

function round2(n) {
  return Math.round(Number(n || 0) * 100) / 100
}

function clamp(n, lo, hi) {
  return Math.max(lo, Math.min(hi, n))
}

export function sortBeatsByTime(beats = []) {
  return [...beats]
    .map((b) => ({ ...b }))
    .sort((a, b) => {
      const ds = Number(a.start || 0) - Number(b.start || 0)
      if (Math.abs(ds) > 0.001) return ds
      return Number(a.end || 0) - Number(b.end || 0)
    })
}

export function hasBeatOrderOrOverlapIssues(beats = []) {
  for (let i = 1; i < beats.length; i++) {
    const prev = beats[i - 1]
    const cur = beats[i]
    if (Number(cur.start || 0) < Number(prev.start || 0) - 0.05) return true
    if (Number(cur.start || 0) < Number(prev.end || 0) - 0.05) return true
  }
  return false
}

/**
 * Snap every beat end-to-end in its current visual order so beats[i].start === beats[i-1].end,
 * preserving each beat's relative duration inside [anchorStart .. targetEnd].
 */
export function snapAllBeatsContiguous(beats = [], totalDur = 0) {
  if (!beats.length) return []
  const copy = beats.map((b) => ({ ...b }))
  if (copy.length === 1) {
    const s = Math.max(0, round2(copy[0].start || 0))
    const e = Math.max(s + 1.0, round2(copy[0].end || totalDur || s + 4.0))
    copy[0].start = s
    copy[0].end = totalDur > s + 1.0 ? Math.min(round2(totalDur), e) : e
    return copy
  }

  const anchorStart = Math.max(0, round2(Math.min(...copy.map((b) => Number(b.start || 0)))))
  const maxEnd = Math.max(Number(totalDur || 0), ...copy.map((b) => Number(b.end || 0)))
  const span = Math.max(copy.length * 1.0, maxEnd - anchorStart)
  const rawDurs = copy.map((b) => Math.max(1.0, Number(b.end || 0) - Number(b.start || 0)))
  const sumRaw = rawDurs.reduce((a, x) => a + x, 0) || span

  let cursor = anchorStart
  for (let i = 0; i < copy.length; i++) {
    const isLast = i === copy.length - 1
    const dur = isLast
      ? Math.max(1.0, round2(anchorStart + span - cursor))
      : Math.max(1.0, round2((rawDurs[i] / sumRaw) * span))
    copy[i].start = round2(cursor)
    copy[i].end = isLast ? round2(Math.max(cursor + 1.0, anchorStart + span)) : round2(cursor + dur)
    cursor = copy[i].end
  }
  return copy
}

/**
 * Move beat at `fromIdx` so it is inserted BEFORE `insertBeforeIdx` (in original list indexing),
 * snapping its timestamps cleanly between its new neighbors:
 *   moved.start === prev.end  AND  moved.end === next.start
 */
export function moveBeatWithSnap(beats = [], fromIdx, insertBeforeIdx, totalDur = 0) {
  const n = beats.length
  if (n < 2) return beats.map((b) => ({ ...b }))
  if (fromIdx < 0 || fromIdx >= n) return beats.map((b) => ({ ...b }))
  const clampedInsert = clamp(insertBeforeIdx, 0, n)
  const targetIdx = clampedInsert > fromIdx ? clampedInsert - 1 : clampedInsert
  if (targetIdx === fromIdx) return beats.map((b) => ({ ...b }))

  const list = beats.map((b) => ({ ...b }))
  const moved = { ...list[fromIdx] }
  const origStart = Number(moved.start || 0)
  const origEnd = Number(moved.end || origStart + 4.0)
  const wantDur = clamp(origEnd - origStart, 1.5, 6.0)

  const wasBeyondDur = totalDur > 0 && origStart >= totalDur - 0.1

  // Fast, natural path for swapping two directly adjacent, already-placed touching beats:
  // Preserves both durations inside their combined [spanStart .. spanEnd] with zero side effects on other beats!
  if (Math.abs(targetIdx - fromIdx) === 1 && !wasBeyondDur) {
    const lo = Math.min(fromIdx, targetIdx)
    const hi = Math.max(fromIdx, targetIdx)
    const prevNeighborGap = lo > 0 ? Number(list[lo].start || 0) - Number(list[lo - 1].end || 0) : 0
    const nextNeighborGap = hi < n - 1 ? Number(list[hi + 1].start || 0) - Number(list[hi].end || 0) : 0
    const targetHasOpenGap = (targetIdx < fromIdx && prevNeighborGap >= 1.0) || (targetIdx > fromIdx && nextNeighborGap >= 1.0)
    if (!targetHasOpenGap) {
      const a = { ...list[lo] }
      const b = { ...list[hi] }
      const spanStart = round2(Math.min(Number(a.start || 0), Number(b.start || 0)))
      const spanEnd = round2(Math.max(Number(a.end || 0), Number(b.end || 0)))
      const durA = Math.max(1.0, Number(a.end || 0) - Number(a.start || 0))
      const durB = Math.max(1.0, Number(b.end || 0) - Number(b.start || 0))
      const totalSpan = Math.max(2.0, spanEnd - spanStart)
      const newBEnd = round2(spanStart + clamp((durB / (durA + durB)) * totalSpan, 0.8, totalSpan - 0.8))
      b.start = spanStart
      b.end = newBEnd
      a.start = newBEnd
      a.end = round2(Math.max(newBEnd + 0.8, spanEnd))
      list[lo] = b
      list[hi] = a
      return list
    }
  }

  // Remove `moved` from its old position and gently heal its old contiguous hole (if it wasn't a fresh tail beat)
  const rest = list.filter((_, i) => i !== fromIdx)
  const wasContiguousPrev =
    fromIdx > 0 && Math.abs(Number(list[fromIdx - 1].end || 0) - origStart) <= 0.35
  const wasContiguousNext =
    fromIdx < n - 1 && Math.abs(Number(list[fromIdx + 1].start || 0) - origEnd) <= 0.35

  if (!wasBeyondDur) {
    if (wasContiguousPrev && wasContiguousNext) {
      const mid = round2((origStart + origEnd) / 2)
      rest[fromIdx - 1].end = mid
      rest[fromIdx].start = mid
    } else if (wasContiguousPrev && fromIdx === n - 1 && totalDur > 0 && origEnd <= totalDur + 0.1) {
      rest[fromIdx - 1].end = round2(origEnd)
    } else if (wasContiguousNext && fromIdx === 0) {
      rest[0].start = round2(origStart)
    }
  }

  // Insert `moved` at `targetIdx` in `rest` and snap strictly to neighbors!
  if (targetIdx === 0) {
    const next = rest[0]
    const nextStart = Number(next.start || 0)
    const nextEnd = Number(next.end || nextStart + 4.0)
    if (nextStart >= 1.2) {
      moved.end = round2(nextStart)
      moved.start = round2(Math.max(0, nextStart - wantDur))
    } else {
      const cut = round2(clamp(wantDur, 1.0, Math.max(1.0, (nextEnd - nextStart) * 0.45)))
      moved.start = 0
      moved.end = cut
      next.start = cut
    }
    return [moved, ...rest]
  }

  if (targetIdx >= rest.length) {
    const prev = rest[rest.length - 1]
    const prevStart = Number(prev.start || 0)
    const prevEnd = Number(prev.end || prevStart + 4.0)
    const effDur = Math.max(Number(totalDur || 0), prevEnd)
    const tailGap = effDur - prevEnd
    if (tailGap >= 1.0) {
      moved.start = round2(prevEnd)
      moved.end = round2(Math.min(effDur, prevEnd + Math.max(tailGap, wantDur)))
    } else {
      const take = round2(clamp(wantDur, 1.0, Math.max(1.0, (prevEnd - prevStart) * 0.42)))
      const splitAt = round2(Math.max(prevStart + 0.8, prevEnd - take))
      prev.end = splitAt
      moved.start = splitAt
      moved.end = round2(Math.max(splitAt + 0.8, effDur))
    }
    return [...rest, moved]
  }

  // Dropping strictly between `prev` and `next`
  const prev = rest[targetIdx - 1]
  const next = rest[targetIdx]
  const prevStart = Number(prev.start || 0)
  const prevEnd = Number(prev.end || prevStart + 3.0)
  const nextStart = Number(next.start || prevEnd)
  const nextEnd = Number(next.end || nextStart + 3.0)
  const gap = nextStart - prevEnd

  if (gap >= 1.0) {
    // Clean existing gap: snap directly between prev.end and next.start without touching either neighbor!
    moved.start = round2(prevEnd)
    moved.end = round2(nextStart)
  } else {
    // Touching/overlapping neighbors: carve a clean slot between them while keeping both >= minKeep
    const mid = round2((prevEnd + nextStart) / 2)
    const prevDur = Math.max(0.4, mid - prevStart)
    const nextDur = Math.max(0.4, nextEnd - mid)
    const minKeep = 1.2
    const availPrev = Math.max(0, prevDur - minKeep)
    const availNext = Math.max(0, nextDur - minKeep)
    const slotDur = clamp(wantDur, 1.2, Math.max(1.2, (prevDur + nextDur) * 0.42))

    if (availPrev + availNext >= 1.0) {
      let takePrev = Math.min(availPrev, slotDur * 0.5)
      let takeNext = Math.min(availNext, slotDur - takePrev)
      if (takePrev + takeNext < slotDur && availPrev > takePrev) {
        takePrev = Math.min(availPrev, slotDur - takeNext)
      }
      const newStart = round2(mid - takePrev)
      const newEnd = round2(mid + takeNext)
      prev.end = newStart
      next.start = newEnd
      moved.start = newStart
      moved.end = newEnd
    } else {
      // Very tight pair: split [prevStart .. maxEnd] cleanly into 3 contiguous segments
      // without ever pushing next.end past the following beat's start.
      const afterNext = targetIdx + 1 < rest.length ? rest[targetIdx + 1] : null
      const afterNextStart = afterNext != null ? Number(afterNext.start) : null
      const maxEnd = Number.isFinite(afterNextStart) ? Math.min(nextEnd, afterNextStart) : nextEnd
      const span = Math.max(0.3, maxEnd - prevStart)
      const s1 = round2(prevStart + span / 3)
      const s2 = round2(prevStart + (2 * span) / 3)
      prev.end = s1
      moved.start = s1
      moved.end = s2
      next.start = s2
      next.end = round2(Math.max(s2, maxEnd))
    }
  }

  return [...rest.slice(0, targetIdx), moved, ...rest.slice(targetIdx)]
}

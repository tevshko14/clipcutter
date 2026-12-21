export async function api(method, url, body) {
  const opts = { method, headers: {} }
  if (body !== undefined) {
    opts.headers['Content-Type'] = 'application/json'
    opts.body = JSON.stringify(body)
  }
  let resp
  let text
  try {
    resp = await fetch(url, opts)
    text = await resp.text()
  } catch (err) {
    // Callers check `.error`; a rejection here would leave their spinners running forever.
    return { error: err?.message || 'Could not reach ClipCutter' }
  }
  try {
    const data = JSON.parse(text)
    if (!resp.ok && !data.error) data.error = `HTTP ${resp.status}`
    return data
  } catch {
    return { error: text || `HTTP ${resp.status}` }
  }
}

export async function apiUpload(url, formData) {
  let resp
  let text
  try {
    resp = await fetch(url, { method: 'POST', body: formData })
    text = await resp.text()
  } catch (err) {
    return { error: err?.message || 'Could not reach ClipCutter' }
  }
  try {
    const data = JSON.parse(text)
    if (!resp.ok && !data.error) data.error = `HTTP ${resp.status}`
    return data
  } catch {
    return { error: text || `HTTP ${resp.status}` }
  }
}

export async function pollBgTask(startResp, onTick = null, intervalMs = 1200) {
  if (!startResp || startResp.error) return startResp || { error: 'Request failed' }
  if (!startResp.async || !startResp.task_id) return startResp
  const tid = startResp.task_id
  let consecutiveErrs = 0
  while (true) {
    await new Promise((r) => setTimeout(r, intervalMs))
    const st = await api('GET', `/api/bg-tasks/${tid}`)
    if (st.error && st.status !== 'running') {
      // Distinguish permanent server/404 errors from brief transient hiccups
      if (st.status === 'error' || /not found|HTTP 404/i.test(String(st.error))) {
        return { error: st.error }
      }
      consecutiveErrs += 1
      if (consecutiveErrs >= 10) return { error: st.error }
      continue
    }
    consecutiveErrs = 0
    if (onTick) onTick(st)
    if (st.status === 'done') return st.result || { ok: true }
    if (st.status === 'error') return { error: st.error || st.message || 'Task failed' }
  }
}

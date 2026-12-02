export async function api(method, url, body) {
  const opts = { method, headers: {} }
  if (body !== undefined) {
    opts.headers['Content-Type'] = 'application/json'
    opts.body = JSON.stringify(body)
  }
  const resp = await fetch(url, opts)
  const text = await resp.text()
  try {
    const data = JSON.parse(text)
    if (!resp.ok && !data.error) data.error = `HTTP ${resp.status}`
    return data
  } catch {
    return { error: text || `HTTP ${resp.status}` }
  }
}

export async function apiUpload(url, formData) {
  const resp = await fetch(url, { method: 'POST', body: formData })
  const text = await resp.text()
  try {
    return JSON.parse(text)
  } catch {
    return { error: text || `HTTP ${resp.status}` }
  }
}

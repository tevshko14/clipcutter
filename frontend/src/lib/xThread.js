// The server nests a video's thread under item.x_thread; every screen that shows one reads it through here.
export function readThread(item) {
  const x = item?.x_thread || {}
  const posts = (x.strategy?.posts || [])
    .map((p) => ({ text: (p.text || p.body || '').trim(), slides: Array.isArray(p.attachments) ? p.attachments : [] }))
    .filter((p) => p.text)
  return {
    status: x.status || 'idle',
    busy: x.status === 'generating',
    ready: x.status === 'ready' && posts.length > 0,
    error: x.status === 'error' ? x.error_text || 'The thread could not be written.' : '',
    posts,
    scheduledFor: x.scheduled_for || '',
    reply: (x.strategy?.reply_plug || '').trim(),
  }
}

export const threadText = (posts) =>
  posts.length === 1 ? posts[0].text : posts.map((p, i) => `${i + 1}/ ${p.text}`).join('\n\n')

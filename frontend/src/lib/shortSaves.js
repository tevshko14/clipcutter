// One ordered writer per Short. A save failure retains the fields for the next flush.
export function createShortSaves(write, onError) {
  const jobs = new Map()
  function flush(id) {
    const job = jobs.get(id)
    if (!job) return Promise.resolve(true)
    clearTimeout(job.timer)
    if (job.running) return job.running
    job.running = Promise.resolve().then(async () => {
      while (job.fields) {
        const batch = job.fields
        job.fields = null
        try {
          await write(id, batch)
        } catch (err) {
          job.fields = { ...batch, ...job.fields }
          onError(err)
          return false
        }
      }
      return true
    }).finally(() => {
      job.running = null
      if (!job.fields) jobs.delete(id)
    })
    return job.running
  }
  function save(id, fields, delay = 0) {
    const job = jobs.get(id) || {}
    jobs.set(id, job)
    job.fields = { ...job.fields, ...fields }
    clearTimeout(job.timer)
    if (!delay) return flush(id)
    job.timer = setTimeout(() => flush(id), delay)
    return Promise.resolve(null)
  }
  return { save, flush, flushAll: () => Promise.all([...jobs.keys()].map(flush)) }
}

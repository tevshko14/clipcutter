// The four steps of a video, and the one thing to do next. Plan holds three screens: overview (0), angles (1), script and slides (2).

export const VIDEO_STEPS = [
  { id: 'plan', label: 'Plan', step: 0, screens: [0, 1, 2] },
  { id: 'cut', label: 'Cut', step: 3, screens: [3] },
  { id: 'package', label: 'Package', step: 4, screens: [4] },
  { id: 'share', label: 'Share', step: 5, screens: [5] },
]

const ORDER = ['idea', 'scripting', 'ready_to_record', 'editing', 'packaging', 'scheduled', 'published']
const isAtLeast = (stage, other) => ORDER.indexOf(stage) >= ORDER.indexOf(other)

export function doneSteps(project) {
  const stage = project?.stage || 'idea'
  const items = project?.checklist || {}
  return {
    plan: isAtLeast(stage, 'ready_to_record') || Boolean(items.script?.done && items.visuals?.done),
    cut: isAtLeast(stage, 'packaging'),
    package: isAtLeast(stage, 'scheduled'),
    share: false,
  }
}

/** Which screen a video opens on. */
export function openingScreen(project) {
  const stage = project?.stage || 'idea'
  if (stage === 'published') return project.roughcut_job_id ? 5 : 0
  if (stage === 'packaging' || stage === 'scheduled') return 4
  if (stage === 'editing' || stage === 'ready_to_record') return 3
  return 0
}

/** { text, button, action, value } or null when there's nothing to do. `button` is missing while ClipCutter is working. */
export function nextStep(project) {
  if (!project || project.busy) return null
  const stage = project.stage || 'idea'
  const items = project.checklist || {}
  const cut = project.roughcut_job
  const hasCut = Boolean(project.roughcut_job_id)

  if (stage === 'published') {
    return hasCut ? { text: 'This video is live. Turn it into Shorts and an X thread.', button: 'Open Share', action: 'screen', value: 5 } : null
  }
  if (stage === 'archived') return null
  if (stage === 'scheduled') return { text: "Scheduled. Once it's live on YouTube, mark it published.", button: 'Mark published', action: 'stage', value: 'published' }

  if (stage === 'packaging') {
    if (!(project.packaging?.titles || []).length) return { text: 'The cut is done. Pick a title next.', button: 'Pick a title', action: 'package', value: 'title' }
    if (!(project.packaging?.desc_intro || '').trim()) return { text: 'The title is set. Write the description next.', button: 'Write description', action: 'package', value: 'description' }
    return { text: 'Title and description are ready. Upload to YouTube, then mark it scheduled.', button: 'Mark scheduled', action: 'stage', value: 'scheduled' }
  }

  if (hasCut) {
    if (cut?.status === 'error') return { text: 'The rough cut stopped. Open it to try again.', button: 'Open rough cut', action: 'roughcut' }
    if (cut && cut.status !== 'ready') {
      return { text: `Making the rough cut${cut.progress ? ` (${Math.round(cut.progress)}%)` : ''}. You can leave this page.` }
    }
    if (cut?.fcpxml_path) return { text: 'The cut is in DaVinci Resolve. Pick a title next.', button: 'Pick a title', action: 'package', value: 'title' }
    return { text: 'Your rough cut is ready to review.', button: 'Review rough cut', action: 'roughcut' }
  }

  if (stage === 'idea' || stage === 'scripting') {
    if (!items.script?.done) return { text: 'Add your script to get this video ready to record.', button: 'Upload script', action: 'attach', value: 'script' }
    if (!items.visuals?.done) return { text: 'The script is in. Add your slides next.', button: 'Add slides', action: 'attach', value: 'visuals' }
  }
  if (items.raw_video?.path_or_url) return { text: 'Your recording is in. Build the rough cut.', button: 'Build rough cut', action: 'build' }
  return {
    text: items.script?.done && items.visuals?.done ? 'Script and slides are ready. Add your recording.' : 'Ready to record. Add your recording when you have it.',
    button: 'Add recording',
    action: 'recording',
  }
}

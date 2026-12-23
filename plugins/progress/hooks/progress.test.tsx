import { expect, mock, test } from 'claude-code/testing'

import { parseJob, summary } from './job'

const JOB = {
  title: 'Batch 7',
  step: 'review',
  current: { done: 8, total: 20 },
  overall: { label: 'services', done: 148, total: 400 },
  meters: [{ label: 'credits', percent: 42 }],
  items: [
    { name: 'billing-api', state: 'done' },
    { name: 'search-api', state: 'running', note: 'second try' },
  ],
  links: [
    { label: 'PR 12', url: 'https://git.example.com/pull/12', state: 'done' },
    { label: 'bad', url: 'javascript:alert(1)' },
  ],
}
const BAND = {
  plugin: 'progress',
  component: 'AbovePrompt',
  props: { hasSurvey: false, isCollapsed: false, isWorking: false, maxRows: 10, bodyColumns: 120, scroll: { offset: 0, bodyRows: 10 }, view: {} },
} as const
const PANE = {
  plugin: 'progress',
  component: 'Pane',
  requestId: 'progress',
  props: { title: 'Progress', isFocused: false, bodyColumns: 60, placement: 'dock', scroll: { offset: 0, bodyRows: 30 }, view: {} },
} as const
const MINUTE = 60_000

test('the summary holds the useful figures', () => {
  const job = parseJob(JSON.stringify(JOB))
  expect(job === null ? '' : summary(job)).toBe('Batch 7 · review 8/20 · 148/400 services (37 %) · credits 42 %')
  expect(job?.links.length).toBe(1)
})

test('a text that is not a job is refused', () => {
  for (const bad of ['', '{"title": "Ba', '[]', '{}', '{"title": 3}']) {
    expect(parseJob(bad)).toBe(null)
  }
})

test('odd values are bounded', () => {
  const job = parseJob(JSON.stringify({ title: 'a\u001b[31m', current: { done: 9, total: 3 }, meters: [{ label: 'x', percent: 400 }], items: [{ name: 'n', state: '?' }] }))
  expect(job?.title).toBe('a [31m')
  expect(job?.current?.done).toBe(3)
  expect(job?.meters[0]?.percent).toBe(100)
  expect(job?.items[0]?.state).toBe('waiting')
})

test('the line and the pane follow the file', async ($, on) => {
  let text: string | null = JSON.stringify(JOB)
  const clock = mock.clock(on, { now: 100 * MINUTE })
  on('command.register', () => ({ value: { command: 'progress' } }))
  on('session.start', (_, e) => ({ cwd: e.cwd }))
  on('fs.stat', () => {
    if (text === null) throw new Error('missing')
    return { value: { kind: 'file', size: 1, mtimeMs: 100 * MINUTE, isLink: false } }
  })
  on('fs.read', () => ({ value: text ?? '' }))

  await $.session.start({ cwd: '/work', surface: 'terminal', isInteractive: true })

  for (const surface of ['terminal', 'desktop'] as const) {
    const band = await $.ui.mount({ ...BAND, surface })
    expect(await band.find({ type: 'Text', text: /Batch 7 · review 8\/20/ })).toBeDefined()
    await band.unmount()
    const pane = await $.ui.mount({ ...PANE, surface })
    expect(await pane.find({ type: 'Text', text: /search-api · second try/ })).toBeDefined()
    await pane.unmount()
  }

  // half written: the drawing stays
  text = '{"title": "Ba'
  await clock.advance(3000)
  const band = await $.ui.mount({ ...BAND, surface: 'terminal' })
  expect(await band.find({ type: 'Text', text: /Batch 7/ })).toBeDefined()

  // silent for long, then gone
  text = JSON.stringify(JOB)
  await clock.advance(16 * MINUTE)
  expect(await band.find({ type: 'Text', text: /no news for 16 min/ })).toBeDefined()
  text = null
  await clock.advance(3000)
  expect(await band.find({ type: 'Text', text: /Batch 7/ })).toBeUndefined()
  await band.unmount()
})

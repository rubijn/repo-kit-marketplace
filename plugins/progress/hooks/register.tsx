import { atom, read, update } from 'claude-code'
import type { EngineInterface, Register } from 'claude-code'

import type { ItemState, View } from '../types'
import { parseJob, summary } from './job'

const PANE = 'progress'
const POLL_MS = 3000
// A running job silent for this long may have stopped; a finished one leaves the line after it.
const SILENT_MINUTES = 15

const MARKS: Record<ItemState, string> = {
  running: '▶',
  failed: '✗',
  waiting: '○',
  done: '✓',
  skipped: '–',
}
const ORDER = Object.keys(MARKS) as ItemState[]

const view = atom({ plugin: 'progress', key: 'view' } as const, null, { shape: 'view-1' })
const isHidden = atom({ plugin: 'progress', key: 'isHidden' } as const, false)

let path = ''
let shown = ''

/** Reads the file, and writes the state only when what is drawn changes. */
async function refresh($: EngineInterface): Promise<void> {
  let next: View | null = null

  try {
    const { mtimeMs } = await $.fs.stat(path)
    const job = parseJob(await $.fs.read(path))

    if (job) {
      next = { job, idleMinutes: Math.max(0, Math.floor(((await $.clock.now()) - mtimeMs) / 60_000)) }
    } else if (shown !== '') {
      return // caught half written: keep what is drawn, the next read has it whole
    }
  } catch {
    next = null // no file: no job to follow
  }

  const key = next === null ? 'none' : JSON.stringify(next)

  if (key !== shown) {
    shown = key
    await update($, view, () => next)
  }
}

export const register: Register = (on, options) => {
  const file = typeof options.file === 'string' && options.file !== '' ? options.file : 'tmp/progress.json'
  path = file

  on('session.start', async ($, e, next) => {
    path = file.startsWith('/') ? file : `${e.cwd}/${file}`
    await $.command.register({
      name: 'progress',
      description: 'Show the long job this project is running, in a pane',
    })
    await refresh($)
    $.clock.every(POLL_MS, () => void refresh($))

    return next(e)
  })

  on('command.run', { command: 'progress' }, async $ => {
    await refresh($)
    await update($, isHidden, () => false)
    await $.ui.open({ id: PANE, title: 'Progress' })

    return { text: (await read($, view)) ? 'Progress pane opened.' : `No job to follow: ${file} is missing.` }
  })

  on('ui.render', { component: 'AbovePrompt' }, async ($, e, next) => {
    const now = await read($, view)
    const isOver = now !== null && now.job.isFinished && now.idleMinutes >= SILENT_MINUTES

    if (now === null || isOver || e.props.hasSurvey || (await read($, isHidden))) {
      return next(e)
    }

    const { Box, Button, Text } = $.ui.resolve(e)
    const isSilent = !now.job.isFinished && now.idleMinutes >= SILENT_MINUTES

    return (
      <Box gap="sm">
        <Text dimColor wrap="truncate-end">
          {now.job.isFinished ? '✓' : '▶'} {summary(now.job)}
        </Text>
        {isSilent && <Text color="warning">no news for {now.idleMinutes} min</Text>}
        <Button
          key="details"
          label="Details"
          onPress={async () => void (await $.ui.open({ id: PANE, title: 'Progress' }))}
        />
        <Button key="hide" label="Hide" onPress={() => update($, isHidden, () => true)} />
      </Box>
    )
  })

  on('ui.render', { component: 'Pane', requestId: PANE }, async ($, e) => {
    const { Box, Link, Progress, Text } = $.ui.resolve(e)
    const now = await read($, view)

    if (now === null) {
      return <Text dimColor>No job to follow: {file} is missing.</Text>
    }

    const { job, idleMinutes } = now
    const items = [...job.items].sort((a, b) => ORDER.indexOf(a.state) - ORDER.indexOf(b.state))

    return (
      <Box flexDirection="column" gap="sm">
        <Box flexDirection="column">
          <Text bold>{job.title}</Text>
          <Text dimColor>
            {job.isFinished ? 'finished' : 'last news'} {idleMinutes} min ago
          </Text>
        </Box>
        {job.current && (
          <Progress
            label={job.step || 'Current step'}
            value={job.current.done}
            max={job.current.total}
            valueText={`${job.current.done}/${job.current.total}`}
          />
        )}
        {job.overall && (
          <Progress
            label={job.overall.label || 'Overall'}
            value={job.overall.done}
            max={job.overall.total}
            valueText={`${job.overall.done}/${job.overall.total}`}
          />
        )}
        {job.meters.length > 0 && (
          <Box flexDirection="column">
            {job.meters.map(one => (
              <Text color={one.percent >= 90 ? 'error' : one.percent >= 75 ? 'warning' : undefined}>
                {one.label}: {one.percent} %
              </Text>
            ))}
          </Box>
        )}
        {items.length > 0 && (
          <Box flexDirection="column">
            {items.map(one => (
              <Text
                dimColor={one.state === 'done' || one.state === 'skipped'}
                color={one.state === 'failed' ? 'error' : undefined}
              >
                {MARKS[one.state]} {one.name}
                {one.note && ` · ${one.note}`}
              </Text>
            ))}
          </Box>
        )}
        {job.links.length > 0 && (
          <Box flexDirection="column">
            {job.links.map(one => (
              <Box gap="sm">
                <Text>{MARKS[one.state]}</Text>
                <Link href={one.url} label={one.label} />
              </Box>
            ))}
          </Box>
        )}
      </Box>
    )
  })
}

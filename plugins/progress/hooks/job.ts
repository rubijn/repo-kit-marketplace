import type { Count, ItemState, Job } from '../types'

const STATES: readonly ItemState[] = ['waiting', 'running', 'done', 'failed', 'skipped']
const MAX_ITEMS = 200

type Fields = Record<string, unknown>

const isFields = (x: unknown): x is Fields =>
  typeof x === 'object' && x !== null && !Array.isArray(x)

/** One line of text without control characters, cut to `max`. */
const text = (x: unknown, max = 120): string =>
  typeof x === 'string'
    ? x.replace(/[\u0000-\u001f\u007f-\u009f]+/g, ' ').trim().slice(0, max)
    : ''

const amount = (x: unknown): number =>
  typeof x === 'number' && Number.isFinite(x) && x > 0 ? Math.floor(x) : 0

const state = (x: unknown): ItemState => STATES.find(one => one === x) ?? 'waiting'

const count = (x: unknown): Count | null =>
  isFields(x) && amount(x.total) > 0
    ? {
        label: text(x.label, 40),
        done: Math.min(amount(x.done), amount(x.total)),
        total: amount(x.total),
      }
    : null

const list = (x: unknown): Fields[] =>
  Array.isArray(x) ? x.filter(isFields).slice(0, MAX_ITEMS) : []

/** The job a progress file describes, or null when the text is not one. */
export const parseJob = (source: string): Job | null => {
  let raw: unknown

  try {
    raw = JSON.parse(source)
  } catch {
    return null
  }

  if (!isFields(raw) || text(raw.title) === '') {
    return null
  }

  return {
    title: text(raw.title, 60),
    step: text(raw.step, 60),
    current: count(raw.current),
    overall: count(raw.overall),
    meters: list(raw.meters)
      .slice(0, 6)
      .map(one => ({ label: text(one.label, 30), percent: Math.min(100, amount(one.percent)) })),
    items: list(raw.items).map(one => ({
      name: text(one.name),
      state: state(one.state),
      note: text(one.note),
    })),
    links: list(raw.links)
      .filter(one => /^https:\/\/\S+$/.test(text(one.url, 500)))
      .slice(0, 20)
      .map(one => ({
        label: text(one.label, 60) || text(one.url, 500),
        url: text(one.url, 500),
        state: state(one.state),
      })),
    isFinished: raw.finished === true,
  }
}

export const percent = ({ done, total }: Count): number => Math.floor((100 * done) / total)

const counted = (one: Count): string =>
  [`${one.done}/${one.total}`, one.label].filter(Boolean).join(' ')

/** The job on one line, the most useful part first. */
export const summary = (job: Job): string =>
  [
    job.title,
    [job.step, job.current ? `${job.current.done}/${job.current.total}` : ''].filter(Boolean).join(' '),
    job.overall ? `${counted(job.overall)} (${percent(job.overall)} %)` : '',
    ...job.meters.map(one => `${one.label} ${one.percent} %`),
  ]
    .filter(Boolean)
    .join(' · ')

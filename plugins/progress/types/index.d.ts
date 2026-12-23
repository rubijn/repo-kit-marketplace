export type ItemState = 'waiting' | 'running' | 'done' | 'failed' | 'skipped'

export type Count = { label: string; done: number; total: number }

export type Job = {
  title: string
  step: string
  current: Count | null
  overall: Count | null
  meters: { label: string; percent: number }[]
  items: { name: string; state: ItemState; note: string }[]
  links: { label: string; url: string; state: ItemState }[]
  isFinished: boolean
}

/** What the drawings read: the job, and how long ago its file changed. */
export type View = { job: Job; idleMinutes: number }

declare module 'claude-code' {
  interface PluginState {
    progress: { view: Shaped<View | null>; isHidden: boolean }
  }
}

import type { CardItem, CardKind, LatencyPayload, NanoEvent, TaskPayload, ToolStatus } from "./events"

export type ConfirmState = "PENDING" | "EXECUTING" | "DONE" | "FAILED" | "CANCELLED"

export interface ConfirmAction {
  id: string
  tool: string
  summary: string
  details: Record<string, unknown>
  expires_in_s: number
}

export interface ConfirmRecord {
  id: string
  action?: ConfirmAction
  state: ConfirmState
  seenAt: number
  expiresAt?: number
}

export interface TaskRecord extends TaskPayload {
  seenAt: number
  /** Stopped only because Nano went away: hearing from it again brings the task back. */
  lost?: boolean
}

export type EventEntry =
  | { kind: "tool"; key: string; name: string; status: ToolStatus; seenAt: number }
  | { kind: "card"; key: string; card: CardKind; items: CardItem[]; seenAt: number }
  | { kind: "confirm"; key: string; actionId: string; seenAt: number }
  | { kind: "task"; key: string; taskId: string; seenAt: number }
  | { kind: "latency"; key: string; latency: LatencyPayload; seenAt: number }

export interface EventsState {
  entries: EventEntry[]
  confirms: Record<string, ConfirmRecord>
  tasks: Record<string, TaskRecord>
  cutoff: number
}

export const initialEvents: EventsState = { entries: [], confirms: {}, tasks: {}, cutoff: 0 }

const RANK: Record<ConfirmState, number> = { PENDING: 0, EXECUTING: 1, DONE: 2, FAILED: 2, CANCELLED: 2 }

const unfinished = (t: TaskRecord) => t.state === "running" || t.state === "waiting"

const nextKey = (s: EventsState) => "e" + s.entries.length

export function reduceEvent(state: EventsState, ev: NanoEvent, at: number): EventsState {
  switch (ev.type) {
    case "tool_call": {
      if (ev.status !== "running") {
        for (let i = state.entries.length - 1; i >= 0; i--) {
          const e = state.entries[i]
          if (e.kind === "tool" && e.name === ev.name && e.status === "running") {
            const entries = state.entries.slice()
            entries[i] = { ...e, status: ev.status }
            return { ...state, entries }
          }
        }
      }
      const entry: EventEntry = { kind: "tool", key: nextKey(state), name: ev.name, status: ev.status, seenAt: at }
      return { ...state, entries: [...state.entries, entry] }
    }
    case "card": {
      const entry: EventEntry = { kind: "card", key: nextKey(state), card: ev.card, items: ev.items, seenAt: at }
      return { ...state, entries: [...state.entries, entry] }
    }
    case "latency": {
      const { asr_ms, llm_ttft_ms, tts_first_ms, total_ms } = ev
      const entry: EventEntry = {
        kind: "latency",
        key: nextKey(state),
        latency: { asr_ms, llm_ttft_ms, tts_first_ms, total_ms },
        seenAt: at,
      }
      return { ...state, entries: [...state.entries, entry] }
    }
    case "confirm": {
      const prev = state.confirms[ev.action.id]
      const record: ConfirmRecord = {
        id: ev.action.id,
        action: ev.action,
        state: prev?.state ?? "PENDING",
        seenAt: at,
        expiresAt: at + ev.action.expires_in_s * 1000,
      }
      const confirms = { ...state.confirms, [record.id]: record }
      if (prev?.action) return { ...state, confirms }
      const entry: EventEntry = { kind: "confirm", key: nextKey(state), actionId: record.id, seenAt: at }
      return { ...state, confirms, entries: [...state.entries, entry] }
    }
    case "confirm_update": {
      const prev = state.confirms[ev.id]
      if (!prev) {
        const record: ConfirmRecord = { id: ev.id, state: ev.state, seenAt: at }
        return { ...state, confirms: { ...state.confirms, [ev.id]: record } }
      }
      if (RANK[ev.state] <= RANK[prev.state]) return state
      return { ...state, confirms: { ...state.confirms, [ev.id]: { ...prev, state: ev.state } } }
    }
    case "pc_task": {
      const { id, app, goal, state: now, step, steps_done } = ev
      const prev = state.tasks[id]
      if (prev && !unfinished(prev) && !prev.lost) return state
      const record: TaskRecord = { id, app, goal, state: now, step, steps_done, seenAt: prev?.seenAt ?? at }
      const tasks = { ...state.tasks, [id]: record }
      if (prev) return { ...state, tasks }
      const entry: EventEntry = { kind: "task", key: nextKey(state), taskId: id, seenAt: at }
      return { ...state, tasks, entries: [...state.entries, entry] }
    }
    default:
      return state
  }
}

export function clearBefore(state: EventsState, at: number): EventsState {
  return { ...state, cutoff: at }
}

/** Nano is gone, and a task does not go on without it. */
export function loseTasks(state: EventsState): EventsState {
  const left = Object.values(state.tasks).filter(unfinished)
  if (left.length === 0) return state
  const stopped = left.map((t): [string, TaskRecord] => [t.id, { ...t, state: "stopped", lost: true }])
  return { ...state, tasks: { ...state.tasks, ...Object.fromEntries(stopped) } }
}

/** The newest unfinished task of this conversation. */
export function activeTaskId(state: EventsState): string | null {
  const live = Object.values(state.tasks).filter((t) => unfinished(t) && t.seenAt >= state.cutoff)
  return live.reduce<TaskRecord | null>((best, t) => (best && best.seenAt > t.seenAt ? best : t), null)?.id ?? null
}

export function activeConfirmId(state: EventsState, now: number): string | null {
  let best: ConfirmRecord | null = null
  for (const r of Object.values(state.confirms)) {
    if (r.state !== "PENDING" || !r.action || r.expiresAt === undefined || r.expiresAt <= now) continue
    if (!best || r.seenAt > best.seenAt) best = r
  }
  return best ? best.id : null
}

export interface TranscriptMessage {
  id: string
  role: "user" | "agent"
  text: string
  streaming: boolean
  seenAt: number
}

export type TimelineEntry = ({ kind: "message" } & TranscriptMessage) | EventEntry

export function buildTimeline(messages: TranscriptMessage[], state: EventsState): TimelineEntry[] {
  const all: TimelineEntry[] = [
    ...messages.map((m): TimelineEntry => ({ kind: "message", ...m })),
    ...state.entries,
  ].filter((e) => e.seenAt >= state.cutoff)
  // Array.prototype.sort is stable: ties keep input order (messages precede events).
  return all.sort((a, b) => a.seenAt - b.seenAt)
}

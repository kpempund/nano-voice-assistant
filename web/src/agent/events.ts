export type ToolStatus = "running" | "done" | "error"
export type CardKind = "events" | "emails"
export type ConfirmUpdateState = "EXECUTING" | "DONE" | "FAILED" | "CANCELLED"
export type TaskState = "running" | "waiting" | "done" | "failed" | "stopped"
export type HealthComponent = "asr" | "google" | "llm" | "tts" | "pc"

export interface ConfirmActionPayload {
  id: string
  tool: string
  summary: string
  details: Record<string, unknown>
  expires_in_s: number
}

export interface TaskPayload {
  id: string
  app: string
  goal: string
  state: TaskState
  step: string
  steps_done: number
}

export type CardItem = Record<string, unknown>

export interface LatencyPayload {
  asr_ms: number | null
  llm_ttft_ms: number | null
  tts_first_ms: number | null
  total_ms: number | null
}

export type NanoEvent =
  | { v: 1; type: "tool_call"; name: string; status: ToolStatus }
  | { v: 1; type: "card"; card: CardKind; items: CardItem[] }
  | { v: 1; type: "confirm"; action: ConfirmActionPayload }
  | { v: 1; type: "confirm_update"; id: string; state: ConfirmUpdateState }
  | ({ v: 1; type: "latency" } & LatencyPayload)
  | ({ v: 1; type: "pc_task" } & TaskPayload)
  | { v: 1; type: "health"; component: HealthComponent; ok: boolean; detail: string }
  | { v: 1; type: "error"; code: string; message: string }

type Obj = Record<string, unknown>

const isObj = (x: unknown): x is Obj => typeof x === "object" && x !== null && !Array.isArray(x)
const isStr = (x: unknown): x is string => typeof x === "string"
const isIntOrNull = (x: unknown): x is number | null => x === null || (typeof x === "number" && Number.isFinite(x))
const oneOf = <T extends string>(x: unknown, values: readonly T[]): x is T => isStr(x) && (values as readonly string[]).includes(x)

function build(o: Obj): NanoEvent | null {
  switch (o.type) {
    case "tool_call":
      if (isStr(o.name) && oneOf(o.status, ["running", "done", "error"] as const))
        return { v: 1, type: "tool_call", name: o.name, status: o.status }
      return null
    case "card":
      if (oneOf(o.card, ["events", "emails"] as const) && Array.isArray(o.items) && o.items.every(isObj))
        return { v: 1, type: "card", card: o.card, items: o.items as CardItem[] }
      return null
    case "confirm": {
      const a = o.action
      if (
        isObj(a) &&
        isStr(a.id) &&
        isStr(a.tool) &&
        isStr(a.summary) &&
        isObj(a.details) &&
        typeof a.expires_in_s === "number" &&
        Number.isFinite(a.expires_in_s)
      )
        return {
          v: 1,
          type: "confirm",
          action: { id: a.id, tool: a.tool, summary: a.summary, details: a.details, expires_in_s: a.expires_in_s },
        }
      return null
    }
    case "confirm_update":
      if (isStr(o.id) && oneOf(o.state, ["EXECUTING", "DONE", "FAILED", "CANCELLED"] as const))
        return { v: 1, type: "confirm_update", id: o.id, state: o.state }
      return null
    case "latency":
      if (isIntOrNull(o.asr_ms) && isIntOrNull(o.llm_ttft_ms) && isIntOrNull(o.tts_first_ms) && isIntOrNull(o.total_ms))
        return {
          v: 1,
          type: "latency",
          asr_ms: o.asr_ms,
          llm_ttft_ms: o.llm_ttft_ms,
          tts_first_ms: o.tts_first_ms,
          total_ms: o.total_ms,
        }
      return null
    case "pc_task":
      if (
        isStr(o.id) &&
        isStr(o.app) &&
        isStr(o.goal) &&
        oneOf(o.state, ["running", "waiting", "done", "failed", "stopped"] as const) &&
        isStr(o.step) &&
        typeof o.steps_done === "number" &&
        Number.isFinite(o.steps_done)
      )
        return {
          v: 1,
          type: "pc_task",
          id: o.id,
          app: o.app,
          goal: o.goal,
          state: o.state,
          step: o.step,
          steps_done: o.steps_done,
        }
      return null
    case "health":
      if (oneOf(o.component, ["asr", "google", "llm", "tts", "pc"] as const) && typeof o.ok === "boolean" && isStr(o.detail))
        return { v: 1, type: "health", component: o.component, ok: o.ok, detail: o.detail }
      return null
    case "error":
      if (isStr(o.code) && isStr(o.message)) return { v: 1, type: "error", code: o.code, message: o.message }
      return null
    default:
      return null
  }
}

/** Parse one `nano.events` stream. Returns null (and warns once) for anything invalid. */
export function parseNanoEvent(text: string): NanoEvent | null {
  let raw: unknown
  try {
    raw = JSON.parse(text)
  } catch {
    console.warn("nano.events: not JSON")
    return null
  }
  if (!isObj(raw) || raw.v !== 1) {
    console.warn("nano.events: unsupported version or shape")
    return null
  }
  const ev = build(raw)
  if (!ev) console.warn("nano.events: unknown type or invalid fields", raw.type)
  return ev
}

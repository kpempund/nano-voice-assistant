import { expect, test } from "vitest"
import type { NanoEvent, TaskState } from "./events"
import {
  activeConfirmId,
  activeTaskId,
  buildTimeline,
  clearBefore,
  initialEvents,
  loseTasks,
  reduceEvent,
  type TranscriptMessage,
} from "./timeline"

const action = (id: string, expires_in_s = 60) => ({ id, tool: "send_gmail_message", summary: "s", details: {}, expires_in_s })
const confirm = (id: string, expires_in_s = 60): NanoEvent => ({ v: 1, type: "confirm", action: action(id, expires_in_s) })
const update = (id: string, state: "EXECUTING" | "DONE" | "FAILED" | "CANCELLED"): NanoEvent => ({ v: 1, type: "confirm_update", id, state })
const tool = (name: string, status: "running" | "done" | "error"): NanoEvent => ({ v: 1, type: "tool_call", name, status })

test("test_update_before_confirm_keeps_terminal_state", () => {
  let s = reduceEvent(initialEvents, update("a1", "DONE"), 1)
  expect(s.confirms.a1.action).toBeUndefined()
  s = reduceEvent(s, confirm("a1"), 2)
  expect(s.confirms.a1.state).toBe("DONE")
  expect(s.confirms.a1.action?.id).toBe("a1")
  expect(s.confirms.a1.expiresAt).toBe(2 + 60_000)
  expect(s.entries.filter((e) => e.kind === "confirm")).toHaveLength(1)
})

test("state never goes backwards", () => {
  let s = reduceEvent(initialEvents, confirm("a1"), 0)
  s = reduceEvent(s, update("a1", "DONE"), 1)
  s = reduceEvent(s, update("a1", "EXECUTING"), 2)
  expect(s.confirms.a1.state).toBe("DONE")
  s = reduceEvent(s, update("a1", "FAILED"), 3)
  expect(s.confirms.a1.state).toBe("DONE")
})

test("executing advances pending, terminal is final", () => {
  let s = reduceEvent(initialEvents, confirm("a1"), 0)
  s = reduceEvent(s, update("a1", "EXECUTING"), 1)
  expect(s.confirms.a1.state).toBe("EXECUTING")
  s = reduceEvent(s, update("a1", "CANCELLED"), 2)
  expect(s.confirms.a1.state).toBe("CANCELLED")
})

test("test_only_latest_pending_is_active", () => {
  let s = reduceEvent(initialEvents, confirm("a1"), 0)
  s = reduceEvent(s, confirm("a2"), 1)
  expect(activeConfirmId(s, 2)).toBe("a2")
  s = reduceEvent(s, update("a2", "CANCELLED"), 3)
  expect(activeConfirmId(s, 4)).toBe("a1")
  s = reduceEvent(s, update("a1", "EXECUTING"), 5)
  expect(activeConfirmId(s, 6)).toBeNull()
})

test("expired confirm is not active", () => {
  const s = reduceEvent(initialEvents, confirm("a1", 60), 100)
  expect(activeConfirmId(s, 100 + 59_999)).toBe("a1")
  expect(activeConfirmId(s, 100 + 60_000)).toBeNull()
})

test("record created by early update is never active", () => {
  const s = reduceEvent(initialEvents, update("a1", "EXECUTING"), 1)
  expect(activeConfirmId(s, 2)).toBeNull()
})

test("tool done updates newest running chip with same name", () => {
  let s = reduceEvent(initialEvents, tool("get_events", "running"), 1)
  s = reduceEvent(s, tool("search_gmail_messages", "running"), 2)
  s = reduceEvent(s, tool("get_events", "done"), 3)
  const tools = s.entries.filter((e) => e.kind === "tool")
  expect(tools).toHaveLength(2)
  expect(tools[0]).toMatchObject({ name: "get_events", status: "done" })
  expect(tools[1]).toMatchObject({ name: "search_gmail_messages", status: "running" })
})

test("repeated name updates the newest running one", () => {
  let s = reduceEvent(initialEvents, tool("x", "running"), 1)
  s = reduceEvent(s, tool("x", "running"), 2)
  s = reduceEvent(s, tool("x", "error"), 3)
  const tools = s.entries.filter((e) => e.kind === "tool")
  expect(tools.map((t) => t.kind === "tool" && t.status)).toEqual(["running", "error"])
})

test("tool done with no running entry appends", () => {
  const s = reduceEvent(initialEvents, tool("x", "done"), 1)
  expect(s.entries).toHaveLength(1)
  expect(s.entries[0]).toMatchObject({ kind: "tool", status: "done" })
})

test("card and latency append; health and error leave state unchanged", () => {
  let s = reduceEvent(initialEvents, { v: 1, type: "card", card: "emails", items: [] }, 1)
  s = reduceEvent(s, { v: 1, type: "latency", asr_ms: 1, llm_ttft_ms: null, tts_first_ms: null, total_ms: 4 }, 2)
  expect(s.entries.map((e) => e.kind)).toEqual(["card", "latency"])
  expect(new Set(s.entries.map((e) => e.key)).size).toBe(2)
  expect(reduceEvent(s, { v: 1, type: "health", component: "asr", ok: true, detail: "" }, 3)).toBe(s)
  expect(reduceEvent(s, { v: 1, type: "error", code: "c", message: "m" }, 3)).toBe(s)
})

test("reducer does not mutate its input", () => {
  const before = reduceEvent(initialEvents, tool("x", "running"), 1)
  const snapshot = JSON.stringify(before)
  reduceEvent(before, tool("x", "done"), 2)
  expect(JSON.stringify(before)).toBe(snapshot)
  expect(initialEvents.entries).toHaveLength(0)
})

const msg = (id: string, seenAt: number, role: "user" | "agent" = "user"): TranscriptMessage => ({ id, role, text: id, streaming: false, seenAt })

test("buildTimeline merges by seenAt and drops entries before cutoff", () => {
  let s = reduceEvent(initialEvents, tool("a", "running"), 5)
  s = reduceEvent(s, tool("b", "running"), 15)
  s = clearBefore(s, 10)
  expect(s.cutoff).toBe(10)
  const t = buildTimeline([msg("m1", 1), msg("m2", 12), msg("m3", 20)], s)
  expect(t.map((e) => e.seenAt)).toEqual([12, 15, 20])
  expect(t[0].kind).toBe("message")
  expect(t[1].kind).toBe("tool")
})

test("buildTimeline tie: messages first, then events, input order", () => {
  let s = reduceEvent(initialEvents, tool("a", "running"), 5)
  s = reduceEvent(s, tool("b", "running"), 5)
  const t = buildTimeline([msg("m1", 5), msg("m2", 5)], s)
  expect(t.map((e) => (e.kind === "message" ? e.id : e.kind === "tool" ? e.name : ""))).toEqual(["m1", "m2", "a", "b"])
})

test("clearBefore keeps confirm records", () => {
  let s = reduceEvent(initialEvents, confirm("a1"), 1)
  s = clearBefore(s, 100)
  expect(s.confirms.a1).toBeDefined()
})

const task = (state: TaskState, steps_done = 0, id = "t1"): NanoEvent => ({
  v: 1, type: "pc_task", id, app: "Spotify", goal: "เล่นเพลง", state, step: "กด Search", steps_done,
})

test("one entry per task, updated in place", () => {
  let s = reduceEvent(initialEvents, task("running"), 10)
  s = reduceEvent(s, tool("a", "running"), 20)
  s = reduceEvent(s, task("waiting", 3), 30)
  expect(s.entries.map((e) => e.kind)).toEqual(["task", "tool"])
  expect(s.entries[0].seenAt).toBe(10)
  expect(s.tasks.t1).toMatchObject({ state: "waiting", steps_done: 3 })
  expect(activeTaskId(s)).toBe("t1")
})

test("a finished task does not go back to running", () => {
  for (const end of ["done", "failed", "stopped"] as const) {
    let s = reduceEvent(initialEvents, task(end, 4), 1)
    s = reduceEvent(s, task("running", 5), 2)
    expect(s.tasks.t1).toMatchObject({ state: end, steps_done: 4 })
    expect(activeTaskId(s)).toBeNull()
  }
})

test("a task that replaced another is the active one", () => {
  let s = reduceEvent(initialEvents, task("running"), 1)
  s = reduceEvent(s, task("running", 0, "t2"), 2)
  expect(activeTaskId(s)).toBe("t2")
})

test("losing Nano stops an unfinished task until it is heard from again", () => {
  let s = reduceEvent(initialEvents, task("running", 2), 1)
  expect(loseTasks(initialEvents)).toBe(initialEvents)
  s = loseTasks(s)
  expect(s.tasks.t1.state).toBe("stopped")
  expect(activeTaskId(s)).toBeNull()
  s = reduceEvent(s, task("running", 3), 2)
  expect(s.tasks.t1.state).toBe("running")
  s = loseTasks(reduceEvent(s, task("done", 3), 3))
  expect(s.tasks.t1.state).toBe("done")
})

test("New session hides it", () => {
  let s = clearBefore(reduceEvent(initialEvents, task("running"), 10), 20)
  expect(activeTaskId(s)).toBeNull()
  s = reduceEvent(s, task("stopped"), 30)
  expect(buildTimeline([], s)).toEqual([])
})

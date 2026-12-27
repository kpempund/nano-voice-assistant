import { afterEach, beforeEach, expect, test, vi } from "vitest"
import { parseNanoEvent } from "./events"

let warn: ReturnType<typeof vi.spyOn>
beforeEach(() => {
  warn = vi.spyOn(console, "warn").mockImplementation(() => {})
})
afterEach(() => {
  warn.mockRestore()
})

const confirm = {
  v: 1,
  type: "confirm",
  action: { id: "a1", tool: "send_gmail_message", summary: "ส่งอีเมล", details: { to: "pat@example.com" }, expires_in_s: 60 },
}

test("parses a confirm event", () => {
  const ev = parseNanoEvent(JSON.stringify(confirm))
  expect(ev?.type).toBe("confirm")
  expect(warn).not.toHaveBeenCalled()
})

test("parses every event type", () => {
  const good = [
    { v: 1, type: "tool_call", name: "get_events", status: "running" },
    { v: 1, type: "card", card: "events", items: [{ title: "Standup", start: "09:00", end: "09:30", id: "e1" }] },
    { v: 1, type: "card", card: "emails", items: [{ id: "m1", subject: "Hi", sender: "a@example.com", date: "today" }] },
    { v: 1, type: "confirm_update", id: "a1", state: "DONE" },
    { v: 1, type: "latency", asr_ms: 1, llm_ttft_ms: null, tts_first_ms: 3, total_ms: null },
    { v: 1, type: "health", component: "asr", ok: true, detail: "" },
    { v: 1, type: "error", code: "x", message: "boom" },
  ]
  for (const g of good) expect(parseNanoEvent(JSON.stringify(g))?.type).toBe(g.type)
  expect(warn).not.toHaveBeenCalled()
})

test("ignores unknown extra fields", () => {
  const ev = parseNanoEvent(JSON.stringify({ v: 1, type: "error", code: "x", message: "m", extra: 1 }))
  expect(ev).toEqual({ v: 1, type: "error", code: "x", message: "m" })
})

test("rejects wrong version, unknown type, bad json, bad field types", () => {
  const bad = [
    "not json",
    "null",
    "[]",
    JSON.stringify({ ...confirm, v: 2 }),
    JSON.stringify({ v: 1, type: "nope" }),
    JSON.stringify({ v: 1, type: "tool_call", name: "x", status: "weird" }),
    JSON.stringify({ v: 1, type: "tool_call", name: 5, status: "done" }),
    JSON.stringify({ v: 1, type: "card", card: "events", items: "nope" }),
    JSON.stringify({ v: 1, type: "card", card: "events", items: [1] }),
    JSON.stringify({ v: 1, type: "card", card: "other", items: [] }),
    JSON.stringify({ v: 1, type: "confirm", action: { ...confirm.action, expires_in_s: "60" } }),
    JSON.stringify({ v: 1, type: "confirm", action: { ...confirm.action, details: null } }),
    JSON.stringify({ v: 1, type: "confirm_update", id: "a1", state: "BOGUS" }),
    JSON.stringify({ v: 1, type: "latency", asr_ms: "1", llm_ttft_ms: null, tts_first_ms: null, total_ms: null }),
    JSON.stringify({ v: 1, type: "health", component: "asr", ok: "yes", detail: "" }),
    JSON.stringify({ v: 1, type: "error", code: "x" }),
  ]
  for (const text of bad) {
    warn.mockClear()
    expect(parseNanoEvent(text), text).toBeNull()
    expect(warn, text).toHaveBeenCalledTimes(1)
  }
})

test("a pc health event is accepted", () => {
  const ev = { v: 1, type: "health", component: "pc", ok: true, detail: "" }
  expect(parseNanoEvent(JSON.stringify(ev))).toEqual(ev)
})

const pcTask = { v: 1, type: "pc_task", id: "t1", app: "Spotify", goal: "เล่นเพลง", state: "running", step: "กด Search", steps_done: 2 }

test("parses a pc_task event", () => {
  expect(parseNanoEvent(JSON.stringify(pcTask))).toEqual(pcTask)
})

test("rejects an unknown task state", () => {
  expect(parseNanoEvent(JSON.stringify({ ...pcTask, state: "paused" }))).toBeNull()
  expect(parseNanoEvent(JSON.stringify({ ...pcTask, steps_done: "2" }))).toBeNull()
})

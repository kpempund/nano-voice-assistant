import { expect, test } from "vitest"
import type { ConfirmRecord, TaskRecord } from "@/agent/timeline"
import { popupView, type PopupInput } from "./popupView"

const base: PopupInput = {
  mainFocused: false,
  held: false,
  mood: "idle",
  label: "Ready",
  reply: null,
  confirm: null,
  task: null,
  notice: null,
}
const task: TaskRecord = { id: "t", app: "Spotify", goal: "play", state: "running", step: "Searching", steps_done: 1, seenAt: 1 }
const confirm: ConfirmRecord = { id: "c", state: "PENDING", seenAt: 1 }
const notice = { tone: "error" as const, text: "Nano didn't respond" }

test("nothing to say is nothing to show", () => {
  expect(popupView(base)).toEqual({ kind: "hidden" })
})

test("the key shows the mic, unless the main window has focus", () => {
  expect(popupView({ ...base, held: true })).toEqual({ kind: "listen" })
  expect(popupView({ ...base, held: true, mainFocused: true })).toEqual({ kind: "hidden" })
})

test("waiting, speaking and tasks", () => {
  expect(popupView({ ...base, mood: "think", label: "Checking your calendar…" })).toEqual({ kind: "think", label: "Checking your calendar…" })
  // the voice starts before its text
  expect(popupView({ ...base, mood: "speak", label: "Speaking" })).toEqual({ kind: "think", label: "Speaking" })
  expect(popupView({ ...base, reply: "ได้ครับ", task })).toEqual({ kind: "speak", text: "ได้ครับ" })
  expect(popupView({ ...base, mood: "think", label: "Thinking", task })).toEqual({ kind: "task", task })
})

test("an approval and a notice come first", () => {
  expect(popupView({ ...base, held: true, confirm })).toEqual({ kind: "confirm", record: confirm, listening: true })
  expect(popupView({ ...base, held: true, notice })).toEqual({ kind: "notice", ...notice })
})

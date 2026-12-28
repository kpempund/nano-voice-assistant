import { afterEach, beforeEach, expect, test, vi } from "vitest"
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react"

const bus = vi.hoisted(() => {
  const listeners = new Map<string, Set<(payload: unknown) => void>>()
  return {
    listeners,
    emit: (event: string, payload: unknown) => listeners.get(event)?.forEach((fn) => fn(payload)),
    listen: vi.fn((event: string, fn: (payload: unknown) => void, ready?: () => void) => {
      const set = listeners.get(event) ?? new Set()
      listeners.set(event, set.add(fn))
      ready?.()
      return () => void set.delete(fn)
    }),
  }
})
const call = vi.hoisted(() => vi.fn())
const emitTo = vi.hoisted(() => vi.fn())

vi.mock("@/desktop/tauri", () => ({ call, emitTo, listen: bus.listen }))
vi.mock("@/components/Orb", () => ({ Orb: () => null }))

import { Popup } from "./Popup"
import type { ConfirmRecord, TaskRecord } from "@/agent/timeline"

const body = "ขอเลื่อนประชุม ".repeat(200)
const record: ConfirmRecord = {
  id: "c1",
  state: "PENDING",
  seenAt: 1,
  expiresAt: Date.now() + 60_000,
  action: { id: "c1", tool: "send_gmail_message", summary: "Send", details: { to: "a@b.c", subject: "s", body }, expires_in_s: 60 },
}
const task: TaskRecord = { id: "t1", app: "Spotify", goal: "play", state: "running", step: "Searching", steps_done: 1, seenAt: 1 }

const view = (payload: unknown) => act(() => bus.emit("popup-view", payload))
const layouts = () => call.mock.calls.filter(([cmd]) => cmd === "popup_layout").map(([, args]) => args.interactive)

beforeEach(() => {
  call.mockResolvedValue(undefined)
})
afterEach(() => {
  cleanup()
  bus.listeners.clear()
  vi.clearAllMocks()
  vi.useRealTimers()
})

test("it asks for the current view once it can hear it", () => {
  render(<Popup />)
  expect(emitTo).toHaveBeenCalledWith("main", "popup-ready", null)
})

test("the whole email is readable, and Approve names the action", async () => {
  render(<Popup />)
  view({ kind: "confirm", record, listening: false })
  const message = screen.getByText((_, el) => el?.tagName === "PRE" && el.textContent === body)
  expect(message.closest(".scr")).not.toBeNull()
  await act(async () => fireEvent.click(screen.getByRole("button", { name: "Approve" })))
  expect(emitTo).toHaveBeenCalledWith("main", "popup-action", { type: "approve", id: "c1" })
  await act(async () => bus.emit("popup-answer", { id: "c1" }))
  await act(async () => fireEvent.click(screen.getByRole("button", { name: "Cancel" })))
  expect(emitTo).toHaveBeenCalledWith("main", "popup-action", { type: "cancel", id: "c1" })
})

test("a task can be stopped", () => {
  render(<Popup />)
  view({ kind: "task", task })
  expect(screen.getByText("Searching")).toBeInTheDocument()
  fireEvent.click(screen.getByRole("button", { name: "Stop" }))
  expect(emitTo).toHaveBeenCalledWith("main", "popup-action", { type: "stop", id: "t1" })
})

test("only a view with buttons takes the mouse", () => {
  render(<Popup />)
  view({ kind: "listen" })
  expect(screen.getByText("Listening")).toBeInTheDocument()
  expect(screen.queryByRole("button")).toBeNull()
  view({ kind: "confirm", record, listening: false })
  view({ kind: "speak", text: "ได้ครับ" })
  view({ kind: "task", task })
  expect(layouts()).toEqual([false, true, false, true])
})

test("it fades out before the window hides, and a new view keeps it", () => {
  vi.useFakeTimers()
  render(<Popup />)
  view({ kind: "listen" })
  view({ kind: "hidden" })
  act(() => void vi.advanceTimersByTime(100))
  view({ kind: "think", label: "Thinking" })
  act(() => void vi.advanceTimersByTime(500))
  expect(call).not.toHaveBeenCalledWith("popup_hide")
  view({ kind: "hidden" })
  expect(screen.getByText("Thinking")).toBeInTheDocument()
  act(() => void vi.advanceTimersByTime(200))
  expect(call).toHaveBeenCalledWith("popup_hide")
  expect(screen.queryByText("Thinking")).toBeNull()
})

test("after a choice both buttons wait for the answer", async () => {
  render(<Popup />)
  view({ kind: "confirm", record, listening: false })
  const buttons = () => ["Approve", "Cancel"].map((name) => screen.getByRole("button", { name }))
  await act(async () => fireEvent.click(buttons()[0]))
  for (const button of buttons()) expect(button).toBeDisabled()
  view({ kind: "confirm", record, listening: true })
  for (const button of buttons()) expect(button).toBeDisabled()
  await act(async () => bus.emit("popup-answer", { id: "c1" }))
  for (const button of buttons()) expect(button).toBeEnabled()
})

test("the summary scrolls with the details, so the buttons stay", () => {
  render(<Popup />)
  view({ kind: "confirm", record, listening: false })
  const scrolls = screen.getByText("Send").parentElement!
  expect(scrolls).toHaveClass("body")
  expect(scrolls.querySelector("dl")).not.toBeNull()
  expect(scrolls.querySelector("button")).toBeNull()
})

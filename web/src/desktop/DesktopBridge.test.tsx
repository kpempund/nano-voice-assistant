import { afterEach, beforeEach, expect, test, vi } from "vitest"
import { act, cleanup, render } from "@testing-library/react"

const bus = vi.hoisted(() => {
  const listeners = new Map<string, Set<(payload: unknown) => void>>()
  return {
    listeners,
    emit: (event: string, payload: unknown) => listeners.get(event)?.forEach((fn) => fn(payload)),
    listen: vi.fn((event: string, fn: (payload: unknown) => void) => {
      const set = listeners.get(event) ?? new Set()
      listeners.set(event, set.add(fn))
      return () => void set.delete(fn)
    }),
  }
})
const call = vi.hoisted(() => vi.fn())
const toast = vi.hoisted(() => ({ error: vi.fn() }))
let desktop = true
let nano: Record<string, unknown>
let settings: { data?: { ptt_key: string }; isError?: boolean }

vi.mock("@/desktop/tauri", () => ({ isDesktop: () => desktop, call, listen: bus.listen }))
vi.mock("@/session/NanoSessionProvider", () => ({ useNano: () => nano }))
vi.mock("@/api/queries", () => ({ useSettings: () => settings }))
vi.mock("sonner", () => ({ toast }))

import { DesktopBridge } from "./DesktopBridge"
import { initialEvents } from "@/agent/timeline"

const ptt = { state: "idle", press: vi.fn(), release: vi.fn(), cancel: vi.fn() }

beforeEach(() => {
  desktop = true
  ptt.state = "idle"
  nano = { status: "connected", agentIdentity: "agent", agentState: "idle", pttState: "idle", ptt, events: initialEvents }
  settings = { data: { ptt_key: "Alt+KeyN" } }
  call.mockResolvedValue(undefined)
})
afterEach(() => {
  cleanup()
  bus.listeners.clear()
  vi.clearAllMocks()
})

test("the system-wide key drives the controller", () => {
  render(<DesktopBridge />)
  act(() => bus.emit("ptt", "press"))
  expect(ptt.press).toHaveBeenCalledTimes(1)
  act(() => bus.emit("ptt", "release"))
  expect(ptt.release).toHaveBeenCalledTimes(1)
  act(() => bus.emit("ptt", "cancel"))
  expect(ptt.cancel).toHaveBeenCalledTimes(1)
})

test("a press before the session is ready is ignored, the end of a hold is not", () => {
  nano = { ...nano, status: "connecting", agentIdentity: undefined }
  render(<DesktopBridge />)
  act(() => bus.emit("ptt", "press"))
  expect(ptt.press).not.toHaveBeenCalled()
  act(() => bus.emit("ptt", "release"))
  act(() => bus.emit("ptt", "cancel"))
  expect(ptt.release).toHaveBeenCalledTimes(1)
  expect(ptt.cancel).toHaveBeenCalledTimes(1)
})

test("losing the session mid-hold cancels the turn", () => {
  const { rerender } = render(<DesktopBridge />)
  ptt.state = "holding"
  nano = { ...nano, status: "disconnected" }
  rerender(<DesktopBridge />)
  expect(ptt.cancel).toHaveBeenCalledTimes(1)
})

test("unmounting stops listening", () => {
  const { unmount } = render(<DesktopBridge />)
  unmount()
  act(() => bus.emit("ptt", "press"))
  expect(ptt.press).not.toHaveBeenCalled()
})

test("the saved key is registered, and again when it changes", () => {
  settings = {}
  const { rerender } = render(<DesktopBridge />)
  expect(call).not.toHaveBeenCalled()
  settings = { data: { ptt_key: "Alt+KeyN" } }
  rerender(<DesktopBridge />)
  rerender(<DesktopBridge />)
  settings = { data: { ptt_key: "F9" } }
  rerender(<DesktopBridge />)
  expect(call.mock.calls).toEqual([
    ["set_hotkey", { combo: "Alt+KeyN" }],
    ["set_hotkey", { combo: "F9" }],
  ])
})

test("without settings the default key is registered", () => {
  settings = { isError: true }
  render(<DesktopBridge />)
  expect(call).toHaveBeenCalledWith("set_hotkey", { combo: "Ctrl+Space" })
})

test("a key that cannot be registered is reported", async () => {
  call.mockRejectedValue("Alt+KeyN is already used by another program")
  render(<DesktopBridge />)
  await act(async () => {})
  expect(toast.error).toHaveBeenCalledWith("Alt+KeyN is already used by another program")
})

test("in a browser it does nothing", () => {
  desktop = false
  render(<DesktopBridge />)
  expect(bus.listen).not.toHaveBeenCalled()
  expect(call).not.toHaveBeenCalled()
})

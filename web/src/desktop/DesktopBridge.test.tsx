import { afterEach, beforeEach, expect, test, vi } from "vitest"
import { act, cleanup, fireEvent, render } from "@testing-library/react"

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
const emitTo = vi.hoisted(() => vi.fn())
const toast = vi.hoisted(() => ({ error: vi.fn(), dismiss: vi.fn() }))
type Query = { state: { status: string } }
const queryClient = vi.hoisted(() => ({ refetchQueries: vi.fn((_filters: { predicate: (q: Query) => boolean }) => {}) }))
let desktop = true
let nano: Record<string, unknown>
let settings: { data?: { ptt_key: string }; isError?: boolean }

vi.mock("@/desktop/tauri", () => ({ isDesktop: () => desktop, call, emitTo, listen: bus.listen }))
vi.mock("@livekit/components-react", () => ({ useTrackVolume: () => 0.4 }))
vi.mock("@/session/NanoSessionProvider", () => ({ useNano: () => nano }))
vi.mock("@tanstack/react-query", () => ({ useQueryClient: () => queryClient }))
vi.mock("@/api/queries", () => ({ useSettings: () => settings }))
vi.mock("sonner", () => ({ toast }))

import { DesktopBridge } from "./DesktopBridge"
import { initialEvents, reduceEvent } from "@/agent/timeline"
import { trouble } from "@/lib/errors"

const rpc = vi.fn()
const reconnect = vi.fn()
const ptt = { state: "idle", press: vi.fn(), release: vi.fn(), cancel: vi.fn() }

beforeEach(() => {
  desktop = true
  ptt.state = "idle"
  nano = { status: "connected", agentIdentity: "agent", agentState: "idle", pttState: "idle", ptt, events: initialEvents, messages: [], rpc, reconnect }
  settings = { data: { ptt_key: "Alt+KeyN" } }
  call.mockResolvedValue(undefined)
  rpc.mockResolvedValue("ok")
  vi.spyOn(document, "hasFocus").mockReturnValue(false)
})
afterEach(() => {
  cleanup()
  bus.listeners.clear()
  vi.clearAllMocks()
  vi.restoreAllMocks()
  vi.useRealTimers()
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

test("a key that cannot be registered is reported once, and tried again", async () => {
  vi.useFakeTimers()
  const text = "Alt+KeyN is already used by another program"
  call.mockRejectedValueOnce(text).mockRejectedValueOnce(text)
  render(<DesktopBridge />)
  await act(async () => {})
  expect(toast.error.mock.calls).toEqual([[text, { id: "nano-hotkey", duration: Infinity }]])
  expect(sent().at(-1)).toEqual({ kind: "notice", tone: "error", text })
  await act(() => vi.advanceTimersByTimeAsync(60_000))
  expect(call).toHaveBeenCalledTimes(3)
  expect(toast.error).toHaveBeenCalledOnce()
  expect(toast.dismiss).toHaveBeenCalledWith("nano-hotkey")
})

test("a taken key is not reported again when the bridge is remade", async () => {
  vi.useFakeTimers()
  call.mockRejectedValue("taken")
  const first = render(<DesktopBridge />)
  await act(async () => {})
  first.unmount()
  emitTo.mockClear()
  render(<DesktopBridge />)
  await act(async () => {})
  expect(toast.error).toHaveBeenCalledOnce()
  expect(sent().at(-1)).toEqual({ kind: "hidden" })
  call.mockResolvedValue(undefined)
  await act(() => vi.advanceTimersByTimeAsync(30_000))
  expect(toast.dismiss).toHaveBeenCalledWith("nano-hotkey")
})

test("what goes wrong is said in the popup, until the next press", () => {
  render(<DesktopBridge />)
  act(() => trouble("Speech recognition failed"))
  expect(sent().at(-1)).toEqual({ kind: "notice", tone: "error", text: "Speech recognition failed" })
  act(() => bus.emit("ptt", "press"))
  expect(sent().at(-1)).toEqual({ kind: "hidden" })
  expect(ptt.press).toHaveBeenCalledOnce()
})

test("what failed while the services started is asked again once Nano is ready", () => {
  const ready = nano
  nano = { ...nano, status: "connecting", agentIdentity: undefined }
  const { rerender } = render(<DesktopBridge />)
  expect(queryClient.refetchQueries).not.toHaveBeenCalled()
  nano = ready
  rerender(<DesktopBridge />)
  rerender(<DesktopBridge />)
  expect(queryClient.refetchQueries).toHaveBeenCalledOnce()
  const { predicate } = queryClient.refetchQueries.mock.calls[0][0]
  expect(predicate({ state: { status: "error" } })).toBe(true)
  expect(predicate({ state: { status: "success" } })).toBe(false)
})

test("in a browser it does nothing", () => {
  desktop = false
  render(<DesktopBridge />)
  expect(bus.listen).not.toHaveBeenCalled()
  expect(call).not.toHaveBeenCalled()
})

const sent = () => emitTo.mock.calls.filter(([, event]) => event === "popup-view").map(([, , view]) => view)
const said = (id: string, role: "user" | "agent", text: string) => ({ id, role, text, streaming: false, seenAt: Date.now() })
const asked = () =>
  reduceEvent(
    initialEvents,
    { v: 1, type: "confirm", action: { id: "c1", tool: "x", summary: "s", details: {}, expires_in_s: 60 } },
    Date.now(),
  )
const act_ = (payload: unknown) => act(async () => bus.emit("popup-action", payload))

test("the popup gets the view, on asking too, and nothing is left when the bridge goes", () => {
  const { rerender, unmount } = render(<DesktopBridge />)
  nano = { ...nano, pttState: "holding" }
  rerender(<DesktopBridge />)
  expect(sent().at(-1)).toEqual({ kind: "listen" })
  expect(emitTo).toHaveBeenCalledWith("popup", "popup-level", 0.4)
  emitTo.mockClear()
  act(() => bus.emit("popup-ready", null))
  expect(sent()).toEqual([{ kind: "listen" }])
  unmount()
  expect(sent().at(-1)).toEqual({ kind: "hidden" })
})

test("a reload of the page hides the popup", () => {
  render(<DesktopBridge />)
  emitTo.mockClear()
  fireEvent(window, new Event("pagehide"))
  expect(sent()).toEqual([{ kind: "hidden" }])
})

test("a focused main window keeps the popup away", () => {
  nano = { ...nano, pttState: "holding" }
  render(<DesktopBridge />)
  act(() => void fireEvent.focus(window))
  expect(sent().at(-1)).toEqual({ kind: "hidden" })
  act(() => void fireEvent.blur(window))
  expect(sent().at(-1)).toEqual({ kind: "listen" })
})

test("the reply is what Nano said since you, and goes after the voice", () => {
  vi.useFakeTimers()
  nano = { ...nano, messages: [said("1", "agent", "old"), said("2", "user", "hi")] }
  const { rerender } = render(<DesktopBridge />)
  const messages = [...(nano.messages as unknown[]), said("3", "agent", "ได้ครับ")]
  nano = { ...nano, agentState: "speaking", messages }
  rerender(<DesktopBridge />)
  act(() => void vi.advanceTimersByTime(10_000))
  expect(sent().at(-1)).toEqual({ kind: "speak", text: "ได้ครับ" })
  nano = { ...nano, agentState: "idle" }
  rerender(<DesktopBridge />)
  act(() => void vi.advanceTimersByTime(2400))
  expect(sent().at(-1)).toEqual({ kind: "speak", text: "ได้ครับ" })
  act(() => void vi.advanceTimersByTime(100))
  expect(sent().at(-1)).toEqual({ kind: "hidden" })
})

test("an error does not hide an approval that is waiting", () => {
  nano = { ...nano, events: asked() }
  render(<DesktopBridge />)
  act(() => trouble("Nano couldn't produce a reply"))
  expect(sent().at(-1)).toMatchObject({ kind: "confirm" })
})

test("a new press forgets the last reply, and the wait after it is shown", () => {
  vi.useFakeTimers()
  nano = { ...nano, agentState: "speaking", messages: [said("1", "agent", "old")] }
  const { rerender } = render(<DesktopBridge />)
  act(() => void vi.advanceTimersByTime(10))
  nano = { ...nano, pttState: "holding" }
  rerender(<DesktopBridge />)
  nano = { ...nano, agentState: "idle", pttState: "finishing" }
  rerender(<DesktopBridge />)
  expect(sent().at(-1)).toEqual({ kind: "think", label: "Thinking" })
})

test("a press that cannot be heard says so for a moment", () => {
  vi.useFakeTimers()
  nano = { ...nano, status: "connecting", agentIdentity: undefined }
  render(<DesktopBridge />)
  act(() => bus.emit("ptt", "press"))
  expect(sent().at(-1)).toEqual({ kind: "notice", tone: "info", text: "Nano is starting…" })
  act(() => void vi.advanceTimersByTime(2500))
  expect(sent().at(-1)).toEqual({ kind: "hidden" })
})

test("the popup's buttons act only on what is waiting now", async () => {
  nano = { ...nano, events: asked() }
  render(<DesktopBridge />)
  await act_({ type: "approve", id: "old" })
  await act_({ type: "stop", id: "c1" })
  expect(rpc).not.toHaveBeenCalled()
  await act_({ type: "approve", id: "c1" })
  expect(rpc).toHaveBeenCalledWith("confirm_decision", JSON.stringify({ action_id: "c1", decision: "approve" }), 20000)
})

test("a second click while the first is on its way does nothing", async () => {
  rpc.mockReturnValue(new Promise(() => {}))
  nano = { ...nano, events: asked() }
  render(<DesktopBridge />)
  await act_({ type: "cancel", id: "c1" })
  await act_({ type: "approve", id: "c1" })
  expect(rpc).toHaveBeenCalledTimes(1)
})

test("stop ends the task, and a refusal or silence is shown", async () => {
  const running = reduceEvent(
    initialEvents,
    { v: 1, type: "pc_task", id: "t1", app: "Spotify", goal: "g", state: "running", step: "", steps_done: 0 },
    Date.now(),
  )
  rpc.mockResolvedValueOnce("error: no task is running").mockRejectedValueOnce(new Error("timeout"))
  nano = { ...nano, events: running }
  render(<DesktopBridge />)
  await act_({ type: "stop", id: "t1" })
  expect(rpc).toHaveBeenCalledWith("stop_pc_task", "", 10000)
  expect(sent().at(-1)).toEqual({ kind: "notice", tone: "error", text: "no task is running" })
  await act_({ type: "stop", id: "t1" })
  expect(sent().at(-1)).toEqual({ kind: "notice", tone: "error", text: "Nano didn't respond" })
})

/** What NanoSessionRoot does on reconnect is a remount, hence the new key. */
function session() {
  let id = 0
  const view = render(<DesktopBridge key={id} />)
  return {
    set(next: Record<string, unknown>) {
      nano = { ...nano, ...next }
      view.rerender(<DesktopBridge key={id} />)
    },
    remount() {
      view.rerender(<DesktopBridge key={++id} />)
    },
  }
}
const pass = (ms: number) => act(() => void vi.advanceTimersByTime(ms))
const lost = { status: "disconnected", agentIdentity: undefined }
const ready = { status: "connected", agentIdentity: "agent" }
const connecting = { status: "connecting", agentIdentity: undefined }

test.each([
  ["a lost connection", lost],
  ["a failed connection", { status: "failed", failure: "connect", agentIdentity: undefined }],
])("%s comes back by itself, slower each time until it is ready again", (_name, broken) => {
  vi.useFakeTimers()
  const s = session()
  let tries = 0
  const comesBackAfter = (ms: number) => {
    s.set(broken)
    pass(ms - 1)
    expect(reconnect).toHaveBeenCalledTimes(tries)
    pass(1)
    expect(reconnect).toHaveBeenCalledTimes(++tries)
    s.set(connecting)
    s.remount()
  }
  for (const ms of [2000, 5000, 15000, 30000, 30000]) comesBackAfter(ms)
  s.set(ready)
  comesBackAfter(2000)
})

test("a blocked microphone is never retried by itself", () => {
  vi.useFakeTimers()
  const s = session()
  s.set({ status: "failed", failure: "mic-blocked", agentIdentity: undefined })
  pass(600_000)
  expect(reconnect).not.toHaveBeenCalled()
})

test("a press with a blocked microphone says so, and tries it again", () => {
  const s = session()
  s.set({ status: "failed", failure: "mic-blocked", agentIdentity: undefined })
  act(() => bus.emit("ptt", "press"))
  expect(sent().at(-1)).toMatchObject({ tone: "error", text: expect.stringContaining("microphone is blocked") })
  expect(reconnect).toHaveBeenCalledOnce()
})

test("a reconnect by hand drops the pending one", () => {
  vi.useFakeTimers()
  const s = session()
  s.set(lost)
  s.set(connecting)
  s.remount()
  pass(600_000)
  expect(reconnect).not.toHaveBeenCalled()
})

test("a press while the session is gone says Nano is starting and retries now", () => {
  vi.useFakeTimers()
  const s = session()
  s.set(lost)
  act(() => bus.emit("ptt", "press"))
  expect(reconnect).toHaveBeenCalledTimes(1)
  expect(ptt.press).not.toHaveBeenCalled()
  s.set(connecting)
  emitTo.mockClear()
  s.remount()
  const starting = { kind: "notice", tone: "info", text: "Nano is starting…" }
  expect(sent().at(-1)).toEqual(starting)
  pass(2500)
  expect(sent().at(-1)).toEqual({ kind: "hidden" })
  s.remount()
  expect(sent().at(-1)).toEqual({ kind: "hidden" })
})

test("a press while connecting only says so", () => {
  nano = { ...nano, ...connecting }
  render(<DesktopBridge />)
  act(() => bus.emit("ptt", "press"))
  expect(reconnect).not.toHaveBeenCalled()
})

test("when the voice is over the loudness goes back to nothing", () => {
  nano = { ...nano, agentState: "speaking", messages: [said("1", "agent", "hi")] }
  const { rerender } = render(<DesktopBridge />)
  expect(emitTo).toHaveBeenCalledWith("popup", "popup-level", 0.4)
  emitTo.mockClear()
  nano = { ...nano, agentState: "idle" }
  rerender(<DesktopBridge />)
  expect(emitTo).toHaveBeenCalledWith("popup", "popup-level", 0)
})

test("speech that goes on later does not bring back what was dismissed", () => {
  vi.useFakeTimers()
  nano = { ...nano, agentState: "speaking", messages: [said("1", "agent", "Let me check.")] }
  const { rerender } = render(<DesktopBridge />)
  const first = nano.messages as unknown[]
  nano = { ...nano, agentState: "thinking" }
  rerender(<DesktopBridge />)
  act(() => void vi.advanceTimersByTime(2500))
  nano = { ...nano, agentState: "speaking" }
  rerender(<DesktopBridge />)
  expect(sent().at(-1)).toEqual({ kind: "think", label: "Speaking" })
  nano = { ...nano, messages: [...first, said("2", "agent", "Two meetings.")] }
  rerender(<DesktopBridge />)
  expect(sent().at(-1)).toEqual({ kind: "speak", text: "Two meetings." })
})

test("each choice from the popup is answered, whether it worked or not", async () => {
  rpc.mockRejectedValueOnce(new Error("timeout"))
  nano = { ...nano, events: asked() }
  render(<DesktopBridge />)
  await act_({ type: "approve", id: "c1" })
  expect(emitTo).toHaveBeenCalledWith("popup", "popup-answer", { id: "c1" })
  await act_({ type: "approve", id: "old" })
  expect(emitTo).toHaveBeenCalledWith("popup", "popup-answer", { id: "old" })
})

import { afterEach, expect, test, vi } from "vitest"
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react"
import { TranscriptPanel, shouldStick } from "./TranscriptPanel"
import { ApprovalPanel } from "./ApprovalPanel"
import { LatencyRow } from "./LatencyRow"
import { ToolChip } from "./ToolChip"
import { initialEvents, reduceEvent, type EventsState } from "@/agent/timeline"
import type { NanoContextValue } from "@/session/NanoSessionProvider"

let nano: Partial<NanoContextValue> = {}
let settings: { latency_overlay?: boolean } = {}
vi.mock("@/session/NanoSessionProvider", () => ({ useNano: () => nano }))
vi.mock("@/api/queries", () => ({ useSettings: () => ({ data: settings }) }))
vi.mock("sonner", () => ({ toast: { error: vi.fn() } }))

afterEach(() => {
  cleanup()
  vi.useRealTimers()
  vi.restoreAllMocks()
  nano = {}
  settings = {}
})

test("shouldStick threshold", () => {
  expect(shouldStick(900, 1000, 100)).toBe(true)
  expect(shouldStick(820, 1000, 100)).toBe(true)
  expect(shouldStick(819, 1000, 100)).toBe(false)
  expect(shouldStick(0, 100, 100)).toBe(true)
})

test("latency row hidden when overlay off; nulls render as –", () => {
  settings = { latency_overlay: false }
  const latency = { asr_ms: 120, llm_ttft_ms: null, tts_first_ms: 300, total_ms: 1234 }
  let events: EventsState = reduceEvent(initialEvents, { v: 1, type: "latency", ...latency }, 5)
  nano = { messages: [], events, rpc: vi.fn() }
  const { rerender } = render(<TranscriptPanel />)
  expect(screen.queryByTestId("latency-row")).toBeNull()
  settings = { latency_overlay: true }
  rerender(<TranscriptPanel />)
  expect(screen.getByTestId("latency-row").textContent).toBe("dev: asr 120 · llm – · tts 300 = 1.23s")
  events = initialEvents
})

test("latency row all null", () => {
  render(<LatencyRow latency={{ asr_ms: null, llm_ttft_ms: null, tts_first_ms: null, total_ms: null }} />)
  expect(screen.getByTestId("latency-row").textContent).toBe("dev: asr – · llm – · tts – = –")
})

test("tool chip says what happened", () => {
  render(<ToolChip name="get_events" status="done" />)
  expect(screen.getByText("Checked your calendar")).toBeInTheDocument()
  cleanup()
  render(<ToolChip name="get_events" status="error" />)
  expect(screen.getByText("Could not check your calendar")).toBeInTheDocument()
  cleanup()
  render(<ToolChip name="toString" status="running" />) // no label of its own
  expect(screen.getByText("toString")).toBeInTheDocument()
})

test("messages render with test ids; streaming user is partial", () => {
  nano = {
    messages: [
      { id: "1", role: "user", text: "สวัสดี", streaming: true, seenAt: 1 },
      { id: "2", role: "agent", text: "ว่าไง", streaming: false, seenAt: 2 },
    ],
    events: initialEvents,
    rpc: vi.fn(),
  }
  render(<TranscriptPanel />)
  const u = screen.getByTestId("msg-user")
  expect(u.textContent).toBe("สวัสดี")
  expect(u.className).toContain("partial")
  expect(screen.getByTestId("msg-agent").textContent).toBe("ว่าไง")
})

const Both = () => (
  <>
    <ApprovalPanel />
    <TranscriptPanel />
  </>
)

test("the waiting action is in the approval panel only", () => {
  const events = reduceEvent(
    initialEvents,
    { v: 1, type: "confirm", action: { id: "c0", tool: "x", summary: "ทำ", details: {}, expires_in_s: 60 } },
    Date.now(),
  )
  nano = { messages: [], events, rpc: vi.fn() }
  render(<Both />)
  expect(screen.getAllByText("ทำ")).toHaveLength(1)
  expect(screen.getByRole("region", { name: "Approval" })).toHaveTextContent("ทำ")
})

test("confirm approve goes through rpc", async () => {
  const rpc = vi.fn().mockResolvedValue("ok")
  const events = reduceEvent(
    initialEvents,
    { v: 1, type: "confirm", action: { id: "c1", tool: "x", summary: "ทำ", details: {}, expires_in_s: 60 } },
    Date.now(),
  )
  nano = { messages: [], events, rpc }
  render(<Both />)
  fireEvent.click(screen.getByRole("button", { name: "Approve" }))
  await act(async () => {})
  expect(rpc).toHaveBeenCalledWith("confirm_decision", JSON.stringify({ action_id: "c1", decision: "approve" }), 20000)
})

test("panel re-evaluates active on tick: expired card loses buttons", () => {
  vi.useFakeTimers()
  const events = reduceEvent(
    initialEvents,
    { v: 1, type: "confirm", action: { id: "c2", tool: "x", summary: "ทำ", details: {}, expires_in_s: 2 } },
    Date.now(),
  )
  nano = { messages: [], events, rpc: vi.fn() }
  render(<Both />)
  expect(screen.getByRole("button", { name: "Approve" })).toBeInTheDocument()
  act(() => {
    vi.advanceTimersByTime(3000)
  })
  expect(screen.queryByRole("button", { name: "Approve" })).toBeNull()
  expect(screen.getByText("Expired")).toBeInTheDocument()
})

test("only the newer pending proposal is active; older is Superseded; timers stop after expiry", () => {
  vi.useFakeTimers()
  const mk = (id: string, at: number, s: EventsState) =>
    reduceEvent(s, { v: 1, type: "confirm", action: { id, tool: "x", summary: id, details: {}, expires_in_s: 5 } }, at)
  const t = Date.now()
  const events = mk("new", t + 10, mk("old", t, initialEvents))
  nano = { messages: [], events, rpc: vi.fn() }
  render(<Both />)
  expect(screen.getAllByRole("button", { name: "Approve" })).toHaveLength(1)
  expect(screen.getByText("Superseded")).toBeInTheDocument()
  act(() => {
    vi.advanceTimersByTime(6000)
  })
  expect(screen.queryByRole("button", { name: "Approve" })).toBeNull()
  expect(vi.getTimerCount()).toBe(0)
})

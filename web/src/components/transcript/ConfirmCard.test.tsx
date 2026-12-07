import { afterEach, expect, test, vi } from "vitest"
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react"
import { toast } from "sonner"
import { ConfirmCard } from "./ConfirmCard"
import type { ConfirmRecord } from "@/agent/timeline"

vi.mock("sonner", () => ({ toast: { error: vi.fn() } }))

afterEach(() => {
  cleanup()
  vi.useRealTimers()
  vi.restoreAllMocks()
  vi.mocked(toast.error).mockClear()
})

function rec(over: Partial<ConfirmRecord> = {}, tool = "send_gmail_message", details: Record<string, unknown> = {}): ConfirmRecord {
  return {
    id: "a1",
    state: "PENDING",
    seenAt: Date.now(),
    expiresAt: Date.now() + 60000,
    action: { id: "a1", tool, summary: "ส่งอีเมลถึงพัฒน์", details, expires_in_s: 60 },
    ...over,
  }
}

test("approve sends decision", async () => {
  const onDecision = vi.fn().mockResolvedValue("ok")
  render(<ConfirmCard record={rec()} active onDecision={onDecision} />)
  fireEvent.click(screen.getByRole("button", { name: "Approve" }))
  expect(onDecision).toHaveBeenCalledWith("approve")
  expect(screen.getByRole("button", { name: "Cancel" })).toBeDisabled()
  expect(screen.getByRole("button", { name: "Approve" })).toBeDisabled()
  await act(async () => {})
  expect(toast.error).not.toHaveBeenCalled()
  expect(screen.getByRole("button", { name: "Approve" })).toBeEnabled()
})

test("cancel sends decision", () => {
  const onDecision = vi.fn().mockResolvedValue("ok")
  render(<ConfirmCard record={rec()} active onDecision={onDecision} />)
  fireEvent.click(screen.getByRole("button", { name: "Cancel" }))
  expect(onDecision).toHaveBeenCalledWith("cancel")
})

test("test_countdown_expires_disables_buttons", () => {
  vi.useFakeTimers()
  const now = Date.now()
  render(<ConfirmCard record={rec({ expiresAt: now + 2000 })} active onDecision={vi.fn()} />)
  expect(screen.getByText("2s")).toBeInTheDocument()
  expect(screen.getByRole("button", { name: "Approve" })).toBeInTheDocument()
  act(() => {
    vi.advanceTimersByTime(2000)
  })
  expect(screen.queryByRole("button", { name: "Approve" })).toBeNull()
  expect(screen.getByText("Expired")).toBeInTheDocument()
})

test("error result shows toast text", async () => {
  const onDecision = vi.fn().mockResolvedValue("error: หมดเวลา")
  render(<ConfirmCard record={rec()} active onDecision={onDecision} />)
  fireEvent.click(screen.getByRole("button", { name: "Approve" }))
  await act(async () => {})
  expect(toast.error).toHaveBeenCalledWith("หมดเวลา")
})

test("non-ok result without prefix shows whole string", async () => {
  const onDecision = vi.fn().mockResolvedValue("bad payload")
  render(<ConfirmCard record={rec()} active onDecision={onDecision} />)
  fireEvent.click(screen.getByRole("button", { name: "Approve" }))
  await act(async () => {})
  expect(toast.error).toHaveBeenCalledWith("bad payload")
})

test("rejection shows no-response toast", async () => {
  const onDecision = vi.fn().mockRejectedValue(new Error("timeout"))
  render(<ConfirmCard record={rec()} active onDecision={onDecision} />)
  fireEvent.click(screen.getByRole("button", { name: "Approve" }))
  await act(async () => {})
  expect(toast.error).toHaveBeenCalledWith("Nano didn't respond")
})

test("mail details show exact address and body", () => {
  render(
    <ConfirmCard
      record={rec({}, "send_gmail_message", { to: "pat@example.com", cc: "lee@example.com", subject: "Hi", body: "line1\nline2" })}
      active
      onDecision={vi.fn()}
    />,
  )
  expect(screen.getByText("pat@example.com")).toBeInTheDocument()
  expect(screen.getByText("lee@example.com")).toBeInTheDocument()
  expect(screen.getByText(/line1/)).toBeInTheDocument()
  expect(screen.getByText("ส่งอีเมลถึงพัฒน์")).toBeInTheDocument()
})

test("manage_event details and generic details", () => {
  const { unmount } = render(
    <ConfirmCard
      record={rec({}, "manage_event", { action: "create", summary: "Sync", start: "S", end: "E", attendees: ["a@example.com", "b@example.com"] })}
      active
      onDecision={vi.fn()}
    />,
  )
  expect(screen.getByText("Sync")).toBeInTheDocument()
  expect(screen.getByText("a@example.com, b@example.com")).toBeInTheDocument()
  unmount()
  render(<ConfirmCard record={rec({}, "other_tool", { foo: "bar" })} active onDecision={vi.fn()} />)
  expect(screen.getByText("foo")).toBeInTheDocument()
  expect(screen.getByText("bar")).toBeInTheDocument()
})

test.each([
  ["EXECUTING", "Running…"],
  ["DONE", "Done"],
  ["FAILED", "Failed"],
  ["CANCELLED", "Cancelled"],
] as const)("state %s shows badge", (state, label) => {
  render(<ConfirmCard record={rec({ state })} active={false} onDecision={vi.fn()} />)
  expect(screen.getByText(label)).toBeInTheDocument()
  expect(screen.queryByRole("button", { name: "Approve" })).toBeNull()
})

test("pending non-active unexpired is Superseded", () => {
  render(<ConfirmCard record={rec()} active={false} onDecision={vi.fn()} />)
  expect(screen.getByText("Superseded")).toBeInTheDocument()
  expect(screen.queryByRole("button", { name: "Approve" })).toBeNull()
})

test("object-valued details render as text", () => {
  render(<ConfirmCard record={rec({}, "other_tool", { nested: { a: 1 } })} active onDecision={vi.fn()} />)
  expect(screen.getByText('{"a":1}')).toBeInTheDocument()
})

test("no timers remain after expiry", () => {
  vi.useFakeTimers()
  render(<ConfirmCard record={rec({ expiresAt: Date.now() + 2000 })} active onDecision={vi.fn()} />)
  expect(vi.getTimerCount()).toBeGreaterThan(0)
  act(() => {
    vi.advanceTimersByTime(3000)
  })
  expect(screen.getByText("Expired")).toBeInTheDocument()
  expect(vi.getTimerCount()).toBe(0)
})

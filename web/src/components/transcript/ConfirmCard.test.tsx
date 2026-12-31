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

test("a command is shown whole, with its line breaks", () => {
  render(<ConfirmCard record={rec({}, "run_command", { command: "dir\nRemove-Item x" })} active onDecision={vi.fn()} />)
  expect(screen.getByText("Run this command?")).toBeInTheDocument()
  expect(screen.getByText((_, el) => el?.tagName === "PRE").textContent).toBe("dir\nRemove-Item x")
})

test("a file change shows what goes and what comes", () => {
  render(<ConfirmCard record={rec({}, "change_file", { path: "C:\\a.txt", old_text: "old", text: "new" })} active onDecision={vi.fn()} />)
  for (const shown of ["C:\\a.txt", "old", "new"]) expect(screen.getByText(shown)).toBeInTheDocument()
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
  expect(screen.getByText("2 s")).toBeInTheDocument()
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
  expect(toast.error).toHaveBeenCalledWith("Nano didn't respond", { description: "timeout" })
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
      record={rec({}, "manage_event", { action: "create", summary: "Sync", start_time: "2026-12-09T10:00:00+07:00", end_time: "2026-12-09T11:00:00+07:00", location: "Room 1", description: "<b>agenda</b>", attendees: ["a@example.com", "b@example.com"] })}
      active
      onDecision={vi.fn()}
    />,
  )
  expect(screen.getByText("Sync")).toBeInTheDocument()
  expect(screen.getByText("a@example.com, b@example.com")).toBeInTheDocument()
  expect(screen.getByText("2026-12-09T10:00:00+07:00")).toBeInTheDocument()
  expect(screen.getByText("2026-12-09T11:00:00+07:00")).toBeInTheDocument()
  expect(screen.getByText("Room 1")).toBeInTheDocument()
  expect(screen.getByText("<b>agenda</b>")).toBeInTheDocument()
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

test("manage_event by id falls back to event_id as title", () => {
  render(<ConfirmCard record={rec({}, "manage_event", { action: "delete", event_id: "evt123" })} active onDecision={vi.fn()} />)
  expect(screen.getByText("evt123")).toBeInTheDocument()
  expect(screen.queryByText("Location")).toBeNull()
})

test("typing asks with the app and the exact text", () => {
  render(<ConfirmCard record={rec({}, "type_text", { app: "VS Code", text: "สวัสดีครับ" })} active onDecision={vi.fn()} />)
  expect(screen.getByText("Type this text?")).toBeInTheDocument()
  expect(screen.getByText("VS Code")).toBeInTheDocument()
  expect(screen.getByText("สวัสดีครับ")).toBeInTheDocument()
})

test("a step of a PC task asks whether to press", () => {
  render(<ConfirmCard record={rec({}, "press")} active onDecision={vi.fn()} />)
  expect(screen.getByText("Allow this step?")).toBeInTheDocument()
})

test("a PC task asks whether to start", () => {
  render(<ConfirmCard record={rec({}, "pc_task")} active onDecision={vi.fn()} />)
  expect(screen.getByText("Start this task?")).toBeInTheDocument()
})

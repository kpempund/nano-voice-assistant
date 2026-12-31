import { afterEach, expect, test, vi } from "vitest"
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react"
import { toast } from "sonner"
import type { TaskState } from "@/agent/events"
import { initialEvents, reduceEvent } from "@/agent/timeline"
import type { NanoContextValue } from "@/session/NanoSessionProvider"
import { TaskPanel } from "./TaskCard"
import { TranscriptPanel } from "./TranscriptPanel"

let nano: Partial<NanoContextValue> = {}
vi.mock("@/session/NanoSessionProvider", () => ({ useNano: () => nano }))
vi.mock("@/api/queries", () => ({ useSettings: () => ({ data: {} }) }))
vi.mock("sonner", () => ({ toast: { error: vi.fn() } }))

afterEach(() => {
  cleanup()
  vi.mocked(toast.error).mockClear()
})

const event = (state: TaskState, steps_done = 3) =>
  ({ v: 1, type: "pc_task", id: "t1", app: "Spotify", goal: "เล่นเพลง", state, step: "กด Search", steps_done }) as const

function show(state: TaskState, { steps = 3, rpc = vi.fn().mockResolvedValue("ok") } = {}) {
  const running = reduceEvent(initialEvents, event("running"), 1)
  nano = { messages: [], events: reduceEvent(running, event(state, steps), 2), rpc }
  render(
    <>
      <TaskPanel />
      <TranscriptPanel />
    </>,
  )
  return rpc
}

test("a running task shows the app, the goal and the step", () => {
  show("running")
  const card = screen.getByRole("region", { name: "Task" })
  for (const text of ["Spotify", "เล่นเพลง", "กด Search", "3 steps"]) expect(card).toHaveTextContent(text)
  expect(screen.getAllByText("เล่นเพลง")).toHaveLength(1)
})

test("a command has no steps to count", () => {
  show("running", { steps: 0 })
  expect(screen.getByRole("region", { name: "Task" })).not.toHaveTextContent("step")
})

test("one step is not plural", () => {
  show("running", { steps: 1 })
  expect(screen.getByText("1 step")).toBeInTheDocument()
})

test("a waiting task says so in amber", () => {
  show("waiting")
  const card = screen.getByRole("region", { name: "Task" })
  expect(card).toHaveTextContent("Waiting for your answer")
  expect(card.className).toContain("waiting")
})

test.each([
  ["done", "Done"],
  ["failed", "Could not finish"],
  ["stopped", "Stopped"],
] as const)("the card moves to the conversation when %s", (state, badge) => {
  show(state)
  expect(screen.queryByRole("region", { name: "Task" })).toBeNull()
  expect(screen.getByRole("region", { name: "Messages" })).toHaveTextContent(badge)
  expect(screen.getAllByText("เล่นเพลง")).toHaveLength(1)
  expect(screen.queryByRole("button", { name: "Stop" })).toBeNull()
})

test("Stop calls stop_pc_task once and is disabled while it runs", async () => {
  let finish = (_: string) => {}
  const rpc = show("running", { rpc: vi.fn(() => new Promise<string>((resolve) => (finish = resolve))) })
  const stop = screen.getByRole("button", { name: "Stop" })
  fireEvent.click(stop)
  expect(stop).toBeDisabled()
  fireEvent.click(stop)
  expect(rpc).toHaveBeenCalledTimes(1)
  expect(rpc).toHaveBeenCalledWith("stop_pc_task", "", 10000)
  await act(async () => finish("ok"))
  expect(stop).toBeEnabled()
})

test("Stop says so when Nano does not answer", async () => {
  show("running", { rpc: vi.fn().mockRejectedValue(new Error("timeout")) })
  await act(async () => fireEvent.click(screen.getByRole("button", { name: "Stop" })))
  expect(toast.error).toHaveBeenCalled()
  expect(screen.getByRole("button", { name: "Stop" })).toBeEnabled()
})

import { afterEach, expect, test, vi } from "vitest"
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react"

let nano: Record<string, unknown> = {}
let desktop = false
vi.mock("@/desktop/tauri", () => ({ isDesktop: () => desktop }))
vi.mock("@/session/NanoSessionProvider", () => ({ useNano: () => nano }))
vi.mock("@/api/queries", () => ({ useSettings: () => ({ data: undefined }) }))
vi.mock("@/components/Orb", () => ({ Orb: ({ mood }: { mood: string }) => <div data-testid="orb">{mood}</div> }))
vi.mock("@/components/PttButton", () => ({ PttButton: () => null }))
vi.mock("@/components/panels/SidePanels", () => ({ SidePanels: () => null }))
vi.mock("@/components/transcript/TranscriptPanel", () => ({ TranscriptPanel: () => null }))

import MainPage from "./MainPage"
import { initialEvents, reduceEvent, type EventsState } from "@/agent/timeline"

afterEach(() => {
  cleanup()
  desktop = false
})

const base = { agentState: "idle", pttState: "idle", ptt: {}, reconnect: vi.fn(), events: initialEvents }

test("mic-blocked failure has its own message", () => {
  nano = { ...base, status: "failed", failure: "mic-blocked" }
  render(<MainPage />)
  expect(screen.getByText(/Microphone blocked/)).toBeTruthy()
  expect(screen.queryByText("Could not connect to Nano")).toBeNull()
})

test("other failures keep the connect message", () => {
  nano = { ...base, status: "failed", failure: "connect" }
  render(<MainPage />)
  expect(screen.getByText("Could not connect to Nano")).toBeTruthy()
})

const ready = { ...base, status: "connected", agentIdentity: "agent" }
const shows = (mood: string, label: string) => {
  expect(screen.getByTestId("orb").textContent).toBe(mood)
  expect(screen.getByRole("status").textContent).toBe(label)
}

test("the orb and label follow the turn", () => {
  nano = { ...ready, agentState: "listening" } // LiveKit's resting state between turns
  const { rerender } = render(<MainPage />)
  shows("idle", "Ready")
  nano = { ...ready, agentState: "speaking", pttState: "holding" }
  rerender(<MainPage />)
  shows("listen", "Listening")
  nano = { ...ready, agentState: "thinking" }
  rerender(<MainPage />)
  shows("think", "Thinking")
  nano = {
    ...ready,
    agentState: "thinking",
    events: reduceEvent(initialEvents, { v: 1, type: "tool_call", name: "get_events", status: "running" }, 1),
  }
  rerender(<MainPage />)
  shows("think", "Checking your calendar")
  nano = { ...ready, agentState: "speaking" }
  rerender(<MainPage />)
  shows("speak", "Speaking")
})

test("approval turns the orb amber, then shows it was done", () => {
  vi.useFakeTimers()
  const asked: EventsState = reduceEvent(
    initialEvents,
    { v: 1, type: "confirm", action: { id: "c", tool: "x", summary: "s", details: {}, expires_in_s: 60 } },
    Date.now(),
  )
  nano = { ...ready, agentState: "speaking", events: asked }
  const { rerender } = render(<MainPage />)
  shows("confirm", "Waiting for your approval")
  nano = { ...ready, events: reduceEvent(asked, { v: 1, type: "confirm_update", id: "c", state: "DONE" }, Date.now()) }
  rerender(<MainPage />)
  shows("success", "Done")
  act(() => {
    vi.advanceTimersByTime(3000)
  })
  shows("idle", "Ready")
  vi.useRealTimers()
})

const controller = (state: string) => ({ state, press: vi.fn(), release: vi.fn(), cancel: vi.fn() })

test("in a browser Ctrl+Space in the page presses", () => {
  const ptt = controller("idle")
  nano = { ...ready, ptt }
  render(<MainPage />)
  fireEvent.keyDown(window, { code: "Space", ctrlKey: true })
  expect(ptt.press).toHaveBeenCalledTimes(1)
})

test("on the desktop the page leaves the key to the system-wide one", () => {
  desktop = true
  const ptt = controller("holding")
  nano = { ...ready, ptt }
  render(<MainPage />)
  fireEvent.keyDown(window, { code: "Space", ctrlKey: true })
  fireEvent.blur(window)
  expect(ptt.press).not.toHaveBeenCalled()
  expect(ptt.release).not.toHaveBeenCalled()
})

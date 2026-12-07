import { afterEach, beforeEach, expect, test, vi } from "vitest"
import { act, cleanup, render, screen } from "@testing-library/react"

const h = vi.hoisted(() => ({
  agentState: "failed" as string,
  startError: null as unknown,
  rooms: 0,
}))

vi.mock("@livekit/components-react", () => ({
  SessionProvider: ({ children }: { children: unknown }) => children,
  useSession: () => ({
    connectionState: "connected",
    start: vi.fn(async () => {
      if (h.startError) throw h.startError
    }),
    end: vi.fn(async () => {}),
    local: { microphoneTrack: undefined },
  }),
  useAgent: () => ({
    state: h.agentState,
    identity: h.agentState === "listening" ? "agent-1" : undefined,
    microphoneTrack: undefined,
    failureReasons: h.agentState === "failed" ? ["Agent left the room unexpectedly."] : null,
  }),
  useSessionMessages: () => ({ messages: [] }),
}))
vi.mock("./useNanoEvents", () => ({
  useNanoEvents: () => ({ events: { items: [] }, agentHealth: {}, clear: vi.fn() }),
}))
vi.mock("./room", () => ({
  makeRoom: () => {
    h.rooms += 1
    return { state: "connected", localParticipant: { setMicrophoneEnabled: vi.fn(async () => {}), performRpc: vi.fn() } }
  },
  applyStoredOutput: vi.fn(async () => {}),
}))
vi.mock("./token", () => ({ makeTokenSource: () => ({}) }))
vi.mock("sonner", () => ({ toast: { error: vi.fn() } }))

import { NanoSessionRoot, useNano } from "./NanoSessionProvider"

function Probe() {
  const n = useNano()
  return (
    <div>
      <span data-testid="status">{n.status}</span>
      <span data-testid="failure">{n.failure ?? ""}</span>
      <button onClick={n.reconnect}>reconnect</button>
    </div>
  )
}

const mount = () =>
  render(
    <NanoSessionRoot>
      <Probe />
    </NanoSessionRoot>,
  )

beforeEach(() => {
  h.agentState = "failed"
  h.startError = null
  h.rooms = 0
  vi.spyOn(console, "warn").mockImplementation(() => {})
})
afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

test("a failed agent triggers one fresh-room retry, then shows failed", async () => {
  mount()
  await act(async () => {})
  expect(h.rooms).toBeGreaterThanOrEqual(2) // original + one retry
  const rooms = h.rooms
  await act(async () => {})
  expect(h.rooms).toBe(rooms) // no second retry
  expect(screen.getByTestId("status").textContent).toBe("failed")
  expect(console.warn).toHaveBeenCalledWith("nano: agent failed", ["Agent left the room unexpectedly."])
})

test("manual reconnect restores the retry budget", async () => {
  mount()
  await act(async () => {})
  const rooms = h.rooms
  await act(async () => screen.getByText("reconnect").click())
  await act(async () => {})
  expect(h.rooms).toBeGreaterThan(rooms + 1) // reconnect remount plus a fresh automatic retry
})

test("mic permission denial is reported distinctly", async () => {
  h.agentState = "listening"
  h.startError = new DOMException("denied", "NotAllowedError")
  mount()
  await act(async () => {})
  expect(screen.getByTestId("status").textContent).toBe("failed")
  expect(screen.getByTestId("failure").textContent).toBe("mic-blocked")
})

test("other start errors are connection failures", async () => {
  h.agentState = "listening"
  h.startError = new Error("signal connection failed")
  mount()
  await act(async () => {})
  expect(screen.getByTestId("failure").textContent).toBe("connect")
})

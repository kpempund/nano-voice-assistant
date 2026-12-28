import { afterEach, beforeEach, expect, test, vi } from "vitest"
import { act, cleanup, render, screen } from "@testing-library/react"

const h = vi.hoisted(() => ({
  agentState: "failed" as string,
  startError: null as unknown,
  rooms: 0,
  canPlaybackAudio: true,
  startAudio: vi.fn(async () => {}),
  desktop: false,
  events: undefined as unknown,
  end: vi.fn(async () => {}),
  performRpc: vi.fn(async (_call: { method: string }) => "ok"),
  toastError: vi.fn(),
  start: vi.fn(),
  servicesUp: vi.fn(async () => {}),
}))

vi.mock("@/desktop/tauri", () => ({ isDesktop: () => h.desktop }))

vi.mock("@livekit/components-react", () => ({
  RoomAudioRenderer: ({ room }: { room?: unknown }) => <div data-testid="audio-out" data-has-room={String(!!room)} />,
  SessionProvider: ({ children }: { children: unknown }) => children,
  useSession: () => ({
    connectionState: "connected",
    start: vi.fn(async () => {
      h.start()
      if (h.startError) throw h.startError
    }),
    end: h.end,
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
  useNanoEvents: () => ({ events: h.events, agentHealth: {}, clear: vi.fn() }),
}))
vi.mock("./room", () => ({
  makeRoom: () => {
    h.rooms += 1
    return { state: "connected", canPlaybackAudio: h.canPlaybackAudio, startAudio: h.startAudio, localParticipant: { setMicrophoneEnabled: vi.fn(async () => {}), performRpc: h.performRpc } }
  },
  applyStoredOutput: vi.fn(async () => {}),
}))
vi.mock("./servicesUp", () => ({ servicesUp: h.servicesUp }))
vi.mock("./token", () => ({ makeTokenSource: () => ({}) }))
vi.mock("sonner", () => ({ toast: { error: h.toastError } }))

import { initialEvents, reduceEvent } from "@/agent/timeline"
import { NanoSessionRoot, useNano } from "./NanoSessionProvider"

function Probe() {
  const n = useNano()
  return (
    <div>
      <span data-testid="status">{n.status}</span>
      <span data-testid="failure">{n.failure ?? ""}</span>
      <button onClick={n.reconnect}>reconnect</button>
      <button onClick={() => n.ptt.press()}>press</button>
      <button onClick={() => n.ptt.release()}>release</button>
      <button onClick={() => n.ptt.cancel()}>cancel</button>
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
  h.canPlaybackAudio = true
  h.startAudio.mockClear()
  h.desktop = false
  h.events = initialEvents
  h.end.mockClear()
  h.performRpc.mockClear()
  h.toastError.mockClear()
  h.start.mockClear()
  h.servicesUp.mockReset().mockResolvedValue(undefined)
  vi.spyOn(console, "warn").mockImplementation(() => {})
})
afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
  vi.useRealTimers()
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

test("the desktop app connects only once its services are up", async () => {
  h.desktop = true
  h.agentState = "listening"
  let up = () => {}
  h.servicesUp.mockReturnValue(new Promise<void>((resolve) => (up = resolve)))
  mount()
  await act(async () => {})
  expect(h.start).not.toHaveBeenCalled()
  await act(async () => up())
  expect(h.start).toHaveBeenCalledOnce()
})

test("services that never come up are a connection failure", async () => {
  h.desktop = true
  h.agentState = "listening"
  h.servicesUp.mockRejectedValue(new Error("Nano's services did not start."))
  mount()
  await act(async () => {})
  expect(screen.getByTestId("failure").textContent).toBe("connect")
})

test("the browser does not wait for the services", async () => {
  h.agentState = "listening"
  mount()
  await act(async () => {})
  expect(h.servicesUp).not.toHaveBeenCalled()
  expect(h.start).toHaveBeenCalled()
})

test("the agent's audio is rendered from the session's room", async () => {
  h.agentState = "listening"
  mount()
  await act(async () => {})
  expect(screen.getByTestId("audio-out").dataset.hasRoom).toBe("true")
})

test.each([
  [false, 1],
  [true, 0],
])("holding to talk unblocks browser audio only when needed (canPlaybackAudio=%s)", async (can, calls) => {
  h.agentState = "listening"
  h.canPlaybackAudio = can
  mount()
  await act(async () => {})
  await act(async () => screen.getByText("press").click())
  expect(h.startAudio).toHaveBeenCalledTimes(calls)
})

const MIN = 60_000
const wait = (ms: number) => act(async () => void (await vi.advanceTimersByTimeAsync(ms)))
const click = (name: string) => act(async () => screen.getByText(name).click())
const newSessions = () => h.performRpc.mock.calls.filter(([c]) => c.method === "new_session").length
const turn = async () => {
  await click("press")
  await click("release")
}
async function mountListening(desktop = true) {
  vi.useFakeTimers()
  h.desktop = desktop
  h.agentState = "listening"
  const view = mount()
  await act(async () => {})
  const rerender = () =>
    act(async () =>
      view.rerender(
        <NanoSessionRoot>
          <Probe />
        </NanoSessionRoot>,
      ),
    )
  return { rerender }
}

test("on the desktop 10 quiet minutes after a turn start a new session once, and keep it", async () => {
  await mountListening()
  await turn()
  await wait(10 * MIN)
  expect(newSessions()).toBe(1)
  expect(h.end).not.toHaveBeenCalled()
  await wait(10 * MIN)
  expect(newSessions()).toBe(1)
})

test.each([
  ["no press at all", async () => {}],
  [
    "only a cancelled press",
    async () => {
      await click("press")
      await click("cancel")
    },
  ],
])("on the desktop %s starts no new session", async (_name, act_) => {
  await mountListening()
  await act_()
  await wait(20 * MIN)
  expect(newSessions()).toBe(0)
  expect(h.end).not.toHaveBeenCalled()
})

test("in a browser 10 quiet minutes end the session", async () => {
  await mountListening(false)
  await turn()
  await wait(10 * MIN)
  expect(screen.getByTestId("status").textContent).toBe("idle-disconnected")
  expect(h.end).toHaveBeenCalledTimes(1)
  expect(newSessions()).toBe(0)
})

const running = () =>
  reduceEvent(
    initialEvents,
    { v: 1, type: "pc_task", id: "t1", app: "Spotify", goal: "g", state: "running", step: "", steps_done: 0 },
    Date.now(),
  )
const asked = () =>
  reduceEvent(
    initialEvents,
    { v: 1, type: "confirm", action: { id: "c1", tool: "x", summary: "s", details: {}, expires_in_s: 3600 } },
    Date.now(),
  )

test.each([
  ["thinking", () => (h.agentState = "thinking")],
  ["speaking", () => (h.agentState = "speaking")],
  ["waiting for an approval", () => (h.events = asked())],
  ["running a PC task", () => (h.events = running())],
])("while Nano is %s the 10 minutes wait, and count from the end of it", async (_name, busy) => {
  const { rerender } = await mountListening()
  await turn()
  busy()
  await rerender()
  await wait(25 * MIN)
  expect(newSessions()).toBe(0)
  h.agentState = "listening"
  h.events = initialEvents
  await rerender()
  await wait(10 * MIN - 1)
  expect(newSessions()).toBe(0)
  await wait(1)
  expect(newSessions()).toBe(1)
})

test.each([
  [true, { id: "nano-connect" }],
  [false, { id: undefined }],
])("repeated connection failures share one toast on the desktop only (desktop=%s)", async (desktop, id) => {
  h.desktop = desktop
  h.agentState = "listening"
  h.startError = new Error("signal connection failed")
  mount()
  await act(async () => {})
  expect(h.toastError).toHaveBeenCalledWith("Could not connect", expect.objectContaining(id))
})

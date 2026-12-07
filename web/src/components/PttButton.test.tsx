import { afterEach, describe, expect, test, vi } from "vitest"
import { cleanup, fireEvent, render, screen } from "@testing-library/react"
import type { NanoContextValue } from "@/session/NanoSessionProvider"
import { PttButton } from "./PttButton"
import MainPage from "@/pages/MainPage"
import { orbColor } from "./Orb"

let nano: Partial<NanoContextValue> = {}

vi.mock("@/session/NanoSessionProvider", () => ({
  useNano: () => ({ messages: [], events: { entries: [], confirms: {}, cutoff: 0 }, rpc: vi.fn(), ...nano }),
}))
vi.mock("@livekit/components-react", () => ({ useTrackVolume: () => 0 }))
vi.mock("@/components/agent-audio-visualizer-aura", () => ({
  AgentAudioVisualizerAura: () => <div data-testid="aura" />,
}))
vi.mock("@/api/queries", () => ({ useSettings: () => ({ data: { ptt_key: "Ctrl+Space" } }) }))

function fakeController(state = "idle") {
  return {
    press: vi.fn(),
    release: vi.fn(),
    cancel: vi.fn(),
    state,
    subscribe: vi.fn(() => () => {}),
  }
}

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
  nano = {}
})

function renderButton(c = fakeController()) {
  nano = { status: "connected", agentIdentity: "agent" }
  render(<PttButton controller={c as never} disabled={false} hint="hint" />)
  const btn = screen.getByRole("button", { name: /hold to talk/i })
  ;(btn as HTMLElement).setPointerCapture = vi.fn()
  return { c, btn }
}

describe("PttButton", () => {
  test("test_ptt_disabled_without_agent", () => {
    nano = { status: "connected", agentIdentity: undefined, ptt: fakeController() as never }
    render(<MainPage />)
    expect(screen.getByRole("button", { name: /hold to talk/i })).toBeDisabled()
    expect(screen.getByText("Waiting for Nano…")).toBeInTheDocument()
  })

  test("enabled with agent shows combo hint", () => {
    nano = { status: "connected", agentIdentity: "agent", ptt: fakeController() as never }
    render(<MainPage />)
    expect(screen.getByRole("button", { name: /hold to talk/i })).toBeEnabled()
    expect(screen.getByText("or hold Ctrl+Space")).toBeInTheDocument()
  })

  test("disconnected shows reconnect", () => {
    const reconnect = vi.fn()
    nano = { status: "idle-disconnected", reconnect, ptt: fakeController() as never }
    render(<MainPage />)
    expect(screen.getByText(/after 10 min idle/)).toBeInTheDocument()
    fireEvent.click(screen.getByRole("button", { name: "Reconnect" }))
    expect(reconnect).toHaveBeenCalled()
  })

  test("pointer down/up press and release", () => {
    const { c, btn } = renderButton()
    fireEvent.pointerDown(btn)
    expect(btn.setPointerCapture).toHaveBeenCalled()
    expect(c.press).toHaveBeenCalledTimes(1)
    c.state = "holding"
    fireEvent.pointerUp(btn)
    expect(c.release).toHaveBeenCalledTimes(1)
  })

  test("test_pointercancel_releases", () => {
    const { c, btn } = renderButton()
    fireEvent.pointerDown(btn)
    c.state = "holding"
    fireEvent.pointerCancel(btn)
    expect(c.release).toHaveBeenCalledTimes(1)
  })

  test("lostpointercapture releases", () => {
    const { c, btn } = renderButton()
    fireEvent.pointerDown(btn)
    c.state = "holding"
    fireEvent.lostPointerCapture(btn)
    expect(c.release).toHaveBeenCalledTimes(1)
  })

  test("agent leaving mid-hold cancels", () => {
    const c = fakeController("holding")
    nano = { status: "connected", agentIdentity: "agent", ptt: c as never }
    const { rerender } = render(<MainPage />)
    nano = { status: "connected", agentIdentity: undefined, ptt: c as never }
    rerender(<MainPage />)
    expect(c.cancel).toHaveBeenCalledTimes(1)
  })

  test("failed shows error and reconnect", () => {
    const reconnect = vi.fn()
    nano = { status: "failed", reconnect, ptt: fakeController() as never }
    render(<MainPage />)
    expect(screen.getByText("Could not connect to Nano")).toBeInTheDocument()
    fireEvent.click(screen.getByRole("button", { name: "Reconnect" }))
    expect(reconnect).toHaveBeenCalled()
  })

  test("disconnected shows plain Disconnected", () => {
    nano = { status: "disconnected", reconnect: vi.fn(), ptt: fakeController() as never }
    render(<MainPage />)
    expect(screen.getByText("Disconnected")).toBeInTheDocument()
  })

  test("secondary button does not press", () => {
    const { c, btn } = renderButton()
    fireEvent.pointerDown(btn, { button: 2 })
    expect(c.press).not.toHaveBeenCalled()
  })

  test("pointerdown while disabled is a no-op", () => {
    const c = fakeController()
    nano = { status: "connected", agentIdentity: "agent" }
    render(<PttButton controller={c as never} disabled hint="h" />)
    fireEvent.pointerDown(screen.getByRole("button", { name: /hold to talk/i }))
    expect(c.press).not.toHaveBeenCalled()
  })
})

describe("orbColor", () => {
  test("maps states", () => {
    expect(orbColor("listening", false)).toBe("#00e5ff")
    expect(orbColor("thinking", false)).toBe("#8b5cf6")
    expect(orbColor("speaking", false)).toBe("#14b8a6")
    expect(orbColor("idle", false)).toBe("#0a7f8f")
    expect(orbColor("idle", true)).toBe("#00e5ff")
  })
})

test("warming asr shows a hint and keeps the button enabled", () => {
  nano = {
    status: "connected",
    agentIdentity: "agent",
    agentHealth: { asr: { ok: false, detail: "warming", at: 1 } },
    ptt: fakeController() as never,
  }
  render(<MainPage />)
  expect(screen.getByText("Speech recognition is warming up…")).toBeInTheDocument()
  expect(screen.getByRole("button", { name: "Hold to talk" })).toBeEnabled()
  cleanup()
  nano = {
    status: "connected",
    agentIdentity: "agent",
    agentHealth: { asr: { ok: true, detail: "", at: 1 } },
    ptt: fakeController() as never,
  }
  render(<MainPage />)
  expect(screen.queryByText("Speech recognition is warming up…")).toBeNull()
})

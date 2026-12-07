import { render, screen } from "@testing-library/react"
import { afterEach, vi } from "vitest"
import App from "./App"
import { readPref } from "./lib/storage"

vi.mock("@/session/NanoSessionProvider", () => ({
  NanoSessionRoot: ({ children }: { children: React.ReactNode }) => <>{children}</>,
  useNano: () => ({
    status: "connecting",
    agentState: "connecting",
    agentIdentity: undefined,
    pttState: "idle",
    ptt: { state: "idle", press: vi.fn(), release: vi.fn(), cancel: vi.fn(), subscribe: () => () => {} },
    newSession: vi.fn(),
    messages: [],
    events: { entries: [], confirms: {}, cutoff: 0 },
    rpc: vi.fn(),
    agentHealth: {},
  }),
}))
vi.mock("@/api/queries", () => ({
  useHealth: () => ({ data: undefined, dataUpdatedAt: 0, error: null }),
  useSettings: () => ({ data: undefined }),
}))
vi.mock("@livekit/components-react", () => ({ useTrackVolume: () => 0 }))
vi.mock("@/components/agent-audio-visualizer-aura", () => ({
  AgentAudioVisualizerAura: () => <div data-testid="aura" />,
}))

afterEach(() => vi.restoreAllMocks())

test("header shows the product name and nav links", () => {
  render(<App />)
  expect(screen.getByText("Nano (นาโน)")).toBeInTheDocument()
  for (const name of ["Settings", "Connections", "History"])
    expect(screen.getByRole("link", { name })).toBeInTheDocument()
})

test("storage helpers survive a throwing localStorage", () => {
  vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
    throw new Error("denied")
  })
  expect(readPref("nano.audioinput")).toBeNull()
})

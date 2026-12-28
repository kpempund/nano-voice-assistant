import { afterEach, expect, test, vi } from "vitest"
import { cleanup, fireEvent, render, screen } from "@testing-library/react"
import { MemoryRouter } from "react-router"
import { ConnectionsPanel } from "./ConnectionsPanel"
import { ApiError } from "@/api/client"

let health: { data?: unknown; dataUpdatedAt: number; error: unknown } = { dataUpdatedAt: 0, error: null }
let agentHealth: Record<string, unknown> = {}

vi.mock("@/api/queries", () => ({ useHealth: () => health }))
vi.mock("@/session/NanoSessionProvider", () => ({ useNano: () => ({ agentHealth }) }))

afterEach(() => localStorage.clear())

const comp = (ok: boolean, detail = "") => ({ ok, detail })
const allOk = {
  status: "ok",
  components: { livekit: comp(true), agent: comp(true), asr: comp(true), google: comp(true) },
}

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
  health = { dataUpdatedAt: 0, error: null }
  agentHealth = {}
})

const renderPills = () =>
  render(
    <MemoryRouter>
      <ConnectionsPanel />
    </MemoryRouter>,
  )

test("red google pill links to connections", () => {
  health = {
    data: { ...allOk, components: { ...allOk.components, google: comp(false, "token revoked") } },
    dataUpdatedAt: 1,
    error: null,
  }
  renderPills()
  const link = screen.getByRole("link", { name: /Google/ })
  expect(link).toHaveAttribute("href", "/connections")
  expect(link).toHaveTextContent("Sign in")
  expect(link.closest("li")).toHaveAttribute("title", "token revoked")
})

test("does not ask to sign in when the Google service is the one that is down", () => {
  const google = comp(false, "workspace-mcp unreachable: ConnectError")
  health = { data: { ...allOk, components: { ...allOk.components, google } }, dataUpdatedAt: 1, error: null }
  renderPills()
  expect(screen.getByRole("link", { name: "Google: Offline" })).toBeInTheDocument()
})

test("ok pills are not links", () => {
  health = { data: allOk, dataUpdatedAt: 1, error: null }
  renderPills()
  for (const label of ["LiveKit", "Agent", "Speech recognition", "Google"]) expect(screen.getByText(label)).toBeInTheDocument()
  expect(screen.queryByRole("link")).toBeNull()
})

test("unreachable api makes infra pills unknown links", () => {
  health = { dataUpdatedAt: 0, error: new ApiError(0, "network") }
  renderPills()
  const link = screen.getByRole("link", { name: /LiveKit/ })
  expect(link).toHaveTextContent("No signal")
  expect(link.closest("li")).toHaveAttribute("title", "api unreachable")
})

test("warming asr is a warn pill, not a link", () => {
  health = {
    data: { ...allOk, components: { ...allOk.components, asr: comp(false, "warming") } },
    dataUpdatedAt: 1,
    error: null,
  }
  renderPills()
  expect(screen.queryByRole("link", { name: /Speech/ })).toBeNull()
  expect(screen.getByText("Speech recognition").closest("li")).toHaveTextContent("Loading")
})

test("folded panel keeps a one-line summary and stays folded", () => {
  health = {
    data: { ...allOk, components: { ...allOk.components, google: comp(false, "x"), asr: comp(false, "warming") } },
    dataUpdatedAt: 1,
    error: null,
  }
  renderPills()
  fireEvent.click(screen.getByRole("button", { name: "Connections" }))
  expect(screen.getByText("2 of 4 need attention")).toBeInTheDocument()
  cleanup()
  renderPills()
  expect(screen.getByRole("button", { name: /Connections/ })).toHaveAttribute("aria-expanded", "false")
})

test("no PC control row until the agent reports it, and nothing needs attention", () => {
  health = { data: allOk, dataUpdatedAt: 1, error: null }
  renderPills()
  expect(screen.queryByText("PC control")).toBeNull()
  fireEvent.click(screen.getByRole("button", { name: "Connections" }))
  expect(screen.getByText("All connected")).toBeInTheDocument()
})

test("offline PC control says so in plain text, with how to start it", () => {
  health = { data: allOk, dataUpdatedAt: 1, error: null }
  agentHealth = { pc: { ok: false, detail: "offline", at: 1 } }
  renderPills()
  const row = screen.getByText("PC control").closest("li")
  expect(row).toHaveTextContent("Offline")
  expect(row).toHaveAttribute("title", "Start services/pc-control on this PC")
  expect(screen.queryByRole("link")).toBeNull()
  fireEvent.click(screen.getByRole("button", { name: "Connections" }))
  expect(screen.getByText("1 of 5 need attention")).toBeInTheDocument()
})

test("PC control online", () => {
  health = { data: allOk, dataUpdatedAt: 1, error: null }
  agentHealth = { pc: { ok: true, detail: "", at: 1 } }
  renderPills()
  expect(screen.getByText("PC control").closest("li")).toHaveTextContent("Online")
})

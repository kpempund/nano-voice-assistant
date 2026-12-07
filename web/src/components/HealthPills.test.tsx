import { afterEach, expect, test, vi } from "vitest"
import { cleanup, render, screen } from "@testing-library/react"
import { MemoryRouter } from "react-router"
import { HealthPills } from "./HealthPills"
import { ApiError } from "@/api/client"

let health: { data?: unknown; dataUpdatedAt: number; error: unknown } = { dataUpdatedAt: 0, error: null }
let agentHealth: Record<string, unknown> = {}

vi.mock("@/api/queries", () => ({ useHealth: () => health }))
vi.mock("@/session/NanoSessionProvider", () => ({ useNano: () => ({ agentHealth }) }))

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
      <HealthPills />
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
  expect(link).toHaveAttribute("title", "token revoked")
})

test("ok pills are not links", () => {
  health = { data: allOk, dataUpdatedAt: 1, error: null }
  renderPills()
  for (const label of ["LiveKit", "Agent", "ASR", "Google"]) expect(screen.getByText(label)).toBeInTheDocument()
  expect(screen.queryByRole("link")).toBeNull()
})

test("unreachable api makes infra pills unknown links", () => {
  health = { dataUpdatedAt: 0, error: new ApiError(0, "network") }
  renderPills()
  const link = screen.getByRole("link", { name: /LiveKit/ })
  expect(link).toHaveAttribute("title", "api unreachable")
})

test("warming asr is a warn pill, not a link", () => {
  health = {
    data: { ...allOk, components: { ...allOk.components, asr: comp(false, "warming") } },
    dataUpdatedAt: 1,
    error: null,
  }
  renderPills()
  expect(screen.queryByRole("link", { name: /ASR/ })).toBeNull()
  expect(screen.getByText("ASR").closest("span")).toHaveAttribute("title", "warming")
})

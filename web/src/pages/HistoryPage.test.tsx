import { afterEach, expect, test, vi } from "vitest"
import { cleanup, render, screen } from "@testing-library/react"
import { MemoryRouter } from "react-router"
import HistoryPage from "./HistoryPage"

type Q = { data?: unknown; error: unknown; isLoading?: boolean }
let sessions: Q = { error: null }
vi.mock("@/api/queries", () => ({ useSessions: () => sessions }))

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
  sessions = { error: null }
})

const row = (over: object = {}) => ({
  session_id: "s1",
  date: "2026-12-07",
  started_at: "2026-12-07T09:00:00Z",
  ended_at: "2026-12-07T09:01:05Z",
  duration_s: 65,
  turns: 3,
  tools: ["list_events", "search_mail"],
  ...over,
})

const renderPage = () =>
  render(
    <MemoryRouter>
      <HistoryPage />
    </MemoryRouter>,
  )

test("list row links to detail and shows open sessions", () => {
  sessions = { data: [row(), row({ session_id: "s2", duration_s: null, ended_at: null, tools: [] })], error: null }
  renderPage()
  const links = screen.getAllByRole("link")
  expect(links[0].getAttribute("href")).toBe("/history/s1")
  expect(links[1].getAttribute("href")).toBe("/history/s2")
  expect(screen.getByText("1:05")).toBeTruthy()
  expect(screen.getByText("open")).toBeTruthy()
  expect(screen.getByText("list_events, search_mail")).toBeTruthy()
  expect(screen.getByText("–")).toBeTruthy()
})

test("empty list", () => {
  sessions = { data: [], error: null }
  renderPage()
  expect(screen.getByText("No sessions yet")).toBeTruthy()
})

test("unparseable date falls back to raw string", () => {
  sessions = { data: [row({ started_at: "garbage" })], error: null }
  renderPage()
  expect(screen.getByText("garbage")).toBeTruthy()
})

test("api error shows notice", () => {
  sessions = { error: new Error("boom") }
  renderPage()
  expect(screen.getByRole("alert").textContent).toContain("boom")
})

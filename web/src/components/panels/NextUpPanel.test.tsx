import { afterEach, expect, test, vi } from "vitest"
import { cleanup, render, screen } from "@testing-library/react"
import { MemoryRouter } from "react-router"
import { initialEvents, reduceEvent } from "@/agent/timeline"
import { eventDay, eventTime, formatUptime } from "@/lib/format"
import { NextUpPanel } from "./NextUpPanel"

let upcoming: Record<string, unknown> = {}
let events = initialEvents
const refetch = vi.fn()
vi.mock("@/api/queries", () => ({ useUpcoming: () => ({ error: null, refetch, ...upcoming }) }))
vi.mock("@/session/NanoSessionProvider", () => ({ useNano: () => ({ events }) }))

afterEach(() => {
  cleanup()
  events = initialEvents
  refetch.mockClear()
})

const ui = () => (
  <MemoryRouter>
    <NextUpPanel />
  </MemoryRouter>
)

test("lists events", () => {
  upcoming = { data: { status: "ok", items: [{ id: "a", title: "Holiday", start: "2099-12-19", end: "2099-12-20" }] } }
  render(ui())
  expect(screen.getByText("Holiday")).toBeInTheDocument()
  expect(screen.getByText("All day")).toBeInTheDocument()
})

test.each([
  [{ data: { status: "ok", items: [] } }, "Nothing in the next 7 days"],
  [{ data: { status: "signed_out", items: [] } }, "Sign in to Google to see your calendar"],
  [{ data: { status: "unavailable", items: [] } }, "Calendar is not responding"],
  [{ error: new Error("x") }, "Calendar is not responding"],
  [{}, "Loading…"],
])("explains an empty panel %#", (state, text) => {
  upcoming = state
  render(ui())
  expect(screen.getByText(text)).toBeInTheDocument()
})

test("refreshes after Nano changes the calendar", () => {
  upcoming = {}
  const action = { id: "c", tool: "manage_event", summary: "s", details: {}, expires_in_s: 60 }
  events = reduceEvent(initialEvents, { v: 1, type: "confirm", action }, 1)
  const { rerender } = render(ui())
  expect(refetch).not.toHaveBeenCalled()
  events = reduceEvent(events, { v: 1, type: "confirm_update", id: "c", state: "DONE" }, 2)
  rerender(ui())
  expect(refetch).toHaveBeenCalledTimes(1)
})

test("event day and time labels", () => {
  const now = new Date(2026, 11, 18, 22, 0)
  const at = (day: number, h: number) => new Date(2026, 11, day, h).toISOString()
  expect(eventDay(at(18, 23), now)).toBe("Today")
  expect(eventDay(at(19, 0), now)).toBe("Tomorrow")
  expect(eventDay("2026-12-19", now)).toBe("Tomorrow")
  expect(eventDay("2026-12-21", now)).toMatch(/^Mon,? 21 Dec$/)
  expect(eventTime(at(18, 9), now)).toBe("09:00")
  expect(eventTime(at(16, 9), now)).toBe("Now")
  expect(eventTime("2026-12-19")).toBe("All day")
  expect(formatUptime(90061)).toBe("1d 1h")
})

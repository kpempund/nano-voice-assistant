import { afterEach, beforeEach, expect, test, vi } from "vitest"
import { cleanup, render, screen } from "@testing-library/react"
import { EventsCard } from "./EventsCard"

beforeEach(() => {
  vi.stubEnv("TZ", "Asia/Bangkok")
})

afterEach(() => {
  cleanup()
  vi.unstubAllEnvs()
  vi.restoreAllMocks()
})

test("events card formats times and keeps unparseable raw", () => {
  render(
    <EventsCard
      items={[
        { id: "a", title: "Standup", start: "2026-12-18T10:00:00+07:00", end: "2026-12-18T10:30:00+07:00" },
        { id: "b", title: "Mystery", start: "soon", end: "" },
      ]}
    />,
  )
  expect(screen.getByText("10:00–10:30")).toBeInTheDocument()
  expect(screen.getByText("Standup")).toBeInTheDocument()
  expect(screen.getByText("soon")).toBeInTheDocument()
})

test("date-only start shows all day", () => {
  render(<EventsCard items={[{ id: "c", title: "Holiday", start: "2026-12-25", end: "2026-12-26" }]} />)
  expect(screen.getByText("2026-12-25 all day")).toBeInTheDocument()
})

test("missing fields and clamping", () => {
  render(<EventsCard items={[{ id: "d", title: 7 }]} />)
  const t = screen.getByText("7")
  expect(t.className).toContain("line-clamp-2")
  expect(t.className).toContain("break-words")
})

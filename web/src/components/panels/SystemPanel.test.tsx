import { afterEach, expect, test, vi } from "vitest"
import { cleanup, render, screen } from "@testing-library/react"
import { initialEvents, reduceEvent } from "@/agent/timeline"
import { SystemPanel } from "./SystemPanel"

let system: Record<string, unknown> = {}
let events = initialEvents
const settings = { llm_provider: "openai", openai_model: "gpt-6-luna", claude_model: "claude-haiku-5-5" }
vi.mock("@/api/queries", () => ({ useSystem: () => system, useSettings: () => ({ data: settings }) }))
vi.mock("@/session/NanoSessionProvider", () => ({ useNano: () => ({ events }) }))

afterEach(() => {
  cleanup()
  events = initialEvents
  settings.llm_provider = "openai"
})

const data = {
  cpu_pct: 31,
  ram: { used_gb: 4.2, total_gb: 11.3 },
  gpu: { pct: 90, vram_used_gb: 2, vram_total_gb: 6 },
  uptime_s: 8040,
}

test("shows real readings, the last reply time and uptime", () => {
  system = { data, dataUpdatedAt: 1, error: null }
  events = reduceEvent(
    initialEvents,
    { v: 1, type: "latency", asr_ms: 1, llm_ttft_ms: 1, tts_first_ms: 1, total_ms: 1260 },
    1,
  )
  render(<SystemPanel />)
  for (const text of ["31%", "4.2 / 11 GB", "90%", "2 / 6 GB", "1.3 s to first word", "2h 14m"])
    expect(screen.getByText(text)).toBeInTheDocument()
  expect(screen.getByText("GPU").closest(".meter")).toHaveClass("hot")
})

test("leaves out what the machine cannot report", () => {
  system = { data: { ...data, cpu_pct: null, gpu: null }, dataUpdatedAt: 1, error: null }
  render(<SystemPanel />)
  expect(screen.queryByText("CPU")).toBeNull()
  expect(screen.queryByText("VRAM")).toBeNull()
  expect(screen.getByText("RAM")).toBeInTheDocument()
  expect(screen.getByText("–")).toBeInTheDocument()
})

test("says why CPU and RAM are missing", () => {
  system = { data: { ...data, cpu_pct: null, ram: null }, dataUpdatedAt: 1, error: null }
  render(<SystemPanel />)
  expect(screen.getByText(/need host-stats/)).toBeInTheDocument()
})

test("a dead api shows no stale numbers", () => {
  system = { data, dataUpdatedAt: 1, error: new Error("x") }
  render(<SystemPanel />)
  expect(screen.getByText("No readings from the Nano API")).toBeInTheDocument()
  expect(screen.queryByText("31%")).toBeNull()
})

test("names the model chosen in Settings", () => {
  system = { data, dataUpdatedAt: 1, error: null }
  settings.llm_provider = "claude_code"
  render(<SystemPanel />)
  expect(screen.getByText("claude-haiku-5-5")).toBeInTheDocument()
})

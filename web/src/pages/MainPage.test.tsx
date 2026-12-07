import { afterEach, expect, test, vi } from "vitest"
import { cleanup, render, screen } from "@testing-library/react"

let nano: Record<string, unknown> = {}
vi.mock("@/session/NanoSessionProvider", () => ({ useNano: () => nano }))
vi.mock("@/api/queries", () => ({ useSettings: () => ({ data: undefined }) }))
vi.mock("@/components/Orb", () => ({ Orb: () => null }))
vi.mock("@/components/PttButton", () => ({ PttButton: () => null }))
vi.mock("@/components/transcript/TranscriptPanel", () => ({ TranscriptPanel: () => null }))

import MainPage from "./MainPage"

afterEach(cleanup)

const base = { agentState: "idle", pttState: "idle", ptt: {}, reconnect: vi.fn() }

test("mic-blocked failure has its own message", () => {
  nano = { ...base, status: "failed", failure: "mic-blocked" }
  render(<MainPage />)
  expect(screen.getByText(/Microphone blocked/)).toBeTruthy()
  expect(screen.queryByText("Could not connect to Nano")).toBeNull()
})

test("other failures keep the connect message", () => {
  nano = { ...base, status: "failed", failure: "connect" }
  render(<MainPage />)
  expect(screen.getByText("Could not connect to Nano")).toBeTruthy()
})

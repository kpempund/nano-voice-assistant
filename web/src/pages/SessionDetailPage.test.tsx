import { afterEach, expect, test, vi } from "vitest"
import { cleanup, render, screen } from "@testing-library/react"
import { MemoryRouter, Route, Routes } from "react-router"
import SessionDetailPage from "./SessionDetailPage"
import { ApiError } from "@/api/client"

type Q = { data?: unknown; error: unknown; isLoading?: boolean }
let detail: Q = { error: null }
vi.mock("@/api/queries", () => ({ useSessionDetail: () => detail }))

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
  detail = { error: null }
})

const session = {
  v: 1,
  session_id: "s1",
  user_id: "u1",
  started_at: "2026-12-07T09:00:00Z",
  ended_at: "2026-12-07T09:01:05Z",
  config: { asr_latency_ms: 310, mcp: "workspace" },
  turns: [
    {
      idx: 0,
      user: { final: "", interims: 0, cancelled: true },
      tool_calls: [],
      pending_actions: [],
      agent: { text: "", interrupted: false },
      latency_ms: {},
    },
    {
      idx: 1,
      user: { final: "check mail from example.com", interims: 2, cancelled: false },
      tool_calls: [
        { server: "workspace", tool: "search_mail", args: { q: "<b>invoice</b>" }, result_chars: 120, ms: 340 },
      ],
      pending_actions: [{ id: "a1", tool: "send_mail", state: "CANCELLED", decided_by: "user" }],
      agent: { text: "You have one mail.", interrupted: true },
      latency_ms: { asr_ms: 300, llm_ttft_ms: 500, tts_first_ms: 200, total_ms: 1500 },
    },
  ],
}

const renderPage = () =>
  render(
    <MemoryRouter initialEntries={["/history/s1"]}>
      <Routes>
        <Route path="/history/:sessionId" element={<SessionDetailPage />} />
      </Routes>
    </MemoryRouter>,
  )

test("replay shows cancelled turn, tool call and decision", () => {
  detail = { data: session, error: null }
  renderPage()
  expect(screen.getByText("(cancelled)")).toBeTruthy()
  expect(screen.getByText("check mail from example.com")).toBeTruthy()
  expect(screen.getByText("workspace · search_mail · 340 ms · 120 chars")).toBeTruthy()
  expect(screen.getByText("send_mail · CANCELLED · decided by user")).toBeTruthy()
  expect(screen.getByText("interrupted")).toBeTruthy()
  expect(screen.getByText("1:05")).toBeTruthy()
  expect(screen.getByText(/asr_latency_ms 310 · mcp workspace/)).toBeTruthy()
  const pre = document.querySelector("details pre")!
  expect(pre.textContent).toContain("<b>invoice</b>")
  expect(document.querySelector("details b")).toBeNull()
  const rows = screen.getAllByTestId("latency-row")
  expect(rows[1].textContent).toBe("dev: asr 300 · llm 500 · tts 200 = 1.50s")
  expect(rows[0].textContent).toBe("dev: asr – · llm – · tts – = –")
})

test("empty user text and null decided_by", () => {
  const s = structuredClone(session)
  s.turns[1].user.final = ""
  s.turns[1].pending_actions[0].decided_by = null
  detail = { data: s, error: null }
  renderPage()
  expect(screen.getByText("(empty)")).toBeTruthy()
  expect(screen.getByText("send_mail · CANCELLED · decided by –")).toBeTruthy()
})

test("409 and 404 messages", () => {
  detail = { error: new ApiError(409, "unreadable session") }
  renderPage()
  expect(screen.getByText("This session file can't be read")).toBeTruthy()
  expect(screen.getByRole("link", { name: /History/ }).getAttribute("href")).toBe("/history")
  cleanup()
  detail = { error: new ApiError(404, "session not found") }
  renderPage()
  expect(screen.getByText("Session not found")).toBeTruthy()
  expect(screen.getByRole("link", { name: /History/ }).getAttribute("href")).toBe("/history")
})

test("other errors show notice", () => {
  detail = { error: new Error("down") }
  renderPage()
  expect(screen.getByRole("alert").textContent).toContain("down")
})

test("empty config omits the config line", () => {
  detail = { data: { ...session, config: {} }, error: null }
  renderPage()
  expect(screen.queryByText(/asr_latency_ms/)).toBeNull()
  expect(screen.queryByText(/undefined/)).toBeNull()
})

import { afterEach, expect, test, vi } from "vitest"
import { cleanup, render, screen, within } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import ConnectionsPage from "./ConnectionsPage"
import { ApiError } from "@/api/client"

type Q = { data?: unknown; error: unknown; isLoading?: boolean }
let google: Q = { error: null }
let mcp: Q = { error: null }
const disconnect = vi.fn()
const refresh = vi.fn()
let disconnectState: { error: unknown; data?: unknown } = { error: null }
let refreshState: { error: unknown } = { error: null }

vi.mock("@/api/queries", () => ({
  useGoogle: () => google,
  useMcp: () => mcp,
  useDisconnectGoogle: () => ({ mutate: disconnect, isPending: false, ...disconnectState }),
  useRefreshGoogle: () => ({ mutate: refresh, isPending: false, ...refreshState }),
}))

const status = (over: object = {}) => ({
  connected: false,
  email: null,
  consent_url: null,
  detail: "not connected",
  ...over,
})

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
  disconnect.mockReset()
  refresh.mockReset()
  google = { error: null }
  mcp = { error: null }
  disconnectState = { error: null }
  refreshState = { error: null }
})

test("connect link only for accounts.google.com", () => {
  mcp = { data: { servers: [] }, error: null }
  google = { data: status({ consent_url: "https://evil.example.com/x" }), error: null }
  const { unmount } = render(<ConnectionsPage />)
  expect(screen.queryByRole("link", { name: "Connect" })).toBeNull()
  expect(screen.getByText("not connected")).toBeInTheDocument()
  unmount()
  google = { data: status({ consent_url: "https://accounts.google.com/o/oauth2/auth?x=1" }), error: null }
  render(<ConnectionsPage />)
  const link = screen.getByRole("link", { name: "Connect" })
  expect(link).toHaveAttribute("href", "https://accounts.google.com/o/oauth2/auth?x=1")
  expect(link).toHaveAttribute("target", "_blank")
  expect(link).toHaveAttribute("rel", "noopener noreferrer")
})

test("lookalike host is rejected", () => {
  mcp = { data: { servers: [] }, error: null }
  google = { data: status({ consent_url: "https://accounts.google.com.example.com/x" }), error: null }
  render(<ConnectionsPage />)
  expect(screen.queryByRole("link", { name: "Connect" })).toBeNull()
})

test("disconnect asks first and shows the note", async () => {
  mcp = { data: { servers: [] }, error: null }
  google = { data: status({ connected: true, email: "me@example.com" }), error: null }
  const user = userEvent.setup()
  render(<ConnectionsPage />)
  expect(screen.getByText("Connected")).toBeInTheDocument()
  expect(screen.getByText("me@example.com")).toBeInTheDocument()
  expect(screen.queryByText("Revoke it in your Google account too.")).toBeNull()
  await user.click(screen.getByRole("button", { name: "Disconnect" }))
  expect(disconnect).not.toHaveBeenCalled()
  const dialog = screen.getByRole("dialog")
  expect(
    within(dialog).getByText(
      "Remove the local Google sign-in? Nano will lose Gmail and Calendar access until you connect again.",
    ),
  ).toBeInTheDocument()
  await user.click(within(dialog).getByRole("button", { name: "Disconnect" }))
  expect(disconnect).toHaveBeenCalledTimes(1)
  // the api answers: the cache now holds the disconnected status with its note
  google = { data: status({ note: "Revoke it in your Google account too." }), error: null }
  cleanup()
  render(<ConnectionsPage />)
  expect(screen.getByText("Revoke it in your Google account too.")).toBeInTheDocument()
})

test("failed disconnect shows the error", () => {
  mcp = { data: { servers: [] }, error: null }
  google = { data: status({ connected: true, email: "me@example.com" }), error: null }
  disconnectState = { error: new ApiError(500, "disconnect failed") }
  render(<ConnectionsPage />)
  expect(screen.getByText(/disconnect failed/)).toBeInTheDocument()
  expect(screen.getByText("Connected")).toBeInTheDocument()
})

test("failed refresh shows the error", () => {
  mcp = { data: { servers: [] }, error: null }
  google = { data: status(), error: null }
  refreshState = { error: new ApiError(0, "network error") }
  render(<ConnectionsPage />)
  expect(screen.getByText(/network error/)).toBeInTheDocument()
})

test("refresh triggers a refresh", async () => {
  mcp = { data: { servers: [] }, error: null }
  google = { data: status(), error: null }
  render(<ConnectionsPage />)
  await userEvent.setup().click(screen.getByRole("button", { name: "Refresh" }))
  expect(refresh).toHaveBeenCalledTimes(1)
})

test("mcp row shows 10/10 tools and missing list", () => {
  google = { data: status(), error: null }
  mcp = {
    data: {
      servers: [
        { name: "workspace", url: "http://x", ok: true, tools_allowed: 10, tools_available: 10, missing: [], last_error: null },
        { name: "other", url: "http://y", ok: false, tools_allowed: 5, tools_available: 3, missing: ["a_tool", "b_tool"], last_error: "boom" },
      ],
    },
    error: null,
  }
  render(<ConnectionsPage />)
  expect(screen.getByText("workspace")).toBeInTheDocument()
  expect(screen.getByText("10/10 tools")).toBeInTheDocument()
  expect(screen.getByText("a_tool, b_tool")).toBeInTheDocument()
  expect(screen.getByText("boom")).toBeInTheDocument()
})

test("mcp top-level error is an alert", () => {
  google = { data: status(), error: null }
  mcp = { data: { servers: [], error: "mcp down" }, error: null }
  render(<ConnectionsPage />)
  expect(screen.getByRole("alert")).toHaveTextContent("mcp down")
})

test("api error shows message", () => {
  google = { error: new ApiError(0, "network error") }
  mcp = { error: new ApiError(0, "network error") }
  render(<ConnectionsPage />)
  expect(screen.getAllByText("Can't reach the Nano api").length).toBeGreaterThan(0)
  expect(screen.getAllByText(/network error/).length).toBeGreaterThan(0)
})

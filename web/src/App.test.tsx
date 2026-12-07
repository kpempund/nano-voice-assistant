import { render, screen } from "@testing-library/react"
import { afterEach, vi } from "vitest"
import App from "./App"
import { readPref } from "./lib/storage"

vi.mock("@/session/NanoSessionProvider", () => ({
  NanoSessionRoot: ({ children }: { children: React.ReactNode }) => <>{children}</>,
  useNano: () => ({ status: "connecting", agentIdentity: undefined, newSession: vi.fn() }),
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

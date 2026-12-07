import { afterEach, beforeEach, expect, test, vi } from "vitest"
import { cleanup, fireEvent, render, screen } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import SettingsPage from "./SettingsPage"
import { ApiError } from "@/api/client"
import { usePttKeyboard } from "@/components/usePttKeyboard"
import { parseCombo } from "@/ptt/keys"

type Q = { data?: unknown; error: unknown }
let settings: Q
const update = vi.fn()
let updateError: unknown = null
const setActive = vi.fn()

vi.mock("@/api/queries", () => ({
  useSettings: () => settings,
  useUpdateSettings: () => ({ mutate: update, isPending: false, error: updateError }),
}))
vi.mock("@livekit/components-react", () => ({
  useMaybeSessionContext: () => undefined,
  useMediaDeviceSelect: () => ({
    devices: [{ deviceId: "d1", label: "Desk mic", kind: "audioinput" }],
    activeDeviceId: "d1",
    setActiveMediaDevice: setActive,
    className: "",
  }),
}))

beforeEach(() => {
  settings = { data: { ptt_key: "Space", latency_overlay: false, display_name: "Kim" }, error: null }
})
afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
  update.mockReset()
  updateError = null
  setActive.mockReset()
  window.localStorage.clear()
})

test("renders selects, persona and note", () => {
  render(<SettingsPage />)
  expect(screen.getByText("Microphone")).toBeInTheDocument()
  expect(screen.getByText("Speaker")).toBeInTheDocument()
  expect(screen.getByText("Nano (นาโน)")).toBeInTheDocument()
  expect(screen.getByText("kaprao")).toBeInTheDocument()
  expect(screen.getByText("ครับ")).toBeInTheDocument()
  expect(screen.getByText("Used from the next session")).toBeInTheDocument()
})

test("captured combo is saved formatted", () => {
  render(<SettingsPage />)
  const field = screen.getByPlaceholderText("Press a key combination…")
  fireEvent.keyDown(field, { code: "KeyT", ctrlKey: true })
  expect(update).toHaveBeenCalledWith({ ptt_key: "Ctrl+KeyT" })
})

test("modifier-only press is ignored", () => {
  render(<SettingsPage />)
  fireEvent.keyDown(screen.getByPlaceholderText("Press a key combination…"), { code: "ControlLeft", ctrlKey: true })
  expect(update).not.toHaveBeenCalled()
})

test("pressing the current combo in the capture field does not start a turn", () => {
  const press = vi.fn()
  const controller = { state: "idle", press, release: vi.fn(), cancel: vi.fn() }
  function Probe() {
    usePttKeyboard(controller as never, parseCombo("Space"), true)
    return null
  }
  render(
    <>
      <Probe />
      <SettingsPage />
    </>,
  )
  fireEvent.keyDown(screen.getByPlaceholderText("Press a key combination…"), { code: "Space" })
  expect(press).not.toHaveBeenCalled()
  expect(update).toHaveBeenCalledWith({ ptt_key: "Space" })
})

test("display name over 40 chars is not sent", async () => {
  const user = userEvent.setup()
  render(<SettingsPage />)
  const input = screen.getByLabelText("Display name")
  await user.clear(input)
  await user.type(input, "x".repeat(41))
  await user.keyboard("{Enter}")
  expect(update).not.toHaveBeenCalled()
  expect(screen.getByRole("alert")).toHaveTextContent("40")
})

test("display name saved on enter", async () => {
  const user = userEvent.setup()
  render(<SettingsPage />)
  const input = screen.getByLabelText("Display name")
  await user.clear(input)
  await user.type(input, "Pim{Enter}")
  expect(update).toHaveBeenCalledWith({ display_name: "Pim" }, expect.anything())
})

test("latency switch saves", async () => {
  render(<SettingsPage />)
  await userEvent.setup().click(screen.getByRole("switch", { name: "Latency overlay" }))
  expect(update).toHaveBeenCalledWith({ latency_overlay: true })
})

test("api error shows message", () => {
  settings = { error: new ApiError(0, "network error") }
  render(<SettingsPage />)
  expect(screen.getByText("Can't reach the Nano api")).toBeInTheDocument()
  expect(screen.getByText(/network error/)).toBeInTheDocument()
})

test("escape in the capture field does not save", () => {
  render(<SettingsPage />)
  fireEvent.keyDown(screen.getByPlaceholderText("Press a key combination…"), { code: "Escape" })
  expect(update).not.toHaveBeenCalled()
})

test("enter then blur sends the display name once", async () => {
  const user = userEvent.setup()
  render(<SettingsPage />)
  const input = screen.getByLabelText("Display name")
  await user.clear(input)
  await user.type(input, "Pim{Enter}")
  await user.tab()
  expect(update).toHaveBeenCalledTimes(1)
})

test("a failed update shows an error", () => {
  updateError = new ApiError(500, "save failed")
  render(<SettingsPage />)
  expect(screen.getAllByText(/save failed/).length).toBeGreaterThan(0)
})

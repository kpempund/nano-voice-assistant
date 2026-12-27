import { afterEach, beforeEach, expect, test, vi } from "vitest"
import { cleanup, fireEvent, render, screen } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import SettingsPage from "./SettingsPage"
import { ApiError } from "@/api/client"
import { usePttKeyboard } from "@/components/usePttKeyboard"
import { parseCombo } from "@/ptt/keys"

type Q = { data?: unknown; error: unknown }
let settings: Q
const LLM = { particle: "ครับ", tts_provider: "paxa", llm_provider: "openai", openai_model: "gpt-6-luna", claude_model: "claude-haiku-5-5", efforts: { "gpt-6-luna": "none", "claude-haiku-5-5": "high" } }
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
  settings = { data: { ptt_key: "Space", latency_overlay: false, display_name: "Kim", ...LLM }, error: null }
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
  expect(screen.getByRole("combobox", { name: "Particle" })).toHaveTextContent("ครับ")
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

test("the model list follows the provider", () => {
  const { unmount } = render(<SettingsPage />)
  expect(screen.getByRole("combobox", { name: "Provider" })).toHaveTextContent("OpenAI")
  expect(screen.getByRole("combobox", { name: "Model" })).toHaveTextContent("GPT-6 Luna")
  expect(screen.getByRole("combobox", { name: "Effort" })).toHaveTextContent("None")
  unmount()
  settings = { data: { ...(settings.data as object), llm_provider: "claude_code" }, error: null }
  render(<SettingsPage />)
  expect(screen.getByRole("combobox", { name: "Model" })).toHaveTextContent("Haiku 5.5")
  expect(screen.getByRole("combobox", { name: "Effort" })).toHaveTextContent("High")
})

test.each([
  ["Provider", "OpenAI (API key)", { llm_provider: "openai" }],
  ["Model", "Opus 5.6 (slowest)", { claude_model: "claude-opus-5-6" }],
  ["Effort", "Medium", { efforts: { "claude-haiku-5-5": "medium" } }],
])("choosing a %s saves it", async (field, option, patch) => {
  // jsdom lacks what the Radix select uses to open
  Element.prototype.hasPointerCapture ??= () => false
  Element.prototype.scrollIntoView ??= () => {}
  settings = { data: { ...(settings.data as object), llm_provider: "claude_code" }, error: null }
  render(<SettingsPage />)
  screen.getByRole("combobox", { name: field }).focus()
  const user = userEvent.setup()
  await user.keyboard("{Enter}")
  await user.click(screen.getByRole("option", { name: option }))
  expect(update).toHaveBeenCalledWith(patch)
})

test("the persona shows the voice of the chosen engine", () => {
  settings = { data: { ...(settings.data as object), tts_provider: "wayu" }, error: null }
  render(<SettingsPage />)
  expect(screen.getByRole("combobox", { name: "Voice engine" })).toHaveTextContent("Wayu")
  expect(screen.getByText("f_young_warm")).toBeInTheDocument()
})

test("choosing a voice engine saves it", async () => {
  Element.prototype.hasPointerCapture ??= () => false
  Element.prototype.scrollIntoView ??= () => {}
  render(<SettingsPage />)
  screen.getByRole("combobox", { name: "Voice engine" }).focus()
  const user = userEvent.setup()
  await user.keyboard("{Enter}")
  await user.click(screen.getByRole("option", { name: /Wayu/ }))
  expect(update).toHaveBeenCalledWith({ tts_provider: "wayu" })
})

test("choosing the polite particle saves it", async () => {
  Element.prototype.hasPointerCapture ??= () => false
  Element.prototype.scrollIntoView ??= () => {}
  render(<SettingsPage />)
  const field = screen.getByRole("combobox", { name: "Particle" })
  expect(field).toHaveTextContent("ครับ")
  field.focus()
  const user = userEvent.setup()
  await user.keyboard("{Enter}")
  await user.click(screen.getByRole("option", { name: /ค่ะ/ }))
  expect(update).toHaveBeenCalledWith({ particle: "ค่ะ" })
})

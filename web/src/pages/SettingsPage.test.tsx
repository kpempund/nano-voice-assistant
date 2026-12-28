import { afterEach, beforeEach, expect, test, vi } from "vitest"
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import SettingsPage from "./SettingsPage"
import { SettingsDraftProvider } from "@/components/settings/useSettingsDraft"
import { api, ApiError } from "@/api/client"
import { usePttKeyboard } from "@/components/usePttKeyboard"
import { parseCombo } from "@/ptt/keys"

type Q = { data?: unknown; error: unknown }
let settings: Q
const LLM = { stt_provider: "typhoon", stt_boost: [], particle: "ครับ", tts_provider: "paxa", paxa_voice: "kaprao", wayu_voice: "f_young_warm", llm_provider: "openai", openai_model: "gpt-6-luna", claude_model: "claude-haiku-5-5", efforts: { "gpt-6-luna": "none", "claude-haiku-5-5": "high" } }
const update = vi.fn()
const rpc = vi.fn()
const toast = vi.hoisted(() => ({ success: vi.fn(), error: vi.fn() }))
let nano: unknown
let updateError: unknown = null
const setActive = vi.fn()
const call = vi.hoisted(() => vi.fn())
let desktop = false

vi.mock("@/desktop/tauri", () => ({ isDesktop: () => desktop, call }))

vi.mock("@/api/queries", () => ({
  useSettings: () => settings,
  useUpdateSettings: () => ({ mutateAsync: update, isPending: false, error: updateError }),
}))
vi.mock("sonner", () => ({ toast }))
vi.mock("@/session/NanoSessionProvider", () => ({ useMaybeNano: () => nano }))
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
  nano = { status: "connected", agentIdentity: "agent", rpc }
  update.mockResolvedValue({})
  rpc.mockResolvedValue("ok")
  // jsdom lacks what the Radix select uses to open
  Element.prototype.hasPointerCapture ??= () => false
  Element.prototype.scrollIntoView ??= () => {}
  settings = { data: { ptt_key: "Space", latency_overlay: false, display_name: "Kim", ...LLM }, error: null }
})
afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
  update.mockReset()
  rpc.mockReset()
  toast.success.mockReset()
  toast.error.mockReset()
  updateError = null
  setActive.mockReset()
  call.mockReset()
  desktop = false
  window.localStorage.clear()
  vi.unstubAllGlobals()
})

const saveButton = () => screen.getByRole("button", { name: "Save" })
const personaVoice = () => screen.getByText("Voice", { selector: "dt" }).nextElementSibling?.textContent

async function pick(field: string, option: string | RegExp) {
  const user = userEvent.setup()
  screen.getByRole("combobox", { name: field }).focus()
  await user.keyboard("{Enter}")
  await user.click(screen.getByRole("option", { name: option }))
}

/** What one Save sends after the change made by `edit`. */
async function saved(edit: () => unknown) {
  render(<SettingsPage />)
  await edit()
  await userEvent.setup().click(saveButton())
  await waitFor(() => expect(update).toHaveBeenCalledTimes(1))
  return update.mock.calls[0][0]
}

test("renders selects and persona", () => {
  render(<SettingsPage />)
  expect(screen.getByText("Microphone")).toBeInTheDocument()
  expect(screen.getByText("Speaker")).toBeInTheDocument()
  expect(screen.getByText("Nano (นาโน)")).toBeInTheDocument()
  expect(screen.getByRole("combobox", { name: "Voice" })).toHaveTextContent("Kaprao")
  expect(personaVoice()).toBe("Kaprao")
  expect(screen.getByRole("combobox", { name: "Particle" })).toHaveTextContent("ครับ")
  expect(screen.getByRole("combobox", { name: "Engine" })).toHaveTextContent("Typhoon")
  expect(saveButton()).toBeDisabled()
  expect(screen.getByText("All changes saved")).toBeInTheDocument()
})

test("nothing is sent until Save, then one request and apply_settings", async () => {
  render(<SettingsPage />)
  const user = userEvent.setup()
  await pick("Particle", /ค่ะ/)
  await user.click(screen.getByRole("switch", { name: "Latency overlay" }))
  expect(update).not.toHaveBeenCalled()
  expect(screen.getByText("Unsaved changes")).toBeInTheDocument()
  await user.click(saveButton())
  await waitFor(() => expect(toast.success).toHaveBeenCalledWith("Saved and in use now."))
  expect(update.mock.calls).toEqual([[{ particle: "ค่ะ", latency_overlay: true }]])
  expect(rpc).toHaveBeenCalledWith("apply_settings", "", 5000)
  expect(saveButton()).toBeDisabled()
})

test("Save is disabled after a change is put back", async () => {
  render(<SettingsPage />)
  const user = userEvent.setup()
  const toggle = screen.getByRole("switch", { name: "Latency overlay" })
  await user.click(toggle)
  expect(saveButton()).toBeEnabled()
  await user.click(toggle)
  expect(saveButton()).toBeDisabled()
})

test("a display name over 40 characters cannot be saved", async () => {
  render(<SettingsPage />)
  const user = userEvent.setup()
  await user.type(screen.getByLabelText("Display name"), "x".repeat(41))
  expect(saveButton()).toBeDisabled()
  expect(screen.getByRole("alert")).toHaveTextContent("40")
})

test("the display name is trimmed when saved", async () => {
  expect(
    await saved(async () => {
      const input = screen.getByLabelText("Display name")
      const user = userEvent.setup()
      await user.clear(input)
      await user.type(input, "Pim Jai ")
    }),
  ).toEqual({ display_name: "Pim Jai" })
})

test("a captured key combination is saved formatted", async () => {
  const field = () => screen.getByPlaceholderText("Press a key combination…")
  expect(await saved(() => fireEvent.keyDown(field(), { code: "KeyT", ctrlKey: true }))).toEqual({ ptt_key: "Ctrl+KeyT" })
})

test.each(["ControlLeft", "Escape"])("%s in the capture field changes nothing", (code) => {
  render(<SettingsPage />)
  fireEvent.keyDown(screen.getByPlaceholderText("Press a key combination…"), { code, ctrlKey: code === "ControlLeft" })
  expect(saveButton()).toBeDisabled()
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
})

test("api error shows message", () => {
  settings = { error: new ApiError(0, "network error") }
  render(<SettingsPage />)
  expect(screen.getByText("Can't reach the Nano api")).toBeInTheDocument()
  expect(screen.getByText(/network error/)).toBeInTheDocument()
})

test("a failed save keeps the draft and does not call the agent", async () => {
  update.mockRejectedValue(new ApiError(500, "save failed"))
  updateError = new ApiError(500, "save failed")
  await saved(() => userEvent.setup().click(screen.getByRole("switch", { name: "Latency overlay" })))
  expect(screen.getByText(/save failed/)).toBeInTheDocument()
  expect(saveButton()).toBeEnabled()
  expect(rpc).not.toHaveBeenCalled()
})

const toggleLatency = () => userEvent.setup().click(screen.getByRole("switch", { name: "Latency overlay" }))

test.each([
  ["a reply is under way", () => rpc.mockResolvedValue("later"), "Saved. Nano switches after this reply."],
  ["Nano is not connected", () => (nano = { status: "idle-disconnected", rpc }), "Saved. Nano uses it when it connects."],
  ["the agent has not joined", () => (nano = { status: "connected", rpc }), "Saved. Nano uses it when it connects."],
  [
    "the recognizer is not installed",
    () => rpc.mockResolvedValue("no_model"),
    "Saved, but that speech recognizer isn't installed, so Nano keeps the old one. See services/asr/README.md.",
  ],
])("the message says so when %s", async (_name, arrange, message) => {
  arrange()
  await saved(toggleLatency)
  await waitFor(() => expect([...toast.success.mock.calls, ...toast.error.mock.calls]).toEqual([[message]]))
})

test.each([
  [false, "Saved. Wayu is still starting: Nano has a voice again in about half a minute."],
  [true, "Saved and in use now."],
])("choosing Wayu on the desktop says whether it can speak yet: %s", async (ok, message) => {
  desktop = true
  call.mockResolvedValue(undefined)
  const health = { components: { voice: { ok, detail: "" } } }
  vi.spyOn(api, "health").mockResolvedValue(health as unknown as Awaited<ReturnType<typeof api.health>>)
  await saved(() => pick("Voice engine", /Wayu/))
  await waitFor(() => expect(toast.success.mock.calls).toEqual([[message]]))
})

test("an agent that does not answer is reported", async () => {
  rpc.mockRejectedValue(new Error("timeout"))
  await saved(toggleLatency)
  await waitFor(() => expect(toast.error).toHaveBeenCalledWith("Saved, but Nano didn't take it. Press New session."))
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
  settings = { data: { ...(settings.data as object), llm_provider: "claude_code" }, error: null }
  expect(await saved(() => pick(field, option))).toEqual(patch)
})

test("the persona and the voice list follow the chosen engine and voice", async () => {
  render(<SettingsPage />)
  await pick("Voice engine", /Wayu/)
  expect(personaVoice()).toBe("Female, young, warm")
  await pick("Voice", "Male, mid, warm")
  expect(personaVoice()).toBe("Male, mid, warm")
})

test("a female voice brings ค่ะ with it", async () => {
  expect(await saved(() => pick("Voice", "Nom Yen"))).toEqual({ paxa_voice: "nomyen", particle: "ค่ะ" })
})

test.each([
  ["f_young_warm", { tts_provider: "wayu", particle: "ค่ะ" }],
  ["m_mid_warm", { tts_provider: "wayu" }],
])("switching to Wayu with %s remembered sets its particle", async (wayu_voice, patch) => {
  settings = { data: { ...(settings.data as object), wayu_voice }, error: null }
  expect(await saved(() => pick("Voice engine", /Wayu/))).toEqual(patch)
})

test("the particle can be set back by hand after choosing a voice", async () => {
  expect(
    await saved(async () => {
      await pick("Voice", "Nom Yen")
      await pick("Particle", /ครับ/)
    }),
  ).toEqual({ paxa_voice: "nomyen" })
})

/** Stands in for the browser's audio element, which jsdom cannot play. */
function fakeAudio() {
  const made: { play: ReturnType<typeof vi.fn>; pause: ReturnType<typeof vi.fn>; setSinkId: ReturnType<typeof vi.fn> }[] = []
  vi.stubGlobal(
    "Audio",
    vi.fn(function () {
      const audio = { play: vi.fn(async () => {}), pause: vi.fn(), setSinkId: vi.fn(async () => {}) }
      made.push(audio)
      return audio
    }),
  )
  URL.createObjectURL = vi.fn(() => "blob:sample")
  URL.revokeObjectURL = vi.fn()
  return made
}

const listen = () => screen.getByRole("button", { name: /Listen|Loading/ })

test("Listen plays one sample on the chosen speaker, and waits for it before another", async () => {
  const made = fakeAudio()
  window.localStorage.setItem("nano.audiooutput", "desk")
  let deliver!: (audio: Blob) => void
  const preview = vi.spyOn(api, "previewVoice").mockReturnValue(new Promise((resolve) => (deliver = resolve)))
  render(<SettingsPage />)
  const user = userEvent.setup()
  await user.click(listen())
  expect(listen()).toBeDisabled()
  await user.click(listen())
  expect(preview.mock.calls).toEqual([["paxa", "kaprao"]])
  deliver(new Blob(["RIFF"]))
  await waitFor(() => expect(made[0]?.play).toHaveBeenCalled())
  expect(made[0].setSinkId).toHaveBeenCalledWith("desk")
  expect(listen()).toBeEnabled()
  expect(saveButton()).toBeDisabled() // listening changes no setting
})

test("Listen says why there is no sample", async () => {
  vi.spyOn(api, "previewVoice").mockRejectedValue(new ApiError(502, "Paxa refused the sample: insufficient_credits"))
  render(<SettingsPage />)
  await userEvent.setup().click(listen())
  expect(await screen.findByRole("alert")).toHaveTextContent("insufficient_credits")
  expect(listen()).toBeEnabled()
})

test("a sample still loading is not played after another voice is chosen", async () => {
  const made = fakeAudio()
  let deliver!: (audio: Blob) => void
  vi.spyOn(api, "previewVoice").mockReturnValue(new Promise((resolve) => (deliver = resolve)))
  render(<SettingsPage />)
  await userEvent.setup().click(listen())
  await pick("Voice", "Nom Yen")
  expect(listen()).toBeEnabled()
  deliver(new Blob(["RIFF"]))
  await new Promise((resolve) => setTimeout(resolve))
  expect(made).toEqual([])
})

test("boost words show only for PoopeyASR, one per line", async () => {
  expect(
    await saved(async () => {
      expect(screen.queryByLabelText("Boost words")).not.toBeInTheDocument()
      await pick("Engine", /PoopeyASR/)
      await userEvent.setup().type(screen.getByLabelText("Boost words"), " ภูมิ {Enter}{Enter} spotify {Enter}")
    }),
  ).toEqual({ stt_provider: "poopeyasr", stt_boost: ["ภูมิ", "spotify"] })
})

test("unsaved changes survive the page being mounted again", async () => {
  const page = (key: string) => (
    <SettingsDraftProvider>
      <SettingsPage key={key} />
    </SettingsDraftProvider>
  )
  const { rerender } = render(page("first"))
  await toggleLatency()
  rerender(page("second")) // a reconnect, or coming back from another page
  expect(screen.getByRole("switch", { name: "Latency overlay" })).toHaveAttribute("aria-checked", "true")
  expect(screen.getByText("Unsaved changes")).toBeInTheDocument()
})

const captureF9 = () => fireEvent.keyDown(screen.getByPlaceholderText("Press a key combination…"), { code: "F9" })
const note = "Works in every app. While Nano runs, other apps do not receive this key."

test("only the desktop says the key works in every app", () => {
  const { unmount } = render(<SettingsPage />)
  expect(screen.queryByText(note)).not.toBeInTheDocument()
  unmount()
  desktop = true
  render(<SettingsPage />)
  expect(screen.getByText(note)).toBeInTheDocument()
})

test("in a browser Save registers no key", async () => {
  await saved(captureF9)
  expect(call).not.toHaveBeenCalled()
})

test("on the desktop the new key is registered before it is saved", async () => {
  desktop = true
  call.mockResolvedValue(undefined)
  await saved(captureF9)
  expect(call.mock.calls).toEqual([["set_hotkey", { combo: "F9" }]])
  expect(call.mock.invocationCallOrder[0]).toBeLessThan(update.mock.invocationCallOrder[0])
})

test("a key that cannot be registered is not saved", async () => {
  desktop = true
  call.mockRejectedValue("F9 is already used by another program")
  render(<SettingsPage />)
  captureF9()
  await userEvent.setup().click(saveButton())
  expect(await screen.findByRole("alert")).toHaveTextContent("F9 is already used by another program")
  expect(update).not.toHaveBeenCalled()
  expect(screen.getByText("Unsaved changes")).toBeInTheDocument()
  expect(screen.getByPlaceholderText("Press a key combination…")).toHaveValue("F9")
})

test("the old key is registered again when the save fails", async () => {
  desktop = true
  call.mockResolvedValue(undefined)
  update.mockRejectedValue(new ApiError(500, "save failed"))
  await saved(captureF9)
  await waitFor(() =>
    expect(call.mock.calls).toEqual([
      ["set_hotkey", { combo: "F9" }],
      ["set_hotkey", { combo: "Space" }],
    ]),
  )
})

test("Save cannot be pressed again while the key is being registered", async () => {
  desktop = true
  let registered = () => {}
  call.mockReturnValue(new Promise<void>((done) => (registered = done)))
  render(<SettingsPage />)
  captureF9()
  await userEvent.setup().click(saveButton())
  expect(saveButton()).toBeDisabled()
  await userEvent.setup().click(saveButton())
  registered()
  await waitFor(() => expect(update).toHaveBeenCalledTimes(1))
  expect(call).toHaveBeenCalledTimes(1)
})

test("the key error goes as soon as another key is chosen", async () => {
  desktop = true
  call.mockRejectedValue("F9 is already used by another program")
  render(<SettingsPage />)
  captureF9()
  await userEvent.setup().click(saveButton())
  await screen.findByRole("alert")
  fireEvent.keyDown(screen.getByPlaceholderText("Press a key combination…"), { code: "F8" })
  expect(screen.queryByRole("alert")).not.toBeInTheDocument()
})

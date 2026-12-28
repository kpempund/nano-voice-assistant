import { afterEach, beforeEach, expect, test, vi } from "vitest"
import { cleanup, render } from "@testing-library/react"
import { LocalVoice } from "./LocalVoice"

const h = vi.hoisted(() => ({
  desktop: true,
  saved: undefined as string | undefined,
  draft: {} as Record<string, string>,
  call: vi.fn(async (_cmd: string, _args?: unknown) => {}),
}))
vi.mock("@/desktop/tauri", () => ({ isDesktop: () => h.desktop, call: h.call }))
vi.mock("@/api/queries", () => ({ useSettings: () => ({ data: h.saved && { tts_provider: h.saved } }) }))
vi.mock("@/components/settings/useSettingsDraft", () => ({ useSettingsDraft: () => [h.draft, () => {}] }))

beforeEach(() => {
  h.desktop = true
  h.saved = undefined
  h.draft = {}
  h.call.mockClear()
})
afterEach(cleanup)

const asked = () => h.call.mock.calls.map(([, args]) => (args as { on: boolean }).on)

test("Wayu runs while it is chosen, saved or not", () => {
  const { rerender } = render(<LocalVoice />)
  const show = () => rerender(<LocalVoice />)
  expect(asked()).toEqual([]) // the settings are not known yet
  h.saved = "paxa"
  show()
  h.draft = { tts_provider: "wayu" }
  show()
  h.saved = "wayu"
  h.draft = {}
  show()
  h.draft = { tts_provider: "paxa" } // not saved: Nano still speaks with Wayu
  show()
  expect(asked()).toEqual([false, true])
  h.saved = "paxa"
  h.draft = {}
  show()
  expect(asked()).toEqual([false, true, false])
  expect(h.call.mock.calls[0][0]).toBe("use_local_voice")
})

test("in a browser it does nothing", () => {
  h.desktop = false
  h.saved = "wayu"
  render(<LocalVoice />)
  expect(h.call).not.toHaveBeenCalled()
})

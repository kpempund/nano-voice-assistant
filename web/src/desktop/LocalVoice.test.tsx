import { afterEach, beforeEach, expect, test, vi } from "vitest"
import { act, cleanup, render } from "@testing-library/react"
import { LocalVoice } from "./LocalVoice"

const h = vi.hoisted(() => ({
  desktop: true,
  saved: undefined as string | undefined,
  draft: {} as Record<string, string>,
  agentIdentity: undefined as string | undefined,
  rpc: vi.fn(async (..._args: unknown[]) => "ok"),
  call: vi.fn(async (_cmd: string, _args?: unknown) => {}),
}))
vi.mock("@/desktop/tauri", () => ({ isDesktop: () => h.desktop, call: h.call }))
vi.mock("@/session/NanoSessionProvider", () => ({ useNano: () => ({ agentIdentity: h.agentIdentity, rpc: h.rpc }) }))
vi.mock("@/api/queries", () => ({ useSettings: () => ({ data: h.saved && { tts_provider: h.saved } }) }))
vi.mock("@/components/settings/useSettingsDraft", () => ({ useSettingsDraft: () => [h.draft, () => {}] }))

beforeEach(() => {
  h.desktop = true
  h.saved = undefined
  h.draft = {}
  h.agentIdentity = undefined
  h.call.mockClear()
  h.rpc.mockReset().mockResolvedValue("ok")
})
afterEach(() => {
  cleanup()
  vi.useRealTimers()
})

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

test("Wayu is stopped only when Nano speaks with the other voice", async () => {
  vi.useFakeTimers()
  h.agentIdentity = "agent"
  h.saved = "wayu"
  const { rerender } = render(<LocalVoice />)
  expect(h.rpc).not.toHaveBeenCalled()
  h.rpc.mockResolvedValueOnce("later").mockRejectedValueOnce(new Error("timeout"))
  h.saved = "paxa"
  rerender(<LocalVoice />)
  const pass = (ms: number) => act(() => vi.advanceTimersByTimeAsync(ms))
  await pass(0) // it is in the middle of a reply
  await pass(1000) // and now it does not answer
  expect(asked()).toEqual([true])
  await pass(1000)
  expect(asked()).toEqual([true, false])
  expect(h.rpc.mock.calls).toEqual(Array(3).fill(["apply_settings", "", 5000]))
})

test("choosing Wayu again while it waits to stop keeps it", async () => {
  vi.useFakeTimers()
  h.agentIdentity = "agent"
  h.saved = "wayu"
  const { rerender } = render(<LocalVoice />)
  h.rpc.mockResolvedValue("later")
  h.saved = "paxa"
  rerender(<LocalVoice />)
  await act(() => vi.advanceTimersByTimeAsync(500))
  h.saved = "wayu"
  rerender(<LocalVoice />)
  await act(() => vi.advanceTimersByTimeAsync(5000))
  expect(asked()).not.toContain(false)
})

test("in a browser it does nothing", () => {
  h.desktop = false
  h.saved = "wayu"
  render(<LocalVoice />)
  expect(h.call).not.toHaveBeenCalled()
})

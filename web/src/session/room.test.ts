import { afterEach, expect, test, vi } from "vitest"
import { applyStoredOutput } from "./room"

afterEach(() => {
  window.localStorage.clear()
  vi.restoreAllMocks()
})

test("stored id is applied", async () => {
  window.localStorage.setItem("nano.audiooutput", "spk1")
  const switchActiveDevice = vi.fn().mockResolvedValue(true)
  await applyStoredOutput({ switchActiveDevice })
  expect(switchActiveDevice).toHaveBeenCalledWith("audiooutput", "spk1")
})

test("no stored id makes no call", async () => {
  const switchActiveDevice = vi.fn()
  await applyStoredOutput({ switchActiveDevice })
  expect(switchActiveDevice).not.toHaveBeenCalled()
})

test("a rejection does not throw", async () => {
  window.localStorage.setItem("nano.audiooutput", "gone")
  vi.spyOn(console, "warn").mockImplementation(() => {})
  const switchActiveDevice = vi.fn().mockRejectedValue(new Error("no device"))
  await expect(applyStoredOutput({ switchActiveDevice })).resolves.toBeUndefined()
})

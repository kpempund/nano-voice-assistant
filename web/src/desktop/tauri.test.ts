import { beforeEach, describe, expect, test, vi } from "vitest"

const off = vi.fn()
const listenMock = vi.fn()
const emitMock = vi.hoisted(() => vi.fn())
vi.mock("@tauri-apps/api/event", () => ({ emitTo: emitMock }))
vi.mock("@tauri-apps/api/webviewWindow", () => ({
  getCurrentWebviewWindow: () => ({ listen: listenMock }),
}))

import { emitTo, isDesktop, listen } from "./tauri"

beforeEach(() => {
  off.mockClear()
  listenMock.mockReset().mockResolvedValue(off)
})

test("a normal browser is not the desktop app", () => {
  expect(isDesktop()).toBe(false)
})

describe("listen", () => {
  test("hands the payload to the listener", () => {
    const fn = vi.fn()
    listen("e", fn)
    listenMock.mock.calls[0][1]({ payload: 1 })
    expect(fn).toHaveBeenCalledWith(1)
  })

  test("stopping before Tauri has answered still unlistens", async () => {
    const fn = vi.fn()
    listen("e", fn)()
    listenMock.mock.calls[0][1]({ payload: 1 })
    await vi.waitFor(() => expect(off).toHaveBeenCalledOnce())
    expect(fn).not.toHaveBeenCalled()
  })
})

test("a failure to listen or emit is logged by event name, without the payload", async () => {
  const log = vi.spyOn(console, "error").mockImplementation(() => {})
  listenMock.mockRejectedValue("denied")
  emitMock.mockRejectedValue("denied")
  listen("in", vi.fn())()
  emitTo("popup", "out", "private words")
  await vi.waitFor(() => expect(log).toHaveBeenCalledTimes(2))
  expect(log.mock.calls).toEqual([
    ["could not listen for in", "denied"],
    ["could not emit out", "denied"],
  ])
  log.mockRestore()
})

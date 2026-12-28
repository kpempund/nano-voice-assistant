import { beforeEach, describe, expect, test, vi } from "vitest"

const off = vi.fn()
const listenMock = vi.fn()
vi.mock("@tauri-apps/api/webviewWindow", () => ({
  getCurrentWebviewWindow: () => ({ listen: listenMock }),
}))

import { isDesktop, listen } from "./tauri"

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

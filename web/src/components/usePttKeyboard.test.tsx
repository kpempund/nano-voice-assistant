import { afterEach, describe, expect, test, vi } from "vitest"
import { cleanup, fireEvent, render } from "@testing-library/react"
import { parseCombo } from "@/ptt/keys"
import { usePttKeyboard } from "./usePttKeyboard"

function fakeController(state = "idle") {
  return { press: vi.fn(), release: vi.fn(), cancel: vi.fn(), state }
}

function Harness({ c, enabled = true }: { c: ReturnType<typeof fakeController>; enabled?: boolean }) {
  usePttKeyboard(c as never, parseCombo("Ctrl+Space"), enabled)
  return <input data-testid="field" />
}

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

const press = { code: "Space", ctrlKey: true }

describe("usePttKeyboard", () => {
  test("Ctrl+Space presses, keyup Space releases", () => {
    const c = fakeController()
    render(<Harness c={c} />)
    fireEvent.keyDown(window, press)
    expect(c.press).toHaveBeenCalledTimes(1)
    c.state = "holding"
    fireEvent.keyUp(window, { code: "Space" })
    expect(c.release).toHaveBeenCalledTimes(1)
  })

  test("keyup release ignored when not holding", () => {
    const c = fakeController()
    render(<Harness c={c} />)
    fireEvent.keyUp(window, { code: "Space" })
    expect(c.release).not.toHaveBeenCalled()
  })

  test("combo typed in an input does nothing", () => {
    const c = fakeController()
    const { getByTestId } = render(<Harness c={c} />)
    fireEvent.keyDown(getByTestId("field"), press)
    expect(c.press).not.toHaveBeenCalled()
  })

  test("disabled does nothing", () => {
    const c = fakeController()
    render(<Harness c={c} enabled={false} />)
    fireEvent.keyDown(window, press)
    expect(c.press).not.toHaveBeenCalled()
  })

  test("Escape while holding cancels", () => {
    const c = fakeController("holding")
    render(<Harness c={c} />)
    fireEvent.keyDown(window, { code: "Escape", key: "Escape" })
    expect(c.cancel).toHaveBeenCalledTimes(1)
  })

  test("Escape while idle does nothing", () => {
    const c = fakeController()
    render(<Harness c={c} />)
    fireEvent.keyDown(window, { code: "Escape", key: "Escape" })
    expect(c.cancel).not.toHaveBeenCalled()
  })

  test("test_blur_while_holding_releases", () => {
    const c = fakeController("holding")
    render(<Harness c={c} />)
    fireEvent.blur(window)
    expect(c.release).toHaveBeenCalledTimes(1)
  })

  test("hidden tab while holding releases", () => {
    const c = fakeController("holding")
    render(<Harness c={c} />)
    vi.spyOn(document, "visibilityState", "get").mockReturnValue("hidden")
    fireEvent(document, new Event("visibilitychange"))
    expect(c.release).toHaveBeenCalledTimes(1)
  })

  test("release paths work while disabled", () => {
    const c = fakeController("holding")
    render(<Harness c={c} enabled={false} />)
    fireEvent.keyUp(window, { code: "Space" })
    fireEvent.blur(window)
    expect(c.release).toHaveBeenCalledTimes(2)
  })

  test("enabled dropping while holding cancels", () => {
    const c = fakeController("holding")
    const { rerender } = render(<Harness c={c} />)
    expect(c.cancel).not.toHaveBeenCalled()
    rerender(<Harness c={c} enabled={false} />)
    expect(c.cancel).toHaveBeenCalledTimes(1)
  })

  test("unmounting while holding cancels", () => {
    const c = fakeController("holding")
    const { unmount } = render(<Harness c={c} />)
    expect(c.cancel).not.toHaveBeenCalled()
    unmount()
    expect(c.cancel).toHaveBeenCalledTimes(1)
  })

  test("unmounting while idle does nothing", () => {
    const c = fakeController()
    const { unmount } = render(<Harness c={c} />)
    unmount()
    expect(c.cancel).not.toHaveBeenCalled()
  })
})

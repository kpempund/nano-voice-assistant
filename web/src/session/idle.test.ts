import { vi } from "vitest"
import { IDLE_TIMEOUT_MS, IdleTimer } from "./idle"

afterEach(() => vi.useRealTimers())

test("idle timer fires after 10 min without touch and touch resets it", () => {
  vi.useFakeTimers()
  const onIdle = vi.fn()
  const t = new IdleTimer(IDLE_TIMEOUT_MS, onIdle)
  vi.advanceTimersByTime(599_999)
  expect(onIdle).not.toHaveBeenCalled()
  t.touch()
  vi.advanceTimersByTime(599_999)
  expect(onIdle).not.toHaveBeenCalled()
  vi.advanceTimersByTime(1)
  expect(onIdle).toHaveBeenCalledTimes(1)
  vi.advanceTimersByTime(IDLE_TIMEOUT_MS * 2)
  expect(onIdle).toHaveBeenCalledTimes(1)
})

test("dispose cancels the timer", () => {
  vi.useFakeTimers()
  const onIdle = vi.fn()
  const t = new IdleTimer(1000, onIdle)
  t.dispose()
  t.touch()
  vi.advanceTimersByTime(5000)
  expect(onIdle).not.toHaveBeenCalled()
})

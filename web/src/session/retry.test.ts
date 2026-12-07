import { expect, test } from "vitest"
import { ConnectionState } from "livekit-client"
import { RetryBudget, shouldAutoRetry } from "./retry"

test("budget allows exactly one retry until reset", () => {
  const b = new RetryBudget()
  expect(b.available).toBe(true)
  expect(b.consume()).toBe(true)
  expect(b.available).toBe(false)
  expect(b.consume()).toBe(false)
  b.reset()
  expect(b.consume()).toBe(true)
})

test("retries only a failed agent in a live room with budget left", () => {
  const b = new RetryBudget()
  expect(shouldAutoRetry("failed", ConnectionState.Connected, b)).toBe(true)
  expect(shouldAutoRetry("failed", ConnectionState.Connecting, b)).toBe(true)
  expect(shouldAutoRetry("failed", ConnectionState.Disconnected, b)).toBe(false)
  expect(shouldAutoRetry("listening", ConnectionState.Connected, b)).toBe(false)
  b.consume()
  expect(shouldAutoRetry("failed", ConnectionState.Connected, b)).toBe(false)
})

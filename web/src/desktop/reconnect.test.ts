import { expect, test } from "vitest"
import { reconnectDelay } from "./reconnect"

test("the waits grow, then stay at 30 s", () => {
  expect([0, 1, 2, 3, 9].map(reconnectDelay)).toEqual([2000, 5000, 15000, 30000, 30000])
})

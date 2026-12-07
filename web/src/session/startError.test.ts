import { expect, test } from "vitest"
import { isMicPermissionError } from "./startError"

test("detects mic permission failures", () => {
  expect(isMicPermissionError(new DOMException("denied", "NotAllowedError"))).toBe(true)
  expect(isMicPermissionError(Object.assign(new Error("x"), { name: "PermissionDeniedError" }))).toBe(true)
  expect(isMicPermissionError(new Error("Permission denied"))).toBe(true)
})

test("other failures are not mic permission errors", () => {
  expect(isMicPermissionError(new Error("could not establish signal connection"))).toBe(false)
  expect(isMicPermissionError(new DOMException("x", "NotFoundError"))).toBe(false)
  expect(isMicPermissionError(null)).toBe(false)
  expect(isMicPermissionError("NotAllowedError")).toBe(false)
})

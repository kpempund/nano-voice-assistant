import { expect, test } from "vitest"
import { errorText } from "./errors"

test("errorText maps known codes and falls back with the code", () => {
  expect(errorText("stt_error")).toBe("Speech recognition failed")
  expect(errorText("llm_error")).toBe("Nano couldn't produce a reply")
  expect(errorText("tts_error")).toBe("Speech output failed")
  expect(errorText("tts_rate_limited")).toBe("Paxa rate limit reached. Try again in a moment")
  expect(errorText("stt_unavailable")).toMatch("isn't installed")
  expect(errorText("apply_failed")).toMatch("New session")
  expect(errorText("boom")).toBe("Something went wrong (boom)")
  expect(errorText("constructor")).toBe("Something went wrong (constructor)")
})

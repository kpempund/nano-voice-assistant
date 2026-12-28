import { expect, test } from "vitest"
import type { Settings } from "@/api/types"
import { draftError, editDraft } from "./draft"

const saved = { particle: "ครับ", stt_boost: ["ภูมิ"], efforts: { a: "low", b: "low" } } as unknown as Settings

test("putting a value back empties the draft", () => {
  const changed = editDraft(saved, {}, { particle: "ค่ะ", stt_boost: [] })
  expect(changed).toEqual({ particle: "ค่ะ", stt_boost: [] })
  expect(editDraft(saved, changed, { particle: "ครับ", stt_boost: ["ภูมิ"] })).toEqual({})
})

test("efforts are kept and reverted per model", () => {
  const two = editDraft(saved, editDraft(saved, {}, { efforts: { a: "high" } }), { efforts: { b: "max" } })
  expect(two).toEqual({ efforts: { a: "high", b: "max" } })
  expect(editDraft(saved, two, { efforts: { a: "low" } })).toEqual({ efforts: { b: "max" } })
  expect(editDraft(saved, two, { efforts: { a: "low", b: "low" } })).toEqual({})
})

test("limits are reported before saving", () => {
  expect(draftError({})).toBeNull()
  expect(draftError({ display_name: ` ${"x".repeat(40)} ` })).toBeNull()
  expect(draftError({ display_name: "x".repeat(41) })).toMatch("40")
  expect(draftError({ stt_boost: ["x".repeat(51)] })).toMatch("50 characters")
  expect(draftError({ stt_boost: Array(51).fill("a") })).toMatch("50 words")
})

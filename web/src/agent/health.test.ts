import { expect, test } from "vitest"
import { mergeHealth } from "./health"

const ok = { ok: true, detail: "" }

test("newer agent event overrides api for asr", () => {
  const r = mergeHealth(
    { data: { components: { asr: ok } }, fetchedAt: 10, unreachable: false },
    { asr: { ok: false, detail: "429", at: 20 } },
  )
  expect(r.asr).toEqual({ status: "down", detail: "429" })
})

test("newer api result overrides agent event", () => {
  const r = mergeHealth(
    { data: { components: { asr: ok } }, fetchedAt: 30, unreachable: false },
    { asr: { ok: false, detail: "429", at: 20 } },
  )
  expect(r.asr.status).toBe("ok")
})

test("warming is warn", () => {
  const r = mergeHealth(
    { data: { components: { livekit: ok, agent: { ok: false, detail: "warming" } } }, fetchedAt: 1, unreachable: false },
    {},
  )
  expect(r.agent).toEqual({ status: "warn", detail: "warming" })
  expect(r.livekit.status).toBe("ok")
})

test("api unreachable -> livekit/agent unknown 'api unreachable'", () => {
  const r = mergeHealth({ unreachable: true }, {})
  expect(r.livekit).toEqual({ status: "unknown", detail: "api unreachable" })
  expect(r.agent).toEqual({ status: "unknown", detail: "api unreachable" })
  expect(r.asr.status).toBe("unknown")
})

test("agent event alone is used for asr/google when api has no data", () => {
  const r = mergeHealth({ unreachable: true }, { google: { ok: true, detail: "", at: 5 } })
  expect(r.google.status).toBe("ok")
})

test("missing component is unknown", () => {
  const r = mergeHealth({ data: { components: {} }, fetchedAt: 1, unreachable: false }, {})
  expect(r.livekit.status).toBe("unknown")
})

test("pc comes from the agent only, and is unknown until it reports", () => {
  expect(mergeHealth({ unreachable: false }, {}).pc.status).toBe("unknown")
  const r = mergeHealth({ unreachable: false }, { pc: { ok: false, detail: "offline", at: 1 } })
  expect(r.pc).toEqual({ status: "down", detail: "offline" })
})

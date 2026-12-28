import { afterEach, expect, test, vi } from "vitest"
import { API_BASE_URL } from "@/lib/config"
import { api, ApiError } from "./client"

function mockFetch(impl: (url: string, init?: RequestInit) => Promise<Response>) {
  const fn = vi.fn(impl)
  vi.stubGlobal("fetch", fn)
  return fn
}

const json = (body: unknown, status = 200, statusText = "") =>
  new Response(JSON.stringify(body), { status, statusText, headers: { "Content-Type": "application/json" } })

afterEach(() => {
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
})

test("token posts to /token", async () => {
  const body = { url: "ws://x", token: "t", room: "r", identity: "me" }
  const f = mockFetch(async () => json(body))
  await expect(api.token()).resolves.toEqual(body)
  expect(f.mock.calls[0][0]).toBe(`${API_BASE_URL}/token`)
  expect(f.mock.calls[0][1]).toMatchObject({ method: "POST" })
  expect(f.mock.calls[0][1]?.signal).toBeInstanceOf(AbortSignal)
})

test("timeout while reading the body is status 0", async () => {
  mockFetch(async () => {
    const res = json({})
    vi.spyOn(res, "json").mockRejectedValue(new DOMException("timed out", "TimeoutError"))
    return res
  })
  await expect(api.health()).rejects.toMatchObject({ status: 0, detail: "request timed out" })
})

test("google refresh adds ?refresh=true", async () => {
  const f = mockFetch(async () => json({ connected: false }))
  await api.google(true)
  expect(f.mock.calls[0][0]).toBe(`${API_BASE_URL}/connections/google?refresh=true`)
  await api.google()
  expect(f.mock.calls[1][0]).toBe(`${API_BASE_URL}/connections/google`)
})

test("session id is URL-encoded", async () => {
  const f = mockFetch(async () => json({}))
  await api.session("a/b")
  expect(f.mock.calls[0][0]).toBe(`${API_BASE_URL}/sessions/a%2Fb`)
})

test("sessions unwraps the list and passes limit", async () => {
  const f = mockFetch(async () => json({ sessions: [{ session_id: "s" }] }))
  await expect(api.sessions(10)).resolves.toEqual([{ session_id: "s" }])
  expect(f.mock.calls[0][0]).toBe(`${API_BASE_URL}/sessions?limit=10`)
})

test("http error carries status and detail", async () => {
  mockFetch(async () => json({ detail: "unreadable session" }, 409))
  await expect(api.session("x")).rejects.toMatchObject({ status: 409, detail: "unreadable session" })
})

test("422 list detail maps to first msg", async () => {
  mockFetch(async () => json({ detail: [{ msg: "bad value", loc: ["body"] }] }, 422))
  await expect(api.putSettings({ ptt_key: "" })).rejects.toMatchObject({ status: 422, detail: "bad value" })
})

test("non-json error falls back to status text", async () => {
  mockFetch(async () => new Response("oops", { status: 502, statusText: "Bad Gateway" }))
  await expect(api.health()).rejects.toMatchObject({ status: 502, detail: "Bad Gateway" })
})

test("network failure is status 0", async () => {
  mockFetch(async () => {
    throw new TypeError("Failed to fetch")
  })
  const err = await api.health().catch((e: unknown) => e)
  expect(err).toBeInstanceOf(ApiError)
  expect(err).toMatchObject({ status: 0 })
})

test("timeout is status 0", async () => {
  mockFetch(async () => {
    throw new DOMException("timed out", "TimeoutError")
  })
  await expect(api.health()).rejects.toMatchObject({ status: 0, detail: "request timed out" })
})

test("putSettings sends JSON PUT with only the given keys", async () => {
  const f = mockFetch(async () => json({ ptt_key: "Space", latency_overlay: true, display_name: "" }))
  await api.putSettings({ latency_overlay: true })
  const init = f.mock.calls[0][1]!
  expect(f.mock.calls[0][0]).toBe(`${API_BASE_URL}/settings`)
  expect(init.method).toBe("PUT")
  expect(init.body).toBe('{"latency_overlay":true}')
  expect(new Headers(init.headers).get("Content-Type")).toBe("application/json")
})

test("a voice preview posts JSON and returns the audio", async () => {
  const f = mockFetch(async () => new Response("RIFF", { headers: { "Content-Type": "audio/wav" } }))
  const audio = await api.previewVoice("paxa", "nomyen")
  expect(audio.size).toBe(4)
  expect(f.mock.calls[0][0]).toBe(`${API_BASE_URL}/tts/preview`)
  expect(f.mock.calls[0][1]).toMatchObject({
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ engine: "paxa", voice: "nomyen" }),
  })
})

test("a refused voice preview carries the reason", async () => {
  mockFetch(async () => json({ detail: "PAXA_API_KEY is not set" }, 503))
  await expect(api.previewVoice("paxa", "kaprao")).rejects.toMatchObject({ status: 503, detail: "PAXA_API_KEY is not set" })
})

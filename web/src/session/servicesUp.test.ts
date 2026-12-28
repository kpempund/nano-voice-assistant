import { afterEach, beforeEach, expect, test, vi } from "vitest"
import { servicesUp } from "./servicesUp"

const health = vi.hoisted(() => vi.fn())
vi.mock("@/api/client", () => ({ api: { health } }))

const answer = (agent: boolean) => ({ components: { livekit: { ok: true }, agent: { ok: agent } } })

beforeEach(() => vi.useFakeTimers())
afterEach(() => {
  vi.useRealTimers()
  health.mockReset()
})

test("goes on as soon as the agent answers", async () => {
  health.mockRejectedValueOnce(new Error("network error")).mockResolvedValueOnce(answer(false)).mockResolvedValue(answer(true))
  const done = vi.fn()
  void servicesUp(() => false).then(done)
  await vi.advanceTimersByTimeAsync(900)
  expect(done).not.toHaveBeenCalled()
  await vi.advanceTimersByTimeAsync(200)
  expect(done).toHaveBeenCalledOnce()
  expect(health).toHaveBeenCalledTimes(3)
})

test("gives up after a minute", async () => {
  health.mockResolvedValue(answer(false))
  const failed = expect(servicesUp(() => false)).rejects.toThrow("did not start")
  await vi.advanceTimersByTimeAsync(61_000)
  await failed
})

test("stops asking when nobody waits any more", async () => {
  health.mockResolvedValue(answer(false))
  let stopped = false
  const wait = servicesUp(() => stopped)
  await vi.advanceTimersByTimeAsync(600)
  stopped = true
  await vi.advanceTimersByTimeAsync(600)
  await wait
  expect(health).toHaveBeenCalledTimes(2)
})

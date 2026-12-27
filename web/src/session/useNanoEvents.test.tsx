import { afterEach, expect, test, vi } from "vitest"
import { renderHook } from "@testing-library/react"
import type { Room } from "livekit-client"

let streams: unknown[] = []
vi.mock("@livekit/components-react", () => ({ useTextStream: () => ({ textStreams: streams }) }))
vi.mock("sonner", () => ({ toast: { error: vi.fn() } }))

import { useNanoEvents } from "./useNanoEvents"

const room = { localParticipant: { identity: "me" } } as unknown as Room
const stream = (id: string, text: string) => ({
  streamInfo: { id },
  text,
  participantInfo: { identity: "agent" },
})

afterEach(() => {
  streams = []
  vi.restoreAllMocks()
})

test("a never-parsing stream warns once across re-renders", () => {
  const warn = vi.spyOn(console, "warn").mockImplementation(() => {})
  streams = [stream("s1", "not json")]
  const { rerender } = renderHook(() => useNanoEvents(room, "agent"))
  streams = [stream("s1", "not json")]
  rerender()
  streams = [stream("s1", "not json")]
  rerender()
  expect(warn).toHaveBeenCalledTimes(1)
})

test("a complete but invalid event warns once, a valid one is applied once", () => {
  const warn = vi.spyOn(console, "warn").mockImplementation(() => {})
  const bad = stream("s2", JSON.stringify({ v: 1, type: "nope" }))
  const good = stream("s3", JSON.stringify({ v: 1, type: "latency", asr_ms: 1, llm_ttft_ms: 2, tts_first_ms: 3, total_ms: 4 }))
  streams = [bad, good]
  const { rerender, result } = renderHook(() => useNanoEvents(room, "agent"))
  const first = result.current.events
  streams = [bad, good, stream("s4", "x")]
  rerender()
  expect(warn).toHaveBeenCalledTimes(2) // bad shape once + "x" once
  expect(result.current.events).toBe(first)
})

test("an unfinished task is shown as stopped when Nano disconnects", () => {
  const task = { v: 1, type: "pc_task", id: "t1", app: "Spotify", goal: "g", state: "running", step: "", steps_done: 1 }
  streams = [stream("s1", JSON.stringify(task))]
  const { rerender, result } = renderHook(({ id }) => useNanoEvents(room, id), {
    initialProps: { id: "agent" as string | undefined },
  })
  expect(result.current.events.tasks.t1.state).toBe("running")
  rerender({ id: undefined })
  expect(result.current.events.tasks.t1.state).toBe("stopped")
})

import type { ReceivedMessage } from "@livekit/components-react"
import { toTranscriptMessages } from "./transcripts"

const msg = (o: Record<string, unknown>) => ({ timestamp: 0, ...o }) as unknown as ReceivedMessage

test("user transcript streams until lk.transcription_final is true", () => {
  const seen = new Map<string, number>()
  const out = toTranscriptMessages(
    [
      msg({ id: "a", type: "userTranscript", message: "hi", attributes: { "lk.transcription_final": "false" } }),
      msg({ id: "b", type: "userTranscript", message: "hi", attributes: { "lk.transcription_final": "true" } }),
      msg({ id: "c", type: "agentTranscript", message: "yo" }),
    ],
    seen,
    10,
  )
  expect(out.map((m) => [m.role, m.streaming])).toEqual([
    ["user", true],
    ["user", false],
    ["agent", true],
  ])
})

test("chat messages are ignored", () => {
  expect(toTranscriptMessages([msg({ id: "x", type: "chatMessage", message: "t" })], new Map(), 1)).toEqual([])
})

test("seenAt is recorded on first sight and stays stable", () => {
  const seen = new Map<string, number>()
  const m = msg({ id: "a", type: "agentTranscript", message: "x" })
  toTranscriptMessages([m], seen, 5)
  const out = toTranscriptMessages([m], seen, 99)
  expect(out[0].seenAt).toBe(5)
})

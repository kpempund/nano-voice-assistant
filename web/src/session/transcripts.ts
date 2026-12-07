import type { ReceivedMessage } from "@livekit/components-react"
import type { TranscriptMessage } from "@/agent/timeline"

/** Maps session messages to transcript messages; `seenAt` records the first time each id was seen. */
export function toTranscriptMessages(
  raw: readonly ReceivedMessage[],
  seenAt: Map<string, number>,
  now: number,
): TranscriptMessage[] {
  const out: TranscriptMessage[] = []
  for (const m of raw) {
    if (m.type !== "userTranscript" && m.type !== "agentTranscript") continue
    let at = seenAt.get(m.id)
    if (at === undefined) {
      at = now
      seenAt.set(m.id, at)
    }
    out.push({
      id: m.id,
      role: m.type === "userTranscript" ? "user" : "agent",
      text: m.message,
      streaming: m.attributes?.["lk.transcription_final"] !== "true",
      seenAt: at,
    })
  }
  return out
}

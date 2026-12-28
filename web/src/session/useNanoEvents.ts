import { useTextStream } from "@livekit/components-react"
import type { Room } from "livekit-client"
import { useCallback, useEffect, useRef, useState } from "react"
import { errorText } from "@/agent/errors"
import { toast } from "sonner"
import { parseNanoEvent } from "@/agent/events"
import type { AgentHealth } from "@/agent/health"
import { trouble } from "@/lib/errors"
import { clearBefore, initialEvents, loseTasks, reduceEvent, type EventsState } from "@/agent/timeline"

function isJson(t: string): boolean {
  try {
    JSON.parse(t)
    return true
  } catch {
    return false
  }
}

export type AgentHealthMap = Partial<Record<"asr" | "google" | "pc", AgentHealth>>

/**
 * Reads the agent's `nano.events` text streams. useTextStream re-emits a stream on every chunk and has no
 * completion signal, so a stream is processed once its accumulated text is whole JSON, and then never again.
 * Streams that never become JSON are warned about once and re-checked only when the hook re-renders.
 */
export function useNanoEvents(room: Room, agentIdentity: string | undefined) {
  const { textStreams } = useTextStream("nano.events", { room })
  const [events, setEvents] = useState<EventsState>(initialEvents)
  const [agentHealth, setAgentHealth] = useState<AgentHealthMap>({})
  const done = useRef(new Set<string>())
  const warned = useRef(new Set<string>())

  useEffect(() => {
    for (const s of textStreams) {
      const id = s.streamInfo.id
      if (done.current.has(id)) continue
      // Only the agent may inject events; wait (unmarked) until its identity is known.
      const sender = s.participantInfo?.identity
      if (sender === room.localParticipant.identity) continue
      if (agentIdentity === undefined || (sender !== undefined && sender !== agentIdentity)) continue
      // Text that is not JSON yet may be a partial stream: retry when it grows, warn once per stream.
      if (!isJson(s.text)) {
        if (!warned.current.has(id)) {
          warned.current.add(id)
          console.warn("nano.events: not JSON")
        }
        continue
      }
      // Whole JSON is complete: process (or warn about) it exactly once, valid or not.
      done.current.add(id)
      const ev = parseNanoEvent(s.text)
      if (!ev) continue
      const at = Date.now()
      setEvents((state) => reduceEvent(state, ev, at))
      if (ev.type === "health" && (ev.component === "asr" || ev.component === "google" || ev.component === "pc")) {
        const { component, ok, detail } = ev
        setAgentHealth((h) => ({ ...h, [component]: { ok, detail, at } }))
      } else if (ev.type === "error") {
        toast.error(errorText(ev.code), { description: ev.message.slice(0, 200) })
        // Without a voice the popup's text is the reply, and must stay readable.
        if (!ev.code.startsWith("tts_")) trouble(errorText(ev.code))
      }
    }
  }, [textStreams, agentIdentity, room])

  useEffect(() => {
    if (agentIdentity === undefined) setEvents(loseTasks)
  }, [agentIdentity])

  const clear = useCallback(() => setEvents((s) => clearBefore(s, Date.now())), [])
  return { events, agentHealth, clear }
}

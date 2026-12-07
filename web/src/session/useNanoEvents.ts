import { useTextStream } from "@livekit/components-react"
import type { Room } from "livekit-client"
import { useCallback, useEffect, useRef, useState } from "react"
import { errorText } from "@/agent/errors"
import { toast } from "sonner"
import { parseNanoEvent } from "@/agent/events"
import type { AgentHealth } from "@/agent/health"
import { clearBefore, initialEvents, reduceEvent, type EventsState } from "@/agent/timeline"

export type AgentHealthMap = Partial<Record<"asr" | "google", AgentHealth>>

/**
 * Reads the agent's `nano.events` text streams. useTextStream re-emits a stream on every chunk and has no
 * completion signal, so a stream is processed once its accumulated text parses as a whole JSON event.
 */
export function useNanoEvents(room: Room, agentIdentity: string | undefined) {
  const { textStreams } = useTextStream("nano.events", { room })
  const [events, setEvents] = useState<EventsState>(initialEvents)
  const [agentHealth, setAgentHealth] = useState<AgentHealthMap>({})
  const done = useRef(new Set<string>())

  useEffect(() => {
    for (const s of textStreams) {
      const id = s.streamInfo.id
      if (done.current.has(id)) continue
      // Only the agent may inject events; wait (unmarked) until its identity is known.
      const sender = s.participantInfo?.identity
      if (sender === room.localParticipant.identity) continue
      if (agentIdentity === undefined || (sender !== undefined && sender !== agentIdentity)) continue
      const ev = parseNanoEvent(s.text)
      if (!ev) continue // partial text (more chunks to come) or invalid
      done.current.add(id)
      const at = Date.now()
      setEvents((state) => reduceEvent(state, ev, at))
      if (ev.type === "health" && (ev.component === "asr" || ev.component === "google")) {
        const { component, ok, detail } = ev
        setAgentHealth((h) => ({ ...h, [component]: { ok, detail, at } }))
      } else if (ev.type === "error") {
        toast.error(errorText(ev.code), { description: ev.message.slice(0, 200) })
      }
    }
  }, [textStreams, agentIdentity, room])

  const clear = useCallback(() => setEvents((s) => clearBefore(s, Date.now())), [])
  return { events, agentHealth, clear }
}

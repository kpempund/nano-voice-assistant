import { useEffect, useState } from "react"
import type { EventsState } from "@/agent/timeline"
import { toolLabel } from "@/agent/toolLabels"
import { useActiveConfirm } from "@/components/transcript/useActiveConfirm"
import { orbMood } from "@/orb/mood"
import type { OrbMood } from "@/orb/network"
import { useNano } from "@/session/NanoSessionProvider"

const DONE_MS = 2500

/** True for a moment after an approved action succeeds. */
function useJustDone(events: EventsState): boolean {
  const done = Object.values(events.confirms).filter((r) => r.state === "DONE").length
  const [seen, setSeen] = useState(done)
  useEffect(() => {
    if (done === seen) return
    const id = setTimeout(() => setSeen(done), DONE_MS)
    return () => clearTimeout(id)
  }, [done, seen])
  return done > seen
}

const LABELS: Record<OrbMood, string> = {
  idle: "Ready",
  listen: "Listening",
  think: "Thinking",
  speak: "Speaking",
  confirm: "Waiting for your approval",
  success: "Done",
}

/** What the session is doing, for whatever shows or drives it. */
export function useNanoStatus(): { ready: boolean; gone: boolean; held: boolean; mood: OrbMood; label: string } {
  const nano = useNano()
  const ready = nano.status === "connected" && nano.agentIdentity !== undefined
  const gone =
    nano.status === "idle-disconnected" || nano.status === "disconnected" || nano.status === "failed"

  const approving = useActiveConfirm() !== null
  const justDone = useJustDone(nano.events)
  const held = nano.pttState === "holding"
  const mood = ready ? orbMood({ held, approving, justDone, agentState: nano.agentState }) : "idle"

  const asr = nano.agentHealth?.asr
  const warming = asr !== undefined && !asr.ok && asr.detail === "warming"
  let label = LABELS[mood]
  if (!ready) label = "Waiting for Nano…"
  else if (mood === "idle" && warming) label = "Speech recognition is warming up…"
  else if (mood === "think") {
    const tool = nano.events.entries.findLast((e) => e.kind === "tool")
    if (tool?.kind === "tool" && tool.status === "running") label = toolLabel(tool.name, "running")
  }

  return { ready, gone, held, mood, label }
}

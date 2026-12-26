import type { NanoContextValue } from "@/session/NanoSessionProvider"
import type { OrbMood } from "./network"

export function orbMood({
  held,
  approving,
  justDone,
  agentState,
}: {
  held: boolean
  approving: boolean
  justDone: boolean
  agentState: NanoContextValue["agentState"]
}): OrbMood {
  if (held) return "listen"
  if (approving) return "confirm"
  if (justDone) return "success"
  if (agentState === "thinking") return "think"
  if (agentState === "speaking") return "speak"
  // LiveKit's own "listening" only means the agent is in the room; with push-to-talk that is idle.
  return "idle"
}

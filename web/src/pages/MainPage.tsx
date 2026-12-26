import { useEffect, useMemo, useState } from "react"
import { useSettings } from "@/api/queries"
import type { EventsState } from "@/agent/timeline"
import { toolLabel } from "@/agent/toolLabels"
import { Backdrop } from "@/components/Backdrop"
import { Orb } from "@/components/Orb"
import { PttButton } from "@/components/PttButton"
import { SidePanels } from "@/components/panels/SidePanels"
import { TranscriptPanel } from "@/components/transcript/TranscriptPanel"
import { useActiveConfirm } from "@/components/transcript/useActiveConfirm"
import { Button } from "@/components/ui/button"
import { usePttKeyboard } from "@/components/usePttKeyboard"
import { orbMood } from "@/orb/mood"
import type { OrbMood } from "@/orb/network"
import { formatCombo, parseCombo } from "@/ptt/keys"
import { useNano, type NanoContextValue } from "@/session/NanoSessionProvider"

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

function goneMessage({ status, failure }: NanoContextValue): string {
  if (status === "failed") {
    return failure === "mic-blocked"
      ? "Microphone blocked — allow microphone access and press Reconnect"
      : "Could not connect to Nano"
  }
  return `Disconnected${status === "idle-disconnected" ? " after 10 min idle" : ""}`
}

export default function MainPage() {
  const nano = useNano()
  const settings = useSettings()
  const combo = useMemo(() => parseCombo(settings.data?.ptt_key ?? "Ctrl+Space"), [settings.data?.ptt_key])

  const ready = nano.status === "connected" && nano.agentIdentity !== undefined
  const gone =
    nano.status === "idle-disconnected" || nano.status === "disconnected" || nano.status === "failed"
  usePttKeyboard(nano.ptt, combo, ready)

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

  return (
    <main className="main-screen">
      <Backdrop />
      <TranscriptPanel />
      <div className="mid">
        <div className="orb-frame">
          <Orb mood={mood} track={held ? nano.localMicTrack : nano.agentAudioTrack} />
        </div>
        <p className={`state ${mood === "confirm" ? "warm" : ""}`} role="status">
          {gone ? goneMessage(nano) : label}
        </p>
        {gone ? (
          <Button size="lg" onClick={nano.reconnect}>
            Reconnect
          </Button>
        ) : (
          <PttButton controller={nano.ptt} disabled={!ready} hint={combo ? formatCombo(combo) : ""} />
        )}
      </div>
      <SidePanels />
    </main>
  )
}

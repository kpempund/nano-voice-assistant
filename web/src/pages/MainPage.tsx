import { useMemo } from "react"
import { Orb } from "@/components/Orb"
import { PttButton } from "@/components/PttButton"
import { usePttKeyboard } from "@/components/usePttKeyboard"
import { TranscriptPanel } from "@/components/transcript/TranscriptPanel"
import { Button } from "@/components/ui/button"
import { useSettings } from "@/api/queries"
import { formatCombo, parseCombo } from "@/ptt/keys"
import { useNano } from "@/session/NanoSessionProvider"

export default function MainPage() {
  const nano = useNano()
  const settings = useSettings()
  const combo = useMemo(() => parseCombo(settings.data?.ptt_key ?? "Ctrl+Space"), [settings.data?.ptt_key])

  const ready = nano.status === "connected" && nano.agentIdentity !== undefined
  const gone =
    nano.status === "idle-disconnected" || nano.status === "disconnected" || nano.status === "failed"
  usePttKeyboard(nano.ptt, combo, ready)

  const asr = nano.agentHealth?.asr
  const warming = ready && asr !== undefined && !asr.ok && asr.detail === "warming"
  const hint = !ready
    ? "Waiting for Nano…"
    : warming
      ? "Speech recognition is warming up…"
      : combo
        ? `or hold ${formatCombo(combo)}`
        : ""

  return (
    <main className="mx-auto grid max-w-6xl gap-8 p-6 lg:grid-cols-2">
      <section className="flex flex-col items-center gap-6">
        <Orb state={nano.agentState} track={nano.agentAudioTrack} held={nano.pttState === "holding"} />
        {gone ? (
          <div className="flex flex-col items-center gap-3">
            <p className="text-muted-foreground">
              {nano.status === "failed"
                ? nano.failure === "mic-blocked"
                  ? "Microphone blocked — allow microphone access and press Reconnect"
                  : "Could not connect to Nano"
                : `Disconnected${nano.status === "idle-disconnected" ? " after 10 min idle" : ""}`}
            </p>
            <Button onClick={nano.reconnect}>Reconnect</Button>
          </div>
        ) : (
          <PttButton controller={nano.ptt} disabled={!ready} hint={hint} />
        )}
      </section>
      <section>
        <TranscriptPanel />
      </section>
    </main>
  )
}

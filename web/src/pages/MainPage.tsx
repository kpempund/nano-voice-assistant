import { useMemo } from "react"
import { useSettings } from "@/api/queries"
import { Backdrop } from "@/components/Backdrop"
import { Orb } from "@/components/Orb"
import { PttButton } from "@/components/PttButton"
import { PttKeyboard } from "@/components/PttKeyboard"
import { SidePanels } from "@/components/panels/SidePanels"
import { TranscriptPanel } from "@/components/transcript/TranscriptPanel"
import { Button } from "@/components/ui/button"
import { isDesktop } from "@/desktop/tauri"
import { formatCombo, parseCombo } from "@/ptt/keys"
import { useNano, type NanoContextValue } from "@/session/NanoSessionProvider"
import { useNanoStatus } from "@/session/useNanoStatus"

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

  const { ready, gone, held, mood, label } = useNanoStatus()

  return (
    <main className="main-screen">
      {isDesktop() ? null : <PttKeyboard controller={nano.ptt} combo={combo} enabled={ready} />}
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

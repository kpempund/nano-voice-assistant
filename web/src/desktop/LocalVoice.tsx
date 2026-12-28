import { useEffect, useRef } from "react"
import { useSettings } from "@/api/queries"
import { useSettingsDraft } from "@/components/settings/useSettingsDraft"
import { call, isDesktop } from "@/desktop/tauri"
import { useNano } from "@/session/NanoSessionProvider"

const ASK_AGAIN_MS = 1000

/** The desktop app runs Wayu only while it is the saved voice, or chosen in Settings and so about to
 *  be: it takes 2 GB of memory. */
export function LocalVoice() {
  return isDesktop() ? <Switch /> : null
}

function Switch() {
  const saved = useSettings().data?.tts_provider
  const [draft] = useSettingsDraft()
  const { agentIdentity, rpc } = useNano()
  const on = saved === undefined ? undefined : saved === "wayu" || draft.tts_provider === "wayu"
  const live = useRef({ agentIdentity, rpc })
  live.current = { agentIdentity, rpc }
  const running = useRef(false)

  useEffect(() => {
    if (on === undefined) return
    let stopped = false
    const change = async () => {
      // Nano may be in the middle of a reply with Wayu, or not have heard of the change: it says
      // "ok" once it speaks with the other voice. Without an agent, the next one reads the settings.
      while (!on && running.current && live.current.agentIdentity) {
        const answer = await live.current.rpc("apply_settings", "", 5000).catch(() => "later")
        if (stopped) return
        if (answer !== "later") break
        await new Promise((resolve) => setTimeout(resolve, ASK_AGAIN_MS))
        if (stopped) return
      }
      running.current = on
      await call("use_local_voice", { on })
    }
    change().catch((err) => console.error("could not switch the local voice", err))
    return () => {
      stopped = true
    }
  }, [on])
  return null
}

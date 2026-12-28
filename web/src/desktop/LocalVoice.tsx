import { useEffect } from "react"
import { useSettings } from "@/api/queries"
import { useSettingsDraft } from "@/components/settings/useSettingsDraft"
import { call, isDesktop } from "@/desktop/tauri"

/** The desktop app runs Wayu only while it is the saved voice, or chosen in Settings and so about to
 *  be: it takes 2 GB of memory. */
export function LocalVoice() {
  return isDesktop() ? <Switch /> : null
}

function Switch() {
  const saved = useSettings().data?.tts_provider
  const [draft] = useSettingsDraft()
  const on = saved === undefined ? undefined : saved === "wayu" || draft.tts_provider === "wayu"
  useEffect(() => {
    if (on === undefined) return
    call("use_local_voice", { on }).catch((err) => console.error("could not switch the local voice", err))
  }, [on])
  return null
}

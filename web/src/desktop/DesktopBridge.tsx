import { useEffect, useRef } from "react"
import { toast } from "sonner"
import { useSettings } from "@/api/queries"
import { call, isDesktop, listen } from "@/desktop/tauri"
import { errorMessage } from "@/lib/errors"
import { useNano } from "@/session/NanoSessionProvider"
import { useNanoStatus } from "@/session/useNanoStatus"

/** Connects the desktop app to the session. It does nothing in a browser. */
export function DesktopBridge() {
  return isDesktop() ? <Bridge /> : null
}

function Bridge() {
  const { ptt } = useNano()
  const { ready } = useNanoStatus()
  const settings = useSettings()
  const combo = settings.data?.ptt_key ?? (settings.isError ? "Ctrl+Space" : undefined)

  // So that the listener is not remade, and an event lost, each time readiness changes.
  const readyRef = useRef(ready)
  readyRef.current = ready

  useEffect(
    () =>
      listen<"press" | "release" | "cancel">("ptt", (key) => {
        if (key === "release") ptt.release()
        else if (key === "cancel") ptt.cancel()
        else if (readyRef.current) ptt.press()
      }),
    [ptt],
  )

  // A session lost mid-hold must not leave the mic open.
  useEffect(() => {
    if (!ready && ptt.state === "holding") ptt.cancel()
  }, [ptt, ready])

  useEffect(() => {
    if (combo === undefined) return
    call("set_hotkey", { combo }).catch((err: unknown) => toast.error(errorMessage(err)))
  }, [combo])

  return null
}

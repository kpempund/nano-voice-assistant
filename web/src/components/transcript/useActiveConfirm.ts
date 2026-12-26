import { useEffect, useState } from "react"
import { activeConfirmId, type ConfirmRecord } from "@/agent/timeline"
import { useNano } from "@/session/NanoSessionProvider"

/** The one action waiting for approval, or null. Re-checks every second until it expires. */
export function useActiveConfirm(): ConfirmRecord | null {
  const { events } = useNano()
  const [now, setNow] = useState(() => Date.now())
  const live = Object.values(events.confirms).some(
    (r) => r.state === "PENDING" && r.action !== undefined && r.expiresAt !== undefined && r.expiresAt > now,
  )
  useEffect(() => {
    if (!live) return
    setNow(Date.now())
    const id = setInterval(() => setNow(Date.now()), 1000)
    return () => clearInterval(id)
  }, [live])
  const id = activeConfirmId(events, now)
  return id === null ? null : events.confirms[id]
}

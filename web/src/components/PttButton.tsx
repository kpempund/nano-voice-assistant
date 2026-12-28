import { useEffect, useState, type PointerEvent } from "react"
import { useTrackVolume } from "@livekit/components-react"
import { Wave } from "@/components/Wave"
import type { PttController } from "@/ptt/controller"
import { useNano } from "@/session/NanoSessionProvider"

export function PttButton({
  controller,
  disabled,
  hint,
}: {
  controller: PttController
  disabled: boolean
  hint: string
}) {
  const { localMicTrack } = useNano()
  const volume = useTrackVolume(localMicTrack as never)
  const [held, setHeld] = useState(controller.state === "holding")

  useEffect(() => {
    setHeld(controller.state === "holding")
    return controller.subscribe((s) => setHeld(s === "holding"))
  }, [controller])

  const release = () => {
    if (controller.state === "holding") controller.release()
  }

  const onDown = (e: PointerEvent<HTMLButtonElement>) => {
    if (disabled || e.button !== 0) return
    try {
      e.currentTarget.setPointerCapture(e.pointerId)
    } catch {
      /* capture is best effort */
    }
    controller.press()
  }

  const level = held ? Math.min(1, (volume ?? 0) * 2) : 0

  return (
    <button
      type="button"
      className="talk"
      disabled={disabled}
      aria-pressed={held}
      aria-label="Hold to talk"
      onPointerDown={onDown}
      onPointerUp={release}
      onPointerCancel={release}
      onLostPointerCapture={release}
      onContextMenu={(e) => e.preventDefault()}
    >
      <span>{held ? "Release to send" : "Hold to talk"}</span>
      <Wave level={level} />
      {hint ? <small>{hint}</small> : null}
    </button>
  )
}

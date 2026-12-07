import { useEffect, useState, type PointerEvent } from "react"
import { useTrackVolume } from "@livekit/components-react"
import type { PttController } from "@/ptt/controller"
import { useNano } from "@/session/NanoSessionProvider"
import { cn } from "@/lib/utils"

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

  const glow = held ? 12 + Math.min(1, volume ?? 0) * 40 : 0

  return (
    <div className="flex flex-col items-center gap-3">
      <button
        type="button"
        disabled={disabled}
        aria-pressed={held}
        onPointerDown={onDown}
        onPointerUp={release}
        onPointerCancel={release}
        onLostPointerCapture={release}
        onContextMenu={(e) => e.preventDefault()}
        style={held ? { boxShadow: `0 0 ${glow}px ${glow / 3}px var(--accent-brand)` } : undefined}
        className={cn(
          "touch-none select-none rounded-full border border-accent-brand/50 px-10 py-4 text-lg font-medium transition-colors",
          held ? "bg-accent-brand text-background" : "bg-card text-foreground hover:bg-accent-brand/10",
          "disabled:cursor-not-allowed disabled:opacity-50",
        )}
      >
        Hold to talk
      </button>
      <p className="text-sm text-muted-foreground">{hint}</p>
    </div>
  )
}

import { useEffect } from "react"
import type { PttController } from "@/ptt/controller"
import { isReleaseOf, isTextTarget, matchesPress, type KeyCombo } from "@/ptt/keys"

export function usePttKeyboard(
  controller: PttController,
  combo: KeyCombo | null,
  enabled: boolean,
): void {
  useEffect(() => {
    if (!enabled && controller.state === "holding") controller.cancel()
  }, [controller, enabled])

  // Navigating away mid-hold must not leave the controller holding with the mic open.
  useEffect(
    () => () => {
      if (controller.state === "holding") controller.cancel()
    },
    [controller],
  )

  useEffect(() => {
    const releaseIfHolding = () => {
      if (controller.state === "holding") controller.release()
    }
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.code === "Escape" && controller.state === "holding") {
        controller.cancel()
        return
      }
      if (enabled && combo && matchesPress(combo, e) && !isTextTarget(e.target)) {
        e.preventDefault()
        controller.press()
      }
    }
    const onKeyUp = (e: KeyboardEvent) => {
      if (combo && isReleaseOf(combo, e)) releaseIfHolding()
    }
    const onVisibility = () => {
      if (document.visibilityState === "hidden") releaseIfHolding()
    }
    window.addEventListener("keydown", onKeyDown)
    window.addEventListener("keyup", onKeyUp)
    window.addEventListener("blur", releaseIfHolding)
    document.addEventListener("visibilitychange", onVisibility)
    return () => {
      window.removeEventListener("keydown", onKeyDown)
      window.removeEventListener("keyup", onKeyUp)
      window.removeEventListener("blur", releaseIfHolding)
      document.removeEventListener("visibilitychange", onVisibility)
    }
  }, [controller, combo, enabled])
}

import { usePttKeyboard } from "@/components/usePttKeyboard"
import type { PttController } from "@/ptt/controller"
import type { KeyCombo } from "@/ptt/keys"

/** The key handling of the page, as a component so the desktop app can leave it out. */
export function PttKeyboard({
  controller,
  combo,
  enabled,
}: {
  controller: PttController
  combo: KeyCombo | null
  enabled: boolean
}) {
  usePttKeyboard(controller, combo, enabled)
  return null
}

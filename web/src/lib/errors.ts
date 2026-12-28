import { toast } from "sonner"

export function errorMessage(err: unknown): string {
  return err instanceof Error ? err.message : String(err)
}

const listeners = new Set<(text: string) => void>()

/** The desktop popup listens here: toasts are in the main window, which is mostly hidden. */
export function onTrouble(fn: (text: string) => void): () => void {
  listeners.add(fn)
  return () => void listeners.delete(fn)
}

export function trouble(text: string): void {
  listeners.forEach((fn) => fn(text))
}

/** The one toast shown when a Nano RPC gets no (or a failed) response. */
export function toastNoResponse(err: unknown): void {
  toast.error("Nano didn't respond", { description: errorMessage(err) })
  trouble("Nano didn't respond")
}

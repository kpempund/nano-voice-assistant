import { toast } from "sonner"

export function errorMessage(err: unknown): string {
  return err instanceof Error ? err.message : String(err)
}

/** The one toast shown when a Nano RPC gets no (or a failed) response. */
export function toastNoResponse(err: unknown): void {
  toast.error("Nano didn't respond", { description: errorMessage(err) })
}

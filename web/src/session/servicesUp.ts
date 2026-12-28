import { api } from "@/api/client"

const EVERY_MS = 500
const LIMIT_MS = 60_000

/**
 * Waits until the agent can take a call. A room opened before that never gets one, and would only
 * fail after 20 s; the desktop app opens its window while its services still start.
 */
export async function servicesUp(stopped: () => boolean): Promise<void> {
  const end = Date.now() + LIMIT_MS
  while (!stopped()) {
    try {
      const { livekit, agent } = (await api.health()).components
      if (livekit?.ok && agent?.ok) return
    } catch {
      // the API is not up yet either
    }
    if (Date.now() >= end) throw new Error("Nano's services did not start. See data/logs.")
    await new Promise((resolve) => setTimeout(resolve, EVERY_MS))
  }
}

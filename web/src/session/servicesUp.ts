import { api } from "@/api/client"

const EVERY_MS = 500
const LIMIT_MS = 60_000
const VOICE_LIMIT_MS = 45_000

// The local voice starts last. If it does not, one wait is enough: Nano can still show its replies.
let voiceMissing = false

/**
 * Waits until the agent can take a call. A room opened before that never gets one, and would only
 * fail after 20 s; the desktop app opens its window while its services still start.
 */
export async function servicesUp(stopped: () => boolean): Promise<void> {
  const start = Date.now()
  while (!stopped()) {
    try {
      const { livekit, agent, voice } = (await api.health()).components
      if (livekit?.ok && agent?.ok) {
        if (!voice || voice.ok) {
          voiceMissing = false
          return
        }
        voiceMissing ||= Date.now() >= start + VOICE_LIMIT_MS
        if (voiceMissing) return
      }
    } catch {
      // the API is not up yet either
    }
    if (Date.now() >= start + LIMIT_MS) throw new Error("Nano's services did not start. See data/logs.")
    await new Promise((resolve) => setTimeout(resolve, EVERY_MS))
  }
}

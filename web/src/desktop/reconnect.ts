import { useEffect } from "react"

const DELAYS_MS = [2000, 5000, 15000, 30000]

export function reconnectDelay(attempt: number): number {
  return DELAYS_MS[Math.min(attempt, DELAYS_MS.length - 1)]
}

// Outside React, because every reconnect remounts the session and everything under it.
let attempt = 0

/** While the session is lost, reconnects after a growing wait; leaving that state drops the wait. */
export function useAutoReconnect(lost: boolean, ready: boolean, reconnect: () => void): void {
  useEffect(() => {
    if (ready) attempt = 0
  }, [ready])
  useEffect(() => {
    if (!lost) return
    const id = setTimeout(() => {
      attempt += 1
      reconnect()
    }, reconnectDelay(attempt))
    return () => clearTimeout(id)
  }, [lost, reconnect])
}

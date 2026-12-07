import { ConnectionState } from "livekit-client"

/** One automatic reconnect per failure episode; reset once the agent is back or the user reconnects. */
export class RetryBudget {
  private used = false

  get available(): boolean {
    return !this.used
  }

  consume(): boolean {
    if (this.used) return false
    this.used = true
    return true
  }

  reset(): void {
    this.used = false
  }
}

/**
 * The agent failed to join or left while the room itself is still up: a fresh room can recover that.
 * A disconnected room is a different failure (idle timeout, network) and is never retried automatically.
 */
export function shouldAutoRetry(agentState: string, connectionState: ConnectionState, budget: RetryBudget): boolean {
  return agentState === "failed" && connectionState !== ConnectionState.Disconnected && budget.available
}

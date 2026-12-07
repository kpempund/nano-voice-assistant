export const IDLE_TIMEOUT_MS = 600_000

/** Calls onIdle once, timeoutMs after the last touch (or construction). */
export class IdleTimer {
  private handle: ReturnType<typeof setTimeout> | undefined
  private disposed = false

  private readonly timeoutMs: number
  private readonly onIdle: () => void

  constructor(timeoutMs: number, onIdle: () => void) {
    this.timeoutMs = timeoutMs
    this.onIdle = onIdle
    this.touch()
  }

  touch(): void {
    if (this.disposed) return
    clearTimeout(this.handle)
    this.handle = setTimeout(() => {
      this.handle = undefined
      this.onIdle()
    }, this.timeoutMs)
  }

  dispose(): void {
    this.disposed = true
    clearTimeout(this.handle)
    this.handle = undefined
  }
}

import { invoke } from "@tauri-apps/api/core"
import { emitTo as tauriEmitTo } from "@tauri-apps/api/event"
import { getCurrentWebviewWindow } from "@tauri-apps/api/webviewWindow"

export function isDesktop(): boolean {
  return "__TAURI_INTERNALS__" in window
}

export function call<T>(cmd: string, args?: Record<string, unknown>): Promise<T> {
  return invoke<T>(cmd, args)
}

export function listen<T>(event: string, fn: (payload: T) => void, onListening?: () => void): () => void {
  let stopped = false
  // This window's own listener: the global one also gets events sent to the other window.
  const unlisten = getCurrentWebviewWindow().listen<T>(event, (e) => {
    if (!stopped) fn(e.payload)
  })
  unlisten.then(
    () => {
      if (!stopped) onListening?.()
    },
    (err) => console.error(`could not listen for ${event}`, err),
  )
  return () => {
    if (stopped) return
    stopped = true
    // A failure to listen is logged above, and leaves nothing to stop.
    void unlisten.then((off) => off(), () => {})
  }
}

export function emitTo(label: "main" | "popup", event: string, payload: unknown): void {
  tauriEmitTo(label, event, payload).catch((err) => console.error(`could not emit ${event}`, err))
}

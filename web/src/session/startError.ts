/** True when `session.start` failed because the browser/user denied microphone access. */
export function isMicPermissionError(err: unknown): boolean {
  if (err === null || typeof err !== "object") return false
  const { name, message } = err as { name?: unknown; message?: unknown }
  if (name === "NotAllowedError" || name === "PermissionDeniedError" || name === "SecurityError") return true
  return typeof message === "string" && /permission (denied|dismissed)|not allowed/i.test(message)
}

export const MIC_BLOCKED = "The microphone is blocked. Allow it in Windows settings, then press again"

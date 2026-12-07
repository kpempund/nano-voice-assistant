/** Defensive text coercion for untrusted card/detail fields. */
export function text(v: unknown): string {
  if (typeof v === "string") return v
  if (typeof v === "number" && Number.isFinite(v)) return String(v)
  return ""
}

export function display(v: unknown): string {
  if (Array.isArray(v)) return v.map(display).filter(Boolean).join(", ")
  if (typeof v === "boolean") return String(v)
  if (v !== null && typeof v === "object") {
    try {
      return JSON.stringify(v)
    } catch {
      return ""
    }
  }
  return text(v)
}

const dateFmt = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" })

export function formatStart(iso: string): string {
  const d = new Date(iso)
  return Number.isNaN(d.getTime()) ? iso : dateFmt.format(d)
}

export function formatDuration(seconds: number | null): string {
  if (seconds === null) return "open"
  const s = Math.max(0, Math.round(seconds))
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`
}

/** "key value" pairs of an untrusted config object as plain text; "" when there is nothing to show. */
export function formatConfig(config: unknown): string {
  if (config === null || typeof config !== "object" || Array.isArray(config)) return ""
  return Object.entries(config)
    .map(([k, v]) => {
      if (typeof v === "string" || typeof v === "number" || typeof v === "boolean") return `${k} ${v}`
      try {
        return `${k} ${JSON.stringify(v)}`
      } catch {
        return `${k} ?`
      }
    })
    .join(" · ")
}

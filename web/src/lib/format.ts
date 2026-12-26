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

export function formatUptime(seconds: number): string {
  const m = Math.floor(seconds / 60)
  const h = Math.floor(m / 60)
  return h >= 24 ? `${Math.floor(h / 24)}d ${h % 24}h` : `${h}h ${m % 60}m`
}

const DATE_ONLY = /^\d{4}-\d{2}-\d{2}$/
const clockFmt = new Intl.DateTimeFormat("en-GB", { hour: "2-digit", minute: "2-digit" })
const dayFmt = new Intl.DateTimeFormat("en-GB", { weekday: "short", day: "numeric", month: "short" })

/** Calendar dates without a time mean that day here, not midnight UTC. */
const eventDate = (start: string) => new Date(DATE_ONLY.test(start) ? `${start}T00:00:00` : start)

/** Start time; an event that began before today has no start time worth showing. */
export function eventTime(start: string, now = new Date()): string {
  if (DATE_ONLY.test(start)) return "All day"
  const d = eventDate(start)
  if (Number.isNaN(d.getTime())) return start
  return d < new Date(now.getFullYear(), now.getMonth(), now.getDate()) ? "Now" : clockFmt.format(d)
}

/** "Today", "Tomorrow" or "Mon, 21 Dec". An event already under way counts as today. */
export function eventDay(start: string, now = new Date()): string {
  const d = eventDate(start)
  if (Number.isNaN(d.getTime())) return ""
  const midnight = (offset: number) => new Date(now.getFullYear(), now.getMonth(), now.getDate() + offset).getTime()
  if (d.getTime() < midnight(1)) return "Today"
  if (d.getTime() < midnight(2)) return "Tomorrow"
  return dayFmt.format(d)
}

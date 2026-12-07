import type { CardItem } from "@/agent/events"
import { Card, CardContent } from "@/components/ui/card"
import { text } from "./text"

const DATE_ONLY = /^\d{4}-\d{2}-\d{2}$/

function time(raw: string): string | null {
  const t = Date.parse(raw)
  if (Number.isNaN(t)) return null
  return new Date(t).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", hour12: false, hourCycle: "h23" })
}

const dayFmt = new Intl.DateTimeFormat("en-GB", { weekday: "short", day: "numeric", month: "short" })

function dayKey(t: number): string {
  const d = new Date(t)
  return `${d.getFullYear()}-${d.getMonth()}-${d.getDate()}`
}

function when(start: string, end: string, withDay: boolean): string {
  if (DATE_ONLY.test(start)) return `${start} all day`
  const s = time(start)
  if (s === null) return start
  const e = end ? time(end) : null
  const range = e === null ? s : `${s}–${e}`
  return withDay ? `${dayFmt.format(new Date(Date.parse(start)))} ${range}` : range
}

/** Timed items need a day label when any is not today, or when the list spans several days. */
function needsDay(items: CardItem[]): boolean {
  const days = new Set<string>()
  for (const it of items) {
    const start = text(it.start)
    const t = DATE_ONLY.test(start) ? NaN : Date.parse(start)
    if (!Number.isNaN(t)) days.add(dayKey(t))
  }
  return days.size > 1 || (days.size === 1 && !days.has(dayKey(Date.now())))
}

export function EventsCard({ items }: { items: CardItem[] }) {
  const withDay = needsDay(items)
  return (
    <Card size="sm">
      <CardContent>
        <ul className="flex flex-col gap-1.5 text-sm">
          {items.map((it, i) => (
            <li key={`${text(it.id)}-${i}`} className="flex gap-3">
              <span className="shrink-0 tabular-nums text-muted-foreground line-clamp-2 break-words">
                {when(text(it.start), text(it.end), withDay)}
              </span>
              <span className="min-w-0 line-clamp-2 break-words">{text(it.title) || "(no title)"}</span>
            </li>
          ))}
        </ul>
      </CardContent>
    </Card>
  )
}

import type { CardItem } from "@/agent/events"
import { Card, CardContent } from "@/components/ui/card"
import { text } from "./text"

const DATE_ONLY = /^\d{4}-\d{2}-\d{2}$/

function time(raw: string): string | null {
  const t = Date.parse(raw)
  if (Number.isNaN(t)) return null
  return new Date(t).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", hour12: false, hourCycle: "h23" })
}

function when(start: string, end: string): string {
  if (DATE_ONLY.test(start)) return `${start} all day`
  const s = time(start)
  if (s === null) return start
  const e = end ? time(end) : null
  return e === null ? s : `${s}–${e}`
}

export function EventsCard({ items }: { items: CardItem[] }) {
  return (
    <Card size="sm">
      <CardContent>
        <ul className="flex flex-col gap-1.5 text-sm">
          {items.map((it, i) => (
            <li key={`${text(it.id)}-${i}`} className="flex gap-3">
              <span className="shrink-0 tabular-nums text-muted-foreground line-clamp-2 break-words">
                {when(text(it.start), text(it.end))}
              </span>
              <span className="min-w-0 line-clamp-2 break-words">{text(it.title) || "(no title)"}</span>
            </li>
          ))}
        </ul>
      </CardContent>
    </Card>
  )
}

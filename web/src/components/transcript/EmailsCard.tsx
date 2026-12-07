import type { CardItem } from "@/agent/events"
import { Card, CardContent } from "@/components/ui/card"
import { text } from "./text"

export function EmailsCard({ items }: { items: CardItem[] }) {
  return (
    <Card size="sm">
      <CardContent>
        <ul className="flex flex-col gap-2 text-sm">
          {items.map((it, i) => (
            <li key={`${text(it.id)}-${i}`} className="flex flex-col">
              <span className="flex justify-between gap-3 text-xs text-muted-foreground">
                <span className="min-w-0 line-clamp-2 break-words">{text(it.sender)}</span>
                <span className="shrink-0 line-clamp-2 break-words">{text(it.date)}</span>
              </span>
              <span className="line-clamp-2 break-words">{text(it.subject) || "(no subject)"}</span>
            </li>
          ))}
        </ul>
      </CardContent>
    </Card>
  )
}

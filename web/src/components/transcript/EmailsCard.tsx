import type { CardItem } from "@/agent/events"
import { text } from "./text"

export function EmailsCard({ items }: { items: CardItem[] }) {
  return (
    <ul className="ev">
      {items.map((it, i) => (
        <li key={`${text(it.id)}-${i}`} className="flex-col !gap-0">
          <span className="flex justify-between gap-3 self-stretch text-[13px] text-muted-foreground">
            <span className="min-w-0 line-clamp-2 break-words">{text(it.sender)}</span>
            <span className="shrink-0 line-clamp-2 break-words">{text(it.date)}</span>
          </span>
          <span className="line-clamp-2 break-words">{text(it.subject) || "(no subject)"}</span>
        </li>
      ))}
    </ul>
  )
}

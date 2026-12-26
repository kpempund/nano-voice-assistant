import { useEffect } from "react"
import { Link } from "react-router"
import { useUpcoming } from "@/api/queries"
import { eventDay, eventTime } from "@/lib/format"
import { useNano } from "@/session/NanoSessionProvider"
import { Panel } from "./Panel"

export function NextUpPanel() {
  const { data, error, refetch } = useUpcoming()
  const { events } = useNano()
  // Nano just changed the calendar, so do not wait for the next poll.
  const edits = Object.values(events.confirms).filter(
    (r) => r.state === "DONE" && r.action?.tool === "manage_event",
  ).length
  useEffect(() => {
    if (edits > 0) void refetch()
  }, [edits, refetch])

  const items = data?.status === "ok" ? data.items : []
  const first = items[0]
  let note: React.ReactNode = null
  if (error || data?.status === "unavailable") note = "Calendar is not responding"
  else if (!data) note = "Loading…"
  else if (data.status === "signed_out")
    note = (
      <Link to="/connections" className="link">
        Sign in to Google to see your calendar
      </Link>
    )
  else if (!first) note = "Nothing in the next 7 days"

  let summary = ""
  if (!note && first) {
    const day = eventDay(first.start)
    summary = `${day === "Today" ? "" : `${day} `}${eventTime(first.start)} ${first.title}`
  }

  return (
    <Panel id="next" title="Next up" className="next" summary={<span className="txt">{summary}</span>}>
      {note ? (
        <p className="note">{note}</p>
      ) : (
        <ul className="ev">
          {items.map((it) => (
            <li key={it.id}>
              <time dateTime={it.start}>{eventTime(it.start)}</time>
              <span className="title line-clamp-2 break-words">{it.title || "(no title)"}</span>
              <span className="day">{eventDay(it.start)}</span>
            </li>
          ))}
        </ul>
      )}
    </Panel>
  )
}

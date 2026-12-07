import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react"
import { useSettings } from "@/api/queries"
import { activeConfirmId, buildTimeline } from "@/agent/timeline"
import { useNano } from "@/session/NanoSessionProvider"
import { ConfirmCard, type Decision } from "./ConfirmCard"
import { EmailsCard } from "./EmailsCard"
import { EventsCard } from "./EventsCard"
import { LatencyRow } from "./LatencyRow"
import { ToolChip } from "./ToolChip"

const STICK_PX = 80

/** True when the viewport is within 80 px of the bottom (keep auto-scrolling). */
export function shouldStick(scrollTop: number, scrollHeight: number, clientHeight: number): boolean {
  return scrollHeight - scrollTop - clientHeight <= STICK_PX
}

export function TranscriptPanel() {
  const { messages, events, rpc } = useNano()
  const settings = useSettings()
  const showLatency = settings.data?.latency_overlay === true
  const [now, setNow] = useState(() => Date.now())

  const hasLivePending = Object.values(events.confirms).some(
    (r) => r.state === "PENDING" && r.action !== undefined && r.expiresAt !== undefined && r.expiresAt > now,
  )
  useEffect(() => {
    if (!hasLivePending) return
    setNow(Date.now())
    const id = setInterval(() => setNow(Date.now()), 1000)
    return () => clearInterval(id)
  }, [hasLivePending])

  const timeline = useMemo(() => buildTimeline(messages, events), [messages, events])
  const activeId = activeConfirmId(events, now)

  const scroller = useRef<HTMLDivElement>(null)
  const stick = useRef(true)
  const onScroll = useCallback(() => {
    const el = scroller.current
    if (el) stick.current = shouldStick(el.scrollTop, el.scrollHeight, el.clientHeight)
  }, [])
  useLayoutEffect(() => {
    const el = scroller.current
    if (el && stick.current) el.scrollTop = el.scrollHeight
  }, [timeline])

  return (
    <div
      ref={scroller}
      onScroll={onScroll}
      className="flex max-h-[70vh] min-h-48 flex-col gap-3 overflow-y-auto rounded-xl border border-border p-4 leading-[1.7]"
    >
      {timeline.map((e) => {
        switch (e.kind) {
          case "message":
            return e.role === "user" ? (
              <p key={e.id} className="text-sm leading-[1.7]">
                <span className="text-muted-foreground">You: </span>
                <span data-testid="msg-user" className={e.streaming ? "italic opacity-70" : undefined}>
                  {e.text}
                </span>
              </p>
            ) : (
              <p key={e.id} className="text-sm leading-[1.7]">
                <span className="text-accent-brand">Nano: </span>
                <span data-testid="msg-agent">{e.text}</span>
              </p>
            )
          case "tool":
            return (
              <div key={e.key}>
                <ToolChip name={e.name} status={e.status} />
              </div>
            )
          case "card":
            return e.card === "events" ? (
              <EventsCard key={e.key} items={e.items} />
            ) : (
              <EmailsCard key={e.key} items={e.items} />
            )
          case "confirm": {
            const record = events.confirms[e.actionId]
            if (!record) return null
            return (
              <ConfirmCard
                key={e.key}
                record={record}
                active={activeId === record.id}
                onDecision={(decision: Decision) =>
                  rpc("confirm_decision", JSON.stringify({ action_id: record.id, decision }), 20000)
                }
              />
            )
          }
          case "latency":
            return showLatency ? <LatencyRow key={e.key} latency={e.latency} /> : null
        }
      })}
    </div>
  )
}

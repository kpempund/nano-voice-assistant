import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react"
import { useSettings } from "@/api/queries"
import { activeTaskId, buildTimeline } from "@/agent/timeline"
import { Icon } from "@/components/Icon"
import { useResize } from "@/lib/useResize"
import { useNano } from "@/session/NanoSessionProvider"
import { ConfirmCard } from "./ConfirmCard"
import { EmailsCard } from "./EmailsCard"
import { EventsCard } from "./EventsCard"
import { LatencyRow } from "./LatencyRow"
import { TaskCard } from "./TaskCard"
import { ToolChip } from "./ToolChip"
import { useActiveConfirm } from "./useActiveConfirm"

const STICK_PX = 80

/** True when the viewport is within 80 px of the bottom (keep auto-scrolling). */
export function shouldStick(scrollTop: number, scrollHeight: number, clientHeight: number): boolean {
  return scrollHeight - scrollTop - clientHeight <= STICK_PX
}

/** Thai puts spaces between phrases, so keep each phrase on one line where it fits. */
function Phrases({ text }: { text: string }) {
  if (!/[\u0e00-\u0e7f]/.test(text)) return text
  return text.split(" ").map((phrase, i) => (
    <span key={i}>
      {i > 0 ? " " : null}
      <span className="ph">{phrase}</span>
    </span>
  ))
}

const never = () => Promise.reject(new Error("not active"))

export function TranscriptPanel() {
  const { messages, events, pttState } = useNano()
  const settings = useSettings()
  const showLatency = settings.data?.latency_overlay === true
  const taskId = activeTaskId(events) // in the side column while it runs
  const activeId = useActiveConfirm()?.id // shown in the approval panel instead

  const rows = useMemo(
    () =>
      buildTimeline(messages, events).filter(
        (e) => (e.kind !== "latency" || showLatency) && (e.kind !== "confirm" || e.actionId !== activeId) &&
          (e.kind !== "task" || e.taskId !== taskId),
      ),
    [messages, events, showLatency, activeId, taskId],
  )

  const scroller = useRef<HTMLDivElement>(null)
  const stick = useRef(true)
  const moving = useRef<ReturnType<typeof setTimeout>>(undefined)
  const [edge, setEdge] = useState({ up: false, down: false, scrolls: false, far: false })

  const measure = useCallback(() => {
    const el = scroller.current
    if (!el) return
    const { scrollTop, scrollHeight, clientHeight } = el
    const next = {
      up: scrollTop > 2,
      down: scrollHeight - scrollTop - clientHeight > 2,
      scrolls: scrollHeight > clientHeight + 1,
      far: !shouldStick(scrollTop, scrollHeight, clientHeight),
    }
    setEdge((prev) =>
      prev.up === next.up && prev.down === next.down && prev.scrolls === next.scrolls && prev.far === next.far
        ? prev
        : next,
    )
  }, [])

  const toLatest = useCallback(() => {
    const el = scroller.current
    if (el) el.scrollTop = el.scrollHeight
    measure()
  }, [measure])

  const onScroll = () => {
    const el = scroller.current
    if (!el) return
    stick.current = shouldStick(el.scrollTop, el.scrollHeight, el.clientHeight)
    el.dataset.moving = ""
    clearTimeout(moving.current)
    moving.current = setTimeout(() => delete el.dataset.moving, 700)
    measure()
  }
  useEffect(() => () => clearTimeout(moving.current), [])

  useLayoutEffect(() => {
    if (stick.current) toLatest()
    else measure()
  }, [rows, toLatest, measure])
  // Starting to talk always brings the newest message into view.
  useEffect(() => {
    if (pttState !== "holding") return
    stick.current = true
    toLatest()
  }, [pttState, toLatest])
  useResize(
    scroller,
    useCallback(() => (stick.current ? toLatest() : measure()), [toLatest, measure]),
  )

  return (
    <aside className="panel log" aria-label="Conversation">
      <h2>Conversation</h2>
      <div
        ref={scroller}
        onScroll={onScroll}
        className={`scr ${edge.up ? "up" : ""} ${edge.down ? "down" : ""}`}
        role="region"
        aria-label="Messages"
        tabIndex={edge.scrolls ? 0 : undefined}
      >
        {rows.length === 0 ? (
          <p className="muted text-[15px]">
            Hold the button and speak. What you say and what Nano answers will appear here.
          </p>
        ) : (
          <div className="msgs">
            {rows.map((e) => {
              switch (e.kind) {
                case "message":
                  return e.role === "user" ? (
                    <div key={e.id} className="user">
                      <span className="who">You</span>
                      <span data-testid="msg-user" className={e.streaming ? "partial" : undefined}>
                        {e.text}
                      </span>
                    </div>
                  ) : (
                    <div key={e.id} className="nano">
                      <span className="who">Nano</span>
                      <span data-testid="msg-agent">
                        <Phrases text={e.text} />
                      </span>
                    </div>
                  )
                case "tool":
                  return <ToolChip key={e.key} name={e.name} status={e.status} />
                case "card":
                  return e.card === "events" ? (
                    <EventsCard key={e.key} items={e.items} />
                  ) : (
                    <EmailsCard key={e.key} items={e.items} />
                  )
                case "confirm": {
                  const record = events.confirms[e.actionId]
                  return record ? <ConfirmCard key={e.key} record={record} active={false} onDecision={never} /> : null
                }
                case "task":
                  return <TaskCard key={e.key} record={events.tasks[e.taskId]} />
                case "latency":
                  return <LatencyRow key={e.key} latency={e.latency} />
              }
            })}
          </div>
        )}
      </div>
      <button
        type="button"
        className={`jump ${edge.far ? "on" : ""}`}
        onClick={() => {
          stick.current = true
          const el = scroller.current
          const calm = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches
          el?.scrollTo?.({ top: el.scrollHeight, behavior: calm ? "auto" : "smooth" })
        }}
      >
        <Icon name="down" />
        Latest
      </button>
    </aside>
  )
}

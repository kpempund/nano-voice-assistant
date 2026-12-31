import { useEffect, useRef, useState } from "react"
import { toast } from "sonner"
import type { TaskState } from "@/agent/events"
import { activeTaskId, type TaskRecord } from "@/agent/timeline"
import { toastNoResponse } from "@/lib/errors"
import { useNano } from "@/session/NanoSessionProvider"

const ENDS: Partial<Record<TaskState, string>> = {
  done: "Done",
  failed: "Could not finish",
  stopped: "Stopped",
}

/** Work inside one app: with `onStop` it is the live card, without it the note left in the conversation. */
export function TaskCard({ record, onStop }: { record: TaskRecord; onStop?: () => Promise<string> }) {
  const [busy, setBusy] = useState(false)
  const mounted = useRef(true)
  useEffect(() => {
    mounted.current = true
    return () => {
      mounted.current = false
    }
  }, [])

  async function stop() {
    if (!onStop) return
    setBusy(true)
    try {
      const res = await onStop()
      if (res !== "ok") toast.error(res)
    } catch (err) {
      toastNoResponse(err)
    } finally {
      if (mounted.current) setBusy(false)
    }
  }

  const { app, goal, state, step, steps_done } = record
  const live = onStop !== undefined
  return (
    <div
      className={`task ${live ? "panel" : "past"} ${state}`}
      role={live ? "region" : undefined}
      aria-label={live ? "Task" : undefined}
    >
      <header>
        <span>{app}</span>
        <span className="num">{!live ? ENDS[state] : steps_done > 0 ? `${steps_done} ${steps_done === 1 ? "step" : "steps"}` : null}</span>
      </header>
      <p>{goal}</p>
      {live ? (
        <>
          <p className="step">{state === "waiting" ? "Waiting for your answer" : step || "Looking at the window"}</p>
          <button type="button" disabled={busy} onClick={stop}>
            Stop
          </button>
        </>
      ) : null}
    </div>
  )
}

export function TaskPanel() {
  const { events, rpc } = useNano()
  const id = activeTaskId(events)
  if (id === null) return null
  return <TaskCard key={id} record={events.tasks[id]} onStop={() => rpc("stop_pc_task", "", 10000)} />
}

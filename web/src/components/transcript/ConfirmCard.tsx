import { useEffect, useRef, useState } from "react"
import { toast } from "sonner"
import type { ConfirmRecord } from "@/agent/timeline"
import { toastNoResponse } from "@/lib/errors"
import { display } from "./text"

export type Decision = "approve" | "cancel"

const BADGES: Record<string, string> = {
  EXECUTING: "Running…",
  DONE: "Done",
  FAILED: "Failed",
  CANCELLED: "Cancelled",
}

function question(tool: string, details: Record<string, unknown>): string {
  if (tool === "send_gmail_message") return "Send this email?"
  if (tool === "draft_gmail_message") return "Save this draft?"
  if (tool === "press") return "Allow this step?"
  if (tool === "pc_task") return "Start this task?"
  if (tool === "type_text") return "Type this text?"
  if (tool === "run_command") return "Run this command?"
  if (tool === "change_file") return "Write this file?"
  if (tool === "manage_event") {
    const action = display(details?.action)
    if (action === "create") return "Add this event?"
    if (action === "delete") return "Delete this event?"
    return "Change this event?"
  }
  return "Go ahead?"
}

function Row({ label, value, clamp }: { label: string; value: string; clamp?: boolean }) {
  return (
    <div className="contents">
      <dt>{label}</dt>
      <dd className={clamp ? "line-clamp-4" : undefined}>{value}</dd>
    </div>
  )
}

function Details({ tool, details }: { tool: string; details: Record<string, unknown> }) {
  const d = details && typeof details === "object" ? details : {}
  if (tool === "send_gmail_message" || tool === "draft_gmail_message") {
    return (
      <dl>
        <Row label="To" value={display(d.to)} />
        {display(d.cc) && <Row label="Cc" value={display(d.cc)} />}
        <Row label="Subject" value={display(d.subject)} />
        <dt>Message</dt>
        <dd>
          <pre className="scr">{display(d.body)}</pre>
        </dd>
      </dl>
    )
  }
  if (tool === "run_command" || tool === "change_file") {
    // Line breaks matter here: what you approve must look like what runs.
    const blocks = tool === "run_command" ? { Command: d.command } : { Replaces: d.old_text, Text: d.text }
    return (
      <dl>
        {display(d.path) && <Row label="File" value={display(d.path)} />}
        {Object.entries(blocks).map(([label, value]) =>
          display(value) ? (
            <div key={label} className="contents">
              <dt>{label}</dt>
              <dd>
                <pre className="scr">{display(value)}</pre>
              </dd>
            </div>
          ) : null,
        )}
      </dl>
    )
  }
  if (tool === "manage_event") {
    return (
      <dl>
        <Row label="Action" value={display(d.action)} />
        <Row label="Title" value={display(d.summary) || display(d.title) || display(d.event_id)} />
        <Row label="Start" value={display(d.start_time)} />
        <Row label="End" value={display(d.end_time)} />
        {display(d.location) && <Row label="Location" value={display(d.location)} />}
        {display(d.description) && (
          <Row label="Description" value={display(d.description)} clamp />
        )}
        <Row label="Attendees" value={display(d.attendees)} />
      </dl>
    )
  }
  return (
    <dl>
      {Object.entries(d).map(([k, val]) => (
        <Row key={k} label={k} value={display(val)} />
      ))}
    </dl>
  )
}

export function ConfirmCard({
  record,
  active,
  onDecision,
}: {
  record: ConfirmRecord
  active: boolean
  onDecision: (decision: Decision) => Promise<string>
}) {
  const [now, setNow] = useState(() => Date.now())
  const [busy, setBusy] = useState(false)
  const mounted = useRef(true)

  useEffect(() => {
    mounted.current = true
    return () => {
      mounted.current = false
    }
  }, [])

  const ticking = record.state === "PENDING" && record.expiresAt !== undefined && now < record.expiresAt
  useEffect(() => {
    if (!ticking) return
    setNow(Date.now())
    const id = setInterval(() => setNow(Date.now()), 1000)
    return () => clearInterval(id)
  }, [ticking])

  const remaining = record.expiresAt === undefined ? 0 : Math.max(0, Math.ceil((record.expiresAt - now) / 1000))
  const pending = record.state === "PENDING"
  const expired = pending && remaining <= 0
  const showButtons = pending && active && !expired

  async function decide(decision: Decision) {
    setBusy(true)
    try {
      const res = await onDecision(decision)
      if (res !== "ok") toast.error(res.startsWith("error:") ? res.slice(6).trim() : res)
    } catch (err) {
      toastNoResponse(err)
    } finally {
      if (mounted.current) setBusy(false)
    }
  }

  const badge = expired ? "Expired" : pending ? (active ? null : "Superseded") : BADGES[record.state]
  const { action } = record

  return (
    <div
      className={`ask ${active ? "panel" : "past"}`}
      role={active ? "region" : undefined}
      aria-label={active ? "Approval" : undefined}
    >
      <header>
        <span>{action && showButtons ? question(action.tool, action.details) : "Confirm"}</span>
        {showButtons ? <span className="num shrink-0">{remaining} s</span> : badge && <span className="shrink-0">{badge}</span>}
      </header>
      {action ? (
        // One box, so the popup can scroll it between the header and the buttons.
        <div className="body">
          <p className="what">{action.summary}</p>
          <Details tool={action.tool} details={action.details} />
        </div>
      ) : null}
      {showButtons ? (
        <footer>
          <button type="button" disabled={busy} onClick={() => decide("cancel")}>
            Cancel
          </button>
          <button type="button" disabled={busy} onClick={() => decide("approve")}>
            Approve
          </button>
        </footer>
      ) : null}
    </div>
  )
}

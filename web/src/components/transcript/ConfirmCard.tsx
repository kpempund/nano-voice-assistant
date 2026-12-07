import { useEffect, useRef, useState } from "react"
import { toast } from "sonner"
import type { ConfirmRecord } from "@/agent/timeline"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardFooter, CardHeader, CardTitle } from "@/components/ui/card"
import { toastNoResponse } from "@/lib/errors"
import { display } from "./text"

export type Decision = "approve" | "cancel"

const BADGES: Record<string, string> = {
  EXECUTING: "Running…",
  DONE: "Done",
  FAILED: "Failed",
  CANCELLED: "Cancelled",
}

function Row({ label, value, clamp }: { label: string; value: string; clamp?: boolean }) {
  return (
    <div className="flex gap-2">
      <dt className="shrink-0 text-muted-foreground">{label}</dt>
      <dd className={clamp ? "min-w-0 line-clamp-4 break-words" : "min-w-0 break-words"}>{value}</dd>
    </div>
  )
}

function Details({ tool, details }: { tool: string; details: Record<string, unknown> }) {
  const d = details && typeof details === "object" ? details : {}
  if (tool === "send_gmail_message" || tool === "draft_gmail_message") {
    return (
      <>
      <dl className="flex flex-col gap-1 text-sm">
        <Row label="To" value={display(d.to)} />
        {display(d.cc) && <Row label="Cc" value={display(d.cc)} />}
        <Row label="Subject" value={display(d.subject)} />
      </dl>
      <pre className="mt-1 max-h-[12lh] overflow-y-auto whitespace-pre-wrap break-words font-[inherit] text-sm">
        {display(d.body)}
      </pre>
      </>
    )
  }
  if (tool === "manage_event") {
    return (
      <dl className="flex flex-col gap-1 text-sm">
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
    <dl className="flex flex-col gap-1 text-sm">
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

  return (
    <Card size="sm" className="border-warn/40">
      <CardHeader>
        <CardTitle className="flex items-center justify-between gap-2">
          <span className="min-w-0 break-words">
            Confirm
            {record.action ? <> · <span>{record.action.summary}</span></> : null}
          </span>
          {pending && !expired && <span className="shrink-0 tabular-nums text-xs text-muted-foreground">{remaining}s</span>}
        </CardTitle>
      </CardHeader>
      {record.action && (
        <CardContent>
          <Details tool={record.action.tool} details={record.action.details} />
        </CardContent>
      )}
      <CardFooter className="justify-end gap-2">
        {showButtons ? (
          <>
            <Button variant="outline" size="sm" disabled={busy} onClick={() => decide("cancel")}>
              Cancel
            </Button>
            <Button size="sm" disabled={busy} onClick={() => decide("approve")}>
              Approve
            </Button>
          </>
        ) : (
          badge && <Badge variant="secondary">{badge}</Badge>
        )}
      </CardFooter>
    </Card>
  )
}

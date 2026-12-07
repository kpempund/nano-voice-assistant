import { Loader2, Wrench } from "lucide-react"
import type { ToolStatus } from "@/agent/events"

export function ToolChip({ name, status }: { name: string; status: ToolStatus }) {
  return (
    <span className="inline-flex items-center gap-1.5 rounded-full border border-border px-2.5 py-0.5 text-xs text-muted-foreground">
      <Wrench className="size-3" aria-hidden />
      <span>{name}</span>
      {status === "running" ? (
        <Loader2 className="size-3 animate-spin" aria-label="running" />
      ) : status === "done" ? (
        <span className="text-ok" aria-label="done">✓</span>
      ) : (
        <span className="text-danger" aria-label="error">✗</span>
      )}
    </span>
  )
}

import { Link } from "react-router"
import { useHealth } from "@/api/queries"
import { ApiError } from "@/api/client"
import { mergeHealth, type PillName, type PillStatus } from "@/agent/health"
import { useNano } from "@/session/NanoSessionProvider"
import { cn } from "@/lib/utils"

const LABELS: [PillName, string][] = [
  ["livekit", "LiveKit"],
  ["agent", "Agent"],
  ["asr", "ASR"],
  ["google", "Google"],
]

const DOT: Record<PillStatus, string> = {
  ok: "bg-ok",
  warn: "bg-warn",
  down: "bg-danger",
  unknown: "bg-muted-foreground",
}

export function HealthPills() {
  const { agentHealth } = useNano()
  const health = useHealth()
  const unreachable = health.error instanceof ApiError && health.error.status === 0
  const pills = mergeHealth(
    {
      data: health.data,
      fetchedAt: health.data ? health.dataUpdatedAt : undefined,
      unreachable,
    },
    agentHealth ?? {},
  )

  return (
    <div id="health-pills" className="flex flex-1 flex-wrap items-center gap-3 text-xs text-muted-foreground">
      {LABELS.map(([name, label]) => {
        const { status, detail } = pills[name]
        const body = (
          <>
            <span aria-hidden className={cn("size-2 rounded-full", DOT[status])} />
            {label}
          </>
        )
        const cls = "flex items-center gap-1.5"
        return status === "down" || status === "unknown" ? (
          <Link key={name} to="/connections" title={detail} className={cn(cls, "hover:text-foreground")}>
            {body}
          </Link>
        ) : (
          <span key={name} title={detail} className={cls}>
            {body}
          </span>
        )
      })}
    </div>
  )
}

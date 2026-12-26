import { Link } from "react-router"
import { ApiError } from "@/api/client"
import { useHealth } from "@/api/queries"
import { mergeHealth, type PillName, type PillStatus } from "@/agent/health"
import { useNano } from "@/session/NanoSessionProvider"
import { Panel } from "./Panel"

const SERVICES: { name: PillName; label: string; ok: string; down: string }[] = [
  { name: "livekit", label: "LiveKit", ok: "Connected", down: "Offline" },
  { name: "agent", label: "Agent", ok: "Ready", down: "Offline" },
  { name: "asr", label: "Speech recognition", ok: "Ready", down: "Offline" },
  { name: "google", label: "Google", ok: "Connected", down: "Sign in" },
]
const WORST_FIRST: PillStatus[] = ["down", "warn", "unknown"]

export function ConnectionsPanel() {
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

  const troubled = SERVICES.filter((s) => pills[s.name].status !== "ok").length
  const worst = WORST_FIRST.find((st) => SERVICES.some((s) => pills[s.name].status === st)) ?? "ok"
  const note = troubled ? `${troubled} of ${SERVICES.length} need attention` : "All connected"

  return (
    <Panel
      id="connections"
      title="Connections"
      className="sys"
      summary={
        <>
          <span className={`dot ${worst}`} title={note} aria-hidden />
          <span className="sr-only">{note}</span>
        </>
      }
    >
      <ul>
        {SERVICES.map(({ name, label, ok, down }) => {
          const { status, detail } = pills[name]
          return (
            <li key={name} title={status === "ok" ? ok : detail || undefined}>
              <span className="name">{label}</span>
              {status === "ok" ? (
                <span className="sr-only">{ok}</span>
              ) : status === "warn" ? (
                <span className="why">Loading</span>
              ) : (
                <Link to="/connections" className="why link" aria-label={`${label}: ${status === "down" ? down : "No signal"}`}>
                  {status === "down" ? down : "No signal"}
                </Link>
              )}
              <span className={`dot ${status}`} aria-hidden />
            </li>
          )
        })}
      </ul>
    </Panel>
  )
}

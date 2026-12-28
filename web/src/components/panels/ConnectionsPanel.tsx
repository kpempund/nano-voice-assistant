import { Link } from "react-router"
import { ApiError } from "@/api/client"
import { useHealth } from "@/api/queries"
import { mergeHealth, type PillName, type PillStatus } from "@/agent/health"
import { useNano } from "@/session/NanoSessionProvider"
import { Panel } from "./Panel"

interface Service {
  name: PillName
  label: string
  ok: string
  down: string
  help?: string // shown instead of a link: nothing on the Connections page fixes it
}

const SERVICES: Service[] = [
  { name: "livekit", label: "LiveKit", ok: "Connected", down: "Offline" },
  { name: "agent", label: "Agent", ok: "Ready", down: "Offline" },
  { name: "asr", label: "Speech recognition", ok: "Ready", down: "Offline" },
  { name: "google", label: "Google", ok: "Connected", down: "Sign in" },
  { name: "pc", label: "PC control", ok: "Online", down: "Offline", help: "Start services/pc-control on this PC" },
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

  // PC control is optional: no row until the agent reports it
  const services = SERVICES.filter((s) => s.name !== "pc" || pills.pc.status !== "unknown")
  const troubled = services.filter((s) => pills[s.name].status !== "ok").length
  const worst = WORST_FIRST.find((st) => services.some((s) => pills[s.name].status === st)) ?? "ok"
  const note = troubled ? `${troubled} of ${services.length} need attention` : "All connected"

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
        {services.map(({ name, label, ok, down, help }) => {
          const { status, detail } = pills[name]
          const trouble = detail.startsWith("workspace-mcp unreachable") ? "Offline" : down // signing in would not help
          return (
            <li key={name} title={status === "ok" ? ok : help || detail || undefined}>
              <span className="name">{label}</span>
              {status === "ok" ? (
                <span className="sr-only">{ok}</span>
              ) : status === "warn" ? (
                <span className="why">Loading</span>
              ) : help ? (
                <span className="why">{down}</span>
              ) : (
                <Link to="/connections" className="why link" aria-label={`${label}: ${status === "down" ? trouble : "No signal"}`}>
                  {status === "down" ? trouble : "No signal"}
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

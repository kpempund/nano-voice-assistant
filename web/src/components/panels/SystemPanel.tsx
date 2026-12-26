import { useEffect, useState } from "react"
import { useSettings, useSystem } from "@/api/queries"
import { PROVIDERS } from "@/components/settings/llmOptions"
import { formatUptime } from "@/lib/format"
import { useNano } from "@/session/NanoSessionProvider"
import { Panel } from "./Panel"

const SAMPLES = 40
const HOT_PCT = 85
/** Speech is recognised on this machine and answered in the cloud (agent/nano/providers). */
const MODE = "Hybrid"

interface Reading {
  label: string
  pct: number
  value: string
}

function Spark({ samples }: { samples: number[] }) {
  const from = SAMPLES - samples.length
  const line = samples.map((v, i) => `${from + i},${(10 - v / 10).toFixed(2)}`).join(" ")
  return (
    <svg className="spark" viewBox={`0 0 ${SAMPLES - 1} 10`} preserveAspectRatio="none" aria-hidden>
      <polygon points={`${from},10 ${line} ${SAMPLES - 1},10`} />
      <polyline points={line} />
    </svg>
  )
}

export function SystemPanel() {
  const { data, dataUpdatedAt, error } = useSystem()
  const { events } = useNano()
  const settings = useSettings().data
  const model = settings ? settings[PROVIDERS[settings.llm_provider].modelKey] : "–"
  const [cpu, setCpu] = useState<number[]>([])
  const cpuNow = data?.cpu_pct
  useEffect(() => {
    if (typeof cpuNow === "number") setCpu((s) => [...s, cpuNow].slice(-SAMPLES))
  }, [cpuNow, dataUpdatedAt])

  const readings: Reading[] = []
  if (typeof cpuNow === "number") readings.push({ label: "CPU", pct: cpuNow, value: `${cpuNow}%` })
  if (data?.ram) {
    const { used_gb, total_gb } = data.ram
    readings.push({ label: "RAM", pct: (100 * used_gb) / total_gb, value: `${used_gb} / ${Math.round(total_gb)} GB` })
  }
  if (data?.gpu) {
    const { pct, vram_used_gb, vram_total_gb } = data.gpu
    readings.push({ label: "GPU", pct, value: `${pct}%` })
    readings.push({
      label: "VRAM",
      pct: (100 * vram_used_gb) / vram_total_gb,
      value: `${vram_used_gb} / ${Math.round(vram_total_gb)} GB`,
    })
  }

  const lastTurn = events.entries.findLast((e) => e.kind === "latency")
  const firstWord = lastTurn?.kind === "latency" ? lastTurn.latency.total_ms : null
  const facts: [string, string][] = [
    ["Mode", MODE],
    ["Model", model],
    ["Speed", firstWord === null ? "–" : `${(firstWord / 1000).toFixed(1)} s to first word`],
    ["Uptime", data && !error ? formatUptime(data.uptime_s) : "–"],
  ]

  return (
    <Panel
      id="system"
      title="System"
      summary={readings
        .filter((r) => r.label !== "VRAM")
        .map((r) => (
          <span key={r.label} className={`mini ${r.pct > HOT_PCT ? "hot" : ""}`} title={`${r.label} ${Math.round(r.pct)}%`}>
            {r.label}
            <span>
              <i style={{ width: `${r.pct}%` }} />
            </span>
          </span>
        ))}
    >
      {error ? <p className="note mb-2">No readings from the Nano API</p> : null}
      {error
        ? null
        : readings.map((r) => (
            <div key={r.label} className={`meter ${r.pct > HOT_PCT ? "hot" : ""}`}>
              <span>{r.label}</span>
              <b className="num">{r.value}</b>
              {r.label === "CPU" ? (
                <Spark samples={cpu} />
              ) : (
                <div className="track">
                  <i style={{ width: `${r.pct}%` }} />
                </div>
              )}
            </div>
          ))}
      {data && !error && !data.ram ? (
        <p className="note mb-2">CPU and RAM need host-stats running on Windows</p>
      ) : null}
      <dl className="facts">
        {facts.map(([k, v]) => (
          <div key={k} className="contents">
            <dt>{k}</dt>
            <dd className="num">{v}</dd>
          </div>
        ))}
      </dl>
    </Panel>
  )
}

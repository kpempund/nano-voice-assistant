import type { LatencyPayload } from "@/agent/events"

const v = (n: number | null) => (n === null ? "–" : String(n))

export function LatencyRow({ latency }: { latency: LatencyPayload }) {
  const total = latency.total_ms === null ? "–" : `${(latency.total_ms / 1000).toFixed(2)}s`
  return (
    <div data-testid="latency-row" className="text-xs tabular-nums text-muted-foreground">
      {`dev: asr ${v(latency.asr_ms)} · llm ${v(latency.llm_ttft_ms)} · tts ${v(latency.tts_first_ms)} = ${total}`}
    </div>
  )
}

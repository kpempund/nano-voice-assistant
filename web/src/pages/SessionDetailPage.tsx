import { Link, useParams } from "react-router"
import { useSessionDetail } from "@/api/queries"
import { ApiError } from "@/api/client"
import type { SessionTurn } from "@/api/types"
import { ApiErrorNotice } from "@/components/ApiErrorNotice"
import { LatencyRow } from "@/components/transcript/LatencyRow"
import { formatDuration, formatStart, formatConfig } from "@/lib/format"

const n = (x: number | null | undefined) => x ?? null

function Turn({ turn }: { turn: SessionTurn }) {
  const l = turn.latency_ms
  const userText = turn.user.cancelled ? "(cancelled)" : turn.user.final || "(empty)"
  return (
    <li className="space-y-2 rounded-md border border-border p-3">
      <p className="leading-[1.7]">{userText}</p>
      {turn.tool_calls.map((t, i) => (
        <div key={i} className="text-sm text-muted-foreground">
          <span>{`${t.server} · ${t.tool} · ${t.ms} ms · ${t.result_chars} chars`}</span>
          <details>
            <summary className="cursor-pointer">args</summary>
            <pre className="overflow-x-auto whitespace-pre-wrap break-words text-xs">{JSON.stringify(t.args, null, 2)}</pre>
          </details>
        </div>
      ))}
      {turn.pending_actions.map((a, i) => (
        <p key={i} className="text-sm text-muted-foreground">
          {`${a.tool} · ${a.state} · decided by ${a.decided_by ?? "–"}`}
        </p>
      ))}
      {turn.agent.text || turn.agent.interrupted ? (
        <p className="leading-[1.7]">
          {turn.agent.text}
          {turn.agent.interrupted && (
            <span className="ml-2 rounded bg-warn/15 px-1.5 py-0.5 text-xs text-warn">interrupted</span>
          )}
        </p>
      ) : null}
      <LatencyRow
        latency={{ asr_ms: n(l.asr_ms), llm_ttft_ms: n(l.llm_ttft_ms), tts_first_ms: n(l.tts_first_ms), total_ms: n(l.total_ms) }}
      />
    </li>
  )
}

function Back() {
  return (
    <Link to="/history" className="text-sm text-accent-brand hover:underline">
      ← History
    </Link>
  )
}

export default function SessionDetailPage() {
  const { sessionId = "" } = useParams()
  const { data, error, isLoading } = useSessionDetail(sessionId)

  if (error) {
    const status = error instanceof ApiError ? error.status : 0
    if (status === 404 || status === 409) {
      return (
        <main className="mx-auto max-w-3xl space-y-3 p-6">
          <p>{status === 404 ? "Session not found" : "This session file can't be read"}</p>
          <Back />
        </main>
      )
    }
    return (
      <main className="mx-auto max-w-3xl space-y-3 p-6">
        <ApiErrorNotice error={error} />
        <Back />
      </main>
    )
  }
  if (isLoading || !data) return <main className="p-6 text-sm text-muted-foreground">Loading…</main>

  const duration =
    data.ended_at === null ? null : (new Date(data.ended_at).getTime() - new Date(data.started_at).getTime()) / 1000
  const configText = formatConfig(data.config)
  return (
    <main className="mx-auto max-w-3xl space-y-4 p-6">
      <Back />
      <header className="space-y-1">
        <h1 className="text-xl font-semibold">{formatStart(data.started_at)}</h1>
        <p className="text-sm text-muted-foreground tabular-nums">
          <span>{formatDuration(Number.isNaN(duration) ? null : duration)}</span>
          {configText ? ` · ${configText}` : ""}
        </p>
      </header>
      <ol className="space-y-3">
        {data.turns.map((t) => (
          <Turn key={t.idx} turn={t} />
        ))}
      </ol>
    </main>
  )
}

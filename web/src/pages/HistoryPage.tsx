import { Link } from "react-router"
import { useSessions } from "@/api/queries"
import { ApiErrorNotice } from "@/components/ApiErrorNotice"
import { formatDuration, formatStart } from "@/lib/format"

export default function HistoryPage() {
  const { data, error, isLoading } = useSessions()
  return (
    <main className="mx-auto max-w-3xl space-y-4 p-6">
      <h1 className="text-xl font-semibold">History</h1>
      {error ? (
        <ApiErrorNotice error={error} />
      ) : isLoading || !data ? (
        <p className="text-sm text-muted-foreground">Loading…</p>
      ) : data.length === 0 ? (
        <p className="text-sm text-muted-foreground">No sessions yet</p>
      ) : (
        <table className="w-full text-sm">
          <thead>
            <tr className="border-b border-border text-left text-muted-foreground">
              <th className="py-2 pr-4 font-medium">Date</th>
              <th className="py-2 pr-4 font-medium">Duration</th>
              <th className="py-2 pr-4 font-medium">Turns</th>
              <th className="py-2 font-medium">Tools</th>
            </tr>
          </thead>
          <tbody>
            {data.map((s) => (
              <tr key={s.session_id} className="border-b border-border/50">
                <td className="py-2 pr-4">
                  <Link to={`/history/${encodeURIComponent(s.session_id)}`} className="text-accent-brand hover:underline">
                    {formatStart(s.started_at)}
                  </Link>
                </td>
                <td className="py-2 pr-4 tabular-nums">{formatDuration(s.duration_s)}</td>
                <td className="py-2 pr-4 tabular-nums">{s.turns}</td>
                <td className="py-2">{s.tools.length ? s.tools.join(", ") : "–"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </main>
  )
}

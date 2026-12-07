import { useMcp } from "@/api/queries"
import { ApiErrorNotice } from "@/components/ApiErrorNotice"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"

export function McpCard() {
  const { data, error } = useMcp()
  return (
    <Card>
      <CardHeader>
        <CardTitle>MCP servers</CardTitle>
      </CardHeader>
      <CardContent className="space-y-3">
        {error ? <ApiErrorNotice error={error} /> : null}
        {data?.error ? (
          <div role="alert" className="rounded-md border border-warn/40 bg-warn/10 p-3 text-sm">
            {data.error}
          </div>
        ) : null}
        {data && data.servers.length === 0 && !data.error ? (
          <p className="text-sm text-muted-foreground">No MCP servers configured.</p>
        ) : null}
        {data && data.servers.length > 0 ? (
          <table className="w-full text-left text-sm">
            <thead className="text-muted-foreground">
              <tr>
                <th className="py-1 pr-3 font-medium">Server</th>
                <th className="py-1 pr-3 font-medium">Tools</th>
                <th className="py-1 pr-3 font-medium">Missing</th>
                <th className="py-1 font-medium">Last error</th>
              </tr>
            </thead>
            <tbody>
              {data.servers.map((s) => (
                <tr key={s.name} className="border-t border-border align-top">
                  <td className="py-2 pr-3">
                    <span
                      role="img"
                      aria-label={s.ok ? "ok" : "failing"}
                      className={`mr-2 inline-block size-2 rounded-full ${s.ok ? "bg-ok" : "bg-danger"}`}
                    />
                    {s.name}
                  </td>
                  <td className="py-2 pr-3">{`${s.tools_available}/${s.tools_allowed} tools`}</td>
                  <td className="py-2 pr-3">{s.missing.join(", ")}</td>
                  <td className="py-2 break-words">{s.last_error}</td>
                </tr>
              ))}
            </tbody>
          </table>
        ) : null}
      </CardContent>
    </Card>
  )
}

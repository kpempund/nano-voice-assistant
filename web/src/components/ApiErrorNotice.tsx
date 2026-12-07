import { ApiError } from "@/api/client"
import { errorMessage } from "@/lib/errors"

export function ApiErrorNotice({ error }: { error: unknown }) {
  const detail = error instanceof ApiError ? error.detail : error instanceof Error ? errorMessage(error) : "unknown error"
  return (
    <div role="alert" className="rounded-md border border-danger/40 bg-danger/10 p-3 text-sm">
      <p className="font-medium">Can't reach the Nano api</p>
      <p className="text-muted-foreground">{detail}</p>
    </div>
  )
}

import { useRef, useState } from "react"
import { useUpdateSettings } from "@/api/queries"
import { ApiErrorNotice } from "@/components/ApiErrorNotice"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"

const MAX = 40

export function DisplayNameField({ value }: { value: string }) {
  const update = useUpdateSettings()
  const [draft, setDraft] = useState(value)
  const [error, setError] = useState<string | null>(null)
  const lastSent = useRef(value)

  const save = () => {
    const name = draft.trim()
    if (name.length > MAX) {
      setError(`Use at most ${MAX} characters`)
      return
    }
    setError(null)
    if (name !== lastSent.current) {
      lastSent.current = name
      update.mutate({ display_name: name }, { onError: () => (lastSent.current = value) })
    }
  }

  return (
    <div className="space-y-1.5">
      <Label htmlFor="display-name">Display name</Label>
      <Input
        id="display-name"
        value={draft}
        aria-invalid={error ? true : undefined}
        onChange={(e) => setDraft(e.target.value)}
        onBlur={save}
        onKeyDown={(e) => {
          if (e.key === "Enter") save()
        }}
      />
      <p className="text-xs text-muted-foreground">Used from the next session</p>
      {update.error ? <ApiErrorNotice error={update.error} /> : null}
      {error ? (
        <p role="alert" className="text-sm text-danger">
          {error}
        </p>
      ) : null}
    </div>
  )
}

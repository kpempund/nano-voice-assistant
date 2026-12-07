import { useState } from "react"
import { useUpdateSettings } from "@/api/queries"
import { ApiErrorNotice } from "@/components/ApiErrorNotice"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { comboFromEvent, formatCombo, parseCombo } from "@/ptt/keys"

/** A readOnly input counts as a text target, so the global PTT hook ignores keys pressed here. */
export function PttKeyField({ value }: { value: string }) {
  const update = useUpdateSettings()
  const [error, setError] = useState<string | null>(null)

  return (
    <div className="space-y-1.5">
      <Label htmlFor="ptt-key">Push-to-talk key</Label>
      <Input
        id="ptt-key"
        readOnly
        value={value}
        placeholder="Press a key combination…"
        aria-invalid={error ? true : undefined}
        onKeyDown={(e) => {
          if (e.key === "Tab") return
          e.preventDefault()
          e.stopPropagation()
          const combo = comboFromEvent(e.nativeEvent)
          if (!combo) return
          const text = formatCombo(combo)
          // Defensive: comboFromEvent only yields allowed codes today.
          if (!parseCombo(text)) {
            setError("That key combination isn't supported")
            return
          }
          setError(null)
          update.mutate({ ptt_key: text })
        }}
      />
      <p className="text-xs text-muted-foreground">Focus the field and press the combination you want.</p>
      {update.error ? <ApiErrorNotice error={update.error} /> : null}
      {error ? (
        <p role="alert" className="text-sm text-danger">
          {error}
        </p>
      ) : null}
    </div>
  )
}

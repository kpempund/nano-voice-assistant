import { useUpdateSettings } from "@/api/queries"
import type { Settings } from "@/api/types"
import { ApiErrorNotice } from "@/components/ApiErrorNotice"
import { Choice } from "./ModelCard"

/** Keep in step with CHOICES["particle"] in api/nano_api/settings_store.py. */
const PARTICLES: { value: Settings["particle"]; label: string }[] = [
  { value: "ครับ", label: "ครับ (male)" },
  { value: "ค่ะ", label: "ค่ะ (female)" },
]

export function ParticleField({ value }: { value: Settings["particle"] }) {
  const update = useUpdateSettings()

  return (
    <div className="space-y-2">
      <Choice
        id="particle"
        label="Particle"
        value={value}
        options={PARTICLES}
        onChange={(next) => update.mutate({ particle: next as Settings["particle"] })}
      />
      <p className="text-xs text-muted-foreground">
        How Nano ends polite sentences. Press New session to apply a change.
      </p>
      {update.error ? <ApiErrorNotice error={update.error} /> : null}
    </div>
  )
}

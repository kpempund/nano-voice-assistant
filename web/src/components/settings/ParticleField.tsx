import type { Settings } from "@/api/types"
import { Choice } from "./ModelCard"

/** Keep in step with CHOICES["particle"] in api/nano_api/settings_store.py. */
const PARTICLES: { value: Settings["particle"]; label: string }[] = [
  { value: "ครับ", label: "ครับ (male)" },
  { value: "ค่ะ", label: "ค่ะ (female)" },
]

export function ParticleField(props: { value: Settings["particle"]; onChange: (particle: Settings["particle"]) => void }) {
  const { value, onChange } = props

  return (
    <div className="space-y-2">
      <Choice
        id="particle"
        label="Particle"
        value={value}
        options={PARTICLES}
        onChange={(next) => onChange(next as Settings["particle"])}
      />
      <p className="text-xs text-muted-foreground">How Nano ends polite sentences.</p>
    </div>
  )
}

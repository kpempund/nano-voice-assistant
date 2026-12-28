import type { Settings } from "@/api/types"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Label } from "@/components/ui/label"
import { Select, SelectContent, SelectGroup, SelectItem, SelectLabel, SelectTrigger, SelectValue } from "@/components/ui/select"
import { Choice } from "./ModelCard"
import { VoicePreview } from "./VoicePreview"
import { particleFor, voiceKey, VOICES, type Engine } from "./voices"

/** Keep in step with CHOICES["tts_provider"] in api/nano_api/settings_store.py. */
export const VOICE_ENGINES: Record<Engine, { label: string; hint: string }> = {
  paxa: {
    label: "Paxa (cloud)",
    hint: "Billed per use to PAXA_API_KEY; a sample costs about 0.1 credit.",
  },
  wayu: {
    label: "Wayu (on this PC)",
    hint: "Runs on your GPU, and must be started first (see README). Non-commercial use only (CC-BY-NC).",
  },
}

const GROUPS = [
  ["f", "Female"],
  ["m", "Male"],
] as const

export function VoiceCard({ settings, onChange }: { settings: Settings; onChange: (patch: Partial<Settings>) => void }) {
  const engine = settings.tts_provider
  const voice = settings[voiceKey(engine)]

  return (
    <Card>
      <CardHeader>
        <CardTitle>Voice</CardTitle>
      </CardHeader>
      <CardContent className="space-y-4">
        <Choice
          id="tts-provider"
          label="Voice engine"
          value={engine}
          options={Object.entries(VOICE_ENGINES).map(([value, e]) => ({ value, label: e.label }))}
          onChange={(value) => {
            const next = value as Engine
            onChange({ tts_provider: next, particle: particleFor(next, settings[voiceKey(next)]) })
          }}
        />
        <div className="space-y-1.5">
          <Label htmlFor="tts-voice">Voice</Label>
          <Select value={voice} onValueChange={(next) => onChange({ [voiceKey(engine)]: next, particle: particleFor(engine, next) })}>
            <SelectTrigger id="tts-voice" className="w-full">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {GROUPS.map(([gender, label]) => (
                <SelectGroup key={gender}>
                  <SelectLabel>{label}</SelectLabel>
                  {VOICES[engine]
                    .filter((v) => v.gender === gender)
                    .map((v) => (
                      <SelectItem key={v.id} value={v.id}>
                        {v.name}
                      </SelectItem>
                    ))}
                </SelectGroup>
              ))}
            </SelectContent>
          </Select>
        </div>
        <VoicePreview key={`${engine}:${voice}`} engine={engine} voice={voice} />
        <p className="text-xs text-muted-foreground">{VOICE_ENGINES[engine].hint}</p>
      </CardContent>
    </Card>
  )
}

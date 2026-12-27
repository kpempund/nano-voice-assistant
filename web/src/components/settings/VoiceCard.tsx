import { useUpdateSettings } from "@/api/queries"
import type { Settings } from "@/api/types"
import { ApiErrorNotice } from "@/components/ApiErrorNotice"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Choice } from "./ModelCard"

/** Keep in step with CHOICES["tts_provider"] in api/nano_api/settings_store.py. */
export const VOICE_ENGINES: Record<Settings["tts_provider"], { label: string; voice: string; hint: string }> = {
  paxa: {
    label: "Paxa (cloud)",
    voice: "kaprao",
    hint: "Billed per use to PAXA_API_KEY.",
  },
  wayu: {
    label: "Wayu (on this PC)",
    voice: "f_young_warm",
    hint: "Runs on your GPU with a female voice. Non-commercial use only (CC-BY-NC).",
  },
}

export function VoiceCard({ settings }: { settings: Settings }) {
  const update = useUpdateSettings()

  return (
    <Card>
      <CardHeader>
        <CardTitle>Voice</CardTitle>
      </CardHeader>
      <CardContent className="space-y-4">
        <Choice
          id="tts-provider"
          label="Voice engine"
          value={settings.tts_provider}
          options={Object.entries(VOICE_ENGINES).map(([value, e]) => ({ value, label: e.label }))}
          onChange={(value) => update.mutate({ tts_provider: value as Settings["tts_provider"] })}
        />
        <p className="text-xs text-muted-foreground">
          {VOICE_ENGINES[settings.tts_provider].hint} Press New session to apply a change.
        </p>
        {update.error ? <ApiErrorNotice error={update.error} /> : null}
      </CardContent>
    </Card>
  )
}

import { useSettings, useUpdateSettings } from "@/api/queries"
import { ApiErrorNotice } from "@/components/ApiErrorNotice"
import { DevicesCard } from "@/components/settings/DevicesCard"
import { DisplayNameField } from "@/components/settings/DisplayNameField"
import { ModelCard } from "@/components/settings/ModelCard"
import { ParticleField } from "@/components/settings/ParticleField"
import { PttKeyField } from "@/components/settings/PttKeyField"
import { VOICE_ENGINES, VoiceCard } from "@/components/settings/VoiceCard"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Label } from "@/components/ui/label"
import { Switch } from "@/components/ui/switch"

export default function SettingsPage() {
  const { data, error } = useSettings()
  const update = useUpdateSettings()
  const persona = [
    ["Name", "Nano (นาโน)"],
    ["Voice", VOICE_ENGINES[data?.tts_provider ?? "paxa"].voice],
  ]

  return (
    <main className="mx-auto w-full max-w-3xl space-y-4 p-6">
      <h1 className="text-xl font-semibold">Settings</h1>
      <DevicesCard />
      {error ? <ApiErrorNotice error={error} /> : null}
      {data ? <ModelCard settings={data} /> : null}
      {data ? <VoiceCard settings={data} /> : null}
      {data ? (
        <Card>
          <CardHeader>
            <CardTitle>Preferences</CardTitle>
          </CardHeader>
          <CardContent className="space-y-5">
            <PttKeyField value={data.ptt_key} />
            <div className="flex items-center justify-between">
              <Label htmlFor="latency-overlay">Latency overlay</Label>
              <Switch
                id="latency-overlay"
                checked={data.latency_overlay}
                onCheckedChange={(on) => update.mutate({ latency_overlay: on })}
              />
            </div>
            {update.error ? <ApiErrorNotice error={update.error} /> : null}
            <DisplayNameField key={data.display_name} value={data.display_name} />
          </CardContent>
        </Card>
      ) : null}
      <Card>
        <CardHeader>
          <CardTitle>Persona</CardTitle>
        </CardHeader>
        <CardContent className="space-y-4">
          <dl className="grid grid-cols-[6rem_1fr] gap-y-1 text-sm">
            {persona.map(([k, v]) => (
              <div key={k} className="contents">
                <dt className="text-muted-foreground">{k}</dt>
                <dd>{v}</dd>
              </div>
            ))}
          </dl>
          {data ? <ParticleField value={data.particle} /> : null}
        </CardContent>
      </Card>
    </main>
  )
}

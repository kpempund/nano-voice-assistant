import { toast } from "sonner"
import { useSettings, useUpdateSettings } from "@/api/queries"
import type { Settings } from "@/api/types"
import { ApiErrorNotice } from "@/components/ApiErrorNotice"
import { DevicesCard } from "@/components/settings/DevicesCard"
import { DisplayNameField } from "@/components/settings/DisplayNameField"
import { draftError, editDraft, withDraft } from "@/components/settings/draft"
import { ModelCard } from "@/components/settings/ModelCard"
import { ParticleField } from "@/components/settings/ParticleField"
import { PttKeyField } from "@/components/settings/PttKeyField"
import { SpeechCard } from "@/components/settings/SpeechCard"
import { useSettingsDraft } from "@/components/settings/useSettingsDraft"
import { VoiceCard } from "@/components/settings/VoiceCard"
import { voiceKey, VOICES } from "@/components/settings/voices"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Label } from "@/components/ui/label"
import { Switch } from "@/components/ui/switch"
import { useMaybeNano } from "@/session/NanoSessionProvider"

export default function SettingsPage() {
  const { data, error } = useSettings()
  const update = useUpdateSettings()
  const nano = useMaybeNano()
  const [draft, setDraft] = useSettingsDraft()
  const settings = data ? withDraft(data, draft) : undefined
  const change = (patch: Partial<Settings>) => data && setDraft((d) => editDraft(data, d, patch))
  const invalid = draftError(draft)
  const dirty = Object.keys(draft).length > 0
  const engine = settings?.tts_provider ?? "paxa"
  const voice = VOICES[engine].find((v) => v.id === settings?.[voiceKey(engine)])
  const persona = [
    ["Name", "Nano (นาโน)"],
    ["Voice", voice?.name ?? "—"],
  ]

  /** Tell the running agent; without one, it reads the settings when it joins. */
  const apply = async () => {
    if (nano?.status !== "connected" || !nano.agentIdentity) {
      toast.success("Saved. Nano uses it when it connects.")
      return
    }
    try {
      const outcome = await nano.rpc("apply_settings", "", 5000)
      if (outcome === "no_model") {
        toast.error(
          "Saved, but that speech recognizer isn't installed, so Nano keeps the old one. See services/asr/README.md.",
        )
        return
      }
      toast.success(outcome === "later" ? "Saved. Nano switches after this reply." : "Saved and in use now.")
    } catch {
      toast.error("Saved, but Nano didn't take it. Press New session.")
    }
  }

  const save = async () => {
    const sent = draft
    let saved: Settings
    try {
      saved = await update.mutateAsync(
        sent.display_name === undefined ? sent : { ...sent, display_name: sent.display_name.trim() },
      )
    } catch {
      return // the draft stays, and the error shows by the button
    }
    // keep only what was changed while the save was under way
    setDraft((d) => (d === sent ? {} : editDraft(saved, d, {})))
    await apply()
  }

  return (
    <main className="mx-auto w-full max-w-3xl space-y-4 p-6">
      <h1 className="text-xl font-semibold">Settings</h1>
      <DevicesCard />
      {error ? <ApiErrorNotice error={error} /> : null}
      {settings ? <SpeechCard settings={settings} onChange={change} /> : null}
      {settings ? <ModelCard settings={settings} onChange={change} /> : null}
      {settings ? <VoiceCard settings={settings} onChange={change} /> : null}
      {settings ? (
        <Card>
          <CardHeader>
            <CardTitle>Preferences</CardTitle>
          </CardHeader>
          <CardContent className="space-y-5">
            <PttKeyField value={settings.ptt_key} onChange={(ptt_key) => change({ ptt_key })} />
            <div className="flex items-center justify-between">
              <Label htmlFor="latency-overlay">Latency overlay</Label>
              <Switch
                id="latency-overlay"
                checked={settings.latency_overlay}
                onCheckedChange={(latency_overlay) => change({ latency_overlay })}
              />
            </div>
            <DisplayNameField value={settings.display_name} onChange={(display_name) => change({ display_name })} />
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
          {settings ? <ParticleField value={settings.particle} onChange={(particle) => change({ particle })} /> : null}
        </CardContent>
      </Card>
      {settings ? (
        <div className="sticky bottom-3 z-10 space-y-2 rounded-lg border border-border bg-popover p-3 shadow-lg">
          {update.error ? <ApiErrorNotice error={update.error} /> : null}
          <div className="flex items-center justify-between gap-3">
            {invalid ? (
              <p role="alert" className="text-sm text-danger">
                {invalid}
              </p>
            ) : (
              <p className="text-sm text-muted-foreground">{dirty ? "Unsaved changes" : "All changes saved"}</p>
            )}
            <Button onClick={() => void save()} disabled={!dirty || !!invalid || update.isPending}>
              Save
            </Button>
          </div>
        </div>
      ) : null}
    </main>
  )
}

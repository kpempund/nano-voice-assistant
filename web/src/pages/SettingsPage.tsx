import { useEffect, useState } from "react"
import { toast } from "sonner"
import { api } from "@/api/client"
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
import { call, isDesktop } from "@/desktop/tauri"
import { errorMessage } from "@/lib/errors"
import { useMaybeNano } from "@/session/NanoSessionProvider"

async function wayuReady(): Promise<boolean> {
  try {
    return (await api.health()).components.voice?.ok ?? true
  } catch {
    return true // not known, and not what the message is about
  }
}

export default function SettingsPage() {
  const { data, error } = useSettings()
  const update = useUpdateSettings()
  const nano = useMaybeNano()
  const [draft, setDraft] = useSettingsDraft()
  const [keyError, setKeyError] = useState<string | null>(null)
  const [saving, setSaving] = useState(false)
  // The error is about one key, so it goes with it.
  useEffect(() => setKeyError(null), [draft.ptt_key])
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
  const apply = async (toWayu: boolean) => {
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
      if (toWayu && !(await wayuReady())) {
        toast.success("Saved. Wayu is still starting: Nano has a voice again in about half a minute.")
        return
      }
      toast.success(outcome === "later" ? "Saved. Nano switches after this reply." : "Saved and in use now.")
    } catch {
      toast.error("Saved, but Nano didn't take it. Press New session.")
    }
  }

  const setHotkey = (combo: string) => call("set_hotkey", { combo })

  const save = async () => {
    setSaving(true)
    try {
      await send()
    } finally {
      setSaving(false)
    }
  }

  const send = async () => {
    if (!data) return
    const sent = draft
    // The desktop app must own a new key before it is saved: another program may hold it.
    const newKey = isDesktop() ? sent.ptt_key : undefined
    setKeyError(null)
    if (newKey !== undefined) {
      try {
        await setHotkey(newKey)
      } catch (err) {
        setKeyError(errorMessage(err))
        return
      }
    }
    let saved: Settings
    try {
      saved = await update.mutateAsync(
        sent.display_name === undefined ? sent : { ...sent, display_name: sent.display_name.trim() },
      )
    } catch {
      if (newKey !== undefined) setHotkey(data.ptt_key).catch((err) => toast.error(errorMessage(err)))
      return // the draft stays, and the error shows by the button
    }
    // keep only what was changed while the save was under way
    setDraft((d) => (d === sent ? {} : editDraft(saved, d, {})))
    await apply(isDesktop() && sent.tts_provider === "wayu")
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
            <div className="space-y-1.5">
              <PttKeyField value={settings.ptt_key} onChange={(ptt_key) => change({ ptt_key })} />
              {isDesktop() ? (
                <p className="text-xs text-muted-foreground">
                  Works in every app. While Nano runs, other apps do not receive this key.
                </p>
              ) : null}
            </div>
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
          {keyError ? (
            <p role="alert" className="text-sm text-danger">
              {keyError}
            </p>
          ) : null}
          <div className="flex items-center justify-between gap-3">
            {invalid ? (
              <p role="alert" className="text-sm text-danger">
                {invalid}
              </p>
            ) : (
              <p className="text-sm text-muted-foreground">{dirty ? "Unsaved changes" : "All changes saved"}</p>
            )}
            <Button onClick={() => void save()} disabled={!dirty || !!invalid || saving || update.isPending}>
              Save
            </Button>
          </div>
        </div>
      ) : null}
    </main>
  )
}

import { useState } from "react"
import type { Settings } from "@/api/types"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Label } from "@/components/ui/label"
import { Choice } from "./ModelCard"

/** Keep in step with CHOICES["stt_provider"] in api/nano_api/settings_store.py. */
const RECOGNIZERS: Record<Settings["stt_provider"], { label: string; hint: string }> = {
  typhoon: { label: "Typhoon (default)", hint: "Runs on this PC." },
  poopeyasr: { label: "PoopeyASR (Paxa Labs)", hint: "Runs on this PC. Model by Paxa Labs, CC BY-SA 4.0." },
}

/** Keeps the text as typed; the setting is its non-blank lines. */
function BoostWords({ value, onChange }: { value: string[]; onChange: (words: string[]) => void }) {
  const [text, setText] = useState(() => value.join("\n"))

  return (
    <div className="space-y-1.5">
      <Label htmlFor="stt-boost">Boost words</Label>
      <textarea
        id="stt-boost"
        rows={4}
        value={text}
        onChange={(e) => {
          setText(e.target.value)
          onChange(e.target.value.split("\n").map((w) => w.trim()).filter(Boolean))
        }}
        className="w-full rounded-lg border border-input bg-transparent px-2.5 py-1.5 text-sm outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50 dark:bg-input/30"
      />
      <p className="text-xs text-muted-foreground">
        Names and terms to hear better, one per line. Words with digits are ignored.
      </p>
    </div>
  )
}

export function SpeechCard({ settings, onChange }: { settings: Settings; onChange: (patch: Partial<Settings>) => void }) {
  return (
    <Card>
      <CardHeader>
        <CardTitle>Speech recognition</CardTitle>
      </CardHeader>
      <CardContent className="space-y-4">
        <Choice
          id="stt-provider"
          label="Engine"
          value={settings.stt_provider}
          options={Object.entries(RECOGNIZERS).map(([value, r]) => ({ value, label: r.label }))}
          onChange={(value) => onChange({ stt_provider: value as Settings["stt_provider"] })}
        />
        <p className="text-xs text-muted-foreground">{RECOGNIZERS[settings.stt_provider].hint}</p>
        {settings.stt_provider === "poopeyasr" ? (
          <BoostWords value={settings.stt_boost} onChange={(stt_boost) => onChange({ stt_boost })} />
        ) : null}
      </CardContent>
    </Card>
  )
}

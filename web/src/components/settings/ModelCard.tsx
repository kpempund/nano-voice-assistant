import type { Settings } from "@/api/types"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Label } from "@/components/ui/label"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { PROVIDERS } from "./llmOptions"

export function Choice(props: {
  id: string
  label: string
  value: string
  options: { value: string; label: string }[]
  onChange: (value: string) => void
}) {
  return (
    <div className="space-y-1.5">
      <Label htmlFor={props.id}>{props.label}</Label>
      <Select value={props.value} onValueChange={props.onChange}>
        <SelectTrigger id={props.id} className="w-full">
          <SelectValue />
        </SelectTrigger>
        <SelectContent>
          {props.options.map((o) => (
            <SelectItem key={o.value} value={o.value}>
              {o.label}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
    </div>
  )
}

export function ModelCard({ settings, onChange }: { settings: Settings; onChange: (patch: Partial<Settings>) => void }) {
  const provider = PROVIDERS[settings.llm_provider]
  const model = settings[provider.modelKey]
  const efforts = provider.models.find((m) => m.value === model)?.efforts ?? []

  return (
    <Card>
      <CardHeader>
        <CardTitle>AI model</CardTitle>
      </CardHeader>
      <CardContent className="space-y-4">
        <Choice
          id="llm-provider"
          label="Provider"
          value={settings.llm_provider}
          options={Object.entries(PROVIDERS).map(([value, p]) => ({ value, label: p.label }))}
          onChange={(value) => onChange({ llm_provider: value as Settings["llm_provider"] })}
        />
        <Choice
          id="llm-model"
          label="Model"
          value={model}
          options={provider.models}
          onChange={(value) => onChange({ [provider.modelKey]: value })}
        />
        <Choice
          id="llm-effort"
          label="Effort"
          value={settings.efforts[model]}
          options={efforts}
          onChange={(value) => onChange({ efforts: { [model]: value } })}
        />
        <p className="text-xs text-muted-foreground">Higher effort thinks longer before speaking and is remembered for each model. {provider.hint}</p>
      </CardContent>
    </Card>
  )
}

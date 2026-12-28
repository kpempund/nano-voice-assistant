import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { MAX_NAME } from "./draft"

export function DisplayNameField({ value, onChange }: { value: string; onChange: (name: string) => void }) {
  return (
    <div className="space-y-1.5">
      <Label htmlFor="display-name">Display name</Label>
      <Input
        id="display-name"
        value={value}
        aria-invalid={value.trim().length > MAX_NAME ? true : undefined}
        onChange={(e) => onChange(e.target.value)}
      />
    </div>
  )
}

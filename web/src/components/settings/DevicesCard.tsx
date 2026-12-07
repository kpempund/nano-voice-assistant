import { useMaybeSessionContext, useMediaDeviceSelect } from "@livekit/components-react"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Label } from "@/components/ui/label"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { readPref, writePref } from "@/lib/storage"

function DeviceSelect({ kind, label, prefKey }: { kind: "audioinput" | "audiooutput"; label: string; prefKey: string }) {
  const room = useMaybeSessionContext()?.room
  const { devices, activeDeviceId, setActiveMediaDevice } = useMediaDeviceSelect({ kind, room })
  const stored = readPref(prefKey)
  const options = devices.filter((d) => d.deviceId)
  const value = options.some((d) => d.deviceId === stored) ? stored! : activeDeviceId
  const id = `device-${kind}`

  return (
    <div className="space-y-1.5">
      <Label htmlFor={id}>{label}</Label>
      <Select
        value={value || undefined}
        onValueChange={(deviceId) => {
          writePref(prefKey, deviceId)
          if (room) void setActiveMediaDevice(deviceId).catch(() => {})
        }}
      >
        <SelectTrigger id={id} className="w-full">
          <SelectValue placeholder="System default" />
        </SelectTrigger>
        <SelectContent>
          {options.map((d, i) => (
            <SelectItem key={d.deviceId} value={d.deviceId}>
              {d.label || `${label} ${i + 1}`}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
    </div>
  )
}

export function DevicesCard() {
  return (
    <Card>
      <CardHeader>
        <CardTitle>Devices</CardTitle>
      </CardHeader>
      <CardContent className="space-y-4">
        <DeviceSelect kind="audioinput" label="Microphone" prefKey="nano.audioinput" />
        <DeviceSelect kind="audiooutput" label="Speaker" prefKey="nano.audiooutput" />
      </CardContent>
    </Card>
  )
}

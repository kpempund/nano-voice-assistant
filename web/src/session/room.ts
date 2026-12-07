import { Room } from "livekit-client"
import { readPref } from "@/lib/storage"

export function makeRoom(): Room {
  const deviceId = readPref("nano.audioinput")
  return new Room({
    adaptiveStream: false,
    dynacast: false,
    audioCaptureDefaults: {
      ...(deviceId ? { deviceId } : {}),
      echoCancellation: true,
      noiseSuppression: true,
      autoGainControl: true,
    },
  })
}

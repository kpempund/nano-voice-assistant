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

/** Apply the stored speaker choice to a connected room. Never throws. */
export async function applyStoredOutput(room: Pick<Room, "switchActiveDevice">): Promise<void> {
  const id = readPref("nano.audiooutput")
  if (!id) return
  try {
    await room.switchActiveDevice("audiooutput", id)
  } catch (err) {
    console.warn("could not apply the stored speaker", err)
  }
}

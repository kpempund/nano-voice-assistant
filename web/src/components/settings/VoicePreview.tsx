import { useEffect, useRef, useState } from "react"
import { api, ApiError } from "@/api/client"
import { Button } from "@/components/ui/button"
import { readPref } from "@/lib/storage"
import type { Engine } from "./voices"

type Player = HTMLAudioElement & { setSinkId?: (deviceId: string) => Promise<void> }

/** Plays one sample of a voice. Give it a `key` per voice, so choosing another one drops this one. */
export function VoicePreview({ engine, voice }: { engine: Engine; voice: string }) {
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const playing = useRef<{ audio: Player; url: string } | null>(null)
  const gone = useRef(false)

  const stop = () => {
    if (!playing.current) return
    playing.current.audio.pause()
    URL.revokeObjectURL(playing.current.url)
    playing.current = null
  }

  useEffect(() => {
    gone.current = false
    return () => {
      gone.current = true
      stop()
    }
  }, [])

  const listen = async () => {
    setLoading(true)
    setError(null)
    try {
      const sample = await api.previewVoice(engine, voice)
      if (gone.current) return
      stop()
      const url = URL.createObjectURL(sample)
      const audio: Player = new Audio(url)
      playing.current = { audio, url }
      const speaker = readPref("nano.audiooutput")
      // an unplugged speaker refuses; the default one still plays it
      if (speaker) await audio.setSinkId?.(speaker).catch(() => {})
      if (!gone.current) await audio.play()
    } catch (err) {
      if (!gone.current) setError(err instanceof ApiError ? err.detail : "Could not play the sample")
    } finally {
      if (!gone.current) setLoading(false)
    }
  }

  return (
    <div className="space-y-1.5">
      <Button type="button" variant="outline" onClick={() => void listen()} disabled={loading}>
        {loading ? "Loading…" : "Listen"}
      </Button>
      {error ? (
        <p role="alert" className="text-xs text-danger">
          {error}
        </p>
      ) : null}
    </div>
  )
}

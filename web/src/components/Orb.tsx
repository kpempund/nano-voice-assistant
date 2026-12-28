import { useEffect, useRef, useState } from "react"
import { useTrackVolume } from "@livekit/components-react"
import type { NanoContextValue } from "@/session/NanoSessionProvider"
import { hasHardwareWebgl } from "@/lib/webgl"
import { NetworkOrb, type OrbMood, type Rgb } from "@/orb/network"

const ACCENT: Rgb = [0x45 / 255, 0xd6 / 255, 0xcf / 255]
const LIGHT: Rgb = [0xc9 / 255, 1, 0xf9 / 255]
const MAX_PX = 1600

/**
 * `track` is the voice the orb follows: the microphone while listening, Nano while speaking.
 * `level` is that loudness already measured, for a window that has no track.
 */
export function Orb({
  mood,
  track,
  level,
}: {
  mood: OrbMood
  track?: NanoContextValue["agentAudioTrack"]
  level?: number
}) {
  const tracked = useTrackVolume(track as never)
  const volume = level ?? tracked
  const holder = useRef<HTMLDivElement>(null)
  const live = useRef({ mood, volume })
  live.current = { mood, volume }
  const [drawn, setDrawn] = useState(hasHardwareWebgl)

  useEffect(() => {
    if (!drawn || !holder.current) return
    // A new canvas per mount: StrictMode mounts twice and a released context cannot be reused.
    const canvas = document.createElement("canvas")
    holder.current.append(canvas)
    let orb = NetworkOrb.create(canvas, ACCENT, LIGHT)
    if (!orb) {
      canvas.remove()
      setDrawn(false)
      return
    }
    const onLost = (e: Event) => {
      e.preventDefault()
      orb = null
    }
    const onRestored = () => {
      orb = NetworkOrb.create(canvas, ACCENT, LIGHT)
    }
    canvas.addEventListener("webglcontextlost", onLost)
    canvas.addEventListener("webglcontextrestored", onRestored)

    const pace = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ? 0.15 : 1
    const start = performance.now()
    let last = start
    let level = 0
    let warm = 0
    let raf = requestAnimationFrame(function frame(now) {
      raf = requestAnimationFrame(frame)
      const dt = (now - last) / 1000
      last = now
      const { mood, volume } = live.current
      const voiced = mood === "listen" || mood === "speak"
      level += ((voiced ? Math.min(1, volume * 2) : 0) - level) * Math.min(1, dt * 14)
      warm += ((mood === "confirm" ? 1 : 0) - warm) * Math.min(1, dt * 3)
      const px = Math.min(MAX_PX, Math.round(canvas.clientWidth * Math.min(window.devicePixelRatio || 1, 2)))
      if (px < 8) return
      if (canvas.width !== px) canvas.width = canvas.height = px
      orb?.render({ t: ((now - start) / 1000) * pace, dt: dt * pace, mood, level, warm })
    })
    return () => {
      cancelAnimationFrame(raf)
      canvas.removeEventListener("webglcontextlost", onLost)
      canvas.removeEventListener("webglcontextrestored", onRestored)
      canvas.getContext("webgl")?.getExtension("WEBGL_lose_context")?.loseContext()
      canvas.remove()
    }
  }, [drawn])

  return (
    <div ref={holder} className="orb" data-testid="orb" data-mood={mood} aria-hidden>
      {drawn ? null : <div className="still" data-testid="orb-static" />}
    </div>
  )
}

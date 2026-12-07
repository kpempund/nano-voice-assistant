import type { NanoContextValue } from "@/session/NanoSessionProvider"
import { AgentAudioVisualizerAura } from "@/components/agent-audio-visualizer-aura"

type Hex = `#${string}`

const FALLBACK: Record<string, Hex> = {
  "--listening": "#00e5ff",
  "--thinking": "#8b5cf6",
  "--speaking": "#14b8a6",
  "--accent-brand": "#00e5ff",
}

function cssColor(name: string): Hex {
  try {
    const v = getComputedStyle(document.documentElement).getPropertyValue(name).trim()
    if (/^#[0-9a-fA-F]{6}$/.test(v)) return v as Hex
  } catch {
    /* fall through */
  }
  return FALLBACK[name] ?? "#00e5ff"
}

export function orbColor(state: NanoContextValue["agentState"], held: boolean): Hex {
  if (held || state === "listening") return cssColor("--listening")
  if (state === "thinking") return cssColor("--thinking")
  if (state === "speaking") return cssColor("--speaking")
  return "#0a7f8f" // dim cyan
}

export function Orb({
  state,
  track,
  held = false,
}: {
  state: NanoContextValue["agentState"]
  track?: NanoContextValue["agentAudioTrack"]
  held?: boolean
}) {
  return (
    <AgentAudioVisualizerAura
      size="xl"
      state={held ? "listening" : state}
      color={orbColor(state, held)}
      audioTrack={track}
      className="max-w-full"
    />
  )
}

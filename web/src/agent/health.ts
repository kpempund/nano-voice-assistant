import type { HealthResponse } from "@/api/types"

export type PillStatus = "ok" | "warn" | "down" | "unknown"
export type PillName = "livekit" | "agent" | "asr" | "google" | "pc"

export interface AgentHealth {
  ok: boolean
  detail: string
  at: number
}

type Pill = { status: PillStatus; detail: string }

const toPill = (c: { ok: boolean; detail: string }): Pill => ({
  status: c.ok ? "ok" : c.detail === "warming" ? "warn" : "down",
  detail: c.detail,
})

const UNKNOWN: Pill = { status: "unknown", detail: "" }

export function mergeHealth(
  api: { data?: HealthResponse; fetchedAt?: number; unreachable: boolean },
  agent: Partial<Record<"asr" | "google" | "pc", AgentHealth>>,
): Record<PillName, Pill> {
  const fromApi = (name: string): Pill => {
    const c = api.data?.components[name]
    return c ? toPill(c) : UNKNOWN
  }
  const infra = (name: "livekit" | "agent"): Pill =>
    api.unreachable ? { status: "unknown", detail: "api unreachable" } : fromApi(name)
  const merged = (name: "asr" | "google"): Pill => {
    const a = agent[name]
    const c = api.data?.components[name]
    if (a && c) return a.at > (api.fetchedAt ?? 0) ? toPill(a) : toPill(c)
    if (a) return toPill(a)
    return c ? toPill(c) : UNKNOWN
  }
  return {
    livekit: infra("livekit"),
    agent: infra("agent"),
    asr: merged("asr"),
    google: merged("google"),
    pc: agent.pc ? toPill(agent.pc) : UNKNOWN, // only the agent talks to the Windows program
  }
}

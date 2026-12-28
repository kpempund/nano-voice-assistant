export interface ComponentHealth {
  ok: boolean
  detail: string
}

export interface HealthResponse {
  components: Record<string, ComponentHealth>
}

/** Load of the machine Nano runs on; null where it cannot be read. */
export interface SystemResponse {
  cpu_pct: number | null
  ram: { used_gb: number; total_gb: number } | null
  gpu: { pct: number; vram_used_gb: number; vram_total_gb: number } | null
  uptime_s: number
}

export interface UpcomingEvent {
  id: string
  title: string
  start: string
  end: string
}

export interface UpcomingResponse {
  status: "ok" | "signed_out" | "unavailable"
  items: UpcomingEvent[]
}

export interface TokenResponse {
  url: string
  token: string
  room: string
  identity: string
}

export interface Settings {
  ptt_key: string
  latency_overlay: boolean
  display_name: string
  llm_provider: "openai" | "claude_code"
  openai_model: string
  claude_model: string
  /** Reasoning effort per model. */
  efforts: Record<string, string>
  tts_provider: "paxa" | "wayu"
  /** Each engine remembers its own voice. */
  paxa_voice: string
  wayu_voice: string
  particle: "ครับ" | "ค่ะ"
  stt_provider: "typhoon" | "poopeyasr"
  /** Words to listen for; only PoopeyASR uses them. */
  stt_boost: string[]
}

export interface SessionSummary {
  session_id: string
  date: string
  started_at: string
  ended_at: string | null
  duration_s: number | null
  turns: number
  tools: string[]
}

export interface SessionsResponse {
  sessions: SessionSummary[]
}

export interface SessionToolCall {
  server: string
  tool: string
  args: Record<string, unknown>
  result_chars: number
  ms: number
}

export interface SessionPendingAction {
  id: string
  tool: string
  state: string
  decided_by: string | null
}

export interface SessionTurn {
  idx: number
  user: { final: string; interims: number; cancelled: boolean }
  tool_calls: SessionToolCall[]
  pending_actions: SessionPendingAction[]
  agent: { text: string; interrupted: boolean }
  latency_ms: {
    asr_ms?: number | null
    llm_ttft_ms?: number | null
    tts_first_ms?: number | null
    total_ms?: number | null
  }
}

export interface SessionDetail {
  v: number
  session_id: string
  user_id: string
  started_at: string
  ended_at: string | null
  config: Record<string, unknown>
  turns: SessionTurn[]
}

export interface GoogleStatus {
  connected: boolean
  email: string | null
  consent_url: string | null
  detail: string
  note?: string
}

export interface McpServer {
  name: string
  url: string
  ok: boolean
  tools_allowed: number
  tools_available: number
  missing: string[]
  last_error: string | null
}

export interface McpResponse {
  servers: McpServer[]
  error?: string
}

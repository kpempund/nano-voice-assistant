export interface ComponentHealth {
  ok: boolean
  detail: string
}

export interface HealthResponse {
  components: Record<string, ComponentHealth>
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
  decided_by: "voice" | "ui" | "timeout" | string
}

export interface SessionTurn {
  idx: number
  user: { final: string; interims: number; cancelled: boolean }
  tool_calls: SessionToolCall[]
  pending_actions: SessionPendingAction[]
  agent: { text: string; interrupted: boolean }
  latency_ms: {
    asr: number | null
    llm_ttft: number | null
    tts_first: number | null
    total: number | null
  }
}

export interface SessionDetail {
  v: number
  session_id: string
  user_id: string
  started_at: string
  ended_at: string | null
  config: { llm: string; tts_voice: string; stt: string }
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

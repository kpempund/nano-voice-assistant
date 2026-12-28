import { API_BASE_URL } from "@/lib/config"
import type {
  GoogleStatus,
  HealthResponse,
  McpResponse,
  SessionDetail,
  SessionSummary,
  SessionsResponse,
  Settings,
  SystemResponse,
  TokenResponse,
  UpcomingResponse,
} from "./types"

export class ApiError extends Error {
  status: number
  detail: string

  constructor(status: number, detail: string) {
    super(detail)
    this.name = "ApiError"
    this.status = status
    this.detail = detail
  }
}

function detailToString(detail: unknown): string | null {
  if (typeof detail === "string") return detail
  if (Array.isArray(detail)) {
    const first: unknown = detail[0]
    if (first && typeof first === "object" && "msg" in first && typeof first.msg === "string") {
      return first.msg
    }
  }
  if (detail === undefined || detail === null) return null
  return JSON.stringify(detail)
}

function networkError(err: unknown): ApiError {
  const name = (err as { name?: unknown } | null)?.name
  return new ApiError(0, name === "TimeoutError" || name === "AbortError" ? "request timed out" : "network error")
}

/** A request that was answered with success; anything else is an `ApiError`. */
async function send(path: string, init: RequestInit = {}, timeoutMs = 5000): Promise<Response> {
  let res: Response
  try {
    res = await fetch(`${API_BASE_URL}${path}`, {
      ...init,
      signal: AbortSignal.timeout(timeoutMs),
    })
  } catch (err) {
    throw networkError(err)
  }
  if (!res.ok) {
    let detail: string | null = null
    try {
      const body: unknown = await res.json()
      if (body && typeof body === "object" && "detail" in body) {
        detail = detailToString(body.detail)
      }
    } catch {
      // body is not JSON; fall back to status text
    }
    throw new ApiError(res.status, detail ?? (res.statusText || `HTTP ${res.status}`))
  }
  return res
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const res = await send(path, init)
  try {
    return (await res.json()) as T
  } catch (err) {
    const name = (err as { name?: unknown } | null)?.name
    if (name === "TimeoutError" || name === "AbortError") throw networkError(err)
    throw new ApiError(res.status, "invalid response body")
  }
}

export const api = {
  health: () => request<HealthResponse>("/health"),
  token: () => request<TokenResponse>("/token", { method: "POST" }),
  settings: () => request<Settings>("/settings"),
  putSettings: (patch: Partial<Settings>) =>
    request<Settings>("/settings", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(patch),
    }),
  /** One sample sentence in that voice, as audio. Longer than usual: it is synthesized now. */
  previewVoice: async (engine: Settings["tts_provider"], voice: string): Promise<Blob> => {
    const res = await send(
      "/tts/preview",
      { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ engine, voice }) },
      25000,
    )
    try {
      return await res.blob()
    } catch (err) {
      throw networkError(err)
    }
  },
  sessions: async (limit = 50): Promise<SessionSummary[]> =>
    (await request<SessionsResponse>(`/sessions?limit=${limit}`)).sessions,
  session: (id: string) => request<SessionDetail>(`/sessions/${encodeURIComponent(id)}`),
  google: (refresh = false) =>
    request<GoogleStatus>(`/connections/google${refresh ? "?refresh=true" : ""}`),
  disconnectGoogle: () => request<GoogleStatus>("/connections/google", { method: "DELETE" }),
  system: () => request<SystemResponse>("/system"),
  upcoming: () => request<UpcomingResponse>("/calendar/upcoming"),
  mcp: () => request<McpResponse>("/connections/mcp"),
}

import { TokenSource } from "livekit-client"
import { api } from "@/api/client"

export interface ConnectionDetails {
  serverUrl: string
  participantToken: string
}

export async function fetchConnectionDetails(): Promise<ConnectionDetails> {
  const res = await api.token()
  return { serverUrl: res.url, participantToken: res.token }
}

export function makeTokenSource() {
  return TokenSource.custom(fetchConnectionDetails)
}

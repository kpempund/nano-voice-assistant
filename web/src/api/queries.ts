import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { api } from "./client"
import type { Settings } from "./types"

export const queryKeys = {
  health: ["health"] as const,
  settings: ["settings"] as const,
  sessions: ["sessions"] as const,
  session: (id: string) => ["sessions", id] as const,
  google: ["google"] as const,
  mcp: ["mcp"] as const,
  system: ["system"] as const,
  upcoming: ["upcoming"] as const,
}

export function useHealth() {
  return useQuery({
    queryKey: queryKeys.health,
    queryFn: api.health,
    refetchInterval: 15000,
    refetchOnWindowFocus: true,
  })
}

export function useSystem() {
  return useQuery({ queryKey: queryKeys.system, queryFn: api.system, refetchInterval: 2500 })
}

export function useUpcoming() {
  return useQuery({
    queryKey: queryKeys.upcoming,
    queryFn: api.upcoming,
    refetchInterval: 60000,
    refetchOnWindowFocus: true,
  })
}

export function useSettings() {
  return useQuery({ queryKey: queryKeys.settings, queryFn: api.settings })
}

export function useUpdateSettings() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (patch: Partial<Settings>) => api.putSettings(patch),
    onSuccess: (settings) => qc.setQueryData(queryKeys.settings, settings),
  })
}

export function useSessions() {
  return useQuery({ queryKey: queryKeys.sessions, queryFn: () => api.sessions() })
}

export function useSessionDetail(id: string) {
  return useQuery({ queryKey: queryKeys.session(id), queryFn: () => api.session(id), enabled: !!id })
}

export function useGoogle() {
  return useQuery({ queryKey: queryKeys.google, queryFn: () => api.google() })
}

export function useDisconnectGoogle() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: api.disconnectGoogle,
    onSuccess: (status) => qc.setQueryData(queryKeys.google, status),
  })
}

export function useRefreshGoogle() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: () => api.google(true),
    onSuccess: (status) => qc.setQueryData(queryKeys.google, status),
  })
}

export function useMcp() {
  return useQuery({ queryKey: queryKeys.mcp, queryFn: api.mcp })
}

import {
  SessionProvider,
  useAgent,
  useSession,
  useSessionMessages,
  type AgentState,
} from "@livekit/components-react"
import { ConnectionState } from "livekit-client"
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react"
import { toast } from "sonner"
import type { EventsState, TranscriptMessage } from "@/agent/timeline"
import { PttController, type PttMethod, type PttState } from "@/ptt/controller"
import { IDLE_TIMEOUT_MS, IdleTimer } from "./idle"
import { makeRoom } from "./room"
import { makeTokenSource } from "./token"
import { useNanoEvents, type AgentHealthMap } from "./useNanoEvents"

type TrackRef = ReturnType<typeof useAgent>["microphoneTrack"]

export interface NanoContextValue {
  status: "connecting" | "connected" | "idle-disconnected" | "disconnected" | "failed"
  agentState: AgentState
  agentIdentity?: string
  agentAudioTrack?: TrackRef
  localMicTrack?: TrackRef
  ptt: PttController
  pttState: PttState
  rpc(method: string, payload: string, timeoutMs: number): Promise<string>
  events: EventsState
  messages: TranscriptMessage[]
  agentHealth: AgentHealthMap
  newSession(): Promise<void>
  reconnect(): void
}

const NanoContext = createContext<NanoContextValue | null>(null)

export function useNano(): NanoContextValue {
  const v = useContext(NanoContext)
  if (!v) throw new Error("useNano must be used inside <NanoSessionRoot>")
  return v
}

export function NanoSessionRoot({ children }: { children: ReactNode }) {
  const [connectionId, setConnectionId] = useState(0)
  const reconnect = useCallback(() => setConnectionId((n) => n + 1), [])
  return (
    <NanoSessionInner key={connectionId} reconnect={reconnect}>
      {children}
    </NanoSessionInner>
  )
}

function NanoSessionInner({ children, reconnect }: { children: ReactNode; reconnect: () => void }) {
  const [room] = useState(makeRoom)
  const [tokenSource] = useState(makeTokenSource)
  const sessionOptions = useMemo(() => ({ room, agentConnectTimeoutMilliseconds: 20000 }), [room])
  const session = useSession(tokenSource, sessionOptions)
  const agent = useAgent(session)
  const { messages: rawMessages } = useSessionMessages(session)
  const { events, agentHealth, clear } = useNanoEvents(room)

  const [started, setStarted] = useState(false)
  const [startFailed, setStartFailed] = useState(false)
  const [idleDisconnected, setIdleDisconnected] = useState(false)

  const sessionRef = useRef(session)
  sessionRef.current = session
  const identityRef = useRef<string | undefined>(undefined)
  identityRef.current = agent.identity

  // Serialises start/end so a StrictMode remount never overlaps them.
  const ops = useRef<Promise<void>>(Promise.resolve())
  const idle = useRef<IdleTimer | null>(null)

  const rpc = useCallback(
    async (method: string, payload: string, timeoutMs: number): Promise<string> => {
      const destinationIdentity = identityRef.current
      if (!destinationIdentity) throw new Error("agent not in room")
      return room.localParticipant.performRpc({
        destinationIdentity,
        method,
        payload,
        responseTimeout: timeoutMs,
      })
    },
    [room],
  )

  const makePtt = useCallback(
    () =>
      new PttController({
        rpc: (m: PttMethod, t) => rpc(m, "", t),
        setMicMuted: async (m) => {
          await room.localParticipant.setMicrophoneEnabled(!m)
        },
        onError: (err) =>
          toast.error("Nano didn't respond", {
            description: err instanceof Error ? err.message : String(err),
          }),
      }),
    [rpc, room],
  )
  const [ptt, setPtt] = useState(makePtt)
  const pttRef = useRef(ptt)
  const pttDisposed = useRef(false)
  const [pttState, setPttState] = useState<PttState>("idle")

  // Controller lifecycle: StrictMode's simulated unmount disposes it, so remake it on re-setup.
  useEffect(() => {
    if (pttDisposed.current) {
      pttDisposed.current = false
      pttRef.current = makePtt()
      setPtt(pttRef.current)
    }
    return () => {
      pttDisposed.current = true
      pttRef.current.dispose()
    }
  }, [makePtt])

  useEffect(() => {
    setPttState(ptt.state)
    return ptt.subscribe((s) => {
      setPttState(s)
      if (s === "holding") idle.current?.touch()
    })
  }, [ptt])

  // Connect on mount, end on unmount and pagehide.
  useEffect(() => {
    const end = () => {
      ops.current = ops.current.then(() => sessionRef.current.end()).catch(() => {})
    }
    ops.current = ops.current
      .then(async () => {
        await sessionRef.current.start({ tracks: { microphone: { enabled: true } } })
        setStarted(true)
        await room.localParticipant.setMicrophoneEnabled(false)
      })
      .catch((err: unknown) => {
        setStartFailed(true)
        toast.error("Could not connect", {
          description: err instanceof Error ? err.message.slice(0, 200) : undefined,
        })
      })
    window.addEventListener("pagehide", end)
    return () => {
      window.removeEventListener("pagehide", end)
      end()
    }
  }, [room])

  // Idle disconnect.
  useEffect(() => {
    const timer = new IdleTimer(IDLE_TIMEOUT_MS, () => {
      setIdleDisconnected(true)
      ops.current = ops.current.then(() => sessionRef.current.end()).catch(() => {})
    })
    idle.current = timer
    return () => {
      timer.dispose()
      idle.current = null
    }
  }, [])
  useEffect(() => {
    if (agent.state === "thinking" || agent.state === "speaking") idle.current?.touch()
  }, [agent.state])

  const seenAt = useRef(new Map<string, number>())
  const messages = useMemo<TranscriptMessage[]>(() => {
    const out: TranscriptMessage[] = []
    const lastIdx = rawMessages.length - 1
    rawMessages.forEach((m, i) => {
      if (m.type !== "userTranscript" && m.type !== "agentTranscript") return
      let at = seenAt.current.get(m.id)
      if (at === undefined) {
        at = Date.now()
        seenAt.current.set(m.id, at)
      }
      out.push({
        id: m.id,
        role: m.type === "userTranscript" ? "user" : "agent",
        text: m.message,
        // This components-react version carries no per-message status: only the newest message can still grow.
        streaming: i === lastIdx && m.type === "agentTranscript" && agent.state === "speaking",
        seenAt: at,
      })
    })
    return out
  }, [rawMessages, agent.state])

  let status: NanoContextValue["status"]
  if (agent.state === "failed" || startFailed) status = "failed"
  else if (idleDisconnected) status = "idle-disconnected"
  else if (!started && session.connectionState === ConnectionState.Disconnected) status = "connecting"
  else if (session.connectionState === ConnectionState.Disconnected) status = "disconnected"
  else if (session.connectionState === ConnectionState.Connecting) status = "connecting"
  else status = "connected"

  const newSession = useCallback(async () => {
    await rpc("new_session", "", 5000)
    clear()
  }, [rpc, clear])

  const value: NanoContextValue = {
    status,
    agentState: agent.state,
    agentIdentity: agent.identity,
    agentAudioTrack: agent.microphoneTrack,
    localMicTrack: session.local.microphoneTrack,
    ptt,
    pttState,
    rpc,
    events,
    messages,
    agentHealth,
    newSession,
    reconnect,
  }

  return (
    <SessionProvider session={session}>
      <NanoContext.Provider value={value}>{children}</NanoContext.Provider>
    </SessionProvider>
  )
}

import {
  RoomAudioRenderer,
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
import { activeConfirmId, activeTaskId, type EventsState, type TranscriptMessage } from "@/agent/timeline"
import { isDesktop } from "@/desktop/tauri"
import { PttController, type PttMethod, type PttState } from "@/ptt/controller"
import { errorMessage, toastNoResponse, trouble } from "@/lib/errors"
import { IDLE_TIMEOUT_MS, IdleTimer } from "./idle"
import { RetryBudget, shouldAutoRetry } from "./retry"
import { applyStoredOutput, makeRoom } from "./room"
import { servicesUp } from "./servicesUp"
import { isMicPermissionError, MIC_BLOCKED } from "./startError"
import { makeTokenSource } from "./token"
import { toTranscriptMessages } from "./transcripts"
import { useNanoEvents, type AgentHealthMap } from "./useNanoEvents"

type TrackRef = ReturnType<typeof useAgent>["microphoneTrack"]

export interface NanoContextValue {
  status: "connecting" | "connected" | "idle-disconnected" | "disconnected" | "failed"
  agentState: AgentState
  /** Set with status "failed": why the session could not start. */
  failure?: "mic-blocked" | "connect"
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

/** For pages that also work without a session. */
export function useMaybeNano(): NanoContextValue | null {
  return useContext(NanoContext)
}

export function NanoSessionRoot({ children }: { children: ReactNode }) {
  const [connectionId, setConnectionId] = useState(0)
  // One automatic fresh-room retry per failure episode (e.g. a cold agent that missed the first room).
  const budget = useRef(new RetryBudget())
  const reconnect = useCallback(() => {
    budget.current.reset()
    setConnectionId((n) => n + 1)
  }, [])
  const autoRetry = useCallback(() => {
    if (budget.current.consume()) setConnectionId((n) => n + 1)
  }, [])
  const onHealthy = useCallback(() => budget.current.reset(), [])
  return (
    <NanoSessionInner key={connectionId} reconnect={reconnect} budget={budget.current} autoRetry={autoRetry} onHealthy={onHealthy}>
      {children}
    </NanoSessionInner>
  )
}

function NanoSessionInner({
  children,
  reconnect,
  budget,
  autoRetry,
  onHealthy,
}: {
  children: ReactNode
  reconnect: () => void
  budget: RetryBudget
  autoRetry: () => void
  onHealthy: () => void
}) {
  const [room] = useState(makeRoom)
  const [tokenSource] = useState(makeTokenSource)
  const sessionOptions = useMemo(() => ({ room, agentConnectTimeoutMilliseconds: 20000 }), [room])
  const session = useSession(tokenSource, sessionOptions)
  const agent = useAgent(session)
  const { messages: rawMessages } = useSessionMessages(session)
  const { events, agentHealth, clear } = useNanoEvents(room, agent.identity)

  const [started, setStarted] = useState(false)
  const [startFailed, setStartFailed] = useState<"mic-blocked" | "connect" | null>(null)
  const [idleDisconnected, setIdleDisconnected] = useState(false)

  const sessionRef = useRef(session)
  sessionRef.current = session
  const identityRef = useRef<string | undefined>(undefined)
  identityRef.current = agent.identity

  // Serialises start/end so a StrictMode remount never overlaps them.
  const ops = useRef<Promise<void>>(Promise.resolve())
  const idle = useRef<IdleTimer | null>(null)
  // A push-to-talk press that was not cancelled, since the last new session.
  const hadTurn = useRef(false)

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
        onError: (err) => {
          if (!isMicPermissionError(err)) return toastNoResponse(err)
          toast.error(MIC_BLOCKED)
          trouble(MIC_BLOCKED)
        },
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
      if (s === "finishing") hadTurn.current = true
      if (s !== "holding") return
      idle.current?.touch()
      // Browsers block audio until a user gesture; the hold is one, so unblock the reply here.
      if (!room.canPlaybackAudio) room.startAudio().catch((err) => console.warn("could not start audio", err))
    })
  }, [ptt, room])

  // Connect on mount, end on unmount and pagehide.
  useEffect(() => {
    let stopped = false
    const end = () => {
      stopped = true
      ops.current = ops.current.then(() => sessionRef.current.end()).catch(() => {})
    }
    ops.current = ops.current
      .then(async () => {
        try {
          if (isDesktop()) await servicesUp(() => stopped)
          if (stopped) return
          await sessionRef.current.start({ tracks: { microphone: { enabled: true } } })
        } catch (err) {
          if (isMicPermissionError(err)) {
            setStartFailed("mic-blocked")
            toast.error("Microphone blocked", { description: "Allow microphone access, then press Reconnect." })
            trouble(MIC_BLOCKED)
          } else {
            setStartFailed("connect")
            toast.error("Could not connect", {
              // The desktop app retries for as long as it runs: one toast, not one per try.
              id: isDesktop() ? "nano-connect" : undefined,
              description: err instanceof Error ? err.message.slice(0, 200) : undefined,
            })
          }
          return
        }
        try {
          await room.localParticipant.setMicrophoneEnabled(false)
        } catch (err) {
          toast.error("Microphone unavailable", {
            description: errorMessage(err).slice(0, 200),
          })
          trouble("Microphone unavailable")
        }
        await applyStoredOutput(room)
        setStarted(true)
      })
    window.addEventListener("pagehide", end)
    return () => {
      window.removeEventListener("pagehide", end)
      end()
    }
  }, [room])

  const newSession = useCallback(async () => {
    await rpc("new_session", "", 5000)
    hadTurn.current = false
    clear()
  }, [rpc, clear])
  const newSessionRef = useRef(newSession)
  newSessionRef.current = newSession

  // Read when the timer fires too, because an approval can expire without a render.
  const isBusy = () =>
    agent.state === "thinking" ||
    agent.state === "speaking" ||
    pttState === "holding" ||
    activeConfirmId(events, Date.now()) !== null ||
    activeTaskId(events) !== null
  const isBusyRef = useRef(isBusy)
  isBusyRef.current = isBusy

  // Idle: the browser disconnects; the desktop app stays connected and starts a new session.
  useEffect(() => {
    const timer = new IdleTimer(IDLE_TIMEOUT_MS, () => {
      if (!isDesktop()) {
        setIdleDisconnected(true)
        ops.current = ops.current.then(() => sessionRef.current.end()).catch(() => {})
      } else if (isBusyRef.current()) {
        timer.touch()
      } else if (hadTurn.current) {
        newSessionRef.current().catch((err) => console.warn("nano: could not start a new session", err))
      }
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
  // On the desktop the 10 minutes count from the end of whatever Nano was doing.
  const busy = isBusy()
  useEffect(() => {
    if (isDesktop()) idle.current?.touch()
  }, [busy])

  const seenAt = useRef(new Map<string, number>())
  const messages = useMemo(
    () => toTranscriptMessages(rawMessages, seenAt.current, Date.now()),
    [rawMessages],
  )

  const retrying = shouldAutoRetry(agent.state, session.connectionState, budget)
  useEffect(() => {
    if (agent.state !== "failed") return
    // Reasons are agent-side status strings (no user data).
    console.warn("nano: agent failed", agent.failureReasons)
    if (shouldAutoRetry(agent.state, room.state, budget)) autoRetry()
  }, [agent.state, agent.failureReasons, room, budget, autoRetry])
  useEffect(() => {
    if (started && agent.identity !== undefined && session.connectionState === ConnectionState.Connected) onHealthy()
  }, [started, agent.identity, session.connectionState, onHealthy])

  let status: NanoContextValue["status"]
  if (retrying && !startFailed) status = "connecting"
  else if (agent.state === "failed" || startFailed) status = "failed"
  else if (idleDisconnected) status = "idle-disconnected"
  else if (!started && session.connectionState === ConnectionState.Disconnected) status = "connecting"
  else if (session.connectionState === ConnectionState.Disconnected) status = "disconnected"
  else if (session.connectionState === ConnectionState.Connecting) status = "connecting"
  else status = "connected"

  const agentState = agent.state
  const agentIdentity = agent.identity
  const agentAudioTrack = agent.microphoneTrack
  const localMicTrack = session.local.microphoneTrack
  const failure = startFailed ?? (status === "failed" ? "connect" : undefined)
  const value = useMemo<NanoContextValue>(
    () => ({
      status,
      failure,
      agentState,
      agentIdentity,
      agentAudioTrack,
      localMicTrack,
      ptt,
      pttState,
      rpc,
      events,
      messages,
      agentHealth,
      newSession,
      reconnect,
    }),
    [status, failure, agentState, agentIdentity, agentAudioTrack, localMicTrack, ptt, pttState, rpc, events, messages, agentHealth, newSession, reconnect],
  )

  return (
    <SessionProvider session={session}>
      <RoomAudioRenderer room={room} />
      <NanoContext.Provider value={value}>{children}</NanoContext.Provider>
    </SessionProvider>
  )
}

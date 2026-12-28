import { useEffect, useRef, useState } from "react"
import { useTrackVolume } from "@livekit/components-react"
import { useQueryClient } from "@tanstack/react-query"
import { toast } from "sonner"
import { activeTaskId, type TranscriptMessage } from "@/agent/timeline"
import { useSettings } from "@/api/queries"
import { useActiveConfirm } from "@/components/transcript/useActiveConfirm"
import { popupView, type PopupAction, type PopupInput, type PopupView } from "@/desktop/popupView"
import { useAutoReconnect } from "@/desktop/reconnect"
import { call, emitTo, isDesktop, listen } from "@/desktop/tauri"
import { errorMessage, onTrouble } from "@/lib/errors"
import { useNano, type NanoContextValue } from "@/session/NanoSessionProvider"
import { MIC_BLOCKED } from "@/session/startError"
import { useNanoStatus } from "@/session/useNanoStatus"

const LINGER_MS = 2500
const ERROR_LINGER_MS = 5000
const KEY_RETRY_MS = 30_000

/** Connects the desktop app to the session. It does nothing in a browser. */
export function DesktopBridge() {
  return isDesktop() ? <Bridge /> : null
}

function Bridge() {
  const { status, failure, ptt, pttState, events, messages, agentState, rpc, reconnect, localMicTrack, agentAudioTrack } =
    useNano()
  const { ready, gone, held, mood, label } = useNanoStatus()
  const settings = useSettings()
  const combo = settings.data?.ptt_key ?? (settings.isError ? "Ctrl+Space" : undefined)

  // What was asked before the services were up has failed by now, and is not asked again by itself.
  const queries = useQueryClient()
  useEffect(() => {
    if (ready) void queries.refetchQueries({ predicate: (q) => q.state.status === "error" })
  }, [ready, queries])

  const confirm = useActiveConfirm()
  const taskId = activeTaskId(events)
  const task = taskId === null ? null : events.tasks[taskId]
  const reply = useReply(messages, agentState === "speaking", held)
  const mainFocused = useDocumentFocus()
  const [notice, showNotice] = useNotice()

  // Between letting go of the key and the agent starting to think, nothing else says we are waiting.
  const waiting = pttState === "finishing" && mood === "idle"
  const view = popupView({
    mainFocused,
    held,
    mood: waiting ? "think" : mood,
    label: waiting ? "Thinking" : label,
    reply,
    confirm,
    task,
    notice,
  })
  usePopupView(view)

  // A blocked microphone stays blocked until the user allows it, so it is not retried.
  useAutoReconnect(status === "disconnected" || (status === "failed" && failure === "connect"), ready, reconnect)

  // So that the listeners are not remade, and an event lost, each time these change.
  const live = useRef({ ready, gone, failure, confirm, taskId, rpc, reconnect })
  live.current = { ready, gone, failure, confirm, taskId, rpc, reconnect }

  useEffect(
    () =>
      onTrouble((text) => {
        // An approval has a time limit, so its buttons stay in reach.
        if (!live.current.confirm) showNotice({ tone: "error", text })
      }),
    [showNotice],
  )

  useEffect(
    () =>
      listen<"press" | "release" | "cancel">("ptt", (key) => {
        if (key === "release") ptt.release()
        else if (key === "cancel") ptt.cancel()
        else if (live.current.ready) {
          showNotice(null)
          ptt.press()
        } else {
          const why: PopupInput["notice"] =
            live.current.failure === "mic-blocked"
              ? { tone: "error", text: MIC_BLOCKED }
              : { tone: "info", text: "Nano is starting…" }
          showNotice(why)
          if (!live.current.gone) return
          carriedNotice = why
          live.current.reconnect()
        }
      }),
    [ptt, showNotice],
  )

  const onTheWay = useRef(new Set<string>())
  useEffect(
    () =>
      listen<PopupAction>("popup-action", async ({ type, id }) => {
        const { confirm, taskId, rpc } = live.current
        if (onTheWay.current.has(id)) return
        // The card's buttons wait for this, whatever came of the choice.
        const answer = () => emitTo("popup", "popup-answer", { id })
        if (id !== (type === "stop" ? taskId : confirm?.id)) return answer()
        onTheWay.current.add(id)
        try {
          const res =
            type === "stop"
              ? await rpc("stop_pc_task", "", 10000)
              : await rpc("confirm_decision", JSON.stringify({ action_id: id, decision: type }), 20000)
          if (res !== "ok") showNotice({ tone: "error", text: res.replace(/^error:\s*/, "") })
        } catch {
          showNotice({ tone: "error", text: "Nano didn't respond" })
        } finally {
          onTheWay.current.delete(id)
          answer()
        }
      }),
    [showNotice],
  )

  // A session lost mid-hold must not leave the mic open.
  useEffect(() => {
    if (!ready && ptt.state === "holding") ptt.cancel()
  }, [ptt, ready])

  useEffect(() => {
    if (combo === undefined) return
    let stopped = false
    let retry: ReturnType<typeof setTimeout> | undefined
    const register = async () => {
      try {
        await call("set_hotkey", { combo })
        if (refusedKey !== null) toast.dismiss("nano-hotkey")
        refusedKey = null
      } catch (err) {
        if (stopped) return
        const text = errorMessage(err)
        if (refusedKey !== combo) {
          // Without its key Nano seems dead, so this stays until the key is Nano's.
          toast.error(text, { id: "nano-hotkey", duration: Infinity })
          showNotice({ tone: "error", text })
        }
        refusedKey = combo
        retry = setTimeout(register, KEY_RETRY_MS) // the other program may have let go of it
      }
    }
    void register()
    return () => {
      stopped = true
      clearTimeout(retry)
    }
  }, [combo, showNotice])

  const listening = view.kind === "listen" || (view.kind === "confirm" && view.listening)
  // The orb speaks before the text arrives, while the popup still says "Speaking".
  const speaking = (view.kind === "speak" || view.kind === "think") && agentState === "speaking"
  if (!listening && !speaking) return null
  return <PopupLevel track={listening ? localMicTrack : agentAudioTrack} />
}

/** The popup has no audio of its own, so the loudness is measured here. */
function PopupLevel({ track }: { track: NanoContextValue["localMicTrack"] }) {
  const volume = useTrackVolume(track as never)
  useEffect(() => emitTo("popup", "popup-level", Math.min(1, volume)), [volume])
  // Or the orb keeps the last loudness for as long as the text stays on screen.
  useEffect(() => () => emitTo("popup", "popup-level", 0), [])
  return null
}

function usePopupView(view: PopupView) {
  const json = JSON.stringify(view)
  const latest = useRef(view)
  latest.current = view

  useEffect(() => {
    const hide = () => emitTo("popup", "popup-view", { kind: "hidden" })
    // The popup's page may load after the last view was sent.
    const stop = listen("popup-ready", () => emitTo("popup", "popup-view", latest.current))
    // A reload runs no cleanup, and must not leave a dead card on screen.
    window.addEventListener("pagehide", hide)
    return () => {
      stop()
      window.removeEventListener("pagehide", hide)
      hide()
    }
  }, [])

  useEffect(() => emitTo("popup", "popup-view", latest.current), [json])
}

/** A window hidden in the tray loses the focus too, so this needs no call into Tauri. */
function useDocumentFocus(): boolean {
  const [focused, setFocused] = useState(() => document.hasFocus())
  useEffect(() => {
    const on = () => setFocused(true)
    const off = () => setFocused(false)
    setFocused(document.hasFocus())
    window.addEventListener("focus", on)
    window.addEventListener("blur", off)
    return () => {
      window.removeEventListener("focus", on)
      window.removeEventListener("blur", off)
    }
  }, [])
  return focused
}

// The key we already said another program has: reconnecting remounts this bridge.
let refusedKey: string | null = null

// A press that reconnects remounts this bridge, and its notice must still be read.
let carriedNotice: PopupInput["notice"] = null

function useNotice() {
  const [notice, setNotice] = useState(() => carriedNotice)
  useEffect(() => {
    carriedNotice = null
  }, [])
  useEffect(() => {
    if (!notice) return
    const id = setTimeout(() => setNotice(null), notice.tone === "error" ? ERROR_LINGER_MS : LINGER_MS)
    return () => clearTimeout(id)
  }, [notice])
  return [notice, setNotice] as const
}

/** Nano's text since your last message, until a moment after it stops being said. */
function useReply(messages: TranscriptMessage[], speaking: boolean, held: boolean): string | null {
  const [pressedAt, setPressedAt] = useState(0)
  const [wasHeld, setWasHeld] = useState(held)
  const [dismissed, setDismissed] = useState("")
  if (held !== wasHeld) {
    setWasHeld(held)
    if (held) {
      setPressedAt(Date.now())
      setDismissed("")
    }
  }

  const lastOfYours = messages.findLastIndex((m) => m.role === "user")
  // Your words may arrive late, so what Nano said before the press is dropped by time too.
  const text = messages
    .slice(lastOfYours + 1)
    .filter((m) => m.seenAt >= pressedAt)
    .map((m) => m.text)
    .join(" ")
    .trim()

  // Speech may go on after a tool call: what was already dismissed stays gone.
  const fresh = text.startsWith(dismissed) ? text.slice(dismissed.length).trim() : text

  useEffect(() => {
    if (speaking || !fresh) return
    const id = setTimeout(() => setDismissed(text), LINGER_MS)
    return () => clearTimeout(id)
  }, [speaking, text, fresh])

  return fresh || null
}

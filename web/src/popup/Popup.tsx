import { useEffect, useLayoutEffect, useRef, useState } from "react"
import { Orb } from "@/components/Orb"
import { Wave } from "@/components/Wave"
import { ConfirmCard } from "@/components/transcript/ConfirmCard"
import type { PopupAction, PopupView } from "@/desktop/popupView"
import { call, emitTo, listen } from "@/desktop/tauri"
import type { OrbMood } from "@/orb/network"

type Shown = Exclude<PopupView, { kind: "hidden" }>

const FADE_MS = 200

const act = (action: PopupAction) => emitTo("main", "popup-action", action)

export function Popup() {
  const [shown, setShown] = useState<Shown | null>(null)
  const [leaving, setLeaving] = useState(false)
  const [level, setLevel] = useState(0)
  // Replaced by the real limit for the monitor once the window is placed.
  const [tallest, setTallest] = useState(() => Math.round(window.screen.availHeight * 0.7))
  const card = useRef<HTMLDivElement>(null)
  const unanswered = useRef(new Map<string, () => void>())
  const laidOut = useRef("")

  useEffect(() => {
    const stopView = listen<PopupView>(
      "popup-view",
      (view) => {
        setLeaving(view.kind === "hidden")
        if (view.kind !== "hidden") setShown(view)
        // A level belongs to the voice that was on screen with it.
        if (view.kind === "think" || view.kind === "hidden") setLevel(0)
      },
      () => emitTo("main", "popup-ready", null),
    )
    const stopLevel = listen<number>("popup-level", setLevel)
    const stopAnswer = listen<{ id: string }>("popup-answer", ({ id }) => unanswered.current.get(id)?.())
    return () => {
      stopAnswer()
      stopView()
      stopLevel()
    }
  }, [])

  useEffect(() => {
    if (!leaving) return
    const still = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches
    const id = setTimeout(
      () => {
        setShown(null)
        setLeaving(false)
        laidOut.current = ""
        call("popup_hide").catch((err) => console.error("could not hide the popup", err))
      },
      still ? 0 : FADE_MS,
    )
    return () => clearTimeout(id)
  }, [leaving])

  // The window is hidden until this first call, and a hidden page gets no animation frame or
  // ResizeObserver callback. So measure right after React writes the page, which needs neither.
  useLayoutEffect(() => {
    const el = card.current
    if (!el) return
    const interactive = shown?.kind === "confirm" || shown?.kind === "task"
    const layout = () => {
      const height = el.offsetHeight
      const key = `${height} ${interactive}`
      if (key === laidOut.current) return
      laidOut.current = key
      call<number>("popup_layout", { height, interactive }).then(
        (max) => {
          if (max) setTallest(Math.floor(max))
        },
        (err) => {
          laidOut.current = ""
          console.error("could not place the popup", err)
        },
      )
    }
    layout()
    if (typeof ResizeObserver === "undefined") return
    const watch = new ResizeObserver(layout)
    watch.observe(el)
    return () => watch.disconnect()
  }, [shown, tallest])

  // The card keeps its buttons disabled until this settles.
  const decide = (type: "approve" | "cancel", id: string) =>
    new Promise<string>((resolve) => {
      unanswered.current.set(id, () => resolve("ok"))
      act({ type, id })
    })

  if (!shown) return null
  return (
    <main className={`hud popup ${leaving ? "leaving" : ""}`}>
      <div ref={card} style={{ "--tallest": `${tallest}px` } as React.CSSProperties}>
        <Card view={shown} level={level} decide={decide} />
      </div>
    </main>
  )
}

function Card({
  view,
  level,
  decide,
}: {
  view: Shown
  level: number
  decide: (type: "approve" | "cancel", id: string) => Promise<string>
}) {
  // Speech is quiet; the same gain as the orb's.
  const loud = Math.min(1, level * 2)
  switch (view.kind) {
    case "listen":
      return (
        <div className="pop row">
          <SmallOrb mood="listen" level={level} />
          <Wave level={loud} />
          <span className="lab">Listening</span>
        </div>
      )
    case "think":
      return (
        <div className="pop row">
          <SmallOrb mood="think" level={level} />
          <span className="lab">{view.label}</span>
        </div>
      )
    case "speak":
      return (
        <div className="pop say">
          <SmallOrb mood="speak" level={level} />
          <div className="last-lines">
            <p>{view.text}</p>
          </div>
        </div>
      )
    case "notice":
      return (
        <div className={`pop say ${view.tone === "error" ? "warm" : ""}`} role="status">
          <SmallOrb mood={view.tone === "error" ? "confirm" : "idle"} level={0} />
          <p>{view.text}</p>
        </div>
      )
    case "task": {
      const { id, app, state, step } = view.task
      return (
        <div className="pop job">
          <SmallOrb mood="think" level={0} />
          <div>
            {app}
            <small>{state === "waiting" ? "Waiting for your answer" : step || "Looking at the window"}</small>
          </div>
          <button type="button" onClick={() => act({ type: "stop", id })}>
            Stop
          </button>
        </div>
      )
    }
    case "confirm": {
      const { record, listening } = view
      return (
        <div className="pop warm approval">
          <ConfirmCard
            key={record.id}
            record={record}
            active
            // The main window has the session; it shows what goes wrong.
            onDecision={(decision) => decide(decision, record.id)}
          />
          {listening ? <Wave level={loud} /> : null}
        </div>
      )
    }
  }
}

function SmallOrb({ mood, level }: { mood: OrbMood; level: number }) {
  return (
    <span className="slot">
      <Orb mood={mood} level={level} />
    </span>
  )
}

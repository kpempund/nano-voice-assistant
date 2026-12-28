import type { ConfirmRecord, TaskRecord } from "@/agent/timeline"
import type { OrbMood } from "@/orb/network"

export type PopupView =
  | { kind: "hidden" }
  | { kind: "listen" }
  | { kind: "think"; label: string }
  | { kind: "speak"; text: string }
  | { kind: "confirm"; record: ConfirmRecord; listening: boolean }
  | { kind: "task"; task: TaskRecord }
  | { kind: "notice"; tone: "info" | "error"; text: string }

export type PopupAction = { type: "approve" | "cancel" | "stop"; id: string }

export interface PopupInput {
  mainFocused: boolean
  held: boolean
  mood: OrbMood
  label: string
  /** Nano's text since your last message; null 2.5 s after the voice ends. */
  reply: string | null
  confirm: ConfirmRecord | null
  task: TaskRecord | null
  notice: { tone: "info" | "error"; text: string } | null
}

/** What the popup shows; the first that applies wins. */
export function popupView(s: PopupInput): PopupView {
  if (s.mainFocused) return { kind: "hidden" }
  if (s.notice) return { kind: "notice", ...s.notice }
  if (s.confirm) return { kind: "confirm", record: s.confirm, listening: s.held }
  if (s.held) return { kind: "listen" }
  if (s.reply) return { kind: "speak", text: s.reply }
  if (s.task) return { kind: "task", task: s.task }
  if (s.mood === "think" || s.mood === "speak") return { kind: "think", label: s.label }
  return { kind: "hidden" }
}

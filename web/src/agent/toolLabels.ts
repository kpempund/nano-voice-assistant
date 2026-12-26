import type { ToolStatus } from "./events"

const calendar = ["Checking your calendar", "Checked your calendar", "Could not check your calendar"] as const
const mail = ["Reading your email", "Read your email", "Could not read your email"] as const

const LABELS: Record<string, readonly [running: string, done: string, error: string]> = {
  get_events: calendar,
  query_freebusy: calendar,
  manage_event: ["Updating your calendar", "Updated your calendar", "Could not update your calendar"],
  search_gmail_messages: ["Searching your email", "Searched your email", "Could not search your email"],
  get_gmail_message_content: mail,
  get_gmail_messages_content_batch: mail,
  get_gmail_thread_content: mail,
  draft_gmail_message: ["Saving the draft", "Saved the draft", "Could not save the draft"],
  send_gmail_message: ["Sending the email", "Email sent", "Could not send the email"],
  search_contacts: ["Searching your contacts", "Searched your contacts", "Could not search your contacts"],
}

/** Plain words for a tool call; a tool without its own label shows its name. */
export function toolLabel(name: string, status: ToolStatus): string {
  const label = Object.hasOwn(LABELS, name) ? LABELS[name] : undefined
  return label ? label[status === "running" ? 0 : status === "done" ? 1 : 2] : name
}

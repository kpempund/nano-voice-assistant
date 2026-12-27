import type { ToolStatus } from "./events"

const calendar = ["Checking your calendar", "Checked your calendar", "Could not check your calendar"] as const
const mail = ["Reading your email", "Read your email", "Could not read your email"] as const

const volume = ["Changing the volume", "Changed the volume", "Could not change the volume"] as const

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
  pc_open_app: ["Opening the app", "Opened the app", "Could not open the app"],
  pc_type_text: ["Typing", "Typed the text", "Could not type the text"],
  pc_stop_task: ["Stopping the task", "Stopped the task", "Could not stop the task"],
  pc_media_play: ["Resuming the music", "Resumed the music", "Could not resume the music"],
  pc_media_pause: ["Pausing the music", "Paused the music", "Could not pause the music"],
  pc_media_next: ["Skipping the track", "Skipped the track", "Could not skip the track"],
  pc_media_previous: ["Going back a track", "Went back a track", "Could not go back a track"],
  pc_volume_up: volume,
  pc_volume_down: volume,
  pc_volume_mute: volume,
  pc_volume_unmute: volume,
  pc_volume_set: volume,
}

/** Plain words for a tool call; a tool without its own label shows its name. */
export function toolLabel(name: string, status: ToolStatus): string {
  const label = Object.hasOwn(LABELS, name) ? LABELS[name] : undefined
  return label ? label[status === "running" ? 0 : status === "done" ? 1 : 2] : name
}

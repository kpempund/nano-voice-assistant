import type { Settings } from "@/api/types"

/** Keep in step with api/nano_api/settings_store.py and the display_name limit there. */
export const MAX_NAME = 40
export const MAX_BOOST_WORDS = 50
export const MAX_BOOST_CHARS = 50

/** The changes not yet saved, after `patch`: a value put back to the saved one is no longer a change. */
export function editDraft(saved: Settings, draft: Partial<Settings>, patch: Partial<Settings>): Partial<Settings> {
  const next: Partial<Settings> = { ...draft, ...patch }
  if (next.efforts) {
    const efforts = { ...draft.efforts, ...patch.efforts }
    next.efforts = Object.fromEntries(Object.entries(efforts).filter(([model, e]) => saved.efforts[model] !== e))
    if (Object.keys(next.efforts).length === 0) delete next.efforts
  }
  for (const key of Object.keys(next) as (keyof Settings)[]) {
    if (key !== "efforts" && JSON.stringify(next[key]) === JSON.stringify(saved[key])) delete next[key]
  }
  return next
}

/** What the page shows: the saved settings with the changes on top. */
export function withDraft(saved: Settings, draft: Partial<Settings>): Settings {
  return { ...saved, ...draft, efforts: { ...saved.efforts, ...draft.efforts } }
}

export function draftError({ display_name, stt_boost }: Partial<Settings>): string | null {
  if (display_name !== undefined && display_name.trim().length > MAX_NAME) {
    return `Display name: use at most ${MAX_NAME} characters`
  }
  if (stt_boost && stt_boost.length > MAX_BOOST_WORDS) return `Boost words: use at most ${MAX_BOOST_WORDS} words`
  if (stt_boost?.some((word) => word.length > MAX_BOOST_CHARS)) {
    return `Boost words: each at most ${MAX_BOOST_CHARS} characters`
  }
  return null
}

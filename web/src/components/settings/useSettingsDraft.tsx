import { createContext, useContext, useState, type Dispatch, type ReactNode, type SetStateAction } from "react"
import type { Settings } from "@/api/types"

type Draft = [Partial<Settings>, Dispatch<SetStateAction<Partial<Settings>>>]

const Context = createContext<Draft | null>(null)

/** Holds the unsaved changes above the session, so that neither a reconnect (which remounts
 *  everything under it) nor a visit to another page throws them away. */
export function SettingsDraftProvider({ children }: { children: ReactNode }) {
  const draft = useState<Partial<Settings>>({})
  return <Context.Provider value={draft}>{children}</Context.Provider>
}

export function useSettingsDraft(): Draft {
  const shared = useContext(Context)
  const own = useState<Partial<Settings>>({})
  return shared ?? own
}

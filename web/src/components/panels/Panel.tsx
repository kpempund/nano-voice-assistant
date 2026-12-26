import { useId, useState, type ReactNode } from "react"
import { Icon } from "@/components/Icon"
import { readPref, writePref } from "@/lib/storage"

/** A framed side panel that folds down to its title and a one-line summary. */
export function Panel({
  id,
  title,
  className = "",
  summary,
  children,
}: {
  id: string
  title: string
  className?: string
  summary: ReactNode
  children: ReactNode
}) {
  const pref = `nano.panel.${id}`
  const [open, setOpen] = useState(() => readPref(pref) !== "shut")
  const body = useId()
  const toggle = () => {
    writePref(pref, open ? "shut" : "open")
    setOpen(!open)
  }
  return (
    <aside className={`panel ${className} ${open ? "" : "shut"}`} aria-label={title}>
      <h2>
        <button type="button" className="fold" aria-expanded={open} aria-controls={body} onClick={toggle}>
          <span>{title}</span>
          {open ? null : <span className="sum">{summary}</span>}
          <Icon name="chevron" />
        </button>
      </h2>
      <div id={body} hidden={!open}>
        {children}
      </div>
    </aside>
  )
}

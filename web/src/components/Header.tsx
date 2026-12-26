import { NavLink, Link } from "react-router"
import { toast } from "sonner"
import { Icon } from "@/components/Icon"
import { errorMessage } from "@/lib/errors"
import { useNano } from "@/session/NanoSessionProvider"

const LINKS = [
  ["/connections", "Connections", "connections"],
  ["/history", "History", "history"],
  ["/settings", "Settings", "settings"],
] as const

export default function Header() {
  const { status, agentIdentity, newSession } = useNano()
  return (
    <header className="topbar">
      <Link to="/" className="brand" aria-label="Nano">
        N<i />A<i />N<i />O
      </Link>
      <div className="icons">
        <button
          type="button"
          className="new"
          disabled={status !== "connected" || !agentIdentity}
          onClick={() =>
            newSession().catch((err: unknown) =>
              toast.error("Could not start a new session", {
                description: errorMessage(err),
              }),
            )
          }
        >
          <Icon name="plus" />
          <span>New session</span>
        </button>
        {LINKS.map(([to, label, icon]) => (
          <NavLink key={to} to={to} aria-label={label} title={label}>
            <Icon name={icon} />
          </NavLink>
        ))}
      </div>
    </header>
  )
}

import { Clock, Plug, Settings } from "lucide-react"
import { Link } from "react-router"
import { HealthPills } from "@/components/HealthPills"
import { Button } from "@/components/ui/button"
import { useNano } from "@/session/NanoSessionProvider"
import { errorMessage } from "@/lib/errors"
import { toast } from "sonner"

export default function Header() {
  const { status, agentIdentity, newSession } = useNano()
  return (
    <header className="flex items-center gap-3 border-b border-border px-4 py-3">
      <Link to="/" className="text-lg font-semibold">
        Nano (นาโน)
      </Link>
      <HealthPills />
      <Button
        size="sm"
        disabled={status !== "connected" || !agentIdentity}
        onClick={() =>
          newSession().catch((err: unknown) =>
            toast.error("Could not start a new session", {
              description: errorMessage(err),
            }),
          )
        }
      >
        New session
      </Button>
      <Button asChild variant="ghost" size="icon">
        <Link to="/settings" aria-label="Settings">
          <Settings />
        </Link>
      </Button>
      <Button asChild variant="ghost" size="icon">
        <Link to="/connections" aria-label="Connections">
          <Plug />
        </Link>
      </Button>
      <Button asChild variant="ghost" size="icon">
        <Link to="/history" aria-label="History">
          <Clock />
        </Link>
      </Button>
    </header>
  )
}

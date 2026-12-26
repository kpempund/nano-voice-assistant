import type { ToolStatus } from "@/agent/events"
import { toolLabel } from "@/agent/toolLabels"
import { Icon } from "@/components/Icon"

export function ToolChip({ name, status }: { name: string; status: ToolStatus }) {
  return (
    <div className={`tool ${status}`} data-testid="tool" data-status={status} title={name}>
      {status === "running" ? <b /> : <Icon name={status === "done" ? "check" : "cross"} />}
      <span>{toolLabel(name, status)}</span>
    </div>
  )
}

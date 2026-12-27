import { ApprovalPanel } from "@/components/transcript/ApprovalPanel"
import { TaskPanel } from "@/components/transcript/TaskCard"
import { ConnectionsPanel } from "./ConnectionsPanel"
import { NextUpPanel } from "./NextUpPanel"
import { SystemPanel } from "./SystemPanel"

export function SidePanels() {
  return (
    <div className="side scr">
      <ApprovalPanel />
      <TaskPanel />
      <SystemPanel />
      <NextUpPanel />
      <ConnectionsPanel />
    </div>
  )
}

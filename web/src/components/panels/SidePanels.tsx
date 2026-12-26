import { ApprovalPanel } from "@/components/transcript/ApprovalPanel"
import { ConnectionsPanel } from "./ConnectionsPanel"
import { NextUpPanel } from "./NextUpPanel"
import { SystemPanel } from "./SystemPanel"

export function SidePanels() {
  return (
    <div className="side scr">
      <ApprovalPanel />
      <SystemPanel />
      <NextUpPanel />
      <ConnectionsPanel />
    </div>
  )
}

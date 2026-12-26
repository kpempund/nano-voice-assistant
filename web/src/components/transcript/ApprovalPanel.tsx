import { useNano } from "@/session/NanoSessionProvider"
import { ConfirmCard } from "./ConfirmCard"
import { useActiveConfirm } from "./useActiveConfirm"

export function ApprovalPanel() {
  const { rpc } = useNano()
  const record = useActiveConfirm()
  if (!record) return null
  return (
    <ConfirmCard
      key={record.id}
      record={record}
      active
      onDecision={(decision) =>
        rpc("confirm_decision", JSON.stringify({ action_id: record.id, decision }), 20000)
      }
    />
  )
}

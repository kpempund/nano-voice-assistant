import { GoogleCard } from "@/components/connections/GoogleCard"
import { McpCard } from "@/components/connections/McpCard"

export default function ConnectionsPage() {
  return (
    <main className="mx-auto w-full max-w-3xl space-y-4 p-6">
      <h1 className="text-xl font-semibold">Connections</h1>
      <GoogleCard />
      <McpCard />
    </main>
  )
}

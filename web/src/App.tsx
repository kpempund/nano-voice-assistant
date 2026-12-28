import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { BrowserRouter, Route, Routes } from "react-router"
import Header from "@/components/Header"
import { SettingsDraftProvider } from "@/components/settings/useSettingsDraft"
import { Toaster } from "@/components/ui/sonner"
import { TooltipProvider } from "@/components/ui/tooltip"
import { DesktopBridge } from "@/desktop/DesktopBridge"
import { LocalVoice } from "@/desktop/LocalVoice"
import ConnectionsPage from "@/pages/ConnectionsPage"
import HistoryPage from "@/pages/HistoryPage"
import MainPage from "@/pages/MainPage"
import SessionDetailPage from "@/pages/SessionDetailPage"
import SettingsPage from "@/pages/SettingsPage"
import { NanoSessionRoot } from "@/session/NanoSessionProvider"

const queryClient = new QueryClient()

export default function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <TooltipProvider>
        <BrowserRouter>
          <SettingsDraftProvider>
            <NanoSessionRoot>
              <DesktopBridge />
              <LocalVoice />
              <div className="hud">
                <Header />
                <Routes>
                  <Route path="/" element={<MainPage />} />
                  <Route path="/connections" element={<ConnectionsPage />} />
                  <Route path="/settings" element={<SettingsPage />} />
                  <Route path="/history" element={<HistoryPage />} />
                  <Route path="/history/:sessionId" element={<SessionDetailPage />} />
                </Routes>
              </div>
            </NanoSessionRoot>
          </SettingsDraftProvider>
        </BrowserRouter>
        <Toaster />
      </TooltipProvider>
    </QueryClientProvider>
  )
}

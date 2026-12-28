import { StrictMode } from "react"
import { createRoot } from "react-dom/client"
import "@fontsource/chakra-petch/400.css"
import "@fontsource/chakra-petch/500.css"
import "@fontsource/chakra-petch/600.css"
import "@fontsource/ibm-plex-sans-thai/400.css"
import "@fontsource/ibm-plex-sans-thai/500.css"
import "@fontsource/ibm-plex-sans-thai/600.css"
import "../index.css"
import "../hud.css"
import "./popup.css"
import { Popup } from "./Popup"

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <Popup />
  </StrictMode>,
)

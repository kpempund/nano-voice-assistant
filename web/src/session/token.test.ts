import { vi } from "vitest"
import { api } from "@/api/client"
import { fetchConnectionDetails } from "./token"

test("fetchConnectionDetails maps url/token", async () => {
  vi.spyOn(api, "token").mockResolvedValue({
    url: "ws://localhost:7880",
    token: "t",
    room: "nano-1",
    identity: "me",
  })
  await expect(fetchConnectionDetails()).resolves.toEqual({
    serverUrl: "ws://localhost:7880",
    participantToken: "t",
  })
})

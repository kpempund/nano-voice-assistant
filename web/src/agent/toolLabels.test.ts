import { expect, test } from "vitest"
import { toolLabel } from "./toolLabels"

test("pc steps read as plain words", () => {
  expect(toolLabel("pc_open_app", "running")).toBe("Opening the app")
  expect(toolLabel("pc_type_text", "error")).toBe("Could not type the text")
  expect(toolLabel("pc_media_pause", "done")).toBe("Paused the music")
  expect(toolLabel("pc_media_play", "done")).toBe("Resumed the music")
  expect(toolLabel("pc_media_next", "running")).toBe("Skipping the track")
  expect(toolLabel("pc_media_previous", "done")).toBe("Went back a track")
})

test.each(["up", "down", "mute", "unmute", "set"])("volume %s", (command) => {
  expect(toolLabel(`pc_volume_${command}`, "done")).toBe("Changed the volume")
})

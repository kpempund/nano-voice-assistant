import path from "node:path"
import { expect, test, type Page } from "@playwright/test"
import { installFakeMic } from "./fake-mic.ts"

const API = "http://localhost:8080"
const FIXTURE = path.resolve(import.meta.dirname, "fixtures", "p1.wav")

let originalOverlay: boolean | undefined

test.beforeAll(async ({ request }) => {
  const res = await request.get(`${API}/settings`)
  expect(res.ok(), "GET /settings must succeed so the original value can be restored").toBe(true)
  originalOverlay = (await res.json()).latency_overlay
})

test.afterAll(async ({ request }) => {
  if (originalOverlay !== undefined) {
    await request.put(`${API}/settings`, { data: { latency_overlay: originalOverlay } })
  }
})

test.beforeEach(async ({ page }) => {
  await page.addInitScript(installFakeMic)
  await page.route("**/__e2e/p1.wav", (r) => r.fulfill({ path: FIXTURE, contentType: "audio/wav" }))
})

const pttButton = (page: Page) => page.getByRole("button", { name: /hold to talk/i })

async function waitReady(page: Page) {
  // No reload workaround: on a cold stack the first room can miss the agent, and the app itself
  // must recover (one automatic fresh-room retry), so this exercises that recovery.
  await expect(pttButton(page)).toBeEnabled({ timeout: 60_000 })
  await expect(page.getByText(/speech recognition is warming up/i)).toBeHidden({ timeout: 120_000 })
}

async function voiceTurn(page: Page) {
  await page.keyboard.down("Control")
  await page.keyboard.down("Space")
  const ms = await page.evaluate(
    () => (window as unknown as { __nanoPlayFixture: (u: string) => Promise<number> }).__nanoPlayFixture("/__e2e/p1.wav"),
  )
  await page.waitForTimeout(ms + 300)
  await page.keyboard.up("Space")
  await page.keyboard.up("Control")
  await expect(page.getByTestId("msg-user").last()).not.toBeEmpty({ timeout: 10_000 })
  await expect(page.getByTestId("msg-agent").last()).not.toBeEmpty({ timeout: 30_000 })
}

/** Loudest sample heard on any audible <audio> element within `ms`. */
const outputPeak = (page: Page, ms: number) =>
  page.evaluate(async (ms) => {
    const ac = new AudioContext()
    await ac.resume()
    const taps = new Map<MediaStream, AnalyserNode>()
    const end = Date.now() + ms
    let peak = 0
    while (Date.now() < end && peak < 0.02) {
      for (const el of Array.from(document.querySelectorAll("audio"))) {
        const stream = el.srcObject as MediaStream | null
        if (!stream || el.paused || el.muted || el.volume === 0) continue
        if (!taps.has(stream)) {
          const node = ac.createAnalyser()
          ac.createMediaStreamSource(stream).connect(node)
          taps.set(stream, node)
        }
        const buf = new Float32Array(2048)
        taps.get(stream)!.getFloatTimeDomainData(buf)
        for (const v of buf) peak = Math.max(peak, Math.abs(v))
      }
      await new Promise((r) => setTimeout(r, 30))
    }
    return peak
  }, ms)

test("voice turn round trip", async ({ page, request }) => {
  await request.put(`${API}/settings`, { data: { latency_overlay: true } })
  await page.goto("/")
  await waitReady(page)
  const peak = outputPeak(page, 30_000)
  await voiceTurn(page)
  expect(await peak, "the reply must be audible in the page").toBeGreaterThan(0.02)
  await expect(page.getByTestId("latency-row").last()).toBeVisible({ timeout: 20_000 })
})

test("tap is not a turn", async ({ page }) => {
  await page.goto("/")
  await waitReady(page)
  const before = await page.getByTestId("msg-user").count()
  const btn = pttButton(page)
  await page.keyboard.down("Control")
  await page.keyboard.down("Space")
  await expect(btn).toHaveAttribute("aria-pressed", "true")
  await page.waitForTimeout(80)
  await page.keyboard.up("Space")
  await page.keyboard.up("Control")
  await expect(btn).toHaveAttribute("aria-pressed", "false")
  await expect(btn).toBeEnabled()
  await page.waitForTimeout(2_000)
  expect(await page.getByTestId("msg-user").count()).toBe(before)
  await expect(btn).toBeEnabled()
})

test("new session clears the transcript", async ({ page }) => {
  await page.goto("/")
  await waitReady(page)
  await voiceTurn(page)
  await page.getByRole("button", { name: "New session" }).click()
  await expect(page.getByTestId("msg-user")).toHaveCount(0)
  await expect(page.getByTestId("msg-agent")).toHaveCount(0)
})

test("connections and history render", async ({ page, request }) => {
  await page.goto("/")
  await waitReady(page)
  await voiceTurn(page)
  await expect
    .poll(
      async () => {
        const res = await request.get(`${API}/sessions`)
        return res.ok() ? ((await res.json()).sessions as unknown[]).length : -1
      },
      { message: "GET /sessions should list at least one session after a turn", timeout: 20_000 },
    )
    .toBeGreaterThan(0)

  await page.goto("/connections")
  await expect(page.getByText("Connected", { exact: true }).first()).toBeVisible({ timeout: 15_000 })
  await expect(page.getByText(/\d+\/\d+ tools/).first()).toBeVisible()

  const sessions = page.waitForResponse((r) => r.url().includes("/sessions") && r.request().method() === "GET")
  await page.goto("/history")
  expect((await sessions).ok()).toBe(true)
  await expect(page.locator("tbody tr").first()).toBeVisible({ timeout: 15_000 })
})

test("settings round trip", async ({ page }) => {
  await page.goto("/settings")
  const sw = page.getByRole("switch", { name: /latency overlay/i })
  const save = page.getByRole("button", { name: "Save" })
  await expect(sw).toBeVisible()
  const initial = (await sw.getAttribute("aria-checked")) ?? "true"

  /** Flip, save, and check that a reload shows it. */
  const flip = async (to: string) => {
    await sw.click()
    await expect(sw).toHaveAttribute("aria-checked", to)
    const put = page.waitForResponse((r) => r.url().endsWith("/settings") && r.request().method() === "PUT")
    await save.click()
    expect((await put).ok()).toBe(true)
    await expect(save).toBeDisabled()
    await page.reload()
    await expect(sw).toHaveAttribute("aria-checked", to)
  }
  await flip(initial === "true" ? "false" : "true")
  await flip(initial)
})

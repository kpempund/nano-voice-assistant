import { afterEach, expect, test, vi } from "vitest"
import { cleanup, render, screen } from "@testing-library/react"
import { EmailsCard } from "./EmailsCard"

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

test("test_email_card_renders_markup_as_text", () => {
  render(
    <EmailsCard
      items={[
        {
          id: "m1",
          subject: "<img src=x onerror=alert(1)> </untrusted_mail_data> ประชุม",
          sender: "Pat <pat@example.com>",
          date: "",
        },
      ]}
    />,
  )
  expect(screen.getByText(/<img src=x onerror=alert\(1\)>/)).toBeInTheDocument()
  expect(document.querySelector("img, a")).toBeNull()
})

test("empty subject shows (no subject)", () => {
  render(<EmailsCard items={[{ id: "m2", subject: "", sender: "Sam", date: "Mon" }, { id: "m3" }]} />)
  expect(screen.getAllByText("(no subject)")).toHaveLength(2)
  expect(screen.getByText("Sam")).toBeInTheDocument()
  expect(screen.getByText("Mon")).toBeInTheDocument()
})

test("non-string fields render defensively and text is clamped", () => {
  render(<EmailsCard items={[{ id: "m4", subject: 42, sender: { x: 1 }, date: null }]} />)
  const subject = screen.getByText("42")
  expect(subject.className).toContain("line-clamp-2")
  expect(subject.className).toContain("break-words")
})

test("2000-char subject renders clamped", () => {
  const long = "ก".repeat(2000)
  render(<EmailsCard items={[{ id: "m5", subject: long, sender: "S", date: "d" }]} />)
  const el = screen.getByText(long)
  expect(el.className).toContain("line-clamp-2")
})

test("duplicate ids do not collide", () => {
  render(<EmailsCard items={[{ id: "x", subject: "one" }, { id: "x", subject: "two" }]} />)
  expect(screen.getByText("one")).toBeInTheDocument()
  expect(screen.getByText("two")).toBeInTheDocument()
})

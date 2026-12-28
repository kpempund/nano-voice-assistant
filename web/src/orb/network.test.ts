import { expect, test, vi } from "vitest"
import { floorPath } from "@/components/Backdrop"
import { buildGeometry, NetworkOrb } from "./network"

test("the ball is the same every time and its wires join real nodes", () => {
  const a = buildGeometry(200)
  expect(buildGeometry(200)).toEqual(a)
  expect(a.nodes.length).toBe(200 * 8)
  expect(a.wires.length % 16).toBe(0)
  const nodes = new Set(Array.from({ length: 200 }, (_, i) => a.nodes.slice(i * 8, i * 8 + 3).join()))
  for (let i = 0; i < a.wires.length; i += 8) expect(nodes.has(a.wires.slice(i, i + 3).join())).toBe(true)
})

test("floor grid starts below the horizon and reaches the bottom", () => {
  const { d, top } = floorPath(1600, 400)
  expect(top).toBe(40)
  expect(d).toContain("M0 399.5H1600")
  expect(d).not.toContain("NaN")
})

test("the orb asks for no depth buffer: it never tests depth, and the buffer costs video memory", () => {
  const getContext = vi.fn(() => null)
  expect(NetworkOrb.create({ getContext } as unknown as HTMLCanvasElement, [0, 1, 1], [1, 1, 1])).toBeNull()
  expect(getContext).toHaveBeenCalledWith("webgl", expect.objectContaining({ depth: false, antialias: true }))
})

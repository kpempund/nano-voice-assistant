import { expect, test } from "vitest"
import { detectHardwareWebgl } from "./webgl"

const canvas = (renderer: string | null) =>
  ({
    getContext: () =>
      renderer === null
        ? null
        : {
            RENDERER: 1,
            getExtension: (n: string) => (n === "WEBGL_debug_renderer_info" ? { UNMASKED_RENDERER_WEBGL: 2 } : null),
            getParameter: (p: number) => (p === 2 ? renderer : "WebKit WebGL"),
          },
  }) as unknown as HTMLCanvasElement

test.each([
  ["ANGLE (NVIDIA, NVIDIA GeForce RTX 4050 Laptop GPU Direct3D11 vs_5_0 ps_5_0, D3D11)", true],
  ["ANGLE (Microsoft, Microsoft Basic Render Driver Direct3D11 vs_5_0 ps_5_0, D3D11)", false],
  ["ANGLE (Google, Vulkan 1.3.0 (SwiftShader Device (Subzero)), SwiftShader driver)", false],
  [null, false],
])("%s -> %s", (renderer, hardware) => {
  expect(detectHardwareWebgl(canvas(renderer))).toBe(hardware)
})

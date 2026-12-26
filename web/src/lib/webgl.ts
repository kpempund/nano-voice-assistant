const SOFTWARE = /swiftshader|warp|basic render|llvmpipe|software/i

let cached: boolean | undefined

/** False when WebGL would run on the CPU: the orb's shader then takes most of the machine. */
export function detectHardwareWebgl(canvas: HTMLCanvasElement = document.createElement("canvas")): boolean {
  try {
    const gl = canvas.getContext("webgl", { failIfMajorPerformanceCaveat: true }) as WebGLRenderingContext | null
    if (!gl) return false
    const info = gl.getExtension("WEBGL_debug_renderer_info")
    const renderer = String(gl.getParameter(info ? info.UNMASKED_RENDERER_WEBGL : gl.RENDERER))
    gl.getExtension("WEBGL_lose_context")?.loseContext()
    return !SOFTWARE.test(renderer)
  } catch {
    return false
  }
}

export function hasHardwareWebgl(): boolean {
  cached ??= detectHardwareWebgl()
  return cached
}

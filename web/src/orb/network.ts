/**
 * Nano's orb: glowing nodes in a ball, wired to their neighbours, with signals running along
 * the wires. Listening pulls waves in, speaking pushes them out. Plain WebGL 1, no dependency.
 */
export type OrbMood = "idle" | "listen" | "think" | "speak" | "confirm" | "success"
export type Rgb = [number, number, number]

export interface OrbFrame {
  /** Seconds since the orb started, and since the last frame. */
  t: number
  dt: number
  mood: OrbMood
  /** Voice level, 0 to 1. */
  level: number
  /** 1 tints the core amber (waiting for approval). */
  warm: number
}

const NODES = 2100
const PARAMS = ["size", "wobble", "spin", "twist", "fire", "core", "wave", "dir", "bright"] as const
type Params = Record<(typeof PARAMS)[number], number>

// prettier-ignore
const MOODS: Record<OrbMood, number[]> = {
  //         size  wob  spin twist fire core wave  dir bright
  idle:    [1.00, .022, .10, .00, .18, .42, .00,   1, .85],
  listen:  [ .94, .018, .07, .00, .30, .50, .09,  -1, 1.00],
  think:   [ .90, .030, .55, .85, 1.0, .62, .02,   1, 1.10],
  speak:   [1.02, .026, .14, .10, .60, .80, .10,   1, 1.15],
  confirm: [ .96, .012, .05, .00, .20, .60, .025,  1, 1.00],
  success: [1.06, .020, .16, .00, .80, 1.0, .08,   1, 1.30],
}

const MOVE = `
precision highp float;
attribute vec4 a;attribute vec4 b;
uniform mediump float uT;
uniform float uYaw,uPitch,uTwist,uSize,uWob,uWave,uPx,uR,uPh;
varying float vD,vR;
vec3 place(){
 vec3 p=a.xyz;float r=length(p);vR=r;
 p+=uWob*vec3(sin(uT*.9+a.w*6.3),sin(uT*.8+a.w*17.),cos(uT*.7+a.w*29.));
 p*=uSize*(1.+.012*sin(uT*1.3)+uWave*sin(r*9.-uPh));
 float w=uYaw+uTwist*sin(uT*1.1)*(1.-r)*2.2;
 p=vec3(p.x*cos(w)+p.z*sin(w),p.y,p.z*cos(w)-p.x*sin(w));
 return vec3(p.x,p.y*cos(uPitch)-p.z*sin(uPitch),p.y*sin(uPitch)+p.z*cos(uPitch));
}
vec4 project(vec3 p){float k=3.6/(3.6-p.z);vD=clamp(p.z*.5+.5,0.,1.);return vec4(p.xy*k*uR,0.,1.);}
`
const tint = (inputs: string) => `
precision mediump float;
uniform vec3 uAcc,uLite;uniform float uWarm,uT,uBright;
${inputs}
vec3 tint(float hot){vec3 c=mix(uAcc,uLite,hot);return mix(c,mix(vec3(1.,.62,.2),vec3(1.,.9,.7),hot),uWarm*smoothstep(1.05,.25,vR-.2*sin(uT*1.6)));}
`
const BALL = "varying float vD,vR;"

const NODE_VS = `${MOVE}varying float vS;
void main(){vec3 p=place();gl_Position=project(p);vS=b.x;gl_PointSize=max(3.,b.x*uPx*(.55+.75*vD));}`
const NODE_FS = `${tint(BALL)}varying float vS;
void main(){float d=length(gl_PointCoord-.5)*2.;float c=smoothstep(.36,.2,d),g=pow(max(0.,1.-d),2.6);
 vec3 k=tint(clamp(c*(.02+.26*vS)+(1.-vR)*.3,0.,1.))*(c*.95+g*.55)*(.18+.95*vD*vD)*uBright;
 gl_FragColor=vec4(k,max(k.r,max(k.g,k.b)));}`

const WIRE_VS = `${MOVE}varying vec3 vE;
void main(){vec3 p=place();gl_Position=project(p);vE=b.xyz;}`
const WIRE_FS = `${tint(BALL)}varying vec3 vE;uniform float uFire;
void main(){float on=step(vE.z,uFire);float d=vE.x-fract(uT*(.35+vE.y*.6)+vE.y*7.)*1.5+.25;float s=on*exp(-d*d*40.);
 vec3 k=(tint(.1)*(.09+.30*vD*vD)+tint(.8)*s*(.35+.65*vD))*uBright;
 gl_FragColor=vec4(k,max(k.r,max(k.g,k.b)));}`

const GLOW_VS = `attribute vec4 a;varying vec2 q;void main(){q=a.xy;gl_Position=vec4(a.xy,0.,1.);}`
// The glow fades out before the edge of the canvas here: a CSS mask costs an extra pass per frame.
const GLOW_FS = `${tint("varying vec2 q;float vR=.3;")}uniform float uCore;
void main(){float d=length(q)/.48;
 vec3 k=tint(0.)*(.20*exp(-d*d*2.1)+.10*exp(-d*1.9))+tint(.55)*uCore*.62*exp(-d*d*16.)+vec3(1.)*uCore*.55*exp(-d*d*95.);
 k*=smoothstep(2.05,1.3,d)*clamp((1.-length(q))/.38,0.,1.);gl_FragColor=vec4(k,max(k.r,max(k.g,k.b)));}`

/** Seeded, so the ball has the same shape every time. */
function seededRandom(seed: number): () => number {
  let s = seed
  return () => {
    s = (s + 0x6d2b79f5) | 0
    let t = Math.imul(s ^ (s >>> 15), s | 1)
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61)
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296
  }
}

interface Geometry {
  nodes: Float32Array
  wires: Float32Array
}

let geometry: Geometry | undefined

/** Eight floats per vertex: position and phase, then size (nodes) or place on the wire (wires). */
export function buildGeometry(n = NODES): Geometry {
  const rnd = seededRandom(9)
  const points: number[][] = []
  for (let i = 0; i < n; i++) {
    const r = (0.08 + 0.94 * rnd() ** 0.46) * (rnd() < 0.03 ? 1.05 : 1)
    const y = rnd() * 2 - 1
    const h = rnd() * Math.PI * 2
    const q = Math.sqrt(1 - y * y)
    const u = rnd()
    points.push([q * Math.cos(h) * r, y * r, q * Math.sin(h) * r, rnd(), 0.55 + 0.75 * rnd() + 2.3 * u ** 9, rnd(), 0, 0])
  }
  const wires: number[] = []
  const seen = new Set<number>()
  for (let i = 0; i < n; i++) {
    const p = points[i]
    const near: [number, number][] = []
    for (let j = 0; j < n; j++) {
      if (j === i) continue
      const d = (p[0] - points[j][0]) ** 2 + (p[1] - points[j][1]) ** 2 + (p[2] - points[j][2]) ** 2
      if (d < 0.05) near.push([d, j])
    }
    near.sort((x, y) => x[0] - y[0])
    for (const [, j] of near.slice(0, i % 3 ? 2 : 4)) {
      const key = Math.min(i, j) * n + Math.max(i, j)
      if (seen.has(key)) continue
      seen.add(key)
      const speed = rnd()
      const rank = rnd()
      wires.push(...p.slice(0, 4), 0, speed, rank, 0, ...points[j].slice(0, 4), 1, speed, rank, 0)
    }
  }
  return { nodes: new Float32Array(points.flat()), wires: new Float32Array(wires) }
}

interface Mesh {
  buffer: WebGLBuffer
  count: number
}
interface Program {
  program: WebGLProgram
  locations: Map<string, WebGLUniformLocation | null>
}

export class NetworkOrb {
  private readonly current = Float32Array.from(MOODS.idle)
  private yaw = 0.4
  private phase = 0
  private readonly gl: WebGLRenderingContext
  private readonly accent: Rgb
  private readonly light: Rgb
  private readonly nodes: Mesh
  private readonly wires: Mesh
  private readonly quad: Mesh
  private readonly nodeProgram: Program
  private readonly wireProgram: Program
  private readonly glowProgram: Program

  private constructor(gl: WebGLRenderingContext, accent: Rgb, light: Rgb) {
    this.gl = gl
    this.accent = accent
    this.light = light
    geometry ??= buildGeometry()
    this.nodes = this.mesh(geometry.nodes)
    this.wires = this.mesh(geometry.wires)
    this.quad = this.mesh(new Float32Array([-1, -1, 0, 0, 0, 0, 0, 0, 3, -1, 0, 0, 0, 0, 0, 0, -1, 3, 0, 0, 0, 0, 0, 0]))
    this.nodeProgram = this.compile(NODE_VS, NODE_FS)
    this.wireProgram = this.compile(WIRE_VS, WIRE_FS)
    this.glowProgram = this.compile(GLOW_VS, GLOW_FS)
  }

  /** Null when the browser cannot draw it; the caller then shows a still picture. */
  static create(canvas: HTMLCanvasElement, accent: Rgb, light: Rgb): NetworkOrb | null {
    // WebGL adds a depth buffer unless told not to; everything here is blended, so it is never read.
    const gl = canvas.getContext("webgl", { alpha: true, premultipliedAlpha: true, antialias: true, depth: false })
    if (!gl) return null
    try {
      return new NetworkOrb(gl, accent, light)
    } catch (err) {
      console.warn("orb unavailable", err)
      return null
    }
  }

  private mesh(data: Float32Array): Mesh {
    const { gl } = this
    const buffer = gl.createBuffer()
    if (!buffer) throw new Error("no WebGL buffer")
    gl.bindBuffer(gl.ARRAY_BUFFER, buffer)
    gl.bufferData(gl.ARRAY_BUFFER, data, gl.STATIC_DRAW)
    return { buffer, count: data.length / 8 }
  }

  private compile(vertex: string, fragment: string): Program {
    const { gl } = this
    const program = gl.createProgram()
    for (const [type, source] of [
      [gl.VERTEX_SHADER, vertex],
      [gl.FRAGMENT_SHADER, fragment],
    ] as const) {
      const shader = gl.createShader(type)
      if (!shader) throw new Error("no WebGL shader")
      gl.shaderSource(shader, source)
      gl.compileShader(shader)
      if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(shader) ?? "shader")
      gl.attachShader(program, shader)
    }
    gl.bindAttribLocation(program, 0, "a")
    gl.bindAttribLocation(program, 1, "b")
    gl.linkProgram(program)
    if (!gl.getProgramParameter(program, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(program) ?? "link")
    return { program, locations: new Map() }
  }

  private draw(p: Program, mesh: Mesh, mode: number, uniforms: Record<string, number | Rgb>) {
    const { gl } = this
    gl.useProgram(p.program)
    for (const [name, value] of Object.entries(uniforms)) {
      let location = p.locations.get(name)
      if (location === undefined) {
        location = gl.getUniformLocation(p.program, name)
        p.locations.set(name, location)
      }
      if (!location) continue
      if (typeof value === "number") gl.uniform1f(location, value)
      else gl.uniform3fv(location, value)
    }
    gl.bindBuffer(gl.ARRAY_BUFFER, mesh.buffer)
    for (const i of [0, 1]) {
      gl.enableVertexAttribArray(i)
      gl.vertexAttribPointer(i, 4, gl.FLOAT, false, 32, i * 16)
    }
    gl.drawArrays(mode, 0, mesh.count)
  }

  render({ t, dt, mood, level, warm }: OrbFrame) {
    const { gl } = this
    const size = gl.drawingBufferWidth
    const step = Math.min(dt, 0.1)
    const ease = 1 - Math.exp(-step * 3.4)
    MOODS[mood].forEach((to, i) => (this.current[i] += (to - this.current[i]) * ease))
    const v = Object.fromEntries(PARAMS.map((name, i) => [name, this.current[i]])) as Params
    this.yaw += v.spin * step
    this.phase = (this.phase + v.dir * step * 7) % (Math.PI * 2)
    const talking = mood === "speak"
    const swell = mood === "confirm" || mood === "success" ? 1 : level

    const uniforms: Record<string, number | Rgb> = {
      uT: t % 3600,
      uYaw: this.yaw,
      uPitch: 0.28 + 0.06 * Math.sin(t * 0.21),
      uTwist: v.twist,
      uSize: v.size * (1 + 0.05 * level * (talking ? 1 : -0.4)),
      uWob: v.wobble,
      uWave: v.wave * swell,
      uPh: this.phase,
      uPx: size * 0.0135,
      uR: 0.48,
      uFire: v.fire,
      uCore: v.core + 0.5 * level * (talking ? 1 : 0.2),
      uBright: v.bright,
      uWarm: warm,
      uAcc: this.accent,
      uLite: this.light,
    }
    gl.viewport(0, 0, size, size)
    gl.clearColor(0, 0, 0, 0)
    gl.clear(gl.COLOR_BUFFER_BIT)
    gl.enable(gl.BLEND)
    gl.blendFunc(gl.ONE, gl.ONE)
    this.draw(this.glowProgram, this.quad, gl.TRIANGLES, uniforms)
    this.draw(this.wireProgram, this.wires, gl.LINES, uniforms)
    this.draw(this.nodeProgram, this.nodes, gl.POINTS, uniforms)
  }
}

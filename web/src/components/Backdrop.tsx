import { memo, useCallback, useRef, useState } from "react"
import { useResize } from "@/lib/useResize"

let seed = 4
const random = () => (seed = (seed * 16807) % 2147483647) / 2147483647
const STARS = Array.from({ length: 70 }, () => ({
  cx: Math.round(random() * 1600),
  cy: Math.round(random() * 640),
  r: 0.5 + random() ** 3 * 1.1,
  opacity: 0.2 + random() * 0.6,
}))

/** Floor grid in perspective, drawn at the floor's real size so the hairlines stay sharp. */
export function floorPath(width: number, height: number): { d: string; top: number } {
  const top = Math.round(height * 0.1)
  const run = height - top
  const far = 8
  const cell = 132
  const step = 0.26
  const middle = Math.round(width / 2) + 0.5
  const y = (z: number) => Math.round(top + run / z) + 0.5
  let d = ""
  for (let z = 1; z <= far && run / z - run / (z + step) >= 5; z += step) {
    d += `M0 ${z === 1 ? height - 0.5 : y(z)}H${width}`
  }
  const columns = Math.ceil(((width / 2) * far) / cell)
  for (let i = -columns; i <= columns; i++) {
    d += `M${(middle + (i * cell) / far).toFixed(1)} ${y(far)}L${middle + i * cell} ${height}`
  }
  return { d, top }
}

/** Night sky and floor grid behind the main screen. */
export const Backdrop = memo(function Backdrop() {
  const floor = useRef<HTMLDivElement>(null)
  const [size, setSize] = useState({ width: 0, height: 0 })
  useResize(
    floor,
    useCallback((el) => setSize({ width: el.clientWidth, height: el.clientHeight }), []),
  )
  const { width, height } = size
  const { d, top } = floorPath(width, height)
  return (
    <div className="backdrop" aria-hidden>
      <svg className="stars" viewBox="0 0 1600 900" preserveAspectRatio="xMidYMin slice">
        {STARS.map((s, i) => (
          <circle key={i} {...s} />
        ))}
      </svg>
      <div className="floor" ref={floor}>
        {width && height ? (
          <svg viewBox={`0 0 ${width} ${height}`}>
            <linearGradient id="floor-fade" gradientUnits="userSpaceOnUse" x1="0" y1={top} x2="0" y2={height}>
              <stop offset="0" stopColor="var(--acc)" stopOpacity="0" />
              <stop offset=".3" stopColor="var(--acc)" stopOpacity=".26" />
              <stop offset="1" stopColor="var(--acc)" stopOpacity=".5" />
            </linearGradient>
            <path d={d} stroke="url(#floor-fade)" />
          </svg>
        ) : null}
      </div>
    </div>
  )
})

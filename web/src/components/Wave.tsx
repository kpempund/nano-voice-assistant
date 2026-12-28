const BARS = 13

/** A 13-bar mic wave; `level` is 0 to 1. */
export function Wave({ level }: { level: number }) {
  // Middle bars are tallest; the sine makes neighbours move apart as the level changes.
  const bar = (i: number) =>
    0.12 + 0.88 * level * (0.35 + 0.65 * Math.abs(Math.sin(level * 9 + i * 1.9))) * (1 - Math.abs(i - 6) / 9)
  return (
    <span className="wave" aria-hidden>
      {Array.from({ length: BARS }, (_, i) => (
        <i key={i} style={{ transform: `scaleY(${bar(i).toFixed(3)})` }} />
      ))}
    </span>
  )
}

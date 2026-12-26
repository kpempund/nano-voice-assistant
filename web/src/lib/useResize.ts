import { useEffect, type RefObject } from "react"

/** Runs `onResize` when the element is first laid out and whenever its size changes. */
export function useResize(ref: RefObject<Element | null>, onResize: (el: Element) => void) {
  useEffect(() => {
    const el = ref.current
    if (!el || typeof ResizeObserver === "undefined") return
    const observer = new ResizeObserver(() => onResize(el))
    observer.observe(el)
    return () => observer.disconnect()
  }, [ref, onResize])
}

export interface KeyCombo {
  ctrl: boolean;
  alt: boolean;
  shift: boolean;
  meta: boolean;
  code: string;
}

type EventKeys = Pick<KeyboardEvent, "code" | "ctrlKey" | "altKey" | "shiftKey" | "metaKey">;

const MAX_TEXT = 32;

const NAMED = [
  "Space", "Backquote", "Backslash", "BracketLeft", "BracketRight", "Comma", "Period", "Slash",
  "Semicolon", "Quote", "Minus", "Equal", "Enter", "Tab", "Insert", "Delete", "Home", "End",
  "PageUp", "PageDown", "ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight",
];

function buildAllowed(): Map<string, string> {
  const codes: string[] = [...NAMED];
  for (let i = 0; i < 26; i++) codes.push(`Key${String.fromCharCode(65 + i)}`);
  for (let i = 0; i < 10; i++) codes.push(`Digit${i}`, `Numpad${i}`);
  for (let i = 1; i <= 24; i++) codes.push(`F${i}`);
  return new Map(codes.map((c) => [c.toLowerCase(), c]));
}

const ALLOWED = buildAllowed();

const MODIFIERS: Record<string, "ctrl" | "alt" | "shift" | "meta"> = {
  ctrl: "ctrl",
  control: "ctrl",
  alt: "alt",
  option: "alt",
  shift: "shift",
  meta: "meta",
  cmd: "meta",
  win: "meta",
};

export function parseCombo(text: string): KeyCombo | null {
  if (!text || text.length > MAX_TEXT) return null;
  const combo: KeyCombo = { ctrl: false, alt: false, shift: false, meta: false, code: "" };
  for (const raw of text.split("+")) {
    const part = raw.trim().toLowerCase();
    if (!part) return null;
    const mod = MODIFIERS[part];
    if (mod) {
      combo[mod] = true;
      continue;
    }
    const code = ALLOWED.get(part);
    if (!code || combo.code) return null;
    combo.code = code;
  }
  return combo.code ? combo : null;
}

export function formatCombo(c: KeyCombo): string {
  const parts: string[] = [];
  if (c.ctrl) parts.push("Ctrl");
  if (c.alt) parts.push("Alt");
  if (c.shift) parts.push("Shift");
  if (c.meta) parts.push("Meta");
  parts.push(c.code);
  return parts.join("+");
}

export function matchesPress(c: KeyCombo, e: EventKeys): boolean {
  return (
    e.code === c.code &&
    e.ctrlKey === c.ctrl &&
    e.altKey === c.alt &&
    e.shiftKey === c.shift &&
    e.metaKey === c.meta
  );
}

export function isReleaseOf(c: KeyCombo, e: Pick<KeyboardEvent, "code">): boolean {
  if (e.code === c.code) return true;
  if (c.ctrl && (e.code === "ControlLeft" || e.code === "ControlRight")) return true;
  if (c.alt && (e.code === "AltLeft" || e.code === "AltRight")) return true;
  if (c.shift && (e.code === "ShiftLeft" || e.code === "ShiftRight")) return true;
  if (c.meta && (e.code === "MetaLeft" || e.code === "MetaRight")) return true;
  return false;
}

export function comboFromEvent(e: EventKeys): KeyCombo | null {
  const code = ALLOWED.get(e.code.toLowerCase());
  if (!code) return null;
  return { ctrl: e.ctrlKey, alt: e.altKey, shift: e.shiftKey, meta: e.metaKey, code };
}

export function isTextTarget(t: EventTarget | null): boolean {
  if (!t || typeof (t as Element).closest !== "function") return false;
  const el = t as Element;
  return el.closest("input, textarea, select, [contenteditable]") !== null;
}

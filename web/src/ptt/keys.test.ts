import { describe, expect, test } from "vitest";
import {
  comboFromEvent,
  formatCombo,
  isReleaseOf,
  isTextTarget,
  matchesPress,
  parseCombo,
} from "./keys";

const ev = (code: string, m: Partial<Record<"ctrlKey" | "altKey" | "shiftKey" | "metaKey", boolean>> = {}) => ({
  code,
  ctrlKey: false,
  altKey: false,
  shiftKey: false,
  metaKey: false,
  ...m,
});

describe("keys", () => {
  test("parses and formats", () => {
    expect(parseCombo("ctrl+space")).toEqual({ ctrl: true, alt: false, shift: false, meta: false, code: "Space" });
    expect(formatCombo(parseCombo("shift+ctrl+keyt")!)).toBe("Ctrl+Shift+KeyT");
    expect(formatCombo(parseCombo("Cmd+Option+f12")!)).toBe("Alt+Meta+F12");
  });

  test("accepts modifier aliases and bare keys", () => {
    expect(parseCombo("Control+Win+Numpad5")).toMatchObject({ ctrl: true, meta: true, code: "Numpad5" });
    expect(parseCombo("F9")).toMatchObject({ code: "F9", ctrl: false });
    expect(parseCombo("alt+arrowup")?.code).toBe("ArrowUp");
  });

  test("rejects Escape, modifier-only, empty, unknown key", () => {
    for (const t of ["Escape", "Ctrl+Escape", "Ctrl", "", "Ctrl+Foo", "Ctrl+A+B", "F25", "x".repeat(33)]) {
      expect(parseCombo(t)).toBeNull();
    }
  });

  test("release on either key of the combo", () => {
    const c = parseCombo("Ctrl+Space")!;
    expect(isReleaseOf(c, { code: "ControlRight" })).toBe(true);
    expect(isReleaseOf(c, { code: "ControlLeft" })).toBe(true);
    expect(isReleaseOf(c, { code: "Space" })).toBe(true);
    expect(isReleaseOf(c, { code: "KeyA" })).toBe(false);
    expect(isReleaseOf(c, { code: "ShiftLeft" })).toBe(false);
  });

  test("press needs exact modifiers", () => {
    const c = parseCombo("Ctrl+Space")!;
    expect(matchesPress(c, ev("Space", { ctrlKey: true }))).toBe(true);
    expect(matchesPress(c, ev("Space", { ctrlKey: true, shiftKey: true }))).toBe(false);
    expect(matchesPress(c, ev("Space"))).toBe(false);
    expect(matchesPress(c, ev("KeyA", { ctrlKey: true }))).toBe(false);
  });

  test("comboFromEvent", () => {
    expect(comboFromEvent(ev("KeyT", { ctrlKey: true, altKey: true }))).toEqual({
      ctrl: true, alt: true, shift: false, meta: false, code: "KeyT",
    });
    expect(comboFromEvent(ev("ShiftLeft", { shiftKey: true }))).toBeNull();
    expect(comboFromEvent(ev("Escape"))).toBeNull();
  });

  test("isTextTarget", () => {
    expect(isTextTarget(null)).toBe(false);
    expect(isTextTarget(document.createElement("input"))).toBe(true);
    expect(isTextTarget(document.createElement("textarea"))).toBe(true);
    expect(isTextTarget(document.createElement("select"))).toBe(true);
    const d = document.createElement("div");
    expect(isTextTarget(d)).toBe(false);
    d.setAttribute("contenteditable", "true");
    expect(isTextTarget(d)).toBe(true);
    expect(isTextTarget(document.createElement("button"))).toBe(false);
    const inner = document.createElement("span");
    d.appendChild(inner);
    expect(isTextTarget(inner)).toBe(true);
  });
});

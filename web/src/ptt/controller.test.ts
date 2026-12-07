import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import { MIC_MUTE_DELAY_MS, PttController, type PttMethod, RPC_TIMEOUT_MS } from "./controller";

interface Pending {
  method: PttMethod;
  resolve: (v: string) => void;
  reject: (e: unknown) => void;
}

const flushMicrotasks = async () => {
  for (let k = 0; k < 5; k++) await Promise.resolve();
};

function setup() {
  const pending: Pending[] = [];
  const calls: PttMethod[] = [];
  const mic: boolean[] = [];
  const timeouts: number[] = [];
  const onError = vi.fn();
  const rpc = vi.fn((method: PttMethod, timeoutMs: number) => {
    calls.push(method);
    timeouts.push(timeoutMs);
    return new Promise<string>((resolve, reject) => pending.push({ method, resolve, reject }));
  });
  const setMicMuted = vi.fn(async (m: boolean) => {
    mic.push(m);
  });
  const ctl = new PttController({ rpc, setMicMuted, onError });
  const settle = async (i: number, v = "ok") => {
    await flushMicrotasks();
    pending[i].resolve(v);
    for (let k = 0; k < 5; k++) await Promise.resolve();
  };
  return { ctl, pending, calls, mic, timeouts, onError, settle, rpc };
}

const flush = async () => {
  for (let k = 0; k < 5; k++) await Promise.resolve();
};

beforeEach(() => vi.useFakeTimers());
afterEach(() => vi.useRealTimers());

describe("PttController", () => {
  test("constants", () => {
    expect(MIC_MUTE_DELAY_MS).toBe(300);
    expect(RPC_TIMEOUT_MS).toEqual({ start_turn: 5000, end_turn: 8000, cancel_turn: 5000 });
  });

  test("test_end_never_overtakes_start", async () => {
    const t = setup();
    t.ctl.press();
    t.ctl.release();
    await flush();
    expect(t.calls).toEqual(["start_turn"]);
    await t.settle(0);
    expect(t.calls).toEqual(["start_turn", "end_turn"]);
    expect(t.timeouts).toEqual([5000, 8000]);
  });

  test("test_press_during_end_waits", async () => {
    const t = setup();
    t.ctl.press();
    await t.settle(0);
    t.ctl.release();
    await flush();
    expect(t.calls).toEqual(["start_turn", "end_turn"]);
    t.ctl.press();
    await flush();
    expect(t.calls).toEqual(["start_turn", "end_turn"]);
    expect(t.ctl.state).toBe("holding");
    await t.settle(1, "text");
    expect(t.calls).toEqual(["start_turn", "end_turn", "start_turn"]);
    // end_turn settling must not flip a newer holding state to idle
    expect(t.ctl.state).toBe("holding");
  });

  test("mic unmuted on press immediately, muted 300 ms after release", async () => {
    const t = setup();
    t.ctl.press();
    expect(t.mic).toEqual([false]);
    t.ctl.release();
    expect(t.ctl.state).toBe("finishing");
    await vi.advanceTimersByTimeAsync(299);
    expect(t.mic).toEqual([false]);
    await vi.advanceTimersByTimeAsync(1);
    expect(t.mic).toEqual([false, true]);
  });

  test("not muted if re-pressed within the delay", async () => {
    const t = setup();
    t.ctl.press();
    t.ctl.release();
    await vi.advanceTimersByTimeAsync(100);
    t.ctl.press();
    await vi.advanceTimersByTimeAsync(1000);
    expect(t.mic).toEqual([false, false]);
  });

  test("state returns to idle when end_turn settles", async () => {
    const t = setup();
    t.ctl.press();
    t.ctl.release();
    await t.settle(0);
    expect(t.ctl.state).toBe("finishing");
    await t.settle(1, "");
    expect(t.ctl.state).toBe("idle");
  });

  test("cancel mutes at once and sends cancel_turn, never end_turn", async () => {
    const t = setup();
    t.ctl.press();
    t.ctl.cancel();
    expect(t.ctl.state).toBe("idle");
    await flush();
    expect(t.mic).toEqual([false, true]);
    await t.settle(0);
    expect(t.calls).toEqual(["start_turn", "cancel_turn"]);
    t.ctl.release();
    await flush();
    expect(t.calls).toEqual(["start_turn", "cancel_turn"]);
  });

  test("repeat press and stray release/cancel are ignored", async () => {
    const t = setup();
    const seen: string[] = [];
    t.ctl.subscribe((s) => seen.push(s));
    t.ctl.release();
    t.ctl.cancel();
    expect(seen).toEqual([]);
    t.ctl.press();
    t.ctl.press();
    t.ctl.press();
    await flush();
    expect(t.calls).toEqual(["start_turn"]);
    expect(t.mic).toEqual([false]);
    expect(seen).toEqual(["holding"]);
  });

  test("unsubscribe stops notifications", () => {
    const t = setup();
    const fn = vi.fn();
    const off = t.ctl.subscribe(fn);
    off();
    t.ctl.press();
    expect(fn).not.toHaveBeenCalled();
  });

  test("test_rpc_failure_reports_and_recovers", async () => {
    const t = setup();
    t.ctl.press();
    await flush();
    t.pending[0].reject(new Error("boom"));
    await flush();
    expect(t.onError).toHaveBeenCalledTimes(1);
    t.ctl.release();
    await flush();
    expect(t.calls).toEqual(["start_turn", "end_turn"]);
    await t.settle(1, "");
    expect(t.ctl.state).toBe("idle");
    t.ctl.press();
    t.ctl.release();
    await flush();
    expect(t.calls).toEqual(["start_turn", "end_turn", "start_turn"]);
    await t.settle(2);
    expect(t.calls).toEqual(["start_turn", "end_turn", "start_turn", "end_turn"]);
    expect(t.onError).toHaveBeenCalledTimes(1);
  });

  test("a rejected setMicMuted calls onError once", async () => {
    const onError = vi.fn();
    const ctl = new PttController({
      rpc: () => Promise.resolve("ok"),
      setMicMuted: () => Promise.reject(new Error("mic")),
      onError,
    });
    ctl.press();
    await flush();
    expect(onError).toHaveBeenCalledTimes(1);
  });

  test("dispose clears the timer and mutes; twice is safe", async () => {
    const t = setup();
    t.ctl.press();
    t.ctl.release();
    t.ctl.dispose();
    await flush();
    expect(t.mic).toEqual([false, true]);
    await vi.advanceTimersByTimeAsync(1000);
    expect(t.mic).toEqual([false, true]);
    t.ctl.dispose();
    await vi.advanceTimersByTimeAsync(1000);
    expect(t.mic).toEqual([false, true]);
  });

  test("dispose while holding cancels the turn and ends muted", async () => {
    const t = setup();
    t.ctl.press();
    await flush();
    t.ctl.dispose();
    await t.settle(0);
    await t.settle(1);
    expect(t.calls).toEqual(["start_turn", "cancel_turn"]);
    expect(t.timeouts).toEqual([5000, 5000]);
    expect(t.mic).toEqual([false, true]);
  });

  test("a throwing onError does not wedge the queue", async () => {
    const t = setup();
    t.onError.mockImplementationOnce(() => {
      throw new Error("handler");
    });
    t.ctl.press();
    await flush();
    t.pending[0].reject(new Error("boom"));
    await flush();
    t.ctl.release();
    await t.settle(1, "");
    t.ctl.press();
    t.ctl.release();
    await t.settle(2);
    await t.settle(3, "");
    expect(t.calls).toEqual(["start_turn", "end_turn", "start_turn", "end_turn"]);
  });

  test("a throwing listener does not wedge the queue", async () => {
    const t = setup();
    t.ctl.subscribe(() => {
      throw new Error("listener");
    });
    t.ctl.press();
    t.ctl.release();
    await t.settle(0);
    expect(t.calls).toEqual(["start_turn", "end_turn"]);
  });

  test("mic calls apply in call order even when the first is slow", async () => {
    const applied: boolean[] = [];
    const gates: Array<() => void> = [];
    const ctl = new PttController({
      rpc: () => Promise.resolve("ok"),
      setMicMuted: (m) =>
        new Promise<void>((resolve) => {
          gates.push(() => {
            applied.push(m);
            resolve();
          });
        }),
      onError: () => {},
    });
    ctl.press(); // unmute starts at once
    ctl.cancel(); // mute queued behind it
    ctl.press(); // unmute queued behind that
    expect(gates).toHaveLength(1);
    gates[0]();
    await flush();
    gates[1]();
    await flush();
    gates[2]();
    await flush();
    expect(applied).toEqual([false, true, false]);
  });

  test("slow first end_turn: press, release, press, release", async () => {
    const t = setup();
    t.ctl.press();
    t.ctl.release();
    t.ctl.press();
    t.ctl.release();
    await t.settle(0);
    expect(t.calls).toEqual(["start_turn", "end_turn"]);
    await t.settle(1, "");
    expect(t.ctl.state).toBe("finishing");
    expect(t.calls).toEqual(["start_turn", "end_turn", "start_turn"]);
    await t.settle(2);
    expect(t.calls).toEqual(["start_turn", "end_turn", "start_turn", "end_turn"]);
    expect(t.ctl.state).toBe("finishing");
    await t.settle(3, "");
    expect(t.ctl.state).toBe("idle");
    await vi.advanceTimersByTimeAsync(300);
    expect(t.mic).toEqual([false, false, true]);
  });

  test("press, cancel, press keeps RPC order", async () => {
    const t = setup();
    t.ctl.press();
    t.ctl.cancel();
    t.ctl.press();
    await t.settle(0);
    await t.settle(1);
    await t.settle(2);
    expect(t.calls).toEqual(["start_turn", "cancel_turn", "start_turn"]);
    expect(t.mic).toEqual([false, true, false]);
    expect(t.ctl.state).toBe("holding");
  });

  test("custom timer deps are used", () => {
    const setTimer = vi.fn(() => 42);
    const clearTimer = vi.fn();
    const ctl = new PttController({
      rpc: () => Promise.resolve("ok"),
      setMicMuted: async () => {},
      onError: () => {},
      setTimer,
      clearTimer,
    });
    ctl.press();
    ctl.release();
    expect(setTimer).toHaveBeenCalledWith(expect.any(Function), 300);
    ctl.press();
    expect(clearTimer).toHaveBeenCalledWith(42);
  });
});

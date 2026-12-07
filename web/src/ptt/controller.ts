export const MIC_MUTE_DELAY_MS = 300;

export type PttMethod = "start_turn" | "end_turn" | "cancel_turn";

export const RPC_TIMEOUT_MS: Record<PttMethod, number> = {
  start_turn: 5000,
  end_turn: 8000,
  cancel_turn: 5000,
};

export interface PttDeps {
  rpc(method: PttMethod, timeoutMs: number): Promise<string>;
  setMicMuted(muted: boolean): Promise<void>;
  onError(err: unknown): void;
  setTimer?(fn: () => void, ms: number): unknown;
  clearTimer?(h: unknown): void;
}

export type PttState = "idle" | "holding" | "finishing";

/**
 * Decides the order of push-to-talk RPCs. The agent handles RPCs concurrently,
 * so every RPC goes through one promise chain: each starts only after the
 * previous one has settled.
 */
export class PttController {
  private _state: PttState = "idle";
  private readonly listeners = new Set<(s: PttState) => void>();
  private queue: Promise<void> = Promise.resolve();
  private micTail: Promise<void> = Promise.resolve();
  private micPending = 0;
  private timer: unknown = undefined;
  private hasTimer = false;
  private releaseSeq = 0;
  private disposed = false;

  private readonly deps: PttDeps;

  constructor(deps: PttDeps) {
    this.deps = deps;
  }

  get state(): PttState {
    return this._state;
  }

  subscribe(fn: (s: PttState) => void): () => void {
    this.listeners.add(fn);
    return () => {
      this.listeners.delete(fn);
    };
  }

  press(): void {
    if (this.disposed || this._state === "holding") return;
    this.clearMuteTimer();
    this.setState("holding");
    this.mic(false);
    this.enqueue("start_turn");
  }

  release(): void {
    if (this.disposed || this._state !== "holding") return;
    const seq = ++this.releaseSeq;
    this.setState("finishing");
    this.enqueue("end_turn", () => {
      if (this._state === "finishing" && this.releaseSeq === seq) this.setState("idle");
    });
    this.hasTimer = true;
    this.timer = this.setTimer(() => {
      this.hasTimer = false;
      this.timer = undefined;
      this.mic(true);
    }, MIC_MUTE_DELAY_MS);
  }

  cancel(): void {
    if (this.disposed || this._state !== "holding") return;
    this.setState("idle");
    this.mic(true);
    this.enqueue("cancel_turn");
  }

  dispose(): void {
    if (this.disposed) return;
    if (this._state === "holding") this.enqueue("cancel_turn");
    this.disposed = true;
    this.clearMuteTimer();
    this.mic(true);
    this.listeners.clear();
  }

  private setState(s: PttState): void {
    this._state = s;
    for (const fn of [...this.listeners]) {
      try {
        fn(s);
      } catch (err) {
        this.reportError(err);
      }
    }
  }

  private setTimer(fn: () => void, ms: number): unknown {
    return this.deps.setTimer ? this.deps.setTimer(fn, ms) : setTimeout(fn, ms);
  }

  private clearMuteTimer(): void {
    if (!this.hasTimer) return;
    if (this.deps.clearTimer) this.deps.clearTimer(this.timer);
    else clearTimeout(this.timer as ReturnType<typeof setTimeout>);
    this.hasTimer = false;
    this.timer = undefined;
  }

  private reportError(err: unknown): void {
    try {
      this.deps.onError(err);
    } catch {
      // a throwing error handler must never break the controller
    }
  }

  // Mic calls apply in call order; an idle chain starts the call synchronously.
  private mic(muted: boolean): void {
    const run = (): Promise<void> => {
      try {
        return Promise.resolve(this.deps.setMicMuted(muted));
      } catch (err) {
        return Promise.reject(err);
      }
    };
    const p = this.micPending === 0 ? run() : this.micTail.then(run);
    this.micPending++;
    this.micTail = p
      .catch((err: unknown) => this.reportError(err))
      .finally(() => {
        this.micPending--;
      });
  }

  private enqueue(method: PttMethod, after?: () => void): void {
    this.queue = this.queue.then(async () => {
      try {
        await this.deps.rpc(method, RPC_TIMEOUT_MS[method]);
      } catch (err) {
        this.reportError(err);
      }
      try {
        after?.();
      } catch (err) {
        this.reportError(err);
      }
    });
  }
}

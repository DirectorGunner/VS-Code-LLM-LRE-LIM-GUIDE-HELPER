/** Conversation lifecycle primitives kept separate from the coordinating controller. */

export type TurnStopState = "idle" | "requested" | "stopping";

export interface TurnStopView {
  state: TurnStopState;
  enabled: boolean;
}

/** Latch one Stop across pending start and active identity without duplicate interrupts. */
export class TurnStopLatch {
  private stateValue: TurnStopState = "idle";
  private interruptClaimed = false;

  /** Return the current state and whether a pending start or active turn can still be canceled. */
  view(cancellable: boolean): TurnStopView { return { state: this.stateValue, enabled: cancellable && this.stateValue === "idle" }; }

  /** Record one user request and claim an immediate interrupt only when run identity already exists. */
  request(identityAvailable: boolean): boolean {
    if (this.stateValue !== "idle") return false;
    this.stateValue = "requested";
    return identityAvailable ? this.claimInterrupt() : false;
  }

  /** Claim the deferred interrupt exactly once when pending-start identity becomes available. */
  identityAvailable(): boolean { return this.stateValue === "requested" ? this.claimInterrupt() : false; }

  /** Return to idle only after a durable idle/terminal boundary or explicit lifecycle reset. */
  settle(): void {
    this.stateValue = "idle";
    this.interruptClaimed = false;
  }

  /** Mark the stop as recovery-dependent without allowing a second interrupt. */
  controlLost(): void {
    if (this.stateValue !== "idle") this.stateValue = "stopping";
  }

  /** Atomically claim the sole interrupt and enter stopping. */
  private claimInterrupt(): boolean {
    if (this.interruptClaimed) return false;
    this.interruptClaimed = true;
    this.stateValue = "stopping";
    return true;
  }
}

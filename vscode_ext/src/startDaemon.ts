/**
 * Start Daemon action: a button that does exactly what the manual flow does:
 * run `python kaizen.py daemon run` in a VISIBLE terminal the user owns and can Ctrl+C. There
 * is NO machine-level persistence (no scheduled task, no service) and no detached or
 * hidden process: the terminal IS the daemon process (shellPath = python), so closing it stops the
 * daemon and a second click reuses the live terminal. The daemon's own single-instance guard makes
 * an accidental duplicate refuse loudly on-screen. Port interfaces keep the helper vscode-free and testable.
 */

import { workspaceHash } from "./protocol";
import { projectDataRoot, projectWorkingDirectory } from "./projectPaths";

/** Stable terminal-name key used to find and reveal the live daemon terminal. */
export const DAEMON_TERMINAL_NAME = "Kaizen Daemon";

/** Cover the bounded sequential provider cold path plus boot overhead without an unbounded wait. */
export const DAEMON_READINESS_ATTEMPTS = 120;
export const DAEMON_READINESS_INTERVAL_MS = 2_000;
export const DAEMON_TERMINAL_MESSAGE = "Starting Kaizen daemon. Control becomes available without waiting for provider discovery; provider capabilities appear progressively. This visible terminal owns the daemon process; press Ctrl+C here to stop it.\r\n";

/** Scope terminal reuse to the daemon runtime identity for one resolved Kaizen root. */
export function daemonTerminalName(repoRoot: string): string { return `${DAEMON_TERMINAL_NAME} [${workspaceHash(projectDataRoot(repoRoot))}]`; }

/** Local subset of vscode.TerminalOptions used without importing vscode. */
export interface TerminalOptionsShape {
  name: string;
  cwd: string;
  shellPath: string;
  shellArgs: string[];
  message: string;
  env?: Record<string, string>;
}

/** The terminal runs the daemon directly, with no shell and no quoting hazards across pwsh/cmd/bash. */
export function daemonTerminalOptions(
  python: string,
  repoRoot: string,
  kaizenPy: string,
  workspaceRoot: string,
  environment: Record<string, string> = {},
): TerminalOptionsShape {
  return {
    name: daemonTerminalName(repoRoot),
    cwd: projectWorkingDirectory(repoRoot),
    shellPath: python,
    shellArgs: [kaizenPy, "daemon", "run", "--workspace-root", workspaceRoot],
    message: DAEMON_TERMINAL_MESSAGE,
    env: environment,
  };
}

export interface TerminalPort {
  readonly name: string;
  readonly exitStatus: unknown; // undefined while the process is alive
  show(preserveFocus?: boolean): void;
}

/** Terminal surface with disposal, used by Stop escalation to kill the visible fleet-daemon process. */
export interface DisposableTerminalPort extends TerminalPort {
  dispose(): void;
}

/** Minimal vscode.window surface retained as a testable port. */
export interface WindowPort<T extends TerminalPort> {
  readonly terminals: readonly T[];
  createTerminal(options: TerminalOptionsShape): T;
}

/** VS Code reports an undefined exitStatus only while the terminal process is alive. */
function isAlive(terminal: TerminalPort): boolean {
  return terminal.exitStatus === undefined;
}

/** Reveal the live daemon terminal if one exists; otherwise create (and reveal) a fresh one. */
export function startDaemonTerminal<T extends TerminalPort>(
  window: WindowPort<T>,
  python: string,
  repoRoot: string,
  kaizenPy: string,
  workspaceRoot: string,
  environment: Record<string, string> = {},
): { terminal: T; created: boolean } {
  const existing = window.terminals.find(
    (terminal) => terminal.name === daemonTerminalName(repoRoot) && isAlive(terminal),
  );
  if (existing) {
    existing.show(true);
    return { terminal: existing, created: false };
  }
  const terminal = window.createTerminal(daemonTerminalOptions(python, repoRoot, kaizenPy, workspaceRoot, environment));
  terminal.show(true);
  return { terminal, created: true };
}

/**
 * Stop escalation: dispose every live visible daemon terminal for one Kaizen root (the terminal IS the
 * fleet-daemon python process, so disposing it stops the daemon). Returns true when at least one live
 * terminal was found and disposed; false when none was present (the caller then reports "nothing found").
 */
export function disposeDaemonTerminal<T extends DisposableTerminalPort>(
  window: WindowPort<T>,
  repoRoot: string,
): boolean {
  const targets = window.terminals.filter(
    (terminal) => terminal.name === daemonTerminalName(repoRoot) && isAlive(terminal),
  );
  for (const terminal of targets) terminal.dispose();
  return targets.length > 0;
}

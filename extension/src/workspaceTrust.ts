/**
 * The single executable-authority boundary for the extension (UIX-092).
 *
 * UIX-092 states four obligations that are one design: workspace content MUST NOT select or start an
 * executable; the interpreter setting MUST be machine-scoped and an empty setting MUST resolve only the
 * canonical managed environment; every executable action MUST pass one central trust gate and an
 * untrusted workspace MUST run no executable feature; and revoking trust MUST block new executable
 * actions while MUST NOT terminating an existing process on process id alone.
 *
 * Two facts shape the implementation.
 *
 * First, seven of the extension's nine process launchers cannot start anything without an interpreter
 * path, and all of them obtain it here. Making this the ONE supplier of that path gates them at a single
 * seam rather than at seven call sites that a later change could forget. The remaining two launchers —
 * `git ls-files` for the mention index and the local-runtime / model-download terminals — hold their own
 * executable path and therefore call `assert()` explicitly.
 *
 * Second, trust is read LIVE on every call and never cached. VS Code raises `onDidGrantWorkspaceTrust`
 * for a grant but has no revocation event, so a cached flag would keep authorizing launches after trust
 * was withdrawn. Re-reading `workspace.isTrusted` per call makes "revoking trust blocks new executable
 * actions" true by construction.
 *
 * Nothing here can terminate anything. The gate refuses future actions; it holds no process handle, no
 * pid, and no kill port, which is what UIX-092's last clause requires of a revocation path.
 *
 * vscode-free by construction: every host fact arrives through a port, so the whole rule is testable
 * under node:test.
 */

import { resolvePython } from "./kaizenCli";

/** Denial code for an executable action refused because the workspace is not trusted. */
export const DENIED_WORKSPACE_UNTRUSTED = "DENIED_WORKSPACE_UNTRUSTED" as const;

/** An executable action the central gate refused. Carries the action so the log names what was blocked. */
export class ExecutableDenied extends Error {
  readonly code = DENIED_WORKSPACE_UNTRUSTED;

  constructor(readonly action: string) {
    super(
      `Agent Kaizen did not run "${action}" because this workspace is not trusted. `
      + "Executable features stay off until you trust the workspace (Workspaces: Manage Workspace Trust).",
    );
    this.name = "ExecutableDenied";
  }
}

/** The scopes `vscode.WorkspaceConfiguration.inspect` reports for one setting. */
export interface SettingInspection<T> {
  defaultValue?: T;
  globalValue?: T;
  workspaceValue?: T;
  workspaceFolderValue?: T;
}

/**
 * Return only the value a MACHINE may contribute — the user (global) value, else the packaged default.
 *
 * `workspaceValue` and `workspaceFolderValue` are read from files inside the opened tree, so honouring
 * them would let workspace content select the executable. `"scope": "machine"` in package.json already
 * tells VS Code not to apply them; this is the enforcing half, and it is the half a test can prove.
 */
export function machineScopedSetting<T>(inspection: SettingInspection<T> | undefined): T | undefined {
  if (!inspection) return undefined;
  return inspection.globalValue !== undefined ? inspection.globalValue : inspection.defaultValue;
}

/** Host facts the gate needs; the activation adapter binds them to vscode. */
export interface ExecutableAuthorityPorts {
  /** Read `vscode.workspace.isTrusted` NOW — never a value captured at activation. */
  isTrusted(): boolean;
  /** `getConfiguration("kaizen").inspect<string>("pythonPath")`, unmerged so scope stays visible. */
  interpreterSetting(): SettingInspection<string> | undefined;
  /** The resolved Kaizen root, or null when no valid master project is selected. */
  kaizenRoot(): string | null;
}

/** The one central trust gate every executable action passes through. */
export class ExecutableAuthority {
  constructor(private readonly ports: ExecutableAuthorityPorts) {}

  /** Live trust state; callers that must degrade quietly read this instead of catching a denial. */
  get trusted(): boolean {
    return this.ports.isTrusted() === true;
  }

  /**
   * The gate. Throws `ExecutableDenied` when the workspace is untrusted; returns nothing otherwise.
   * `action` is a short human label used in the denial and in logs — never a command line.
   */
  assert(action: string): void {
    if (!this.trusted) throw new ExecutableDenied(action);
  }

  /**
   * The gated, machine-scoped, ambient-free interpreter path.
   *
   * Order is load-bearing: trust first, so an untrusted workspace never even learns an executable path;
   * then the machine-scoped setting; then the canonical managed environment. Throws `ExecutableDenied`
   * when untrusted and `InterpreterUnavailableError` when no managed environment exists.
   *
   * Returns "" when no Kaizen root is resolved, which is the pre-existing contract of the activation
   * `python()` closure this replaces: every consumer already refuses before that value can be spawned.
   */
  interpreter(action: string): string {
    this.assert(action);
    const root = this.ports.kaizenRoot();
    if (!root) return "";
    return resolvePython(root, machineScopedSetting(this.ports.interpreterSetting()) ?? "");
  }
}

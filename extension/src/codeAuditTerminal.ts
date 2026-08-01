/** Direct-process visible terminal contract for a user-stoppable Q11 audit. */

import * as path from "node:path";

import { UI_TEXT } from "./uiText";

export interface CodeAuditTerminalOptions {
  name: string;
  cwd: string;
  shellPath: string;
  shellArgs: string[];
  message: string;
}

export function codeAuditTerminalOptions(
  python: string,
  repoRoot: string,
  workspaceRoot: string,
): CodeAuditTerminalOptions {
  return {
    name: UI_TEXT.codeAudit.terminalName,
    cwd: repoRoot,
    shellPath: python,
    shellArgs: [
      path.join(repoRoot, "kaizen.py"),
      "Q11",
      "--action",
      "audit",
      "--workspace-root",
      workspaceRoot,
      "--json",
    ],
    message: UI_TEXT.codeAudit.terminalMessage,
  };
}

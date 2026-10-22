/** Code audit status for the Bell and the Code Audit tab. No kaizen.py command answers it, so it is unavailable. */

import type { CodeAuditFindingType, CodeAuditStatusView } from "./webviewProtocol";

export type CodeAuditStatusReader = (workspaceRoot: string) => Promise<CodeAuditStatusView>;

export const CODE_AUDIT_FINDING_TYPES: readonly CodeAuditFindingType[] = [
  "code-line-count",
  "comment-docstring-line-count",
  "line-character-count",
  "whole-file-token-count",
  "file-name-length",
  "directory-name-length",
  "repository-path-length",
  "repository-path-depth",
  "positional-name",
  "module-independence",
  "filename-purpose",
  "directory-purpose",
  "reviewer-unconfigured",
  "reviewer-unavailable",
];

/** The status reader. It reports the unavailable state and starts no process. */
export const readCodeAuditStatus: CodeAuditStatusReader = async () => unavailableCodeAuditStatus();

export function unavailableCodeAuditStatus(checkedAt = new Date().toISOString()): CodeAuditStatusView {
  return { available: false, rows: [], checkedAt };
}

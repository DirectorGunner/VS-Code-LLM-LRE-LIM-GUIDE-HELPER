/** Singleton Code Audit editor. No kaizen.py command answers the audit, so the editor shows its unavailable state. */

import * as path from "node:path";
import * as vscode from "vscode";

import { codeAuditHtml } from "./codeAuditHtml";
import { CODE_AUDIT_FINDING_TYPES, unavailableCodeAuditStatus } from "./codeAuditStatus";
import { UI_TEXT } from "./uiText";
import type {
  CodeAuditFindingType,
  CodeAuditFindingsPageView,
  CodeAuditStatusView,
} from "./webviewProtocol";

interface PanelSnapshot {
  status: CodeAuditStatusView;
  page: CodeAuditFindingsPageView;
}

const PAGE_SIZE = 100;
const POLL_MS = 1_500;

export class CodeAuditPanel implements vscode.Disposable {
  static readonly viewType = "kaizen.codeAudit";

  private panel: vscode.WebviewPanel | undefined;
  private ready = false;
  private findingType: CodeAuditFindingType | undefined;
  private severity: "MUST" | "SHOULD" | undefined;
  private offset = 0;
  private requestRevision = 0;
  private pollTimer: NodeJS.Timeout | undefined;
  private lastSnapshot: PanelSnapshot | undefined;
  private readonly disposables: vscode.Disposable[] = [];

  constructor(
    private readonly extensionUri: vscode.Uri,
    private readonly workspaceRoot: string,
    /** Hand the status this panel renders to the shared projection, so every open chat shows the same state. */
    private readonly statusChanged: (status: CodeAuditStatusView) => void,
  ) {}

  open(findingType?: CodeAuditFindingType): void {
    if (findingType && CODE_AUDIT_FINDING_TYPES.includes(findingType)) {
      this.findingType = findingType;
      this.offset = 0;
    }
    if (this.panel) {
      this.panel.reveal(vscode.ViewColumn.Active, true);
      if (this.ready) void this.refresh();
      return;
    }
    const panel = vscode.window.createWebviewPanel(
      CodeAuditPanel.viewType,
      UI_TEXT.codeAudit.title,
      vscode.ViewColumn.Active,
      {
        enableScripts: true,
        retainContextWhenHidden: true,
        localResourceRoots: [
          vscode.Uri.joinPath(this.extensionUri, "out", "webview"),
          vscode.Uri.joinPath(this.extensionUri, "media", "webview"),
        ],
      },
    );
    this.panel = panel;
    panel.webview.html = codeAuditHtml(panel.webview, this.extensionUri);
    panel.onDidDispose(() => this.panelDisposed(), null, this.disposables);
    panel.webview.onDidReceiveMessage((message: unknown) => {
      void this.handleMessage(message);
    }, null, this.disposables);
  }

  private async handleMessage(message: unknown): Promise<void> {
    if (!record(message) || typeof message.type !== "string") return;
    switch (message.type) {
      case "ready":
        this.ready = true;
        await this.refresh();
        return;
      case "refresh":
        await this.refresh();
        return;
      case "filters":
        this.applyFilters(message);
        await this.refresh();
        return;
      case "page":
        this.changePage(message.direction);
        await this.refresh();
        return;
      case "runAudit":
        this.runAudit();
        return;
      case "openSource":
        await this.openSource(message.path, message.line);
        return;
    }
  }

  private applyFilters(message: Record<string, unknown>): void {
    this.findingType = isFindingType(message.findingType) ? message.findingType : undefined;
    this.severity = message.severity === "MUST" || message.severity === "SHOULD"
      ? message.severity
      : undefined;
    this.offset = 0;
  }

  private changePage(direction: unknown): void {
    if (direction === "previous") this.offset = Math.max(0, this.offset - PAGE_SIZE);
    if (direction === "next" && this.lastSnapshot) {
      const page = this.lastSnapshot.page;
      if (page.offset + page.limit < page.total) this.offset += PAGE_SIZE;
    }
  }

  private async refresh(): Promise<void> {
    const revision = ++this.requestRevision;
    try {
      const snapshot = this.readSnapshot();
      if (!this.panel || !this.ready || revision !== this.requestRevision) return;
      this.lastSnapshot = snapshot;
      await this.panel.webview.postMessage({
        type: "snapshot",
        ...snapshot,
        filters: {
          ...(this.findingType ? { findingType: this.findingType } : {}),
          ...(this.severity ? { severity: this.severity } : {}),
        },
        findingTypes: CODE_AUDIT_FINDING_TYPES.map((value) => ({
          value,
          label: UI_TEXT.codeAudit.findingTypes[value],
        })),
        stateMessage: statusMessage(snapshot.status),
        emptyMessage: snapshot.status.lastComplete
          ? UI_TEXT.codeAudit.noMatchingFindings
          : UI_TEXT.codeAudit.noSnapshot,
      });
      this.statusChanged(snapshot.status);
      if (snapshot.status.activeRun) this.schedulePoll();
      else this.stopPoll();
    } catch (caught) {
      if (!this.panel || !this.ready || revision !== this.requestRevision) return;
      await this.panel.webview.postMessage({
        type: "error",
        message: caught instanceof Error ? caught.message : String(caught),
      });
      if (!this.lastSnapshot) {
        const status = unavailableCodeAuditStatus();
        await this.panel.webview.postMessage({
          type: "snapshot",
          status,
          page: { findings: [], limit: PAGE_SIZE, offset: 0, total: 0 },
          filters: {},
          findingTypes: CODE_AUDIT_FINDING_TYPES.map((value) => ({
            value,
            label: UI_TEXT.codeAudit.findingTypes[value],
          })),
          stateMessage: UI_TEXT.codeAudit.statusUnavailable,
          emptyMessage: UI_TEXT.codeAudit.noSnapshot,
        });
      }
      this.stopPoll();
    }
  }

  /** The unavailable status with an empty findings page at the current offset. */
  private readSnapshot(): PanelSnapshot {
    return {
      status: unavailableCodeAuditStatus(),
      page: { findings: [], limit: PAGE_SIZE, offset: this.offset, total: 0 },
    };
  }

  private runAudit(): void {
    void vscode.window.showInformationMessage(UI_TEXT.codeAudit.runUnavailable);
  }

  private async openSource(rawPath: unknown, rawLine: unknown): Promise<void> {
    if (typeof rawPath !== "string" || !rawPath || path.isAbsolute(rawPath)) return;
    const resolved = path.resolve(this.workspaceRoot, rawPath);
    const relative = path.relative(this.workspaceRoot, resolved);
    if (!relative || relative.startsWith("..") || path.isAbsolute(relative)) return;
    const line = rawLine === undefined ? 1 : rawLine;
    if (typeof line !== "number" || !Number.isSafeInteger(line) || line < 1) return;
    try {
      const document = await vscode.workspace.openTextDocument(vscode.Uri.file(resolved));
      if (line > document.lineCount) {
        throw new Error(UI_TEXT.codeAudit.lineNoLongerExists(line, rawPath));
      }
      const position = new vscode.Position(line - 1, 0);
      await vscode.window.showTextDocument(document, {
        preview: false,
        selection: new vscode.Range(position, position),
      });
    } catch (caught) {
      void vscode.window.showWarningMessage(caught instanceof Error ? caught.message : String(caught));
    }
  }

  private schedulePoll(): void {
    this.stopPoll();
    this.pollTimer = setTimeout(() => {
      this.pollTimer = undefined;
      if (this.panel) void this.refresh();
    }, POLL_MS);
  }

  private stopPoll(): void {
    if (this.pollTimer) clearTimeout(this.pollTimer);
    this.pollTimer = undefined;
  }

  private panelDisposed(): void {
    this.panel = undefined;
    this.ready = false;
    this.requestRevision += 1;
    this.stopPoll();
  }

  dispose(): void {
    this.stopPoll();
    this.panel?.dispose();
    this.panel = undefined;
    while (this.disposables.length) this.disposables.pop()?.dispose();
  }
}

function statusMessage(status: CodeAuditStatusView): string {
  if (!status.available) return UI_TEXT.codeAudit.statusUnavailable;
  if (status.activeRun) {
    return UI_TEXT.codeAudit.running(
      status.activeRun.filesChecked,
      status.activeRun.filesTotal,
      status.activeRun.stale,
    );
  }
  if (!status.lastComplete) return UI_TEXT.codeAudit.noSnapshot;
  const count = status.lastComplete.findingCount
    ?? status.rows.reduce((total, row) => total + row.count, 0);
  return UI_TEXT.codeAudit.lastComplete(status.lastComplete.completedAt, count);
}

function isFindingType(value: unknown): value is CodeAuditFindingType {
  return typeof value === "string"
    && CODE_AUDIT_FINDING_TYPES.includes(value as CodeAuditFindingType);
}

function record(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === "object" && !Array.isArray(value);
}

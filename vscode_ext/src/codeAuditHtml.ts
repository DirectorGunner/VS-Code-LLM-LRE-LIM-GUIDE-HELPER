/** CSP-safe HTML shell for the singleton Code Audit editor. */

import * as crypto from "node:crypto";
import * as vscode from "vscode";

import { UI_TEXT } from "./uiText";

export function codeAuditHtml(webview: vscode.Webview, extensionUri: vscode.Uri): string {
  const nonce = crypto.randomBytes(16).toString("hex");
  const scriptUri = webview.asWebviewUri(
    vscode.Uri.joinPath(extensionUri, "out", "webview", "codeAuditPanel.js"),
  );
  const styleUri = webview.asWebviewUri(
    vscode.Uri.joinPath(extensionUri, "media", "webview", "code-audit.css"),
  );
  const csp = [
    "default-src 'none'",
    `style-src ${webview.cspSource}`,
    `script-src 'nonce-${nonce}' ${webview.cspSource}`,
  ].join("; ");
  return `<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<meta http-equiv="Content-Security-Policy" content="${csp}" />
<link rel="stylesheet" href="${styleUri}" />
<title>${UI_TEXT.codeAudit.title}</title>
</head>
<body>
<header>
  <div>
    <h1>${UI_TEXT.codeAudit.title}</h1>
    <p id="auditState" role="status" aria-live="polite"></p>
  </div>
  <div class="actions">
    <button id="refreshAudit" type="button">${UI_TEXT.codeAudit.refreshAction}</button>
    <button id="runAudit" type="button">${UI_TEXT.codeAudit.runAction}</button>
  </div>
</header>
<section class="filters" aria-label="${UI_TEXT.codeAudit.filtersLabel}">
  <label>${UI_TEXT.codeAudit.typeLabel}<select id="findingType"></select></label>
  <label>${UI_TEXT.codeAudit.severityLabel}<select id="severity"></select></label>
  <label class="search">${UI_TEXT.codeAudit.searchLabel}<input id="search" type="search" /></label>
</section>
<p id="auditError" class="error" role="alert" hidden></p>
<main>
  <div id="findings" class="findings" role="list"></div>
  <p id="emptyFindings" class="empty"></p>
</main>
<footer>
  <button id="previousPage" type="button">${UI_TEXT.codeAudit.previousAction}</button>
  <span id="pageStatus" role="status"></span>
  <button id="nextPage" type="button">${UI_TEXT.codeAudit.nextAction}</button>
</footer>
<script type="module" nonce="${nonce}" src="${scriptUri}"></script>
</body>
</html>`;
}

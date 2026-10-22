/** Grouped code audit last-complete finding counts for the Bell notification center. */

import type { CodeAuditStatusView, WebviewToHost } from "../webviewProtocol.js";
import type { WebviewTextMap } from "./uiText.js";

type Post = (message: WebviewToHost) => void;

export function renderCodeAuditWarnings(
  container: HTMLElement,
  status: CodeAuditStatusView | undefined,
  post: Post,
  text: WebviewTextMap["codeAudit"],
): void {
  const rows = (status?.rows ?? []).map((finding) => {
    const row = document.createElement("button");
    row.type = "button";
    row.className = "warning code-audit-warning";
    row.dataset.findingType = finding.findingType;
    row.setAttribute("role", "listitem");
    row.setAttribute("aria-label", text.warningAria(finding.label, finding.count));
    row.title = text.warningTitle(finding.label);

    const label = document.createElement("span");
    label.textContent = finding.label;
    const count = document.createElement("span");
    count.className = "code-audit-count";
    count.textContent = String(finding.count);
    row.replaceChildren(label, count);
    row.addEventListener("click", () => post({
      type: "openCodeAudit",
      findingType: finding.findingType,
    }));
    return row;
  });
  container.replaceChildren(...rows);
}

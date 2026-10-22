/** CSP-safe HTML generator for the editor chat panel. */

import * as crypto from "crypto";
import * as fs from "fs";
import * as vscode from "vscode";

/** Return a nonce-bearing CSP document wired to the packaged webview script, stylesheet, and body. */
export function chatHtml(
  webview: vscode.Webview,
  extensionUri: vscode.Uri,
): string {
  const nonce = crypto.randomBytes(16).toString("hex");
  const scriptUri = webview.asWebviewUri(vscode.Uri.joinPath(extensionUri, "out", "webview", "main.js"));
  const styleUri = webview.asWebviewUri(vscode.Uri.joinPath(extensionUri, "media", "webview", "chat.css"));
  // The bundled markdown-it UMD (media/vendor/markdown-it.min.js) is a classic cspSource-hosted
  // script loaded before main.js so globalThis.markdownit is present when the file viewer renders. Vendored
  // markdown-it 14.3.0, its typographer dash replacements removed; sha256
  // 464bf88932869c52e83a2cac345d0162036a9e34c3e632bd761924a435702e43.
  const markdownItUri = webview.asWebviewUri(vscode.Uri.joinPath(extensionUri, "media", "vendor", "markdown-it.min.js"));
  // Mermaid: the vendored mermaid IIFE (media/vendor/mermaid.min.js) is deliberately NOT an eager
  // script tag, because at ~3.4 MiB it would tax every panel open. Its webview URI rides a head meta tag and
  // mermaidDiagrams.ts lazy-loads the cspSource-hosted classic script only when a rendered Markdown file
  // actually contains a ```mermaid fence. Vendored mermaid 11.16.0, edited to emit no en-dash or em-dash;
  // sha256 a6ccc498c306450aef5e2ea5605c65fe4e156dd6f3abb7e45436953f54df5b84.
  const mermaidUri = webview.asWebviewUri(vscode.Uri.joinPath(extensionUri, "media", "vendor", "mermaid.min.js"));
  const csp = [
    "default-src 'none'",
    // Sandboxed srcdoc previews inherit the parent CSP. Inline CSS is allowed solely so sanitized
    // presentational replies can render; scripts remain nonce-only and every other fetch stays denied.
    `style-src ${webview.cspSource} 'unsafe-inline'`,
    `script-src 'nonce-${nonce}' ${webview.cspSource}`,
    // cspSource covers webview-resource images (logo, image chips); https: covers absolute http(s) images
    // the file-viewer Markdown renderer allows; http://127.0.0.1:* covers file-viewer Markdown images that
    // resolve relative to the loopback preview origin. Transcript messages stay image-free
    // by renderer gating, not by CSP alone.
    `img-src ${webview.cspSource} https: http://127.0.0.1:*`,
    `font-src ${webview.cspSource}`,
    // 'self' keeps sandboxed srcdoc reply previews. http://127.0.0.1:* lets the file viewer
    // frame the saved file from the loopback preview service, which gets its own origin,
    // never the webview's. No cspSource frame-src grant: nothing frames a webview resource, since
    // the faithful HTML view navigates to the loopback origin.
    `frame-src 'self' http://127.0.0.1:*`,
  ].join("; ");
  return `<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<meta http-equiv="Content-Security-Policy" content="${csp}" />
<meta id="kaizenMermaidVendor" content="${escapeAttribute(mermaidUri.toString())}" />
<link rel="stylesheet" href="${styleUri}" />
<title>Kaizen Chat</title>
</head>
<body>
${readBody(webview, extensionUri)}
<script src="${markdownItUri}"></script>
<script type="module" nonce="${nonce}" src="${scriptUri}"></script>
</body>
</html>`;
}

/** Extract the packaged body and safely substitute its logo URI; fail closed to an empty app shell. */
function readBody(webview: vscode.Webview, extensionUri: vscode.Uri): string {
  const path = vscode.Uri.joinPath(extensionUri, "media", "webview", "chat.html").fsPath;
  try {
    const text = fs.readFileSync(path, "utf-8");
    const body = /<body[^>]*>([\s\S]*)<\/body>/i.exec(text);
    if (!body) return '<div id="app"></div>';
    const logoUri = webview.asWebviewUri(vscode.Uri.joinPath(extensionUri, "media", "kaizen.svg")).toString();
    return body[1].replace(/\{\{KAIZEN_LOGO_URI\}\}/g, () => escapeAttribute(logoUri));
  } catch {
    return '<div id="app"></div>';
  }
}

/** Escape a value for either single- or double-quoted HTML attributes. */
function escapeAttribute(value: string): string {
  return value.replace(/&/g, "&amp;").replace(/"/g, "&quot;").replace(/'/g, "&#39;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
}

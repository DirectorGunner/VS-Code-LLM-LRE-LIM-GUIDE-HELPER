/**
 * File-viewer mermaid upgrade (EXT-438 GitHub parity): after the Markdown view injects rendered HTML,
 * every ```mermaid fence placeholder (<pre class="md-mermaid">, emitted by fileMarkdown.ts) is upgraded
 * in place to an inline SVG figure.
 *
 * The vendored mermaid IIFE (media/vendor/mermaid.min.js, 11.16.0 edited to emit no en-dash or em-dash, sha256
 * a6ccc498c306450aef5e2ea5605c65fe4e156dd6f3abb7e45436953f54df5b84) is loaded lazily, once, and only when
 * a placeholder is actually present: at ~3.4 MiB it must never tax a chat panel that renders no diagrams,
 * so chatHtml.ts stamps its webview URI into a head meta tag instead of an eager script tag. The dynamic
 * classic script stays CSP-clean because script-src already grants cspSource for vendor bundles.
 *
 * Failure policy matches the file viewer's convention (fail closed, visibly): a diagram that cannot render
 * keeps its source placeholder and gains the shared preview-notice line; a vendor bundle that cannot load
 * leaves every placeholder as readable source. securityLevel stays "strict" so diagram text cannot inject
 * markup; the injected SVG comes from mermaid's sanitizer, never from file content.
 */

import { uiText } from "./uiText.js";

let loader: Promise<MermaidApi | undefined> | undefined;
let renderSequence = 0;

/** Resolve the vendored bundle URI the host stamped into the document head (absent in hostless tests). */
function vendorUri(): string | undefined {
  const content = document.getElementById("kaizenMermaidVendor")?.getAttribute("content") ?? "";
  return content.length > 0 ? content : undefined;
}

/** Load the vendored mermaid bundle once; resolves undefined (never rejects) when it cannot load. */
function loadMermaid(): Promise<MermaidApi | undefined> {
  loader ??= new Promise((resolve) => {
    if (globalThis.mermaid) return resolve(globalThis.mermaid);
    const src = vendorUri();
    if (src === undefined) return resolve(undefined);
    const script = document.createElement("script");
    script.src = src;
    script.addEventListener("load", () => resolve(globalThis.mermaid));
    script.addEventListener("error", () => resolve(undefined));
    document.head.appendChild(script);
  });
  return loader;
}

/** True when the active VS Code theme is dark or dark high-contrast (light HC carries an extra class). */
function darkTheme(): boolean {
  const classes = document.body.classList;
  return classes.contains("vscode-dark")
    || (classes.contains("vscode-high-contrast") && !classes.contains("vscode-high-contrast-light"));
}

/** Upgrade every mermaid placeholder under root; placeholders that left the DOM mid-flight are skipped. */
export async function renderMermaidDiagrams(root: HTMLElement): Promise<void> {
  const placeholders = Array.from(root.querySelectorAll<HTMLPreElement>("pre.md-mermaid"));
  if (placeholders.length === 0) return;
  const api = await loadMermaid();
  if (api === undefined) return; // Placeholders keep showing the raw source, the honest fallback.
  // Theme is sampled per upgrade pass so a re-rendered view follows the current editor theme.
  api.initialize({ startOnLoad: false, securityLevel: "strict", theme: darkTheme() ? "dark" : "default" });
  for (const placeholder of placeholders) {
    const id = `kaizenMermaid${(renderSequence += 1)}`;
    try {
      const { svg } = await api.render(id, placeholder.textContent ?? "");
      if (!placeholder.isConnected) continue; // The view re-rendered or closed while this diagram drew.
      const figure = document.createElement("figure");
      figure.className = "md-mermaid-diagram";
      figure.innerHTML = svg;
      placeholder.replaceWith(figure);
    } catch {
      // mermaid.render can leave its temp scratch element behind on a parse failure; drop both ids.
      document.getElementById(id)?.remove();
      document.getElementById(`d${id}`)?.remove();
      if (!placeholder.isConnected) continue;
      const notice = document.createElement("p");
      notice.className = "file-viewer-preview-notice";
      notice.setAttribute("role", "status");
      notice.textContent = uiText.fileViewer.mermaidFailed;
      placeholder.before(notice);
    }
  }
}

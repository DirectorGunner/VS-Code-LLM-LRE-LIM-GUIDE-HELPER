/**
 * File-viewer Markdown adapter (UIX-078): GitHub-parity rendering through the bundled markdown-it, kept
 * escape-first (html:false so raw HTML in the file is escaped, never injected). GFM strikethrough and
 * tables are markdown-it core defaults; autolinking is linkify; task-list checkboxes are added by a small
 * local render rule (no second vendor file). Image src is routed through the same confinement the transcript
 * renderer uses: http(s) or a base-relative path resolved against the host-provided preview base; every other
 * scheme (data:, etc.) is dropped by a validation hook on the image rule.
 *
 * Transcript messages keep the separate renderSafeMarkdown path untouched — reply rendering is a different
 * threat model (UIX-060/062). This adapter is a file-viewer-only concern.
 */

export interface FileMarkdownOptions {
  /** Base loopback URL (the file's directory) that relative image paths resolve against; absent disables relative images. */
  imageBaseUri?: string;
}

/** Resolve an image source to an http(s) URL or a base-relative loopback resource; reject everything else. */
export function confineImageSrc(src: string, baseUri: string | undefined): string | undefined {
  if (isHttpUrl(src)) return src;
  // Reject explicit schemes (data:, javascript:, ...) and any root- or protocol-absolute reference.
  if (/^[a-z][a-z0-9+.-]*:/i.test(src) || src.startsWith("/")) return undefined;
  if (!baseUri) return undefined;
  try {
    const base = baseUri.endsWith("/") ? baseUri : `${baseUri}/`;
    const resolved = new URL(src, base);
    // A relative path must not escape the file's directory (../ traversal) or leave http(s).
    return resolved.href.startsWith(base) && (resolved.protocol === "http:" || resolved.protocol === "https:")
      ? resolved.toString()
      : undefined;
  } catch {
    return undefined;
  }
}

function isHttpUrl(value: string): boolean {
  try {
    const url = new URL(value);
    return url.protocol === "http:" || url.protocol === "https:";
  } catch {
    return false;
  }
}

/**
 * Render file Markdown to sanitized HTML. Returns undefined when the vendor bundle is unavailable so the
 * caller can fall back to inert source behind a visible notice rather than rendering nothing.
 */
export function renderFileMarkdown(source: string, options: FileMarkdownOptions = {}): string | undefined {
  const factory = globalThis.markdownit;
  if (typeof factory !== "function") return undefined;
  const md = factory({ html: false, linkify: true });

  // Task-list checkboxes: a core rule promotes a leading GFM "[ ]"/"[x]" in a list item's first inline to a
  // disabled checkbox. A core rule (not a render rule) is required because the renderer dispatches inline
  // tokens through renderInline directly, never through renderer.rules.inline. The checkbox rides a custom
  // token type with its own render rule so it emits trusted markup even though html:false escapes html_inline.
  md.core.ruler.push("kaizen_task_lists", (state) => {
    const tokens = state.tokens;
    for (let index = 0; index < tokens.length; index += 1) {
      if (tokens[index].type !== "list_item_open") continue;
      const inline = tokens.slice(index + 1).find((token) => token.type === "inline");
      const first = inline?.children?.[0];
      if (!inline || !first || first.type !== "text") continue;
      const match = /^\[([ xX])\]\s+/.exec(first.content);
      if (!match) continue;
      first.content = first.content.slice(match[0].length);
      const checkbox = new state.Token("kaizen_checkbox", "input", 0);
      checkbox.content = match[1].toLowerCase() === "x" ? "checked" : "";
      inline.children!.unshift(checkbox);
    }
  });
  // Render the checkbox to the exact disabled-input shape the transcript renderer and CSS already expect.
  md.renderer.rules.kaizen_checkbox = (tokens, index) =>
    `<input type="checkbox" disabled${tokens[index].content === "checked" ? " checked" : ""}> `;

  // Mermaid fences (UIX-078 GitHub parity): emit an inert placeholder <pre> whose text is the raw diagram
  // source, escaped like any other fence. The viewer upgrades placeholders to SVG after injection
  // (mermaidDiagrams.ts); until then — and whenever the upgrade cannot run — the reader sees the source,
  // which is the same fail-closed fallback GitHub shows. Every other fence delegates to the stock rule so
  // language labels and escaping stay exactly as before.
  const defaultFence = md.renderer.rules.fence;
  md.renderer.rules.fence = (tokens, index, opts, env, self) => {
    const token = tokens[index];
    const language = token.info.trim().split(/\s+/, 1)[0]?.toLowerCase() ?? "";
    if (language === "mermaid") return `<pre class="md-mermaid">${escapeText(token.content)}</pre>\n`;
    return defaultFence ? defaultFence(tokens, index, opts, env, self) : self.renderToken(tokens, index, opts);
  };

  // Image validation hook: keep only http(s) or base-relative sources; drop the whole <img> otherwise so
  // data:/other schemes never reach the DOM. Alt text stays as the accessible label.
  md.renderer.rules.image = (tokens, index, opts, env, self) => {
    const token = tokens[index];
    const srcIndex = token.attrIndex("src");
    const src = srcIndex >= 0 ? token.attrs![srcIndex][1] : "";
    const resolved = confineImageSrc(src, options.imageBaseUri);
    const alt = self.renderInlineAsText(token.children ?? [], opts, env);
    if (!resolved) return escapeText(alt);
    token.attrs![srcIndex][1] = resolved;
    if (token.attrIndex("loading") < 0) token.attrPush(["loading", "lazy"]);
    if (token.attrIndex("referrerpolicy") < 0) token.attrPush(["referrerpolicy", "no-referrer"]);
    return self.renderToken(tokens, index, opts);
  };

  return md.render(source);
}

/** Escape the dropped-image alt fallback so it renders as inert text. */
function escapeText(value: string): string {
  return value
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

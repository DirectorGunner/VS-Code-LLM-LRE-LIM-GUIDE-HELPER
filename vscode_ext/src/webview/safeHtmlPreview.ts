/// <reference lib="dom" />

/** Scriptless HTML preview extraction, sanitization, and isolated srcdoc construction. */

const HTML_NAMESPACE = "http://www.w3.org/1999/xhtml";
const HTML_FENCE = /^```(?:html|htm)\s*$/i;
const FENCE_END = /^```\s*$/;
const HTML_DOCUMENT_START = /^\s*(?:<!doctype\s+html\b|<html\b|<head\b|<body\b|<style\b|<(?:article|aside|blockquote|details|div|figure|footer|header|h[1-6]|main|nav|ol|p|pre|section|span|table|ul)\b)/i;
const REMOVE_WITH_CONTENT = new Set([
  "applet", "audio", "base", "embed", "fencedframe", "frame", "frameset", "iframe", "img", "link", "math", "meta", "noscript", "object", "picture", "portal", "script", "source", "svg", "template", "track", "video", "webview",
]);
const UNWRAP_CONTAINERS = new Set(["button", "dialog", "fieldset", "form", "label", "legend"]);
const REMOVE_CONTROLS = new Set(["datalist", "input", "optgroup", "option", "output", "select", "textarea"]);
const BLOCKED_ATTRIBUTES = new Set([
  "action", "archive", "attributionsrc", "autofocus", "background", "cite", "code", "codebase", "contenteditable", "data", "download", "formaction", "href", "imagesrcset", "integrity", "manifest", "ping", "poster", "profile", "referrerpolicy", "sandbox", "src", "srcdoc", "srcset", "target", "usemap", "xlink:href", "xmlns", "xmlns:xlink",
]);
const CSS_RESOURCE_SYNTAX = /@import|url\(|image-set\(|cross-fade\(|element\(|-moz-binding|behavior\s*:|expression\s*\(|(?:^|[;{])\s*src\s*:/i;

export const HTML_PREVIEW_CSP = "default-src 'none'; style-src 'unsafe-inline'; script-src 'none'; img-src 'none'; media-src 'none'; font-src 'none'; connect-src 'none'; frame-src 'none'; object-src 'none'; worker-src 'none'; form-action 'none'; base-uri 'none'";
export const MAX_HTML_PREVIEW_CHARS = 128 * 1024;
export const MAX_HTML_PREVIEW_FRAMES = 12;

/** Return the first explicit HTML fence, or a whole message that starts as HTML. */
export function extractHtmlPreview(message: string): string | undefined {
  const normalized = message.replace(/\r\n?/g, "\n");
  const lines = normalized.split("\n");
  for (let index = 0; index < lines.length; index += 1) {
    if (!HTML_FENCE.test(lines[index])) continue;
    const html: string[] = [];
    for (index += 1; index < lines.length; index += 1) {
      if (FENCE_END.test(lines[index])) return html.join("\n");
      html.push(lines[index]);
    }
    return undefined;
  }
  return HTML_DOCUMENT_START.test(normalized) ? normalized : undefined;
}

/** Parse into a disconnected template, remove active surfaces, then wrap with a restrictive child CSP. */
export function createSafeHtmlPreviewDocument(rawHtml: string): string {
  const template = document.createElement("template");
  template.innerHTML = rawHtml;
  sanitizeFragment(template.content);
  return `<!DOCTYPE html><html lang="en"><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width, initial-scale=1.0"><meta http-equiv="Content-Security-Policy" content="${HTML_PREVIEW_CSP}"><style>${PREVIEW_BASE_CSS}</style></head><body>${template.innerHTML}</body></html>`;
}

/** Remove executable, navigable, form, media, resource-loading, and foreign-content surfaces. */
function sanitizeFragment(fragment: DocumentFragment): void {
  for (const element of Array.from(fragment.querySelectorAll("*"))) {
    const disposition = previewElementDisposition(element.namespaceURI, element.localName);
    if (disposition === "remove") {
      element.remove();
      continue;
    }
    if (disposition === "unwrap") {
      element.replaceWith(...Array.from(element.childNodes));
      continue;
    }
    const tag = element.localName.toLowerCase();
    if (tag === "style" && cssCanLoadResource(element.textContent ?? "")) {
      element.remove();
      continue;
    }
    for (const attribute of Array.from(element.attributes)) {
      if (previewAttributeBlocked(attribute.name, attribute.value)) {
        element.removeAttribute(attribute.name);
      }
    }
  }
}

/** Classify elements before any serialized preview can enter the child document. */
export function previewElementDisposition(namespaceURI: string | null, localName: string): "keep" | "remove" | "unwrap" {
  const tag = localName.toLowerCase();
  if (namespaceURI !== HTML_NAMESPACE || REMOVE_WITH_CONTENT.has(tag) || REMOVE_CONTROLS.has(tag)) return "remove";
  return UNWRAP_CONTAINERS.has(tag) ? "unwrap" : "keep";
}

/** Block mixed-case event, navigation, form, resource, namespace, and risky inline-style attributes. */
export function previewAttributeBlocked(name: string, value: string): boolean {
  const normalized = name.toLowerCase();
  return normalized.startsWith("on") || BLOCKED_ATTRIBUTES.has(normalized) || normalized.includes(":") || (normalized === "style" && cssCanLoadResource(value));
}

/** Decode CSS escapes and comments before rejecting constructs that can fetch or execute legacy expressions. */
export function cssCanLoadResource(css: string): boolean {
  const normalized = css
    .replace(/\/\*[\s\S]*?\*\//g, "")
    .replace(/\\(?:\r\n|[\n\r\f])/g, "")
    .replace(/\\([0-9a-f]{1,6})\s?/gi, (_, hex: string) => decodeCssCodePoint(hex))
    .replace(/\\([^\r\n])/g, "$1");
  return CSS_RESOURCE_SYNTAX.test(normalized);
}

function decodeCssCodePoint(hex: string): string {
  const value = Number.parseInt(hex, 16);
  return value === 0 || value > 0x10ffff ? "\uFFFD" : String.fromCodePoint(value);
}

const PREVIEW_BASE_CSS = `
:root { color-scheme: light dark; }
html { overflow-wrap: anywhere; }
body { margin: 12px; color: CanvasText; background: Canvas; font: menu; line-height: 1.45; }
pre, code { font-family: ui-monospace, monospace; }
pre { overflow: auto; white-space: pre-wrap; }
table { max-width: 100%; border-collapse: collapse; }
th, td { padding: 4px 7px; border: 1px solid GrayText; }
`;

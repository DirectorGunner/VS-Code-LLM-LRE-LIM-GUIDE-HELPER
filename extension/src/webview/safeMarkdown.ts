/** Small allow-list Markdown renderer. Input is escaped before any Markdown is recognized. */

/** Strip sentinel-capable private-use characters before inline-code tokenization. */
const PRIVATE_USE = /[-]/g;
const FENCE = /^```([^\s`]*)\s*$/;

/**
 * Image rendering policy (UIX-078). Transcript callers link an image's alt text to its source and
 * never load remote bytes; the file viewer enables real <img> whose src is restricted to http(s) or a
 * relative path resolved against the host-provided base URI. Defaults are transcript-safe.
 */
export interface SafeMarkdownOptions {
  /** Emit <img> for image syntax instead of a linked alt-text fallback. */
  allowImages?: boolean;
  /** Base URI (a webview resource) that relative image paths resolve against in the file viewer. */
  imageBaseUri?: string;
}

/** Escape HTML-significant and private-use characters; ampersand-first ordering is required. */
export function escapeHtml(value: string): string {
  return value
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;")
    .replace(PRIVATE_USE, (character) => `&#${character.charCodeAt(0)};`);
}

/** Escape untrusted input, then render the supported safe block and inline Markdown subset. */
export function renderSafeMarkdown(markdown: string, options: SafeMarkdownOptions = {}): string {
  const escaped = escapeHtml(markdown.replace(/\r\n?/g, "\n"));
  const lines = escaped.split("\n");
  const blocks: string[] = [];
  let index = 0;

  while (index < lines.length) {
    const line = lines[index];
    if (line.trim() === "") {
      index += 1;
      continue;
    }

    const fence = FENCE.exec(line);
    if (fence) {
      const code: string[] = [];
      index += 1;
      while (index < lines.length && !/^```\s*$/.test(lines[index])) code.push(lines[index++]);
      if (index < lines.length) index += 1;
      const language = fence[1] ? ` data-language="${fence[1]}"` : "";
      blocks.push(`<div class="code-block"><pre><code${language}>${code.join("\n")}</code></pre><button class="copy-code" type="button">Copy</button></div>`);
      continue;
    }

    const heading = /^(#{1,6})\s+(.+)$/.exec(line);
    if (heading) {
      const level = heading[1].length;
      blocks.push(`<h${level}>${renderInline(heading[2], options)}</h${level}>`);
      index += 1;
      continue;
    }

    if (/^\s*(?:---+|___+|\*\*\*+)\s*$/.test(line)) {
      blocks.push("<hr>");
      index += 1;
      continue;
    }

    if (TABLE_DELIMITER.test(lines[index + 1] ?? "") && isTableRow(line)) {
      const [table, consumed] = renderTable(lines, index, options);
      blocks.push(table);
      index = consumed;
      continue;
    }

    if (/^\s*&gt;\s?/.test(line)) {
      const [quote, consumed] = renderBlockquote(lines, index, options);
      blocks.push(quote);
      index = consumed;
      continue;
    }

    if (LIST_ITEM.test(line)) {
      const [list, consumed] = renderList(lines, index, 0, options);
      blocks.push(list);
      index = consumed;
      continue;
    }

    const paragraph: string[] = [line];
    index += 1;
    while (index < lines.length && lines[index].trim() !== "" && !startsBlock(lines[index], lines[index + 1])) {
      paragraph.push(lines[index++]);
    }
    blocks.push(`<p>${paragraph.map((entry) => renderInline(entry, options)).join("<br>")}</p>`);
  }

  return blocks.join("");
}

/** Matches any ordered or unordered list item (task-list bracket included) with its leading indentation. */
const LIST_ITEM = /^(\s*)(?:[-*+]|\d+[.)])\s+(.*)$/;
/** GFM table alignment row: only pipes, dashes, colons, and spaces across at least one column. */
const TABLE_DELIMITER = /^\s*\|?\s*:?-+:?\s*(?:\|\s*:?-+:?\s*)*\|?\s*$/;

/** Mirror the dispatch grammar when deciding whether a paragraph must terminate. */
function startsBlock(line: string, next: string | undefined): boolean {
  if (FENCE.test(line) || /^#{1,6}\s+|^\s*&gt;\s?/.test(line)) return true;
  if (/^\s*(?:---+|___+|\*\*\*+)\s*$/.test(line)) return true;
  if (LIST_ITEM.test(line)) return true;
  return TABLE_DELIMITER.test(next ?? "") && isTableRow(line);
}

/** A GFM table row carries at least one column pipe. */
function isTableRow(line: string): boolean {
  return /\|/.test(line.trim());
}

/** Split one table row into cell strings, tolerating optional leading and trailing pipes. */
function tableCells(line: string): string[] {
  const trimmed = line.trim().replace(/^\|/, "").replace(/\|$/, "");
  return trimmed.split("|").map((cell) => cell.trim());
}

/** Render a GFM table: header row, alignment row, then body rows until the block ends. */
function renderTable(lines: string[], start: number, options: SafeMarkdownOptions): [string, number] {
  const header = tableCells(lines[start]);
  const alignments = tableCells(lines[start + 1]).map((spec) => {
    const left = spec.startsWith(":");
    const right = spec.endsWith(":");
    if (left && right) return "center";
    if (right) return "right";
    if (left) return "left";
    return "";
  });
  const cellAlign = (column: number): string => (alignments[column] ? ` style="text-align:${alignments[column]}"` : "");
  const headCells = header.map((cell, column) => `<th${cellAlign(column)}>${renderInline(cell, options)}</th>`).join("");
  let index = start + 2;
  const bodyRows: string[] = [];
  while (index < lines.length && lines[index].trim() !== "" && isTableRow(lines[index]) && !FENCE.test(lines[index])) {
    const cells = tableCells(lines[index]);
    const row = header.map((_, column) => `<td${cellAlign(column)}>${renderInline(cells[column] ?? "", options)}</td>`).join("");
    bodyRows.push(`<tr>${row}</tr>`);
    index += 1;
  }
  return [`<table><thead><tr>${headCells}</tr></thead><tbody>${bodyRows.join("")}</tbody></table>`, index];
}

/** Render a blockquote, folding a single nesting level of `> >` into a child blockquote. */
function renderBlockquote(lines: string[], start: number, options: SafeMarkdownOptions): [string, number] {
  const inner: string[] = [];
  let index = start;
  while (index < lines.length && /^\s*&gt;\s?/.test(lines[index])) {
    inner.push(lines[index].replace(/^\s*&gt;\s?/, ""));
    index += 1;
  }
  const parts: string[] = [];
  let buffer: string[] = [];
  const flush = (): void => {
    if (buffer.length) parts.push(buffer.map((entry) => renderInline(entry, options)).join("<br>"));
    buffer = [];
  };
  let nested: string[] = [];
  const flushNested = (): void => {
    if (nested.length) {
      const [child] = renderBlockquote(nested.map((entry) => `&gt; ${entry}`), 0, options);
      parts.push(child);
    }
    nested = [];
  };
  for (const entry of inner) {
    if (/^\s*&gt;\s?/.test(entry)) {
      flush();
      nested.push(entry.replace(/^\s*&gt;\s?/, ""));
    } else {
      flushNested();
      if (entry.trim() !== "") buffer.push(entry);
    }
  }
  flush();
  flushNested();
  return [`<blockquote>${parts.join("")}</blockquote>`, index];
}

/** Render one ordered or unordered list starting at `start`, recursing on deeper-indented items. */
function renderList(lines: string[], start: number, parentIndent: number, options: SafeMarkdownOptions): [string, number] {
  const first = LIST_ITEM.exec(lines[start])!;
  const indent = first[1].length;
  const ordered = /\d/.test(lines[start].trim()[0]);
  const tag = ordered ? "ol" : "ul";
  const items: string[] = [];
  let index = start;
  while (index < lines.length) {
    const match = LIST_ITEM.exec(lines[index]);
    if (!match) break;
    const itemIndent = match[1].length;
    if (itemIndent < indent) break;
    if (itemIndent > indent) {
      // Deeper indentation belongs to the previous item as a nested list.
      const [child, consumed] = renderList(lines, index, indent, options);
      items[items.length - 1] = `${items[items.length - 1].replace(/<\/li>$/, "")}${child}</li>`;
      index = consumed;
      continue;
    }
    items.push(`<li>${renderItemContent(match[2], options)}</li>`);
    index += 1;
  }
  void parentIndent;
  return [`<${tag}>${items.join("")}</${tag}>`, index];
}

/** Render a list item's inline content, promoting a leading GFM task-list marker to a disabled checkbox. */
function renderItemContent(content: string, options: SafeMarkdownOptions): string {
  const task = /^\[([ xX])\]\s+(.*)$/.exec(content);
  if (task) {
    const checked = task[1].toLowerCase() === "x" ? " checked" : "";
    return `<input type="checkbox" disabled${checked}> ${renderInline(task[2], options)}`;
  }
  return renderInline(content, options);
}

/** Parse already-escaped inline text using private-use sentinels for code spans. */
function renderInline(value: string, options: SafeMarkdownOptions = {}): string {
  const code: string[] = [];
  let rendered = value.replace(/!\[([^\]\n]*)\]\(([^)\s`]+)\)/g, (whole, alt: string, encodedSrc: string) =>
    renderImage(alt, decodeEscapedAttribute(encodedSrc), options));
  rendered = rendered.replace(/\[([^\]\n]+)\]\(([^)\s`]+)\)/g, (whole, label: string, encodedHref: string) => {
    const href = decodeEscapedAttribute(encodedHref);
    if (!isHttpUrl(href)) return whole;
    return `<a href="${escapeHtml(href)}" target="_blank" rel="noopener noreferrer">${renderInline(label, options)}</a>`;
  });
  rendered = rendered.replace(AUTOLINK, (whole, prefix: string, url: string) => {
    const href = decodeEscapedAttribute(url);
    if (!isHttpUrl(href)) return whole;
    return `${prefix}<a href="${escapeHtml(href)}" target="_blank" rel="noopener noreferrer">${url}</a>`;
  });
  rendered = rendered.replace(/`([^`\n]+)`/g, (_, body: string) => {
    const token = `${code.length}`;
    code.push(`<code>${body}</code>`);
    return token;
  });
  rendered = rendered
    .replace(/\*\*([^*\n]+)\*\*/g, "<strong>$1</strong>")
    .replace(/__([^_\n]+)__/g, "<strong>$1</strong>")
    .replace(/~~([^~\n]+)~~/g, "<del>$1</del>")
    .replace(/\*([^*\n]+)\*/g, "<em>$1</em>")
    .replace(/_([^_\n]+)_/g, "<em>$1</em>");
  return rendered.replace(/(\d+)/g, (_, position: string) => code[Number(position)] ?? "");
}

/** Bare http(s) URLs, guarded by a non-word boundary so autolinks never fire inside an already-built href. */
const AUTOLINK = /(^|[\s(])(https?:\/\/[^\s<>()]+)/g;

/**
 * Image policy (UIX-078). Transcript callers get alt text linked to the source; the file viewer emits a
 * real <img> only for http(s) sources or a relative path resolved against the host-provided base URI.
 */
function renderImage(alt: string, src: string, options: SafeMarkdownOptions): string {
  const label = alt.trim() === "" ? src : alt;
  if (!options.allowImages) {
    if (isHttpUrl(src)) return `<a href="${escapeHtml(src)}" target="_blank" rel="noopener noreferrer">${renderInline(alt, options)}</a>`;
    return renderInline(alt, options);
  }
  const resolved = resolveImageSrc(src, options.imageBaseUri);
  if (!resolved) return renderInline(alt, options);
  return `<img src="${escapeHtml(resolved)}" alt="${escapeHtml(label)}" loading="lazy" referrerpolicy="no-referrer">`;
}

/** Resolve an image source to an http(s) URL or a base-relative webview resource; reject everything else. */
function resolveImageSrc(src: string, baseUri: string | undefined): string | undefined {
  if (isHttpUrl(src)) return src;
  // Reject explicit schemes and any root- or protocol-absolute reference; only base-relative paths resolve.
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

/** Reverse HTML escaping so URL validation sees the original captured href. */
function decodeEscapedAttribute(value: string): string {
  return value
    .replace(/&amp;/g, "&")
    .replace(/&quot;/g, '"')
    .replace(/&#39;/g, "'")
    .replace(/&lt;/g, "<")
    .replace(/&gt;/g, ">");
}

/** Allow only absolute HTTP(S) links. */
function isHttpUrl(value: string): boolean {
  try {
    const url = new URL(value);
    return url.protocol === "http:" || url.protocol === "https:";
  } catch {
    return false;
  }
}

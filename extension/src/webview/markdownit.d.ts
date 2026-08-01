/**
 * Ambient declaration for the bundled markdown-it UMD (media/vendor/markdown-it.min.js), loaded by a
 * classic <script> tag before main.js so it is present on globalThis when the file viewer renders (UIX-078).
 * Only the narrow surface the file-viewer adapter uses is typed; the vendor bundle owns the rest.
 */

interface MarkdownItToken {
  type: string;
  tag: string;
  attrs: Array<[string, string]> | null;
  content: string;
  info: string;
  children: MarkdownItToken[] | null;
  attrIndex(name: string): number;
  attrGet(name: string): string | null;
  attrSet(name: string, value: string): void;
  attrPush(attr: [string, string]): void;
}

interface MarkdownItState {
  tokens: MarkdownItToken[];
  Token: new (type: string, tag: string, nesting: number) => MarkdownItToken;
}

interface MarkdownItRuler {
  push(name: string, rule: (state: MarkdownItState) => void): void;
}

interface MarkdownItRenderer {
  rules: Record<
    string,
    (tokens: MarkdownItToken[], index: number, options: unknown, env: unknown, self: MarkdownItRenderer) => string
  >;
  renderToken(tokens: MarkdownItToken[], index: number, options: unknown): string;
  renderInlineAsText(tokens: MarkdownItToken[], options: unknown, env: unknown): string;
}

interface MarkdownIt {
  renderer: MarkdownItRenderer;
  core: { ruler: MarkdownItRuler };
  render(source: string, env?: unknown): string;
}

interface MarkdownItOptions {
  html?: boolean;
  linkify?: boolean;
  breaks?: boolean;
  typographer?: boolean;
}

interface MarkdownItFactory {
  (options?: MarkdownItOptions): MarkdownIt;
}

// `var` in the global scope makes the symbol readable as both `markdownit` and `globalThis.markdownit`,
// which is how the file-viewer adapter probes for the bundle before rendering. Optional so the adapter
// can fall back to inert source when the vendor script has not loaded.
declare global {
  // eslint-disable-next-line no-var
  var markdownit: MarkdownItFactory | undefined;
}

export {};

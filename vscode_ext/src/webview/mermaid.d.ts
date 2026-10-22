/**
 * Ambient declaration for the vendored mermaid IIFE (media/vendor/mermaid.min.js), lazy-loaded by
 * mermaidDiagrams.ts only when a rendered Markdown file actually contains a ```mermaid fence. Vendored
 * mermaid 11.16.0, edited to emit no en-dash or em-dash; sha256
 * a6ccc498c306450aef5e2ea5605c65fe4e156dd6f3abb7e45436953f54df5b84. Only the narrow surface the diagram
 * upgrader uses is typed; the vendor bundle owns the rest.
 */

// The interfaces live inside `declare global` (unlike a plain module-scope declaration) because
// mermaidDiagrams.ts names MermaidApi in its own annotations; `var` makes the symbol readable as
// `globalThis.mermaid`, which is how the lazy loader probes for the bundle after its script settles.
// Optional so the upgrader can leave the source placeholder standing when the vendor never loads.
declare global {
  interface MermaidRenderResult {
    svg: string;
  }

  interface MermaidApi {
    initialize(config: { startOnLoad: boolean; securityLevel: string; theme: string }): void;
    render(id: string, source: string): Promise<MermaidRenderResult>;
  }

  // eslint-disable-next-line no-var
  var mermaid: MermaidApi | undefined;
}

export {};

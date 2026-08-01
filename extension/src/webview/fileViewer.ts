/** In-panel workspace-file viewer (UIX-072..074, UIX-075): rendered views, raw-only editing, host open. */

import type { WebviewToHost, HvFileContent, HvFileError } from "../webviewProtocol.js";
import { renderFileMarkdown } from "./fileMarkdown.js";
import { bindViewMenuKeyboard } from "./menuKeyboard.js";
import { renderMermaidDiagrams } from "./mermaidDiagrams.js";
import { uiText } from "./uiText.js";

export type FileViewMode = "source" | "markdown" | "html";

/** The Markdown view builds a whole-file DOM string, so its source-fallback cap is file-sized, not reply-sized. */
const MAX_FILE_PREVIEW_CHARS = 4 * 1024 * 1024;

const VIEW_LABELS: Readonly<Record<FileViewMode, string>> = { source: "Source", markdown: "MD", html: "HTML" };
const VIEW_NAMES: Readonly<Record<FileViewMode, string>> = { source: "Source", markdown: "Markdown", html: "HTML" };

export interface FileViewerElements {
  container: HTMLElement;
  title: HTMLElement;
  openInEditor: HTMLButtonElement;
  close: HTMLButtonElement;
  picker: HTMLDetailsElement;
  toggle: HTMLElement;
  menu: HTMLElement;
  active: HTMLElement;
  announcement: HTMLElement;
  viewButtons: Readonly<Record<FileViewMode, HTMLButtonElement>>;
  openFile: HTMLButtonElement;
  error: HTMLElement;
  rendered: HTMLElement;
  raw: HTMLElement;
  edit: HTMLTextAreaElement;
  save: HTMLButtonElement;
  undo: HTMLButtonElement;
  status: HTMLElement;
}

/** Panel-local viewer: raw text is the sole editable authority; rendered views never accept edits (UIX-073). */
export class FileViewer {
  private mode: FileViewMode = "source";
  private sourcePath: string | undefined;
  private label = "";
  private loadedContent: string | undefined;
  private loading = false;
  /** UIX-077: the saved file loaded as a webview resource, and its directory for relative Markdown images. */
  private previewUri: string | undefined;
  private previewBaseUri: string | undefined;
  /** Bumped after each Save so the URI-loaded HTML frame reloads and reflects the write. */
  private previewGeneration = 0;

  constructor(
    private readonly elements: FileViewerElements,
    private readonly post: (message: WebviewToHost) => void,
  ) {}

  /** Wire the fixed viewer controls once; all mutable truth arrives through host file messages. */
  bind(): void {
    const { picker, toggle, menu, close, openInEditor, openFile, save, undo, edit, viewButtons } = this.elements;
    for (const [mode, button] of Object.entries(viewButtons) as Array<[FileViewMode, HTMLButtonElement]>) {
      button.addEventListener("click", () => this.setMode(mode));
    }
    picker.addEventListener("toggle", () => toggle.setAttribute("aria-expanded", String(picker.open)));
    openFile.addEventListener("click", () => { picker.open = false; this.post({ type: "openFilePicker" }); });
    bindViewMenuKeyboard(picker, toggle, menu);
    close.addEventListener("click", () => this.hide());
    openInEditor.addEventListener("click", () => { if (this.sourcePath) this.post({ type: "openInEditor", sourcePath: this.sourcePath }); });
    save.addEventListener("click", () => this.saveEdits());
    undo.addEventListener("click", () => this.undoEdits());
    edit.addEventListener("input", () => this.syncDirtyState());
    this.elements.container.addEventListener("keydown", (event: KeyboardEvent) => {
      if (event.key === "Escape" && !picker.open) { event.preventDefault(); this.hide(); }
    });
    this.renderPicker();
  }

  /** Open the viewer for one surfaced workspace file and request its raw bytes from the host. */
  open(sourcePath: string, label: string): void {
    this.sourcePath = sourcePath;
    this.label = label;
    this.loadedContent = undefined;
    this.previewUri = undefined;
    this.previewBaseUri = undefined;
    this.loading = true;
    this.elements.title.textContent = label;
    this.elements.openInEditor.title = uiText.fileViewer.openInEditor(label);
    this.elements.openInEditor.setAttribute("aria-label", this.elements.openInEditor.title);
    this.setError(undefined);
    this.elements.container.hidden = false;
    this.render();
    this.elements.close.focus();
    this.post({ type: "openFile", sourcePath });
  }

  /** Close the viewer and drop the panel-local buffer without persisting any bytes. */
  hide(): void {
    this.elements.picker.open = false;
    this.elements.container.hidden = true;
    this.sourcePath = undefined;
    this.loadedContent = undefined;
    this.previewUri = undefined;
    this.previewBaseUri = undefined;
    this.loading = false;
  }

  /** Return true when the message was a viewer response the viewer consumed. */
  handleMessage(message: HvFileContent | HvFileError): void {
    if (message.sourcePath !== this.sourcePath) return;
    if (message.type === "fileContent") {
      this.loading = false;
      this.label = message.label;
      this.loadedContent = message.content;
      this.previewUri = message.previewUri;
      this.previewBaseUri = message.previewBaseUri;
      // Disk truth changed (initial load or post-Save write); force the URI-loaded HTML frame to reload.
      this.previewGeneration += 1;
      this.elements.title.textContent = message.label;
      this.elements.edit.value = message.content;
      this.setError(undefined);
      this.elements.status.textContent = "";
      this.render();
    } else {
      this.loading = false;
      this.setError(message.message);
    }
  }

  private setMode(mode: FileViewMode): void {
    this.mode = mode;
    this.elements.picker.open = false;
    this.elements.announcement.textContent = uiText.fileViewer.changed(VIEW_NAMES[mode]);
    this.renderPicker();
    this.render();
  }

  /** Keep the single visible label and menu selection aligned with the active file view (UIX-056). */
  private renderPicker(): void {
    const title = uiText.fileViewer.pickerTitle(VIEW_NAMES[this.mode]);
    this.elements.active.textContent = VIEW_LABELS[this.mode];
    this.elements.toggle.title = title;
    this.elements.toggle.setAttribute("aria-label", title);
    for (const [mode, button] of Object.entries(this.elements.viewButtons) as Array<[FileViewMode, HTMLButtonElement]>) {
      const optionTitle = uiText.fileViewer.optionTitle(VIEW_NAMES[mode]);
      button.textContent = VIEW_LABELS[mode];
      button.title = optionTitle;
      button.setAttribute("aria-label", optionTitle);
      button.setAttribute("aria-checked", String(mode === this.mode));
    }
  }

  /** Render the rendered/raw split so editing exists only in the raw view (UIX-073). */
  private render(): void {
    const { rendered, raw, save, undo } = this.elements;
    if (this.mode === "source") {
      rendered.hidden = true;
      raw.hidden = false;
      const available = this.loadedContent !== undefined;
      save.disabled = !available || !this.isDirty();
      undo.disabled = !available || !this.isDirty();
      return;
    }
    raw.hidden = true;
    rendered.hidden = false;
    if (this.loading) {
      rendered.className = "file-viewer-body file-viewer-rendered";
      rendered.textContent = uiText.fileViewer.loading;
      return;
    }
    const content = this.loadedContent ?? "";
    if (this.mode === "markdown") {
      rendered.className = "file-viewer-body file-viewer-rendered markdown";
      // The Markdown view builds a whole-file DOM string; over the file-sized cap it falls back to inert
      // source behind a visible notice — never silently. File-viewer images resolve against the base URI.
      if (content.length > MAX_FILE_PREVIEW_CHARS) {
        rendered.replaceChildren(previewNotice(uiText.fileViewer.previewTooLarge), sourcePre(content));
        return;
      }
      // UIX-078: GitHub-parity rendering through the bundled markdown-it (escape-first, html:false). If the
      // vendor bundle is unavailable, fall back to inert source behind a visible notice — never silently.
      const html = renderFileMarkdown(content, { imageBaseUri: this.previewBaseUri });
      if (html === undefined) {
        rendered.replaceChildren(previewNotice(uiText.fileViewer.previewFailed), sourcePre(content));
        return;
      }
      rendered.innerHTML = html;
      // ```mermaid fences upgrade to SVG asynchronously in place; a failed diagram keeps its source
      // block behind a visible notice, and a mid-flight mode switch simply drops the stale upgrade.
      void renderMermaidDiagrams(rendered);
      return;
    }
    rendered.className = "file-viewer-body file-viewer-rendered html-preview-body";
    rendered.replaceChildren(...this.htmlPreviewNodes());
  }

  /**
   * UIX-077: the HTML view loads the saved file by URI inside an isolated sandboxed frame, so scripts,
   * images, styles, and embeds run as authored and relative paths resolve against the file's directory.
   * A URI-loaded document gets its own origin, never the webview's own. When no previewUri resolves,
   * fall back to inert source behind a visible notice — never silently.
   */
  private htmlPreviewNodes(): HTMLElement[] {
    if (this.previewUri === undefined) return [previewNotice(uiText.fileViewer.previewUnavailable), sourcePre(this.loadedContent ?? "")];
    const frame = document.createElement("iframe");
    frame.className = "html-preview";
    frame.title = `HTML view of ${this.label}`;
    frame.loading = "lazy";
    frame.referrerPolicy = "no-referrer";
    frame.setAttribute("sandbox", "allow-scripts allow-same-origin allow-popups");
    // The generation query busts the frame after a raw-view Save so the render reflects the write.
    const separator = this.previewUri.includes("?") ? "&" : "?";
    frame.src = `${this.previewUri}${separator}kaizenPreview=${this.previewGeneration}`;
    return [frame];
  }

  private isDirty(): boolean {
    return this.loadedContent !== undefined && this.elements.edit.value !== this.loadedContent;
  }

  private syncDirtyState(): void {
    const dirty = this.isDirty();
    this.elements.save.disabled = this.loadedContent === undefined || !dirty;
    this.elements.undo.disabled = this.loadedContent === undefined || !dirty;
    this.elements.status.textContent = dirty ? uiText.fileViewer.dirty : "";
  }

  private saveEdits(): void {
    if (!this.sourcePath || this.loadedContent === undefined || !this.isDirty()) return;
    const content = this.elements.edit.value;
    this.loadedContent = content;
    this.elements.status.textContent = uiText.fileViewer.saved(this.label);
    this.syncDirtyState();
    this.post({ type: "saveFile", sourcePath: this.sourcePath, content });
  }

  private undoEdits(): void {
    if (this.loadedContent === undefined) return;
    this.elements.edit.value = this.loadedContent;
    this.syncDirtyState();
  }

  private setError(message: string | undefined): void {
    const { error } = this.elements;
    if (message === undefined) {
      error.hidden = true;
      error.textContent = "";
      return;
    }
    error.textContent = message;
    error.hidden = false;
  }
}

/** Create an inert source block for oversize or unframeable HTML fallback. */
function sourcePre(content: string): HTMLElement {
  const pre = document.createElement("pre");
  pre.className = "file-viewer-source";
  pre.textContent = content;
  return pre;
}

/** Announce why the rendered view is showing source instead of a preview (fail closed, visibly). */
function previewNotice(message: string): HTMLElement {
  const notice = document.createElement("p");
  notice.className = "file-viewer-preview-notice";
  notice.setAttribute("role", "status");
  notice.textContent = message;
  return notice;
}

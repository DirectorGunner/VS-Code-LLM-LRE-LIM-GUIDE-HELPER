/** Chat-asset contract tests: file viewer and HTML preview policy; run-tests.mjs pins cwd to extension/ before resolving production assets. */
import assert from "node:assert/strict";
import { test } from "node:test";

import { cssCanLoadResource, extractHtmlPreview, previewAttributeBlocked, previewElementDisposition } from "../../extension/src/webview/safeHtmlPreview";
import { read, readChatCss, shellRendererSource } from "./chatAssetsHelpers";

test("file viewer exposes one UIX-056 selector, a distinct icon-only open control, and raw-only Save/Undo", () => {
  const html = read("media", "webview", "chat.html");
  const viewer = /<section id="fileViewer"[\s\S]*?<\/section>/.exec(html)?.[0] ?? "";
  assert.ok(viewer, "missing in-panel file viewer");
  // UIX-072/UIX-056: one active-value selector reusing the shared view-picker shape (visible button + menu).
  const picker = /<details id="fileViewerPicker"[\s\S]*?<\/details>/.exec(viewer)?.[0] ?? "";
  assert.ok(picker, "file viewer must reuse the shared view-picker selector");
  assert.match(picker, /class="view-picker file-viewer-picker"/);
  assert.match(picker, /<summary id="fileViewerToggle"[^>]*aria-haspopup="menu"[^>]*aria-controls="fileViewerMenu"[^>]*aria-expanded="false"[\s\S]*id="fileViewerActive">Source<\/span>/);
  assert.match(picker, /id="fileViewerMenu"[^>]*role="menu"[^>]*aria-label="File views"/);
  const options = [...picker.matchAll(/data-file-view="(source|markdown|html)"/g)].map((match) => match[1]);
  assert.deepEqual(options, ["source", "markdown", "html"], "the file selector offers exactly Source, MD, and HTML mode entries");
  // UIX-067/UIX-076: three menuitemradio mode entries, one separator, then one trailing Open file menuitem action.
  assert.equal((picker.match(/role="menuitemradio"/g) ?? []).length, 3, "the file menu offers exactly three mode entries");
  assert.match(picker, /role="menuitemradio"[^>]*data-file-view="html"[\s\S]*<div class="view-menu-separator" role="separator"><\/div>\s*<button id="fileViewerOpenFile"[^>]*role="menuitem"[^>]*>Open file/);
  const fileAction = /<button id="fileViewerOpenFile"[^>]*>/.exec(picker)?.[0] ?? "";
  assert.doesNotMatch(fileAction, /role="menuitemradio"|aria-checked|data-file-view/, "the Open file action is a plain menuitem, never a checked mode entry");
  assert.match(fileAction, /title="Open a workspace file in the file viewer"/);
  assert.match(fileAction, /aria-label="Open a workspace file in the file viewer"/);
  // UIX-075: an icon-only open-in-editor control beside the title with a specific title/aria-label that is NOT a view-menu entry.
  const openControl = /<button id="fileViewerOpenInEditor"[^>]*>/.exec(viewer)?.[0] ?? "";
  assert.ok(openControl, "missing icon-only open-in-editor control");
  assert.match(openControl, /class="icon-button file-viewer-open"/);
  assert.match(openControl, /title="Open in the editor"/);
  assert.match(openControl, /aria-label="Open in the editor"/);
  assert.doesNotMatch(openControl, /data-file-view=/, "the open control must not be a view-selector entry");
  assert.match(viewer, /<h2 id="fileViewerTitle"[\s\S]*?<button id="fileViewerOpenInEditor"/, "the open control sits beside the viewed file title");
  assert.equal((viewer.match(/data-file-view=/g) ?? []).length, 3, "the view menu has exactly three entries; the open control is not one of them");
  // UIX-073/UIX-074: Save and Undo live only in the raw editing region, never in a rendered view.
  const raw = /<div id="fileViewerRaw"[\s\S]*?<\/textarea>\s*<\/div>/.exec(viewer)?.[0] ?? "";
  assert.ok(raw, "missing raw editing region");
  assert.match(raw, /id="fileViewerSave"[^>]*disabled/);
  assert.match(raw, /id="fileViewerUndo"[^>]*disabled/);
  assert.match(raw, /<textarea id="fileViewerEdit"/, "editing occurs in the raw textarea only");
  const rendered = /<div id="fileViewerRendered"[\s\S]*?<\/div>/.exec(viewer)?.[0] ?? "";
  assert.doesNotMatch(rendered, /id="fileViewerSave"|id="fileViewerUndo"|<textarea/, "the rendered view exposes no editing controls");
  assert.doesNotMatch(html, /id="fileViewer"[\s\S]*id="fileViewer"/, "one file viewer instance");
});

test("file viewer webview logic drives host open/save/open-in-editor and edits only from the raw buffer", () => {
  const source = read("src", "webview", "fileViewer.ts");
  assert.match(source, /this\.post\(\{ type: "openFile", sourcePath \}\)/);
  assert.match(source, /this\.post\(\{ type: "openInEditor", sourcePath: this\.sourcePath \}\)/);
  assert.match(source, /this\.post\(\{ type: "saveFile", sourcePath: this\.sourcePath, content \}\)/);
  // UIX-073: only the raw textarea is editable; rendered views set innerHTML/frame src without an editor.
  assert.match(source, /if \(this\.mode === "source"\)[\s\S]*raw\.hidden = false/);
  // UIX-078: the file-viewer Markdown mode renders through the bundled markdown-it adapter, not the transcript renderer.
  assert.match(source, /const html = renderFileMarkdown\(content, \{ imageBaseUri: this\.previewBaseUri \}\)/);
  assert.match(source, /import \{ renderFileMarkdown \} from "\.\/fileMarkdown\.js"/);
  assert.doesNotMatch(source, /renderSafeMarkdown/, "the file viewer no longer uses the transcript-only renderSafeMarkdown path (UIX-078)");
  // The markdown-it bundle may be unavailable; fall back to inert source behind a visible notice — never silently.
  assert.match(source, /if \(html === undefined\) \{\s*rendered\.replaceChildren\(previewNotice\(uiText\.fileViewer\.previewFailed\), sourcePre\(content\)\)/);
  // UIX-077: the HTML view loads the saved file by URI in an isolated sandboxed frame with the exact
  // sandbox tokens, lazy loading, and no referrer — never srcdoc for files.
  assert.match(source, /frame\.setAttribute\("sandbox", "allow-scripts allow-same-origin allow-popups"\)/);
  assert.match(source, /frame\.src = `\$\{this\.previewUri\}\$\{separator\}kaizenPreview=\$\{this\.previewGeneration\}`/);
  assert.match(source, /frame\.loading = "lazy"/);
  assert.match(source, /frame\.referrerPolicy = "no-referrer"/);
  assert.doesNotMatch(source, /frame\.srcdoc/, "the file viewer never uses srcdoc; it frames the saved file by URI (UIX-077)");
  assert.doesNotMatch(source, /createSafeHtmlPreviewDocument/, "the srcdoc sanitize path is a reply-only concern (UIX-060/062)");
  // Absent previewUri falls back to inert source behind a visible notice — never silently.
  assert.match(source, /this\.previewUri === undefined\) return \[previewNotice\(uiText\.fileViewer\.previewUnavailable\), sourcePre\(this\.loadedContent \?\? ""\)\]/);
  // The Markdown view keeps a file-sized source-fallback cap (4 MiB, not the reply-preview cap).
  assert.match(source, /const MAX_FILE_PREVIEW_CHARS = 4 \* 1024 \* 1024/);
  assert.match(source, /content\.length > MAX_FILE_PREVIEW_CHARS\) \{\s*rendered\.replaceChildren\(previewNotice\(uiText\.fileViewer\.previewTooLarge\), sourcePre\(content\)\)/);
  // UIX-077: the disk truth is reloaded (generation bump) on each fileContent so a post-Save write shows.
  assert.match(source, /this\.previewGeneration \+= 1/);
  assert.match(source, /this\.previewUri = message\.previewUri/);
  assert.match(source, /this\.previewBaseUri = message\.previewBaseUri/);
  assert.match(source, /this\.loadedContent !== undefined && this\.elements\.edit\.value !== this\.loadedContent/);
  // The open-in-editor control is icon-only and never a view mode.
  const controls = shellRendererSource();
  assert.match(controls, /item\.kind === "file"[\s\S]*this\.onViewFile\(item\.sourcePath, item\.label\)/);
  const main = read("src", "webview", "main.ts");
  assert.match(main, /message\.type === "fileContent" \|\| message\.type === "fileError"/);
  assert.match(main, /fileViewer\.bind\(\)/);
  // UIX-076: the trailing menu action in both selectors posts the native-picker request, and the host-chosen file opens the viewer.
  assert.match(source, /openFile\.addEventListener\("click", \(\) => \{ picker\.open = false; this\.post\(\{ type: "openFilePicker" \}\); \}\)/);
  assert.match(main, /message\.type === "openFileInViewer"[\s\S]*fileViewer\.open\(message\.sourcePath, message\.label\)/);
});

test("view menus support full keyboard navigation with managed focus across every entry (UIX-067)", () => {
  const menu = read("src", "webview", "menuKeyboard.ts");
  // Managed focus opens on the first entry and roves with arrows, Home, End; Enter/Space activate; Escape closes to the toggle.
  assert.match(menu, /querySelectorAll<HTMLElement>\('\[role="menuitemradio"\],\[role="menuitem"\]'\)/);
  assert.match(menu, /if \(picker\.open\) focusAt\(entries\(\), 0\)/);
  for (const key of ["ArrowDown", "ArrowUp", "Home", "End", "Enter", "Escape"]) {
    assert.match(menu, new RegExp(`case "${key}":`), `viewMenu keyboard handling must cover ${key}`);
  }
  assert.match(menu, /case " ":/, "viewMenu keyboard handling must cover Space");
  assert.match(menu, /\(document\.activeElement as HTMLElement \| null\)\?\.click\(\)/);
  assert.match(menu, /picker\.open = false;\s*toggle\.focus\(\)/);
});

test("host routes file viewer messages and reads, writes, and opens strictly inside the workspace", () => {
  const renderer = read("src", "chatRenderer.ts");
  const panel = read("src", "chatPanel.ts");
  const manager = read("src", "chatPanelManager.ts");
  assert.match(renderer, /message\.type === "openFile"[\s\S]*actions\.openFile\(message\.sourcePath\)/);
  assert.match(renderer, /message\.type === "saveFile"[\s\S]*actions\.saveFile\(message\.sourcePath, message\.content\)/);
  assert.match(renderer, /message\.type === "openInEditor"[\s\S]*actions\.openInEditor\(message\.sourcePath\)/);
  assert.match(panel, /const relative = path\.relative\(workspaceRoot, resolved\)/);
  assert.match(panel, /relative === "" \|\| relative\.startsWith\("\.\."\) \|\| path\.isAbsolute\(relative\)/);
  assert.match(panel, /vscode\.workspace\.fs\.readFile\(uri\)/);
  assert.match(panel, /vscode\.workspace\.fs\.writeFile\(uri, Buffer\.from\(content, "utf-8"\)\)/);
  assert.match(panel, /vscode\.window\.showTextDocument\(uri, \{ preview: false \}\)/);
  // UIX-077 (amended): fileContent carries the loopback previewUri/previewBaseUri the manager resolves via the preview service.
  assert.match(manager, /renderer\.postMessage\(\{ type: "fileContent", sourcePath, label, content, \.\.\.preview \}\)/);
  assert.match(manager, /const preview = await this\.previewLocation\(sourcePath\)/);
  assert.match(manager, /return await this\.dependencies\.previewUrls\(sourcePath\)/);
  assert.match(manager, /renderer\.postMessage\(\{ type: "fileError", sourcePath, message: errorMessage\(error\) \}\)/);
  assert.match(panel, /content: Buffer\.from\(bytes\)\.toString\("utf-8"\), fsPath: uri\.fsPath/);
  // UIX-077 (amended): the loopback preview service is started lazily and confines resolution to the workspace root.
  assert.match(panel, /this\.previewServer = new PreviewServer\(\{ workspaceRoot \}\)/);
  assert.match(panel, /await this\.previewServer\.start\(\)/);
  assert.match(panel, /const previewUri = this\.previewServer\.urlFor\(relative\)/);
  // The renderer no longer derives webview URIs from an absolute path; the loopback origin is its own frame origin.
  assert.doesNotMatch(renderer, /previewFsPath/);
  assert.doesNotMatch(renderer, /asWebviewUri\(fileUri\)/);
  // UIX-076: the picker action routes to a native workspace-scoped single-file dialog and presents the chosen file in the viewer.
  assert.match(renderer, /message\.type === "openFilePicker"[\s\S]*actions\.openFilePicker\(\)/);
  assert.match(manager, /renderer\.postMessage\(\{ type: "openFileInViewer", sourcePath: picked\.sourcePath, label: picked\.label \}\)/);
  assert.match(panel, /const pickFileForViewer = async \(\)[\s\S]*vscode\.window\.showOpenDialog\(\{[\s\S]*canSelectFiles: true,[\s\S]*canSelectFolders: false,[\s\S]*canSelectMany: false,[\s\S]*defaultUri: vscode\.Uri\.file\(workspaceRoot\)/);
  assert.match(panel, /const pickFileForViewer = async \(\)[\s\S]*if \(!uri\) return undefined/);
});

test("HTML preview extraction accepts explicit HTML only", () => {
  assert.equal(extractHtmlPreview("before\n```html\n<section>safe</section>\n```\nafter"), "<section>safe</section>");
  assert.equal(extractHtmlPreview("<!DOCTYPE html><html><body>safe</body></html>"), "<!DOCTYPE html><html><body>safe</body></html>");
  assert.equal(extractHtmlPreview("<table><tr><td>safe</td></tr></table>"), "<table><tr><td>safe</td></tr></table>");
  assert.equal(extractHtmlPreview("ordinary **Markdown**"), undefined);
  assert.equal(extractHtmlPreview("```html\n<div>unclosed"), undefined);
});

test("HTML preview policy rejects active elements, foreign content, controls, and mixed-case active attributes", () => {
  const htmlNamespace = "http://www.w3.org/1999/xhtml";
  for (const tag of ["script", "noscript", "template", "iframe", "fencedframe", "webview", "meta", "base", "link", "img", "audio", "video", "object", "embed", "input", "textarea", "select"]) {
    assert.equal(previewElementDisposition(htmlNamespace, tag.toUpperCase()), "remove", `${tag} must be removed`);
  }
  for (const tag of ["form", "button", "fieldset", "label", "dialog"]) {
    assert.equal(previewElementDisposition(htmlNamespace, tag.toUpperCase()), "unwrap", `${tag} must lose interactive semantics`);
  }
  assert.equal(previewElementDisposition("http://www.w3.org/2000/svg", "svg"), "remove");
  assert.equal(previewElementDisposition("http://www.w3.org/1998/Math/MathML", "math"), "remove");
  for (const [name, value] of [["OnErRoR", "run()"], ["HREF", "javascript:run()"], ["SRC", "https://example.test/x"], ["srcdoc", "<script>run()</script>"], ["formAction", "https://example.test"], ["XLINK:HREF", "data:x"]]) {
    assert.equal(previewAttributeBlocked(name, value), true, `${name} must be blocked`);
  }
  assert.equal(previewAttributeBlocked("class", "card"), false);
  assert.equal(previewAttributeBlocked("style", "color: rebeccapurple"), false);
});

test("HTML preview policy rejects direct, commented, escaped, and inline CSS resource syntax", () => {
  for (const css of [
    "@import 'https://example.test/x.css';",
    "@im/**/port 'https://example.test/x.css';",
    "@\\69mport 'https://example.test/x.css';",
    "background: u/**/rl(https://example.test/x)",
    "background: u\\72l(https://example.test/x)",
    "background: u" + "\\" + "\n" + "rl(https://example.test/x)",
    "background: u" + "\\" + "\r\n" + "rl(https://example.test/x)",
    "background: u" + "\\" + "\f" + "rl(https://example.test/x)",
    "background: u" + "\\" + "\n" + "r" + "\\" + "\r\n" + "l(https://example.test/x)",
    "background: image-set(url(https://example.test/x) 1x)",
    "behavior: url(legacy.htc)",
    "width: expression(run())",
    "@font-face { src: local(secret); }",
  ]) {
    assert.equal(cssCanLoadResource(css), true, css);
  }
  assert.equal(cssCanLoadResource(".card { display: grid; color: CanvasText; }"), false);
});

test("the raw editor and source views wrap long lines non-destructively by default", () => {
  const css = readChatCss();
  // pre-wrap is visual only: Save writes the exact loaded bytes, so wrapping is non-destructive.
  assert.match(css, /\.file-viewer-edit,\s*\.file-viewer-source\s*\{[^}]*white-space:\s*pre-wrap/s);
  assert.match(css, /\.file-viewer-edit,\s*\.file-viewer-source\s*\{[^}]*overflow-wrap:\s*break-word/s);
  assert.doesNotMatch(css, /\.file-viewer-edit,\s*\.file-viewer-source\s*\{[^}]*white-space:\s*pre;/s, "raw views must not force single-line rendering");
});

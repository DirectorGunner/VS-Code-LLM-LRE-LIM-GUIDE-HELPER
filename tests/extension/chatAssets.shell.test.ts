/** Chat-asset contract tests: panel shell, runtime start/stop, settings, and the static chat body; run-tests.mjs pins cwd to extension/ before resolving production assets. */
import assert from "node:assert/strict";
import { test } from "node:test";

import { extensionSource, read, readChatCss, webviewSource } from "./chatAssetsHelpers";

test("chat remains editor-panel-only and all three sidebar trees are unchanged", () => {
  const pkg = JSON.parse(read("package.json")) as {
    contributes: { views: Record<string, Array<{ id: string }>>; commands: Array<{ command: string }> };
  };
  assert.deepEqual(pkg.contributes.views.kaizen.map((entry) => entry.id), [
    "kaizenApprovals",
    "kaizenSessions",
    "kaizenFleet",
  ]);
  assert.ok(pkg.contributes.commands.some((entry) => entry.command === "kaizen.openChat"));
  assert.ok(!pkg.contributes.commands.some((entry) => entry.command === "kaizen.popOutChat"));
  const extension = extensionSource();
  assert.match(extension, /registerCommand\("kaizen\.openChat", \(\) => panels\.openOrFocus\(\)/);
  assert.doesNotMatch(extension, /registerWebviewViewProvider/);
  assert.doesNotMatch(read("src", "chatPanel.ts"), /static current|Reveal-if-open \(singleton\)/);
});

test("UIX-021: runtime start proves readiness then ensures the engine and discovers with no manual Discover", () => {
  const extension = extensionSource();
  // The start command waits for endpoint readiness (bounded), then triggers the capability-refresh path:
  // ensure the on-demand engine (UIX-004) and discover on the active chat, falling back to a plain refresh.
  assert.match(extension, /waitForLocalRuntimeReady\(profile, \{ signal: controller\.signal, terminal: started!?\s*\.terminal \}\)/);
  const runtimeStart = read("src", "runtimeStartCommand.ts");
  assert.match(runtimeStart, /const ensured = await ports\.ensureEngine\(\);/);
  assert.match(extension, /const discovered = await panels\.discoverActiveCapabilities\(\);/);
  // fix glue-shutdown / PART A #3: with NO open chat, discoverActiveCapabilities no-ops, so the start glue
  // drives the daemon DIRECTLY with a forced refresh so the snapshot updates and the next-opened panel hydrates it.
  assert.match(extension, /if \(!discovered\) \{[\s\S]*?sessionRequest\("session\/capabilities", \{ refresh: true, force: true \}, 210_000\)/);
  // The manager probes through the active chat once, then rehydrates inactive chats from shared state.
  const manager = read("src", "chatPanelManager.ts");
  assert.match(manager, /async discoverActiveCapabilities\(\): Promise<boolean> \{[\s\S]*?handle\(\{ type: "discoverEngine" \}\)[\s\S]*?reloadCapabilitiesFromSharedRuntime\(\)/);
  assert.match(runtimeStart, /ports\.runtimeActivity\(profile\.platform, "starting"\)/);
});

test("UIX-021: a running local runtime exposes a Stop action that disposes its terminal and refreshes", () => {
  const pkg = JSON.parse(read("package.json")) as {
    contributes: { commands: Array<{ command: string }>; menus: { "view/item/context": Array<{ command: string; when: string; group?: string }> } };
  };
  // The Stop command is contributed exactly for the Stop action (menus + command; UIX-021).
  assert.ok(pkg.contributes.commands.some((entry) => entry.command === "kaizen.stopLocalRuntime"), "kaizen.stopLocalRuntime is contributed");
  const stopMenus = pkg.contributes.menus["view/item/context"].filter((entry) => entry.command === "kaizen.stopLocalRuntime");
  assert.ok(stopMenus.length >= 1, "the Stop action is an inline runtime-row menu");
  for (const menu of stopMenus) {
    assert.match(menu.when, /view == kaizenFleet && viewItem == local-runtime-(running|stop)/);
    assert.equal(menu.group, "inline");
  }
  // The command disposes the platform's live terminal (kills its process tree) then refreshes tree + capabilities.
  const extension = extensionSource();
  assert.match(extension, /registerCommand\("kaizen\.stopLocalRuntime", async \(target\?: unknown\) => \{/);
  assert.match(extension, /transitionLocalRuntimeActivity\(platform, "stopping"\);/);
  assert.match(extension, /const disposed = disposeLocalRuntimeTerminal\(vscode\.window, platform\);/);
  assert.match(extension, /syncRuntimeRunning\(\);\s*fleet\.refresh\(\);\s*transitionLocalRuntimeActivity\(platform, "stopped"\);\s*void vscode\.window\.showInformationMessage\(LOCAL_RUNTIME_UI\.stopped\(disposed\)\);/);
  assert.match(extension, /await panels\.refreshActiveCapabilities\(\);/);
  // Row state derives from live terminals via the runtime naming, tracked in the poll-owned store.
  assert.match(extension, /store\.runtimeRunning = \{\s*ollama: runtimeRunState\(isLocalRuntimeRunning\(vscode\.window, "ollama"\)/);
});

test("UIX-019/020: the settings schema contributes the language pack and per-scope contextLimits", () => {
  const pkg = JSON.parse(read("package.json")) as {
    contributes: { configuration: { properties: Record<string, Record<string, unknown>> } };
  };
  const properties = pkg.contributes.configuration.properties;

  // UIX-019: kaizen.language is a string enum defaulting to English; only "en" ships today.
  const language = properties["kaizen.language"] as { type: string; enum: string[]; default: string; description: string };
  assert.ok(language, "kaizen.language is contributed");
  assert.equal(language.type, "string");
  assert.deepEqual(language.enum, ["en"], "only English ships in the enum today");
  assert.equal(language.default, "en");
  assert.match(language.description, /language pack/i);

  // UIX-020: kaizen.contextLimits is an object map with per-scope {maxFiles>=1, maxTotalBytes>=1} entries.
  const limits = properties["kaizen.contextLimits"] as {
    type: string;
    default: Record<string, unknown>;
    additionalProperties: { type: string; properties: Record<string, { type: string; minimum: number }>; additionalProperties: boolean };
    description: string;
  };
  assert.ok(limits, "kaizen.contextLimits is contributed");
  assert.equal(limits.type, "object");
  assert.deepEqual(limits.default, {}, "empty by default");
  const entry = limits.additionalProperties;
  assert.equal(entry.type, "object");
  assert.equal(entry.properties.maxFiles.type, "integer");
  assert.equal(entry.properties.maxFiles.minimum, 1);
  assert.equal(entry.properties.maxTotalBytes.type, "integer");
  assert.equal(entry.properties.maxTotalBytes.minimum, 1);
  assert.equal(entry.additionalProperties, false, "unknown limit fields are rejected");
  // The documented key shapes cover all six scope levels.
  for (const shape of ["default", "<service>", "<service>/<model>", "profile:<profileId>", "profile:<profileId>/<service>", "profile:<profileId>/<service>/<model>"]) {
    assert.ok(limits.description.includes(shape), `documents the ${shape} key shape`);
  }
});

test("same-version developer reinstall forces the freshly packaged VSIX", () => {
  const readme = read("README.md");
  assert.match(readme, /code --install-extension kaizen-controller-0\.1\.0\.vsix --force/);
  assert.equal((readme.match(/code --install-extension/g) ?? []).length, 2);
});

test("native welcome/chat body is accessible, scriptless, styleless, and has no side card pane", () => {
  const html = read("media", "webview", "chat.html");
  for (const id of [
    "welcome", "chatScreen", "transcript", "provider", "model", "permission", "effort", "auth",
    "maxTurns", "maxTurnsField", "runtimeStatus",
    "overflow", "queueChips", "lossWarning", "prompt", "send", "turnStop", "discoverProviders",
    "statusStrip", "statusStripText", "statusStripElapsed",
    "historyScreen", "historyList", "historyDriven", "historyObserved", "historyRatingAll", "historyRatingUnrated", "historyRatingPoor", "historyRatingAcceptable", "historyRatingExcellent", "historyErrorsAll", "historyErrorsOnly", "contextChips", "contextActions",
    "fileSelection", "fileSelectionToggle", "fileSelectionActive", "fileSelectionMenu", "mentionResults", "continuationBanner", "workflowDiscoverRoot",
    "viewPicker", "viewToggle", "viewActive", "viewMenu", "viewMarkdown", "viewHtml", "viewSource", "viewOpenFile", "viewAnnouncement", "threadInfo", "threadId", "threadCopy", "threadRatingPoor", "threadRatingAcceptable", "threadRatingExcellent", "threadRatingClear", "threadRatingStatus", "pruneConversation",
    "fileViewer", "fileViewerTitle", "fileViewerOpenInEditor", "fileViewerClose", "fileViewerPicker", "fileViewerToggle", "fileViewerActive", "fileViewerMenu", "fileViewSource", "fileViewMarkdown", "fileViewHtml", "fileViewerOpenFile", "fileViewerRendered", "fileViewerRaw", "fileViewerEdit", "fileViewerSave", "fileViewerUndo", "fileViewerStatus",
  ]) {
    assert.match(html, new RegExp(`id=["']${id}["']`), `missing #${id}`);
  }
  assert.doesNotMatch(html, /<script\b|<style\b/i);
  assert.doesNotMatch(html, /\sstyle=|\son[a-z]+=/i);
  assert.doesNotMatch(html, /id=["'](?:cards|approvals|side)["']/i);
  // UIX-009: no separate turn-activity row exists; the strip is the sole turn-progress surface.
  assert.doesNotMatch(html, /id=["'](?:turnActivity|turnActivityText|turnActivityElapsed)["']/i, "the turn-activity row is removed");
  assert.match(html, /id="transcript"[^>]*role="log"[^>]*tabindex="0"/i);
  assert.match(html, /<label[^>]*for="prompt"/i);
  assert.match(html, /id="discoverProviders"[^>]*>Detect Services</);
  assert.match(html, /The Kaizen engine starts automatically when you send a message\. Multi-machine daemon controls live in Fleet &amp; Engines\./);
  assert.doesNotMatch(html, /Start Daemon in Visible Terminal|Stop Daemon|id="startDaemon"|id="stopDaemon"/);
  assert.match(html, /<h1 id="welcomeTitle">Agent Kaizen<\/h1>/);
  assert.match(html, /<h2 id="historyTitle">Conversation history<\/h2>/);
  assert.equal((html.match(/<h1\b/gi) ?? []).length, 1, "the static template has one document-level heading");
});

test("static chat controls expose descriptive tooltips and accessible names", () => {
  const html = read("media", "webview", "chat.html");
  const controls = [...html.matchAll(/<(button|select|input|textarea|summary)\b([^>]*)>/gi)];
  assert.ok(controls.length > 30, "expected the complete chat control surface");
  for (const [, tag, attributes] of controls) {
    const id = /\bid="([^"]+)"/.exec(attributes)?.[1] ?? tag;
    assert.match(attributes, /\btitle="[^"]+"/, `${id} needs a descriptive tooltip`);
    assert.match(attributes, /\baria-label="[^"]+"/, `${id} needs an accessible name`);
  }
});

test("bound header identity is one compact copy button and status remains nonvisual", () => {
  const html = read("media", "webview", "chat.html");
  const css = readChatCss();
  assert.match(html, /class="brand"[^>]*aria-label="Agent Kaizen chat"[\s\S]*?<span>Agent Kaizen<\/span>[\s\S]*?id="threadInfo"[\s\S]*?id="threadCopy"[^>]*>ID<\/button>[\s\S]*?id="threadId" class="sr-only"[\s\S]*?id="status" class="status sr-only"/);
  assert.doesNotMatch(html, />Thread ID<\/span>[\s\S]*id="threadCopy"[^>]*>Copy<\/button>/);
  assert.match(css, /\.brand\s*\{[^}]*flex:\s*0 0 auto[^}]*white-space:\s*nowrap/);
});

test("UIX-009: the status strip is the sole turn-progress surface with immediate feedback and truthful states", () => {
  const html = read("media", "webview", "chat.html");
  const css = readChatCss();
  const main = webviewSource();
  const text = read("src", "webview", "uiText.ts");
  // The separate turn-activity row and its CSS are gone; the strip absorbs its duties.
  assert.doesNotMatch(html, /id="turnActivity"/);
  assert.doesNotMatch(css, /\.turn-activity\b/);
  // Submit gives immediate feedback in the strip (not a removed turn-activity row) and starts elapsed at 0s.
  assert.match(main, /statusStripText\.textContent = uiText\.turnActivity\.submitting/);
  assert.match(main, /statusStripElapsed\.textContent = uiText\.turnActivity\.elapsed\("0s"\)/);
  // The running condition and the reconnecting condition still drive the (now strip-borne) states.
  assert.match(main, /submittedPromptPending\(\) \|\| next\.pendingPrompt \|\| conversation\?\.state === "running"/);
  assert.match(main, /next\?\.banner\?\.code === "DAEMON_UNREACHABLE"/);
  assert.match(text, /working: "Agent Kaizen is working on your request/);
  assert.match(text, /reconnecting: "Connection lost; this run may still be working/);
});

test("top-right conversation view control shows only the active mode until its accessible menu opens", () => {
  const html = read("media", "webview", "chat.html");
  const main = webviewSource();
  const picker = /<details id="viewPicker"[\s\S]*?<\/details>/.exec(html)?.[0] ?? "";
  assert.ok(picker, "missing top-right conversation view control");
  assert.match(picker, /<summary id="viewToggle"[^>]*aria-haspopup="menu"[^>]*aria-controls="viewMenu"[^>]*aria-expanded="false"[\s\S]*id="viewActive">MD<\/span>/);
  assert.match(picker, /id="viewMenu"[^>]*role="menu"[^>]*aria-label="Conversation message views"/);
  assert.match(picker, /role="menuitemradio"[^>]*data-message-view="source"[^>]*aria-checked="false"[\s\S]*role="menuitemradio"[^>]*data-message-view="markdown"[^>]*aria-checked="true"[\s\S]*role="menuitemradio"[^>]*data-message-view="html"[^>]*aria-checked="false"/);
  assert.doesNotMatch(picker, /View:/);
  // UIX-067/UIX-076: exactly three menuitemradio mode entries, one separator, then one trailing Open file menuitem action.
  assert.equal((picker.match(/role="menuitemradio"/g) ?? []).length, 3, "the conversation menu offers exactly three mode entries");
  assert.match(picker, /role="menuitemradio"[^>]*data-message-view="html"[\s\S]*<div class="view-menu-separator" role="separator"><\/div>\s*<button id="viewOpenFile"[^>]*role="menuitem"[^>]*>Open file/);
  const conversationAction = /<button id="viewOpenFile"[^>]*>/.exec(picker)?.[0] ?? "";
  assert.doesNotMatch(conversationAction, /role="menuitemradio"|aria-checked|data-message-view/, "the Open file action is a plain menuitem, never a checked mode entry");
  assert.match(conversationAction, /title="Open a workspace file in the file viewer"/);
  assert.match(conversationAction, /aria-label="Open a workspace file in the file viewer"/);
  assert.match(main, /viewOpenFile\.addEventListener\("click", \(\) => \{ viewPicker\.open = false; post\(\{ type: "openFilePicker" \}\); \}\)/);
  assert.match(main, /bindViewMenuKeyboard\(viewPicker, viewToggle, viewMenu\)/);
  assert.match(html, /id="viewPicker"[\s\S]*id="notificationCenter"[\s\S]*id="overflow"/, "view control belongs with the top-right header actions");
  assert.match(main, /type MessageViewMode = "markdown" \| "html" \| "source"/);
  assert.match(main, /let messageViewMode: MessageViewMode = "markdown"/);
  assert.match(main, /viewActive\.textContent = uiText\.viewLabels\[timelineViewMode\(\)\]/);
  assert.match(main, /button\.setAttribute\("aria-checked", String\(candidate === timelineViewMode\(\)\)\)/);
  assert.match(main, /viewPicker\.open = false/);
  assert.doesNotMatch(main, /viewPicker\.addEventListener\("keydown"/, "menu keyboard navigation moved into the shared bindViewMenuKeyboard component");
  assert.equal((main.match(/\.setState\(/g) ?? []).length, 1, "view mode remains panel-local and message text is never persisted");
});

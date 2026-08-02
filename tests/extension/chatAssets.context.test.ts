/** Chat-asset contract tests: File Selection context and relocated wording; run-tests.mjs pins cwd to extension/ before resolving production assets. */
import assert from "node:assert/strict";
import * as path from "node:path";
import { test } from "node:test";
import * as vm from "node:vm";

import { read, sandboxableShellRenderer, shellRendererSource } from "./chatAssetsHelpers";

test("the composer file context is one compact Files control with an always-open action dropdown", () => {
  const html = read("media", "webview", "chat.html");
  const actions = /<div id="contextActions"[\s\S]*?<button id="addImage"[\s\S]*?<\/button>\s*<\/div>/.exec(html)?.[0] ?? "";
  assert.ok(actions, "missing context actions block");
  // #addImage stays as-is; the two old add buttons are replaced by the single File Selection control.
  assert.match(actions, /id="addImage"/);
  assert.doesNotMatch(actions, /id="addFile"|id="addSelection"/);
  const control = /<details id="fileSelection"[\s\S]*?<\/details>/.exec(actions)?.[0] ?? "";
  assert.ok(control, "missing single File Selection control");
  // Reuses the shared view-picker/menu pattern with the fixed compact label.
  assert.match(control, /class="view-picker file-selection"/);
  assert.match(control, /<summary id="fileSelectionToggle"[^>]*aria-haspopup="menu"[^>]*aria-controls="fileSelectionMenu"[^>]*aria-expanded="false"[\s\S]*id="fileSelectionActive">Files<\/span>/);
  assert.match(control, /id="fileSelectionMenu"[^>]*role="menu"[^>]*aria-label="Staged file context"/);
  // The bound keyboard component always opens the menu; even an empty list exposes native add actions there.
  const shell = shellRendererSource();
  assert.match(shell, /bindViewMenuKeyboard\(fileSelection, fileSelectionToggle, fileSelectionMenu\)/);
  assert.doesNotMatch(shell, /stagedContextCount\(\) === 0[\s\S]*this\.post\(\{ type: "addFile" \}\)/);
  assert.match(shell, /text\.selectMore[\s\S]*this\.post\(\{ type: "addFile" \}\)/);
  assert.match(shell, /text\.addSelection[\s\S]*this\.post\(\{ type: "addSelection" \}\)/);
  // The fixed closed label and the cap notice live in the text map (UIX-083/016).
  const text = read("src", "webview", "uiText.ts");
  assert.match(text, /idle: "Files"/);
  assert.match(text, /staged: \(_count: number\): string => "Files"/);
  assert.match(text, /external files are imported as workspace copies/);
  // UIX-020: the cap notice keeps the owner's base wording and appends the applied numbers when the host resolves them.
  assert.match(text, /capNotice: \(applied\?:[\s\S]*?`Max files selected for selected model/);
});

test("UIX-016: the File Selection dropdown lists staged rows with remove, icon, name, tokens, tooltip, and cap/select-more", () => {
  class FakeElement {
    readonly children: FakeElement[] = [];
    readonly dataset: Record<string, string> = {};
    readonly attributes: Record<string, string> = {};
    readonly listeners = new Map<string, Array<(event?: unknown) => void>>();
    className = "";
    textContent = "";
    title = "";
    value = "";
    hidden = false;
    disabled = false;
    open = false;
    scrollHeight = 0;
    scrollTop = 0;
    clientHeight = 0;
    append(...nodes: FakeElement[]): void { this.children.push(...nodes); }
    replaceChildren(...nodes: FakeElement[]): void { this.children.splice(0, this.children.length, ...nodes); }
    addEventListener(type: string, listener: (event?: unknown) => void): void { this.listeners.set(type, [...(this.listeners.get(type) ?? []), listener]); }
    dispatch(type: string, event?: unknown): void { for (const listener of this.listeners.get(type) ?? []) listener(event); }
    click(): void { this.dispatch("click"); }
    setAttribute(name: string, value: string): void { this.attributes[name] = value; if (name.startsWith("data-")) this.dataset[name.slice(5)] = value; }
    removeAttribute(name: string): void { delete this.attributes[name]; }
    focus(): void {}
    querySelector(): null { return null; }
    closest(): null { return null; }
  }
  const document = {
    createElement: () => new FakeElement(),
    createTextNode: (text: string) => { const node = new FakeElement(); node.textContent = text; return node; },
  };
  const controls = read("out", "webview", "profileControls.js").replace(/^import .*;$/gm, "").replace(/^export /gm, "");
  const shell = sandboxableShellRenderer();
  const collaborators = `
const composerPlaceholder = () => "Message the agent";
const conversationVisibility = () => ({ welcome: false, chat: true, composer: true });
const historyNotes = () => [];
const historySummary = () => "";
const historyMatches = () => true;
const historyAttribution = (value) => ({ display: value.provider, authority: value.provider });
const claudeProfileUsable = profileUsable;
const bindViewMenuKeyboard = () => undefined;
const fileTypeGlyph = (name) => { const dot = name.lastIndexOf("."); return dot > 0 ? name.slice(dot + 1).toUpperCase().slice(0, 2) : "F"; };
const uiText = {
  fileViewer: { open: (label) => "View " + label },
  contextChips: { remove: (label) => "Remove " + label, kindFile: "file", kindSelection: "selection" },
  imageChips: { remove: (label) => "Remove " + label, label: (label, size) => label + " (" + size + ")" },
  provider: { localPrefix: "Local:", localLabel: (label) => "Local: " + label, llamaCpp: "llama.cpp" },
  turnStop: { stop: "s", requested: "r", stopping: "g", disabled: "d" },
  fileSelection: {
    idle: "Files", staged: () => "Files",
    idleTitle: "idle-title", stagedTitle: (count) => count + " files staged",
    deniedObserve: "File selection is unavailable in Observe mode",
    deniedPending: "File selection is unavailable while a turn is pending",
    deniedUnsupported: "The selected provider does not support governed file context",
    selectMore: "Select more files…", selectMoreTitle: "select-more-title",
    addSelection: "Add editor selection", addSelectionTitle: "add-selection-title",
    remove: (label) => "Remove " + label,
    capNotice: (applied) => "Max files selected for selected model" + (applied ? " (" + applied.maxFiles + " files / " + applied.maxTotalKib + " KB for " + applied.scope + ")" : ""),
    tokens: (count) => "~" + count + " tokens", tokensUnknown: "size pending",
    tooltip: (path, size, modified, importedFrom) => (importedFrom ? "Imported from " + importedFrom + " · workspace copy " : "") + path + " · " + size + (modified ? " · " + (importedFrom ? "source modified" : "modified") + " " + modified : ""),
  },
  copyThreadTitle: () => "", copyThreadUnavailable: "", pruneUnavailable: "", pruneRunning: "", pruneActiveTitle: "",
};
const resolveTextPack = () => uiText;
`;
  const posted: unknown[] = [];
  const sandbox: Record<string, unknown> = {
    document,
    navigator: { clipboard: { writeText: () => Promise.resolve() } },
    setTimeout,
    window: { setTimeout },
  };
  vm.runInNewContext(controls + collaborators + shell + "\nglobalThis.ShellRendererForTest = ShellRenderer;\n", sandbox, { filename: "out/webview/shellRenderer.js" });
  const ShellRendererForTest = sandbox.ShellRendererForTest as new (elements: unknown, post: (message: unknown) => void) => { render(snapshot: unknown, pending: boolean): void };
  const element = (): FakeElement => new FakeElement();
  const fileSelection = element();
  const fileSelectionToggle = element();
  const fileSelectionActive = element();
  const fileSelectionMenu = element();
  const elements = {
    welcome: element(), chatScreen: element(), historyScreen: element(), historyList: element(), historyMeta: element(), historyDriven: element(), historyObserved: element(),
    historyRatingButtons: { all: element(), unrated: element(), poor: element(), acceptable: element(), excellent: element() },
    historyErrorButtons: { all: element(), errors: element() },
    workflowScreen: element(), auditScreen: element(), warnings: element(), rootStatus: element(), runtimeStatus: element(), banner: element(), continuationBanner: element(),
    lossWarning: element(), status: element(), threadInfo: element(), threadId: element(), threadCopy: element(), threadRatingButtons: { poor: element(), acceptable: element(), excellent: element() }, threadRatingClear: element(), threadRatingStatus: element(), pruneConversation: element(), overflow: element(), queueChips: element(), contextChips: element(), imageChips: element(), contextActions: element(), mentionResults: element(),
    prompt: element(), send: element(), turnStop: element(), newConversation: element(),
    fileSelection, fileSelectionToggle, fileSelectionActive, fileSelectionMenu, fileSelectionAnnouncement: element(), addImage: element(),
    discoverProviders: element(), kill: element(), composer: element(),
  };
  const capability = {
    id: "local_llm", label: "Local", drivable: true, availability: { state: "available" },
    models: [{ id: "m", label: "m", reasoning_efforts: [] }],
    platforms: [{
      id: "ollama", label: "Ollama", protocol: "ollama", availability: { state: "available" },
      models: [{ id: "m", label: "m", reasoning_efforts: [] }],
    }],
    default_platform: "ollama", auth_modes: ["none"], permission_modes: ["plan"], warnings: [],
    features: { governed_context: true, image_attachments: false }, workflowCapabilities: {},
  };
  const base = {
    root: { available: true, source: "seeded", kaizenRoot: "D:\\workspace" }, connection: { state: "connected", changedAt: 1 }, view: { screen: "chat" },
    capabilities: [capability], selectedEngine: "local_llm", selectedProfile: { platform: "ollama", model: "m", permission_mode: "plan", auth_mode: "none" }, selectorsLocked: false,
    conversation: null, followUpQueue: { items: [], paused: false }, imageChips: [], history: { entries: [], truncated: false }, pendingPrompt: false,
    turnStop: { state: "idle", enabled: false },
  };
  const renderer = new ShellRendererForTest(elements, (message) => posted.push(message));

  // Nothing staged: fixed label and an action menu; opening the dropdown itself never opens a dialog.
  renderer.render({ ...base, contextChips: [], contextAtCap: false }, false);
  assert.equal(fileSelectionActive.textContent, "Files");
  const emptySelectMore = fileSelectionMenu.children.find((child) => child.className === "file-selection-action" && child.title === "select-more-title");
  const emptyAddSelection = fileSelectionMenu.children.find((child) => child.className === "file-selection-action" && child.textContent === "Add editor selection");
  assert.ok(emptySelectMore && emptyAddSelection, "the empty dropdown exposes add-file and add-selection actions");
  fileSelectionToggle.dispatch("click", { preventDefault: () => undefined });
  assert.deepEqual(posted, [], "opening the empty dropdown does not bypass its menu");
  emptySelectMore?.click();
  assert.deepEqual(JSON.parse(JSON.stringify(posted.at(-1))), { type: "addFile" }, "the explicit menu action opens the native dialog");

  // Two staged items below the cap: the label stays compact; count moves to title/aria and the menu.
  posted.length = 0;
  const chips = [
    { id: "c1", kind: "file", label: "app.ts", sourcePath: "src/app.ts", bytes: 2048, tokensEstimate: 512, absolutePath: "D:\\ws\\src\\app.ts", importedFrom: "E:\\user-files\\app.ts", modifiedAt: 1_700_000_000_000 },
    { id: "c2", kind: "selection", label: "notes.md:1-10", sourcePath: "notes.md", bytes: 40, tokensEstimate: 10, absolutePath: "D:\\ws\\notes.md" },
  ];
  renderer.render({ ...base, contextChips: chips, contextAtCap: false }, false);
  assert.equal(fileSelectionActive.textContent, "Files");
  assert.equal(fileSelectionToggle.title, "2 files staged");
  const rows = fileSelectionMenu.children.filter((child) => child.className === "file-selection-row");
  assert.equal(rows.length, 2, "one dropdown row per staged item");
  const firstRow = rows[0];
  const remove = firstRow.children.find((child) => child.className === "file-selection-remove");
  const icon = firstRow.children.find((child) => child.className === "file-selection-icon");
  const name = firstRow.children.find((child) => child.className === "file-selection-name");
  const tokens = firstRow.children.find((child) => child.className === "file-selection-tokens");
  assert.ok(remove && icon && name && tokens, "row order is [remove][icon][name][tokens]");
  assert.equal(name?.textContent, "app.ts");
  assert.equal(tokens?.textContent, "~512 tokens");
  assert.equal(icon?.textContent, "TS", "the icon derives from the filename extension");
  assert.match(name?.title ?? "", /Imported from E:\\user-files\\app\.ts · workspace copy D:\\ws\\src\\app\.ts · 2 KiB · source modified /,
    "an imported tooltip carries the selected source, workspace copy, size, and last-modified");
  // A dirty selection has no modifiedAt: the tooltip omits the modified clause.
  const selectionName = rows[1].children.find((child) => child.className === "file-selection-name");
  assert.doesNotMatch(selectionName?.title ?? "", /modified/);
  // Remove posts contextRemove for the exact id.
  remove?.click();
  assert.deepEqual(JSON.parse(JSON.stringify(posted.at(-1))), { type: "contextRemove", id: "c1" });
  // Below the cap the trailing actions are select-more (posts addFile) then add-editor-selection (posts addSelection).
  const selectMore = fileSelectionMenu.children.find((child) => child.className === "file-selection-action" && child.textContent === "Select more files…");
  const addSelection = fileSelectionMenu.children.find((child) => child.className === "file-selection-action" && child.textContent === "Add editor selection");
  assert.ok(selectMore, "select-more action present below the cap");
  assert.ok(addSelection, "add-editor-selection action always present");
  assert.equal(fileSelectionMenu.children.some((child) => child.className === "file-selection-cap"), false, "no cap notice below the cap");
  selectMore?.click();
  assert.deepEqual(JSON.parse(JSON.stringify(posted.at(-1))), { type: "addFile" });
  addSelection?.click();
  assert.deepEqual(JSON.parse(JSON.stringify(posted.at(-1))), { type: "addSelection" });

  // At the cap with no resolved limit the notice is the owner's base string; select-more is gone, add-selection stays.
  renderer.render({ ...base, contextChips: chips, contextAtCap: true }, false);
  const cap = fileSelectionMenu.children.find((child) => child.className === "file-selection-cap");
  assert.equal(cap?.textContent, "Max files selected for selected model");
  assert.equal(fileSelectionMenu.children.some((child) => child.className === "file-selection-action" && child.textContent === "Select more files…"), false, "the cap replaces select-more");
  assert.ok(fileSelectionMenu.children.some((child) => child.className === "file-selection-action" && child.textContent === "Add editor selection"), "add-selection stays at the cap");

  // UIX-020: with a host-resolved effective limit the cap notice states the applied numbers and scope.
  renderer.render({ ...base, contextChips: chips, contextAtCap: true, contextEffectiveLimit: { maxFiles: 3, maxTotalBytes: 262144, scope: "profile:p1/claude/sonnet" } }, false);
  const appliedCap = fileSelectionMenu.children.find((child) => child.className === "file-selection-cap");
  assert.equal(appliedCap?.textContent, "Max files selected for selected model (3 files / 256 KB for profile:p1/claude/sonnet)", "the notice renders the applied cap and resolving scope");

  // A pending turn disables the control: it closes and marks aria-disabled, and clicking posts nothing.
  posted.length = 0;
  renderer.render({ ...base, contextChips: chips, contextAtCap: false, pendingPrompt: true }, false);
  assert.equal(fileSelectionToggle.attributes["aria-disabled"], "true");
  assert.equal(fileSelection.dataset.disabled, "true");
  assert.equal(fileSelection.hidden, false, "a pending turn degrades disabled-not-hidden");
  assert.equal(fileSelectionToggle.title, "File selection is unavailable while a turn is pending");
  fileSelectionToggle.dispatch("click", { preventDefault: () => undefined });
  assert.deepEqual(posted, [], "a disabled File Selection control posts nothing");

  // Pre-discovery (empty catalog, no selection) File Selection stays visible and enabled; its menu action opens the native dialog.
  posted.length = 0;
  renderer.render({ ...base, capabilities: [], selectedEngine: undefined, selectedProfile: { permission_mode: "plan", auth_mode: "none" }, contextChips: [], contextAtCap: false }, false);
  assert.equal(elements.contextActions.hidden, false, "pre-discovery renders the context actions");
  assert.equal(fileSelection.hidden, false, "pre-discovery renders File Selection");
  assert.equal(fileSelection.dataset.disabled, "false", "pre-discovery File Selection is enabled");
  assert.equal(fileSelectionToggle.attributes["aria-disabled"], "false");
  fileSelectionToggle.dispatch("click", { preventDefault: () => undefined });
  assert.deepEqual(posted, [], "pre-discovery toggle opens only the dropdown");
  fileSelectionMenu.children.find((child) => child.className === "file-selection-action" && child.title === "select-more-title")?.click();
  assert.deepEqual(JSON.parse(JSON.stringify(posted.at(-1))), { type: "addFile" }, "pre-discovery add-file action opens the native dialog");

  // Post-discovery with a catalog but no selected engine: the same ENABLED contract holds.
  posted.length = 0;
  renderer.render({ ...base, selectedEngine: undefined, selectedProfile: { permission_mode: "plan", auth_mode: "none" }, contextChips: [], contextAtCap: false }, false);
  assert.equal(elements.contextActions.hidden, false, "post-discovery unselected renders the context actions");
  assert.equal(fileSelection.hidden, false, "post-discovery unselected renders File Selection");
  assert.equal(fileSelection.dataset.disabled, "false", "post-discovery unselected File Selection is enabled");
  fileSelectionToggle.dispatch("click", { preventDefault: () => undefined });
  assert.deepEqual(posted, [], "post-discovery unselected toggle opens only the dropdown");
  fileSelectionMenu.children.find((child) => child.className === "file-selection-action" && child.title === "select-more-title")?.click();
  assert.deepEqual(JSON.parse(JSON.stringify(posted.at(-1))), { type: "addFile" }, "post-discovery unselected add-file action opens the native dialog");

  // An explicitly advertised governed_context:false degrades disabled-not-hidden with the truthful reason.
  posted.length = 0;
  const ungoverned = { ...capability, features: { governed_context: false, image_attachments: false } };
  renderer.render({ ...base, capabilities: [ungoverned], contextChips: [], contextAtCap: false }, false);
  assert.equal(elements.contextActions.hidden, false, "an explicit opt-out never hides the context actions");
  assert.equal(fileSelection.hidden, false, "an explicit opt-out never hides File Selection");
  assert.equal(fileSelection.dataset.disabled, "true", "governed_context:false disables File Selection");
  assert.equal(fileSelectionToggle.attributes["aria-disabled"], "true");
  assert.equal(fileSelectionToggle.title, "The selected provider does not support governed file context");
  fileSelectionToggle.dispatch("click", { preventDefault: () => undefined });
  assert.deepEqual(posted, [], "an explicitly ungoverned provider posts nothing");
});

test("UIX-005: model placeholder maps CAPABILITY_DISCOVERY_PENDING to a short label and branding reads Agent Kaizen", () => {
  const controls = read("src", "webview", "profileControls.ts");
  const text = read("src", "webview", "uiText.ts");
  // The placeholder routes the availability code through the text map before the daemon message.
  assert.match(controls, /import \{ uiText \} from "\.\/uiText\.js"/);
  assert.match(controls, /if \(availability\.code === CAPABILITY_DISCOVERY_PENDING\) return text\.discoveryPending/);
  assert.match(text, /discoveryPending: "Model discovery pending"/);
  // The sibling hardcoded placeholders moved into the text map (no scattered literals left in the function).
  assert.doesNotMatch(controls, /"Select a provider first"|"Discovering available models|"Provider unavailable"|"No installed models found|"Select a model to enable Send"/);

  // UIX-005: the truncation-safe option label is compact; the full instruction rides the select title, so the
  // mapper exposes both a short placeholder and a separate title, applied by profileRenderer to the select.
  assert.match(text, /runtimeNotRunning: "Runtime not running"/);
  assert.match(text, /runtimeNotRunningTitle: "Runtime not running\. Use the Play button beside Service or Fleet & Engines\."/);
  assert.match(controls, /export function modelPlaceholderTitle\(target: ProviderTarget \| undefined\): string \| undefined/);
  assert.match(controls, /availability\.code === "DENIED_PLATFORM_UNAVAILABLE"\) return uiText\.modelPlaceholder\.runtimeNotRunningTitle/);
  const renderer = read("src", "webview", "profileRenderer.ts");
  assert.match(renderer, /const placeholderTitle = modelPlaceholderTitle\(target\);\s*select\.title = selectedFull \? uiText\.profileSelectors\.modelTitle\(selectedFull\) : placeholderTitle \?\? MODEL_SELECT_TITLE;/);

  // Exercise the mapper: a platform target whose availability.code is CAPABILITY_DISCOVERY_PENDING renders the short label.
  const compiled = read("out", "webview", "profileControls.js").replace(/^import .*;$/gm, "").replace(/^export /gm, "");
  const uiTextStub = [
    'const uiText = { modelPlaceholder: { noProvider: "Select a provider first", ',
    'discovering: "Discovering available models…", discoveryPending: "Model discovery pending", ',
    'runtimeNotRunning: "Runtime not running", ',
    'runtimeNotRunningTitle: "Runtime not running. Use the Play button beside Service or Fleet & Engines.", ',
    'unavailable: "Provider unavailable", noInstalledModels: "No installed models found - Detect Services", ',
    'noAvailableModels: "No available models found - Detect Services", ',
    'providerDefaultPreflight: "Provider default (resolved before prompt)", ',
    'ready: "Select a model to enable Send" } };\n',
  ].join("");
  const sandbox: Record<string, unknown> = {};
  vm.runInNewContext(uiTextStub + compiled + "\nglobalThis.modelPlaceholderForTest = modelPlaceholder;\nglobalThis.modelPlaceholderTitleForTest = modelPlaceholderTitle;\n", sandbox, { filename: "out/webview/profileControls.js" });
  const modelPlaceholder = sandbox.modelPlaceholderForTest as (target: unknown) => string;
  const modelPlaceholderTitle = sandbox.modelPlaceholderTitleForTest as (target: unknown) => string | undefined;
  const pendingPlatform = { value: "local:ollama", label: "Local: Ollama", capability: { id: "local_llm", availability: { state: "discovering" } }, platform: { id: "ollama", availability: { state: "discovering", code: "CAPABILITY_DISCOVERY_PENDING" }, models: [] } };
  assert.equal(modelPlaceholder(pendingPlatform), "Model discovery pending");
  assert.equal(modelPlaceholderTitle(pendingPlatform), undefined, "only the stopped-runtime placeholder carries an extra title");
  assert.equal(modelPlaceholder(undefined), "Select a provider first");
  assert.equal(modelPlaceholderTitle(undefined), undefined);
  // A stopped local runtime is actionable, not a generic unavailability: the option stays compact and the full
  // Play-button and Fleet guidance surfaces on the select title/tooltip.
  const stoppedPlatform = { value: "local:ollama", label: "Local: Ollama", capability: { id: "local_llm", availability: { state: "available" } }, platform: { id: "ollama", availability: { state: "unavailable", code: "DENIED_PLATFORM_UNAVAILABLE", message: "Model catalog is unavailable; check the daemon-owned platform configuration and refresh capabilities." }, models: [] } };
  assert.equal(modelPlaceholder(stoppedPlatform), "Runtime not running");
  assert.equal(modelPlaceholderTitle(stoppedPlatform), "Runtime not running. Use the Play button beside Service or Fleet & Engines.");
  const providerDefault = { value: "target:codex_cli", label: "Codex CLI", capability: { id: "codex", availability: { state: "degraded" } }, advertised: { availability: { state: "available" }, provider_default_preflight: true, models: [] } };
  assert.equal(modelPlaceholder(providerDefault), "Provider default (resolved before prompt)");

  // Branding: package.json displayName + views container title, chat header/welcome wordmark all read Agent Kaizen.
  const pkg = JSON.parse(read("package.json")) as { displayName: string; contributes: { viewsContainers: { activitybar: Array<{ id: string; title: string }> } } };
  assert.equal(pkg.displayName, "Agent Kaizen");
  assert.equal(pkg.contributes.viewsContainers.activitybar.find((entry) => entry.id === "kaizen")?.title, "Agent Kaizen");
  const html = read("media", "webview", "chat.html");
  assert.match(html, /class="brand"[^>]*aria-label="Agent Kaizen chat"[\s\S]*?<span>Agent Kaizen<\/span>/);
  assert.match(html, /<h1 id="welcomeTitle">Agent Kaizen<\/h1>/);
});

test("UIX-083: relocated context, image, and Stop wording carries no scattered literals in the touched renderers", () => {
  const shell = shellRendererSource();
  const text = read("src", "webview", "uiText.ts");
  // Context-chip and image-chip remove/kind labels now come from the text map, not inline template strings.
  assert.match(shell, /remove\.title = uiText\.contextChips\.remove\(item\.label\)/);
  assert.match(shell, /remove\.title = uiText\.imageChips\.remove\(item\.label\)/);
  assert.match(shell, /uiText\.contextChips\.kindSelection : uiText\.contextChips\.kindFile/);
  assert.match(shell, /uiText\.imageChips\.label\(item\.label, formatBytes\(item\.bytes\)\)/);
  assert.doesNotMatch(shell, /`Remove \$\{item\.label\}`/, "remove labels no longer inline");
  assert.doesNotMatch(shell, /item\.kind === "selection" \? "selection" : "file"/, "kind labels no longer inline");
  // The relocated maps exist.
  assert.match(text, /contextChips: \{[\s\S]*?remove:/);
  assert.match(text, /imageChips: \{[\s\S]*?remove:/);
  assert.match(text, /turnStop: \{[\s\S]*?stop: "Stop the Kaizen engine"/);
});

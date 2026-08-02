# Kaizen Controller (VS Code extension)

> Development status: the controller foundation remains `IN DEVELOPMENT`; it is not release-ready, supported for public use, or a default release blocker. Its Windows Node and VSIX job runs only through the explicit `workflow_dispatch` extension selection until the owner promotes it.

The controlling-harness UI for the Kaizen supervisor daemon: isolated per-tab conversations rendered as editor chat panels (opened from the sidebar, the status bar, or `Kaizen: Open Chat`), plus the sidebar's approvals, session timeline, fleet, attach, and orchestration views. The extension holds no authoritative transcript or policy state: control goes through the daemon's owner-only loopback channel, byte-verified model-I/O history comes from the local Kaizen control database, and durable events replay after a renderer or extension-host reload.

## Developer install

For local extension development only, install a package built from the current working tree.

```text
cd extension
npm install
npm run package
code --install-extension kaizen-controller-0.1.0.vsix --force
```

Then open a seeded workspace or use `Kaizen: Select Master Project` for a non-seeded workspace, open Kaizen Chat, and choose Start Daemon. Master selection writes only the flat `$DEVROOT/agent-kaizen-setup/kaizen-extension.json` descriptor after confirmation; it never seeds or mutates the open workspace. The resolved `kaizenRoot` owns the toolkit, database, provider runtime, protocol, and visible daemon terminal; the immutable activation `workspaceRoot` owns source/context/diff targets, process working directory, and workspace policy. Start Daemon passes that exact root to `daemon run`; capabilities must attest it and a successful session start must echo it. Missing or mismatched proof binds no conversation and retains prompt, context, and image state for retry. One master daemon is bound to one configured workspace at a time; after switching to another governed workspace, stop the old visible daemon and start it for the new root. Reinstall or upgrade later by re-running `npm run package` and `code --install-extension kaizen-controller-0.1.0.vsix --force`; `--force` is required to replace an installed build with a same-version development package. Uninstall from the Extensions panel like any other extension.

The dependency posture matches the rest of the project: the extension has zero runtime dependencies, the dev tree is exactly typescript + type stubs (all actively maintained), and the VSIX is produced by `build_vsix.py` — Python stdlib only, deterministic output — rather than a packager with its own dependency tree.

Claude is provider-disabled until its separately managed official SDK runtime passes daemon capability checks. The extension never installs that runtime, accepts credentials, reads vendor identity files, or falls back to a Claude API key. From the repository root, the user explicitly manages it with:

```text
python setup/claude_runtime_setup.py check
python setup/claude_runtime_setup.py install
```

`check` is offline and path-free. `install` is enabled only when the repository contains an exact audited lock, consumes that lock with the setup-managed Node/npm under `DEVROOT`, reuses a valid warm runtime, and performs no login or credential handling. The VSIX excludes the SDK, native runtime, worker source, `node_modules`, caches, and runtime pointers.

## Test

```text
npm test        # tsc + node --test (protocol client against a fake daemon, state rules)
npm run compile # host + webview TypeScript
```

`npm test` discovers every compiled `*.test.js` file dynamically. Its temporary compiler, package, cache, and log output inherits the validated test-run context beneath `AI/work/<run-id>/`; product locks, tokens, provider state, recovery state, and UI caches resolve beneath `AI/runtime/` with the same projection as Python.

The extension scope is opt-in development evidence. When it is not selected its release status is `INAPPLICABLE`; when selected but unavailable or missing a prerequisite it is `NOT_RUN` with an explicit disposition.

The real authenticated Claude leg is always user-launched and consumes subscription capacity. Ollama is a separately reported baseline, never a fallback or substitute for Claude. Tests exercise the normal editor-tab/controller/protocol path; no separate extension product or development-host acceptance path exists.

## How it maps to the daemon

| UI | Wire |
| --- | --- |
| Root and connection status | deterministic seeded/configured-master root resolution; `stopped`, `starting`, `connected`, and `unavailable` daemon states remain independent from provider availability |
| Start/Stop Daemon and Show Logs | visible terminal start with bounded readiness polling; graceful loopback `shutdown`; sanitized root, transport, capability, session, process, and cleanup evidence |
| Chat editor panels | one isolated `ConversationController` per tab plus one shared session-list poll; `session/capabilities`, `session/start`, `session/turn`, `session/events`, `session/close`, `session/steer`, `session/interrupt`, and `session/kill` |
| Engine/model/effort/permission/auth controls | capability-advertised values; controls lock after start; Full requires a fresh host confirmation; the UI never accepts an API key |
| Driven transcript and history | byte-count/base64/SHA-256 verified `session/model-io` rows when available; legacy committed events remain a labeled compatibility projection; last-good session metadata remains visible and stale across transient transport failure |
| Observed Claude transcript | `session/list {controller: observed}` plus ordered linked-run replay; all controls and approval records are display-only |
| Chat approvals | loopback `approve {correlation_id, session_id, decision, source_revision_id?}`; cards remain until the daemon emits resolved/declined |
| Audit Output | explicit daemon-authoritative per-conversation mode, reference-only approval cards, immutable original display, `session/revise`, and selected revision lineage on approval |
| `/workflows` | exact trimmed host interception, same-tab list/detail, separately capability-gated launch/control/revision/discovery routes, idempotent Stop only after exact live proof, and read-only external observations |
| Approvals queue (approve/deny) | loopback `approve {approval_id, decision}`; open items come from bound sessions' `C5` timelines |
| Sessions & Timeline panes | `C5 --session-id` reads; bindings + replay cursors persist in `workspaceState` (panes survive reload) |
| Attach Session Here | loopback `attach {session_id, expected_owning_node, expected_node_epoch}` — a concurrent take elsewhere returns `DENIED_STALE_FENCE` and the pane stays read-only |
| Steer / Set Goal | loopback `steer`; `kaizen.py C3` |
| Orchestrate | loopback `orchestrate {scope, task}` (lease-gated by the daemon) |
| Fleet & Engines | daemon `status` (engine lanes come from adapter registration — an unregistered lane renders greyed) + the `R0` fleet section |

Hub exchange, coordinator transfer, and epoch-regression recovery are documented in the [Fleet hub runbook](runbooks/hub.md).

Sessions owned by another fleet node render read-only (lock icon); write commands are hidden for them.

Current workflow limitations: the owner-present authenticated installed-runtime acceptance leg has not been run, so offline tests do not brighten launch, status, Stop, or Restart. Resume, Restart, and Rerun use an exact two-phase ready/accepted/release boundary that holds provider input until relaunch intent acceptance is durable. Restart can brighten only after a completed successor yields exact durable production evidence; Pause remains unavailable because the pinned Query has no pause/checkpoint primitive, while Resume and Rerun remain dark because the runtime exposes no truthful checkpoint/cache producer and the extension never treats synthetic evidence as authority. Save/edit require an immutable committed and revalidated revision, while external discovery/private transcript scanning are bounded read-only observations. The effective 2026-07-18 D10/D11 owner amendment excludes Pause, selected-agent control, and Resume/Rerun fidelity proof from v6 closeout while no truthful supported SDK route exists; they remain visibly unavailable. Applicable bright-route proof and separately owner-authorized installed/live acceptance remain required.

The conversation controller persists only `session_id`, `agent_run_id`, and `profile_hash` in `workspaceState`. Transcript text, credentials, approval secrets, and Full-mode confirmation are never persisted there. Closing either renderer only detaches that surface; it does not stop the daemon run.

## Component map

**What this shows.** How the three sidebar trees and the Kaizen Chat editor panel are assembled, where the renderer boundary sits inside the extension, and which module actually reaches the Python side. The extension holds no record authority (ARC-010, `docs/ARCHITECTURE_main.html:597`); every value it displays arrives across the boundary group at the bottom.

```mermaid
flowchart TD
  subgraph VSC["VS Code host process"]
    ACT["extension.ts - activate and wiring"]
    CMDS["command-registrations.ts, engineCommands.ts, extensionRuntimeRegistrations.ts"]
    ROOT["rootContext.ts, workspaceTrust.ts - root and interpreter authority"]
  end

  subgraph TREES["Sidebar trees - views.ts"]
    TAPP["Approvals"]
    TSESS["Sessions and Timeline"]
    TFLEET["Fleet and Engines"]
  end

  subgraph PANEL["Kaizen Chat editor panel - host side"]
    CPM["chatPanel.ts, chatPanelManager.ts - one manager, many tabs"]
    CTRL["conversationController.ts and conversation modules - one controller per tab"]
    REND["chatRenderer.ts, chatHtml.ts - host end of the webview channel"]
    STAGE["contextStager.ts, imageStager.ts, mentionIndex.ts, artifactStore.ts"]
    AUD["codeAuditPanel.ts, auditOutputController.ts, codeAuditTerminal.ts"]
    PREV["previewServer.ts, diffProvider.ts, diffModel.ts"]
  end

  subgraph WV["webview/ - renderer, no Node and no VS Code API"]
    WMAIN["main.ts - message loop"]
    WSHELL["shellRenderer.ts, conversationView.ts, historyView.ts, workflowView.ts, auditView.ts"]
    WCTRL["profileControls.ts, status-strip-controller.ts, notificationCenter.ts, timeline-renderer.ts"]
    WSAFE["safeMarkdown.ts, safeHtmlPreview.ts, fileViewer.ts, mermaidDiagrams.ts"]
  end

  subgraph PROJ["Projection and state - display only, never authority"]
    RED["eventReducer.ts, streamReducer.ts - durable event reduction"]
    IDX["sessionIndex.ts, historyModel.ts, state.ts, panelState.ts"]
    CAP["capabilityCatalog.ts, composer control modules, extension-model-catalog.ts"]
    WARN["schemaWarnings.ts, vectorDataWarnings.ts, codeAuditStatus.ts, vectorPlane.ts, healthProjection.ts"]
    WFP["workflowController.ts, workflowProjection.ts"]
  end

  subgraph LIFE["Runtime lifecycle"]
    ENGS["engineSupervisor.ts, daemonPidTracker.ts, daemonConnection.ts"]
    TERM["startDaemon.ts, localRuntimeTerminal.ts, runtimeStartCommand.ts, localRuntimeProfiles.ts"]
  end

  subgraph TRANS["Transport clients"]
    PROTO["protocol.ts - loopback JSON-Lines client"]
    SCLI["sessionClient.ts, sessionEventPump.ts - control ops and event pump"]
    SREAD["sessionReadClient.ts - loopback first, CLI fallback"]
    KCLI["kaizenCli.ts - execFile kaizen.py and stdin bridge"]
    PROF["composerProfileStoreClient.ts"]
  end

  subgraph EDGE["Boundary - same four nodes as diagram 1"]
    B_LOOP["Loopback JSON-Lines control channel"]
    B_CLI["CLI read path - python kaizen.py OP --json"]
    B_SPAWN["Process spawn - kaizen.py daemon run"]
    B_STDIN["Stdin bridge - kaizen.py profile-store"]
  end

  ACT --> CMDS
  ACT --> ROOT
  ACT --> TAPP
  ACT --> TSESS
  ACT --> TFLEET
  ACT --> CPM
  ACT --> ENGS
  ACT --> IDX
  ACT --> TERM
  ACT --> PROTO
  CMDS --> TERM
  CMDS --> KCLI
  ROOT --> KCLI

  CPM --> CTRL
  CPM --> REND
  CPM --> STAGE
  CPM --> AUD
  CPM --> PREV
  CPM --> WARN
  CPM --> IDX
  CPM --> SREAD
  CPM --> PROF

  CTRL --> RED
  CTRL --> CAP
  CTRL --> IDX
  CTRL --> WFP
  CTRL --> SCLI
  CTRL --> PROTO
  CTRL -->|"RendererPort"| REND

  REND -->|"postMessage"| WMAIN
  WMAIN -->|"onDidReceiveMessage"| REND
  WMAIN --> WSHELL
  WMAIN --> WCTRL
  WMAIN --> WSAFE

  TFLEET --> WARN
  TFLEET --> TERM

  ENGS --> PROTO
  SCLI --> PROTO
  SREAD --> PROTO
  SREAD --> KCLI
  WARN --> KCLI
  CAP --> KCLI
  PROF --> KCLI

  PROTO --> B_LOOP
  KCLI --> B_CLI
  PROF --> B_STDIN
  ENGS --> B_SPAWN
  TERM --> B_SPAWN
```

### What the extension diagram deliberately omits

It omits about 60 of the 88 top-level `.ts` files and most of the 27 under `webview/`. Boxes with several module names in them are groups, not single files.

It omits the `.d.ts` protocol declarations — `webviewProtocol.d.ts`, `webview-host-messages.d.ts`, `webview-messages.d.ts`, and the rest. They are the type contract for the postMessage edge, not runtime components.

It omits the base/support split that mirrors the Python side: `chat-panel-manager-base.ts` under `chatPanelManager.ts`, `conversation-controller-base.ts` and eight sibling modules under `conversationController.ts`, `event-reducer-core.ts` under `eventReducer.ts`, `shell-renderer-base.ts` under `shellRenderer.ts`.

It omits the fallback and retry logic on the read path. `sessionReadClient.ts` is drawn with one edge to loopback and one to the CLI; in reality it chooses between them per call based on whether a control token exists and on the engine's `fallback_eligible` label.

It omits `extension/` outside `src/`: the VSIX packaging, `media/`, tests, and `package.json` contribution points other than the three tree views.

## Compatibility and safety

Agent Kaizen declares untrusted workspaces unsupported, so opening a folder in Restricted Mode runs none of its features; trust the workspace to enable them. Every executable action — `kaizen.py`, `git`, the daemon terminal, and the local model runtimes — passes one trust gate that re-reads trust at the moment of the action, so withdrawing trust blocks the next action. Withdrawing trust never terminates a process that is already running.

The extension consumes canonical engine IDs (`local_llm`, `codex`, `claude`) and trusts each engine's capability response. An installed vendor build that cannot provide the selected permission boundary stays visible but disabled with a structured reason; the UI never silently weakens the requested profile. The daemon provides application-layer mediation plus each vendor's supported sandbox/approval controls. OS-level containment is outside this release.

Existing-target proposal modify, delete, and rename operations use the verified bounded crash-recovery path on Windows. A platform without equivalent proven primitives denies those operations before mutation; retained recovery artifacts support exact restart reconciliation, not filesystem transactionality, rollback, or broad OS containment.

## Settings

- `kaizen.pythonPath` — interpreter for `kaizen.py` reads. Machine-scoped: only a User (machine) setting selects it, never a workspace or folder setting. Left empty it resolves the managed `$DEVROOT` kaizen venv and nothing else — there is no fallback to a `python` found on the inherited search path, and an absent managed environment refuses with a setup message instead of launching one.
- `kaizen.pollSeconds` — refresh interval (0 disables polling; there is no push channel — the loopback is request/response by design). Cold polling is read-only and creates no runtime or database plane.
- `kaizen.chat.enterBehavior` — choose whether Enter sends or inserts a newline.
- `kaizen.chat.followUpQueueMode` — queue follow-ups during a running turn or disable follow-ups.
- `kaizen.chat.autosaveBeforeTurn` — save dirty files before a governed turn when a context feature requests it.
- `kaizen.chat.renderMarkdown` — render the safe assistant/system Markdown subset.

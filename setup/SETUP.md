<!-- kaizen-document
{"coverage":"Installation controls and operating procedures","document_id":"kaizen_setup","edit_ownership":"model","kind":"rules","load_when":"When changing installation or operating procedures","schema_version":2,"scope":"project","targets":["all"],"title":"Agent Kaizen setup"}
-->

# SETUP.md - Agent Operating Manual For Agent Kaizen

The setup operations manual: procedures, work locations, and the installer contract. Models follow `docs/BOOTSTRAP.md` generated files like AGENTS.md which  binds every session with progressive disclosure of design specifications and rules, and checks the harness status through `manage harness status`, rather than loading this manual or the other defining documents as normal context.

The framework for this Kaizen harness and other projects it edits is [`KAIZEN_SYSTEM.md`](../docs/KAIZEN_SYSTEM.md)

Kaizen Command Line Interface commands have generated progessive disclosure references which start at [`docs/CLI/CLI_KAIZEN.md`](../docs/CLI/CLI_KAIZEN.md).

The system design sources are the defining documents under [`docs/`](../docs/); the mode-of-operating rules live in [`docs/KAIZEN_governance.md`](../docs/KAIZEN_governance.md); the human tour is [`README.md`](../README.md).

## Normative Installation Controls

The INS-## entries in this section are the normative controls owned by SETUP. All remaining prose, tables, commands, and examples in this file are non-normative operating guidance that elaborate the numbered doctrine rules without creating a second rule; if guidance conflicts with a numbered rule, the numbered rule governs.


### INS-01

<!-- kaizen-rule {"categories":["setup"],"entity_id":"setup_observation_capture"} -->
 Service provider (such as OpenAI or Anthropic) observation catch-up capture MUST be post-install only and MUST NOT persist raw transcript JSONL; transcript JSONL holds the data and is imported only by breaking it down into normalized component records.

<!-- /kaizen-rule -->

### INS-02

<!-- kaizen-rule {"categories":["setup"],"entity_id":"setup_schema_repair"} -->
Setup MUST initialize the control database through `manage database reconcile` and MUST report `verify database check` before declaring the installation healthy.

<!-- /kaizen-rule -->

### INS-03

<!-- kaizen-rule {"categories":["setup"],"entity_id":"setup_git_clients"} -->
 Windows installation MUST provide Git; `gh` MUST remain a separately selectable GitHub client. Managed Git and `gh` are the defaults even when another copy is discoverable; reuse of an external executable MUST require an explicit mode and exact path, and detection alone MUST NOT select it.

<!-- /kaizen-rule -->

### INS-04

<!-- kaizen-rule {"categories":["setup"],"entity_id":"setup_component_explanations"} -->
 Before the first prompt and before each installer choice, setup MUST explain Agent Kaizen, DEVROOT, the component's purpose, whether it is required, its default and destination, update ownership, any user PATH effect, and the consequences of selecting or skipping it.
  Setup MUST show the resolved installation plan before live changes, preflight every step, skip valid work, write generated content only when changed, and revalidate after repair.

<!-- /kaizen-rule -->

### INS-05

<!-- kaizen-rule {"categories":["setup"],"entity_id":"setup_development_root"} -->
 Setup MUST choose or validate DEVROOT before tool bootstrap and MUST NOT silently fall back to a system-drive development root.
  Managed Git under `DEVROOT/Git` and managed `gh` under `DEVROOT/GitHubCLI` MUST be the defaults; a warm rerun MUST validate the pinned version and repair only declared managed environment entries, and failed replacement MUST roll back while retaining the invalid prior root for diagnosis.

<!-- /kaizen-rule -->

### INS-06

<!-- kaizen-rule {"categories":["setup"],"entity_id":"setup_external_executables"} -->
 External Git or `gh` reuse MUST require its explicit external mode and absolute executable path. Setup MUST validate and use that executable without claiming, relocating, updating, uninstalling, or adding it to persisted user PATH; noninteractive mode MUST NOT infer a missing external path.

<!-- /kaizen-rule -->

### INS-07

<!-- kaizen-rule {"categories":["setup"],"entity_id":"setup_skipped_steps"} -->
 A user-skipped installer step MUST report `SKIPPED` distinctly and MUST NOT report `OK`.

<!-- /kaizen-rule -->

### INS-08

<!-- kaizen-rule {"categories":["setup"],"entity_id":"setup_failure_reporting"} -->
 A required or core installer failure MUST report `FAILED` and exit nonzero.
  A selected optional-tool failure MUST allow independent optional steps to continue, while the final summary MUST separate core readiness, report `PARTIAL`, list every failed and skipped optional, and exit nonzero.
  Progress and native-command wrappers MUST expose bounded current status and logs and MUST degrade cleanly when cursor features are unavailable.

<!-- /kaizen-rule -->

### INS-09

<!-- kaizen-rule {"categories":["setup"],"entity_id":"setup_noninteractive_mode"} -->
 `-NoPrompt` and its POSIX equivalent MUST be the canonical noninteractive mode: they use explicit parameters and documented defaults, never prompt, and fail before live work when a required choice has no valid parameter or default. Non-live safety modes MUST NOT run downloads, package managers, external tools, GUI launches, or user environment writes.

<!-- /kaizen-rule -->

### INS-10

<!-- kaizen-rule {"categories":["setup"],"entity_id":"setup_sandbox_mappings"} -->
 Windows Sandbox mappings MUST remain minimal: map only the small required staging or log-export folders, never a whole repository, and use an explicit writable DEVROOT. Installer or repository source can be read-only, but all writes MUST remain under DEVROOT; sandbox security preparation and log export MUST follow the documented harness procedure.

<!-- /kaizen-rule -->



## 1. Session Start

For non-trivial work, check the DB and load the harness status:

```powershell
python kaizen.py verify database check --output_json
python kaizen.py manage harness status --output_json
```

Manage rules and definitions through individual database drafts with `manage rules` and `manage definitions`. Each noun provides search, return, hash, create, edit and sync. Scope records exact revision authorization; `--apply` publishes that selection and refreshes progressive disclosure. `manage harness status` reports current attention items. Reload the harness status after conversation compaction.

A project consumes a skill only through its folder link under `.agents/skills` or `.claude/skills`. No leaf places a skill's prose into model context.

The instruction files carry the doctrine that binds every session, and each remaining defining document names the condition on which it loads; reopen a true source only to edit it, audit ingestion, or diagnose reported drift. Humans and models may open the generated command reference under `docs/CLI/`, starting at `docs/CLI/CLI_KAIZEN.md` and descending through family pages to area folders, each containing an area index and one complete page per verb, while a command is composed from the leaf's `--help`.

## 2. Kaizen CLI

Use the shared venv at `$DEVROOT/Python/venvs/kaizen` (created by setup; dependency pins in `requirements-kaizen.txt`; a repo-local `.venv` is a rarely present fallback):

```powershell
python kaizen.py <family> <area> <verb> --output_json
```

### JSON Payloads

A structured payload travels as a strict UTF-8 JSON file named by `--input_json <file>`, so no inline JSON crosses the shell and no quoting applies. Leaves whose payload holds only string fields also list `--set` in their help and take repeated `--set key=value` pairs in place of the file. One invocation uses either `--set` or `--input_json`, never both.

## 3. Work Locations

Filesystem ownership:

- Durable human-facing deliverables: `user/`.
- Generated deliverables: `generation/`.
- Test fixtures: `tests/`.
- Allocated ordinary work: `work/<yyyyMMddHHmm>_<subject>`.
- Engine-wide process state, such as the managed ComfyUI server's state and the machine-wide reprose worker ceiling: `$KAIZEN/runtime/`.
- A selected project's process state, such as its vector-funnel state: `$DEVROOT/PROJECTS/Kaizen_<project folder name>/runtime/`, or `$KAIZEN/runtime/` when Kaizen works on itself.
- Durable control, fleet, vector, backup, and recovery data: `db/`. Keep its contents private/local in public repositories unless explicitly sanitized.

A work directory name is the exact Gregorian UTC allocation minute, an underscore, and a subject of three or four lowercase ASCII noun words joined by single underscores; the whole name is at most 48 characters and no word is a Windows device name. Invalid names are rejected, never normalized. Allocation creates the directory exclusively and advances the minute on collision.

Helper scripts allocate beneath $KAIZEN/work/ or $DEVROOT/PROJECTS/Kaizen_<project>/work/ and never write to another scratch root. $KAIZEN/runtime/ and each $DEVROOT/PROJECTS/Kaizen_<project>/runtime/ hold process state and are never agent-designated work. Imports, parser construction, help, version, invalid-command handling, polling, and declared reads create nothing and do not mutate the parent environment. Design specification rules and procedures for the rest of the tree is owned by the `docs/KAIZEN_*.md` contract documents.

## 4. SAVMI In The Harness

The method is defined in `KAIZEN_SYSTEM.md`; this section maps it to harness operations. Every implementation starts from a plan record: `scope plan create` authors the plan and its tasks, and `scope task create` adds a task to an existing plan. `adapt blocker create` records a codebase issue that stops work and `improve blocker_eval create` records its investigation. `verify delegation record`, `verify source record` and `verify research record` own the evidence of their domains, and each cites its evidence files by their repository paths. `adapt learning create`, `verify learned create` and `manage gotcha create` run the LEARNING -> LEARNED -> GOTCHA lifecycle, the last only on the owner's explicit permission. `manage intake` stages and admits external evidence; `improve lab_case create` and `improve lab propose` serve lab cases and proposals. Read back with `manage harness status` (doctrine drift and waiting work), `verify learned trace` (a LEARNED lesson with its chain), `improve blocker_eval search --id` (investigations) and `manage evidence search` (retained evidence).

### Record Selection

| Situation | Action |
| --- | --- |
| Changes scope, risk, acceptance criteria, or a decision | `scope task create` / `scope task revise` |
| An observed or reported AI model performance problem | `adapt learning create`, with the surfacing command, exit code, error excerpt, and repro as write once evidence |
| A codebase issue that stops the work | `adapt blocker create` on the owning plan's task revision |
| A LEARNING whose root cause the evidence establishes | `verify learned create`, naming the root cause, the explanation ruled out, and the repository paths of the files that prove it |
| A fixable bug, suspicion, expected test failure, or transient tool noise | Fix or investigate; no filing |
| A LEARNED the project owner explicitly permits | `manage gotcha create`, answered yes at its prompt |
| Investigate a codebase blocker with findings and evidence | `improve blocker_eval create` |
| Minor mechanics, typos, or chat-level back-and-forth | chat only, no record |

A user's statement that something is a problem with AI model performance is the instruction to record it as a LEARNING with `adapt learning create`. A problem in the codebase is not a LEARNING: it is a blocker, recorded with `adapt blocker create`. Without a user report, a model observed symptom starts autonomous triage rather than immediate recording: fix a real in-scope bug when the fix is known, and record a LEARNING when a real AI model performance problem remains unresolved. Mere suspicion, an expected test failure, transient tool noise, and an already-fixed bug are not recorded. A model never writes a GOTCHA on its own: `manage gotcha create` and `manage gotcha revise` ask at the terminal whether the project owner gave explicit permission for that exact record and proceed only on yes. Unattended scripts and diagnostic probes never write live GOTCHA rows.

Promotion runs LEARNING -> LEARNED -> GOTCHA. `verify learned create` promotes a LEARNING that names its root cause, the explanation the evidence rules out, and the files that prove it, each named by its repository path. Each cited file is read and hashed at promotion and recorded with that hash, and a path that does not resolve to a readable file is refused. A LEARNING takes one LEARNED. `manage gotcha create` promotes a LEARNED into a GOTCHA on the project owner's explicit permission, confirmed at the prompt, and `fix_plan_id` may name the plan that carries the fix. `verify learned trace` returns the chain in full.

### Evidence Ingestion Walkthrough

Managed ingestion instead of pasting raw text into context, through the `manage intake` conformance lifecycle:

```text
python kaizen.py manage intake register --input_json store.json --output_json
python kaizen.py manage intake stage --input_json object.json --output_json
python kaizen.py manage intake admit --input_json admit.json --output_json
```

`register` declares the content store, `stage` places the object in isolation, and `admit` requires a Verify receipt before anything joins the corpus. Lock external sources with `scope source assess` first when provenance matters.

### Rules and Definitions Walkthrough

Use `manage rules search --query "literal phrase"` for case-insensitive keywords or phrases; add `--case_sensitive` for exact letter case. Use `manage definitions` for dictionary entries. Save one authored item with `create --input_json item.json`, inspect the saved revision with `return --id revision_id --state draft`, and use `edit --apply --input_json application.json` after Scope authorizes that exact revision.

`sync --input_json sync.json` retains a manually supplied source and drafts its items individually. Return each draft before applying the approved selection. `hash` checks integrity without writes; draft saves calculate exact hashes automatically. Interrupted applications use `hash --apply` with their request ID and documented resume/restore input. [Command reference](../docs/CLI/MANAGE/rules/CLI_MANAGE_rules.md) explains payload fields, numbering mappings and recovery.

Machine rules use `manage rules --help` and the leaf's `--scope machine` option. Files live under git-ignored `user/files/machine_rules/`, with `machine_rules.md` as the default. A different operating-system installation produces a visible identity mismatch for the user to resolve; files are not automatically reassigned. Local-model sessions receive machine context. Public instruction files do not.

## 5. Conversations, Daemon, And Extension

The process and lifecycle design (on-demand engine, fleet daemon boundary, capture, session identity) is owned by the `docs/EXTENSION_protocols.md` and `docs/KAIZEN_records.md` contracts. Operating procedures:

Fleet work starts the visible daemon in a dedicated user-stoppable terminal (or the extension's Fleet & Engines action, which opens exactly this terminal; nothing autostarts or runs as a hidden service). One master daemon binds one configured workspace at a time; after switching workspaces, stop the old daemon and start it for the new root:

```powershell
python kaizen.py daemon run --workspace-root <canonical-project-root>
```

Inspect the engine boundary before attempting a session:

```powershell
python kaizen.py daemon session capabilities --output_json
python kaizen.py daemon session list --output_json
```

Only `drivable: true` engines may start. A visible-but-disabled vendor lane is a safety result, not a setup error: the installed version failed or has not yet passed its sandbox, approval, credential, and profile probes. Never bypass the gate or substitute another permission mode silently.

Extension development build, test, and install:

```powershell
cd extension
npm test
npm run compile
python build_vsix.py
code --install-extension kaizen-controller-0.1.0.vsix --force
```

`--force` replaces a same-version installed development build so stale packaged code is not mistaken for current source. The extension's Node/VSIX lane is an explicit manual development selection in public GitHub Actions and is not a current release gate.

### What crosses the boundary, and by which mechanism

| Mechanism | Extension side | Python side | What it carries |
| --- | --- | --- | --- |
| Loopback JSON-Lines control channel | `vscode_ext/src/protocol.ts` | `orchestration/loopback.py` server started at `supervision/boot_control.py:476-488` | Every mutation and live control op: `session/start`, `session/turn`, `session/close`, `session/rating`, `session/prune`, `session/steer`, `session/interrupt`, `workflow/*`, `fleet/*`, `steer`, `approve`, `cancel`, plus `status` and `ping`. Op table at `supervision/boot_control.py:527-636`. |
| CLI read path | `vscode_ext/src/kaizenCli.ts:73` | `kaizen.py` then `savmi/entrypoint.py::main` | Short no-start reads that work with the engine stopped: `verify database check` (`schemaWarnings.ts:36`) and `manage vector search` (`vectorDataWarnings.ts:47`) for the workspace health projection, which reads when its first consumer attaches, when its input fingerprint changes, and on a 60-second fallback timer while a consumer stays attached (`healthProjection.ts:23`, `:155-171`, `:233-240`), and the `capability-snapshot` stdin subcommand (`kaizenCli.ts:118`, `savmi/entrypoint.py::main`) for the persisted capability snapshot after a failed live `session/capabilities` request (`sessionReadClient.ts:89-99`). Session lists, event pages, and model I/O are read only through the loopback (`sessionReadClient.ts:32-42`, `:113-124`). |
| Process spawn | `vscode_ext/src/engineSupervisor.ts:255` and `vscode_ext/src/startDaemon.ts:45` | `orchestration/daemon_cli.py` | Starting the on-demand engine as a child, or the visible user-stoppable terminal daemon. Argv is `kaizen.py daemon run --workspace-root <root>`, and the engine child adds `--parent-watch`, with the owning extension host's pid when known. |
| Stdin bridge | `vscode_ext/src/kaizenCli.ts` `kaizenStdinCommand`, called from `composerProfileStoreClient.ts:3` | `composer_profile_store.py` via `savmi/entrypoint.py::main` | One bounded JSON object on stdin, so Profile transfer passphrases never appear in argv, environment, or a temporary file. |

Two things do **not** cross, and the diagrams show that by omission.

The vector funnel is unreachable from the extension. `vector_store.py` is the only client seam to a shard (`vector_store.py:1-7`), it lives in the Python process, and the extension's derived-vector row reads the `derived_vectors` block off the daemon status payload instead. `vectorPlane.ts:10-14` states that making the per-poll vector status read responsible for derived-plane truth would start or prolong a funnel, which the funnel read-purity rule forbids. The separate `vectorDataWarnings.ts:47` `manage vector search` read is the bell-warning path, and `code_vectors/status.py:85-89` records that this read reaches the control database only.

The webview never crosses the process boundary. It has no Node and no VS Code API; `webview/main.ts:28` acquires the postMessage handle and every fact it renders arrived through `chatRenderer.ts:32` and `chatRenderer.ts:166`.

## 6. Skills

Skills live in the external skills store; `.agents/skills` and `.claude/skills` are optional host-native surfaces. Canonical package authority and the independent publication and surface-validation axes are governed by the skill-plane rule parked in `generation/PENDING_RULES.md` until the skill refactor lands; the commands below are its operating guidance.

A project consumes a skill only through its folder link under `.agents/skills` or `.claude/skills`. No leaf places a skill's prose into model context. The management surface below reports store, link and snapshot state, and before bootstrap `verify skill check` reports no applied snapshot.

Bootstrap sequence: `manage skills register` plans the project's folder links and applies them on `apply` with the reported `confirm_plan` hash; `manage skills rebuild` plans and applies the store index the same way; `manage skills reconcile` plans the skill-context snapshot and applies it once `confirm_plan` carries the reported plan hash; `verify skill check` then reports whether the recorded snapshot matches the live surfaces. The installer initializes the control database before any of this, so no skills step runs `manage database reconcile`.

The management surface:

- `manage skills search` reports each store skill's package hashes and folder-link state on each host without writing.
- `manage skills register` inspects, plans, or applies project link reconciliation.
- `manage skills rebuild` inspects, plans, or applies the surfaced-skill index.
- `manage skills reconcile` plans or applies the skill-context snapshot; `apply` writes only after the recomputed plan matches the `confirm_plan` field.
- `verify skill check` reports DB-versus-live freshness separately from package health.

Status and plan actions emit data only. Filesystem and database mutations require an explicit `apply` action, owner approval, and the matching `plan_sha256`. The control database stores routing metadata and validated observations; Python tooling remains authoritative for packages, Git-remote classification, links, and indexes.

## 7. Verification Before Success

- Re-read the user request and the active Scope; check each acceptance criterion.
- Run relevant tests, formatters, linters, validators, or smoke commands; record proof artifacts and hashes where practical.
- Say what passed, failed, and was not run.
- Caveat: a repo-wide formatter can hit unrelated local scratch; prefer targeted checks on the Markdown you changed.

## 8. Public Surfaces

Tracked public docs explain the portable system and local harness. Machine rules remain in git-ignored `user/files/machine_rules/` and serve only Kaizen-driven local-model sessions. Before preparing public output, inspect tracked files, ignored/generated files intended for export, local DB exports and reports, personal paths, generated machine identifiers and secret-like strings.

## 9. First-Time Setup And Installer Contract

**Setup language**

Native setup can display English or neutral South American Spanish before Python is installed. Pass `-LanguagePack spanish` or `-Idioma spanish` to PowerShell scripts and `Install-Agent-Kaizen.cmd`; pass `--language-pack spanish` or `--idioma spanish` to Bash scripts. `SetDevRoot.cmd` uses `/language-pack spanish` or `/idioma spanish`. Selection applies to that invocation: an explicit selector wins over the child-process `AK_LANGUAGE_PACK` value, then the default is `english`. This does not change the harness language in `configuration.toml`.

Keep the complete `setup/` bundle together, including `installer-language.ps1`, `installer-language.sh`, `installer-language.cmd`, the platform helper folders, and `languages/`. Every language has the same topic keys. PowerShell and Bash read UTF-8 TSV packs; CMD uses one generated subset binding per language. English option spellings remain accepted. `-Help` / `-Ayuda`, `--help` / `--ayuda`, and SetDevRoot `/help` / `/ayuda` display help without installation effects.

```powershell
setup\Install-Agent-Kaizen.cmd -Idioma spanish -Ayuda
setup\Install-Agent-Kaizen.cmd X:\dev -Idioma spanish -ListarPasos -SinPausa
setup\SetDevRoot.cmd /idioma spanish /ayuda
```

```sh
bash setup/install-agent-kaizen.sh --idioma spanish --ayuda
bash setup/install-agent-kaizen.sh "$HOME/dev" --idioma spanish --listar-pasos
```

The small CMD forwarder uses bilingual bootstrap diagnostics before PowerShell binds its arguments; it forwards the original arguments unchanged. Missing or invalid language data also has a bilingual recovery message. Host execution-policy restrictions remain in force. JSON plans, stored step/status/reason values, paths, hashes, private arguments, and upstream diagnostics retain their canonical identities. Confirmation defaults and no-input/assume-yes rules are unchanged. Native language support does not extend the supported release-platform scope or claim that an installer was executed on an unavailable platform.

The installer entry points and their helper scripts all live in this `setup/` folder:

- Windows: `setup/Install-Agent-Kaizen.cmd` - a thin launcher that always hands a normal interactive run to a dedicated, clearly titled **elevated Windows PowerShell 5.1 window** via UAC (automation flags like `-SelfTest` / `-PlanOnly` / `-ListSteps` / `-NoPrompt` run inline instead).
- Before asking for a folder or tool decision, that PowerShell window explains that Agent Kaizen is a local Kaizen System implementation for improving AI coding-agent work and that `DEVROOT` is the parent folder for its managed tools, environments, projects, and setup logs.
- The installer then chooses `DEVROOT`, provisions managed Git and GitHub CLI (`gh`) according to the ownership choices below, installs Python into `DEVROOT\Python\Python312`, offers the developer-tool menu, clones the repo into `DEVROOT\agent-kaizen`, builds the shared venv, installs dependencies, generates the VS Code workspace and launcher, scaffolds an empty sibling `SKILLS` store, and initializes the DB.
- Windows Git/GitHub tools: Git is the required version-control program; `gh` is the separately selectable GitHub command-line client for authentication, pull requests, issues, Actions, releases, and API calls; GitHub Desktop is a separate graphical application whose bundled Git does not satisfy either managed-tool choice. The default is an installer-managed Git under `DEVROOT\Git` and an installer-managed `gh` under `DEVROOT\GitHubCLI`, even when PATH, a system installation, or GitHub Desktop exposes another copy. Interactive users may explicitly skip `gh`. Reusing an external Git or `gh` requires an explicit mode selection and exact executable path; detection alone never selects it.
- Developer tools + Turso: `pyturso` is the Python distribution installed by pip, while application code verifies it with `import turso`.
- A compatible prebuilt `pyturso` wheel is the no-local-Rust path: drop `pyturso-*.whl` in `DEVROOT\wheels` (or the repo's `wheels\`), or pass both `-PyTursoWheelUrl <https-wheel-url>` and `-PyTursoWheelSha256 <64-hex-sha256>`; either remote-wheel argument without the other is rejected because the wheel contains executable native code.
- The installer verifies the supplied hash, checks wheel tags against the venv or the Python interpreter this run will reuse, uses a compatible wheel without installing Rust or Visual Studio Build Tools for this dependency, and rejects a mismatched artifact.
- Without a compatible wheel, pip builds the same `pyturso` distribution from source and needs **Rust + Visual Studio Build Tools**.
- Rust's host package, the MSVC component, and Developer Shell architecture follow the native Windows x86/x64/ARM64 architecture.
- The tool menu offers that build toolchain up front and .NET SDKs / CMake / Node.js / VS Code as optionals installed at the end. The VS Code step also installs the Claude Code (`anthropic.claude-code`) and Codex (`openai.chatgpt`) extensions through the command line of the VS Code it validated or installed, and keeps an extension already installed.
- Flags: `-WithRust -WithBuildTools -WithDotNet -WithCMake -WithNode -WithVSCode -NoDevTools`.
- A successful source build is cached back to `DEVROOT\wheels`.
- When Build Tools are installed, an `open-agent-kaizen-devshell.cmd` launcher (VS dev env + venv) is written to the repo.
- Linux/macOS: `setup/install-agent-kaizen.sh` - installs git + Python via the system package manager, clones the repo, then runs `setup/setup.sh` (which also runs standalone in an already-cloned repo).
- Skills are optional and ship empty: `setup/link-skills.ps1` / `setup/link-skills.sh` clone a skills store you choose and link it into `.agents/skills` + `.claude/skills`.
- `setup/SetDevRoot.cmd` sets only the `DEVROOT` user environment variable.

Duplicated projects choose extension source ownership during installation: Windows uses `-ExtensionMode link|copy` with `-ExtensionId` and `-ExtensionDisplayName` for copy mode; POSIX uses `--extension-mode`, `--extension-id`, and `--extension-display-name`.

The action-free plan reports project state (`ABSENT`, `MANAGED`, or `FOREIGN`), extension state, and the exact create/no-op/convert/deny action; without an explicit plan-JSON path it performs zero writes beneath `DEVROOT`.

Duplicate apply on either platform shows the resolved topology and requires interactive confirmation or explicit `-AssumeYes` / `--assume-yes`; no-prompt/no-input alone cannot authorize mutation.

Source discovery prefers the explicitly named project, otherwise accepts one eligible renamed direct child including a dot-prefixed child, and denies ambiguity.

A matching managed rerun preserves copied docs/setup, wrappers, DB, skills, workspace files, copied extension customization, and the retained recovery link described below.

Link-to-copy builds and validates a filtered sibling stage, exclusively renames the active master link to a random sibling quarantine, verifies the moved object, and only then commits the copy; an occupied destination preserves both the racer and quarantine and reports `RECOVERY REQUIRED`.

After success the installer retains exactly one dot-prefixed inactive `.vscode_ext.ak-link-*` exact-master recovery link, prints its path and purpose, and creates no additional artifact on a warm `NOOP_COPY` rerun.

Portable handle-bound deletion is unavailable across the implemented Windows, Linux, and macOS installer paths, so automatic pathname deletion would reopen a swap race; cleanup of this inactive recovery artifact is therefore an explicit owner-controlled filesystem action.

Copy-to-link is denied.

Copy mode requires an ID and display name distinct from the master and every valid visible or dot-prefixed direct-child `DEVROOT/<project>/vscode_ext/package.json`; a present manifest in an enumerated direct-child project fails closed when malformed, unreadable, or colliding, and foreign/reparse target topology also fails closed.

This bounded direct-child manifest scan is the portable preflight authority: installers never inspect or write VS Code profiles, so confirm the copied `publisher.name` at VSIX install time because an already-installed identical ID is a replacement, not a side-by-side extension.

The extension takes its Kaizen root from the open workspace when that workspace is a Kaizen root, otherwise from the `KAIZEN` environment variable, otherwise from the Agent Kaizen installation that `Kaizen: Select Master Project` saves in the machine-scoped user setting `kaizen.masterProject`. Each candidate must hold the Kaizen sentinel files. DEVROOT must be configured before the extension can operate, and a saved installation must lie inside DEVROOT.

The resolved `kaizenRoot` owns the toolkit, database, provider runtime, protocol, and daemon terminal; the open `workspaceRoot` remains authoritative for source/context/diff targets, process working directory, and workspace policy.

Installer UX contract:

- Explain Agent Kaizen and the role of `DEVROOT` before the first prompt. Before each choice, explain what the component does, whether it is required, its default, its destination, who owns updates, any user `PATH` effect, and what selecting or skipping it entails. Show the resolved installation plan before live changes begin.
- Every step must pre-flight validate (the Verify pillar applied to setup): detect an already-present, valid result and skip its download/install work, so a warm re-run is cheap and side-effect-free. Downloads reuse an already-downloaded valid file; installs check "already installed" before running; generated files are written only when their content changes; env writes only when the value differs. Do work only when validation fails, and re-validate after doing it. Existing Agent Kaizen and selected skill repositories are validated and reused without `fetch` or `pull` by default; `-UpdateExisting` explicitly enables fetch plus fast-forward update, while `-Ref` requests the main-repository fetch needed to resolve that ref.
- Choose or validate `DEVROOT` before tool bootstrap. Do not silently fall back to a system-drive dev root in automation; pass the intended root explicitly.
- Git is required and `-GitMode managed` is the default.
- Managed Git lives under `DEVROOT\Git`; managed `gh` lives under `DEVROOT\GitHubCLI`; `-GhMode managed` is the default and interactive users can explicitly choose `skip`.
- Their executable directories are prepended to the current process `PATH` and, unless `-NoUserEnvWrites` is set, to the persisted user `PATH`.
- Warm re-runs require the pinned managed version, repair the PATH entry, and reuse the installation when it validates.
- A missing, invalid, or version-mismatched managed root is replaced only after the pinned download is validated, extracted to staging, and executable/version-checked; failed promotion rolls back, and the previous invalid root is retained for diagnosis.
- Agent Kaizen owns these managed installations and their pinned-version updates.
- `-GitMode external -GitPath <git.exe>` and `-GhMode external -GhPath <gh.exe>` are explicit reuse contracts. Supplying `-GitPath` or `-GhPath` without its mode also selects external mode. The installer requires an absolute file path, validates the selected executable as the requested tool, and then uses it without claiming, relocating, updating, uninstalling, or adding it to the persisted user `PATH`. `-NoPrompt` never infers an external path: external mode without its path fails before installation work begins.
- Downloads are written to unique same-directory partial files, checked against the response length when the server supplies one and against the expected package shape, checked against SHA-256 whenever a pin or required caller hash exists, and only then atomically promoted to the canonical cache path.
- The digest of the promoted bytes is recorded beside the artifact and reported, so an artifact whose upstream cannot be pinned still carries a declaration afterwards.
- A cached artifact is reused only when it recomputes to a declared digest: the caller's pin, or that record; shape and size alone never qualify one for reuse, and a cache entry with no declaration behind it is re-fetched rather than trusted.
- Invalid or incomplete artifacts are never executed; rejected partials and their reasons are retained under the setup work area for diagnosis.
- Logs and setup state live under the repository's git-ignored `setup/logs/` and `setup/state/` folders. Native command logs are under `setup/logs/`. At the end of a live run, `setup-state.json` records `COMPLETE`, `PARTIAL`, or `FAILED`; resolved selection and update intent; Git and `gh` mode, exact path, reported version, source, provenance, architecture, and validation result; optional failures; and per-step results. The support bundle records the same provider decisions and validation evidence needed to diagnose a rerun.
- Long-running native commands must run through the installer wrappers so users see step `N/M`, overall percent ranges, elapsed time, recent output, and command log paths.
- Download helpers show bytes downloaded, total bytes and ETA when `Content-Length` exists, and an unknown-total progress line otherwise.
- A user-skipped step (e.g. a deselected optional tool) must report distinctly as skipped, never as `OK`, so the transcript makes clear what was and was not installed.
- A required/core-step failure is `FAILED` and exits nonzero. A selected optional-tool failure does not prevent later independent optional tools from being attempted; the final summary reports core readiness separately, marks the overall run `PARTIAL`, lists every failed and skipped optional, and exits nonzero. A warm re-run reuses validated completed work and retries only missing or invalid results.
- Any pinned progress banner must be self-cleaning (only the current activity) and non-flashing: reserve a fixed block, redraw it in one pass with full-width line fills (no partial clears), throttle live updates, and degrade gracefully to plain scrolling output on a host without cursor support or under `-NoProgressHeader`.
- Selectable toolchain installs persist their user `PATH` (and the matching root env var) on both the fresh-install and already-present paths, so an interrupted prior run is repaired on re-run; Node additionally sets an npm global prefix under `DEVROOT` and puts it on `PATH`.
- `-NoPrompt` is the canonical noninteractive mode: it uses explicit parameters and documented defaults, never calls a prompt, and fails early when a required choice has no valid parameter/default. Non-live safety modes must not run downloads, package managers, external tools, GUI launches, or user environment writes.

Windows flags:

```powershell
setup\Install-Agent-Kaizen.cmd X:\dev -ListSteps -NoPause
setup\Install-Agent-Kaizen.cmd X:\dev -PlanOnly -NoNetwork -NoExternalActions -NoUserEnvWrites -EmitPlanJson X:\dev\agent-kaizen\setup\state\installer-plan.json -NoPause
setup\Install-Agent-Kaizen.cmd X:\dev -SelfTest -NoNetwork -NoExternalActions -NoUserEnvWrites -NoPause
setup\Install-Agent-Kaizen.cmd X:\dev -NoPrompt -GitMode managed -GhMode managed
setup\Install-Agent-Kaizen.cmd X:\dev -NoPrompt -GitMode managed -GhMode skip
setup\Install-Agent-Kaizen.cmd X:\dev -NoPrompt -GitMode external -GitPath X:\tools\Git\cmd\git.exe -GhMode external -GhPath X:\tools\GitHubCLI\gh.exe
setup\Install-Agent-Kaizen.cmd X:\dev -NoPrompt -UpdateExisting
setup\Install-Agent-Kaizen.cmd X:\dev -NoPrompt -PyTursoWheelUrl <https-wheel-url> -PyTursoWheelSha256 <64-hex-sha256>
```

The first noninteractive ownership example spells out the defaults; `setup\Install-Agent-Kaizen.cmd X:\dev -NoPrompt` is equivalent. Git has no skip mode because the installer requires it. `gh` is independent of Git, so `-GhMode skip` omits it without changing the Git provider. `-UpdateExisting` is opt-in: without it, an existing valid main repository and existing selected skills are reused without network synchronization. `-NoNetwork` also treats UNC/SMB and `file://host/...` repository sources as network and fails closed instead of reading a remote share.

Linux/macOS flags:

```sh
bash setup/install-agent-kaizen.sh "$HOME/dev" --list-steps
bash setup/install-agent-kaizen.sh "$HOME/dev" --plan-only --no-network --no-external-actions --no-user-env-writes --emit-plan-json "$HOME/dev/agent-kaizen/setup/state/installer-plan.json"
bash setup/install-agent-kaizen.sh "$HOME/dev" --self-test --no-network --no-external-actions --no-user-env-writes --no-input
bash setup/setup.sh "$HOME/dev" --pyturso-wheel-url <https-wheel-url> --pyturso-wheel-sha256 <64-hex-sha256>
```

`--pyturso-wheel-url` and `--pyturso-wheel-sha256` (environment: `AK_PYTURSO_WHEEL_URL`, `AK_PYTURSO_WHEEL_SHA256`) are the POSIX twin of `-PyTursoWheelUrl` / `-PyTursoWheelSha256`: either without the other is rejected before the first step runs, because a wheel contains executable native code.

The digest is verified on a temporary file and the wheel reaches the cache only after it matches; a cached wheel whose digest no longer recomputes is quarantined and the run stops rather than continuing from it.

`https://sh.rustup.rs` is a rolling redirect the repository cannot pin, so the rustup script is verified by shape and size and is executed only when that verification passes.

The digest it verified with is then recorded and reported, so a later run refuses a cached script that no longer recomputes to it rather than executing it on shape alone; set `AK_RUSTUP_INIT_SHA256` to pin it outright for a reproducible toolchain install.

Optional installers (`install-pytorch`, `install-ollama`, `install-comfyui`, and `link-skills`) follow the same plan/list/self-test/safety flag pattern. Python-based optional installers should prefer the shared venv at `DEVROOT/Python/venvs/kaizen` unless the caller passes an explicit Python override.

Local model runtimes are DEVROOT-managed: `install-ollama` and the llama.cpp profile flow place versioned runtime profiles under `DEVROOT` (per-platform directories with `active.json` selection pointers) so the owner controls exactly which fork and version of each runtime serves models. Fleet & Engines discovers, selects, and starts the active profile in a visible user-stoppable terminal; system or PATH installs of Ollama are not used and must not run, because they occupy `127.0.0.1:11434` and the selected DEVROOT runtime correctly refuses an occupied port. The chat Model catalog populates only while the selected runtime is running; a stopped runtime renders "Runtime not running - start it in Fleet & Engines" in the Model selector.

Windows Sandbox notes:

- Windows Sandbox is an edge-case test harness. A ready-made, generic template lives at [`tests/windows-sandbox-template.wsb`](../tests/windows-sandbox-template.wsb) - launch it, or adapt its commented `MappedFolder` to test local installer/repo changes.
- **Disabling Smart App Control in the `.wsb` `LogonCommand` is the key** that lets the installer succeed: recent Windows 11 base images ship SAC in Enforce mode, which silently blocks the per-user Python MSI child and unsigned native modules. The template sets `HKLM\SYSTEM\CurrentControlSet\Control\CI\Policy\VerifiedAndReputablePolicyState=0` + `CiTool.exe -r` (and disables Defender realtime) at logon. If SAC still shows enabled, close and relaunch the `.wsb` once.
- Keep sandbox mappings **minimal**: map only a small staging folder (never a whole git repo; junctions and size destabilize the sandbox). The installer clones the repo fresh, so it does not need the repo mapped.
- Use an explicit writable `DEVROOT`.
- It is fine for the installer source or repo source to be a read-only mapped folder; writes should go under `DEVROOT`.
- The winget bootstrap runs in the elevated PowerShell payload session, registration-first: it runs `Add-AppxPackage -RegisterByFamilyName -MainPackage Microsoft.DesktopAppInstaller_8wekyb3d8bbwe` before any download, which enables winget when the App Installer's framework dependencies are already staged (a warm sandbox).
- In a truly fresh sandbox that registration fails (`0x80073CF9`) because the bundle's frameworks (VCLibs `14.0.33519.0`, UI.Xaml, WindowsAppRuntime 1.8) are not staged; the fallback then installs the Windows App Runtime 1.8 redist (`windowsappruntimeinstall`), retries the same registration, and finally downloads Desktop VCLibs + UI.Xaml + the App Installer bundle (`Repair-WinGetPackageManager` is skipped in Sandbox where it fails `0x80070005`).
- winget is optional: managed Git, managed `gh`, and Python have DEVROOT-directed download paths.
- PortableGit's self-extractor, the Windows App Runtime installer, Python's WiX-burn bootstrapper, and Visual Studio Build Tools use `Start-Process -Wait -PassThru`; Windows PowerShell waits for each full process tree and records its real `Process.ExitCode` before on-disk validation continues. Python is installed into `DEVROOT\Python\Python312` with `/quiet InstallAllUsers=0 TargetDir=... PrependPath=0` and `/log`; the diagnostic (`python-install-*.log`) is written under the setup `logs/` folder and mirrored by `AK_LOG_MIRROR`. The shared venv is built from it at `DEVROOT\Python\venvs\kaizen`.
- The pinned `pyturso` distribution imports as `turso`. A compatible prebuilt wheel avoids a local Rust/Build Tools install; without one, pip compiles it from source with that toolchain. Smart App Control Enforce may block unsigned binaries; the installer detects and warns about SAC in preflight but does not halt.
- Set `AK_LOG_MIRROR` (or map a writable `C:\ak-logs` in the `.wsb`) to copy the setup logs out of the ephemeral sandbox before it closes.

Human-facing install steps are in the repo [`README.md`](../README.md).

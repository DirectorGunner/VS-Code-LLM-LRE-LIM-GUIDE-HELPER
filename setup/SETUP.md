# SETUP.md - Agent Operating Manual For Agent Kaizen

The agent-facing operating manual: procedures, work locations, and the installer contract. The command surface (full operation index and operational flags) is Part I of the design contract. Ownership boundaries: the framework (SAVMI, responsibilities, evidence authority, skill lifecycle axes) is defined in [`Kaizen_System.md`](../Kaizen_System.md); the system design contract (architecture and extension UI/UX rules, `ARC-###`/`UIX-###`) is [`docs/ARCHITECTURE_main.html`](../docs/ARCHITECTURE_main.html) and [`docs/DESIGN_main.html`](../docs/DESIGN_main.html); the mode of operating (task shaping, evidence, closure, `MOO-###`) is [`docs/Methods_main.html`](../docs/Methods_main.html); the human tour is [`README.md`](../README.md). Agents load the minified twins: `Kaizen_System_minified.md`, `docs/ARCHITECTURE_main_minified.md`, `docs/DESIGN_main_minified.md`, `docs/Methods_main_minified.md`, `setup/SETUP_minified.md`.

## 1. Session Start

For non-trivial work, load private policy context, check the DB, and load the session digest:

```powershell
python kaizen.py X5 --json
python kaizen.py K1 --json
python kaizen.py R0 --json
```

The policy DB ships empty; `X5` returns only rules added with `X1`. `R0` is the read-back half of Manage: one small JSON payload with active policy, open GOTCHAs, blocking verification conclusions (`VERIFICATION_FAILED`, `NEEDS_HUMAN_DECISION`), recent LEARNED lessons, and active tasks. Reload `X5` and `R0` after conversation compaction.

Load skill context for the current task and host, and repeat when task intent materially changes:

```powershell
python kaizen.py SK7 --query "<current task intent>" --host "<codex|claude>" --json
```

Architecture tasks load `docs/ARCHITECTURE_main_minified.md` (ARC-### system architecture incl. the full command index); extension design tasks load `docs/DESIGN_main_minified.md` (UIX-### extension UI/UX design); planning, review, adjudication, and reporting work loads `docs/Methods_main_minified.md` (MOO-### mode of operating: task shaping, evidence, closure).

## 2. Kaizen CLI

Use the shared venv at `$DEVROOT/Python/venvs/kaizen` (created by setup; dependency pins in `requirements-kaizen.txt`; a repo-local `.venv` is a rarely present fallback):

```powershell
python kaizen.py <operation> --json
```

### JSON Argument Quoting

The file fallback always works; inline forms vary per shell:

| Shell                  | Inline JSON that survives argv                          | Safest form   |
| ---------------------- | ------------------------------------------------------- | ------------- |
| Windows PowerShell 5.1 | `--payload-json "{\"task\":\"summarize\"}"` (escaped)   | `*-file` flag |
| PowerShell 7+          | `--payload-json '{"task":"summarize"}'` (single-quoted) | either        |
| bash / zsh             | `--payload-json '{"task":"summarize"}'` (single-quoted) | either        |
| cmd.exe                | `--payload-json "{\"task\":\"summarize\"}"` (escaped)   | `*-file` flag |

File-based forms include `--payload-json-file`, `--summary-file`, `--body-file`, `--evidence-file`, `--findings-file`, `--remedies-file`, `--artifact-ids-file`, and `--expected-json-file`.

## 3. Work Locations

Filesystem ownership:

- Durable human-facing deliverables: `user/`.
- Generated deliverables: `AI/generation/`.
- Allocated test run: `AI/work/<run-id>/`.
- Allocated ordinary work: `AI/work/<run-id>/<subject>/`.
- Process-owned temporary state, locks, sockets, pidfiles, provider state, caches, vector-funnel state, and ComfyUI state: `AI/runtime/`.
- Durable control, fleet, vector, export, manifest, backup, and recovery data: `AI/db/` — keep its contents private/local in public repositories unless explicitly sanitized.
- Root eval fixtures and learning command stubs: `evals/`.

A run id is exact UTC `yyyyMMddTHHmmssffffffZ`. An ordinary-work subject is one to four lowercase ASCII words joined by single underscores, at most 32 characters, and not a Windows device name. Invalid values are rejected rather than normalized. Allocation uses exclusive directory creation; nested test runners inherit a complete matching `KAIZEN_TEST_RUN_ID` and absolute `KAIZEN_TEST_TEMP_ROOT`, and only the outer runner removes the run root.

`AI/work/build-ledger.md` is the ignored master continuity ledger. Helper scripts allocate beneath `AI/work/`; they do not write to a competing scratch root. `AI/runtime/` is not agent-designated work. Imports, parser construction, help/version/invalid-command handling, polling, and declared reads create nothing and do not mutate the parent environment. Component identity for the rest of the tree is the architecture contract's surfaces table (`docs/ARCHITECTURE_main.html`, Part I).

## 4. SAVMI In The Harness

The method is defined in `Kaizen_System.md`; this section maps it to harness operations. Use `W1`/`W3` for tasks and plans when work is substantial; `Q*` and `A*` for proof, verifier findings, eval runs, anti-patterns, and artifacts; `G*` and `L*` for the GOTCHA -> LEARNING -> LEARNED lifecycle; `E*` to ingest external evidence; `T*` for traces and eval scores; `O*` for the improvement lab. Read records back, not just in: `R0` (session digest), `L10` (LEARNED lessons with their promotion chain), `Q9` (verification conclusions by task/conclusion/severity), and `T4` (eval scores with aggregates).

### Durability Triage

| Situation                                                  | Action                    |
| ---------------------------------------------------------- | ------------------------- |
| Changes scope, risk, acceptance criteria, or a decision    | `W1`/`W2` (task + ledger) |
| A failure, pitfall, or suspected issue with evidence       | `G1`                      |
| A validated root cause + correction for an existing GOTCHA | `L2` (promote)            |
| Proof that work passed or failed a check                   | `Q1`/`Q2`                 |
| Minor mechanics, typos, or chat-level back-and-forth       | chat only — no record     |

### Evidence Ingestion Walkthrough

Managed ingestion instead of pasting raw text into context:

```powershell
python kaizen.py E1 --path docs/spec.md --summary "Ingest the widget spec." --json
python kaizen.py E3 --id DOC_ID_FROM_E1 --json
python kaizen.py E4 --query "retry budget" --json
python kaizen.py E5 --id DOC_ID_FROM_E1 --json
```

`E3` chunks deterministically (add `--chunker semantic` with an embedding backend); `E4` is lexical by default and vector-ranked with `--semantic` once chunks are embedded (`B3` backfills). Lock external sources with `S1` first when provenance matters.

### Private Policy Walkthrough

```powershell
python kaizen.py X1 --title "User-owned commits" --trigger session-start --priority high --summary "Agents prepare changes; the user commits." --body "Do not commit, push, or rewrite history unless explicitly authorized for that exact action." --json
python kaizen.py X5 --json
```

`X5` (and `R0`) return active rules sorted by priority; `--trigger` labels when a rule applies (`session-start` rules always load).

## 5. Conversations, Daemon, And Extension

The process and lifecycle design (on-demand engine, fleet daemon boundary, capture, session identity) is owned by the design contract — Part I of `docs/ARCHITECTURE_main.html`. Operating procedures:

Fleet work starts the visible daemon in a dedicated user-stoppable terminal (or the extension's Fleet & Engines action, which opens exactly this terminal; nothing autostarts or runs as a hidden service). One master daemon binds one configured workspace at a time; after switching workspaces, stop the old daemon and start it for the new root:

```powershell
python kaizen.py daemon run --workspace-root <canonical-project-root>
```

Inspect the engine boundary before attempting a session:

```powershell
python kaizen.py daemon session capabilities --json
python kaizen.py daemon session list --json
```

Only `drivable: true` engines may start. A visible-but-disabled vendor lane is a safety result, not a setup error: the installed version failed or has not yet passed its sandbox, approval, hook, credential, and profile probes. Never bypass the gate or substitute another permission mode silently.

Claude subscription support uses a pinned official SDK runtime outside the VSIX (selection contract in section 9). Daemon start and extension activation never install or update the runtime; the direct helper exists for diagnosis or deliberate repair:

```powershell
python setup/claude_runtime_setup.py check
python setup/claude_runtime_setup.py install
```

`check` is offline and returns a sanitized, path-free readiness result; a selected warm runtime succeeds even under `-NoNetwork` / `--no-network`, while a selected cold setup under either flag fails before npm. `install` is enabled only when the repository contains an exact audited lock and requires the setup-managed Node/npm under `DEVROOT`; arbitrary `PATH` or system Node/npm does not satisfy it. It performs an exact local install with lifecycle scripts disabled, verifies the native dependency and installed tree, and skips package-manager work on a valid warm rerun. It never uses a global package, global npm prefix, `PATH` fallback, login flow, credential prompt, or credential-file access. Missing lock, managed Node/npm, native dependency, or integrity evidence fails closed. There is no Claude API-key fallback.

Claude observed capture is post-install only; it never imports transcript JSONL. The daemon's `hooks install` verb is the sole sanctioned writer of the workspace-local `.claude/settings.local.json` hook entries and must preserve user-authored entries on the same events. Existing installations reinstall their marker-owned hooks with the mode they already use (`hooked-strict` in place of `hooked-observe` when strict):

```powershell
python kaizen.py daemon hooks install --mode hooked-observe --json
python kaizen.py daemon hooks verify --json
```

Observed sessions are audit-only; hook recording failures must never change strict/observe policy decisions.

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
| Loopback JSON-Lines control channel | `extension/src/protocol.ts` | `orchestration/loopback.py` server started at `supervision/boot_control.py:661` | Every mutation and live control op: `session/start`, `session/turn`, `session/close`, `session/rating`, `session/prune`, `session/steer`, `session/interrupt`, `workflow/*`, `fleet/*`, `steer`, `approve`, `cancel`, plus `status` and `ping`. Op table at `supervision/boot_control.py:690-800`. |
| Explicit CLI read path | `extension/src/kaizenCli.ts:82` | `kaizen.py` then `command_dispatch/records.py:277-283` | One-shot user-initiated reads that must work with the engine stopped: `session-list`, `session-events-read`, and `session-model-io` for C7/C8/C10, plus `K2`, `Q11 --action status`, `Q12 --action status`, `C11 --action check`, and `C3`. Automatic initialization and polling never use this process-spawning path. |
| Process spawn | `extension/src/engineSupervisor.ts:255` and `extension/src/startDaemon.ts:45` | `orchestration/daemon_cli.py` | Starting the on-demand engine as a child, or the visible user-stoppable terminal daemon. Argv is exactly `kaizen.py daemon run --workspace-root <root>`. |
| Stdin bridge | `extension/src/kaizenCli.ts` `kaizenStdinCommand`, called from `composerProfileStoreClient.ts:3` | `composer_profile_store.py` via `records.py:273-276` | One bounded JSON object on stdin, so Profile transfer passphrases never appear in argv, environment, or a temporary file. |

Two things do **not** cross, and the diagrams show that by omission.

The vector funnel is unreachable from the extension. `vector_store.py` is the only client seam to a shard (`vector_store.py:1-7`), it lives in the Python process, and the extension's derived-vector row reads the `derived_vectors` block off the daemon status payload instead — `vectorPlane.ts:10-14` states that reading `Q12 --action status` per poll would start or prolong a funnel, which ARC-063 forbids. The separate `vectorDataWarnings.ts:50` Q12 status read is the bell-warning path, and `code_vectors/status.py:87-89` records that this action reaches the control database only.

The webview never crosses the process boundary. It has no Node and no VS Code API; `webview/main.ts:28` acquires the postMessage handle and every fact it renders arrived through `chatRenderer.ts:32` and `chatRenderer.ts:166`.

## 6. Skills

Skills live in the external skills store; `.agents/skills` and `.claude/skills` are optional host-native surfaces. Edit the canonical store, not a copied mirror. The lifecycle axes (publication, host policy, surface validation) are defined in `Kaizen_System.md` section 7.

`SK7` requires one explicit `codex` or `claude` host, searches the latest validated project snapshot, rechecks the live `SKILL.md` and whole-package hashes, and returns full instructions without writing telemetry only when the selected-host surface is correct and its policy is `on`; every other state is excluded with a portable reason. Before bootstrap it returns an explicit unavailable result rather than forcing a write. Bootstrap sequence: `K1` for a fresh database; on an existing database, run `K1` to apply missing declared objects and reconcile identity-only drift in one transaction, then inspect `K2`. Use owner-approved `K1 --restamp-manifest` only for an explicitly reviewed identity repair after live objects classify with no missing or divergent shape; then run `SK6 --action plan` and apply only after reviewing that plan.

The management surface:

- `SK1` inventories packages, publication classification, and host surfaces without writing.
- `SK2` validates package, link, index, and freshness state without writing.
- `SK3` inspects, plans, or applies project link reconciliation.
- `SK4` inspects, plans, or applies the surfaced-skill index.
- `SK5` inspects host policy and plans, applies, or restores Claude project policy; Codex is audit-only.
- `SK6` plans or applies the Turso skill-context snapshot; `apply` writes only after the recomputed plan matches `--confirm-plan`.
- `SK8` reports DB-versus-live freshness separately from package and policy health.

Status and plan actions emit data only. Filesystem, settings, and database mutations require an explicit `apply` or `restore` action, owner approval, and the matching `plan_sha256`. Turso stores routing metadata and validated observations; Python tooling remains authoritative for packages, Git-remote classification, links, indexes, and host settings.

## 7. Verification Before Success

- Re-read the user request and the active Scope; check each acceptance criterion.
- Run relevant tests, formatters, linters, validators, or smoke commands; record proof artifacts and hashes where practical.
- Say what passed, failed, and was not run.
- Caveat: a repo-wide formatter can hit unrelated local scratch; prefer targeted checks on the Markdown you changed.

## 8. Public Surfaces

Tracked public docs explain the portable system and local harness, never private machine policy; private policy context belongs in the local data plane, loaded through `X5`. Before preparing public output, inspect tracked files, ignored/generated files intended for export, local DB exports and reports, personal paths, and secret-like strings.

## 9. First-Time Setup And Installer Contract

The one-file installers and their helper scripts all live in this `setup/` folder:

- Windows: `setup/Install-Agent-Kaizen.cmd` - a thin launcher that always hands a normal interactive run to a dedicated, clearly titled **elevated Windows PowerShell 5.1 window** via UAC (automation flags like `-SelfTest` / `-PlanOnly` / `-ListSteps` / `-NoPrompt` run inline instead). Before asking for a folder or tool decision, that PowerShell window explains that Agent Kaizen is a local Kaizen System implementation for improving AI coding-agent work and that `DEVROOT` is the parent folder for its managed tools, environments, projects, and setup logs. The installer then chooses `DEVROOT`, provisions managed Git and GitHub CLI (`gh`) according to the ownership choices below, installs Python into `DEVROOT\Python\Python312`, offers the developer-tool menu, clones the repo into `DEVROOT\agent-kaizen`, builds the shared venv, installs dependencies, generates the VS Code workspace and launcher, scaffolds an empty sibling `SKILLS` store, and initializes the DB.
- Windows Git/GitHub tools: Git is the required version-control program; `gh` is the separately selectable GitHub command-line client for authentication, pull requests, issues, Actions, releases, and API calls; GitHub Desktop is a separate graphical application whose bundled Git does not satisfy either managed-tool choice. The default is an installer-managed Git under `DEVROOT\Git` and an installer-managed `gh` under `DEVROOT\GitHubCLI`, even when PATH, a system installation, or GitHub Desktop exposes another copy. Interactive users may explicitly skip `gh`. Reusing an external Git or `gh` requires an explicit mode selection and exact executable path; detection alone never selects it.
- Developer tools + Turso: `pyturso` is the Python distribution installed by pip, while application code verifies it with `import turso`. A compatible prebuilt `pyturso` wheel is the no-local-Rust path: drop `pyturso-*.whl` in `DEVROOT\wheels` (or the repo's `wheels\`), or pass both `-PyTursoWheelUrl <https-wheel-url>` and `-PyTursoWheelSha256 <64-hex-sha256>`; either remote-wheel argument without the other is rejected because the wheel contains executable native code. The installer verifies the supplied hash, checks wheel tags against the venv or the Python interpreter this run will reuse, uses a compatible wheel without installing Rust or Visual Studio Build Tools for this dependency, and rejects a mismatched artifact. Without a compatible wheel, pip builds the same `pyturso` distribution from source and needs **Rust + Visual Studio Build Tools**. Rust's host package, the MSVC component, and Developer Shell architecture follow the native Windows x86/x64/ARM64 architecture. The tool menu offers that build toolchain up front and .NET SDKs / CMake / Node.js / VS Code as optionals installed at the end. Flags: `-WithRust -WithBuildTools -WithDotNet -WithCMake -WithNode -WithVSCode -NoDevTools`. A successful source build is cached back to `DEVROOT\wheels`. When Build Tools are installed, an `open-agent-kaizen-devshell.cmd` launcher (VS dev env + venv) is written to the repo.
- Linux/macOS: `setup/install-agent-kaizen.sh` - installs git + Python via the system package manager, clones the repo, then runs `setup/setup.sh` (which also runs standalone in an already-cloned repo).
- Claude subscription runtime: explicitly select `-WithClaudeRuntime` on Windows or `--with-claude-runtime` on Linux/macOS; automation may instead set `AK_WITH_CLAUDE_RUNTIME`. The CLI selection overrides the environment, the default is off, and accepted environment values are `1` / `true` / `enabled` and `0` / `false` / `disabled`. This provider selection is independent of `-NoDevTools` / `--no-dev-tools`, requires the exact managed Node/npm pair under `DEVROOT`, and performs no login or credential setup.
- Skills are optional and ship empty: `setup/link-skills.ps1` / `setup/link-skills.sh` clone a skills store you choose and link it into `.agents/skills` + `.claude/skills`.
- `setup/SetDevRoot.cmd` sets only the `DEVROOT` user environment variable.

Duplicated projects choose extension source ownership during installation: Windows uses `-ExtensionMode link|copy` with `-ExtensionId` and `-ExtensionDisplayName` for copy mode; POSIX uses `--extension-mode`, `--extension-id`, and `--extension-display-name`. The action-free plan reports project state (`ABSENT`, `MANAGED`, or `FOREIGN`), extension state, and the exact create/no-op/convert/deny action; without an explicit plan-JSON path it performs zero writes beneath `DEVROOT`. Duplicate apply on either platform shows the resolved topology and requires interactive confirmation or explicit `-AssumeYes` / `--assume-yes`; no-prompt/no-input alone cannot authorize mutation. Source discovery prefers the explicitly named project, otherwise accepts one eligible renamed direct child including a dot-prefixed child, and denies ambiguity. A matching managed rerun preserves copied docs/setup, wrappers, DB, skills, workspace files, copied extension customization, and the retained recovery link described below. Link-to-copy builds and validates a filtered sibling stage, exclusively renames the active master link to a random sibling quarantine, verifies the moved object, and only then commits the copy; an occupied destination preserves both the racer and quarantine and reports `RECOVERY REQUIRED`. After success the installer retains exactly one dot-prefixed inactive `.extension.ak-link-*` exact-master recovery link, prints its path and purpose, and creates no additional artifact on a warm `NOOP_COPY` rerun. Portable handle-bound deletion is unavailable across the implemented Windows, Linux, and macOS installer paths, so automatic pathname deletion would reopen a swap race; cleanup of this inactive recovery artifact is therefore an explicit owner-controlled filesystem action. Copy-to-link is denied. Copy mode requires an ID and display name distinct from the master and every valid visible or dot-prefixed direct-child `DEVROOT/<project>/extension/package.json`; a present manifest in an enumerated direct-child project fails closed when malformed, unreadable, or colliding, and foreign/reparse target topology also fails closed. This bounded direct-child manifest scan is the portable preflight authority: installers never inspect or write VS Code profiles, so confirm the copied `publisher.name` at VSIX install time because an already-installed identical ID is a replacement, not a side-by-side extension. The installer writes only the exact flat master pointer `{"version":1,"masterProject":"$DEVROOT/<folder>"}` beneath `DEVROOT/agent-kaizen-setup/`. The resolved `kaizenRoot` owns the toolkit, database, provider runtime, protocol, and daemon terminal; the open `workspaceRoot` remains authoritative for source/context/diff targets, process working directory, and workspace policy.

Installer UX contract:

- Explain Agent Kaizen and the role of `DEVROOT` before the first prompt. Before each choice, explain what the component does, whether it is required, its default, its destination, who owns updates, any user `PATH` effect, and what selecting or skipping it entails. Show the resolved installation plan before live changes begin.
- Every step must pre-flight validate (the Verify pillar applied to setup): detect an already-present, valid result and skip its download/install work, so a warm re-run is cheap and side-effect-free. Downloads reuse an already-downloaded valid file; installs check "already installed" before running; generated files are written only when their content changes; env writes only when the value differs. Do work only when validation fails, and re-validate after doing it. Existing Agent Kaizen and selected skill repositories are validated and reused without `fetch` or `pull` by default; `-UpdateExisting` explicitly enables fetch plus fast-forward update, while `-Ref` requests the main-repository fetch needed to resolve that ref.
- Choose or validate `DEVROOT` before tool bootstrap. Do not silently fall back to a system-drive dev root in automation; pass the intended root explicitly.
- Git is required and `-GitMode managed` is the default. Managed Git lives under `DEVROOT\Git`; managed `gh` lives under `DEVROOT\GitHubCLI`; `-GhMode managed` is the default and interactive users can explicitly choose `skip`. Their executable directories are prepended to the current process `PATH` and, unless `-NoUserEnvWrites` is set, to the persisted user `PATH`. Warm re-runs require the pinned managed version, repair the PATH entry, and reuse the installation when it validates. A missing, invalid, or version-mismatched managed root is replaced only after the pinned download is validated, extracted to staging, and executable/version-checked; failed promotion rolls back, and the previous invalid root is retained for diagnosis. Agent Kaizen owns these managed installations and their pinned-version updates.
- `-GitMode external -GitPath <git.exe>` and `-GhMode external -GhPath <gh.exe>` are explicit reuse contracts. Supplying `-GitPath` or `-GhPath` without its mode also selects external mode. The installer requires an absolute file path, validates the selected executable as the requested tool, and then uses it without claiming, relocating, updating, uninstalling, or adding it to the persisted user `PATH`. `-NoPrompt` never infers an external path: external mode without its path fails before installation work begins.
- Downloads are written to unique same-directory partial files, checked against the response length when the server supplies one and against the expected package shape, checked against SHA-256 whenever a pin or required caller hash exists, and only then atomically promoted to the canonical cache path. The digest of the promoted bytes is recorded beside the artifact and reported, so an artifact whose upstream cannot be pinned still carries a declaration afterwards. A cached artifact is reused only when it recomputes to a declared digest -- the caller's pin, or that record; shape and size alone never qualify one for reuse, and a cache entry with no declaration behind it is re-fetched rather than trusted. Invalid or incomplete artifacts are never executed; rejected partials and their reasons are retained under the setup work area for diagnosis.
- Logs and setup state live under `DEVROOT/agent-kaizen-setup/` (`DEVROOT\agent-kaizen-setup\` on Windows). Native command logs are under `logs/`. At the end of a live run, `setup-state.json` records `COMPLETE`, `PARTIAL`, or `FAILED`; resolved selection and update intent; Git and `gh` mode, exact path, reported version, source, provenance, architecture, and validation result; optional failures; and per-step results. The support bundle records the same provider decisions and validation evidence needed to diagnose a rerun.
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
setup\Install-Agent-Kaizen.cmd X:\dev -PlanOnly -NoNetwork -NoExternalActions -NoUserEnvWrites -EmitPlanJson X:\dev\agent-kaizen\AI\work\<run-id>\installer\installer-plan.json -NoPause
setup\Install-Agent-Kaizen.cmd X:\dev -SelfTest -NoNetwork -NoExternalActions -NoUserEnvWrites -NoPause
setup\Install-Agent-Kaizen.cmd X:\dev -WithClaudeRuntime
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
bash setup/install-agent-kaizen.sh "$HOME/dev" --plan-only --no-network --no-external-actions --no-user-env-writes --emit-plan-json "$HOME/dev/agent-kaizen/AI/work/<run-id>/installer/installer-plan.json"
bash setup/install-agent-kaizen.sh "$HOME/dev" --self-test --no-network --no-external-actions --no-user-env-writes --no-input
bash setup/install-agent-kaizen.sh "$HOME/dev" --with-claude-runtime
bash setup/setup.sh "$HOME/dev" --pyturso-wheel-url <https-wheel-url> --pyturso-wheel-sha256 <64-hex-sha256>
```

`--pyturso-wheel-url` and `--pyturso-wheel-sha256` (environment: `AK_PYTURSO_WHEEL_URL`, `AK_PYTURSO_WHEEL_SHA256`) are the POSIX twin of `-PyTursoWheelUrl` / `-PyTursoWheelSha256`: either without the other is rejected before the first step runs, because a wheel contains executable native code. The digest is verified on a temporary file and the wheel reaches the cache only after it matches; a cached wheel whose digest no longer recomputes is quarantined and the run stops rather than continuing from it. `https://sh.rustup.rs` is a rolling redirect the repository cannot pin, so the rustup script is verified by shape and size and is executed only when that verification passes. The digest it verified with is then recorded and reported, so a later run refuses a cached script that no longer recomputes to it rather than executing it on shape alone; set `AK_RUSTUP_INIT_SHA256` to pin it outright for a reproducible toolchain install.

Optional installers (`install-pytorch`, `install-ollama`, `install-comfyui`, and `link-skills`) follow the same plan/list/self-test/safety flag pattern. Python-based optional installers should prefer the shared venv at `DEVROOT/Python/venvs/kaizen` unless the caller passes an explicit Python override.

Local model runtimes are DEVROOT-managed: `install-ollama` and the llama.cpp profile flow place versioned runtime profiles under `DEVROOT` (per-platform directories with `active.json` selection pointers) so the owner controls exactly which fork and version of each runtime serves models. Fleet & Engines discovers, selects, and starts the active profile in a visible user-stoppable terminal (ARC-018); system or PATH installs of Ollama are not used and must not run — they occupy `127.0.0.1:11434` and the selected DEVROOT runtime correctly refuses an occupied port. The chat Model catalog populates only while the selected runtime is running; a stopped runtime renders "Runtime not running - start it in Fleet & Engines" in the Model selector.

Windows Sandbox notes:

- Windows Sandbox is an edge-case test harness. A ready-made, generic template lives at [`tests/windows-sandbox-template.wsb`](../tests/windows-sandbox-template.wsb) - launch it, or adapt its commented `MappedFolder` to test local installer/repo changes.
- **Disabling Smart App Control in the `.wsb` `LogonCommand` is the key** that lets the installer succeed: recent Windows 11 base images ship SAC in Enforce mode, which silently blocks the per-user Python MSI child and unsigned native modules. The template sets `HKLM\SYSTEM\CurrentControlSet\Control\CI\Policy\VerifiedAndReputablePolicyState=0` + `CiTool.exe -r` (and disables Defender realtime) at logon. If SAC still shows enabled, close and relaunch the `.wsb` once.
- Keep sandbox mappings **minimal** — map only a small staging folder (never a whole git repo; junctions and size destabilize the sandbox). The installer clones the repo fresh, so it does not need the repo mapped.
- Use an explicit writable `DEVROOT`.
- It is fine for the installer source or repo source to be a read-only mapped folder; writes should go under `DEVROOT`.
- The winget bootstrap runs in the elevated PowerShell payload session, registration-first: it runs `Add-AppxPackage -RegisterByFamilyName -MainPackage Microsoft.DesktopAppInstaller_8wekyb3d8bbwe` before any download, which enables winget when the App Installer's framework dependencies are already staged (a warm sandbox). In a truly fresh sandbox that registration fails (`0x80073CF9`) because the bundle's frameworks (VCLibs `14.0.33519.0`, UI.Xaml, WindowsAppRuntime 1.8) are not staged; the fallback then installs the Windows App Runtime 1.8 redist (`windowsappruntimeinstall`), retries the same registration, and finally downloads Desktop VCLibs + UI.Xaml + the App Installer bundle (`Repair-WinGetPackageManager` is skipped in Sandbox where it fails `0x80070005`). winget is optional: managed Git, managed `gh`, and Python have DEVROOT-directed download paths.
- PortableGit's self-extractor, the Windows App Runtime installer, Python's WiX-burn bootstrapper, and Visual Studio Build Tools use `Start-Process -Wait -PassThru`; Windows PowerShell waits for each full process tree and records its real `Process.ExitCode` before on-disk validation continues. Python is installed into `DEVROOT\Python\Python312` with `/quiet InstallAllUsers=0 TargetDir=... PrependPath=0` and `/log`; the diagnostic (`python-install-*.log`) is written under the setup `logs/` folder and mirrored by `AK_LOG_MIRROR`. The shared venv is built from it at `DEVROOT\Python\venvs\kaizen`.
- The pinned `pyturso` distribution imports as `turso`. A compatible prebuilt wheel avoids a local Rust/Build Tools install; without one, pip compiles it from source with that toolchain. Smart App Control Enforce may block unsigned binaries; the installer detects and warns about SAC in preflight but does not halt.
- Set `AK_LOG_MIRROR` (or map a writable `C:\ak-logs` in the `.wsb`) to copy the setup logs out of the ephemeral sandbox before it closes.

Human-facing install steps are in the repo [`README.md`](../README.md).

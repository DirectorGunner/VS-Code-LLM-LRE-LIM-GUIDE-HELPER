# kaizen.py manage engines reprose

[Area index and available verbs](CLI_MANAGE_engines.md).

Reproses and conforms documentation for use by inference models: technical manuals become skill reference material, and documentation becomes more appropriate for model consumption once retrieval and graph relationships choose which file a model loads into context. Creates, renames, deletes, lists, searches and runs reprose campaigns, whose Codex or Claude Code workers under an AI controller rewrite a folder of Markdown documents and conform it into a skill whose folder and file names say what each file holds, and shuts down, stops and recovers their launches and previews and activates their content templates. Use to reprose or conform documentation, or to control a running campaign.

Quick start: existing campaign, one-file Codex trial. Windows PowerShell from $KAIZEN, the tool root:
    $env:PYTHONIOENCODING = "utf-8"
    $reprosePython = "$env:DEVROOT/Python/venvs/kaizen/Scripts/python.exe"
    & $reprosePython kaizen.py manage engines reprose --search_campaigns "cpp api" --output_json
    $reproseCampaign = "work/<campaign ID>"
Set $reproseCampaign to the selected campaigns[].work_folder from the search result. Skip creation for an existing campaign. Search takes ONE quoted string; its whitespace-separated terms must all match. --list_campaigns --output_json lists all known campaigns without prompts.
    & $reprosePython kaizen.py manage engines reprose --campaign "$reproseCampaign" --provider codex --background --workers 1 --max_files 1 --dry_run --output_json
    $reproseLaunch = & $reprosePython kaizen.py manage engines reprose --campaign "$reproseCampaign" --provider codex --background --workers 1 --max_files 1 --output_json | ConvertFrom-Json
Preview returns PREVIEW without model calls, claims, controllers or campaign database writes; Claude discovery may run local --version probes. Remove only --dry_run to launch. Preview checks retained launch ownership too; a real launch automatically reconciles proven controller handoffs and keeps their evidence under process/controllers/launcher-receipts. For Claude use --provider claude in both commands. Check $LASTEXITCODE immediately after each command; on a nonzero result, inspect its code, message and required_action before retrying.

Observe the controller and work:
    & $reprosePython kaizen.py manage gui monitor --reprose --campaign-root "$reproseCampaign"
    Get-Content -LiteralPath $reproseLaunch.controllers[0].log -Tail 30 -Wait
STARTED and a PID mean the background process launched; they do not prove AI readiness or completion. The returned controllers array contains each PID, command and log path; inspect every log for multiple controllers. The log event controller-ready records successful AI admission; controller-end records the terminal stop_reason. A historical ready event is not current liveness: the GUI AI controllers line shows the verified current model and working/standby state. Opening the GUI only observes; it does not launch an AI controller or workers. Ctrl+C ends Get-Content log watching, not the background campaign.

Create only when no campaign exists:
    & $reprosePython kaizen.py manage engines reprose --create_campaign "<campaign name>" --input_dir "work/<source>" --mode span --output_json
The campaign name is 3 to 4 lowercase nouns joined by underscores, such as cpp_api_docs. The command creates generation/reprose/campaigns/<yyyyMMddHHmm>_<name>/ for the campaign files and work/<yyyyMMddHHmm>_<name>/ for its work, and returns that campaign ID, which --rename_campaign and --delete_campaign take. Replace angle-bracket placeholders with real values; quote paths containing spaces. Input is an existing readable Markdown document directory and is never written. file mode authors whole documents; span mode retains per-span work across interruptions. For --shards N, join each returned shard folder, work/<campaign ID>/shard-N, separately.

Rename or delete a campaign:
    & $reprosePython kaizen.py manage engines reprose --rename_campaign "<campaign ID>" "<campaign name>" --output_json
    & $reprosePython kaizen.py manage engines reprose --delete_campaign "<campaign ID>" --output_json
Rename changes only the campaign's name: its ID, both folders and every campaign file stay, and listing, search, launch, stop, recovery, the supervisor and the monitor show the new name. Delete writes its question to stderr and reads one line from stdin: yes removes generation/reprose/campaigns/<campaign ID>/, then the campaign's row and tasks in the campaign database, and any other answer keeps the campaign. The work folder and the source documents stay. Delete refuses while a controller is live on the campaign.

Continuous work and both providers:
    & $reprosePython kaizen.py manage engines reprose --campaign "$reproseCampaign" --provider codex --background --workers 2 --output_json
    & $reprosePython kaizen.py manage engines reprose --campaign "$reproseCampaign" --provider claude --background --workers 2 --output_json
Run either command alone or one of each concurrently on the same campaign. Avoid duplicating an already running launch. Providers share disjoint file claims and the machine worker cap. Omit --max_files for continuous work; a controller waits while other controllers hold files of its shard and ends when nothing there is ready or claimed. Add --controllers N only with --background; N is 1..64 and --workers applies to EACH controller. --max_files also applies per controller, counts failed claims, and allows configured repairs within each file. Omit --background for one foreground controller; --output_json then stays silent until the final result.

Settings and prerequisites:
Use an installed, authenticated Codex or Claude Code CLI for the selected provider. Either invoking harness can select either provider explicitly. On Windows, Claude discovery compares the native user installation, current saved PATH and inherited PATH, then selects the newest verified CLI. The result's provider_executable gives its path, version and discovery source; both controller and runners use that selected executable. A stale terminal PATH needs no manual overlay. REPROSE_CLAUDE_EXECUTABLE can explicitly pin an existing absolute executable path. Discovery does not install software, modify PATH or verify account/model access.

In configuration.toml, [reprose_engine.codex] and [reprose_engine.claude] each set enabled, runner_model, runner_effort, controller_model, controller_effort, and max_workers_per_controller. The AI controller must authorize readiness before runners start and stays on standby between supervision calls. Omitted --workers uses the provider's configured cap, bounded by [reprose_engine].max_total_workers; existing controllers consume that shared capacity. Overrides cannot enable a disabled provider or exceed either cap. Changed settings apply to new controllers.

Stop, set-aside files and purge:
    & $reprosePython kaizen.py manage engines reprose --shutdown "$reproseCampaign" --output_json
Shutdown asks all live controllers on this campaign, including both providers, to stop claiming and finish in-flight work. It returns before draining finishes; wait for terminal logs and no live controller in the GUI before relaunching. For immediate guarded termination:
    & $reprosePython kaizen.py manage engines reprose --stop "$reproseCampaign" --output_json
Inspect absence_proven, ownership_retained and termination_failures in the stop result; a request alone does not prove cleanup. After clean termination, repeat the chosen --campaign launch: the files a stopped controller held return to ready when its row ends or their leases lapse, so no separate recovery command is needed. If a run ends blocked, inspect last_result and required_action before retrying.
A file whose output is rejected twice is set aside with its findings while other files proceed; a run whose remaining work is only set-aside files ends set-aside. Status lists the set-aside files by the --rel value reprocess takes, and reprocess inspects one:
    & $reprosePython -m kaizen_components.reprose_engine.campaign.campaign_commands --campaign "$reproseCampaign/campaign.json" status
    & $reprosePython -m kaizen_components.reprose_engine.campaign.campaign_commands --campaign "$reproseCampaign/campaign.json" reprocess --rel "<set-aside file>"
After fixing the cause, repeat reprocess with --apply to return the file to ready, then repeat the chosen launch. This helper takes --campaign BEFORE its subcommand, and reprocess launches no workers. Once every task is done or skipped and no controller is live, purge deletes the campaign's rows from the campaign database; both campaign folders stay:
    & $reprosePython -m kaizen_components.reprose_engine.campaign.campaign_commands --campaign "$reproseCampaign/campaign.json" purge
For controller-paused, unavailable providers, tool drift, ownership blocks or unproven cleanup, follow the returned required_action; do not retry blindly or delete campaign evidence.
For DENIED_ENGINE_LAUNCH, recovery_findings names each unresolved journal, its PIDs and missing evidence. Old journal age or a missing PID alone does not prove descendant cleanup. Proven handoffs and startup refusals heal on the next launch without manual journal edits. Windows background controllers wait for the launch to commit before campaign work. If the launcher is interrupted before commit, the next launch automatically settles its exact owned startup jobs and preserves recovery receipts. A committed running controller is never cancelled by this recovery. To check and repair launch records without spending provider usage or starting work:
    & $reprosePython kaizen.py manage engines reprose --recover_launches "$reproseCampaign" --dry_run --output_json
    & $reprosePython kaizen.py manage engines reprose --recover_launches "$reproseCampaign" --output_json
PREVIEW changes nothing; RECOVERED means launch recovery passed, with retired_receipts naming preserved evidence. Recovery starts no controllers or runners, claims no files and requires no provider selection. It does not clear a stop request. If evidence is incomplete, the denial names the remaining findings.

Argument rules:
Select exactly ONE action: --create_campaign, --rename_campaign, --delete_campaign, --list_campaigns, --search_campaigns, --campaign, --recover_launches, --shutdown, --stop, --list_templates, --validate_templates, --explain_content, --preview_templates or --activate_templates. Use --flag VALUE or --flag=VALUE for value-taking flags; switches take no value. Do not repeat flags.
--rename_campaign takes two values as two arguments, <campaign ID> <campaign name>, and has no = form. --input_dir/--mode/--shards belong to --create_campaign; --limit belongs to listing/search; provider/worker/launch flags belong to --campaign. --dry_run accompanies --campaign or --recover_launches. Campaign listing can be incomplete: complete=false and warnings identify excluded directories while readable results remain usable. Run this help as kaizen.py manage engines reprose --help, without preceding action flags.

Content templates: inspect classification before spending model usage. All diagnostic actions work without provider credentials or CLIs.
    & $reprosePython kaizen.py manage engines reprose --list_templates --output_json
    & $reprosePython kaizen.py manage engines reprose --validate_templates --output_json
    & $reprosePython kaizen.py manage engines reprose --explain_content "$reproseCampaign" --rel "library-api/references/encoding.md" --output_json
    & $reprosePython kaizen.py manage engines reprose --preview_templates "$reproseCampaign" --output_json
Definitions live in kaizen_components/reprose_engine/content_templates/. profiles.toml selects the default profile and enabled packs; new files in those packs are discovered automatically.

Add positive, negative and mixed fixtures, validate, inspect ownership, then preview. Explain uses current repository definitions; a running campaign keeps its retained snapshot. Templates also control prose-unit eligibility, short fragments and runner request/repair presentation. Explain includes ordered editable/immutable parts and policy decisions.

The preview lists changed protected/rewriteable ranges and assignment_changes (including grouping), reports incomplete reads, and returns next_command for exact activation. Inspect those changes before running next_command. Activation requires settled controllers and does not launch work. For an initial catalog migration, pass --baseline_report <ownership.jsonl.gz> from the pre-migration capture in both preview and activation; subsequent activations use the retained baseline automatically.

To roll back definitions, preview with --catalog_sha256 <retained-digest>, inspect the ownership changes, then run the returned activation command. Matching algorithms remain the installed engine version.

These are separate action flags: do not add --campaign, --provider, --workers, --background or --dry_run to a template action. --list_templates and --validate_templates are switches; the other template actions take one campaign path. Use --output_json for noninteractive output, and check $LASTEXITCODE. A successful diagnostic is not a completed document.

Usage: `kaizen.py manage engines reprose [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit one JSON document; foreground work stays silent until the controller ends; --background returns launch details immediately after startup |
| `--create_campaign` | `<campaign name>` | action: 3 to 4 lowercase nouns joined by underscores; requires --input_dir; creates generation/reprose/campaigns/<ID>/ and work/<ID>/, where the ID is <yyyyMMddHHmm>_<name>, and returns that ID |
| `--input_dir` | `<directory>` | required with --create_campaign; existing readable Markdown source directory; never written |
| `--shards` | `<N>` | with --create_campaign; positive integer, omitted creates one campaign folder; split into N shards, shard-0..N-1 below both campaign folders, and join each separately |
| `--mode` | `<file\|span>` | with --create_campaign; file (default) authors whole documents; span banks per-span work across interruptions. Accepted values: file \| span. |
| `--rename_campaign` | `<campaign ID> <campaign name>` | action: two values; records a new name for the campaign; its ID, folders and files stay |
| `--delete_campaign` | `<campaign ID>` | action: after a typed yes on stdin, removes generation/reprose/campaigns/<campaign ID>/; the work folder and source documents stay; refuses while a controller is live |
| `--list_campaigns` | flag | action switch; lists known campaigns, N/Q pagination on a terminal; --output_json returns without prompts |
| `--search_campaigns` | `"<terms>"` | action: one quoted string; every whitespace-separated term must match the campaign ID, name or skill, case-insensitively |
| `--limit` | `<N>` | with --list_campaigns or --search_campaigns; positive integer; omitted returns all matches |
| `--campaign` | `<path>` | action: join an existing campaign.json or its directory; foreground by default; explicit --provider avoids harness detection |
| `--provider` | `<codex\|claude>` | with --campaign; selects both AI controller and runner provider; omitted detects the invoking harness |
| `--workers` | `<N>` | with --campaign; positive integer per controller; omitted uses its provider cap bounded by the total cap; the workers of live controllers count |
| `--background` | flag | with --campaign; switch: detach and return controller PIDs/logs; STARTED does not mean AI readiness or completion |
| `--controllers` | `<N>` | with --campaign --background only; 1..64, default 1; N times workers must fit the total cap |
| `--max_files` | `<N>` | with --campaign; positive integer of newly claimed files per controller, including failed files; omitted works continuously |
| `--dry_run` | flag | with --campaign or --recover_launches; switch: check without changes; --campaign also previews --background/--controllers when supplied; no model calls, processes, claims or campaign database writes |
| `--recover_launches` | `<path>` | action: reconcile proven launch records with retained receipts; accepts campaign.json or its directory; no model calls or work; --dry_run checks without changes |
| `--shutdown` | `<path>` | action: drain all campaign controllers; accepts campaign.json or its directory; returns before draining ends |
| `--stop` | `<path>` | action: guarded immediate stop of campaign controller trees; accepts campaign.json or its directory; inspect cleanup result before relaunch |
| `--list_templates` | flag | list active template IDs, definitions, profiles and catalog identity; no provider access |
| `--validate_templates` | flag | validate definitions and run fixtures; nonzero on failure; no campaign writes or provider access |
| `--explain_content` | `<campaign>` | explain one source file under the current repository catalog; accepts a campaign directory or campaign.json; read-only |
| `--preview_templates` | `<campaign>` | compare complete campaign ownership, editable assignments and unit grouping against its retained baseline; no claims, provider access or campaign changes |
| `--activate_templates` | `<campaign>` | activate the exact complete preview after controllers settle; retains snapshots, baseline and historical completion identities |
| `--rel` | `<manifest-relative-path>` | exact source relation including the skill prefix, such as library-api/references/encoding.md |
| `--baseline_report` | `<path>` | optional ownership JSONL or JSONL.GZ captured before migration; required for a campaign without a retained catalog/baseline |
| `--preview_sha256` | `<sha256>` | digest returned by a complete preview; changed definitions, source, baseline or campaign authority require a new preview |
| `--catalog_sha256` | `<sha256>` | select a retained campaign catalog for rollback; omitted selects the repository definitions |

Example: `kaizen.py manage engines reprose --campaign "work/<campaign ID>"`

One argument selects the action per invocation; `--help` explains them all.

| Argument | Requires | Purpose |
| --- | --- | --- |
| `--create_campaign` | a campaign name of 3 to 4 lowercase nouns joined by underscores; `--input_dir` | Creates a campaign from the documents under `--input_dir`, which is never written. The campaign ID is `<yyyyMMddHHmm>_<name>`: `generation/reprose/campaigns/<campaign ID>/` holds `campaign.json`, `manifest.json` and `policy.json`, and `work/<campaign ID>/` holds the campaign's work. The campaign database records the campaign, its name and one author task per manifest file. The answer holds the ID, the name and both folders. The succession supervisor creates a missing campaign through the same creation path. |
| `--shards` | `--create_campaign`, a positive count | Splits the input into shards, `shard-0` to `shard-N-1` below both campaign folders, sharing one campaign ID. Files are dealt largest-first onto the lightest shard; every shard receives a file. Controllers join each shard subject to the configured shared worker cap. The monitor groups shards by campaign ID. |
| `--mode` | `--create_campaign`, `file` or `span` | Sets the campaign's authoring mode. `file` rewrites whole documents and is the default; `span` banks per-span rewrites that survive interruption, suited to documents too large to finish in one call. |
| `--rename_campaign` | `<campaign ID> <campaign name>`, two values | Records a new name for a registered campaign in the campaign database, the only store of its name. The ID, both folders and every campaign file stay; listing, search, launch, stop, recovery, the supervisor and the monitor show the new name. |
| `--delete_campaign` | a registered campaign ID; `yes` on stdin | Asks on stderr, naming the ID, the name, the campaign-files folder and its file count, and reads one line from stdin. `yes` removes `generation/reprose/campaigns/<campaign ID>/`, then the campaign's row and tasks in the campaign database; any other answer refuses with `DENIED_ENGINE_DELETE_NOT_CONFIRMED`. The work folder and the source documents stay. A live controller refuses before the question and again after the answer; a source root inside the campaign-files folder refuses before the question. |
| `--list_campaigns` | - | Lists readable campaigns a page at a time, each with its stage and task counts; N shows the next page, Q exits pagination. A campaign folder the campaign database does not hold is marked unregistered, and a registered campaign whose campaign.json is gone is marked missing. Inaccessible directories are excluded with warnings; JSON complete=false marks an incomplete inventory. |
| `--search_campaigns` | basic search terms | Keyword search over the campaign ID, name and skill; every given term must match, case-insensitive. |
| `--limit` | `--list_campaigns` or `--search_campaigns` | Bounds how many campaigns a listing or a search returns. Every matching campaign is listed when the flag is omitted. |
| `--campaign` | path to campaign.json or its directory | Works the named campaign in the foreground unless `--background` or `--dry_run` is selected. `--provider` selects Codex or Claude; omission detects the invoking harness. Multiple providers and controllers claim disjoint files through the campaign database, `db/reprose.db`. Each controller joins with its workers under `reprose_engine.max_total_workers` in `configuration.toml`, which the live controllers in that database share. Insufficient capacity is refused with `DENIED_ENGINE_LANE_BUDGET`, naming holders and free capacity. A campaign the database does not hold is refused before work starts. |
| `--provider` | `--campaign`, `codex` or `claude` | Selects the controller and runner provider independently of the invoking harness. Run one invocation for each provider against the same campaign to use both concurrently. Omission detects the invoking harness. |
| `--workers` | `--campaign`, a positive integer within the configured caps | Overrides this controller's worker count. Omitted uses the provider's `max_workers_per_controller`, bounded by `max_total_workers`. Overrides cannot bypass a disabled provider or either cap. |
| `--background` | `--campaign` | Starts detached controller processes and returns process IDs, exact commands and log paths. Startup is not worker admission or campaign completion: inspect the returned logs for each child's shared-cap admission and progress. |
| `--controllers` | `--campaign --background`, integer 1 through 64 | Sets the detached controller count (default 1). Each controller uses `--workers` or its provider default; their combined requested workers must fit the total cap. Existing controllers still consume shared capacity. |
| `--max_files` | `--campaign`, a positive integer | Bounds newly claimed files per controller, including failed files. Repairs remain within that file. Use --workers 1 --max_files 1 for a small trial. The controller exits after the bound; omission works continuously. |
| `--dry_run` | `--campaign` or `--recover_launches` | With --campaign, validates campaign authority, that the campaign database holds the campaign, settings and launch recovery, then previews selected provider, model settings, worker counts and commands. With --recover_launches, checks only retained launch evidence without changing files. Neither form makes model calls, starts processes, claims files or writes the campaign database. Capacity is admitted when actual controllers join. |
| `--recover_launches` | path to campaign.json or its directory | Reconciles proven launch handoffs or startup refusals and retains receipts under process/controllers/launcher-receipts, without starting controllers, loading provider settings or claiming work. --dry_run checks the same evidence without changes. Unproven ownership returns DENIED_ENGINE_LAUNCH with recovery_findings and required_action; it never deletes unresolved evidence. |
| `--shutdown` | path to the campaign json file | Records a stop request in the campaign database on the row of every controller of the campaign shard that has not ended; each live controller stops claiming new files, finishes in-flight work, then exits. A later join continues incomplete work. |
| `--stop` | path to the campaign json file | Stops process trees only after validating the recorded process birth identity and live ownership. Missing evidence refuses termination. Ending a controller's row, which returns the files its workers held to ready, requires proven descendant absence; uncertain cleanup keeps the row, and its files return to ready once their leases lapse. |
| `--list_templates` | action switch | list active template IDs, definitions, profiles and catalog identity; no provider access |
| `--validate_templates` | action switch | validate definitions and run fixtures; nonzero on failure; no campaign writes or provider access |
| `--explain_content` | `--rel` | explain one source file under the current repository catalog; accepts a campaign directory or campaign.json; read-only |
| `--preview_templates` | action | compare complete campaign ownership, editable assignments and unit grouping against its retained baseline; no claims, provider access or campaign changes |
| `--activate_templates` | `--preview_sha256` | activate the exact complete preview after controllers settle; retains snapshots, baseline and historical completion identities |
| `--rel` | `--explain_content` | exact source relation including the skill prefix, such as library-api/references/encoding.md |
| `--baseline_report` | `--preview_templates` or `--activate_templates` | optional ownership JSONL or JSONL.GZ captured before migration; required for a campaign without a retained catalog/baseline |
| `--preview_sha256` | `--activate_templates` | digest returned by a complete preview; changed definitions, source, baseline or campaign authority require a new preview |
| `--catalog_sha256` | `--preview_templates` or `--activate_templates` | select a retained campaign catalog for rollback; omitted selects the repository definitions |

### Reprose configuration and set-aside files

`configuration.toml` is the settings authority. `[reprose_engine.codex]` and `[reprose_engine.claude]` each declare six keys: `enabled`, `runner_model`, `runner_effort`, `controller_model`, `controller_effort`, and `max_workers_per_controller`. Runner settings choose span/file authoring calls. Controller settings choose the AI supervisor, which must authorize readiness before any runner starts or claims work. It reviews outcomes and can pause new claims; deterministic verification still decides acceptance. The supervisor is working during its provider calls and on standby between calls.

`[reprose_engine]` declares `max_total_workers`, `call_timeout_seconds`, `task_timeout_seconds`, `max_repairs`, `provider_failure_limit`, `automatic_relaunch_limit`, `refresh_ms`, `history_limit`, `heartbeat_seconds`, and `stale_seconds`. Explicit invocation overrides take precedence where supported; admission caps and disabled-provider checks still apply. New controllers read the current file; an active provider call is not silently switched to another model.

A file whose output the verifier rejects returns to ready behind fresh work, and a second rejection sets it aside with its findings; a file whose packet cannot be built is set aside at once. Other files proceed. When nothing else in its shard is ready or claimed, each set-aside file is offered once more with its verdicts cleared. A controller with nothing to claim waits while other controllers still hold files of its shard, and ends when nothing there is ready or claimed: `complete`, or `set-aside` when only set-aside files remain. `automatic_relaunch_limit` bounds how often the supervisor relaunches a controller that ended `blocked`.

Inspect a set-aside file with the project interpreter and `-m kaizen_components.reprose_engine.campaign.campaign_commands --campaign <campaign.json> reprocess --rel <exact-manifest-rel>`, which shows its state and verdict count. After fixing the cause, add `--apply` to return it to ready for the next controller; the command itself never launches one.

### Reprose reprocessing

Use the project interpreter and `-m kaizen_components.reprose_engine.campaign.campaign_commands --campaign <campaign.json> reprocess --rel <exact-manifest-rel>` to inspect one rejected, damaged, set-aside or skipped file. A finished file returns only when its completion record no longer validates or the current verifier rejects its accepted patches, so a clean completion is refused, and applying to it also needs `--completion-sha256 <digest>`, the digest of its current completion record that inspection shows. Add `--apply` to return the file to ready. The command never launches a runner or changes pins.

Applying returns the file's author task to ready in one database transaction with its verdicts cleared, and keeps its previous state and completion record as an event. A file a worker holds, a file already waiting to be authored, and a relation that is not an exact manifest entry are refused.

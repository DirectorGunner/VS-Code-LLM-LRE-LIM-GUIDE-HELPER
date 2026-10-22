# kaizen-language-pack {"kind":"language_pack","language":"english","schema_version":1,"role":"messages"}
"""English help, denial and recovery sentences for kaizen_components/manage."""

PACK = {
    'field.repair_empty_planning': 'repair_empty_planning',
    'runtime.manage.database.empty_planning_records': 'retain populated planning records and use a reviewed migration that preserves them; empty planning repair cannot remove columns while records exist',
    'runtime.manage.database.empty_planning_boolean': 'set repair_empty_planning to true or false',
    'deny.gotcha_permission_not_confirmed': "obtain the project owner's explicit permission to {action} this exact GOTCHA, then rerun and answer {affirmative} at the prompt",
    'help.input.manage.definitions.create': 'Required combinations:\n1. Save a draft: request_id, target=item, item, path and document.\n2. Publish with --apply: request_id and application. Draft fields are not accepted.',
    'help.input.manage.definitions.edit': 'Required combinations:\n1. Edit an item: request_id, target=item, item, path and document. Item requires entity_id, expected_revision_id and the fields to change. Omitted authored fields are retained.\n2. Change numbering, order or location: request_id, target=number/order/move, assignments and documents.\n3. Publish with --apply: request_id and application.',
    'help.input.manage.definitions.hash': 'Required combinations:\n1. Check: omit --input_json and --apply; selectors choose the source and state.\n2. Publish with --apply: request_id and application.\n3. Recover with --apply: request_id and recovery=resume/restore.\n4. Restore published bytes with --apply: request_id and repair.\nApplication, recovery and repair are separate payload modes.',
    'help.input.manage.definitions.sync': 'Required combinations:\n1. Draft supplied Markdown items: request_id, source_path, path and document; first_order is optional (default 1).\n2. Record the existing published corpus: request_id and published_snapshot=true, without --apply.\n3. Prepare project source conversion: request_id and migrate_sources, without --apply.\n4. Publish approved items with --apply: request_id and application.',
    'help.input.manage.rules.create': 'Required combinations:\n1. Save a draft: request_id, target=item, item, path and document.\n2. Publish with --apply: request_id and application. Draft fields are not accepted.',
    'help.input.manage.rules.edit': (
        'Required combinations:\n1. Edit an item: request_id, target=item, item, path and document. Item requires entity_id, expected_revision_id and the fields'
        ' to change. Omitted authored fields are retained.\n2. Change numbering, order or location: request_id, target=number/order/move, assignments and '
        'documents.\n3. Publish with --apply: request_id and application.\n4. Project conversion with --apply: request_id and migration.\n5. Retire a converted '
        'machine instruction archive with --apply: request_id, retire_archive_id, conversion_archive_id and dispositions; --scope machine is required.'
    ),
    'help.input.manage.rules.hash': 'Required combinations:\n1. Check: omit --input_json and --apply; selectors choose the source and state.\n2. Publish with --apply: request_id and application.\n3. Recover with --apply: request_id and recovery=resume/restore.\n4. Restore published bytes with --apply: request_id and repair.\nApplication, recovery and repair are separate payload modes.',
    'help.input.manage.rules.sync': (
        'Required combinations:\n1. Draft supplied Markdown items: request_id, source_path, path and document; first_order is optional (default 1).\n2. Record '
        'the existing published corpus: request_id and published_snapshot=true, without --apply.\n3. Prepare project source conversion: request_id and '
        'migrate_sources, without --apply.\n4. Publish approved items with --apply: request_id and application.\n5. Apply design HTML: --apply with request_id, '
        'source_path and application.\n6. Preserve machine instruction evidence: --scope machine with request_id and preserve_stored_instructions=true, without '
        '--apply.\n7. Draft preserved machine instructions: --scope machine with request_id and convert_archive_id, without --apply.\n8. Record a configured '
        "source's current spans as drafts chained to each item's head: request_id and path alone, without --apply."
    ),
    'help.leaf.manage.cli.commands': (
        'The reference holds the root, the family pages, and area folders containing an area index and one complete page per verb. Regenerate removes stray files only from the selected tree, preserving other '
        'language trees and their empty folders. Unsafe paths and filename collisions are refused before any write.\n'
        '\n'
        'Select one action: --regenerate or --check. No action displays this help. The two actions cannot be combined.'
    ),
    'help.leaf.manage.database.prune': 'Select one action: --abandoned_work. No action displays this help.',
    'help.leaf.manage.database.schema': 'Select one action: --regenerate or --check. No action displays this help. The two actions cannot be combined.',
    'help.leaf.manage.definitions.edit': 'Item changes require entity_id and expected_revision_id. --apply takes request_id and application; document edits are approved Scope operations.',
    'help.leaf.manage.definitions.hash': '--apply requires an exact approved application, or request_id plus recovery resume or restore. Draft writes calculate hashes automatically.',
    'help.leaf.manage.definitions.return': (
        "Use --id with an entity, revision or document-qualified display ID; --state draft or history selects unpublished or historical revisions. --document_id alone returns that document's published "
        'revision: path, metadata, framing, file_sha256 and ordered members.'
    ),
    'help.leaf.manage.definitions.search': 'Use --case_sensitive for exact letter case. Results are bounded navigation; `manage definitions return` retrieves exact text.',
    'help.leaf.manage.engines.reprose': (
        'Quick start: existing campaign, one-file Codex trial. Windows PowerShell from $KAIZEN, the tool root:\n    '
        '$env:PYTHONIOENCODING = "utf-8"\n    $reprosePython = "$env:DEVROOT/Python/venvs/kaizen/Scripts/python.exe"\n '
        '   & $reprosePython kaizen.py manage engines reprose --search_campaigns "cpp api" --output_json\n    '
        '$reproseCampaign = "work/<campaign ID>"\nSet $reproseCampaign to the selected campaigns[].work_folder from '
        'the search result. Skip creation for an existing campaign. Search takes ONE quoted string; its '
        'whitespace-separated terms must all match. --list_campaigns --output_json lists all known campaigns without '
        'prompts.\n    & $reprosePython kaizen.py manage engines reprose --campaign "$reproseCampaign" --provider '
        'codex --background --workers 1 --max_files 1 --dry_run --output_json\n    $reproseLaunch = & $reprosePython '
        'kaizen.py manage engines reprose --campaign "$reproseCampaign" --provider codex --background --workers 1 '
        '--max_files 1 --output_json | ConvertFrom-Json\nPreview returns PREVIEW without model calls, claims, '
        'controllers or campaign database writes; Claude discovery may run local --version probes. Remove only '
        '--dry_run to launch. Preview checks retained launch ownership too; a real launch automatically reconciles '
        'proven controller handoffs and keeps their evidence under process/controllers/launcher-receipts. For Claude '
        'use --provider claude in both commands. Check $LASTEXITCODE immediately after each command; on a nonzero '
        'result, inspect its code, message and required_action before retrying.\n\nObserve the controller and work:\n  '
        '  & $reprosePython kaizen.py manage gui monitor --reprose --campaign-root "$reproseCampaign"\n    Get-Content '
        '-LiteralPath $reproseLaunch.controllers[0].log -Tail 30 -Wait\nSTARTED and a PID mean the background process '
        'launched; they do not prove AI readiness or completion. The returned controllers array contains each PID, '
        'command and log path; inspect every log for multiple controllers. The log event controller-ready records '
        'successful AI admission; controller-end records the terminal stop_reason. A historical ready event is not '
        'current liveness: the GUI AI controllers line shows the verified current model and working/standby state. '
        'Opening the GUI only observes; it does not launch an AI controller or workers. Ctrl+C ends Get-Content log '
        'watching, not the background campaign.\n\nCreate only when no campaign exists:\n    & $reprosePython '
        'kaizen.py manage engines reprose --create_campaign "<campaign name>" --input_dir "work/<source>" --mode span '
        '--output_json\nThe campaign name is 3 to 4 lowercase nouns joined by underscores, such as cpp_api_docs. '
        'The command creates generation/reprose/campaigns/<yyyyMMddHHmm>_<name>/ for the campaign files and '
        'work/<yyyyMMddHHmm>_<name>/ for its work, and returns that campaign ID, which --rename_campaign and '
        '--delete_campaign take. Replace angle-bracket placeholders with real values; quote paths containing spaces. '
        'Input is an existing readable Markdown document directory and is never written. file mode authors whole '
        'documents; span mode retains per-span work across interruptions. For --shards N, join each returned shard '
        'folder, work/<campaign ID>/shard-N, separately.\n\nRename or delete a campaign:\n    & $reprosePython '
        'kaizen.py manage engines reprose --rename_campaign "<campaign ID>" "<campaign name>" --output_json\n    & '
        '$reprosePython kaizen.py manage engines reprose --delete_campaign "<campaign ID>" --output_json\nRename '
        "changes only the campaign's name: its ID, both folders and every campaign file stay, and listing, search, "
        'launch, stop, recovery, the supervisor and the monitor show the new name. Delete writes its question to '
        'stderr and reads one line from stdin: yes removes generation/reprose/campaigns/<campaign ID>/, then the '
        "campaign's row and tasks in the campaign database, and any other answer keeps the campaign. The work folder "
        'and the source documents stay. Delete refuses while a controller is live on the campaign.\n\nContinuous work '
        'and both providers:\n    & $reprosePython kaizen.py manage engines reprose --campaign "$reproseCampaign" '
        '--provider codex --background --workers 2 --output_json\n    & $reprosePython kaizen.py manage engines '
        'reprose --campaign "$reproseCampaign" --provider claude --background --workers 2 --output_json\nRun either '
        'command alone or one of each concurrently on the same campaign. Avoid duplicating an already running launch. '
        'Providers share disjoint file claims and the machine worker cap. Omit --max_files for continuous work; a '
        'controller waits while other controllers hold files of its shard and ends when nothing there is ready or '
        'claimed. Add --controllers N only with --background; N is 1..64 and --workers applies to EACH controller. '
        '--max_files also applies per controller, counts failed claims, and allows configured repairs within each '
        'file. Omit --background for one foreground controller; --output_json then stays silent until the final '
        'result.\n\nSettings and prerequisites:\nUse an installed, authenticated Codex or Claude Code CLI for the '
        'selected provider. Either invoking harness can select either provider explicitly. On Windows, Claude '
        'discovery compares the native user installation, current saved PATH and inherited PATH, then selects the '
        "newest verified CLI. The result's provider_executable gives its path, version and discovery source; both "
        'controller and runners use that selected executable. A stale terminal PATH needs no manual overlay. '
        'REPROSE_CLAUDE_EXECUTABLE can explicitly pin an existing absolute executable path. Discovery does not install '
        'software, modify PATH or verify account/model access.\n\nIn configuration.toml, [reprose_engine.codex] and '
        '[reprose_engine.claude] each set enabled, runner_model, runner_effort, controller_model, controller_effort, '
        'and max_workers_per_controller. The AI controller must authorize readiness before runners start and stays on '
        "standby between supervision calls. Omitted --workers uses the provider's configured cap, bounded by "
        '[reprose_engine].max_total_workers; existing controllers consume that shared capacity. Overrides cannot '
        'enable a disabled provider or exceed either cap. Changed settings apply to new controllers.\n\nStop, '
        'set-aside files and purge:\n    & $reprosePython kaizen.py manage engines reprose --shutdown '
        '"$reproseCampaign" --output_json\nShutdown asks all live controllers on this campaign, including both '
        'providers, to stop claiming and finish in-flight work. It returns before draining finishes; wait for terminal '
        'logs and no live controller in the GUI before relaunching. For immediate guarded termination:\n    & '
        '$reprosePython kaizen.py manage engines reprose --stop "$reproseCampaign" --output_json\nInspect '
        'absence_proven, ownership_retained and termination_failures in the stop result; a request alone does not '
        'prove cleanup. After clean termination, repeat the chosen --campaign launch: the files a stopped controller '
        'held return to ready when its row ends or their leases lapse, so no separate recovery command is needed. If a '
        'run ends blocked, inspect last_result and required_action before retrying.\nA file whose output is rejected '
        'twice is set aside with its findings while other files proceed; a run whose remaining work is only set-aside '
        'files ends set-aside. Status lists the set-aside files by the --rel value reprocess takes, and reprocess '
        'inspects one:\n    & $reprosePython -m kaizen_components.reprose_engine.campaign.campaign_commands --campaign '
        '"$reproseCampaign/campaign.json" status\n    & $reprosePython -m '
        'kaizen_components.reprose_engine.campaign.campaign_commands --campaign "$reproseCampaign/campaign.json" '
        'reprocess --rel "<set-aside file>"\nAfter fixing the cause, repeat reprocess with --apply to return the file '
        'to ready, then repeat the chosen launch. This helper takes --campaign BEFORE its subcommand, and reprocess '
        'launches no workers. Once every task is done or skipped and no controller is live, purge deletes the '
        "campaign's rows from the campaign database; both campaign folders stay:\n    & $reprosePython -m "
        'kaizen_components.reprose_engine.campaign.campaign_commands --campaign "$reproseCampaign/campaign.json" '
        'purge\nFor controller-paused, unavailable providers, tool drift, ownership blocks or unproven cleanup, follow '
        'the returned required_action; do not retry blindly or delete campaign evidence.\nFor DENIED_ENGINE_LAUNCH, '
        'recovery_findings names each unresolved journal, its PIDs and missing evidence. Old journal age or a missing '
        'PID alone does not prove descendant cleanup. Proven handoffs and startup refusals heal on the next launch '
        'without manual journal edits. Windows background controllers wait for the launch to commit before campaign '
        'work. If the launcher is interrupted before commit, the next launch automatically settles its exact owned '
        'startup jobs and preserves recovery receipts. A committed running controller is never cancelled by this '
        'recovery. To check and repair launch records without spending provider usage or starting work:\n    & '
        '$reprosePython kaizen.py manage engines reprose --recover_launches "$reproseCampaign" --dry_run '
        '--output_json\n    & $reprosePython kaizen.py manage engines reprose --recover_launches "$reproseCampaign" '
        '--output_json\nPREVIEW changes nothing; RECOVERED means launch recovery passed, with retired_receipts naming '
        'preserved evidence. Recovery starts no controllers or runners, claims no files and requires no provider '
        'selection. It does not clear a stop request. If evidence is incomplete, the denial names the remaining '
        'findings.\n\nArgument rules:\nSelect exactly ONE action: --create_campaign, --rename_campaign, '
        '--delete_campaign, --list_campaigns, --search_campaigns, --campaign, --recover_launches, --shutdown, --stop, '
        '--list_templates, --validate_templates, --explain_content, --preview_templates or --activate_templates. Use '
        '--flag VALUE or --flag=VALUE for value-taking flags; switches take no value. Do not repeat '
        'flags.\n--rename_campaign takes two values as two arguments, <campaign ID> <campaign name>, and has no = '
        'form. --input_dir/--mode/--shards belong to --create_campaign; --limit belongs to listing/search; '
        'provider/worker/launch flags belong to --campaign. --dry_run accompanies --campaign or --recover_launches. '
        'Campaign listing can be incomplete: complete=false and warnings identify excluded directories while readable '
        'results remain usable. Run this help as kaizen.py manage engines reprose --help, without preceding action '
        'flags.\n\nContent templates: inspect classification before spending model usage. All diagnostic actions work '
        'without provider credentials or CLIs.\n    & $reprosePython kaizen.py manage engines reprose --list_templates '
        '--output_json\n    & $reprosePython kaizen.py manage engines reprose --validate_templates --output_json\n    '
        '& $reprosePython kaizen.py manage engines reprose --explain_content "$reproseCampaign" --rel '
        '"library-api/references/encoding.md" --output_json\n    & $reprosePython kaizen.py manage engines reprose '
        '--preview_templates "$reproseCampaign" --output_json\nDefinitions live in '
        'kaizen_components/reprose_engine/content_templates/. profiles.toml selects the default profile and enabled '
        'packs; new files in those packs are discovered automatically.\n\nAdd positive, negative and mixed fixtures, '
        'validate, inspect ownership, then preview. Explain uses current repository definitions; a running campaign '
        'keeps its retained snapshot. Templates also control prose-unit eligibility, short fragments and runner '
        'request/repair presentation. Explain includes ordered editable/immutable parts and policy decisions.\n\nThe '
        'preview lists changed protected/rewriteable ranges and assignment_changes (including grouping), reports '
        'incomplete reads, and returns next_command for exact activation. Inspect those changes before running '
        'next_command. Activation requires settled controllers and does not launch work. For an initial catalog '
        'migration, pass --baseline_report <ownership.jsonl.gz> from the pre-migration capture in both preview and '
        'activation; subsequent activations use the retained baseline automatically.\n\nTo roll back definitions, '
        'preview with --catalog_sha256 <retained-digest>, inspect the ownership changes, then run the returned '
        'activation command. Matching algorithms remain the installed engine version.\n\nThese are separate action '
        'flags: do not add --campaign, --provider, --workers, --background or --dry_run to a template action. '
        '--list_templates and --validate_templates are switches; the other template actions take one campaign path. '
        'Use --output_json for noninteractive output, and check $LASTEXITCODE. A successful diagnostic is not a '
        'completed document.\n'
    ),
    'help.leaf.manage.graph.rebuild': (
        'It reads source without running or installing it, takes the newest knowledge_graph.history_commits commits when Git history is available, and writes the store in the Kaizen folder of the project '
        "kaizen.py runs in ($KAIZEN for Kaizen itself, else $DEVROOT/PROJECTS/Kaizen_<project folder name>), at db/graph/knowledge.db for that project's own folder and at db/graph/<checkout id>/knowledge.db "
        'for any other, with its registration and the page under graph/knowledge/<checkout id> in the same folder.\n'
        '\n'
        'Current files follow knowledge_graph.source_policy, including local .gitignore files and explicit exclusions. Git is optional. When unavailable, the current folder still builds; previously stored '
        "commit frames are retained and labelled unverified against current Git. The report gives the history-unavailable reason and each revision's language and TypeScript configuration coverage.\n"
        '\n'
        'Available commits follow ancestry order, never committer time: a merge follows its parents and HEAD is the newest commit. The current-folder frame follows retained history.\n'
        '\n'
        'The new store and page are verified before the first live change, and each live step is checked; a failed step restores the earlier store, page and registration from recovery copies and verifies '
        'them, or reports inconsistency and names the copies that could not be restored. Publication is not crash-safe and does not guard concurrent readers.'
    ),
    'help.leaf.manage.graph.reconcile': (
        'Current files are always extracted again under the configured source policy. When Git is available, stored commits still present are retained, missing commits from the configured window are added, '
        'and that combined history is ordered by ancestry: a commit whose stored frame the same extractor made is read from the store, and every other commit is extracted. When Git or a retained commit object is unavailable, stored commit frames are preserved and their history is labelled unverified. Reconciliation '
        'also applies the source/call relationship contract to retained frames, and the report gives the retained range and limits.'
    ),
    'help.leaf.manage.graph.return': (
        'The answer also gives the snapshot read with its language coverage and extraction gaps. A checkout without a graph is refused, naming `manage graph select` as the required action, and a store whose '
        'build facts do not match its registration is refused, naming each failed check and `manage graph rebuild`. A relationship-contract mismatch requires `manage graph reconcile` before reading.'
    ),
    'help.leaf.manage.graph.search': (
        'The walk starts at the newest revision or at --revision. --query resolves by the seed rule and --id names an exact source graph node ID.\n'
        '\n'
        'Neighbourhood mode follows calls to the configured depth and skips hubs only when knowledge_graph.skip_hubs is on, naming each skip; impact mode follows incoming calls, never skips, and marks each '
        'path resolved or candidate: possible effects, not a completeness guarantee.\n'
        '\n'
        "The answer lists one row per node and per edge, every limit and omission, the snapshot read with its language coverage and extraction gaps, and its freshness against the checkout's source tree.\n"
        '\n'
        'A checkout without a graph is refused, naming `manage graph select` as the required action, and a store whose build facts do not match its registration is refused, naming each failed check and '
        '`manage graph rebuild`. A relationship-contract mismatch requires `manage graph reconcile` before reading.'
    ),
    'help.leaf.manage.graph.select': (
        'The report also names the project and worktree identity, the page path, and the chooser page listing every registered checkout whose page shares its graph/knowledge folder.\n'
        '\n'
        'Freshness compares the selected current-file manifest and analyzed source hashes independently of Git. Git availability and history are reported separately, with unknown head/dirty state when '
        'unavailable. Nothing is launched. The selected folder is --repository, else the active project the harness serves.\n'
        '\n'
        'A registered graph loads only when its registration names that folder and its own store path and the store matches the registration by build project, build stamp, head, dirty flag, input sha256 and '
        'store sha256; otherwise select is refused, naming each failed check and manage graph rebuild. A stored graph requiring a relationship-contract update is refused with manage graph reconcile as the '
        'required action. Source-fingerprint freshness is checked separately.\n'
        '\n'
        'A page whose registered location differs, that is missing, or that fails its registered sha256, is rendered again from the verified store and published in the same call, with the state page restored. '
        'A folder on another drive is shown under the declared root that holds it; suggested commands quote its repository path as one shell word.'
    ),
    'help.leaf.manage.graph.wiki': (
        "Each page states what its folder is for from the package docstring, links each subfolder's page with the first sentence of its docstring, lists the folder's files with the first sentence of "
        "each docstring, names the command areas whose handler reaches the folder through resolved calls, and counts the calls it makes into other folders and receives from them, all from the graph's "
        'newest revision. Only folders whose tree holds code get a page, and the root page CODEBASE_WIKI.md leads to the top folders. A build leaves the wiki folder out of the graph, so the graph never '
        'reads it back.\n'
        '\n'
        'A graph that is missing or does not match its registration is refused as manage graph search refuses it; the answer gives the graph\'s freshness beside the pages, so run manage graph reconcile '
        'first when it is stale. Check names the drifted, missing and stray pages.\n'
        '\n'
        'Select one action: --regenerate or --check. No action displays this help. The two actions cannot be combined.'
    ),
    'help.leaf.manage.model.probe': (
        'With --id, probe only that endpoint, including a disabled endpoint. Without --id, probe the configured local backends, loading weights where required,'
        ' then every enabled endpoint.\n\nEach endpoint result includes the model ids it lists at <base_url>/models as advertised_models. model_advertised '
        'reports whether its registered model is in that list. The endpoint row saves both fields alongside health and last_probe.\n\nAn unavailable or malformed'
        ' model list sets advertised_models and model_advertised to null; it does not replace the independently measured health. Inspect the lane results and '
        'endpoint configuration when a probe fails.'
    ),
    'help.leaf.manage.projects.initialize': (
        'The Kaizen folder holds db, work, docs, generation, user, runtime, lint and graph. Run again, it creates only what is missing; after a mismatch refusal, it binds this folder to the existing Kaizen '
        'folder. Nothing is written in the project folder.\n\n'
        'The Kaizen folder also holds _workspace/project.code-workspace and open_<project folder name>_vscode.cmd. The workspace shows the Kaizen data folder and the source folder, with terminals starting in the '
        "Kaizen folder. New workspaces inherit terminal profiles, Python configuration and editor settings from the tool's _workspace/agent-kaizen-tools.code-workspace when present, with paths adapted for the project. "
        'Developer PowerShell starts in the project data folder while using the shared tool installation and Python environment. On Windows, open the launcher to start VS Code with both folders. '
        'Initialization preserves existing workspace and launcher customizations and creates either file when missing. A project rename updates folder references throughout the workspace settings and the launcher name.'
    ),
    'help.leaf.manage.rules.edit': 'Item changes require entity_id and expected_revision_id. --apply takes request_id and application; document edits are approved Scope operations.',
    'help.leaf.manage.rules.hash': '--apply requires an exact approved application, or request_id plus recovery resume or restore. Draft writes calculate hashes automatically.',
    'help.leaf.manage.rules.return': (
        "Use --id with an entity, revision or document-qualified display ID; --state draft or history selects unpublished or historical revisions. --document_id alone returns that document's published "
        'revision: path, metadata, framing, file_sha256 and ordered members.'
    ),
    'help.leaf.manage.rules.search': 'Use --case_sensitive for exact letter case. Results are bounded navigation; `manage rules return` retrieves exact text.',
    'help.leaf.manage.rules.sync': 'Marked design HTML uses an approved document application.',
    'help.mode_fields_heading': 'mode-dependent fields (required combinations above):',
    'identifier.authored_item': 'ENTITY_OR_REVISION_ID',
    'identifier.configuration': '<cfs_... or a setting key>',
    'identifier.content_store': 'cs_...',
    'identifier.default': 'ID',
    'identifier.evidence': '<qv_..., qe_... or qr_...>',
    'identifier.generative_run': 'gen_...',
    'identifier.harness': 'codex',
    'identifier.model': 'be_...',
    'identifier.node': '<node-id>',
    'identifier.report': '<generated-report-id>',
    'prompt.gotcha.create': 'Did the project owner give explicit permission to create this GOTCHA? {affirmative} or {negative}',
    'prompt.gotcha.revise': 'Did the project owner give explicit permission to revise this GOTCHA? {affirmative} or {negative}',
    'reference.action.collision': 'Give selectors distinct paths under Unicode NFC normalization and case folding, or resolve the conflicting existing path, then retry; the languages directory is reserved for translations.',
    'reference.action.language': 'Use a language pack name starting with a lowercase ASCII letter and containing only lowercase ASCII letters, digits, or underscores; avoid Windows reserved device names.',
    'reference.action.path': 'Correct the affected selector or restore the affected path as an ordinary directory or file, then retry reference generation; leave other language trees intact.',
    'reference.error.collision': 'The {language} reference paths {path} and {other_path} collide.',
    'reference.error.language': 'The language name {language} cannot select a reference directory: {path}.',
    'reference.error.path': 'Cannot generate the {language} reference at {path}: {reason}.',
    'reference.reason.directory': 'a directory is required at this path',
    'reference.reason.file': 'an ordinary file is required at this path',
    'reference.reason.redirect': 'the path is linked or redirects to another location',
    'reference.reason.selector': 'the selector is not a portable filename component',
    'reference.required_action': 'select exactly one of {regenerate} or {check}; omit both for help',
    'runtime.manage.adapters.gui.campaign_root': 'pass {flag_campaign_root} <path>, or set REPROSE_CAMPAIGN_ROOT, and resubmit',
    'runtime.manage.adapters.gui.log_recovery': 'read the last line of the log, repair what it names, and resubmit',
    'runtime.manage.adapters.gui.multiple_selection': '{value} interface flags',
    'runtime.manage.adapters.gui.no_selection': 'no interface flag',
    'runtime.manage.adapters.gui.one_window': 'exactly one interface flag opens one window, and {chosen} was given',
    'runtime.manage.adapters.gui.required_selection': 'pass exactly one of {flags}',
    'runtime.manage.adapters.gui.root_conflict': 'pass {flag_campaign_root} only with {flag_reprose}, the window that reads a campaign root, or drop it to open the {name} window',
    'runtime.manage.adapters.gui.root_directory': 'campaign root is not a directory: {value}',
    'runtime.manage.adapters.gui.root_location': 'pass a {flag_campaign_root} at or beneath an allocated {campaigns}/<campaign ID>/ or {work}/<campaign ID>/ folder and resubmit',
    'runtime.manage.adapters.gui.root_outside': 'campaign root lies outside every declared root: {value}',
    'runtime.manage.adapters.gui.running': '{name} window running detached as pid {pid}; output in {value}',
    'runtime.manage.adapters.gui.startup_exit': 'the {name} window exited with status {status} during startup; its output is in {value}',
    'runtime.manage.records.annotation_purge_ids': 'name the annotation ids to purge as a nonempty list of ids',
    'runtime.manage.records.gotcha_existing': 'revise the existing GOTCHA for this LEARNED',
    'runtime.manage.records.gotcha_plan_existing': 'name an existing plan, or omit fix_plan_id',
    'runtime.manage.records.gotcha_plan_id': 'supply fix_plan_id as a nonblank plan id or omit it',
    'runtime.manage.records.gotcha_plan_missing': 'name an existing plan, or omit fix_plan_id until one exists',
    'runtime.manage.records.learned_promoted': 'LEARNED the GOTCHA is promoted from',
    'runtime.manage.area.unavailable': 'this area is being developed; no invocation is served until the feature is designed',
    'runtime.manage.purge.action_invalid': 'use --action plan or --action apply',
    'runtime.manage.purge.action_required': 'resubmit with --action plan|apply',
    'runtime.manage.purge.confirmation_required': 'resubmit with --confirm-plan equal to the saved plan_sha256',
    'runtime.manage.purge.current_plan_changed': 'rerun `{command_manage_database_purge}` with action plan, then apply the new plan and confirm its plan_sha256',
    'runtime.manage.purge.derived_state': 'rebuild derived/vector state through its owning typed lifecycle',
    'runtime.manage.purge.owning_root': 'target the owning ordinary root record; `{command_manage_database_purge}` expands its child closure',
    'runtime.manage.purge.payload_file': 'pass the target spec or saved plan through --payload-json-file',
    'runtime.manage.purge.payload_invalid': 'write one valid JSON object to the payload file',
    'runtime.manage.purge.payload_object': 'write one JSON object to the payload file',
    'runtime.manage.purge.payload_root': 'the payload root is not an object',
    'runtime.manage.purge.plan_invalidated': 'rerun `{command_manage_database_purge}` with action plan against the current database',
    'runtime.manage.purge.plan_stale': 'rerun `{command_manage_database_purge}` with action plan and confirm the new exact hash',
    'runtime.manage.purge.plan_version': 'apply only a complete plan emitted by this `{command_manage_database_purge}` version',
    'runtime.manage.purge.primary_key': 'purge only tables with a declared primary key',
    'runtime.manage.purge.record_id_type': 'record ids must be nonempty strings or integers',
    'runtime.manage.purge.record_ids_empty': 'provide a nonempty record_ids array',
    'runtime.manage.purge.record_missing': 'inspect the current table and re-plan with existing record ids',
    'runtime.manage.purge.references_cycle': 'repair the REFERENCES manifest before purging',
    'runtime.manage.purge.retained_rows': 'retained tests/temp rows are immutable and cannot be purged',
    'runtime.manage.purge.stable_root': 'target an owning ordinary record with one stable record id',
    'runtime.manage.purge.table_missing': 'run `{command_manage_database_reconcile}` and re-plan against the declared schema',
    'runtime.manage.purge.target_shape': 'each target must be an object with table and record_ids',
    'runtime.manage.purge.target_table': 'target only an ordinary root table in the current schema manifest',
    'runtime.manage.purge.targets_example': 'provide --payload-json-file with {"targets":[{"table":"plans","record_ids":["PLAN_ID"]}]}',
    'runtime.manage.purge.timestamp_missing': 'missing timestamp',
    'runtime.manage.purge.timestamp_timezone': 'timestamp has no timezone',
    'runtime.manage.purge.transaction_rolled_back': 'the transaction was rolled back; rerun `{command_manage_database_purge}` with action plan',
    'runtime.manage.purge.transaction_unchanged': 'the transaction changed nothing: rerun `{command_manage_database_purge}` with action plan, then apply the plan it returns',
    'help.leaf.manage.languages.map': (
        'Use --generate to discover packs by their language metadata. Every source file must declare its language and role. No action, or --help immediately after the verb, displays help without writes. Write docs/LANGUAGE_MAP.md for English and '
        "docs/languages/<language>/LANGUAGE_MAP.md for every other language with a pack, each in its own language. Exclude caches, state and links. Errors identify file, field, example and action; preserve the previous map.\n\nThe answer's translation_drift "
        "counts the documents the language's SOURCES.json pins and lists each whose source or translation changed since its pin, whose header names another source digest, or is missing, and the English documents beside a tracked source that have no translation; the map lists them too."
    ),
    'language_map.error': 'Cannot generate the map at {path}: {reason}.',
    'language_map.success': 'Language map: {path}; folders: {folders}.',
    'language_map.drift': 'Translation drift: {current} of {documents} documents current; source changed: {source_changed}; translation changed: {translation_changed}; header stale: {header_stale}; missing: {missing}; untranslated: {untranslated}.',
    'language_map.reason.permission': 'file access or replacement failed',
    'language_map.action.permission': 'Check the named path and its permissions, then retry.',
    'language_map.reason.encoding': 'invalid UTF-8 text',
    'language_map.action.encoding': 'Save the named file as valid UTF-8 and retry.',
    'language_map.reason.data': 'malformed static language data',
    'language_map.action.data': 'Correct the named PACK or TSV declaration and retry.',
    'language_map.reason.duplicate': 'duplicate language key or manifest entry',
    'language_map.action.duplicate': 'Remove the duplicate declaration from the named language pack.',
    'language_map.reason.manifest': 'invalid or missing manifest member',
    'language_map.action.manifest': 'Repair the named PARTS manifest and its PACK references.',
    'language_map.reason.path': 'unsafe path or file type',
    'language_map.action.path': 'Use ordinary directories and files within the installation root.',
    'language_map.reason.collision': 'paths collide under portable filename comparison',
    'language_map.action.collision': 'Give the colliding paths distinct names and retry.',
    'language_map.reason.reference': 'English reference data is missing',
    'language_map.action.reference': 'Provide the owning English reference before comparing keyed translations.',
    'language_map.reason.filesystem': 'staging and output are on different filesystems',
    'language_map.action.filesystem': 'Keep work and the output on the same filesystem for atomic replacement.',
    'language_map.reason.cleanup': 'temporary output cleanup failed',
    'language_map.action.cleanup': 'Inspect the reported work path and remove only the retained map staging after resolving access.',
    'language_map.metadata_error': 'Invalid language metadata at {path}, field {field}.',
    'language_map.metadata_action': 'Correct the named header using the example and the folder language, then generate the map again.',
}

# kaizen-language-pack {"kind":"language_pack","language":"english","schema_version":1,"role":"messages"}
"""English generated command-reference prose for kaizen_components/manage."""

PACK = {
    'doc.column.area': 'Area',
    'doc.column.argument': 'Argument',
    'doc.column.family': 'Family',
    'doc.column.meaning': 'Meaning',
    'doc.column.open': 'Open',
    'doc.column.purpose': 'Purpose',
    'doc.column.requires': 'Requires',
    'doc.column.use_for': 'Use for',
    'doc.column.verb': 'Verb',
    'doc.engine.activate_templates.purpose': 'activate the exact complete preview after controllers settle; retains snapshots, baseline and historical completion identities',
    'doc.engine.activate_templates.requires': '`--preview_sha256`',
    'doc.engine.background.purpose': "Starts detached controller processes and returns process IDs, exact commands and log paths. Startup is not worker admission or campaign completion: inspect the returned logs for each child's shared-cap admission and progress.",
    'doc.engine.background.requires': '`--campaign`',
    'doc.engine.baseline_report.purpose': 'optional ownership JSONL or JSONL.GZ captured before migration; required for a campaign without a retained catalog/baseline',
    'doc.engine.baseline_report.requires': '`--preview_templates` or `--activate_templates`',
    'doc.engine.campaign.purpose': (
        'Works the named campaign in the foreground unless `--background` or `--dry_run` is selected. `--provider` '
        'selects Codex or Claude; omission detects the invoking harness. Multiple providers and controllers claim '
        'disjoint files through the campaign database, `db/reprose.db`. Each controller joins with its workers under '
        '`reprose_engine.max_total_workers` in `configuration.toml`, which the live controllers in that database '
        'share. Insufficient capacity is refused with `DENIED_ENGINE_LANE_BUDGET`, naming holders and free capacity. A '
        'campaign the database does not hold is refused before work starts.'
    ),
    'doc.engine.campaign.requires': 'path to campaign.json or its directory',
    'doc.engine.catalog_sha256.purpose': 'select a retained campaign catalog for rollback; omitted selects the repository definitions',
    'doc.engine.catalog_sha256.requires': '`--preview_templates` or `--activate_templates`',
    'doc.engine.configuration.failure': (
        'A file whose output the verifier rejects returns to ready behind fresh work, and a second rejection sets it '
        'aside with its findings; a file whose packet cannot be built is set aside at once. Other files proceed. When '
        'nothing else in its shard is ready or claimed, each set-aside file is offered once more with its verdicts '
        'cleared. A controller with nothing to claim waits while other controllers still hold files of its shard, and '
        'ends when nothing there is ready or claimed: `complete`, or `set-aside` when only set-aside files remain. '
        '`automatic_relaunch_limit` bounds how often the supervisor relaunches a controller that ended `blocked`.'
    ),
    'doc.engine.configuration.heading': 'Reprose configuration and set-aside files',
    'doc.engine.configuration.resume': (
        'Inspect a set-aside file with the project interpreter and `-m '
        'kaizen_components.reprose_engine.campaign.campaign_commands --campaign <campaign.json> reprocess --rel '
        '<exact-manifest-rel>`, which shows its state and verdict count. After fixing the cause, add `--apply` to '
        'return it to ready for the next controller; the command itself never launches one.'
    ),
    'doc.engine.configuration.settings': (
        '`configuration.toml` is the settings authority. `[reprose_engine.codex]` and `[reprose_engine.claude]` each declare six keys: `enabled`, '
        '`runner_model`, `runner_effort`, `controller_model`, `controller_effort`, and `max_workers_per_controller`. Runner settings choose span/file authoring'
        ' calls. Controller settings choose the AI supervisor, which must authorize readiness before any runner starts or claims work. It reviews outcomes and '
        'can pause new claims; deterministic verification still decides acceptance. The supervisor is working during its provider calls and on standby between '
        'calls.\n\n`[reprose_engine]` declares `max_total_workers`, `call_timeout_seconds`, `task_timeout_seconds`, `max_repairs`, `provider_failure_limit`, '
        '`automatic_relaunch_limit`, `refresh_ms`, `history_limit`, `heartbeat_seconds`, and `stale_seconds`. '
        'Explicit invocation overrides '
        'take precedence where supported; admission caps and disabled-provider checks still apply. New controllers read the current file; an active provider '
        'call is not silently switched to another model.'
    ),
    'doc.engine.controllers.purpose': 'Sets the detached controller count (default 1). Each controller uses `--workers` or its provider default; their combined requested workers must fit the total cap. Existing controllers still consume shared capacity.',
    'doc.engine.controllers.requires': '`--campaign --background`, integer 1 through 64',
    'doc.engine.create_campaign.purpose': (
        'Creates a campaign from the documents under `--input_dir`, which is never written. The campaign ID is '
        '`<yyyyMMddHHmm>_<name>`: `generation/reprose/campaigns/<campaign ID>/` holds `campaign.json`, `manifest.json` '
        "and `policy.json`, and `work/<campaign ID>/` holds the campaign's work. The campaign database records the "
        'campaign, its name and one author task per manifest file. The answer holds the ID, the name and both folders. '
        'The succession supervisor creates a missing campaign through the same creation path.'
    ),
    'doc.engine.create_campaign.requires': 'a campaign name of 3 to 4 lowercase nouns joined by underscores; `--input_dir`',
    'doc.engine.delete_campaign.purpose': (
        'Asks on stderr, naming the ID, the name, the campaign-files folder and its file count, and reads one line '
        "from stdin. `yes` removes `generation/reprose/campaigns/<campaign ID>/`, then the campaign's row and tasks in "
        'the campaign database; any other answer refuses with `DENIED_ENGINE_DELETE_NOT_CONFIRMED`. The work folder '
        'and the source documents stay. A live controller refuses before the question and again after the answer; a '
        'source root inside the campaign-files folder refuses before the question.'
    ),
    'doc.engine.delete_campaign.requires': 'a registered campaign ID; `yes` on stdin',
    'doc.engine.dry_run.purpose': (
        'With --campaign, validates campaign authority, that the campaign database holds the campaign, settings and '
        'launch recovery, then previews selected provider, model settings, worker counts and commands. With '
        '--recover_launches, checks only retained launch evidence without changing files. Neither form makes model '
        'calls, starts processes, claims files or writes the campaign database. Capacity is admitted when actual '
        'controllers join.'
    ),
    'doc.engine.dry_run.requires': '`--campaign` or `--recover_launches`',
    'doc.engine.explain_content.purpose': 'explain one source file under the current repository catalog; accepts a campaign directory or campaign.json; read-only',
    'doc.engine.explain_content.requires': '`--rel`',
    'doc.engine.lead': 'One argument selects the action per invocation; `--help` explains them all.',
    'doc.engine.limit.purpose': 'Bounds how many campaigns a listing or a search returns. Every matching campaign is listed when the flag is omitted.',
    'doc.engine.limit.requires': '`--list_campaigns` or `--search_campaigns`',
    'doc.engine.list_campaigns.purpose': (
        'Lists readable campaigns a page at a time, each with its stage and task counts; N shows the next page, Q '
        'exits pagination. A campaign folder the campaign database does not hold is marked unregistered, and a '
        'registered campaign whose campaign.json is gone is marked missing. Inaccessible directories are excluded with '
        'warnings; JSON complete=false marks an incomplete inventory.'
    ),
    'doc.engine.list_campaigns.requires': '-',
    'doc.engine.list_templates.purpose': 'list active template IDs, definitions, profiles and catalog identity; no provider access',
    'doc.engine.list_templates.requires': 'action switch',
    'doc.engine.max_files.purpose': 'Bounds newly claimed files per controller, including failed files. Repairs remain within that file. Use --workers 1 --max_files 1 for a small trial. The controller exits after the bound; omission works continuously.',
    'doc.engine.max_files.requires': '`--campaign`, a positive integer',
    'doc.engine.mode.purpose': "Sets the campaign's authoring mode. `file` rewrites whole documents and is the default; `span` banks per-span rewrites that survive interruption, suited to documents too large to finish in one call.",
    'doc.engine.mode.requires': '`--create_campaign`, `file` or `span`',
    'doc.engine.preview_sha256.purpose': 'digest returned by a complete preview; changed definitions, source, baseline or campaign authority require a new preview',
    'doc.engine.preview_sha256.requires': '`--activate_templates`',
    'doc.engine.preview_templates.purpose': 'compare complete campaign ownership, editable assignments and unit grouping against its retained baseline; no claims, provider access or campaign changes',
    'doc.engine.preview_templates.requires': 'action',
    'doc.engine.provider.purpose': 'Selects the controller and runner provider independently of the invoking harness. Run one invocation for each provider against the same campaign to use both concurrently. Omission detects the invoking harness.',
    'doc.engine.provider.requires': '`--campaign`, `codex` or `claude`',
    'doc.engine.recover_launches.purpose': (
        'Reconciles proven launch handoffs or startup refusals and retains receipts under '
        'process/controllers/launcher-receipts, without starting controllers, loading provider settings or claiming '
        'work. --dry_run checks the same evidence without changes. Unproven ownership returns DENIED_ENGINE_LAUNCH '
        'with recovery_findings and required_action; it never deletes unresolved evidence.'
    ),
    'doc.engine.recover_launches.requires': 'path to campaign.json or its directory',
    'doc.engine.rel.purpose': 'exact source relation including the skill prefix, such as library-api/references/encoding.md',
    'doc.engine.rel.requires': '`--explain_content`',
    'doc.engine.rename_campaign.purpose': (
        'Records a new name for a registered campaign in the campaign database, the only store of its name. The ID, '
        'both folders and every campaign file stay; listing, search, launch, stop, recovery, the supervisor and the '
        'monitor show the new name.'
    ),
    'doc.engine.rename_campaign.requires': '`<campaign ID> <campaign name>`, two values',
    'doc.engine.reprocessing.evidence': (
        "Applying returns the file's author task to ready in one database transaction with its verdicts cleared, and "
        'keeps its previous state and completion record as an event. A file a worker holds, a file already waiting to '
        'be authored, and a relation that is not an exact manifest entry are refused.'
    ),
    'doc.engine.reprocessing.heading': 'Reprose reprocessing',
    'doc.engine.reprocessing.preview': (
        'Use the project interpreter and `-m kaizen_components.reprose_engine.campaign.campaign_commands --campaign '
        '<campaign.json> reprocess --rel <exact-manifest-rel>` to inspect one rejected, damaged, set-aside or skipped '
        'file. A finished file returns only when its completion record no longer validates or the current verifier '
        'rejects its accepted patches, so a clean completion is refused, and applying to it also needs '
        '`--completion-sha256 <digest>`, the digest of its current completion record that inspection shows. Add '
        '`--apply` to return the file to ready. The command never launches a runner or changes pins.'
    ),
    'doc.engine.search_campaigns.purpose': 'Keyword search over the campaign ID, name and skill; every given term must match, case-insensitive.',
    'doc.engine.search_campaigns.requires': 'basic search terms',
    'doc.engine.shards.purpose': 'Splits the input into shards, `shard-0` to `shard-N-1` below both campaign folders, sharing one campaign ID. Files are dealt largest-first onto the lightest shard; every shard receives a file. Controllers join each shard subject to the configured shared worker cap. The monitor groups shards by campaign ID.',
    'doc.engine.shards.requires': '`--create_campaign`, a positive count',
    'doc.engine.shutdown.purpose': (
        'Records a stop request in the campaign database on the row of every controller of the campaign shard that has '
        'not ended; each live controller stops claiming new files, finishes in-flight work, then exits. A later join '
        'continues incomplete work.'
    ),
    'doc.engine.shutdown.requires': 'path to the campaign json file',
    'doc.engine.stop.purpose': (
        'Stops process trees only after validating the recorded process birth identity and live ownership. Missing '
        "evidence refuses termination. Ending a controller's row, which returns the files its workers held to ready, "
        'requires proven descendant absence; uncertain cleanup keeps the row, and its files return to ready once their '
        'leases lapse.'
    ),
    'doc.engine.stop.requires': 'path to the campaign json file',
    'doc.engine.validate_templates.purpose': 'validate definitions and run fixtures; nonzero on failure; no campaign writes or provider access',
    'doc.engine.validate_templates.requires': 'action switch',
    'doc.engine.workers.purpose': "Overrides this controller's worker count. Omitted uses the provider's `max_workers_per_controller`, bounded by `max_total_workers`. Overrides cannot bypass a disabled provider or either cap.",
    'doc.engine.workers.requires': '`--campaign`, a positive integer within the configured caps',
    'doc.family.adapt.role': 'Change the system through bounded work. Execution, contracts, patches, scripts, artifacts.',
    'doc.family.improve.role': 'Decide what to improve next. Retrospective, next-cycle priorities, promoted work.',
    'doc.family.manage.role': 'Keep work data usable. Records, hashes, source locks, reports, policies and engines related to such.',
    'doc.family.scope.role': 'Turn intent and evidence into plans. Iterative specification development, assumptions, acceptance criteria.',
    'doc.family.verify.role': 'Decide whether the result works. Go/no-go result, proof, structured findings.',
    'doc.intro': '`kaizen.py` is the single deterministic CLI through which every agent host reads and writes Kaizen records. Its public surface is `kaizen.py <family> <area> <verb> [leaf flags]`: three selectors, matched by name in any letter case, never abbreviated. Help is hierarchical at every level (`kaizen.py scope --help`, `kaizen.py scope plan create --help`).',
    'doc.manage.intake.detail': (
        'For YouTube intake, register the `youtube-ingest/v1` store at `db/ingest.db` and the `youtube-digest/v1` store at `db/digest.db`; each file holds '
        'typed rows. Stage a transcript JSON from `generation/transcriptor/YT_transcripts/<channel>/<video>/`, optionally naming its frame manifest. The default '
        'package key is `youtube/<video_id>/<track>/<language>`.\n\n`adapt source conform` returns bounded units with optional kind, text and time filters. '
        'Caption time intervals include their start and exclude their end; frame times match exactly. `adapt source submit` records a statement, '
        'support/contradiction/context relation, rationale and 1..100 distinct unit keys under an exact research revision, with optional task/question '
        'ownership.\n\n`verify source check` checks package hashes and current assets. Admission requires a `VERIFIED_ACCEPTABLE` source-conformance receipt with'
        ' no findings naming `candidate_id`, `object_sha256`, `to_store_id` and `object_key`. Admission persists structured data and lineage; source assets '
        'stay at their original paths. Temporal overlap and source fidelity do not establish semantic support. `manage intake reconcile` reports drift and '
        'pending requests without retrying them.'
    ),
    'doc.page.area_route': '[Area index and available verbs]({page}).',
    'doc.page.area_title': 'kaizen.py {family} {area}',
    'doc.page.example': 'Example: `{example}`',
    'doc.page.family_title': 'kaizen.py {family}',
    'doc.page.prerequisites': 'Read the [area workflow and shared prerequisites]({page}) before using this command.',
    'doc.page.routes': 'Open a family page for its areas, an area index to choose a verb and read its shared workflow, then the verb page for usage, arguments, examples, and recovery.',
    'doc.page.usage': 'Usage: `kaizen.py {family} {area} {verb} [flags]`',
    'doc.page.verb_routes': 'Open a verb page for its complete command reference.',
    'doc.page.verb_title': 'kaizen.py {family} {area} {verb}',
    'doc.requires.flag': 'flag',
    'doc.requires.optional': 'optional field',
    'doc.requires.required': 'required field',
    'doc.title': 'Kaizen CLI Command Map',
    'doc.language_map.title': 'Language maintenance map',
    'doc.language_map.scope': 'Language folders identified by validated metadata declarations.',
    'doc.language_map.limits': 'Validation checks identity and structure, not translation quality. Key counts describe data presence. Fallback is stated only where loader evidence exists. Caches, state and links are excluded.',
    'doc.language_map.owner': 'Owner',
    'doc.language_map.folders': 'Language folders',
    'doc.language_map.formats': 'Content formats',
    'doc.language_map.evidence': 'Loading evidence',
    'doc.language_map.empty': 'No language folders found',
    'doc.language_map.fallback': 'Registered Python catalogue; English fallback for its Python keys',
    'doc.language_map.counts': 'Keys: {keys}; reference: {reference}; missing: {missing}; extra: {extra}',
    'doc.language_map.manifest': 'Manifest',
    'doc.language_map.loader': 'Loader',
    'doc.language_map.missing': 'Missing reference keys',
    'doc.language_map.none': 'none',
    'doc.language_map.extra': 'Additional keys',
    'doc.language_map.excluded': 'Excluded paths',
    'doc.language_map.link': 'Link or junction; not followed',
    'doc.language_map.format_python': 'Python PACK',
    'doc.language_map.format_tsv': 'TSV data',
    'doc.language_map.format_documents': 'Documents; presence only',
    'doc.language_map.validated': 'Metadata validated',
    'doc.language_map.artifact': 'Generated cache artifact',
    'doc.language_map.format_manifest': 'Validated manifest',
    'doc.language_map.format_provenance': 'Validated provenance',
    'doc.language_map.format_messages': 'Metadata-identified messages',
    'doc.language_map.format_documentation': 'Metadata-identified documentation',
    'doc.language_map.drift': 'Translation drift',
    'doc.language_map.drift_counts': 'Documents: {documents}; current: {current}; source changed: {source_changed}; translation changed: {translation_changed}; header stale: {header_stale}; missing: {missing}; untranslated: {untranslated}',
    'doc.language_map.drift_source_changed': 'Source changed since translation',
    'doc.language_map.drift_translation_changed': 'Translation changed since its pin',
    'doc.language_map.drift_missing': 'Source or translation missing',
    'doc.language_map.drift_header_stale': 'Header names another source digest',
    'doc.language_map.drift_untranslated': 'English document without a translation',
}

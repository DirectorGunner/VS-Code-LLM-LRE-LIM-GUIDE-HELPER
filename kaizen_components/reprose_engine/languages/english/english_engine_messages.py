# kaizen-language-pack {"kind":"language_pack","language":"english","schema_version":1,"role":"messages"}
"""English engine diagnostics and recovery messages for kaizen_components/reprose_engine."""

PACK = {'engine.action.choose': 'name exactly one action from: {actions}',
 'engine.action.multiple': '{count} action flags named one: {selected}',
 'engine.action.none': 'no action flag named one',
 'engine.action.one': 'one action runs per command, and {described}',
 'engine.campaign.create_form': '{flag_create_campaign} <campaign name>',
 'engine.campaign.created': 'campaign {campaign_id} created: campaign files in {folder}, work in {work} '
                            '({markdown_files} markdown files, {authoring_mode} mode)',
 'engine.campaign.delete_failed': 'campaign {identifier} was not fully deleted: {exc}',
 'engine.campaign.delete_retry': 'inspect {folder} and the campaign database, then resubmit '
                                 '{flag_delete_campaign} {identifier}',
 'engine.campaign.deleted': 'campaign {identifier} deleted: {folder} removed ({files} files); {work} and '
                            'the source documents stay',
 'engine.campaign.existing_action': "pass {flag} <an existing campaign's campaign.json or either of its "
                                    'folders>; {flag_list_campaigns} lists known campaigns',
 'engine.campaign.folder_action': 'pass {flag} <campaign.json, or a folder at or beneath '
                                  'generation/reprose/campaigns/<campaign ID>/ or work/<campaign ID>/>; '
                                  '{flag_list_campaigns} lists known campaigns',
 'engine.campaign.folder_retry': 'resolve the reported folder and resubmit',
 'engine.campaign.input_action': 'pass {flag_input_dir} <document directory> and resubmit',
 'engine.campaign.input_not_directory': 'input directory is not a directory: {path}',
 'engine.campaign.input_outside': 'input directory lies outside every declared root: {path}',
 'engine.campaign.input_readable_action': 'pass an existing readable directory as {flag_input_dir}',
 'engine.campaign.input_required': '{flag_create_campaign} requires {flag_input_dir}',
 'engine.campaign.input_root_action': 'pass a document directory under DEVROOT or the selected project '
                                      'root as {flag_input_dir}',
 'engine.campaign.input_unavailable': 'input directory is unavailable: {path}: {detail}',
 'engine.campaign.kept': 'campaign {identifier} kept: the answer was not {affirmative}',
 'engine.campaign.live': '{live} live controller(s) work campaign {identifier}',
 'engine.campaign.missing': 'campaign file not found: {value}',
 'engine.campaign.mode_action': 'pass {flag_mode} {mode_file} for whole-document authoring, {flag_mode} '
                                '{mode_span} for interruption-surviving {mode_span} authoring, or omit it '
                                'for {mode_file}',
 'engine.campaign.mode_invalid': '{flag_mode} must be {mode_file} or {mode_span}, not {mode_raw!r}',
 'engine.campaign.name_action': 'pass {form} with a name of 3 to 4 lowercase ASCII nouns joined by '
                                'underscores, at most 35 characters',
 'engine.campaign.registered_action': 'pass {flag} with a campaign ID that {flag_list_campaigns} shows',
 'engine.campaign.rename_failed': 'the campaign database did not record the new name: {exc}',
 'engine.campaign.rename_form': '{flag_rename_campaign} <campaign ID> <campaign name>',
 'engine.campaign.renamed': 'campaign {identifier} renamed {name}; its ID, folders and files are unchanged',
 'engine.campaign.shards_action': 'pass {flag_shards} <count of shard folders>, or omit it for one '
                                  'campaign folder',
 'engine.campaign.shards_invalid': '{flag_shards} must be a positive integer, not {shards_raw!r}',
 'engine.campaign.source_inside': 'campaign {identifier} reads its source documents from inside {folder}',
 'engine.campaign.source_move_action': 'move the source documents out of the campaign-files folder before '
                                       'deleting it',
 'engine.campaign.stop_before_delete': 'stop them with {flag_shutdown} or {flag_stop} on {work}, then '
                                       'resubmit {flag_delete_campaign} {identifier}',
 'engine.campaign.unregistered': 'no registered campaign has the ID {identifier!r}',
 'engine.common.none': 'none',
 'engine.common.or': ' or ',
 'engine.common.retry_action': 'fix the reported condition and resubmit',
 'engine.common.unknown_outcome': 'unknown outcome',
 'engine.companion.allowed': 'use {flag} only with {owners}',
 'engine.companion.dry_run': '{flag_dry_run} accompanies {flag_campaign} or {flag_recover_launches}, not '
                             '{action}',
 'engine.companion.dry_run_action': 'drop {flag_dry_run} or select {flag_campaign} or '
                                    '{flag_recover_launches}',
 'engine.companion.limit': '{flag_limit} accompanies {flag_list_campaigns} or {flag_search_campaigns}, not '
                           '{action}',
 'engine.companion.limit_action': 'drop {flag_limit} or switch the action to a listing',
 'engine.companion.not_allowed': '{flag} does not accompany {action}',
 'engine.companion.switch_action': 'drop {flag} or switch the action to {owner_flag}',
 'engine.companion.wrong_action': '{flag} accompanies {owner_flag}, not {action}',
 'engine.launch.authority_action': 'correct the reported campaign configuration problem before launching',
 'engine.launch.background_action': 'add {flag_background} to launch several controllers, or omit '
                                    '{flag_controllers} for one foreground controller',
 'engine.launch.background_required': '{flag_controllers} requires {flag_background}',
 'engine.launch.budget_action': '{rejoin}, or adjust reprose_engine.max_total_workers in '
                                'configuration.toml',
 'engine.launch.campaign_command': '-m kaizen_components.reprose_engine.campaign.campaign_commands '
                                   '{flag_campaign} "{campaign}"',
 'engine.launch.child_admission': 'each child joins the campaign database within the worker budget',
 'engine.launch.completed': 'controller {controller_id} ended: {stop_reason} after {files_claimed} '
                            'claim(s), {files_completed} completed; campaign at '
                            '{campaign_completed}/{campaign_total}',
 'engine.launch.count_action': 'pass {flag} as a positive integer within the configured caps, or omit it',
 'engine.launch.count_invalid': '{flag} must be a positive integer, not {raw!r}',
 'engine.launch.fewer_workers': 'rejoin with {flag_workers} {free} or fewer',
 'engine.launch.harness_action': 'pass {flag_provider} codex or {flag_provider} claude, or run from a '
                                 'supported harness',
 'engine.launch.harness_unknown': 'no supported harness was detected for this Reprose controller',
 'engine.launch.lane_budget': 'the worker budget refused {requested} worker(s): {free} of {budget} free; '
                              'holders: {holders}',
 'engine.launch.not_attempted': 'not attempted',
 'engine.launch.preview': 'previewed {controllers} {provider} controller(s); no controller started and the '
                          'campaign database is unchanged',
 'engine.launch.provider_action': 'pass {flag_provider} codex or {flag_provider} claude, or omit it to '
                                  'detect the invoking harness',
 'engine.launch.provider_invalid': 'unsupported provider: {explicit!r}',
 'engine.launch.readiness_pending': 'pending in each child before runner startup',
 'engine.launch.retry_action': 'inspect the launch error and any retained recovery evidence; resolve it '
                               'before retrying',
 'engine.launch.started': 'started {controllers} {provider} controller process(es); inspect returned logs '
                          'for admission and progress',
 'engine.launch.wait_for_lanes': 'wait for live controllers to end and free their workers, or stop or shut '
                                 'down a holding controller',
 'engine.listing.incomplete': 'Campaign discovery incomplete: {warning}',
 'engine.listing.missing': '  [missing]',
 'engine.listing.prompt': '-- {shown}/{total} -- N next, Q quit: ',
 'engine.listing.row': '{id}  name={name}  skill={skill}  stage={stage}  tasks={done}/{total} done '
                       '({ready} ready, {claimed} claimed, {set_aside} set aside, {skipped} skipped)  '
                       '{campaign_folder}  {work_folder}{marker}',
 'engine.listing.summary': '{shown} of {total} campaigns shown',
 'engine.listing.units': '    units {accepted} accepted, {flagged} flagged, {set_aside} set aside; {pass_two} files in '
                         'pass two',
 'engine.listing.unregistered': '  [unregistered]',
 'engine.recovery.checked': 'checked without changes',
 'engine.recovery.completed': 'launch recovery passed; {receipts} journal(s) retired with receipts; no '
                              'work launched',
 'engine.recovery.preview': 'launch recovery check passed; no files changed or work launched',
 'engine.recovery.reconciled_before_launch': 'reconciled before launch',
 'engine.recovery.reconciled_without_launch': 'reconciled without launching',
 'engine.recovery.retry_action': 'inspect the retained launch evidence and resolve the reported condition '
                                 'before retrying',
 'engine.stop.leases_released': '; ended {released} controller row(s)',
 'engine.stop.none_live': 'no live controllers at {root}; nothing to shut down',
 'engine.stop.none_recorded': 'the campaign database holds no unended controller row for {root}; nothing '
                              'to stop',
 'engine.stop.shutdown_requested': 'shutdown requested for {count} live controller(s) at {root}; each '
                                   'finishes its in-flight files, then stops; rejoin with {flag_campaign} '
                                   'to resume',
 'engine.stop.terminated': 'terminated {terminated} of {total} controller process tree(s) at {root}; files '
                           'their workers held return to ready as each controller row ends or its leases '
                           'lapse',
 'engine.templates.activate_command': 'kaizen.py {command} {flag_activate_templates} "{config}" '
                                      '{flag_preview_sha256} {preview_sha256}{suffix} {flag_output_json}',
 'engine.templates.authority': 'current repository catalog',
 'engine.templates.baseline_suffix': ' {flag_baseline_report} "{baseline}"',
 'engine.templates.catalogue_suffix': ' {flag_catalog_sha256} {digest}',
 'engine.templates.fixture_action': 'fix the named template fixture and rerun {flag_validate_templates}',
 'engine.templates.preview_required': '{flag_activate_templates} requires {flag_preview_sha256} from a '
                                      'complete preview',
 'engine.templates.preview_retry': 'resolve the reported source or baseline errors and repeat '
                                   '{flag_preview_templates}',
 'engine.templates.rel_invalid': '{flag_rel} must name a source manifest entry',
 'engine.templates.rel_required': '{flag_explain_content} requires {flag_rel} <manifest-relative-path>',
 'engine.templates.resolve_action': 'resolve the named content definition or campaign condition; use '
                                    '{flag_validate_templates} and {flag_preview_templates} before '
                                    'activation',
 'engine.terminal.blocked': 'inspect the retained last_result; claiming stopped after repeated environment '
                            'failures, so correct the runner or host condition it reports, then rejoin',
 'engine.terminal.cleanup_unproven': 'inspect cleanup_problem and prove controller descendants stopped '
                                     'before rejoining',
 'engine.terminal.controller_paused': 'inspect the retained AI controller decision and resolve its reason '
                                      'before rejoining',
 'engine.terminal.controller_stopped': 'inspect the retained controller stop request before rejoining',
 'engine.terminal.controller_unavailable': 'inspect the retained AI controller failure, correct provider '
                                           'access or configuration, then rejoin',
 'engine.terminal.default_action': 'inspect the retained controller findings, correct the reported '
                                   'condition, then rejoin',
 'engine.terminal.end_unrecorded': 'inspect controller_end and work_stop_reason; the controller row that '
                                   'was not ended holds its workers until its heartbeat goes stale, then '
                                   'rejoin',
 'engine.terminal.file_limit': 'inspect the retained failed file findings; the bounded run has ended '
                               'without retrying them',
 'engine.terminal.heartbeat_failed': 'inspect heartbeat_problem; the controller row could not be renewed '
                                     'or had already ended, so correct the campaign database condition '
                                     'before rejoining',
 'engine.terminal.interrupted': 'inspect the retained controller result and resume with {flag_campaign} '
                                'when ready',
 'engine.terminal.run_failed': 'inspect the retained error and last_result, correct the reported '
                               'condition, then rejoin',
 'engine.terminal.runner_missing': 'restore the reported built-in runner file before rejoining',
 'engine.terminal.set_aside': 'only files set aside after two rejections remain; inspect their findings, '
                              'fix the cause, then return each file by running the project interpreter '
                              'with {commands} {command_reprocess} {flag_rel} <file> {flag_apply} before '
                              'rejoining',
 'engine.terminal.stopped': 'Reprose controller stopped: {reason}',
 'engine.terminal.tool_hash_drift': 'run the retained preview_command to review the tool hash drift, then '
                                    'repin the campaign before rejoining',
 'engine.terminal.unregistered': 'the campaign database holds no row for this campaign; join a campaign '
                                 'that {flag_list_campaigns} lists without the unregistered marker',
 'engine.terminal.upkeep_failed': 'inspect upkeep_problem; claiming stopped before another file started, '
                                  'so correct the reported condition, then rejoin'}

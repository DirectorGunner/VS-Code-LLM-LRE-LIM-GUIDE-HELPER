# kaizen-language-pack {"kind":"language_pack","language":"english","schema_version":1,"role":"messages"}
"""English help, denial and recovery sentences for kaizen_components."""

PACK = {'deny.delegation_conversion_integrity': 'inspect the delegation rows and conversion receipt; restore '
                                         'verified evidence before retrying',
 'deny.delegation_evidence_referenced': 'retain the conversion receipt while converted packets remain',
'runtime.manage.adapters.model.id_missing': 'check the id with `{command_manage_model_search}`',
 'runtime.manage.adapters.model.lane_allowed': 'every lane must be one of {lanes}',
 'runtime.manage.adapters.model.lanes_required': 'pass a non-empty {field_lanes} list, a subset of {lanes}',
 'runtime.manage.adapters.model.limit': '{field_limit} must be a nonnegative integer',
 'runtime.manage.adapters.model.model_required': 'resubmit with the "{field_model}" the endpoint serves in '
                                                 'the {flag_input_json} file',
 'runtime.manage.adapters.model.priority': '{field_priority} must be a non-negative integer (lower = tried '
                                           'first)',
 'runtime.manage.adapters.model.required_fields': 'resubmit with "{field_base_url}", "{field_lanes}", and '
                                                  '"{field_model}" in the {flag_input_json} file',
 'runtime.savmi.boundary.declared_roots': 'place the file under one of the declared roots and resubmit',
 'runtime.savmi.boundary.field_characters': 'resubmit a shorter {field} of at most {limit} characters',
 'runtime.savmi.boundary.field_split': 'split into {chunks} child entries',
 'runtime.savmi.boundary.field_words': 'resubmit a shorter {field} under {limit} words',
 'runtime.savmi.boundary.file_missing': 'pass a path to an existing file',
 'runtime.savmi.boundary.file_utf8': 're-encode the file as UTF-8 and resubmit',
 'runtime.savmi.boundary.initialize_kaizen': 'run kaizen.py manage projects initialize from inside a project '
                                             "folder in DEVROOT; KAIZEN is Kaizen's own folder",
 'runtime.savmi.boundary.optional_id': 'supply {name} as a nonblank identifier or omit it',
 'runtime.savmi.boundary.path_required': 'name path in the {flag_input_json} payload',
 'runtime.savmi.boundary.project_busy': 'close every session and terminal open in {data_root}, then run any '
                                        'kaizen.py command from inside {project}',
 'runtime.savmi.boundary.project_folder_missing': 'restore the project folder {project} in DEVROOT, then '
                                                  'rerun; the records in {data_root} stay',
 'runtime.savmi.boundary.project_folders_missing': 'run kaizen.py manage projects initialize from the same '
                                                   'folder to restore {missing}, then rerun',
 'runtime.savmi.boundary.project_mismatch': "if {project} is this project's folder, run kaizen.py manage "
                                            'projects initialize from inside it to bind it to {data_root}, '
                                            'then rerun',
 'runtime.savmi.boundary.project_outside': 'run kaizen.py from inside KAIZEN, a project folder in DEVROOT, '
                                           "or that project's Kaizen folder in DEVROOT/PROJECTS",
 'runtime.savmi.boundary.project_uninitialized': 'run kaizen.py manage projects initialize once from inside '
                                                 '{project}, then rerun',
 'runtime.savmi.boundary.project_unregistered': 'no registry entry names {data_root}, so Kaizen leaves it '
                                                'alone; run kaizen.py from inside KAIZEN, a project folder '
                                                'in DEVROOT, or a registered Kaizen folder',
 'runtime.savmi.boundary.promotion_id': 'name {name} in the {flag_input_json} payload, the {what}',
 'runtime.savmi.boundary.registry_unavailable': 'run kaizen.py manage database reconcile from inside KAIZEN, '
                                                'then rerun',
 'runtime.savmi.boundary.relative_volume': 'keep the file on the volume that holds the tool root',
 'runtime.savmi.boundary.required_text': 'supply nonblank {name}',
 'runtime.savmi.boundary.schema_projects': 'run kaizen.py manage database schema --projects from inside '
                                           'KAIZEN; a project answers for itself alone',
 'runtime.savmi.boundary.summary_required': 'resubmit with a short summary',
 'runtime.savmi.boundary.variable_unresolved': 'set {variable} to an existing folder, then rerun',
 'runtime.savmi.configuration.boolean': 'true or false for',
 'runtime.savmi.configuration.byte_bound': '{actual} bytes exceeds the {limit} byte parser bound',
 'runtime.savmi.configuration.declare': 'declare {expected} `{setting}` in {filename}',
 'runtime.savmi.configuration.count': 'a non-negative integer',
 'runtime.savmi.configuration.invalid_key': 'configuration.toml contains an invalid key',
 'runtime.savmi.configuration.nonempty': 'a nonempty string',
 'runtime.savmi.configuration.positive': 'a positive integer',
 'runtime.savmi.configuration.reduce': 'reduce {filename} below its parser bound',
 'runtime.savmi.configuration.regular_file': '{filename} must be a regular file, not a link to one',
 'runtime.savmi.configuration.scalar': 'give every {filename} entry a scalar value',
 'runtime.savmi.configuration.symlink': 'the declared path is a symlink',
 'runtime.savmi.configuration.unsupported_scalar': 'configuration.toml setting {prefix} is not a supported '
                                                   'scalar',
 'runtime.savmi.configuration.unsupported_type': 'configuration.toml setting {prefix} has an unsupported '
                                                 'type',
 'runtime.savmi.configuration.utf8': 'repair {filename} so it parses as UTF-8 TOML',
 'runtime.savmi.model_roots.asset_missing': 'place the asset beneath one of the declared model roots or '
                                            'declare the root that holds it',
 'runtime.savmi.model_roots.asset_path': 'name the asset by a path relative to a model root',
 'runtime.savmi.model_roots.gap': 'set {variable} or renumber the declarations above it so the sequence is '
                                  'contiguous from 1',
 'runtime.savmi.model_roots.missing': 'create that directory or point {variable} at an existing one',
 'runtime.savmi.model_roots.not_directory': 'point {variable} at a directory rather than a file',
 'runtime.savmi.model_roots.numbering': 'number model roots from 1 upward in plain decimal, so rename '
                                        '{variable} to the next unused {prefix}<n>',
 'runtime.savmi.model_roots.undeclared': 'set {variable} to the directory holding local model assets; '
                                         'there is no built-in default',
 'runtime.savmi.path_errors.folder_outside': 'folder is outside the project data root: {folder}',
 'runtime.savmi.path_errors.stale_root': 'KAIZEN or DEVROOT changed after kaizen_components.paths was '
                                         'imported: the environment declares {declared} but this process '
                                         'resolved {resolved}. Every write would land in the resolved data '
                                         'root. Set both before importing, or run through a subprocess started '
                                         "in the project's folder.",
 'runtime.savmi.redaction.string_required': 'text must be str',
 'runtime.savmi.text_errors.string_required': 'text must be a string',
 'runtime.neutral.delegation_conversion.input_fingerprint': 'conversion receipt input fingerprint differs',
 'runtime.neutral.delegation_conversion.original_content': 'conversion receipt original content does not '
                                                           'verify',
 'runtime.neutral.delegation_conversion.output_fingerprint': 'conversion receipt output fingerprint differs',
 'runtime.neutral.delegation_conversion.output_mapping': 'conversion receipt output mapping differs',
 'runtime.neutral.delegation_conversion.receipt_digest': 'conversion receipt digest differs',
 'runtime.neutral.delegation_conversion.receipt_identity': 'conversion receipt identity differs',
 'runtime.neutral.delegation_conversion.receipt_ids': 'conversion receipt identifiers are not unique and '
                                                      'ordered',
 'runtime.neutral.delegation_conversion.receipt_malformed': 'conversion receipt is malformed',
 'runtime.neutral.delegation_conversion.receipt_shape': 'conversion receipt rows have an unexpected shape',
 'runtime.neutral.intake.hash': 'canonical hash vector failed',
 'runtime.neutral.json.duplicate': 'duplicate JSON key: {value}',
 'runtime.neutral.json.nonfinite': 'non-finite number: {value}',
 'runtime.neutral.plan_revision_archive.original': 'plan revision archive input does not verify',
 'runtime.neutral.plan_revision_archive.receipt': 'plan revision archive receipt does not verify',
 'runtime.neutral.plan_revision_archive.referenced': 'retained plan history still requires this archive '
                                                     'receipt',
 'runtime.neutral.plan_revision_archive.repair': 'inspect the plan revision archive and restore verified '
                                                 'recovery evidence before retrying',
 'runtime.neutral.plan_revision_archive.retain': 'retain the archive receipt while any archived plan or '
                                                 'revision survives',
 'runtime.neutral.redaction.action': 'remove secrets/personal paths; store a hash or a chunk/source-lock '
                                     'reference instead of raw content',
'runtime.savmi.planning.goal_missing': 'name an existing goal; `{command_scope_goal_search}` lists goals',
 'runtime.savmi.planning.goal_required_text': 'supply nonblank title, summary, and goal_text',
 'runtime.savmi.planning.goal_stale': "read the goal's current revision with `{command_scope_goal_return}` "
                                      'and resubmit',
 'runtime.savmi.planning.goal_work_duplicate': "list each record the goal's work consists of once",
 'runtime.savmi.planning.goal_work_list': 'list the ids of existing plan, program and research records; '
                                          '`{command_scope_plan_search}` and '
                                          '`{command_scope_program_search}` list them',
 'runtime.savmi.planning.group_program_abandoned': 'revise the abandoned program before creating a plan in '
                                                   'its group',
 'runtime.savmi.planning.group_program_exists': 'a plan group holds one program; change it with '
                                                '`{command_scope_program_revise} {flag_id} {value}`',
 'runtime.savmi.planning.list_cursor': 'use the exact next_cursor returned by this list action',
 'runtime.savmi.planning.list_cursor_stale': "the plan's task order changed since this page; list again from the "
                                             'first page',
 'runtime.savmi.planning.program_stale': "read the program's current revision with "
                                         '`{command_scope_program_return}` and resubmit',
 'runtime.savmi.planning.search_cursor': 'use the exact next_cursor returned by this search action',
'runtime.savmi.records.annotation_authority': 'memory informs; it never decides: read the current '
                                               'record for facts',
 'runtime.savmi.records.annotation_code_order': 'note locality: exact line, then same file, then same '
                                                'directory',
 'runtime.savmi.records.annotation_code_position': 'name a work-root-relative path, optionally with :line',
 'runtime.savmi.records.annotation_code_range': 'a line range belongs to a code target',
 'runtime.savmi.records.annotation_deduplicated': 'annotations served on the work axis are not repeated on '
                                                  'the code axis',
 'runtime.savmi.records.annotation_existing_file': 'name a file that exists in the project folder',
 'runtime.savmi.records.annotation_family_owner': 'each family writes notes of its own layer',
 'runtime.savmi.records.annotation_lexical_only': 'annotation vectors are absent; results are lexical only',
 'runtime.savmi.records.annotation_line_action': 'give line_start and line_end together as integers, 1 at '
                                                 'or below line_start at or below line_end, on a code '
                                                 'target only',
 'runtime.savmi.records.annotation_line_bounds': "lines {line_start}-{line_end} exceed the file's {count} "
                                                 'lines',
 'runtime.savmi.records.annotation_line_integer': '{name} must be an integer',
 'runtime.savmi.records.annotation_line_order': 'line_start is at least 1 and line_end is at or above '
                                                'line_start',
 'runtime.savmi.records.annotation_line_pair': 'line_start and line_end come together',
 'runtime.savmi.records.annotation_missing_level': 'no {level} is derivable from this position',
 'runtime.savmi.records.annotation_proximity_id': 'pass {flag_id} with an existing task (t_), plan (p_), '
                                                  'or goal (g_) ID for proximity retrieval',
 'runtime.savmi.records.annotation_replace_target': 'replace an existing annotation on the same target',
 'runtime.savmi.records.annotation_table_unavailable': 'this record type is named by doctrine but its '
                                                       'table has not landed; annotate it once the backing '
                                                       'record exists',
 'runtime.savmi.records.annotation_target_absent': 'the path is absent from the tree',
 'runtime.savmi.records.annotation_target_action': 'name the file as a path relative to the project folder',
 'runtime.savmi.records.annotation_target_relative': 'the target must be a path relative to the project folder',
 'runtime.savmi.records.annotation_work_order': 'proximity: task, then plan, then goal; most recent first '
                                                'within a level',
 'runtime.savmi.records.learned_trace': 'trace a lesson promoted from a LEARNING record',
 'runtime.savmi.records.narrative_gotcha': 'GOTCHA: {value}',
 'runtime.savmi.records.narrative_learned': 'LEARNED: {summary}',
 'runtime.savmi.records.narrative_learning': 'LEARNING: {value}',
 'runtime.savmi.records.record_id': 'name the record on {flag_id}',
 'runtime.savmi.records.task_query': 'resubmit with {flag_query}',
 'runtime.savmi.records.task_title': 'name title in the {flag_input_json} payload',
'runtime.adapt.delegation.binding_invalid': 'invalid specification binding',
 'runtime.adapt.delegation.body_limit': 'reduce the immediate delegation body through progressive '
                                        'disclosure; retain complete conditional files',
 'runtime.adapt.delegation.changed_selection': 'inspect the changed target or specification and prepare a '
                                               'new request against its current revisions',
 'runtime.adapt.delegation.finite_metadata': 'supply finite JSON metadata values',
 'runtime.adapt.delegation.index_invalid': 'invalid specification index',
 'runtime.adapt.delegation.manifest_selection': "select only tasks in the selected plan's current manifest",
 'runtime.adapt.delegation.packet_missing': 'name an existing delegation packet; '
                                            '{command_adapt_delegation_search} lists packet IDs',
 'runtime.adapt.delegation.payload_object': 'supply payload_json as a JSON object',
 'runtime.adapt.delegation.plan_changed': 'inspect the selected plan revision and prepare again',
 'runtime.adapt.delegation.program_manifest': 'inspect the current program manifest before preparing',
 'runtime.adapt.delegation.program_order': 'inspect the current program member order before preparing',
 'runtime.adapt.delegation.program_revision': 'inspect the current program revision before preparing',
 'runtime.adapt.delegation.request_anchor': 'pass {flag_id} with the delegation request packet ID',
 'runtime.adapt.delegation.request_generated': "restore the request's generated delegation object before "
                                               'accepting results',
 'runtime.adapt.delegation.request_hash': "inspect and restore the request's recorded bytes before "
                                          'accepting results',
 'runtime.adapt.delegation.request_object': "restore the request's object payload before accepting results",
 'runtime.adapt.delegation.request_payload': "inspect the request's payload before accepting results",
 'runtime.adapt.delegation.reserved_fields': 'remove generated delegation fields from payload_json; select '
                                             'tasks only with top-level task_ids',
 'runtime.adapt.delegation.search_status': 'use unanswered or answered, or omit status to include results',
 'runtime.adapt.delegation.specification_required': 'establish the user-agreed design and bind its '
                                                    'design_spec_path through scope plan or research '
                                                    'revise',
 'runtime.adapt.delegation.subset_anchor': 'use task_ids only with a plan or research record ID',
 'runtime.adapt.delegation.target_required': 'name an existing program, plan, research record, or task',
 'runtime.adapt.delegation.task_integrity': 'inspect the plan task manifest and referenced current task '
                                            'revisions before preparing',
 'runtime.adapt.delegation.task_plan': "restore the task's owning plan before preparing",
 'runtime.adapt.delegation.task_selection': 'supply task_ids as a nonempty duplicate-free array of task '
                                            'IDs under a plan or research record ID',
 'runtime.improve.blocker_evaluation.binding': 'return the open blocker and use its exact event and task '
                                               'revision; any selected or previous evaluation must belong '
                                               'to that blocker',
 'runtime.improve.blocker_evaluation.evidence': 'cite each evidence file by its repository path with '
                                                'the sha256 it has now',
 'runtime.improve.blocker_evaluation.integrity': 'restore the exact immutable evaluation and resolution '
                                                 'binding from verified evidence',
 'runtime.improve.blocker_evaluation.record_missing': 'select an existing blocker evaluation',
 'runtime.improve.blocker_evaluation.references': 'supply 1 to 64 unique exact references with a nonblank '
                                                  'path and lowercase sha256; each subject '
                                                  'must resolve to a distinct file',
 'runtime.improve.blocker_evaluation.required': 'record the investigation and name evaluation_id when '
                                                'resolving this terminal failure',
 'runtime.improve.blocker_evaluation.subject': 'restore the evaluated subject bytes or record a new '
                                               'evaluation of the current subject',
 'runtime.savmi.citation.edition_commit': 'a commit',
 'runtime.savmi.citation.edition_or': ' or ',
 'runtime.savmi.citation.edition_timestamp': 'an ISO timestamp',
 'runtime.savmi.citation.empty': 'empty citation',
 'runtime.savmi.citation.line_range': 'line range is invalid',
 'runtime.savmi.citation.path': 'the document must be a path',
 'runtime.savmi.citation.shape': 'expected path[:line[-line]] [@edition] [#pincite] where an edition is '
                                 '{names}',
 'runtime.savmi.citation.short_lone': 'a short form is not admitted for a lone citation',
 'runtime.savmi.citation.short_prior': 'a short form requires a preceding citation in the same sequence',
 'runtime.savmi.list.and': ' and ',
 'runtime.savmi.planning.contiguous_order': 'number {field} 1 to {value} in list order',
 'runtime.savmi.planning.cursor_exact': 'use the exact next_cursor returned by this list action',
 'runtime.savmi.planning.goal_split': 'provide separately scoped sequential goals; the tool will not '
                                      'truncate or split prose',
 'runtime.savmi.planning.object_required': 'submit one JSON object',
 'runtime.savmi.planning.payload_file': 'pass the action payload as a UTF-8 file on {flag_input_json}',
 'runtime.savmi.planning.positive_integer': 'supply {field} as a positive integer',
 'runtime.savmi.planning.purge_ids': 'name the {what} ids to purge as a nonempty list of ids',
 'runtime.savmi.planning.receipt_incomplete': 'inspect the recorded target; this receipt has no complete '
                                              'reply',
 'runtime.savmi.planning.request_id_conflict': 'use a new request_id; this one already recorded a '
                                               'different request',
 'runtime.savmi.planning.request_id_length': 'use a request_id of at most 200 characters',
 'runtime.savmi.planning.required_fields': 'supply nonblank {fields}',
 'runtime.savmi.planning.strict_object': 'supply one strict JSON object',
 'runtime.savmi.planning.text_required': 'supply nonblank {field}',
 'runtime.savmi.planning.text_type': 'supply {field} as a string',
 'runtime.savmi.planning.unknown_fields': "remove the unknown fields; the leaf's {flag_help} lists every "
                                          'field it accepts',
 'runtime.savmi.usage.help': 'run {help} and resubmit',
 'runtime.scope.plan.doctrine_id_unknown': 'name a published rule or definition; {id} matches none, and a '
                                          'draft that was never published cannot be named. '
                                          '`{command_manage_rules_search}` and '
                                          '`{command_manage_definitions_search}` list the published items',
 'runtime.scope.plan.doctrine_ids_channel': 'pass the list through {flag_doctrine_ids} or through '
                                            'doctrine_ids in the {flag_input_json} file, not both; remove '
                                            'one and resubmit',
 'runtime.scope.plan.doctrine_ids_required': 'supply doctrine_ids naming at least one published rule or '
                                             'definition by display id, such as KAI-001; '
                                             '`{command_manage_rules_search}` and '
                                             '`{command_manage_definitions_search}` list them. A plan or '
                                             'research record needs at least one, and the list may be '
                                             'revised later to be more thorough before the record is '
                                             'implemented',
 'runtime.scope.plan.doctrine_ids_shape': 'supply doctrine_ids as an array of nonblank ids: display ids '
                                          'such as KAI-001, or permanent ids with {flag_permids}',
 'runtime.scope.plan.executor': 'set executor to owner, model, or either, or null for unassigned',
 'runtime.scope.plan.group_type': 'supply plan_group_id as a nonblank string, or null',
 'runtime.scope.plan.record_type': "this is a {plan_type} record; use the `{plan_type_2}` area's verbs on "
                                   'it',
 'runtime.scope.plan.record_unknown': 'name an existing plan or research record; '
                                      '`{command_scope_plan_search}` and `{command_scope_research_search}` '
                                      'list them',
 'runtime.scope.plan.required_fields': 'supply nonblank {fields}',
 'runtime.scope.program.group_required': 'supply plan_group_id as a nonblank string; a program orders the '
                                         'plan and research records of one group',
 'runtime.scope.program.member_duplicate': 'list each member plan once; `{command_scope_program_reorder}` '
                                           'moves the members',
 'runtime.scope.program.member_revision': "pin a revision of a plan or research record in the program's "
                                          "group; `{command_scope_plan_return}` shows a plan's revisions "
                                          'and group',
 'runtime.scope.program.members_shape': 'members must be an array of objects, each naming plan_id and '
                                        'plan_revision_id',
 'runtime.scope.program.record_unknown': 'name an existing program; `{command_scope_program_search}` lists '
                                         'programs',
 'runtime.scope.program.required_fields': 'supply nonblank {fields}',
'runtime.manage.session_intake.controllers': 'unsupported kaizen_agent_sessions.controller values: '
                                              '{values}',
'runtime.manage.session.check_state': 'name one of {value} with {flag_in_state}',
 'runtime.manage.session.ids_limit': 'name at most {MAX_SESSION_IDS} session ids in one read',
 'runtime.manage.session.ids_required': 'name at least one session id with {flag_by_session_id}',
 'runtime.manage.session.search_state': 'name one of {value} with {flag_status}',
 'runtime.manage.session.search_text': 'give the text to look for with {flag_query}',
 'runtime.manage.session.timeline_target': 'name the session to reconstruct with {flag_by_session_id}',
'runtime.manage.vector_selection.missing_snapshot': 'the transformers snapshot '
                                                     '{model}/snapshots/{revision} is not a directory '
                                                     'under a declared model root'
}

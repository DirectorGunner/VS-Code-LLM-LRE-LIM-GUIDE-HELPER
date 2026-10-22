# kaizen-language-pack {"kind":"language_pack","language":"english","schema_version":1,"role":"messages"}
"""English help, denial and recovery sentences for kaizen_components/scope."""

PACK = {
    "help.leaf.scope.answer.unanswered": (
        "Show open questions, newest originally asked first, with each question ID, parent ID, "
        "original creation time and complete text. Tied timestamps use question ID for stable ordering. "
        "The list is one snapshot; answering a question later still validates its current state.\n\n"
        "When both input and output are terminals, show ten questions per page automatically. Enter or N advances; X, Ctrl+C or end of input exits "
        "successfully. --output_json, --outputfile and redirected input or output never prompt.\n\n"
        "Use `--outputfile <count> current` for the newest open questions, or `--outputfile <count> oldest` for the oldest. "
        "The count must be a positive decimal integer. The report contains at most that many questions, including a "
        "valid empty report when none remain.\n\n"
        "Reports are saved under KAIZEN/generation/reports as "
        "yyyyMMddHHmmss_1_unanswered_questions_current.md or yyyyMMddHHmmss_1_unanswered_questions_oldest.md, using UTC. "
        "If that name exists, the sequence advances to 2, 3 and onward while preserving every existing file. "
        "Each report names its observation time and source data root. The response supplies the path, actual count and SHA-256."
    ),
    "unanswered.cleanup_failed": "the incomplete report still exists after removal",
    "error.unanswered_outputfile": "{flag_outputfile} requires a count and an ordering.",
    "error.unanswered_count": "Invalid count for {flag_outputfile}: {value}.",
    "error.unanswered_order": "Invalid ordering for {flag_outputfile}: {value}.",
    "error.unanswered_report_path": "The report destination is redirected outside its designated location: {path}.",
    "error.unanswered_report_write": "Could not write the report at {path}: {reason}.",
    "error.unanswered_report_unidentified": "File identity could not be verified; an incomplete report may remain at {path}: {reason}.",
    "deny.unanswered_outputfile": "supply a positive decimal count and an ordering, for example {example}",
    "deny.unanswered_count": "pass a positive decimal count no greater than {maximum}, for example {example}",
    "deny.unanswered_order": "use {current} or {oldest} as the second value, for example {example}",
    "deny.unanswered_report_path": "restore generation/reports as ordinary directories beneath KAIZEN, then retry",
    "deny.unanswered_report_write": "restore write access to {path} and retry; inspect the reported reason",
    "deny.unanswered_report_unidentified": "inspect {path} and remove it only if it is the incomplete report from this failed request, then retry",
 'deny.answer_evidence_action': 'set evidence_ref to a repository-relative citation such as {example}, or '
                                'omit this optional field; use path[:line[-line]] [@edition] [#pincite]',
 'deny.answer_evidence_example': 'work/decision.txt:12',
 'deny.answer_question_integrity': 'restore the question from verified evidence before answering it',
 'help.leaf.scope.answer.create': 'Use the question ID with --id and a JSON file containing {"answer": '
                                  '"Your answer"} with --input_json. The CLI resolves the owning record '
                                  'and validates the answer before saving it. Revision and content-hash '
                                  'guards are optional; supply them to reject changes since your read. '
                                  'Omitted guards bind the current question and owning record when the '
                                  'write begins. Answer attribution remains unrecorded unless answered_by '
                                  'is supplied. Evidence citations are optional and are checked when '
                                  'supplied.',
 'help.leaf.scope.answer.revise': 'Use the question ID with --id and a JSON file containing {"answer": '
                                  '"Your answer"} with --input_json. The CLI resolves the owning record '
                                  'and validates the answer before saving it. Revision and content-hash '
                                  'guards are optional; supply them to reject changes since your read. '
                                  'Omitted guards bind the current question and owning record when the '
                                  'write begins. Answer attribution remains unrecorded unless answered_by '
                                  'is supplied. Evidence citations are optional and are checked when '
                                  'supplied.',
 'help.leaf.scope.plan.create': 'A plan is created in two calls. --initialize <words> allocates '
                                'work/<yyyyMMddHHmm>_<words>/ under the project data root and answers the '
                                'PLAN_INITIALIZE.json and TASKLIST.json paths to write there. Then --input_json '
                                '<that folder>/PLAN_INITIALIZE.json creates the plan, reading TASKLIST.json '
                                'beside it in the same call, and stores the folder as the plan\'s work_path. '
                                'Any other request path is refused, and so is a folder that already holds a '
                                'plan. TASKLIST.json holds at least one task, and each task carries title, '
                                'summary, action, and target, with destination for a move.\n\n'
                                "A plan follows the project's published rules and definitions, which are "
                                'its design specification, so doctrine_ids must name at least one of them '
                                'by display id, such as KAI-001. A request without doctrine_ids, or with an '
                                'empty list, is refused with DENIED_REQUIRED_FIELDS and writes nothing. '
                                'Only a published rule or definition can be named, so a draft that was '
                                'never published is refused. The list may be revised later to be more '
                                'thorough before the plan is implemented. Each id is stored with the '
                                "item's permanent id as both stood when the record was written, and "
                                '`return` shows the stored ids. Add --permids to give permanent ids in '
                                'place of display ids.',
 'help.leaf.scope.plan.revise': 'A revision is read from a file directly in the plan\'s own work folder, named '
                                'by what it changes. PLAN_REVISION_<yyyyMMddHHmmss>.json revises the plan '
                                'record. TASKLIST_REVISION_<yyyyMMddHHmmss>.json revises the task list in one '
                                'call: an entry naming an existing task id keeps or revises that task, an entry '
                                'without an id adds a task, a ready task left out is deleted, and the list order '
                                'is the new task order. Each name is used once per plan; the time stamp, in UTC '
                                'with seconds, makes the next one.\n\n'
                                'A plan created before work folders were recorded has no work_path, and its '
                                'first revision file is PLAN_BIND_<yyyyMMddHHmmss>.json, placed directly in any '
                                'work folder and holding expected_revision_id and work_path; work_path names the '
                                'folder recorded, once.\n\n'
                                'To change the rules and definitions the plan follows, supply doctrine_ids '
                                'in the JSON file beside expected_revision_id, or pass --id with '
                                '--doctrine_ids, for example --doctrine_ids KAI-001,EXT-001, and no JSON '
                                "file. The flag form replaces the list on the plan's current revision and "
                                'changes nothing else. The two forms cannot be combined. The list given '
                                'replaces the stored list, an empty list is refused, and a plan with no '
                                'stored list keeps none until a revision names one. Add --permids to give '
                                'permanent ids in place of display ids.',
 'help.leaf.scope.research.create': 'A research record is created in two calls. --initialize <words> '
                                    'allocates work/<yyyyMMddHHmm>_<words>/ under the project data root and '
                                    'answers the PLAN_INITIALIZE.json and TASKLIST.json paths to write there. '
                                    'Then --input_json <that folder>/PLAN_INITIALIZE.json creates the record, '
                                    'reading TASKLIST.json beside it in the same call, and stores the folder '
                                    "as the record's work_path. Any other request path is refused, and so is "
                                    'a folder that already holds a record. TASKLIST.json holds at least one '
                                    'task, and each task carries title, summary, action, and target, with '
                                    'destination for a move.\n\n'
                                    "A research record follows the project's published rules and "
                                    'definitions, which are its design specification, so doctrine_ids must '
                                    'name at least one of them by display id, such as KAI-001. A request '
                                    'without doctrine_ids, or with an empty list, is refused with '
                                    'DENIED_REQUIRED_FIELDS and writes nothing. Only a published rule or '
                                    'definition can be named, so a draft that was never published is '
                                    'refused. The list may be revised later to be more thorough before the '
                                    'research is implemented. Each id is stored with the '
                                    "item's permanent id as both stood when the record was written, and "
                                    '`return` shows the stored ids. Add --permids to give permanent ids in '
                                    'place of display ids.',
 'help.leaf.scope.research.revise': 'A revision is read from a file directly in the record\'s own work '
                                    'folder, named by what it changes. PLAN_REVISION_<yyyyMMddHHmmss>.json '
                                    'revises the record. TASKLIST_REVISION_<yyyyMMddHHmmss>.json revises the '
                                    'task list in one call: an entry naming an existing task id keeps or '
                                    'revises that task, an entry without an id adds a task, a ready task left '
                                    'out is deleted, and the list order is the new task order. Each name is '
                                    'used once per record; the time stamp, in UTC with seconds, makes the next '
                                    'one.\n\n'
                                    'A record created before work folders were recorded has no work_path, and '
                                    'its first revision file is PLAN_BIND_<yyyyMMddHHmmss>.json, placed '
                                    'directly in any work folder and holding expected_revision_id and '
                                    'work_path; work_path names the folder recorded, once.\n\n'
                                    'To change the rules and definitions the research record follows, '
                                    'supply doctrine_ids in the JSON file beside expected_revision_id, or '
                                    'pass --id with --doctrine_ids, for example --doctrine_ids '
                                    'KAI-001,EXT-001, and no JSON file. The flag form replaces the list on '
                                    "the research record's current revision and changes nothing else. The "
                                    'two forms cannot be combined. The list given replaces the stored '
                                    'list, an empty list is refused, and a research record with no stored '
                                    'list keeps none until a revision names one. Add --permids to give '
                                    'permanent ids in place of display ids.',
 'help.leaf.scope.task.create': 'The task is read from TASK_CREATE_<yyyyMMddHHmmss>.json directly in the work '
                                'folder of the plan it names; a file anywhere else is refused, and each name is '
                                'used once per plan. The task joins the end of the task list and carries title, '
                                'summary, action, and target, with destination for a move.',
 'help.leaf.scope.task.revise': 'The revision is read from TASK_REVISION_<yyyyMMddHHmmss>.json directly in the '
                                "work folder of the task's plan; a file anywhere else is refused, and each name "
                                'is used once per plan. '
                                "`revise` writes the task's next revision and returns the task to ready, "
                                'whether it was ready, completed, or abandoned. Its plan keeps its own revision '
                                'and becomes progressing when it was implemented, completed, or abandoned, and '
                                'otherwise takes the state its tasks give, and the program above the plan '
                                'follows.',
 'identifier.answer': 'pqa_...',
 'identifier.question': 'pqa_...',
 'identifier.record': '<g_..., prg_... or p_...>',
'runtime.scope.planning.plan_stale': "read the plan's current revision with `{command_scope_plan_return}` and "
                                      'resubmit',
 'runtime.scope.planning.program_order_all': 'list every member plan id of the program exactly once, in the order '
                                             'the plans run; `{command_scope_program_return}` lists them',
 'runtime.scope.planning.program_reorder_abandoned': 'revise the abandoned program before reordering its members',
 'runtime.scope.planning.task_delete_has_work': 'delete is for a task that is neither completed nor abandoned; a '
                                                'completed or abandoned task stays as history, and '
                                                '`{command_adapt_task_abandon}` closes one with work',
 'runtime.scope.planning.task_delete_last': "a plan keeps at least one task; revise this task with "
                                            '`{command_scope_task_revise}` or abandon it with '
                                            '`{command_adapt_task_abandon}`',
 'runtime.scope.planning.task_delete_parent_abandoned': 'revise the abandoned plan before deleting its tasks',
 'runtime.scope.planning.task_delete_referenced': 'a blocker, a blocker evaluation or a session attachment names a '
                                                  'revision of this task, so its rows stay; '
                                                  '`{command_adapt_task_abandon}` closes it',
 'runtime.scope.planning.task_move_anchor': 'name as after_task_id a task of this plan that is not among task_ids, '
                                            'or leave it out to move the tasks first',
 'runtime.scope.planning.task_move_ids': 'name each task to move once, by the id of a task of this plan; '
                                        '`{command_scope_plan_return}` lists them',
 'runtime.scope.planning.task_move_settled': 'move only ready tasks; completed and abandoned tasks keep the order '
                                             'they ran in',
 'runtime.scope.planning.task_reorder_parent_abandoned': 'revise the abandoned plan before reordering its tasks',
'runtime.scope.records.rehash_missing_revision': 'stop and report the record to the owner; its current revision '
                                                  'is absent and a rehash restamps stored revisions only',
 'runtime.scope.records.rehash_pending_publication': 'complete or abort the named doctrine publication, then '
                                                     'retry the rehash; its approvals would stop matching the '
                                                     'restamped digests',
 'runtime.scope.records.rehash_restore_trigger': 'run `{command_manage_database_reconcile}` to restore the '
                                                 "revision table's append-only trigger, then retry the rehash",
 'runtime.scope.records.rehash_rollback': 'the rehash was rolled back and nothing changed; stop and report the '
                                          'difference to the owner',
 'runtime.scope.records.tasks_array': 'tasks must be an array of objects',
    'runtime.scope.records.source_field': 'name {field} in the {flag_input_json} payload',
'runtime.scope.answer.attribution': 'name who answered: owner, model, or joint',
 'runtime.scope.area.unavailable': 'this area is being developed; no invocation is served until the '
                                   'feature is designed',
 'runtime.scope.qa.action_surface': 'invoke one of the `kaizen.py {command_scope_question}` or `kaizen.py '
                                    '{command_scope_answer}` verbs, each of which names its own action',
 'runtime.scope.qa.action_unknown': 'use one documented `{command_scope_question}` verb',
 'runtime.scope.qa.answer_text_required': 'name the {what} in the {flag_input_json} payload',
 'runtime.scope.qa.attribution': 'name who answered: owner, model, or joint',
 'runtime.scope.qa.limit_positive': 'pass a positive integer {flag_limit}',
 'runtime.scope.qa.question_changed': 'read the current question before editing it',
 'runtime.scope.qa.question_required': 'name question in the {flag_input_json} payload',
 'runtime.scope.qa.question_retry': 'inspect the question and retry',
 'runtime.scope.qa.question_unknown': 'check the row id with `{command_scope_question_search}`',
 'runtime.scope.qa.record_required': 'name the {kind} this write is bound to on {flag_id}, or as record_id '
                                     'in the {flag_input_json} payload where the verb takes one',
 'runtime.scope.qa.record_unknown': 'name an existing {_RECORD_TYPES} record id',
 'runtime.scope.qa.revision_changed': "read the record's current revision before writing the question",
 'runtime.scope.qa.revision_missing': "repair the record's revision head before writing a question",
 'runtime.scope.qa.supersede_reason': 'name supersede_reason in the {flag_input_json} payload',
 'runtime.scope.qa.turn_type': 'name the session turn id as a string, or omit it',
 'runtime.scope.qa.turn_unknown': 'name a recorded session turn, or omit turn_id when the turn is not '
                                  'known',
 'runtime.scope.question.revision_conflict': 'revise the question or supersede it, not both',
 'runtime.scope.initialize.conflict': 'give {flag_initialize} alone to allocate the work folder, then '
                                      '{flag_input_json} alone with the PLAN_INITIALIZE.json path it answers',
 'runtime.scope.initialize.words': 'give three or four lowercase words a to z joined by underscores, at most '
                                   '{limit} characters, as in `kaizen.py {command_create} {flag_initialize} '
                                   'plan_tooling_redesign_work`',
 'runtime.scope.request.allocation_bound': 'this work folder already belongs to plan {plan_id}; revise that plan '
                                           'with `{command_revise}` and a revision file in this folder, or '
                                           'initialize a new folder for a new plan',
 'runtime.scope.request.allocation_unknown': 'the folder is not a recorded allocation; run `{command_initialize}` '
                                             'to allocate one, or use an unbound allocation listed in '
                                             'unbound_allocations',
 'runtime.scope.request.file_name': 'name the file exactly {required}, directly in the work folder',
 'runtime.scope.request.file_required': 'no request file was given; run `{command_initialize}` to allocate a work '
                                        'folder, or give {flag_input_json} the PLAN_INITIALIZE.json of an unbound '
                                        'allocation listed in unbound_allocations',
 'runtime.scope.request.folder_mismatch': "the file must sit directly in the plan's own work folder, "
                                          '{plan_work_path}',
 'runtime.scope.task.action_value': 'give action as one of create, edit, move, read, query, run, or delete',
 'runtime.scope.task.destination_move_only': 'remove destination; only a move task has one',
 'runtime.scope.tasklist.empty': 'list at least one task in TASKLIST.json; a plan has at least one task',
 'runtime.scope.tasklist.in_plan_file': 'move tasks into TASKLIST.json beside PLAN_INITIALIZE.json; '
                                        'PLAN_INITIALIZE.json holds the plan fields only',
 'runtime.scope.tasklist.missing': 'write TASKLIST.json at {path}, beside PLAN_INITIALIZE.json, then run the '
                                   'create command again',
 'runtime.scope.tasklist.target': "fix the target of task {task_number}, {target}, in the task list file, then run "
                                  'the command again',
 'runtime.scope.request.file_used': 'this file name was already used for this plan; write the request as '
                                    '{next_name} and pass that file',
 'runtime.scope.request.batch_plans': 'the lines name tasks of the plans {plans}; write one '
                                      'TASK_REVISION_<yyyyMMddHHmmss>.jsonl file per plan, directly in that '
                                      "plan's work folder, and send each one",
 'runtime.scope.request.plan_unbound': 'the record has no work folder recorded; bind it once with '
                                       '`{command_revise}` and a PLAN_BIND_<yyyyMMddHHmmss>.json file placed '
                                       'directly in any work folder, holding expected_revision_id and work_path, '
                                       'the folder to record',
 'runtime.scope.request.revision_file_required': 'no request file was given; write {form} directly in the '
                                                 "plan's work folder {work_path} and pass it with "
                                                 '{flag_input_json}',
 'runtime.scope.request.work_path_invalid': 'give work_path as work/<folder name> of an existing folder directly '
                                            'under the work folder',
 'runtime.scope.request.work_path_set': 'the record is already bound to {work_path}; the binding happens once, '
                                        'so revise it with a revision file in that folder',
 'runtime.scope.tasklist.revision_shape': 'give tasks as an array of objects in file order: an existing task as an '
                                          'object with its id and any changed fields, each id at most once and '
                                          'from the current task list, or a new task with title, summary, action, '
                                          'and target and no id',
 'runtime.scope.request.outside_work': 'the request file must sit directly in an allocated work folder; run '
                                       '`{command_initialize}` to allocate one',
 'runtime.scope.task.plan_required': 'resubmit with {flag_plan} <owning plan id>',
 'runtime.scope.transcript.origin': 'resubmit with {flag_yt} <video-id-or-url>; no other origin is wired',
 'runtime.scope.transcript.unavailable': 'check the video id and that YouTube serves English captions for '
                                         'it, then resubmit'
}

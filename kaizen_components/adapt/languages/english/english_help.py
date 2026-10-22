# kaizen-language-pack {"kind":"language_pack","language":"english","schema_version":1,"role":"messages"}
"""English help, denial and recovery sentences for kaizen_components/adapt."""

PACK = {'help.area.adapt.delegation': 'Workflow:\n'
                               '\n'
                               '1. Agree on the design with the user; record decisions through scope '
                               'question ask and scope answer create.\n'
                               '2. Organize the design into a small core and complete conditional files, '
                               'each with a reading condition.\n'
                               '3. Bind that specification to a plan revision. Preparation help explains '
                               'the manifest and binding.\n'
                               '4. Prepare an assignment for the chosen target; keep its final body within '
                               'the configured character limit.\n'
                               '5. Return the saved request and give it to a worker. Your agent host '
                               'launches the worker.\n'
                               '6. Track unanswered requests with search or adapt situation report for the '
                               'whole hierarchy.\n'
                               "7. Accept the worker's response, linked to the original request.\n"
                               '8. Review scope, changes, and evidence; use verify delegation check before '
                               'completing the work.\n'
                               '\n'
                               'Open only the details for the step you need:\n'
                               '    kaizen.py adapt delegation prepare --help\n'
                               '    kaizen.py adapt delegation return --help\n'
                               '    kaizen.py adapt delegation search --help\n'
                               '    kaizen.py adapt delegation accept --help\n'
                               '    kaizen.py verify delegation check --help',
 'help.leaf.adapt.delegation.accept': 'Pass the original request packet ID with --id and supply a result '
                                      'file:\n'
                                      '    kaizen.py adapt delegation accept --id REQUEST_PACKET_ID '
                                      '--input_json result.json\n'
                                      'result.json:\n'
                                      '    {\n'
                                      '      "title": "Storage result",\n'
                                      '      "summary": "Completed the requested storage changes.",\n'
                                      '      "body": "Changed files: ... Passed: ... Failed: ... Not run: '
                                      '..."\n'
                                      '    }\n'
                                      "The result copies the request's target and source identity. Its "
                                      'body must fit delegation.body_character_limit, configured as 81920 characters. '
                                      'Multiple results may answer the same request.\n'
                                      'The first result makes the request answered and removes it from '
                                      'open-delegation reporting. Acceptance records a response; the '
                                      'parent still reviews scope, changes, and verification evidence '
                                      'before completing tasks. Task and plan completion are separate '
                                      'operations.\n'
                                      '\n'
                                      'Review recorded results: kaizen.py adapt delegation return --help.\n'
                                      'Check review evidence: kaizen.py verify delegation check --help.\n'
                                      'After verification, task completion details: kaizen.py adapt task '
                                      'complete --help.',
 'help.leaf.adapt.delegation.prepare': 'Before preparing:\n'
                                       "Record the user's decisions through scope question ask and scope "
                                       'answer create. Binding sources must be answered Q&A attributed to '
                                       'owner or joint; model-only material is supporting evidence.\n'
                                       'The parent organizes those decisions into a core and complete '
                                       'conditional files under its allocated directory in work/. The CLI '
                                       'checks and preserves the package.\n'
                                       '\n'
                                       'The specification manifest is a JSON file containing:\n'
                                       '    format: 1\n'
                                       '    core: {path, sha256}\n'
                                       '    sections: [{key, path, sha256, covers, load_when}]\n'
                                       '    sources: [{id, content_hash, record_id, revision_id, role}]\n'
                                       '    coverage: [{source_id, requirement, targets}]\n'
                                       'Paths are relative to the manifest. Each section says what it '
                                       'covers and when to read it. A source names its Q&A row, matching '
                                       'revision/hash, and binding or supporting role. Coverage maps each '
                                       'binding source requirement to core or section keys.\n'
                                       '\n'
                                       'Bind the manifest to the plan; replace the example IDs and WORK '
                                       'path:\n'
                                       '    kaizen.py scope plan revise --id PLAN_ID --input_json '
                                       'binding.json\n'
                                       'binding.json:\n'
                                       '    {\n'
                                       '      "expected_revision_id": "CURRENT_PLAN_REVISION_ID",\n'
                                       '      "design_spec_path": "work/WORK/design.json"\n'
                                       '    }\n'
                                       'Use scope research revise for a research record. See scope plan '
                                       'revise --help or scope research revise --help for other fields.\n'
                                       'Programs use the member revisions pinned in their program '
                                       "manifest. After binding a member's specification, update the "
                                       "program's member list to that revision when needed: kaizen.py "
                                       'scope program revise --help.\n'
                                       '\n'
                                       'Write the assignment in request.json:\n'
                                       '    {\n'
                                       '      "title": "Storage work",\n'
                                       '      "summary": "Implement the agreed storage changes.",\n'
                                       '      "body": "Allowed files: ... Forbidden files: ... Required '
                                       'checks: ...",\n'
                                       '      "payload_json": {"verification": {"required_checks": '
                                       '["unit_tests"]}}\n'
                                       '    }\n'
                                       'The identifier may name a program, plan, research record, or task. '
                                       'To select several tasks, pass their plan or research record ID and '
                                       'add task_ids: ["t_...", "t_..."].\n'
                                       'A plan/task request includes the specification core and '
                                       'conditional links. A program request lists member core/index links '
                                       "to open before each member's work.\n"
                                       'The final assembled body, including generated text, must fit '
                                       'delegation.body_character_limit, configured as 81920 characters. Reduce '
                                       'immediate content through progressive disclosure when it is too '
                                       'large.\n'
                                       'The optional verification.required_checks checklist in '
                                       'payload_json names checks the parent must evidence before a result '
                                       'can pass verify delegation check.\n'
                                       'Preparation returns a request packet ID and preserves the selected '
                                       'source revisions. Next: kaizen.py adapt delegation return --help.',
 'help.leaf.adapt.delegation.return': 'Read the saved body, caller metadata, source routes, integrity '
                                      'facts, and request/result links. A request lists its recorded '
                                      'responses; a response identifies its request.\n'
                                      '\n'
                                      'Give the saved assignment to a worker through your agent host. The '
                                      "host performs worker launch. For a program, open each member's "
                                      'core/index before executing that member. Open complete conditional '
                                      'files when their reading conditions apply.\n'
                                      'The packet retains its original sources after later plan or Q&A '
                                      'changes. Check content_hash_verified and any '
                                      'source_integrity_ok/source_problems before relying on it; changed '
                                      'or missing managed files are reported.\n'
                                      '\n'
                                      "To record the worker's response: kaizen.py adapt delegation accept "
                                      '--help.',
 'help.leaf.adapt.delegation.search': '--id matches the exact program, plan, research, or task target. '
                                      '--query searches packet text; results contain bounded metadata. '
                                      '--limit caps returned rows.\n'
                                      '--status unanswered or answered selects requests only. Unanswered '
                                      'means no result is recorded; answered means at least one result is '
                                      'recorded. These states describe stored responses, not worker '
                                      'liveness or verification approval.\n'
                                      '\n'
                                      'Find unanswered requests for one target:\n'
                                      '    kaizen.py adapt delegation search --id TARGET_ID --status '
                                      'unanswered --limit 20\n'
                                      'Include a goal/program/plan and all its descendants:\n'
                                      '    kaizen.py adapt situation report --id GOAL_PROGRAM_OR_PLAN_ID\n'
                                      'The report omits packet bodies and omits the delegation list when '
                                      'empty. historical_unlinked marks requests whose earlier pairing was '
                                      'never recorded; it does not establish unfinished work.\n'
                                      '\n'
                                      'Read a selected packet: kaizen.py adapt delegation return --help.',
 'help.leaf.adapt.task.complete': "Completion checks the task's declared action against the file system: a "
                                  'create target must exist, an edit target must exist with a changed hash, and a '
                                  'move target must be gone with its destination carrying its hash. For a delete '
                                  "task it first moves the target into the plan folder's recycle/ with a log. On "
                                  'completion of a create, edit, or move task, the baselines of later ready tasks '
                                  'on the same file are refreshed to the file as it now stands.\n\n'
                                  'A run task whose target is a test module file under tests/ completes only once '
                                  '`verify test run` has recorded a run of that module since the task was created. A '
                                  'run task whose target is any other code file lint audits, kaizen.py aside, '
                                  'completes only once `verify audit lint` has recorded that file as it stands, '
                                  'checked since the task was created and with no finding.\n\nInvoking from '
                                  "$KAIZEN or beneath it also allows external delete targets, recycled into the "
                                  "owning plan's Kaizen work folder. Project invocations require targets inside "
                                  'their project or data root. Protected roots, data stores, links and recycle '
                                  'contents remain excluded.',
 'identifier.delegation_request': 'REQUEST_PACKET_ID',
 'identifier.delegation_target': 'PROGRAM_PLAN_RESEARCH_OR_TASK_ID',
 'identifier.learning': 'l_...',
 'identifier.packet': 'PACKET_ID',
 'identifier.resume.plan': 'p_...',
 'identifier.resume.program': 'prg_...',
 'identifier.resume.research': 'p_...',
 'identifier.situation': '<g_..., prg_... or p_...>',
'runtime.adapt.planning.completion_prefix_invalid': 'declare a nonempty completion-question prefix without surrounding whitespace in the language pack',
 'runtime.adapt.planning.completion_prefix': 'Is this plan complete?',
 'runtime.adapt.planning.action_invalid': 'name complete or abandon; every other state follows from the work '
                                          'under the record',
 'runtime.adapt.planning.checkpoint_context_limit': 'submit a shorter navigation note; do not duplicate program, '
                                                    'plan, or task prose',
 'runtime.adapt.planning.checkpoint_context_type': 'supply resume_context as a string',
 'runtime.adapt.planning.checkpoint_expected': 'supply the checkpoint id `{command_adapt_program_resume}` '
                                               'returns, or explicit JSON null for a program without one',
 'runtime.adapt.planning.checkpoint_nullable_id': 'supply {field} as a nonblank string, or null',
 'runtime.adapt.planning.checkpoint_program_ready': 'a resume note is written under a ready or progressing '
                                                    'program; revise the program to return it to work',
 'runtime.adapt.planning.checkpoint_stale': 'resume the program with `{command_adapt_program_resume}` and '
                                            'resubmit with the checkpoint id it returns',
 'runtime.adapt.planning.completion_authority': "the record type's owner_completes switch is true, so the owner's "
                                                'recorded approval completes it. Ask '
                                                '"{COMPLETION_QUESTION_PREFIX} ..." through '
                                                '`{command_scope_question_ask}`, have the owner answer it with '
                                                '{decision_field}={approved} against this exact revision, then retry',
 'runtime.adapt.planning.goal_abandoned': 'revise the abandoned goal before implementing or completing it',
 'runtime.adapt.planning.goal_completed': 'a completed goal changes state only through a revision',
 'runtime.adapt.planning.goal_not_implemented': 'implement the goal before completing it; completed follows only '
                                                'from implemented',
 'runtime.adapt.planning.goal_ready_work': 'complete or abandon every ready record the goal lists, or revise the '
                                           'goal, before implementing the goal',
 'runtime.adapt.planning.group_abandoned': 'revise each abandoned plan to return it to work, or move it out of '
                                           "the group with `{command_scope_plan_revise}` and out of the program's "
                                           'members with `{command_scope_program_revise}`',
 'runtime.adapt.planning.group_members': "list every plan of the group, and only those, among the program's "
                                         'members with `{command_scope_program_revise} {flag_id} {id}`',
 'runtime.adapt.planning.group_missing': 'name a plan group a plan or research record carries; '
                                         '`{command_scope_plan_search}` lists plans with their groups',
 'runtime.adapt.planning.plan_abandoned': 'revise the abandoned {noun} before completing it',
 'runtime.adapt.planning.plan_completed': 'a completed {noun} changes state only through a revision',
 'runtime.adapt.planning.plan_not_implemented': 'complete or abandon every task of the {noun} first; completed '
                                                'follows only from implemented, which the tooling sets when every '
                                                'task is completed or abandoned',
 'runtime.adapt.planning.plan_resume_abandoned': 'revise the abandoned {plan_type} before resuming it',
 'runtime.adapt.planning.plan_resume_completed': 'revise the completed {plan_type} to add tasks before resuming',
 'runtime.adapt.planning.plan_resume_implemented': 'complete the implemented {plan_type}, or revise it to add '
                                                   'tasks before resuming',
 'runtime.adapt.planning.plan_state_written': "the record's state is derived from its tasks and written in the "
                                              'same write: ready, progressing, implemented, or abandoned',
 'runtime.adapt.planning.plan_unbound': 'the plan has no work folder; bind it with scope plan revise and a '
                                        'PLAN_BIND_<yyyyMMddHHmmss>.json file placed directly in any work folder, '
                                        'holding work_path, the folder to record, before completing a delete task',
 'runtime.adapt.planning.program_abandoned': 'revise the abandoned program before completing it',
 'runtime.adapt.planning.program_completed': 'a completed program changes state only through a revision',
 'runtime.adapt.planning.program_not_implemented': 'settle every member of the program first; completed follows '
                                                   'only from implemented, which the tooling sets when every task '
                                                   'under it is completed or abandoned',
 'runtime.adapt.planning.recycle_folder_changed': '{path} appeared under {target} during the move; the moved '
                                                  'files stay in recycle/; remove or recycle the new file, then run '
                                                  '{command_adapt_task_complete} again',
 'runtime.adapt.planning.recycle_missing': 'the delete target {target} does not exist and nothing was recycled for '
                                           'task {task_id}; revise the task target',
 'runtime.adapt.planning.recycle_name_length': 'the recycled name {name} exceeds 255 characters; revise the task '
                                               'target',
 'runtime.adapt.planning.recycle_outside': 'revise the task target: roots, links, the data root db/ and runtime/, '
                                           'and recycle/ contents are excluded; project invocations also require '
                                           'the target inside their project or data root. Invocation from $KAIZEN '
                                           'or beneath it permits external targets in Kaizen-owned plans',
 'runtime.adapt.planning.recycle_rerun': 'the move stopped at {failed_path} after moving {moved_count} file(s); fix '
                                         'the cause and run {command_adapt_task_complete} --id {task_id} with the '
                                         'same expected ids again, the moved files stay in recycle/',
 'runtime.adapt.planning.task_abandoned': 'revise the abandoned task before completing it',
 'runtime.adapt.planning.task_action_unmet': 'task {task_id} declares {action} on {target}; found {found}; perform '
                                             'the action, or revise the task with {command_scope_task_revise} --id '
                                             '{task_id} --input_json <plan folder>/TASK_REVISION_<yyyyMMddHHmmss>.json',
 'runtime.adapt.planning.task_run_unrecorded': 'task {task_id} runs the test module {module}, and Kaizen holds no '
                                               'run of it since the task was created; run {command_verify_test_run} '
                                               'on {module}, then complete the task',
 'runtime.adapt.planning.task_lint_unrecorded': 'task {task_id} lints {target}, and Kaizen holds no clean lint '
                                                'of it as it stands since the task was created ({found}); run '
                                                '{command_verify_audit_lint} on {target}, fix every finding, then '
                                                'complete the task',
 'runtime.adapt.planning.task_completed': 'a completed task changes state only through a revision',
 'runtime.adapt.planning.task_parent_abandoned': 'revise the abandoned owning plan before mutating its tasks',
'runtime.adapt.records.blocker_cursor': 'use the exact next_cursor returned by this list action',
 'runtime.adapt.records.blocker_id': 'pass {flag_id}',
'runtime.adapt.area.source_route': '; read source records with `{route}`',
 'runtime.adapt.area.unavailable': 'this area is being developed; no invocation is served until the '
                                   'feature is designed',
 'runtime.adapt.blocker.id_required': 'pass {flag_id}',
 'runtime.adapt.task.plan_required': 'resubmit with {flag_plan} <owning plan id>'
}

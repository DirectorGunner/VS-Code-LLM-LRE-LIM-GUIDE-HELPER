# kaizen-language-pack {"kind":"language_pack","language":"english","schema_version":1,"role":"messages"}
"""English help, layout labels and admission guidance for the Reprose campaign CLI."""

PACK = {
    'campaign.arguments': 'positional arguments',
    'campaign.command_metavar': 'COMMAND',
    'campaign.conformance_metavar': 'OPERATION',
    'campaign.description': 'Reprose campaign commands: rewrite documentation prose for inference models, then '
                            'conform it into a skill whose folder and file names say what each file holds.',
    'campaign.error.action': 'run {command} {help}, correct the indicated argument and retry',
    'campaign.error.conformance.approval': '{approve} needs {target} and {words}',
    'campaign.error.conformance.flag': '{operation} does not take {flag}',
    'campaign.error.conformance.operation': 'unknown operation {value}: use {operations}',
    'campaign.error.message': 'The campaign command arguments are invalid.',
    'campaign.help': 'show this help message and exit',
    'campaign.help.conformance': "conform the campaign's files: start conformance, show its status, approve the "
                                 'reviewed candidate for a target root, or deploy it',
    'campaign.help.conformance.operation': '{start} skips the unfinished author tasks and queues the audit; '
                                           '{status} shows the steps, findings, review and deployment; {approve} '
                                           'approves the reviewed candidate for {target} with {words}; {deploy} '
                                           'runs the next deploy task, or every one with {all}',
    'campaign.help.contract': 'emit the authoring contract, finding-code catalogue, and accepted exemplars',
    'campaign.help.integrate': 'integrate one deterministically verified file',
    'campaign.help.prepare': 'write one exact prose-span worker packet',
    'campaign.help.purge': "delete one finished campaign's rows from the campaign database; refused while "
                           'a controller of the campaign is live or any of its tasks is neither done nor '
                           'skipped',
    'campaign.help.repin': 're-bind the campaign to the running engine packages, keeping every integrated '
                           "file's completion record accepted under the pins that produced it",
    'campaign.help.reprocess': 'inspect a rejected, damaged, set-aside or skipped file; {apply} returns it '
                               'to ready and keeps its previous result as an event',
    'campaign.help.scan': 'prepare every manifest file read-only and list the packet refusals',
    'campaign.help.status': "show the shard's task counts by state, its set-aside files and the campaign's "
                            'stage',
    'campaign.help.verify': 'verify one exact worker patch submission',
    'campaign.options': 'options',
    'campaign.usage': 'usage:',
'campaign.message.label.patch_submission': 'patch submission',
 'campaign.message.label.semantic_review': 'semantic review',
 'campaign.message.reprocessing.active_claim': 'cannot reprocess a file a worker holds: {rel}',
 'campaign.message.reprocessing.authority_unavailable': 'reprocessing authority unavailable: {exc}',
 'campaign.message.reprocessing.completion_required': 'a finished file needs {flag_completion_sha256} '
                                                      'naming its current completion record',
 'campaign.message.reprocessing.fresh_rejection_required': 'reprocessing a finished file requires a fresh '
                                                           'rejection or an invalid completion record; a '
                                                           'clean completion is refused',
 'campaign.message.reprocessing.manifest_relation_required': 'reprocessing requires an exact manifest '
                                                             'relation',
 'campaign.message.reprocessing.nothing_to_return': '{rel} is already waiting to be authored; nothing to '
                                                    'reprocess',
 'campaign.message.reprocessing.record_digest_mismatch': '{flag_completion_sha256} does not match the '
                                                         'current completion record',
 'campaign.message.reprocessing.task_unregistered': 'the campaign database has no author task for {rel}',
 'campaign.message.submission.input_outside': '{label} must stay below the campaign root: {resolved}',
 'campaign.message.submission.manifest_relation': 'rel is not in the source manifest: {canonical}',
 'campaign.message.submission.patch_load': 'cannot load strict patch submission from {resolved}: {exc}',
 'campaign.message.submission.patch_order': 'patches must be an ordered array',
 'campaign.message.submission.patch_top_level': 'patch submission must have exactly the top-level key '
                                                "'patches'",
 'campaign.message.submission.report_outside': 'report destination escapes report root: {target}',
 'campaign.message.submission.report_write': 'cannot write report {target}: {exc}',
 'campaign.message.submission.review_pass': 'semantic review is not an exact PASS for this submission',
 'campaign.message.submission.review_schema': 'semantic review has an invalid schema',
 'campaign.message.submission.review_unneeded': 'unchanged technical content does not accept a semantic '
                                                'review receipt',
 'campaign.message.submission.source_outside': 'source rel escapes configured source root: {rel}',
 'campaign.message.submission.source_refused': 'source refused before any author call, {codes}: {rel}',
 'campaign.message.submission.verifier_authority': 'deterministic verifier returned mismatched source '
                                                   'authority',
 'campaign.message.submission.working_outside': 'working destination escapes root: {target}',
'campaign.validation.completion.array': 'accepted_completions must be an array',
 'campaign.validation.completion.boolean': 'accepted completion {flag} must be true or false: {kind}',
 'campaign.validation.completion.duplicate': 'accepted completion kind is declared twice: {kind}',
 'campaign.validation.completion.fields': 'each accepted completion declares exactly {required}, '
                                          'optionally {optional}',
 'campaign.validation.completion.kind': 'accepted completion kind must be a nonempty string other than '
                                        '{reserved_kind}',
 'campaign.validation.config.mode': 'campaign authoring_mode must be "file" or "span"',
 'campaign.validation.config.object': 'campaign config must be a JSON object',
 'campaign.validation.config.refused': 'campaign config refused: {error}',
 'campaign.validation.config.skill': 'campaign skill must be one path component',
 'campaign.validation.config.version': 'campaign config schema_version must be 1',
 'campaign.validation.hash.lowercase': '{label} must be a lowercase SHA-256',
 'campaign.validation.hash.unreadable': 'cannot hash {path}: {error}',
 'campaign.validation.json.duplicate_key': 'duplicate JSON key: {json_key}',
 'campaign.validation.json.nonfinite': 'non-finite JSON number: {value}',
 'campaign.validation.json.unreadable': 'cannot load strict JSON from {path}: {error}',
 'campaign.validation.label.manifest': 'source manifest',
 'campaign.validation.label.policy': 'verification policy',
 'campaign.validation.label.source_root': 'source root',
 'campaign.validation.label.superseded_hash': 'superseded {name} hash',
 'campaign.validation.label.working_root': '{kind} working root',
 'campaign.validation.manifest.duplicate': 'duplicate or case-colliding manifest rel: {rel}',
 'campaign.validation.manifest.empty': 'manifest contains no rows for {skill}',
 'campaign.validation.manifest.entries': 'source manifest must contain an entries array',
 'campaign.validation.manifest.mismatch': 'source manifest hash mismatch: expected {expected}, got '
                                          '{actual}',
 'campaign.validation.path.directory': '{label} must be a directory: {path}',
 'campaign.validation.path.nonempty': '{label} path must be a nonempty string',
 'campaign.validation.path.plain_file': '{label} must be a plain file: {path}',
 'campaign.validation.path.unavailable': '{label} is unavailable: {path}: {reason}',
 'campaign.validation.pins.array': 'superseded_tool_hashes must be an array',
 'campaign.validation.pins.current': 'a superseded tool-hash entry equals the current pins',
 'campaign.validation.pins.duplicate': 'a superseded tool-hash entry is declared twice',
 'campaign.validation.pins.fields': 'each superseded tool-hash entry declares exactly {fields}',
 'campaign.validation.pins.mismatch': '{name} tool hash mismatch: expected {expected}, got {actual}',
 'campaign.validation.policy.mismatch': 'policy hash mismatch: expected {expected}, got {actual}',
 'campaign.validation.rel.canonical': 'rel is not canonical: {value}',
 'campaign.validation.rel.nonempty': 'rel must be a nonempty POSIX path',
 'campaign.validation.rel.skill': 'rel must begin with {skill}/',
 'campaign.validation.report.contained': 'report_root must stay below the working root',
 'campaign.validation.report.relative': 'report_root must be a nonempty relative path',
 'campaign.validation.roots.absolute': 'each {kind} superseded working root must be an absolute path '
                                       'string',
 'campaign.validation.roots.array': '{kind} superseded_working_roots must be an array',
 'campaign.validation.roots.current': 'a {kind} superseded working root equals the current working root',
 'campaign.validation.roots.duplicate': 'a {kind} superseded working root is declared twice: {value}',
 'campaign.validation.source.nonempty': 'source root path must be a nonempty string',
 'campaign.validation.source.refused': 'source root refused ({reason}): {path}',
 'campaign.validation.source.unresolvable': 'unresolvable',
 'campaign.validation.verification.rejected': 'submission failed deterministic verification: {codes}',
 'campaign.validation.work.contained': 'working_root must stay below the campaign work folder',
 'campaign.validation.work.directory': 'campaign work folder must be a directory: {path}',
 'campaign.validation.work.relative': 'working_root must be a nonempty relative path',
 'campaign.validation.work.unavailable': 'campaign work folder is unavailable: {path}: {reason}',
'discovery.operation.inspect_entry': 'inspect entry',
 'discovery.operation.open_directory': 'open directory',
 'discovery.warning.excluded': 'Excluded {path}: {operation}: {error}'
}

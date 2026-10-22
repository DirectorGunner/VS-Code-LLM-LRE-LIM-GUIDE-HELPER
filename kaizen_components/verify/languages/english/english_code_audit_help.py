# kaizen-language-pack {"kind":"language_pack","language":"english","schema_version":1,"role":"messages"}
"""English help, diagnostic and recovery sentences for kaizen_components/verify/code_audit."""

PACK = {
'core.verify.audit_errors.devroot.missing': 'DEVROOT {path} is unavailable',
 'core.verify.audit_errors.devroot.undeclared': 'DEVROOT is undeclared',
 'core.verify.audit_errors.inventory.ambiguous': 'ambiguous content relocation for SHA-256 {hash}; list '
                                                 'each such move as "old=new" in the payload\'s {field}',
 'core.verify.audit_errors.inventory.collision': 'audit contains a cross-platform case-folded path '
                                                 'collision',
 'core.verify.audit_errors.inventory.directory_moves': 'directory relocation mappings are not one-to-one',
 'core.verify.audit_errors.inventory.unmatched': 'simultaneous unmatched deletions and additions could be '
                                                 'moved-and-edited files; list each move as "old=new" in '
                                                 "the payload's {field}, or pass an empty {field} list to "
                                                 'record them as deletions and additions',
 'core.verify.audit_errors.kind.directory': 'directory',
 'core.verify.audit_errors.kind.file': 'file',
 'core.verify.audit_errors.limits.order': '{target} must be lower than {maximum}',
 'core.verify.audit_errors.limits.positive': '{setting} is {value}, not a positive integer',
 'core.verify.audit_errors.limits.source': '{filename} cannot supply the audit limits: {reason}',
 'core.verify.audit_errors.path.portable': 'non-portable {kind} name: {name}',
 'core.verify.audit_errors.relocation.conflict': 'conflicting relocation for {path}',
 'core.verify.audit_errors.relocation.destination': 'multiple relocations target {path}',
 'core.verify.audit_errors.relocation.pair': 'invalid relocation {value}; expected OLD=NEW',
 'core.verify.audit_errors.relocation.path': 'invalid relocation path: {path}',
 'core.verify.audit_errors.run.running_row': 'audit completion did not update exactly one running row',
 'core.verify.audit_errors.scan.link': 'audit target is a link or junction: {path}',
 'core.verify.audit_errors.scan.missing': 'audit target does not exist: {path}',
 'core.verify.audit_errors.scan.outside': 'audit target is outside the workspace: {path}',
 'core.verify.audit_errors.scan.read': 'cannot audit {path} beneath the workspace {workspace}: {error}',
 'core.verify.audit_errors.scan.traversal': 'incomplete repository traversal: {errors}',
 'core.verify.audit_errors.scan.workspace': 'workspace root must be a real directory: {path}',
 'core.verify.audit_errors.tokenizer.asset': 'fixed audit tokenizer is unavailable: no declared model root '
                                             'holds {path}',
 'core.verify.audit_errors.tokenizer.file': 'fixed audit tokenizer failed for {path}: {error}',
 'core.verify.audit_errors.tokenizer.hash': 'fixed audit tokenizer hash mismatch: expected {expected}, '
                                            'observed {observed}',
 'core.verify.audit_errors.tokenizer.load': 'fixed audit tokenizer could not be loaded: {error}',
 'core.verify.audit_errors.tokenizer.read': 'fixed audit tokenizer is unavailable: {path}: {error}',
 'core.verify.audit_errors.tokenizer.size': 'fixed audit tokenizer size mismatch: expected {expected}, '
                                            'observed {observed}',
 'core.verify.audit_errors.tokenizer.text': 'fixed audit tokenizer failed for text input: {error}',
 'core.verify.audit_errors.tokenizer.utf8': 'code file is not readable UTF-8: {path}: {error}',
 'core.verify.audit_errors.workspace.directory': 'source root is not a directory: {path}',
 'core.verify.audit_errors.workspace.missing': 'source root is unavailable: {path}',
'core.verify.code_classification.data': '{folder}/ is always excluded',
 'core.verify.code_classification.dependency': '{folder}/ is always excluded',
 'core.verify.code_classification.documentation': 'governance and documentation files are excluded',
 'core.verify.code_classification.generated': 'generated lock/data artifacts are excluded',
 'core.verify.code_classification.html': 'documentation HTML is excluded',
 'core.verify.code_classification.link': 'links and junctions are excluded',
 'core.verify.code_classification.self_ignored': '{folder}/ ignores all of its content in its own .gitignore',
 'core.verify.code_classification.unreadable': 'file could not be inspected: {error}',
 'core.verify.code_classification.unsupported': 'file role is not an authored code role',
'core.verify.reviewer_errors.configuration.audit_keys': 'configuration.toml [code_audit] contains unknown '
                                                         'reviewer-lane keys',
 'core.verify.reviewer_errors.configuration.empty': 'configuration.toml declares nothing the filename '
                                                    'reviewer can read',
 'core.verify.reviewer_errors.configuration.review_keys': 'configuration.toml [code_audit.filename_review] '
                                                          'contains unknown keys',
 'core.verify.reviewer_errors.configuration.version': 'configuration.toml schema_version must be exactly 1',
 'core.verify.reviewer_errors.model.string': 'configuration.toml filename reviewer model must be a '
                                             'nonempty string',
 'core.verify.reviewer_errors.prompt.limit': 'configuration.toml filename_gen_prompt must contain '
                                             '{prompt_field}',
 'core.verify.reviewer_errors.prompt.source': 'configuration.toml filename_gen_prompt must contain '
                                              '<source> exactly once',
 'core.verify.reviewer_errors.prompt.string': 'configuration.toml filename_gen_prompt must be a nonempty '
                                              'string',
 'core.verify.reviewer_errors.runtime.allowed': 'configuration.toml [code_audit.filename_review] runtime '
                                                'must be one of {runtimes}',
 'core.verify.reviewer_errors.runtime.process': 'configuration.toml [code_audit.filename_review] runtime '
                                                '{runtime} runs a chat model in process, outside the '
                                                "reviewer's bound",
 'core.verify.reviewer_errors.url.loopback': 'configuration.toml [code_audit.filename_review] base_url '
                                             'must be a loopback HTTP URL',
 'core.verify.reviewer_errors.url.profile': 'configuration.toml [code_audit.filename_review] base_url is '
                                            'not admitted with runtime llama_cpp, whose server address is '
                                            "the active profile's",
'operation.verify.audit.action_help': 'run `kaizen.py {command_verify_audit} {flag_help}`; vector '
                                       'lifecycle actions belong to `{command_manage_vector}`',
 'operation.verify.audit.action_unknown': 'code audit action {action!r} is not implemented',
 'operation.verify.audit.active': 'wait for the active audit or stop its visible terminal',
 'operation.verify.audit.authored_target': 'target an authored code file or a directory containing '
                                           'authored code',
 'operation.verify.audit.default_action': 'name one file or directory below the workspace root',
 'operation.verify.audit.devroot_boundary': 'name a dev_root inside $DEVROOT, or omit it to use DEVROOT, '
                                            'then rerun',
 'operation.verify.audit.devroot_location': 'set DEVROOT to the folder holding the shared Python '
                                            'environment and model servers',
 'operation.verify.audit.devroot_required': 'declare DEVROOT, the folder holding the shared Python '
                                            'environment and model servers, then rerun',
 'operation.verify.audit.finding_limit': 'pass {flag_limit} from 1 through {MAX_FINDING_LIMIT}',
 'operation.verify.audit.finding_offset': 'pass a nonnegative --offset',
 'operation.verify.audit.finding_severity': 'pass --severity MUST or SHOULD',
 'operation.verify.audit.incomplete': 'correct the reported audit boundary or runtime failure and rerun '
                                      '`{command_verify_audit_lint}` with no path',
 'operation.verify.audit.interrupted': 'rerun `{command_verify_audit_lint}` with no path when ready',
 'operation.verify.audit.inventory_changed': 'rerun `{command_verify_audit_lint}` with no path so findings '
                                             'and inventory share one revision',
 'operation.verify.audit.lease_lost': 'discard this incomplete run and start a new '
                                      '`{command_verify_audit_lint}` codebase check',
 'operation.verify.audit.limits_declaration': 'correct the declaration in {FILENAME}; a target is reported '
                                              'without failing and so must sit below the bound whose '
                                              'breach does fail',
 'operation.verify.audit.reviewer_declaration': 'repair the [code_audit.filename_review] section of '
                                                'configuration.toml',
 'operation.verify.audit.run_unknown': 'resubmit with a run id that `kaizen.py '
                                       '{command_verify_audit_search}` or a `{command_verify_audit_lint}` '
                                       'answer names',
 'operation.verify.audit.served_runtime': 'select one of the served runtimes {runtimes} as the '
                                          '[code_audit.filename_review] runtime',
 'operation.verify.audit.tokenizer_optional': 'restore the exact fixed tokenizer bytes, or drop '
                                              '`{flag_tokens}` to check every bound that does not need '
                                              'them',
 'operation.verify.audit.tokenizer_required': 'rerun `{command_verify_audit_lint}` with the fixed '
                                              'tokenizer available',
 'operation.verify.audit.tokenizer_restore': 'restore the exact fixed tokenizer bytes and rerun '
                                             '`{command_verify_audit_lint}` with no path'
}

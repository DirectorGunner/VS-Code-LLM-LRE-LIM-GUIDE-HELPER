# kaizen-language-pack {"kind":"language_pack","language":"english","schema_version":1,"role":"messages"}
"""English help, diagnostic and recovery sentences for kaizen_components/code_vectors."""

PACK = {
'runtime.manage.adapters.vector.action': 'code-vector action {action!r} is not implemented',
 'runtime.manage.adapters.vector.devroot_bound': 'name a {field_dev_root} inside $DEVROOT, or omit it to '
                                                 'use DEVROOT, then rerun',
 'runtime.manage.adapters.vector.devroot_payload': 'name {field_dev_root} in the {flag_input_json} '
                                                   'payload, the folder holding the shared Python '
                                                   'environment',
 'runtime.manage.adapters.vector.devroot_required': 'declare DEVROOT, the folder holding the shared Python '
                                                    'environment, then rerun',
 'runtime.manage.adapters.vector.directory': 'pass a normalized workspace-relative directory',
 'runtime.manage.adapters.vector.help': 'run `kaizen.py {command_manage_vector} {flag_help}` for the '
                                        'bounded verb contract',
 'runtime.manage.adapters.vector.workspace_directory': 'restore the project folder kaizen.py selected as a '
                                                       'directory, then rerun',
 'runtime.manage.adapters.vector.workspace_missing': 'restore the project folder kaizen.py selected, then '
                                                     'rerun',
'runtime.manage.vector.limit_conflict': 'name the file cap once: {flag_limit} or the max_files field, '
                                         'never both',
'runtime.manage.vector_runtime.attention.build': 'the installed PyTorch/Transformers build lacks cuDNN '
                                                  'SDPA',
 'runtime.manage.vector_runtime.attention.cuda': 'cuDNN SDPA is unavailable on the selected CUDA '
                                                 'installation',
 'runtime.manage.vector_runtime.attention.heads': 'query heads must be divisible by key/value heads',
 'runtime.manage.vector_runtime.attention.weights': '{implementation} does not return attention weights',
 'runtime.manage.vector_runtime.batch.context': 'shorten the query or refactor the oversized target line',
 'runtime.manage.vector_runtime.batch.positive': 'reranker batch controls must be positive',
 'runtime.manage.vector_runtime.benchmark.capacity': 'reranker wrapper leaves no document-token capacity',
 'runtime.manage.vector_runtime.benchmark.exact_context': 'exact-context construction produced {count} '
                                                          'tokens, expected {limit}',
 'runtime.manage.vector_runtime.benchmark.quality': 'one or more reranker quality controls failed',
 'runtime.manage.vector_runtime.benchmark.scores': 'reranker returned missing or non-finite scores',
 'runtime.manage.vector_runtime.checkpoint.dtype': 'unsupported or missing checkpoint dtype: {dtype}',
 'runtime.manage.vector_runtime.checkpoint.quantized': 'the selected checkpoint declares quantization',
 'runtime.manage.vector_runtime.checkpoint.restore': 'restore the exact unquantized model snapshot',
 'runtime.manage.vector_runtime.checkpoint.restore_dtype': 'restore a checkpoint with an explicit native '
                                                           'floating-point dtype',
 'runtime.manage.vector_runtime.embedding.batch': 'reduce the explicit batch size or repair the selected '
                                                  'model/runtime resources',
 'runtime.manage.vector_runtime.embedding.context': 'shorten the query or refactor the oversized source '
                                                    'unit before embedding; inputs must fit without '
                                                    'truncation',
 'runtime.manage.vector_runtime.embedding.cuda': 'select a configured local embedding profile supported by '
                                                 'this installation; {model} requires the approved CUDA '
                                                 'baseline',
 'runtime.manage.vector_runtime.embedding.directory': 'pass the exact local model snapshot directory',
 'runtime.manage.vector_runtime.embedding.install': 'install the approved PyTorch/Transformers extra in '
                                                    'the DEVROOT Kaizen venv',
 'runtime.manage.vector_runtime.embedding.native_model': 'sentence-transformer did not expose its native '
                                                         'model',
 'runtime.manage.vector_runtime.embedding.profile': 'restore the exact approved embedding profile',
 'runtime.manage.vector_runtime.embedding.restore_resources': 'restore the exact unquantized snapshot and '
                                                              'verify the selected installation VRAM '
                                                              'profile',
 'runtime.manage.vector_runtime.embedding.revision_directory': 'select the snapshot directory named by the '
                                                               'exact approved revision',
 'runtime.manage.vector_runtime.embedding.snapshot': 'restore the exact snapshot of {model} beneath a '
                                                     'declared model root, or pass its managed path',
 'runtime.manage.vector_runtime.embedding.source': 'rerun the `{audit}` codebase check before vector '
                                                   'generation',
 'runtime.manage.vector_runtime.model.revision': 'set configuration.toml code_vectors.{lane}_revision to '
                                                 'the exact lowercase 40- or 64-hex model snapshot '
                                                 'revision',
 'runtime.manage.vector_runtime.native.attention': 'attention implementation differs from the selected '
                                                   'profile',
 'runtime.manage.vector_runtime.native.cache': 'inference cache enabled',
 'runtime.manage.vector_runtime.native.dtype': 'parameter dtype differs from checkpoint dtype',
 'runtime.manage.vector_runtime.native.join': '{left}; {right}',
 'runtime.manage.vector_runtime.native.no_parameters': 'no floating-point parameters',
 'runtime.manage.vector_runtime.native.offload': 'CPU, disk, or meta-device offload detected',
 'runtime.manage.vector_runtime.native.quantized': 'quantized runtime',
 'runtime.manage.vector_runtime.native.restore': 'restore the exact unquantized checkpoint and selected '
                                                 'CUDA installation profile',
 'runtime.manage.vector_runtime.reranker.candidates': 'reduce the candidate count or repair reranker '
                                                      'resources',
 'runtime.manage.vector_runtime.reranker.cuda': 'run semantic search or use a machine matching the '
                                                'selected reranker installation profile',
 'runtime.manage.vector_runtime.reranker.directory': 'pass a local reranker snapshot directory',
 'runtime.manage.vector_runtime.reranker.identity': 'use a new profile id for changed configuration',
 'runtime.manage.vector_runtime.reranker.inspect': 'inspect the exact local reranker snapshot and runtime',
 'runtime.manage.vector_runtime.reranker.install': 'install the approved PyTorch/Transformers extra',
 'runtime.manage.vector_runtime.reranker.profile': 'restore the exact approved reranker profile',
 'runtime.manage.vector_runtime.reranker.restore': 'restore the exact unquantized reranker snapshot and '
                                                   'installation resources',
 'runtime.manage.vector_runtime.reranker.revision_directory': 'select the reranker snapshot directory '
                                                              'named by the exact revision',
 'runtime.manage.vector_runtime.reranker.score_tokens': 'yes/no score tokens are unavailable',
 'runtime.manage.vector_runtime.reranker.snapshot': 'restore the exact reranker snapshot of {model} '
                                                    'beneath a declared model root',
'runtime.manage.vector_selection.boolean': 'configuration.toml {field} must be true or false',
 'runtime.manage.vector_selection.empty_configuration': 'configuration.toml declares nothing the '
                                                        'code-vector lane can select from',
 'runtime.manage.vector_selection.exact_keys': 'configuration.toml [code_vectors] must contain exactly the '
                                               'supported keys',
 'runtime.manage.vector_selection.missing_section': 'configuration.toml must contain [code_vectors]',
 'runtime.manage.vector_selection.nonempty_string': 'configuration.toml {field} must be a nonempty string',
 'runtime.manage.vector_selection.positive_integer': 'configuration.toml {field} must be a positive '
                                                     'integer',
 'runtime.manage.vector_selection.relative_model': 'configuration.toml {field} must be a normalized '
                                                   'model-root-relative path',
 'runtime.manage.vector_selection.repair_configuration': 'repair the root configuration.toml '
                                                         '[code_vectors] selection',
 'runtime.manage.vector_selection.restore_snapshot': 'restore the exact snapshot of {model} beneath a '
                                                     'declared model root',
 'runtime.manage.vector_selection.runtime_selection': 'configuration.toml {field} must select one of the '
                                                      'runtimes {runtimes}',
 'runtime.manage.vector_selection.schema_version': 'configuration.toml schema_version must be exactly 1',
 'runtime.manage.vector_selection.select_runtime': 'select {runtime} as the configuration.toml '
                                                   '[code_vectors] {lane}_runtime',
 'runtime.manage.vector_selection.served_runtime': 'the configured {lane} runtime {selected_runtime} '
                                                   'serves a model over HTTP, and the {lane_again} lane '
                                                   'generates in process',
 'runtime.manage.vector_selection.snapshot_revision': 'configuration.toml {field} must be an exact '
                                                      'lowercase 40- or 64-hex snapshot revision',
 'runtime.manage.vector_selection.unavailable_runtime': 'the configured {lane} runtime is unavailable',
 'runtime.manage.vector_selection.unsupported_runtime': 'the configured {lane} runtime is unsupported',
 'runtime.manage.vector_selection.wrong_interpreter': 'the code-vector lane is not running in the '
                                                      'configured {lane} runtime',
'core.manage.vector_build.batch.size': 'name {batch_size} as an integer between 1 and 64 in the '
                                        '{input_json} payload',
 'core.manage.vector_build.capacity.approval': 'review the exact projection, then rerun `kaizen.py '
                                               '{rebuild}` naming {confirm_projection} and {lease_token} '
                                               'in the {input_json} payload',
 'core.manage.vector_build.capacity.space': 'free sufficient DEVROOT volume space, then resume with the '
                                            'returned projection and lease',
 'core.manage.vector_build.chunk.context': 'refactor the oversized source unit, rerun the `{audit}` '
                                           'codebase check, and resume `{rebuild}`',
 'core.manage.vector_build.command': '{family} {area} {verb}',
 'core.manage.vector_build.commit.action': 'rerun the `{audit}` codebase check and resume `{rebuild}`',
 'core.manage.vector_build.coverage.action': 'rerun the `{audit}` codebase check and resume `{rebuild}` '
                                             'without selection limits before activation',
 'core.manage.vector_build.coverage.changed': 'source differs from the captured inventory',
 'core.manage.vector_build.coverage.chunks': 'chunk payloads do not cover the current exact source units',
 'core.manage.vector_build.coverage.membership': 'payload membership differs from the current eligible '
                                                 'corpus',
 'core.manage.vector_build.coverage.provenance': 'whole-file payload lacks current ready source provenance',
 'core.manage.vector_build.coverage.unreadable': 'source is unreadable',
 'core.manage.vector_build.file.context': 'refactor each file below the selected 32,768-token context '
                                          'ceiling, rerun the `{audit}` codebase check, then update '
                                          'vectors',
 'core.manage.vector_build.files.limit': 'name the file cap as a positive integer, either {limit} or the '
                                         '{max_files} field',
 'core.manage.vector_build.inventory.action': 'rerun the `{audit}` codebase check, then resume `{rebuild}`',
 'core.manage.vector_build.profile.changed': 'another vector operation changed the build state; rerun '
                                             '{rebuild}',
 'core.manage.vector_build.profile.coverage': 'inspect missing coverage, rerun the `{audit}` codebase '
                                              'check, and resume `{rebuild}`',
 'core.manage.vector_build.profile.identity': 'use a separately named profile for a different model '
                                              'revision or configuration',
 'core.manage.vector_build.profile.inventory': 'resume {rebuild} against the current inventory',
 'core.manage.vector_build.profile.lease': 'continue the same build with its exact {lease_token} field. '
                                           'After expiry, rerun the same profile to obtain a replacement '
                                           'lease',
 'core.manage.vector_build.profile.missing': 'resume `{rebuild}` with its profiles',
 'core.manage.vector_build.profile.pair': 'build a separate candidate pair; keep both serving profiles '
                                          'active',
 'core.manage.vector_build.profile.resume': 'resume {rebuild}',
 'core.manage.vector_build.prune.unknown': 'name one of the known profile ids in the payload field '
                                           '{profile_id}',
 'core.manage.vector_build.revision.exact': 'pass the exact lowercase 40- or 64-hex model snapshot '
                                            'revision',
 'core.manage.vector_build.scope.empty': 'pass a path matching an audited directory or file, or rerun the '
                                         '`{audit}` codebase check first',
 'core.manage.vector_build.scope.path': 'name a path inside the audited workspace in the {input_json} '
                                        'payload',
 'core.manage.vector_build.source.blocked': 'refactor or re-encode the blocked source, rerun the `{audit}` '
                                            'codebase check, then resume `{rebuild}`',
 'core.manage.vector_build.source.changed': 'rerun the `{audit}` codebase check before vector generation',
 'core.manage.vector_build.update.failed': 'inspect the local source/model state, rerun the `{audit}` '
                                           'codebase check, and resume'
}

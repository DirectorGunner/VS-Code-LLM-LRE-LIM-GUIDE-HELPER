# kaizen-language-pack {"kind":"language_pack","language":"english","schema_version":1,"role":"messages"}
"""English core runtime sentences for kaizen_components: allocation, containment, and the other core. keys."""

PACK = {
'core.savmi.allocation_errors.allocation.duplicate': 'multiple retained allocations identify the same run '
                                                      'and subject',
 'core.savmi.allocation_errors.allocation.exhausted': 'no free work-directory name remained in the bounded '
                                                      'minute allocation window',
 'core.savmi.allocation_errors.allocation.reconciliation': 'ordinary work allocation requires '
                                                           'reconciliation: {state}',
 'core.savmi.allocation_errors.containment.absolute': 'write location must be an absolute path: {path}',
 'core.savmi.allocation_errors.containment.outside': 'write location is outside every allocated folder of '
                                                     '{root}: {path}',
 'core.savmi.allocation_errors.containment.redirect': 'write location passes through a link or junction: '
                                                      '{path}',
 'core.savmi.allocation_errors.directory.physical': '{label} must be a physical directory: {path}',
 'core.savmi.allocation_errors.directory.redirect': '{label} must not traverse a link or junction: {path}',
 'core.savmi.allocation_errors.label.allocated': 'allocated work directory',
 'core.savmi.allocation_errors.label.root': 'work root',
 'core.savmi.allocation_errors.root.missing': 'the active work root must already exist',
 'core.savmi.allocation_errors.root.physical': 'work_root must be an existing physical directory',
 'core.savmi.allocation_errors.subject.device': 'work subject must not be or contain a Windows device name',
 'core.savmi.allocation_errors.subject.grammar': 'work subject must be 3-4 lowercase ASCII nouns joined by '
                                                 'single underscores',
 'core.savmi.allocation_errors.subject.length': 'work subject must be at most {maximum} characters',
'core.manage.capability_store.invalid': 'persisted capability snapshot JSON is invalid for engine '
                                         '{engine}',
 'core.manage.capability_store.object': 'persisted capability snapshot JSON is not an object for engine '
                                        '{engine}',
 'core.manage.capability_store.occupied': 'a retained legacy test snapshot occupies this identity',
 'core.manage.capability_store.schema': 'capability snapshot schema identity mismatch',
'core.manage.comfy.devroot_required': 'declare DEVROOT, the folder that holds ComfyUI, or set '
                                       'KAIZEN_COMFYUI_HOME to a folder inside $KAIZEN, then rerun',
 'core.manage.comfy.home_inside': 'set KAIZEN_COMFYUI_HOME to a folder inside $DEVROOT or $KAIZEN, or '
                                  'unset it, then rerun',
 'core.manage.comfy.install_required': 'owner runs: setup\\install-comfyui.ps1 -Gpu (or bash '
                                       'setup/install-comfyui.sh --gpu); RTX 5080 (Blackwell) needs a '
                                       "cu128+ torch wheel: verify the installer's CUDA index",
 'core.manage.comfy.stop_first': 'run `{command_stop}` first',
 'core.manage.comfy.stop_timeout': 'inspect the process and retry stop. The pidfile was retained',
 'core.manage.comfy.timeout_or_log': 'raise the {field_timeout} field or inspect the server log',
'core.verify.evidence.category': 'use one of the documented exact {record_kind} categories',
 'core.verify.evidence.cite': 'cite each evidence file by its repository path',
 'core.verify.evidence.cite_once': 'cite each file once',
 'core.verify.evidence.cite_required': '{action}, at least one',
 'core.verify.evidence.count': 'cite at most {maximum} files in one list',
 'core.verify.evidence.excerpt': 'save the full log in a file, cite its path in evidence_paths, and supply an '
                                 'error excerpt no longer than {maximum} characters',
 'core.verify.evidence.expected': 'array of repository paths',
 'core.verify.evidence.expected_path': 'a repository path',
 'core.verify.evidence.file_missing': 'restore the cited file, or cite a file that exists',
 'core.verify.evidence.hash_changed': 'cite the sha256 the file has now, or restore the bytes the cited sha256 '
                                      'names',
 'core.verify.evidence.immutable': 'file a new {record_kind} to correct evidence; a misfiled {record_kind} '
                                   'is purged through `{command_purge}`',
 'core.verify.evidence.priority': 'use one of the documented exact priority values',
 'core.verify.evidence.receipt_invalid': 'cite nonempty evidence, and name each file by its repository path, '
                                         'never by an artifact id',
 'core.verify.evidence.receipt_required': 'supply the evidence required by the selected receipt writer',
 'core.verify.evidence.source_conformance': 'name the exact candidate ID, lowercase SHA-256, destination '
                                            'store, and object key',
 'core.verify.evidence.status': 'set one of the statuses a {record_kind} revision may carry, or omit '
                                '{field_status}',
'core.manage.catalog.action.action': 'name {action_field} {check}, {relink} or {delete} in the '
                                      '{input_flag} payload',
 'core.manage.catalog.action.retry': 'run `{family} {area} {verb}` with integrity, verify the selected '
                                     'physical model location, and retry',
 'core.manage.catalog.action.target': 'name one local {target_field} and the exact {model_field} in the '
                                      '{input_flag} payload',
 'core.manage.catalog.action.workspace': 'name one absolute {workspace_field} in the {input_flag} payload',
 'core.manage.catalog.error.bounded': '{error:.512}',
 'core.manage.catalog.error.devroot_absolute': 'DEVROOT must be absolute',
 'core.manage.catalog.error.directory_changed': 'directory identity changed: {path}',
 'core.manage.catalog.error.empty_shard': 'Safetensors shard is empty',
 'core.manage.catalog.error.escaped_root': 'file escaped catalog root: {path}',
 'core.manage.catalog.error.file_count': 'catalog exceeds {maximum} files: {root}',
 'core.manage.catalog.error.gguf_identity': 'selected GGUF does not match the persisted model id',
 'core.manage.catalog.error.invalid_envelope': 'reconciled provider-target envelope is invalid',
 'core.manage.catalog.error.json_object': 'JSON root is not an object: {path}',
 'core.manage.catalog.error.json_size': 'JSON file is outside the bounded size: {path}',
 'core.manage.catalog.error.location_identity': 'selected location does not validate as the same model',
 'core.manage.catalog.error.manifest_tree': 'persisted Ollama manifest is outside a models/manifests tree',
 'core.manage.catalog.error.ollama_identity': 'selected Ollama manifest does not match the persisted model '
                                              'id',
 'core.manage.catalog.error.physical_directory': 'not a physical directory: {path}',
 'core.manage.catalog.error.physical_file': 'not a physical file: {path}',
 'core.manage.catalog.error.relink_absolute': 'relink path must be absolute',
 'core.manage.catalog.error.relink_payload': 'relink requires the {path_field} field in the {input_flag} '
                                             'payload',
 'core.manage.catalog.error.shard_names': 'Safetensors index has no shard names',
 'core.manage.catalog.error.snapshot_weights': 'Hugging Face snapshot has no Safetensors weights',
 'core.manage.catalog.error.tokenizer_metadata': 'Hugging Face snapshot has no tokenizer metadata',
 'core.manage.catalog.error.weight_map': 'Safetensors index has no weight map',
'core.savmi.retained_errors.conflict': 'replacement shard already contains different retained test rows',
 'core.savmi.retained_errors.mismatch': 'replacement shard did not preserve retained test rows exactly',
'core.manage.skills.binding.address': 'bindings are address-only; remove inlined content',
 'core.manage.skills.binding.bytes': 'shorten the entry to at most {maximum} JSON bytes',
 'core.manage.skills.binding.hash': '{field} is 64 lowercase hex characters',
 'core.manage.skills.binding.list': '{field} is a list of address entries',
 'core.manage.skills.binding.maximum': 'bind at most {maximum} skills',
 'core.manage.skills.binding.object': 'each binding is an object',
 'core.manage.skills.binding.path': '{field} is store-relative, never absolute or escaping',
 'core.manage.skills.binding.required': '{skill}, {path}, {content_sha256}, and {reason} are required',
 'core.manage.skills.binding.span_ends': 'a line span names both ends or neither',
 'core.manage.skills.binding.span_order': 'line span is 1-based and ordered',
'core.manage.storage.corpus_unknown': 'register the corpus in vector_corpora first',
 'core.manage.storage.funnel_unavailable': 'the corpus funnel did not come up; check '
                                           'runtime/orchestration/vector/<corpus>/ in the project data '
                                           'root ($KAIZEN for Kaizen itself, else '
                                           '$DEVROOT/PROJECTS/Kaizen_<project folder name>)',
 'core.manage.storage.retry_exhausted': 'standby for user or retry the same command later; do not rewrite '
                                        'schema',
'core.manage.vector_funnel.mutation_schema': "upgrade the client to this engine's typed vector mutation schema",
    'core.manage.vector_funnel.precondition': 'the shard state moved after it was read; rerun the operation',
    'core.manage.vector_funnel.prune_active': 'promote another profile pair first; a profile is prunable once it is no longer active',
    'core.manage.vector_funnel.read_schema': "upgrade the client to this engine's typed vector read schema",
}

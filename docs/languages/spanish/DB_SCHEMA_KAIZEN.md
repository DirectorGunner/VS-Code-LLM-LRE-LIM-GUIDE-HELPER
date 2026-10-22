<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
> Traducción de consulta al español sudamericano. El documento original y las instrucciones vigentes conservan su autoridad; esta copia no constituye una fuente ejecutable de gobernanza.
>
> Fuente: [docs/DB_SCHEMA_KAIZEN.md](../../DB_SCHEMA_KAIZEN.md) · SHA-256: `d4a3aa74c33476a7e98adfde7ba665b0be79c067c327a47264833db1eb3315f7` · [Índice en español](INDEX.md)

<a id="kaizen-control-database-schema"></a>

# Esquema de la base de datos de control de Kaizen

Todas las tablas que declara el almacén de control, proyectadas a partir del DDL que ejecuta el motor. Las páginas de `docs/CLI/` documentan lo que acepta la CLI; este documento describe lo que almacena. Una edición manual constituye un defecto.

La proyección parte de las declaraciones, nunca de una base de datos en uso: leer el esquema de la base de datos de una máquina documentaría esa máquina en lugar del motor.

Versión del esquema `1`, migración `v1`, SHA-256 del DDL `91bed82f29b80e9f18f603aaf8ede3a75ae809dad92641d7f1a094ba29a3b265`.

Las columnas adicionales que se aplican a bases de datos existentes se declaran por separado en `kaizen_components/db_schema_additive.py` y no forman parte del hash del DDL; una base de datos nueva las incorpora mediante sus sentencias CREATE.

Los fragmentos vectoriales son archivos de base de datos separados, con su propio escritor y ciclo de vida; se documentan en `docs/DB_SCHEMA_VECTOR.md`.


<a id="control-store"></a>

## Almacén de control

`db/kaizen.db` en la raíz de datos del proyecto seleccionado: `$KAIZEN` para Kaizen y `$DEVROOT/PROJECTS/Kaizen_<project folder name>` para un proyecto, según la carpeta en la que se ejecuta kaizen.py. Contiene registros, doctrina, planificación, sesiones y todas las escrituras duraderas de la CLI. La base de datos de Kaizen también contiene la tabla `project_pointers`, que identifica cada proyecto.

Tablas: 161.

### `annotation_notes`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `target_type` | TEXT NOT NULL CHECK (length(trim(target_type)) > 0) |
| `target_id` | TEXT NOT NULL CHECK (length(trim(target_id)) > 0) |
| `target_revision_id` | TEXT |
| `line_start` | INTEGER |
| `line_end` | INTEGER |
| `owning_layer` | TEXT NOT NULL CHECK ( owning_layer IN ('scope', 'adapt', 'verify', 'manage', 'improve') ) |
| `body` | TEXT NOT NULL CHECK (length(trim(body)) > 0) |
| `replaces_annotation_notes_id` | TEXT |
| `created_at` | TEXT NOT NULL |
| `content_hash` | TEXT NOT NULL |
| `model_execution_id` | TEXT |
| `machine_id_hash` | TEXT NOT NULL CHECK (length(machine_id_hash) = 64) |
| `creator_kind` | TEXT NOT NULL CHECK (creator_kind IN ('human','model','deterministic_tool','service_import')) |

Disparadores:

- `annotation_notes_append_only` BEFORE UPDATE

### `anti_patterns`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `created_at` | TEXT NOT NULL |
| `scope` | TEXT NOT NULL |
| `status` | TEXT NOT NULL |
| `title` | TEXT NOT NULL |
| `symptom` | TEXT NOT NULL |
| `maintainability_harm` | TEXT NOT NULL |
| `trigger_evidence` | TEXT NOT NULL |
| `preferred_correction` | TEXT NOT NULL |
| `valid_exceptions` | TEXT NOT NULL |
| `verification` | TEXT NOT NULL |
| `summary` | TEXT NOT NULL |
| `content_hash` | TEXT NOT NULL |

### `approval_requests`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `created_at` | TEXT NOT NULL |
| `updated_at` | TEXT NOT NULL |
| `session_id` | TEXT NOT NULL |
| `correlation_id` | TEXT |
| `request_type` | TEXT NOT NULL |
| `state` | TEXT NOT NULL |
| `decided_by` | TEXT |
| `rule_id` | TEXT |
| `summary` | TEXT NOT NULL |
| `content_hash` | TEXT NOT NULL |
| `active_agent_run_id` | TEXT |
| `active_body` | TEXT |
| `active_revision` | INTEGER CHECK (active_revision IS NULL OR active_revision > 0) |
| `active_negotiated` | INTEGER CHECK (active_negotiated IS NULL OR active_negotiated IN (0, 1)) |

### `artifacts`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `created_at` | TEXT NOT NULL |
| `task_id` | TEXT |
| `kind` | TEXT NOT NULL |
| `path` | TEXT NOT NULL |
| `sha256` | TEXT |
| `bytes` | INTEGER |
| `summary` | TEXT NOT NULL |
| `body` | TEXT NOT NULL |
| `content_hash` | TEXT NOT NULL |

### `authority_rules`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `created_at` | TEXT NOT NULL |
| `updated_at` | TEXT NOT NULL |
| `rule_type` | TEXT NOT NULL |
| `verb` | TEXT NOT NULL |
| `match_kind` | TEXT NOT NULL |
| `pattern` | TEXT NOT NULL |
| `engine` | TEXT |
| `enabled` | INTEGER NOT NULL DEFAULT 1 |
| `summary` | TEXT NOT NULL |
| `content_hash` | TEXT NOT NULL |

### `backend_endpoints`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `created_at` | TEXT NOT NULL |
| `node_id` | TEXT |
| `base_url` | TEXT NOT NULL |
| `lanes` | TEXT NOT NULL |
| `model` | TEXT NOT NULL |
| `priority` | INTEGER NOT NULL DEFAULT 100 |
| `health` | TEXT |
| `last_probe` | TEXT |
| `enabled` | INTEGER NOT NULL DEFAULT 1 |
| `content_hash` | TEXT |
| `advertised_models` | TEXT |
| `model_advertised` | INTEGER CHECK (model_advertised IS NULL OR model_advertised IN (0, 1)) |

### `blocker`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `task_revision_id` | TEXT NOT NULL |
| `created_at` | TEXT NOT NULL |
| `updated_at` | TEXT NOT NULL |
| `category` | TEXT NOT NULL CHECK (category IN ('decision','approval','guidance','dependency','terminal_failure')) |
| `state` | TEXT NOT NULL CHECK (state IN ('open','resolved','superseded')) |
| `title` | TEXT NOT NULL |
| `summary` | TEXT NOT NULL |
| `body` | TEXT NOT NULL |
| `current_event_id` | TEXT NOT NULL |
| `content_hash` | TEXT NOT NULL |
| `model_execution_id` | TEXT |
| `machine_id_hash` | TEXT NOT NULL CHECK (length(machine_id_hash) = 64) |
| `creator_kind` | TEXT NOT NULL CHECK (creator_kind IN ('human','model','deterministic_tool','service_import')) |

### `blocker_evaluation`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `created_at` | TEXT NOT NULL |
| `blocker_id` | TEXT NOT NULL |
| `blocker_event_id` | TEXT NOT NULL |
| `task_revision_id` | TEXT NOT NULL |
| `question` | TEXT NOT NULL |
| `method` | TEXT NOT NULL |
| `observations` | TEXT NOT NULL |
| `findings` | TEXT NOT NULL |
| `limitations` | TEXT NOT NULL |
| `subjects_json` | TEXT NOT NULL |
| `evidence_json` | TEXT NOT NULL |
| `previous_evaluation_id` | TEXT |
| `model_execution_id` | TEXT |
| `machine_id_hash` | TEXT NOT NULL CHECK (length(machine_id_hash) = 64) |
| `creator_kind` | TEXT NOT NULL CHECK (creator_kind IN ('human','model','deterministic_tool','service_import')) |
| `content_hash` | TEXT NOT NULL CHECK (length(content_hash) = 64) |

Disparadores:

- `trg_blocker_evaluation_no_delete` BEFORE DELETE
- `trg_blocker_evaluation_no_update` BEFORE UPDATE

### `blocker_event`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `blocker_id` | TEXT NOT NULL |
| `event_number` | INTEGER NOT NULL CHECK (event_number > 0) |
| `created_at` | TEXT NOT NULL |
| `event_kind` | TEXT NOT NULL CHECK (event_kind IN ('opened','resolved','reopened','superseded')) |
| `summary` | TEXT NOT NULL |
| `content_hash` | TEXT NOT NULL |
| `previous_hash` | TEXT |
| `model_execution_id` | TEXT |
| `machine_id_hash` | TEXT NOT NULL CHECK (length(machine_id_hash) = 64) |
| `creator_kind` | TEXT NOT NULL CHECK (creator_kind IN ('human','model','deterministic_tool','service_import')) |

Restricciones de la tabla:

- `UNIQUE (blocker_id, event_number)`

Disparadores:

- `trg_blocker_event_no_delete` BEFORE DELETE
- `trg_blocker_event_no_update` BEFORE UPDATE

### `blocker_resolution_evaluation`

| Columna | Tipo y restricciones |
| --- | --- |
| `resolution_event_id` | TEXT PRIMARY KEY |
| `resolution_event_hash` | TEXT NOT NULL CHECK (length(resolution_event_hash) = 64) |
| `evaluation_id` | TEXT NOT NULL |
| `evaluation_hash` | TEXT NOT NULL CHECK (length(evaluation_hash) = 64) |
| `content_hash` | TEXT NOT NULL CHECK (length(content_hash) = 64) |

Disparadores:

- `trg_blocker_resolution_evaluation_no_delete` BEFORE DELETE
- `trg_blocker_resolution_evaluation_no_update` BEFORE UPDATE

### `bootstrap_section`

| Columna | Tipo y restricciones |
| --- | --- |
| `sync_id` | TEXT NOT NULL CHECK (length(sync_id) > 0) |
| `ordinal` | INTEGER NOT NULL CHECK (ordinal >= 0) |
| `heading` | TEXT NOT NULL |
| `targets_json` | TEXT NOT NULL CHECK (json_valid(targets_json) AND json_type(targets_json) = 'array') |
| `body` | TEXT NOT NULL |
| `body_sha256` | TEXT NOT NULL CHECK (length(body_sha256) = 64 AND body_sha256 NOT GLOB '*[^0-9a-f]*') |

Restricciones de la tabla:

- `PRIMARY KEY (sync_id, ordinal)`

Disparadores:

- `bootstrap_section_no_delete` BEFORE DELETE
- `bootstrap_section_no_update` BEFORE UPDATE

### `bootstrap_sync`

| Columna | Tipo y restricciones |
| --- | --- |
| `sync_id` | TEXT PRIMARY KEY CHECK (length(sync_id) > 0) |
| `namespace_id` | TEXT NOT NULL CHECK (length(namespace_id) > 0) |
| `path` | TEXT NOT NULL CHECK (length(path) > 0) |
| `file_sha256` | TEXT NOT NULL CHECK (length(file_sha256) = 64 AND file_sha256 NOT GLOB '*[^0-9a-f]*') |
| `content` | TEXT NOT NULL |
| `created_at` | TEXT NOT NULL CHECK (length(created_at) > 0) |
| `authorization_kind` | TEXT NOT NULL CHECK (authorization_kind IN ('scope', 'direct')) |
| `authorization_ref` | TEXT NOT NULL CHECK (length(authorization_ref) > 0) |
| `request_sha256` | TEXT NOT NULL CHECK (length(request_sha256) = 64 AND request_sha256 NOT GLOB '*[^0-9a-f]*') |

Disparadores:

- `bootstrap_sync_no_delete` BEFORE DELETE
- `bootstrap_sync_no_update` BEFORE UPDATE

### `capability_snapshots`

| Columna | Tipo y restricciones |
| --- | --- |
| `workspace_root` | TEXT NOT NULL |
| `engine_id` | TEXT NOT NULL |
| `snapshot_json` | TEXT NOT NULL |
| `endpoint_config_hash` | TEXT |
| `probed_at` | TEXT NOT NULL |
| `content_hash` | TEXT NOT NULL |

Restricciones de la tabla:

- `PRIMARY KEY (workspace_root, engine_id)`

### `claude_agent_sessions`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `native_session_id` | TEXT NOT NULL UNIQUE |
| `transcript_path` | TEXT NOT NULL CHECK (length(trim(transcript_path)) > 0) |
| `provider` | TEXT NOT NULL CHECK (provider = 'claude') |
| `parser_version` | TEXT NOT NULL |
| `controller_classification` | TEXT NOT NULL CHECK ( controller_classification IN ('externally_controlled', 'kaizen_controlled') ) |
| `source_machine_id_hash` | TEXT NOT NULL CHECK ( length(source_machine_id_hash) = 64 AND source_machine_id_hash = lower(source_machine_id_hash) ) |
| `observed_byte_length` | INTEGER NOT NULL CHECK (observed_byte_length >= 0) |
| `verified_prefix_bytes` | INTEGER NOT NULL CHECK (verified_prefix_bytes >= 0) |
| `verified_prefix_sha256` | TEXT NOT NULL CHECK (length(verified_prefix_sha256) = 64) |
| `custom_title` | TEXT |
| `ai_title` | TEXT |
| `mode` | TEXT |
| `permission_mode` | TEXT |
| `last_prompt` | TEXT |
| `last_prompt_leaf_uuid` | TEXT |
| `bridge_session_id` | TEXT |
| `bridge_last_sequence_num` | INTEGER |
| `owner_account_uuid` | TEXT |
| `owner_organization_uuid` | TEXT |
| `entrypoint` | TEXT |
| `user_type` | TEXT |
| `client_version` | TEXT |
| `slug` | TEXT |
| `first_seen_at` | TEXT NOT NULL |
| `last_seen_at` | TEXT NOT NULL |
| `record_count` | INTEGER NOT NULL CHECK (record_count >= 0) |
| `state` | TEXT NOT NULL CHECK (state IN ('active', 'sealed')) |
| `created_at` | TEXT NOT NULL |
| `content_hash` | TEXT NOT NULL |
| `model_execution_id` | TEXT |
| `machine_id_hash` | TEXT NOT NULL CHECK (length(machine_id_hash) = 64 AND machine_id_hash = lower(machine_id_hash)) |
| `creator_kind` | TEXT NOT NULL CHECK (creator_kind IN ('model','human','deterministic_tool')) |
| `parent_session_id` | TEXT |
| `agent_id` | TEXT |

### `claude_session_attachment`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `record_id` | TEXT NOT NULL |
| `hook_event` | TEXT |
| `hook_name` | TEXT |
| `command` | TEXT |
| `exit_code` | INTEGER |
| `duration_ms` | INTEGER |
| `stdout_sha256` | TEXT CHECK (stdout_sha256 IS NULL OR length(stdout_sha256) = 64) |
| `stderr_sha256` | TEXT CHECK (stderr_sha256 IS NULL OR length(stderr_sha256) = 64) |
| `content_hash` | TEXT NOT NULL |
| `model_execution_id` | TEXT |
| `machine_id_hash` | TEXT NOT NULL CHECK (length(machine_id_hash) = 64 AND machine_id_hash = lower(machine_id_hash)) |
| `creator_kind` | TEXT NOT NULL CHECK (creator_kind IN ('model','human','deterministic_tool')) |

### `claude_session_compaction`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `record_id` | TEXT NOT NULL |
| `trigger` | TEXT |
| `pre_tokens` | INTEGER |
| `post_tokens` | INTEGER |
| `cumulative_dropped_tokens` | INTEGER |
| `preserved_messages` | INTEGER |
| `duration_ms` | INTEGER |
| `content_hash` | TEXT NOT NULL |
| `model_execution_id` | TEXT |
| `machine_id_hash` | TEXT NOT NULL CHECK (length(machine_id_hash) = 64 AND machine_id_hash = lower(machine_id_hash)) |
| `creator_kind` | TEXT NOT NULL CHECK (creator_kind IN ('model','human','deterministic_tool')) |

### `claude_session_file_history`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `claude_session_id` | TEXT NOT NULL |
| `entry_kind` | TEXT NOT NULL CHECK (entry_kind IN ('snapshot', 'delta')) |
| `message_id` | TEXT NOT NULL |
| `snapshot_message_id` | TEXT |
| `tracking_path` | TEXT |
| `backup_file_name` | TEXT |
| `backup_time` | TEXT |
| `real_parent_dir` | TEXT |
| `is_snapshot_update` | INTEGER CHECK ( is_snapshot_update IS NULL OR is_snapshot_update IN (0, 1)) |
| `occurred_at` | TEXT |
| `content_hash` | TEXT NOT NULL |
| `model_execution_id` | TEXT |
| `machine_id_hash` | TEXT NOT NULL CHECK (length(machine_id_hash) = 64 AND machine_id_hash = lower(machine_id_hash)) |
| `creator_kind` | TEXT NOT NULL CHECK (creator_kind IN ('model','human','deterministic_tool')) |

### `claude_session_queue_event`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `claude_session_id` | TEXT NOT NULL |
| `operation` | TEXT NOT NULL |
| `content_sha256` | TEXT CHECK (content_sha256 IS NULL OR length(content_sha256) = 64) |
| `occurred_at` | TEXT NOT NULL |
| `content_hash` | TEXT NOT NULL |
| `model_execution_id` | TEXT |
| `machine_id_hash` | TEXT NOT NULL CHECK (length(machine_id_hash) = 64 AND machine_id_hash = lower(machine_id_hash)) |
| `creator_kind` | TEXT NOT NULL CHECK (creator_kind IN ('model','human','deterministic_tool')) |
| `source_line` | INTEGER CHECK (source_line IS NULL OR source_line >= 1) |
| `byte_start` | INTEGER CHECK (byte_start IS NULL OR byte_start >= 0) |
| `byte_length` | INTEGER CHECK (byte_length IS NULL OR byte_length > 0) |

### `claude_session_record`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `claude_session_id` | TEXT NOT NULL |
| `import_attempt_id` | TEXT NOT NULL |
| `native_type` | TEXT NOT NULL |
| `native_subtype` | TEXT |
| `kaizen_family` | TEXT NOT NULL |
| `uuid` | TEXT |
| `parent_uuid` | TEXT |
| `logical_parent_uuid` | TEXT |
| `is_sidechain` | INTEGER CHECK (is_sidechain IS NULL OR is_sidechain IN (0, 1)) |
| `is_compact_summary` | INTEGER CHECK ( is_compact_summary IS NULL OR is_compact_summary IN (0, 1)) |
| `is_meta` | INTEGER CHECK (is_meta IS NULL OR is_meta IN (0, 1)) |
| `request_id` | TEXT |
| `prompt_id` | TEXT |
| `agent_id` | TEXT |
| `source_tool_assistant_uuid` | TEXT |
| `prompt_source` | TEXT |
| `origin_kind` | TEXT |
| `model` | TEXT |
| `effort` | TEXT |
| `stop_reason` | TEXT |
| `cwd` | TEXT |
| `git_branch` | TEXT |
| `permission_mode` | TEXT |
| `occurred_at` | TEXT NOT NULL |
| `byte_start` | INTEGER NOT NULL CHECK (byte_start >= 0) |
| `byte_length` | INTEGER NOT NULL CHECK (byte_length > 0) |
| `line` | INTEGER NOT NULL CHECK (line >= 1) |
| `content_hash` | TEXT NOT NULL |
| `model_execution_id` | TEXT |
| `machine_id_hash` | TEXT NOT NULL CHECK (length(machine_id_hash) = 64 AND machine_id_hash = lower(machine_id_hash)) |
| `creator_kind` | TEXT NOT NULL CHECK (creator_kind IN ('model','human','deterministic_tool')) |

Restricciones de la tabla:

- `UNIQUE (claude_session_id, line)`

### `claude_session_record_part`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `record_id` | TEXT NOT NULL |
| `part_index` | INTEGER NOT NULL CHECK (part_index >= 0) |
| `part_type` | TEXT NOT NULL |
| `tool_name` | TEXT |
| `tool_use_id` | TEXT |
| `value` | TEXT CHECK (value IS NULL OR length(value) <= 16384) |
| `value_sha256` | TEXT NOT NULL CHECK (length(value_sha256) = 64) |
| `value_bytes` | INTEGER NOT NULL CHECK (value_bytes >= 0) |
| `truncated` | INTEGER NOT NULL DEFAULT 0 CHECK (truncated IN (0, 1)) |
| `content_hash` | TEXT NOT NULL |
| `model_execution_id` | TEXT |
| `machine_id_hash` | TEXT NOT NULL CHECK (length(machine_id_hash) = 64 AND machine_id_hash = lower(machine_id_hash)) |
| `creator_kind` | TEXT NOT NULL CHECK (creator_kind IN ('model','human','deterministic_tool')) |

Restricciones de la tabla:

- `UNIQUE (record_id, part_index)`

### `claude_session_subagent`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `claude_session_id` | TEXT NOT NULL |
| `agent_id` | TEXT NOT NULL |
| `run_key` | TEXT NOT NULL |
| `started_line` | INTEGER |
| `result_line` | INTEGER |
| `returned` | INTEGER NOT NULL DEFAULT 0 CHECK (returned IN (0, 1)) |
| `output_shape` | TEXT |
| `content_hash` | TEXT NOT NULL |
| `model_execution_id` | TEXT |
| `machine_id_hash` | TEXT NOT NULL CHECK (length(machine_id_hash) = 64 AND machine_id_hash = lower(machine_id_hash)) |
| `creator_kind` | TEXT NOT NULL CHECK (creator_kind IN ('model','human','deterministic_tool')) |

Restricciones de la tabla:

- `UNIQUE (claude_session_id, run_key)`

### `claude_session_subagent_output`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `subagent_id` | TEXT NOT NULL |
| `output_kind` | TEXT NOT NULL |
| `output_index` | INTEGER NOT NULL CHECK (output_index >= 0) |
| `claim` | TEXT |
| `severity` | TEXT |
| `verdict` | TEXT |
| `file` | TEXT |
| `line` | INTEGER |
| `subplan` | TEXT |
| `question` | TEXT |
| `answer` | TEXT |
| `supersedes` | TEXT |
| `original` | TEXT |
| `replacement` | TEXT |
| `rationale` | TEXT |
| `risk` | TEXT |
| `summary` | TEXT |
| `evidence` | TEXT |
| `body` | TEXT |
| `content_hash` | TEXT NOT NULL |
| `model_execution_id` | TEXT |
| `machine_id_hash` | TEXT NOT NULL CHECK (length(machine_id_hash) = 64 AND machine_id_hash = lower(machine_id_hash)) |
| `creator_kind` | TEXT NOT NULL CHECK (creator_kind IN ('model','human','deterministic_tool')) |
| `value_sha256` | TEXT CHECK (value_sha256 IS NULL OR length(value_sha256) = 64) |
| `value_bytes` | INTEGER CHECK (value_bytes IS NULL OR value_bytes >= 0) |
| `truncated` | INTEGER NOT NULL DEFAULT 0 CHECK (truncated IN (0, 1)) |

Restricciones de la tabla:

- `UNIQUE (subagent_id, output_kind, output_index)`

### `claude_session_token_iteration`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `token_usage_id` | TEXT NOT NULL |
| `iteration_index` | INTEGER NOT NULL CHECK (iteration_index >= 0) |
| `iteration_type` | TEXT |
| `input_tokens` | INTEGER |
| `output_tokens` | INTEGER |
| `cache_read_input_tokens` | INTEGER |
| `cache_creation_input_tokens` | INTEGER |
| `cache_creation_ephemeral_5m` | INTEGER |
| `cache_creation_ephemeral_1h` | INTEGER |
| `content_hash` | TEXT NOT NULL |
| `model_execution_id` | TEXT |
| `machine_id_hash` | TEXT NOT NULL CHECK (length(machine_id_hash) = 64 AND machine_id_hash = lower(machine_id_hash)) |
| `creator_kind` | TEXT NOT NULL CHECK (creator_kind IN ('model','human','deterministic_tool')) |

Restricciones de la tabla:

- `UNIQUE (token_usage_id, iteration_index)`

### `claude_session_token_usage`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `record_id` | TEXT NOT NULL |
| `input_tokens` | INTEGER NOT NULL |
| `cache_creation_input_tokens` | INTEGER NOT NULL |
| `cache_read_input_tokens` | INTEGER NOT NULL |
| `output_tokens` | INTEGER NOT NULL |
| `thinking_tokens` | INTEGER |
| `cache_creation_ephemeral_5m` | INTEGER |
| `cache_creation_ephemeral_1h` | INTEGER |
| `service_tier` | TEXT |
| `inference_geo` | TEXT |
| `web_search_requests` | INTEGER |
| `web_fetch_requests` | INTEGER |
| `speed` | TEXT |
| `iteration_count` | INTEGER |
| `content_hash` | TEXT NOT NULL |
| `model_execution_id` | TEXT |
| `machine_id_hash` | TEXT NOT NULL CHECK (length(machine_id_hash) = 64 AND machine_id_hash = lower(machine_id_hash)) |
| `creator_kind` | TEXT NOT NULL CHECK (creator_kind IN ('model','human','deterministic_tool')) |

Restricciones de la tabla:

- `UNIQUE (record_id)`

### `code_vector_reranker_profiles`

| Columna | Tipo y restricciones |
| --- | --- |
| `reranker_profile_key` | INTEGER PRIMARY KEY CHECK (reranker_profile_key > 0) |
| `profile_id` | TEXT NOT NULL CHECK (length(trim(profile_id)) > 0) |
| `generator_id` | TEXT NOT NULL CHECK (length(trim(generator_id)) > 0) |
| `generator_revision` | TEXT NOT NULL CHECK (length(trim(generator_revision)) > 0) |
| `context_policy` | TEXT NOT NULL CHECK (length(trim(context_policy)) > 0) |
| `generator_config_json` | TEXT NOT NULL CHECK (length(generator_config_json) > 1) |
| `profile_sha256` | TEXT NOT NULL CHECK ( length(profile_sha256) = 64 AND profile_sha256 = lower(profile_sha256) ) |
| `default_candidate_count` | INTEGER NOT NULL DEFAULT 128 |
| `maximum_candidate_count` | INTEGER NOT NULL DEFAULT 256 |
| `default_result_count` | INTEGER NOT NULL DEFAULT 20 |
| `preceding_line_count` | INTEGER NOT NULL DEFAULT 8 CHECK (preceding_line_count >= 0) |
| `following_line_count` | INTEGER NOT NULL DEFAULT 8 CHECK (following_line_count >= 0) |
| `query_token_limit` | INTEGER NOT NULL DEFAULT 32768 CHECK (query_token_limit >= 1) |
| `pair_token_limit` | INTEGER NOT NULL DEFAULT 32768 CHECK (pair_token_limit >= 1) |
| `state` | TEXT NOT NULL CHECK (state IN ('building','ready','active','retired','failed')) |
| `failure_code` | TEXT |
| `created_at` | TEXT NOT NULL CHECK (length(trim(created_at)) > 0) |
| `updated_at` | TEXT NOT NULL CHECK (length(trim(updated_at)) > 0) |
| `validated_at` | TEXT |
| `activated_at` | TEXT |
| `retired_at` | TEXT |

Restricciones de la tabla:

- `CHECK ( 1 <= default_result_count AND default_result_count <= default_candidate_count AND default_candidate_count <= maximum_candidate_count AND maximum_candidate_count <= 256 )`
- `CHECK (query_token_limit <= pair_token_limit AND pair_token_limit <= 32768)`
- `CHECK ( (state = 'failed' AND failure_code IS NOT NULL) OR (state <> 'failed' AND failure_code IS NULL) )`

### `code_vector_status_projection`

| Columna | Tipo y restricciones |
| --- | --- |
| `corpus_id` | TEXT PRIMARY KEY CHECK (length(trim(corpus_id)) > 0) |
| `build_state` | TEXT |
| `is_building` | INTEGER CHECK (is_building IS NULL OR is_building IN (0,1)) |
| `file_profile_id` | TEXT |
| `chunk_profile_id` | TEXT |
| `fenced_inventory_revision` | INTEGER CHECK ( fenced_inventory_revision IS NULL OR fenced_inventory_revision >= 0 ) |
| `applied_inventory_revision` | INTEGER CHECK ( applied_inventory_revision IS NULL OR applied_inventory_revision >= 0 ) |
| `expected_vector_count` | INTEGER CHECK ( expected_vector_count IS NULL OR expected_vector_count >= 0 ) |
| `committed_vector_count` | INTEGER CHECK ( committed_vector_count IS NULL OR committed_vector_count >= 0 ) |
| `lease_expires_at` | TEXT |
| `last_error_code` | TEXT |
| `build_updated_at` | TEXT |
| `warning_count` | INTEGER NOT NULL DEFAULT 0 CHECK (warning_count >= 0) |
| `blocked_warning_count` | INTEGER NOT NULL DEFAULT 0 CHECK ( blocked_warning_count >= 0 AND blocked_warning_count <= warning_count ) |
| `warning_codes` | TEXT |
| `rebuild_required` | INTEGER NOT NULL DEFAULT 0 CHECK (rebuild_required IN (0,1)) |
| `funnel_pid` | INTEGER |
| `funnel_nonce` | TEXT |
| `funnel_observed_at` | TEXT |
| `observed_at` | TEXT CHECK (observed_at IS NULL OR length(trim(observed_at)) > 0) |
| `source` | TEXT NOT NULL CHECK ( source IN ('build','promotion','maintenance','funnel','reset') ) |
| `updated_at` | TEXT NOT NULL CHECK (length(trim(updated_at)) > 0) |

### `codex_agent_sessions`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `native_session_id` | TEXT NOT NULL UNIQUE |
| `transcript_path` | TEXT NOT NULL CHECK (length(trim(transcript_path)) > 0) |
| `provider` | TEXT NOT NULL CHECK (provider = 'codex') |
| `parser_version` | TEXT NOT NULL |
| `controller_classification` | TEXT NOT NULL CHECK ( controller_classification IN ('externally_controlled', 'kaizen_controlled') ) |
| `source_machine_id_hash` | TEXT NOT NULL CHECK ( length(source_machine_id_hash) = 64 AND source_machine_id_hash = lower(source_machine_id_hash) ) |
| `observed_byte_length` | INTEGER NOT NULL CHECK (observed_byte_length >= 0) |
| `verified_prefix_bytes` | INTEGER NOT NULL CHECK (verified_prefix_bytes >= 0) |
| `verified_prefix_sha256` | TEXT NOT NULL CHECK (length(verified_prefix_sha256) = 64) |
| `thread_name` | TEXT |
| `thread_goal` | TEXT |
| `thread_settings` | TEXT |
| `cwd` | TEXT |
| `originator` | TEXT |
| `cli_version` | TEXT |
| `source` | TEXT |
| `thread_source` | TEXT |
| `model_provider` | TEXT |
| `base_instructions_sha256` | TEXT CHECK ( base_instructions_sha256 IS NULL OR length(base_instructions_sha256) = 64) |
| `multi_agent_version` | TEXT |
| `first_seen_at` | TEXT NOT NULL |
| `last_seen_at` | TEXT NOT NULL |
| `updated_at` | TEXT |
| `record_count` | INTEGER NOT NULL CHECK (record_count >= 0) |
| `state` | TEXT NOT NULL CHECK (state IN ('active', 'sealed')) |
| `created_at` | TEXT NOT NULL |
| `content_hash` | TEXT NOT NULL |
| `model_execution_id` | TEXT |
| `machine_id_hash` | TEXT NOT NULL CHECK (length(machine_id_hash) = 64 AND machine_id_hash = lower(machine_id_hash)) |
| `creator_kind` | TEXT NOT NULL CHECK (creator_kind IN ('model','human','deterministic_tool')) |
| `root_session_id` | TEXT |
| `parent_thread_id` | TEXT |

### `codex_session_compaction`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `record_id` | TEXT NOT NULL |
| `window_number` | INTEGER |
| `window_id` | TEXT |
| `previous_window_id` | TEXT |
| `first_window_id` | TEXT |
| `summary_message` | TEXT |
| `replacement_count` | INTEGER NOT NULL CHECK (replacement_count >= 0) |
| `content_hash` | TEXT NOT NULL |
| `model_execution_id` | TEXT |
| `machine_id_hash` | TEXT NOT NULL CHECK (length(machine_id_hash) = 64 AND machine_id_hash = lower(machine_id_hash)) |
| `creator_kind` | TEXT NOT NULL CHECK (creator_kind IN ('model','human','deterministic_tool')) |

### `codex_session_compaction_message`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `compaction_id` | TEXT NOT NULL |
| `message_index` | INTEGER NOT NULL CHECK (message_index >= 0) |
| `native_message_id` | TEXT |
| `role` | TEXT |
| `author` | TEXT |
| `recipient` | TEXT |
| `turn_id` | TEXT |
| `codex_session_record_id` | TEXT |
| `value` | TEXT CHECK (value IS NULL OR length(value) <= 16384) |
| `value_sha256` | TEXT NOT NULL CHECK (length(value_sha256) = 64) |
| `value_bytes` | INTEGER NOT NULL CHECK (value_bytes >= 0) |
| `truncated` | INTEGER NOT NULL DEFAULT 0 CHECK (truncated IN (0, 1)) |
| `content_hash` | TEXT NOT NULL |
| `model_execution_id` | TEXT |
| `machine_id_hash` | TEXT NOT NULL CHECK (length(machine_id_hash) = 64 AND machine_id_hash = lower(machine_id_hash)) |
| `creator_kind` | TEXT NOT NULL CHECK (creator_kind IN ('model','human','deterministic_tool')) |

Restricciones de la tabla:

- `UNIQUE (compaction_id, message_index)`

### `codex_session_patch`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `record_id` | TEXT NOT NULL |
| `call_id` | TEXT |
| `turn_id` | TEXT |
| `success` | INTEGER CHECK (success IS NULL OR success IN (0, 1)) |
| `status` | TEXT |
| `changed_path_count` | INTEGER |
| `stdout_sha256` | TEXT CHECK (stdout_sha256 IS NULL OR length(stdout_sha256) = 64) |
| `stderr_sha256` | TEXT CHECK (stderr_sha256 IS NULL OR length(stderr_sha256) = 64) |
| `content_hash` | TEXT NOT NULL |
| `model_execution_id` | TEXT |
| `machine_id_hash` | TEXT NOT NULL CHECK (length(machine_id_hash) = 64 AND machine_id_hash = lower(machine_id_hash)) |
| `creator_kind` | TEXT NOT NULL CHECK (creator_kind IN ('model','human','deterministic_tool')) |

### `codex_session_record`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `codex_session_id` | TEXT NOT NULL |
| `import_attempt_id` | TEXT NOT NULL |
| `native_type` | TEXT NOT NULL |
| `native_payload_type` | TEXT |
| `kaizen_family` | TEXT NOT NULL |
| `ordinal` | INTEGER |
| `turn_id` | TEXT |
| `thread_id` | TEXT |
| `call_id` | TEXT |
| `item_id` | TEXT |
| `role` | TEXT |
| `phase` | TEXT |
| `model` | TEXT |
| `occurred_at` | TEXT NOT NULL |
| `byte_start` | INTEGER NOT NULL CHECK (byte_start >= 0) |
| `byte_length` | INTEGER NOT NULL CHECK (byte_length > 0) |
| `line` | INTEGER NOT NULL CHECK (line >= 1) |
| `content_hash` | TEXT NOT NULL |
| `model_execution_id` | TEXT |
| `machine_id_hash` | TEXT NOT NULL CHECK (length(machine_id_hash) = 64 AND machine_id_hash = lower(machine_id_hash)) |
| `creator_kind` | TEXT NOT NULL CHECK (creator_kind IN ('model','human','deterministic_tool')) |
| `message_sha256` | TEXT CHECK (message_sha256 IS NULL OR length(message_sha256) = 64) |
| `author` | TEXT |
| `recipient` | TEXT |

Restricciones de la tabla:

- `UNIQUE (codex_session_id, line)`

### `codex_session_record_part`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `record_id` | TEXT NOT NULL |
| `part_index` | INTEGER NOT NULL CHECK (part_index >= 0) |
| `part_type` | TEXT NOT NULL |
| `tool_name` | TEXT |
| `value` | TEXT CHECK (value IS NULL OR length(value) <= 16384) |
| `value_sha256` | TEXT NOT NULL CHECK (length(value_sha256) = 64) |
| `value_bytes` | INTEGER NOT NULL CHECK (value_bytes >= 0) |
| `truncated` | INTEGER NOT NULL DEFAULT 0 CHECK (truncated IN (0, 1)) |
| `content_hash` | TEXT NOT NULL |
| `model_execution_id` | TEXT |
| `machine_id_hash` | TEXT NOT NULL CHECK (length(machine_id_hash) = 64 AND machine_id_hash = lower(machine_id_hash)) |
| `creator_kind` | TEXT NOT NULL CHECK (creator_kind IN ('model','human','deterministic_tool')) |

Restricciones de la tabla:

- `UNIQUE (record_id, part_index)`

### `codex_session_subagent`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `codex_session_id` | TEXT NOT NULL |
| `event_id` | TEXT |
| `agent_thread_id` | TEXT |
| `agent_path` | TEXT |
| `kind` | TEXT NOT NULL |
| `occurred_at_ms` | INTEGER |
| `content_hash` | TEXT NOT NULL |
| `model_execution_id` | TEXT |
| `machine_id_hash` | TEXT NOT NULL CHECK (length(machine_id_hash) = 64 AND machine_id_hash = lower(machine_id_hash)) |
| `creator_kind` | TEXT NOT NULL CHECK (creator_kind IN ('model','human','deterministic_tool')) |
| `record_id` | TEXT |
| `source_line` | INTEGER CHECK (source_line IS NULL OR source_line >= 1) |
| `trigger_turn` | TEXT |

### `codex_session_token_usage`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `record_id` | TEXT NOT NULL |
| `input_tokens` | INTEGER |
| `cached_input_tokens` | INTEGER |
| `output_tokens` | INTEGER |
| `reasoning_output_tokens` | INTEGER |
| `total_tokens` | INTEGER |
| `rate_limit_primary_used_percent` | REAL |
| `rate_limit_secondary_used_percent` | REAL |
| `content_hash` | TEXT NOT NULL |
| `model_execution_id` | TEXT |
| `machine_id_hash` | TEXT NOT NULL CHECK (length(machine_id_hash) = 64 AND machine_id_hash = lower(machine_id_hash)) |
| `creator_kind` | TEXT NOT NULL CHECK (creator_kind IN ('model','human','deterministic_tool')) |
| `cache_write_input_tokens` | INTEGER |
| `last_input_tokens` | INTEGER |
| `last_cached_input_tokens` | INTEGER |
| `last_cache_write_input_tokens` | INTEGER |
| `last_output_tokens` | INTEGER |
| `last_reasoning_output_tokens` | INTEGER |
| `last_total_tokens` | INTEGER |
| `model_context_window` | INTEGER |

Restricciones de la tabla:

- `UNIQUE (record_id)`

### `codex_session_turn`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `codex_session_id` | TEXT NOT NULL |
| `turn_id` | TEXT NOT NULL |
| `model` | TEXT |
| `model_context_window` | INTEGER |
| `collaboration_mode_kind` | TEXT |
| `started_at` | TEXT |
| `completed_at` | TEXT |
| `duration_ms` | INTEGER |
| `time_to_first_token_ms` | INTEGER |
| `turn_state` | TEXT NOT NULL CHECK (turn_state IN ('started', 'completed', 'aborted')) |
| `abort_reason` | TEXT |
| `error` | TEXT |
| `content_hash` | TEXT NOT NULL |
| `model_execution_id` | TEXT |
| `machine_id_hash` | TEXT NOT NULL CHECK (length(machine_id_hash) = 64 AND machine_id_hash = lower(machine_id_hash)) |
| `creator_kind` | TEXT NOT NULL CHECK (creator_kind IN ('model','human','deterministic_tool')) |

Restricciones de la tabla:

- `UNIQUE (codex_session_id, turn_id)`

### `codex_session_web_search`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `record_id` | TEXT NOT NULL |
| `call_id` | TEXT |
| `query` | TEXT |
| `action_type` | TEXT |
| `action_url` | TEXT |
| `action_queries` | TEXT |
| `action_pattern` | TEXT |
| `result_count` | INTEGER NOT NULL CHECK (result_count >= 0) |
| `content_hash` | TEXT NOT NULL |
| `model_execution_id` | TEXT |
| `machine_id_hash` | TEXT NOT NULL CHECK (length(machine_id_hash) = 64 AND machine_id_hash = lower(machine_id_hash)) |
| `creator_kind` | TEXT NOT NULL CHECK (creator_kind IN ('model','human','deterministic_tool')) |

### `codex_session_web_search_result`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `web_search_id` | TEXT NOT NULL |
| `result_index` | INTEGER NOT NULL CHECK (result_index >= 0) |
| `result_type` | TEXT |
| `ref_id` | TEXT |
| `title` | TEXT |
| `snippet` | TEXT |
| `domain` | TEXT |
| `url` | TEXT |
| `thumbnail_url` | TEXT |
| `content_hash` | TEXT NOT NULL |
| `model_execution_id` | TEXT |
| `machine_id_hash` | TEXT NOT NULL CHECK (length(machine_id_hash) = 64 AND machine_id_hash = lower(machine_id_hash)) |
| `creator_kind` | TEXT NOT NULL CHECK (creator_kind IN ('model','human','deterministic_tool')) |

Restricciones de la tabla:

- `UNIQUE (web_search_id, result_index)`

### `codex_session_world_state`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `record_id` | TEXT NOT NULL |
| `trigger_turn` | TEXT |
| `cwd` | TEXT |
| `workspace_roots` | TEXT |
| `approval_policy` | TEXT |
| `approvals_reviewer` | TEXT |
| `sandbox_policy` | TEXT |
| `permission_profile` | TEXT |
| `model` | TEXT |
| `current_date` | TEXT |
| `timezone` | TEXT |
| `is_full` | INTEGER CHECK (is_full IS NULL OR is_full IN (0, 1)) |
| `content_hash` | TEXT NOT NULL |
| `model_execution_id` | TEXT |
| `machine_id_hash` | TEXT NOT NULL CHECK (length(machine_id_hash) = 64 AND machine_id_hash = lower(machine_id_hash)) |
| `creator_kind` | TEXT NOT NULL CHECK (creator_kind IN ('model','human','deterministic_tool')) |

### `config_settings`

| Columna | Tipo y restricciones |
| --- | --- |
| `sync_id` | TEXT NOT NULL REFERENCES config_sync(id) ON DELETE CASCADE |
| `semantic_key` | TEXT NOT NULL |
| `value_type` | TEXT NOT NULL CHECK (value_type IN ('integer','real','text','boolean')) |
| `integer_value` | INTEGER |
| `real_value` | REAL |
| `text_value` | TEXT |
| `boolean_value` | INTEGER CHECK (boolean_value IS NULL OR boolean_value IN (0, 1)) |
| `source_document` | TEXT NOT NULL CHECK (source_document = 'configuration.toml') |
| `source_sha256` | TEXT NOT NULL CHECK (length(source_sha256) = 64) |
| `synced_at` | TEXT NOT NULL |
| `content_hash` | TEXT NOT NULL |

Restricciones de la tabla:

- `CHECK ( (value_type = 'integer' AND integer_value IS NOT NULL AND real_value IS NULL AND text_value IS NULL AND boolean_value IS NULL) OR (value_type = 'real' AND integer_value IS NULL AND real_value IS NOT NULL AND text_value IS NULL AND boolean_value IS NULL) OR (value_type = 'text' AND integer_value IS NULL AND real_value IS NULL AND text_value IS NOT NULL AND boolean_value IS NULL) OR (value_type = 'boolean' AND integer_value IS NULL AND real_value IS NULL AND text_value IS NULL AND boolean_value IS NOT NULL) )`
- `PRIMARY KEY (sync_id, semantic_key)`

### `config_sync`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `created_at` | TEXT NOT NULL |
| `source_document` | TEXT NOT NULL CHECK (source_document = 'configuration.toml') |
| `source_sha256` | TEXT NOT NULL CHECK (length(source_sha256) = 64) |
| `setting_count` | INTEGER NOT NULL CHECK (setting_count >= 0) |
| `source_command` | TEXT |

### `content_operation_reconciliation`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `receipt_id` | TEXT NOT NULL |
| `reconciliation_number` | INTEGER NOT NULL CHECK (reconciliation_number > 0) |
| `observed` | TEXT NOT NULL CHECK (observed IN ('destination_absent','destination_mismatched','destination_matching','already_terminal')) |
| `outcome` | TEXT NOT NULL CHECK (outcome IN ('finalized','marked_failed','none')) |
| `observed_sha256` | TEXT CHECK (observed_sha256 IS NULL OR length(observed_sha256) = 64) |
| `created_at` | TEXT NOT NULL |
| `content_hash` | TEXT NOT NULL |
| `model_execution_id` | TEXT |
| `machine_id_hash` | TEXT NOT NULL CHECK (length(machine_id_hash) = 64) |
| `creator_kind` | TEXT NOT NULL CHECK (creator_kind IN ('human','model','deterministic_tool','service_import')) |

Restricciones de la tabla:

- `UNIQUE (receipt_id, reconciliation_number)`

Disparadores:

- `trg_content_operation_reconciliation_no_delete` BEFORE DELETE
- `trg_content_operation_reconciliation_no_update` BEFORE UPDATE

### `content_store`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `role` | TEXT NOT NULL CHECK (role IN ('ingest','digest','skill_digest','vector')) |
| `scope_kind` | TEXT NOT NULL CHECK (scope_kind IN ('project','corpus','skill_root')) |
| `scope_name` | TEXT NOT NULL CHECK (length(trim(scope_name)) > 0) |
| `location` | TEXT NOT NULL CHECK (length(trim(location)) > 0) |
| `schema_contract` | TEXT NOT NULL CHECK (length(trim(schema_contract)) > 0) |
| `publication_posture` | TEXT NOT NULL CHECK (publication_posture IN ('published','unpublished')) |
| `current_generation` | INTEGER NOT NULL DEFAULT 0 CHECK (current_generation >= 0) |
| `current_digest` | TEXT CHECK (current_digest IS NULL OR length(current_digest) = 64) |
| `lineage_store_id` | TEXT |
| `state` | TEXT NOT NULL CHECK (state IN ('active','retired')) |
| `retire_reason` | TEXT CHECK (retire_reason IS NULL OR length(trim(retire_reason)) > 0) |
| `created_at` | TEXT NOT NULL |
| `updated_at` | TEXT NOT NULL |
| `content_hash` | TEXT NOT NULL |
| `model_execution_id` | TEXT |
| `machine_id_hash` | TEXT NOT NULL CHECK (length(machine_id_hash) = 64) |
| `creator_kind` | TEXT NOT NULL CHECK (creator_kind IN ('human','model','deterministic_tool','service_import')) |

Restricciones de la tabla:

- `CHECK ((state = 'retired') = (retire_reason IS NOT NULL))`

Disparadores:

- `trg_content_store_identity_immutable` BEFORE UPDATE OF id, role, scope_kind, scope_name, location, schema_contract, lineage_store_id, created_at
- `trg_content_store_no_delete` BEFORE DELETE
- `trg_content_store_retire_terminal` BEFORE UPDATE

### `content_store_object`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `content_store_id` | TEXT NOT NULL |
| `object_key` | TEXT NOT NULL CHECK (length(trim(object_key)) > 0) |
| `generation` | INTEGER NOT NULL CHECK (generation > 0) |
| `object_sha256` | TEXT NOT NULL CHECK (length(object_sha256) = 64) |
| `store_digest_sha256` | TEXT NOT NULL CHECK (length(store_digest_sha256) = 64) |
| `receipt_id` | TEXT NOT NULL |
| `created_at` | TEXT NOT NULL |
| `content_hash` | TEXT NOT NULL |
| `model_execution_id` | TEXT |
| `machine_id_hash` | TEXT NOT NULL CHECK (length(machine_id_hash) = 64) |
| `creator_kind` | TEXT NOT NULL CHECK (creator_kind IN ('human','model','deterministic_tool','service_import')) |

Restricciones de la tabla:

- `UNIQUE (content_store_id, object_key, generation)`

Disparadores:

- `trg_content_store_object_no_delete` BEFORE DELETE
- `trg_content_store_object_no_update` BEFORE UPDATE

### `db_settings`

| Columna | Tipo y restricciones |
| --- | --- |
| `key` | TEXT PRIMARY KEY |
| `value` | TEXT |
| `updated_at` | TEXT NOT NULL |

### `diagnostic_packets`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `created_at` | TEXT NOT NULL |
| `task_id` | TEXT |
| `packet_type` | TEXT NOT NULL |
| `status` | TEXT NOT NULL |
| `title` | TEXT NOT NULL |
| `summary` | TEXT NOT NULL |
| `body` | TEXT NOT NULL |
| `payload_json` | TEXT NOT NULL |
| `content_hash` | TEXT NOT NULL |

### `doctrine_document`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY CHECK (length(id) > 0) |
| `namespace_id` | TEXT NOT NULL CHECK (length(namespace_id) > 0) |
| `audience` | TEXT NOT NULL CHECK (audience IN ('project','machine')) |
| `kind` | TEXT NOT NULL CHECK (kind IN ('rules','definitions','design-reference')) |
| `published_revision_id` | TEXT |
| `created_at` | TEXT NOT NULL |

Restricciones de la tabla:

- `CHECK (audience != 'machine' OR kind = 'rules')`

Disparadores:

- `doctrine_document_identity_delete` BEFORE DELETE
- `doctrine_document_identity_update` BEFORE UPDATE OF id, namespace_id, audience, kind, created_at
- `doctrine_document_published_revision_id_insert` BEFORE INSERT
- `doctrine_document_published_revision_id_update` BEFORE UPDATE

### `doctrine_document_revision`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY CHECK (length(id) > 0) |
| `document_id` | TEXT NOT NULL |
| `revision_number` | INTEGER NOT NULL CHECK (revision_number >= 1) |
| `path` | TEXT NOT NULL CHECK (length(path) > 0) |
| `metadata_json` | TEXT NOT NULL CHECK (json_valid(metadata_json) AND json_type(metadata_json) = 'object') |
| `framing_json` | TEXT NOT NULL CHECK (json_valid(framing_json) AND json_type(framing_json) = 'array') |
| `file_sha256` | TEXT NOT NULL CHECK (length(file_sha256) = 64 AND file_sha256 NOT GLOB '*[^0-9a-f]*') |
| `revision_sha256` | TEXT NOT NULL CHECK (length(revision_sha256) = 64 AND revision_sha256 NOT GLOB '*[^0-9a-f]*') |
| `previous_revision_id` | TEXT |
| `previous_sha256` | TEXT |
| `created_at` | TEXT NOT NULL |

Restricciones de la tabla:

- `UNIQUE (document_id, revision_number)`
- `CHECK ((previous_revision_id IS NULL) = (previous_sha256 IS NULL))`

Disparadores:

- `doctrine_document_revision_insert_lineage` BEFORE INSERT
- `doctrine_document_revision_no_delete` BEFORE DELETE
- `doctrine_document_revision_no_update` BEFORE UPDATE

### `doctrine_draft_request`

| Columna | Tipo y restricciones |
| --- | --- |
| `request_id` | TEXT PRIMARY KEY |
| `namespace_id` | TEXT NOT NULL |
| `request_sha256` | TEXT NOT NULL CHECK (length(request_sha256) = 64) |
| `entity_id` | TEXT NOT NULL |
| `revision_id` | TEXT NOT NULL |
| `provenance_json` | TEXT NOT NULL CHECK (json_valid(provenance_json)) |
| `created_at` | TEXT NOT NULL |

Disparadores:

- `doctrine_draft_request_no_delete` BEFORE DELETE
- `doctrine_draft_request_no_update` BEFORE UPDATE

### `doctrine_entity`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY CHECK (length(id) > 0) |
| `namespace_id` | TEXT NOT NULL CHECK (length(namespace_id) > 0) |
| `audience` | TEXT NOT NULL CHECK (audience IN ('project','machine')) |
| `kind` | TEXT NOT NULL CHECK (kind IN ('rule','definition')) |
| `draft_revision_id` | TEXT |
| `published_revision_id` | TEXT |
| `created_at` | TEXT NOT NULL |

Restricciones de la tabla:

- `CHECK (audience != 'machine' OR kind = 'rule')`

Disparadores:

- `doctrine_entity_draft_revision_id_insert` BEFORE INSERT
- `doctrine_entity_draft_revision_id_update` BEFORE UPDATE
- `doctrine_entity_identity_delete` BEFORE DELETE
- `doctrine_entity_identity_update` BEFORE UPDATE OF id, namespace_id, audience, kind, created_at
- `doctrine_entity_published_revision_id_insert` BEFORE INSERT
- `doctrine_entity_published_revision_id_update` BEFORE UPDATE

### `doctrine_identity_counter`

| Columna | Tipo y restricciones |
| --- | --- |
| `namespace_id` | TEXT PRIMARY KEY |
| `allocated` | INTEGER NOT NULL CHECK (allocated >= 1) |

Disparadores:

- `doctrine_identity_counter_increase` BEFORE UPDATE
- `doctrine_identity_counter_no_delete` BEFORE DELETE

### `doctrine_import_origin`

| Columna | Tipo y restricciones |
| --- | --- |
| `revision_id` | TEXT PRIMARY KEY |
| `source_path` | TEXT NOT NULL |
| `source_sha256` | TEXT NOT NULL CHECK (length(source_sha256)=64) |
| `predecessor_json` | TEXT NOT NULL CHECK (json_valid(predecessor_json)) |
| `provenance_json` | TEXT NOT NULL CHECK (json_valid(provenance_json)) |
| `created_at` | TEXT NOT NULL |

Disparadores:

- `doctrine_import_origin_no_delete` BEFORE DELETE
- `doctrine_import_origin_no_update` BEFORE UPDATE

### `doctrine_membership`

| Columna | Tipo y restricciones |
| --- | --- |
| `document_revision_id` | TEXT NOT NULL |
| `position` | INTEGER NOT NULL CHECK (position >= 1) |
| `entity_id` | TEXT NOT NULL |
| `item_revision_id` | TEXT NOT NULL |

Restricciones de la tabla:

- `PRIMARY KEY (document_revision_id, position)`
- `UNIQUE (document_revision_id, entity_id)`

Disparadores:

- `doctrine_membership_insert_target` BEFORE INSERT
- `doctrine_membership_no_delete` BEFORE DELETE
- `doctrine_membership_no_update` BEFORE UPDATE

### `doctrine_publication`

| Columna | Tipo y restricciones |
| --- | --- |
| `request_id` | TEXT PRIMARY KEY CHECK (length(request_id) > 0) |
| `namespace_id` | TEXT NOT NULL CHECK (length(namespace_id) > 0) |
| `request_json` | TEXT NOT NULL CHECK (json_valid(request_json) AND json_type(request_json) = 'object') |
| `request_sha256` | TEXT NOT NULL CHECK (length(request_sha256) = 64 AND request_sha256 NOT GLOB '*[^0-9a-f]*') |
| `created_at` | TEXT NOT NULL |

Disparadores:

- `doctrine_publication_no_delete` BEFORE DELETE
- `doctrine_publication_no_update` BEFORE UPDATE

### `doctrine_publication_event`

| Columna | Tipo y restricciones |
| --- | --- |
| `request_id` | TEXT NOT NULL |
| `sequence` | INTEGER NOT NULL CHECK (sequence >= 1) |
| `state` | TEXT NOT NULL CHECK (state IN ('prepared', 'staged', 'promoting', 'recoverable', 'completed', 'aborted')) |
| `details_json` | TEXT NOT NULL CHECK (json_valid(details_json) AND json_type(details_json) = 'object') |
| `event_sha256` | TEXT NOT NULL CHECK (length(event_sha256) = 64 AND event_sha256 NOT GLOB '*[^0-9a-f]*') |
| `previous_sha256` | TEXT |
| `created_at` | TEXT NOT NULL |

Restricciones de la tabla:

- `PRIMARY KEY (request_id, sequence)`

Disparadores:

- `doctrine_publication_event_insert_chain` BEFORE INSERT
- `doctrine_publication_event_no_delete` BEFORE DELETE
- `doctrine_publication_event_no_update` BEFORE UPDATE

### `doctrine_reference`

| Columna | Tipo y restricciones |
| --- | --- |
| `owner_revision_id` | TEXT NOT NULL |
| `reference_order` | INTEGER NOT NULL CHECK (reference_order >= 1) |
| `target_entity_id` | TEXT NOT NULL |
| `target_revision_id` | TEXT |
| `target_revision_sha256` | TEXT |

Restricciones de la tabla:

- `PRIMARY KEY (owner_revision_id, reference_order)`
- `CHECK ((target_revision_id IS NULL) = (target_revision_sha256 IS NULL))`

Disparadores:

- `doctrine_reference_insert_target` BEFORE INSERT
- `doctrine_reference_no_delete` BEFORE DELETE
- `doctrine_reference_no_update` BEFORE UPDATE

### `doctrine_revision`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY CHECK (length(id) > 0) |
| `entity_id` | TEXT NOT NULL |
| `revision_number` | INTEGER NOT NULL CHECK (revision_number >= 1) |
| `body` | TEXT NOT NULL |
| `term` | TEXT NOT NULL |
| `metadata_json` | TEXT NOT NULL CHECK (json_valid(metadata_json) AND json_type(metadata_json) = 'object') |
| `placement_json` | TEXT NOT NULL CHECK (json_valid(placement_json) AND json_type(placement_json) = 'object') |
| `body_sha256` | TEXT NOT NULL CHECK (length(body_sha256) = 64 AND body_sha256 NOT GLOB '*[^0-9a-f]*') |
| `revision_sha256` | TEXT NOT NULL CHECK (length(revision_sha256) = 64 AND revision_sha256 NOT GLOB '*[^0-9a-f]*') |
| `previous_revision_id` | TEXT |
| `previous_sha256` | TEXT |
| `created_at` | TEXT NOT NULL |

Restricciones de la tabla:

- `UNIQUE (entity_id, revision_number)`
- `CHECK ((previous_revision_id IS NULL) = (previous_sha256 IS NULL))`

Disparadores:

- `doctrine_revision_insert_lineage` BEFORE INSERT
- `doctrine_revision_no_delete` BEFORE DELETE
- `doctrine_revision_no_update` BEFORE UPDATE

### `doctrine_source_archive`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `request_id` | TEXT NOT NULL UNIQUE |
| `kind` | TEXT NOT NULL |
| `payload_json` | TEXT NOT NULL CHECK (json_valid(payload_json)) |
| `payload_sha256` | TEXT NOT NULL CHECK (length(payload_sha256)=64) |
| `created_at` | TEXT NOT NULL |

Disparadores:

- `doctrine_source_archive_no_delete` BEFORE DELETE
- `doctrine_source_archive_no_update` BEFORE UPDATE

### `doctrine_sync`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY CHECK (length(trim(id)) > 0) |
| `created_at` | TEXT NOT NULL CHECK (length(trim(created_at)) > 0) |
| `doc_hashes` | TEXT NOT NULL CHECK (length(doc_hashes) > 1) |
| `row_count` | INTEGER NOT NULL CHECK (row_count >= 0) |
| `definition_count` | INTEGER NOT NULL DEFAULT 0 CHECK (definition_count >= 0) |
| `rule_definition_count` | INTEGER NOT NULL DEFAULT 0 CHECK (rule_definition_count >= 0) |
| `source_command` | TEXT |
| `disabled_count` | INTEGER NOT NULL DEFAULT 0 CHECK (disabled_count >= 0) |
| `disabled_ids` | TEXT NOT NULL DEFAULT '[]' CHECK (length(disabled_ids) >= 2) |

### `doctrine_sync_item`

| Columna | Tipo y restricciones |
| --- | --- |
| `request_id` | TEXT NOT NULL |
| `item_number` | INTEGER NOT NULL CHECK (item_number >= 1) |
| `packet_start` | INTEGER NOT NULL CHECK (packet_start >= 0) |
| `packet_end` | INTEGER NOT NULL CHECK (packet_end >= packet_start) |
| `body_start` | INTEGER |
| `body_end` | INTEGER |
| `revision_id` | TEXT |
| `findings_json` | TEXT NOT NULL CHECK (json_valid(findings_json)) |

Restricciones de la tabla:

- `PRIMARY KEY (request_id,item_number)`
- `CHECK ((body_start IS NULL AND body_end IS NULL) OR (body_start >= packet_start AND body_end >= body_start AND body_end <= packet_end))`

Disparadores:

- `doctrine_sync_item_no_delete` BEFORE DELETE
- `doctrine_sync_item_no_update` BEFORE UPDATE

### `doctrine_sync_source`

| Columna | Tipo y restricciones |
| --- | --- |
| `request_id` | TEXT PRIMARY KEY |
| `namespace_id` | TEXT NOT NULL |
| `audience` | TEXT NOT NULL CHECK (audience IN ('project','machine')) |
| `kind` | TEXT NOT NULL CHECK (kind IN ('rule','definition')) |
| `source_path` | TEXT NOT NULL |
| `source_bytes` | BLOB NOT NULL |
| `source_sha256` | TEXT NOT NULL CHECK (length(source_sha256) = 64) |
| `request_sha256` | TEXT NOT NULL CHECK (length(request_sha256) = 64) |
| `created_at` | TEXT NOT NULL |

Disparadores:

- `doctrine_sync_source_no_delete` BEFORE DELETE
- `doctrine_sync_source_no_update` BEFORE UPDATE

### `eval_cases`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `created_at` | TEXT NOT NULL |
| `category` | TEXT NOT NULL |
| `scope` | TEXT NOT NULL |
| `status` | TEXT NOT NULL |
| `title` | TEXT NOT NULL |
| `summary` | TEXT NOT NULL |
| `body` | TEXT NOT NULL |
| `fixture_path` | TEXT |
| `expected_json` | TEXT |
| `content_hash` | TEXT NOT NULL |

### `eval_runs`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `created_at` | TEXT NOT NULL |
| `eval_case_id` | TEXT |
| `status` | TEXT NOT NULL |
| `summary` | TEXT NOT NULL |
| `body` | TEXT NOT NULL |
| `artifact_ids_json` | TEXT |
| `content_hash` | TEXT NOT NULL |
| `verdict` | TEXT |
| `priority` | TEXT |

### `generative_run_routes`

| Columna | Tipo y restricciones |
| --- | --- |
| `run_id` | TEXT PRIMARY KEY |
| `created_at` | TEXT NOT NULL |
| `route` | TEXT NOT NULL |
| `runtime_profile` | TEXT |
| `mcp_candidate` | TEXT |
| `mcp_version` | TEXT |
| `ab_pair_id` | TEXT |
| `payload_json` | TEXT |

### `generative_runs`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `created_at` | TEXT NOT NULL |
| `task_id` | TEXT |
| `backend` | TEXT NOT NULL |
| `template` | TEXT NOT NULL |
| `endpoint` | TEXT |
| `workflow_hash` | TEXT NOT NULL |
| `workflow_artifact_id` | TEXT |
| `seed` | TEXT |
| `models_json` | TEXT |
| `status` | TEXT NOT NULL |
| `prompt_id` | TEXT |
| `output_artifact_ids_json` | TEXT |
| `output_dir` | TEXT |
| `latency_ms` | INTEGER |
| `summary` | TEXT NOT NULL |
| `content_hash` | TEXT NOT NULL |

### `goal_revision`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `goal_id` | TEXT NOT NULL |
| `created_at` | TEXT NOT NULL |
| `revision_number` | INTEGER NOT NULL CHECK (revision_number > 0) |
| `title` | TEXT NOT NULL |
| `summary` | TEXT NOT NULL |
| `goal_text` | TEXT NOT NULL |
| `scope_text` | TEXT NOT NULL |
| `assumptions` | TEXT NOT NULL |
| `acceptance_criteria` | TEXT NOT NULL |
| `work_ids` | TEXT NOT NULL |
| `content_hash` | TEXT NOT NULL |
| `previous_hash` | TEXT |
| `model_execution_id` | TEXT |
| `machine_id_hash` | TEXT NOT NULL CHECK (length(machine_id_hash) = 64) |
| `creator_kind` | TEXT NOT NULL CHECK (creator_kind IN ('human','model','deterministic_tool','service_import')) |

Disparadores:

- `trg_goal_revision_no_delete` BEFORE DELETE
- `trg_goal_revision_no_update` BEFORE UPDATE

### `goals`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `created_at` | TEXT NOT NULL |
| `updated_at` | TEXT NOT NULL |
| `title` | TEXT NOT NULL |
| `summary` | TEXT NOT NULL |
| `goal_text` | TEXT NOT NULL |
| `scope_text` | TEXT NOT NULL |
| `assumptions` | TEXT NOT NULL |
| `acceptance_criteria` | TEXT NOT NULL |
| `work_ids` | TEXT NOT NULL |
| `state` | TEXT NOT NULL CHECK (state IN ('ready','implemented','completed','abandoned')) |
| `current_revision_id` | TEXT NOT NULL |
| `content_hash` | TEXT NOT NULL |
| `model_execution_id` | TEXT |
| `machine_id_hash` | TEXT NOT NULL CHECK (length(machine_id_hash) = 64) |
| `creator_kind` | TEXT NOT NULL CHECK (creator_kind IN ('human','model','deterministic_tool','service_import')) |
| `abandon_reason` | TEXT |
| `abandoned_by` | TEXT |

### `gotcha`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `created_at` | TEXT NOT NULL |
| `updated_at` | TEXT NOT NULL |
| `scope` | TEXT NOT NULL |
| `status` | TEXT NOT NULL |
| `title` | TEXT NOT NULL |
| `summary` | TEXT NOT NULL |
| `body` | TEXT NOT NULL |
| `source_task_id` | TEXT |
| `source_command` | TEXT |
| `writer_role` | TEXT |
| `artifact_ids_json` | TEXT |
| `content_hash` | TEXT NOT NULL |
| `current_revision_id` | TEXT |

### `gotcha_revision`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `gotcha_id` | TEXT NOT NULL |
| `created_at` | TEXT NOT NULL |
| `revision_number` | INTEGER NOT NULL |
| `summary` | TEXT NOT NULL |
| `body` | TEXT NOT NULL |
| `status` | TEXT NOT NULL |
| `content_hash` | TEXT NOT NULL |
| `previous_hash` | TEXT |
| `source_command` | TEXT |

### `harness`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `kind` | TEXT NOT NULL CHECK (kind IN ('kaizen','external')) |
| `vendor` | TEXT |
| `display_name` | TEXT NOT NULL |
| `drive_direction` | TEXT NOT NULL CHECK (drive_direction IN ('kaizen_drives','drives_kaizen','both')) |
| `adapter` | TEXT |
| `install_state` | TEXT NOT NULL CHECK (install_state IN ('installed','absent','unknown')) |
| `install_version` | TEXT |
| `install_path` | TEXT |
| `probed_at` | TEXT |
| `created_at` | TEXT NOT NULL |
| `updated_at` | TEXT NOT NULL |
| `content_hash` | TEXT NOT NULL |

### `import_attempt`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `state` | TEXT NOT NULL CHECK (state IN ('preview', 'applied', 'failed')) |
| `provider` | TEXT NOT NULL CHECK (provider IN ('codex', 'claude')) |
| `native_session_id` | TEXT NOT NULL |
| `source_set_digest` | TEXT NOT NULL CHECK (length(source_set_digest) = 64) |
| `parser_versions` | TEXT NOT NULL |
| `source_ids` | TEXT NOT NULL |
| `candidate_count` | INTEGER NOT NULL CHECK (candidate_count >= 0) |
| `imported_count` | INTEGER NOT NULL CHECK (imported_count >= 0) |
| `ignored_count` | INTEGER NOT NULL CHECK (ignored_count >= 0) |
| `error_count` | INTEGER NOT NULL CHECK (error_count >= 0) |
| `result_class` | TEXT NOT NULL CHECK ( result_class IN ('previewed', 'imported', 'replayed', 'conflict', 'error') ) |
| `diagnostic` | TEXT CHECK (diagnostic IS NULL OR length(diagnostic) <= 2000) |
| `applied_at` | TEXT |
| `created_at` | TEXT NOT NULL |
| `content_hash` | TEXT NOT NULL |
| `model_execution_id` | TEXT |
| `machine_id_hash` | TEXT NOT NULL CHECK (length(machine_id_hash) = 64 AND machine_id_hash = lower(machine_id_hash)) |
| `creator_kind` | TEXT NOT NULL CHECK (creator_kind IN ('model','human','deterministic_tool')) |

### `improvement_proposals`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `created_at` | TEXT NOT NULL |
| `contract` | TEXT NOT NULL |
| `status` | TEXT NOT NULL |
| `title` | TEXT NOT NULL |
| `summary` | TEXT NOT NULL |
| `body` | TEXT NOT NULL |
| `payload_json` | TEXT |
| `content_hash` | TEXT NOT NULL |
| `verdict` | TEXT |
| `priority` | TEXT |
| `judge_verdict` | TEXT |
| `judge_priority` | TEXT |

### `irl_observation`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `prediction_id` | TEXT NOT NULL |
| `what_happened` | TEXT NOT NULL CHECK (length(trim(what_happened)) > 0) |
| `impacts_occurred` | TEXT |
| `impacts_absent` | TEXT |
| `impacts_missed` | TEXT |
| `surprises` | TEXT |
| `created_at` | TEXT NOT NULL |
| `content_hash` | TEXT NOT NULL |
| `model_execution_id` | TEXT |
| `machine_id_hash` | TEXT NOT NULL CHECK (length(machine_id_hash) = 64) |
| `creator_kind` | TEXT NOT NULL CHECK (creator_kind IN ('human','model','deterministic_tool','service_import')) |

Disparadores:

- `irl_observation_append_only` BEFORE UPDATE

### `irl_prediction`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `record_type` | TEXT NOT NULL CHECK (record_type IN ('goal', 'plan', 'task')) |
| `record_id` | TEXT NOT NULL |
| `record_revision_id` | TEXT NOT NULL |
| `proposed_change` | TEXT NOT NULL CHECK (length(trim(proposed_change)) > 0) |
| `affected_parties` | TEXT |
| `wider_systems` | TEXT |
| `foreseeable_misuse` | TEXT |
| `data_touched` | TEXT |
| `workflow_touched` | TEXT |
| `alternatives` | TEXT |
| `mitigations` | TEXT |
| `controls_monitoring` | TEXT |
| `accountability` | TEXT |
| `reassessment_trigger` | TEXT |
| `evidence` | TEXT |
| `reasoning` | TEXT NOT NULL CHECK (length(trim(reasoning)) > 0) |
| `assumptions` | TEXT NOT NULL CHECK (length(trim(assumptions)) > 0) |
| `accepted_at` | TEXT |
| `accepted_note` | TEXT |
| `created_at` | TEXT NOT NULL |
| `content_hash` | TEXT NOT NULL |
| `model_execution_id` | TEXT |
| `machine_id_hash` | TEXT NOT NULL CHECK (length(machine_id_hash) = 64) |
| `creator_kind` | TEXT NOT NULL CHECK (creator_kind IN ('human','model','deterministic_tool','service_import')) |

Disparadores:

- `irl_prediction_frozen` BEFORE UPDATE

### `irl_prediction_impact`

| Columna | Tipo y restricciones |
| --- | --- |
| `prediction_id` | TEXT NOT NULL |
| `impact_order` | INTEGER NOT NULL CHECK (impact_order >= 1) |
| `description` | TEXT NOT NULL CHECK (length(trim(description)) > 0) |
| `likelihood` | TEXT NOT NULL CHECK (length(trim(likelihood)) > 0) |
| `severity` | TEXT NOT NULL CHECK (length(trim(severity)) > 0) |

Restricciones de la tabla:

- `PRIMARY KEY (prediction_id, impact_order)`

Disparadores:

- `irl_prediction_impact_immutable` BEFORE UPDATE

### `kaizen_agent_sessions`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `created_at` | TEXT NOT NULL |
| `task_id` | TEXT |
| `controller` | TEXT NOT NULL CHECK (controller IN ('kaizen_controlled', 'externally_controlled')) |
| `mode` | TEXT NOT NULL |
| `engine` | TEXT |
| `auth_mode` | TEXT NOT NULL |
| `owning_node` | TEXT |
| `node_epoch` | INTEGER |
| `vendor_session_root_id` | TEXT |
| `vendor_thread_id` | TEXT |
| `cwd` | TEXT |
| `git_branch` | TEXT |
| `state` | TEXT NOT NULL CHECK (state IN ('open', 'closed', 'canceled', 'failed')) |
| `summary` | TEXT NOT NULL |
| `content_hash` | TEXT NOT NULL |

### `learned`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `created_at` | TEXT NOT NULL |
| `updated_at` | TEXT NOT NULL |
| `scope` | TEXT NOT NULL |
| `status` | TEXT NOT NULL |
| `title` | TEXT NOT NULL |
| `summary` | TEXT NOT NULL |
| `body` | TEXT NOT NULL |
| `source_task_id` | TEXT |
| `source_command` | TEXT |
| `writer_role` | TEXT |
| `artifact_ids_json` | TEXT |
| `source_learning_id` | TEXT |
| `content_hash` | TEXT NOT NULL |
| `current_revision_id` | TEXT |

### `learned_revision`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `learned_id` | TEXT NOT NULL |
| `created_at` | TEXT NOT NULL |
| `revision_number` | INTEGER NOT NULL |
| `summary` | TEXT NOT NULL |
| `body` | TEXT NOT NULL |
| `status` | TEXT NOT NULL |
| `content_hash` | TEXT NOT NULL |
| `previous_hash` | TEXT |
| `source_command` | TEXT |

### `learning`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `created_at` | TEXT NOT NULL |
| `updated_at` | TEXT NOT NULL |
| `scope` | TEXT NOT NULL |
| `status` | TEXT NOT NULL |
| `title` | TEXT NOT NULL |
| `summary` | TEXT NOT NULL |
| `body` | TEXT NOT NULL |
| `source_task_id` | TEXT |
| `source_command` | TEXT |
| `writer_role` | TEXT |
| `artifact_ids_json` | TEXT |
| `content_hash` | TEXT NOT NULL |
| `current_revision_id` | TEXT |

### `learning_revision`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `learning_id` | TEXT NOT NULL |
| `created_at` | TEXT NOT NULL |
| `revision_number` | INTEGER NOT NULL |
| `summary` | TEXT NOT NULL |
| `body` | TEXT NOT NULL |
| `status` | TEXT NOT NULL |
| `content_hash` | TEXT NOT NULL |
| `previous_hash` | TEXT |
| `source_command` | TEXT |

### `mode_profiles`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `created_at` | TEXT NOT NULL |
| `updated_at` | TEXT NOT NULL |
| `name` | TEXT NOT NULL |
| `profile_json` | TEXT NOT NULL |
| `summary` | TEXT NOT NULL |
| `content_hash` | TEXT NOT NULL |

### `model`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `model_host_id` | TEXT NOT NULL |
| `created_at` | TEXT NOT NULL |
| `name` | TEXT NOT NULL |
| `version` | TEXT |
| `machine_id_hash` | TEXT NOT NULL CHECK (length(machine_id_hash) = 64) |
| `creator_kind` | TEXT NOT NULL CHECK (creator_kind IN ('human','model','deterministic_tool','service_import')) |
| `content_hash` | TEXT NOT NULL |

### `model_execution`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `created_at` | TEXT NOT NULL |
| `completed_at` | TEXT |
| `session_id` | TEXT NOT NULL |
| `turn_id` | TEXT NOT NULL |
| `parent_model_execution_id` | TEXT |
| `model_id` | TEXT NOT NULL |
| `execution_role` | TEXT NOT NULL CHECK ( execution_role IN ('implementation','observation','helper','vectorization') ) |
| `request_sha256` | TEXT NOT NULL CHECK (length(request_sha256) = 64) |
| `request_delivery_state` | TEXT NOT NULL CHECK ( request_delivery_state IN ('prepared','accepted','committed','uncertain','rejected') ) |
| `delivery_updated_at` | TEXT NOT NULL |
| `execution_state` | TEXT NOT NULL CHECK ( execution_state IN ('prepared','running','completed','failed','canceled') ) |
| `terminal_kind` | TEXT CHECK (terminal_kind IN ('completed','failed','canceled')) |
| `terminal_code` | TEXT CHECK ( terminal_code IS NULL OR (length(terminal_code) BETWEEN 1 AND 120) ) |
| `terminal_summary` | TEXT CHECK ( terminal_summary IS NULL OR (length(trim(terminal_summary)) BETWEEN 1 AND 1000) ) |
| `terminal_message_id` | TEXT |
| `creator_model_execution_id` | TEXT |
| `machine_id_hash` | TEXT NOT NULL CHECK (length(machine_id_hash) = 64) |
| `creator_kind` | TEXT NOT NULL CHECK (creator_kind IN ('human','model','deterministic_tool','service_import')) |
| `content_hash` | TEXT NOT NULL |
| `prompt_tokens` | INTEGER CHECK (prompt_tokens IS NULL OR prompt_tokens >= 0) |
| `completion_tokens` | INTEGER CHECK (completion_tokens IS NULL OR completion_tokens >= 0) |
| `total_tokens` | INTEGER CHECK (total_tokens IS NULL OR total_tokens >= 0) |
| `latency_ms` | INTEGER CHECK (latency_ms IS NULL OR latency_ms >= 0) |
| `cost` | REAL CHECK (cost IS NULL OR cost >= 0) |
| `cost_basis` | TEXT CHECK (cost_basis IS NULL OR cost_basis IN ('rate_card','local_no_currency','unavailable')) |
| `cost_rate` | TEXT |

Restricciones de la tabla:

- `CHECK (cost IS NULL OR (cost_basis = 'rate_card' AND cost_rate IS NOT NULL))`
- `CHECK ( ( execution_state IN ('prepared','running') AND completed_at IS NULL AND terminal_kind IS NULL AND terminal_code IS NULL AND terminal_summary IS NULL AND terminal_message_id IS NULL ) OR ( execution_state IN ('completed','failed','canceled') AND completed_at IS NOT NULL AND terminal_kind = execution_state AND terminal_summary IS NOT NULL ) )`
- `CHECK (execution_state != 'completed' OR request_delivery_state = 'committed')`
- `CHECK ( (creator_kind = 'model' AND creator_model_execution_id IS NOT NULL) OR (creator_kind != 'model' AND creator_model_execution_id IS NULL) )`

### `model_host`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `created_at` | TEXT NOT NULL |
| `host_kind` | TEXT NOT NULL CHECK (host_kind IN ('runtime','service')) |
| `control_mode` | TEXT NOT NULL CHECK (control_mode IN ('kaizen','external')) |
| `access_type` | TEXT NOT NULL CHECK (access_type IN ('local','api','external')) |
| `name` | TEXT NOT NULL |
| `version` | TEXT |
| `machine_id_hash` | TEXT NOT NULL CHECK (length(machine_id_hash) = 64) |
| `creator_kind` | TEXT NOT NULL CHECK (creator_kind IN ('human','model','deterministic_tool','service_import')) |
| `content_hash` | TEXT NOT NULL |

Restricciones de la tabla:

- `CHECK ( (access_type = 'external' AND control_mode = 'external') OR (access_type IN ('local','api') AND control_mode = 'kaizen') )`

### `operation_receipt`

| Columna | Tipo y restricciones |
| --- | --- |
| `request_id` | TEXT PRIMARY KEY |
| `operation` | TEXT NOT NULL |
| `action` | TEXT |
| `payload_hash` | TEXT CHECK (payload_hash IS NULL OR length(payload_hash) = 64) |
| `state` | TEXT NOT NULL CHECK (state IN ('claimed','prepared','accepted','terminal','completed','finalized','failed')) |
| `result_id` | TEXT |
| `result_revision_id` | TEXT |
| `result_hash` | TEXT CHECK (result_hash IS NULL OR length(result_hash) = 64) |
| `session_id` | TEXT |
| `turn_id` | TEXT |
| `created_model_execution_id` | TEXT |
| `response_code` | TEXT |
| `content_store_id` | TEXT |
| `object_key` | TEXT |
| `input_sha256` | TEXT CHECK (input_sha256 IS NULL OR length(input_sha256) = 64) |
| `expected_output_sha256` | TEXT CHECK (expected_output_sha256 IS NULL OR length(expected_output_sha256) = 64) |
| `output_sha256` | TEXT CHECK (output_sha256 IS NULL OR length(output_sha256) = 64) |
| `object_id` | TEXT |
| `reconciliation_facts` | TEXT |
| `created_at` | TEXT NOT NULL |
| `updated_at` | TEXT NOT NULL |
| `model_execution_id` | TEXT |
| `machine_id_hash` | TEXT CHECK (machine_id_hash IS NULL OR (length(machine_id_hash) = 64 AND machine_id_hash = lower(machine_id_hash))) |
| `creator_kind` | TEXT CHECK (creator_kind IS NULL OR creator_kind IN ('human','model','deterministic_tool','service_import')) |
| `result_json` | TEXT |

Disparadores:

- `trg_operation_receipt_identity_immutable` BEFORE UPDATE OF request_id, operation, payload_hash, created_at, content_store_id, object_key, input_sha256, expected_output_sha256
- `trg_operation_receipt_no_delete` BEFORE DELETE
- `trg_operation_receipt_terminal` BEFORE UPDATE

### `pii_scan`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `created_at` | TEXT NOT NULL |
| `task_id` | TEXT |
| `trace_id` | TEXT |
| `source_ref` | TEXT |
| `regex_hit_count` | INTEGER NOT NULL |
| `model_hit_count` | INTEGER NOT NULL |
| `hits_json` | TEXT NOT NULL |
| `model` | TEXT |
| `provider` | TEXT |
| `summary` | TEXT NOT NULL |
| `content_hash` | TEXT NOT NULL |

### `plan_qa`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY CHECK (length(trim(id)) > 0) |
| `record_id` | TEXT NOT NULL CHECK (length(trim(record_id)) > 0) |
| `question_number` | INTEGER NOT NULL CHECK (question_number > 0) |
| `question` | TEXT NOT NULL CHECK (length(trim(question)) > 0) |
| `answer` | TEXT |
| `supersede_reason` | TEXT CHECK (supersede_reason IS NULL OR status = 'superseded') |
| `status` | TEXT NOT NULL CHECK (status IN ('open','answered','superseded')) |
| `asked_at_revision_id` | TEXT NOT NULL CHECK (length(trim(asked_at_revision_id)) > 0) |
| `asked_at_revision_content_hash` | TEXT NOT NULL CHECK ( length(asked_at_revision_content_hash) = 64 AND asked_at_revision_content_hash = lower(asked_at_revision_content_hash) ) |
| `answered_at_revision_id` | TEXT |
| `answered_at_revision_content_hash` | TEXT |
| `content_hash` | TEXT NOT NULL CHECK ( length(content_hash) = 64 AND content_hash = lower(content_hash) ) |
| `previous_hash` | TEXT CHECK ( previous_hash IS NULL OR (length(previous_hash) = 64 AND previous_hash = lower(previous_hash)) ) |
| `created_at` | TEXT NOT NULL CHECK (length(trim(created_at)) > 0) |
| `source_command` | TEXT |
| `model_execution_id` | TEXT |
| `machine_id_hash` | TEXT NOT NULL CHECK ( length(machine_id_hash) = 64 AND machine_id_hash = lower(machine_id_hash) ) |
| `creator_kind` | TEXT NOT NULL CHECK ( creator_kind IN ('human','model','deterministic_tool','service_import') ) |
| `owner_explicit` | INTEGER NOT NULL DEFAULT 0 CHECK (owner_explicit IN (0, 1)) |

Restricciones de la tabla:

- `CHECK ( (answered_at_revision_id IS NULL AND answered_at_revision_content_hash IS NULL) OR ( length(trim(answered_at_revision_id)) > 0 AND length(answered_at_revision_content_hash) = 64 AND answered_at_revision_content_hash = lower(answered_at_revision_content_hash) ) )`

### `plan_request_file`

| Columna | Tipo y restricciones |
| --- | --- |
| `plan_id` | TEXT NOT NULL |
| `file_name` | TEXT NOT NULL |
| `file_sha256` | TEXT NOT NULL CHECK (length(file_sha256) = 64) |
| `consumed_at` | TEXT NOT NULL |
| `revision_id` | TEXT NOT NULL |

Restricciones de la tabla:

- `PRIMARY KEY (plan_id, file_name)`

### `plan_revision`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `plan_id` | TEXT NOT NULL |
| `created_at` | TEXT NOT NULL |
| `revision_number` | INTEGER NOT NULL CHECK (revision_number > 0) |
| `plan_type` | TEXT NOT NULL CHECK (plan_type IN ('plan','research')) |
| `plan_group_id` | TEXT |
| `title` | TEXT NOT NULL |
| `summary` | TEXT NOT NULL |
| `body` | TEXT NOT NULL |
| `content_hash` | TEXT NOT NULL |
| `previous_hash` | TEXT |
| `model_execution_id` | TEXT |
| `machine_id_hash` | TEXT NOT NULL CHECK (length(machine_id_hash) = 64) |
| `creator_kind` | TEXT NOT NULL CHECK (creator_kind IN ('human','model','deterministic_tool','service_import')) |
| `owner_explicit` | INTEGER NOT NULL DEFAULT 0 CHECK (owner_explicit IN (0, 1)) |
| `executor` | TEXT CHECK (executor IS NULL OR executor IN ('owner', 'model', 'either')) |
| `design_spec_json` | TEXT |
| `doctrine_ids` | TEXT |

Disparadores:

- `trg_plan_revision_no_delete` BEFORE DELETE
- `trg_plan_revision_no_update` BEFORE UPDATE

### `plans`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `created_at` | TEXT NOT NULL |
| `updated_at` | TEXT NOT NULL |
| `plan_type` | TEXT NOT NULL CHECK (plan_type IN ('plan','research')) |
| `plan_group_id` | TEXT |
| `state` | TEXT NOT NULL CHECK (state IN ('ready','progressing','implemented','completed','abandoned')) |
| `title` | TEXT NOT NULL |
| `summary` | TEXT NOT NULL |
| `body` | TEXT NOT NULL |
| `current_revision_id` | TEXT NOT NULL |
| `content_hash` | TEXT NOT NULL |
| `model_execution_id` | TEXT |
| `machine_id_hash` | TEXT NOT NULL CHECK (length(machine_id_hash) = 64) |
| `creator_kind` | TEXT NOT NULL CHECK (creator_kind IN ('human','model','deterministic_tool','service_import')) |
| `abandon_reason` | TEXT |
| `abandoned_by` | TEXT |
| `owner_explicit` | INTEGER NOT NULL DEFAULT 0 CHECK (owner_explicit IN (0, 1)) |
| `executor` | TEXT CHECK (executor IS NULL OR executor IN ('owner', 'model', 'either')) |
| `design_spec_json` | TEXT |
| `doctrine_ids` | TEXT |
| `work_path` | TEXT |
| `next_task_number` | INTEGER NOT NULL DEFAULT 1 CHECK (next_task_number > 0) |
| `order_version` | INTEGER NOT NULL DEFAULT 0 CHECK (order_version >= 0) |

### `profile`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `name` | TEXT NOT NULL CHECK (length(trim(name)) > 0) |
| `created_at` | TEXT NOT NULL |
| `updated_at` | TEXT NOT NULL |
| `content_hash` | TEXT NOT NULL |

### `program_checkpoint`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `program_id` | TEXT NOT NULL |
| `checkpoint_number` | INTEGER NOT NULL CHECK (checkpoint_number > 0) |
| `created_at` | TEXT NOT NULL |
| `resume_context` | TEXT NOT NULL CHECK (length(resume_context) <= 8192) |
| `content_hash` | TEXT NOT NULL CHECK (length(content_hash) = 64) |
| `previous_hash` | TEXT CHECK (previous_hash IS NULL OR length(previous_hash) = 64) |
| `model_execution_id` | TEXT |
| `machine_id_hash` | TEXT NOT NULL CHECK (length(machine_id_hash) = 64) |
| `creator_kind` | TEXT NOT NULL CHECK (creator_kind IN ('human','model','deterministic_tool','service_import')) |

Restricciones de la tabla:

- `UNIQUE (program_id, checkpoint_number)`

Disparadores:

- `trg_program_checkpoint_chain_insert` BEFORE INSERT
- `trg_program_checkpoint_gapless_insert` BEFORE INSERT
- `trg_program_checkpoint_no_delete` BEFORE DELETE
- `trg_program_checkpoint_no_update` BEFORE UPDATE
- `trg_program_checkpoint_parent_insert` BEFORE INSERT

### `program_member`

| Columna | Tipo y restricciones |
| --- | --- |
| `program_revision_id` | TEXT NOT NULL |
| `execution_order` | INTEGER NOT NULL CHECK (execution_order > 0) |
| `plan_id` | TEXT NOT NULL |
| `plan_revision_id` | TEXT NOT NULL |

Restricciones de la tabla:

- `PRIMARY KEY (program_revision_id, execution_order)`
- `UNIQUE (program_revision_id, plan_id)`
- `UNIQUE (program_revision_id, plan_revision_id)`

Disparadores:

- `trg_program_member_parent_insert` BEFORE INSERT
- `trg_program_member_target_insert` BEFORE INSERT

### `program_revision`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `program_id` | TEXT NOT NULL |
| `created_at` | TEXT NOT NULL |
| `revision_number` | INTEGER NOT NULL CHECK (revision_number > 0) |
| `plan_group_id` | TEXT NOT NULL |
| `title` | TEXT NOT NULL |
| `summary` | TEXT NOT NULL |
| `body` | TEXT NOT NULL |
| `member_manifest_hash` | TEXT NOT NULL CHECK (length(member_manifest_hash) = 64) |
| `content_hash` | TEXT NOT NULL |
| `previous_hash` | TEXT |
| `model_execution_id` | TEXT |
| `machine_id_hash` | TEXT NOT NULL CHECK (length(machine_id_hash) = 64) |
| `creator_kind` | TEXT NOT NULL CHECK (creator_kind IN ('human','model','deterministic_tool','service_import')) |

Disparadores:

- `trg_program_revision_no_delete` BEFORE DELETE
- `trg_program_revision_no_update` BEFORE UPDATE

### `programs`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `created_at` | TEXT NOT NULL |
| `updated_at` | TEXT NOT NULL |
| `plan_group_id` | TEXT NOT NULL |
| `state` | TEXT NOT NULL CHECK (state IN ('ready','progressing','implemented','completed','abandoned')) |
| `title` | TEXT NOT NULL |
| `summary` | TEXT NOT NULL |
| `body` | TEXT NOT NULL |
| `current_revision_id` | TEXT NOT NULL |
| `content_hash` | TEXT NOT NULL |
| `model_execution_id` | TEXT |
| `machine_id_hash` | TEXT NOT NULL CHECK (length(machine_id_hash) = 64) |
| `creator_kind` | TEXT NOT NULL CHECK (creator_kind IN ('human','model','deterministic_tool','service_import')) |
| `abandon_reason` | TEXT |
| `abandoned_by` | TEXT |

### `project_pointers`

| Columna | Tipo y restricciones |
| --- | --- |
| `project_id` | TEXT PRIMARY KEY |
| `project` | TEXT NOT NULL |
| `data_root` | TEXT NOT NULL UNIQUE |
| `identity` | TEXT NOT NULL |
| `created_at` | TEXT NOT NULL |
| `updated_at` | TEXT NOT NULL |

### `provider_session_group`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `campaign_path` | TEXT NOT NULL UNIQUE CHECK (length(campaign_path) BETWEEN 1 AND 2048) |
| `title` | TEXT NOT NULL CHECK (length(title) BETWEEN 1 AND 512) |
| `evidence_ref` | TEXT NOT NULL CHECK (length(evidence_ref) BETWEEN 1 AND 16384) |
| `created_at` | TEXT NOT NULL |
| `content_hash` | TEXT NOT NULL |
| `model_execution_id` | TEXT |
| `machine_id_hash` | TEXT NOT NULL CHECK (length(machine_id_hash) = 64) |
| `creator_kind` | TEXT NOT NULL CHECK (creator_kind IN ('model','human','deterministic_tool')) |

### `provider_session_member`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `group_id` | TEXT NOT NULL |
| `provider` | TEXT NOT NULL CHECK (provider IN ('claude','codex')) |
| `claude_session_id` | TEXT UNIQUE |
| `codex_session_id` | TEXT UNIQUE |
| `verified_prefix_bytes` | INTEGER NOT NULL CHECK (verified_prefix_bytes >= 0) |
| `verified_prefix_sha256` | TEXT NOT NULL CHECK (length(verified_prefix_sha256) = 64) |
| `created_at` | TEXT NOT NULL |
| `content_hash` | TEXT NOT NULL |
| `model_execution_id` | TEXT |
| `machine_id_hash` | TEXT NOT NULL CHECK (length(machine_id_hash) = 64) |
| `creator_kind` | TEXT NOT NULL CHECK (creator_kind IN ('model','human','deterministic_tool')) |

Restricciones de la tabla:

- `CHECK ((provider = 'claude' AND claude_session_id IS NOT NULL AND codex_session_id IS NULL) OR (provider = 'codex' AND codex_session_id IS NOT NULL AND claude_session_id IS NULL))`

### `reports`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `created_at` | TEXT NOT NULL |
| `report_type` | TEXT NOT NULL |
| `scope` | TEXT NOT NULL |
| `path` | TEXT NOT NULL |
| `summary` | TEXT NOT NULL |
| `content_hash` | TEXT NOT NULL |

### `reprose_claude_attachment`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `record_id` | TEXT NOT NULL |
| `hook_event` | TEXT |
| `hook_name` | TEXT |
| `command` | TEXT |
| `exit_code` | INTEGER |
| `duration_ms` | INTEGER |
| `stdout_sha256` | TEXT CHECK (stdout_sha256 IS NULL OR length(stdout_sha256) = 64) |
| `stderr_sha256` | TEXT CHECK (stderr_sha256 IS NULL OR length(stderr_sha256) = 64) |
| `content_hash` | TEXT NOT NULL |
| `model_execution_id` | TEXT |
| `machine_id_hash` | TEXT NOT NULL CHECK (length(machine_id_hash) = 64 AND machine_id_hash = lower(machine_id_hash)) |
| `creator_kind` | TEXT NOT NULL CHECK (creator_kind IN ('model','human','deterministic_tool')) |

### `reprose_claude_compaction`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `record_id` | TEXT NOT NULL |
| `trigger` | TEXT |
| `pre_tokens` | INTEGER |
| `post_tokens` | INTEGER |
| `cumulative_dropped_tokens` | INTEGER |
| `preserved_messages` | INTEGER |
| `duration_ms` | INTEGER |
| `content_hash` | TEXT NOT NULL |
| `model_execution_id` | TEXT |
| `machine_id_hash` | TEXT NOT NULL CHECK (length(machine_id_hash) = 64 AND machine_id_hash = lower(machine_id_hash)) |
| `creator_kind` | TEXT NOT NULL CHECK (creator_kind IN ('model','human','deterministic_tool')) |

### `reprose_claude_file_history`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `claude_session_id` | TEXT NOT NULL |
| `entry_kind` | TEXT NOT NULL CHECK (entry_kind IN ('snapshot', 'delta')) |
| `message_id` | TEXT NOT NULL |
| `snapshot_message_id` | TEXT |
| `tracking_path` | TEXT |
| `backup_file_name` | TEXT |
| `backup_time` | TEXT |
| `real_parent_dir` | TEXT |
| `is_snapshot_update` | INTEGER CHECK ( is_snapshot_update IS NULL OR is_snapshot_update IN (0, 1)) |
| `occurred_at` | TEXT |
| `content_hash` | TEXT NOT NULL |
| `model_execution_id` | TEXT |
| `machine_id_hash` | TEXT NOT NULL CHECK (length(machine_id_hash) = 64 AND machine_id_hash = lower(machine_id_hash)) |
| `creator_kind` | TEXT NOT NULL CHECK (creator_kind IN ('model','human','deterministic_tool')) |

### `reprose_claude_queue_event`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `claude_session_id` | TEXT NOT NULL |
| `operation` | TEXT NOT NULL |
| `content_sha256` | TEXT CHECK (content_sha256 IS NULL OR length(content_sha256) = 64) |
| `occurred_at` | TEXT NOT NULL |
| `content_hash` | TEXT NOT NULL |
| `model_execution_id` | TEXT |
| `machine_id_hash` | TEXT NOT NULL CHECK (length(machine_id_hash) = 64 AND machine_id_hash = lower(machine_id_hash)) |
| `creator_kind` | TEXT NOT NULL CHECK (creator_kind IN ('model','human','deterministic_tool')) |
| `source_line` | INTEGER CHECK (source_line IS NULL OR source_line >= 1) |
| `byte_start` | INTEGER CHECK (byte_start IS NULL OR byte_start >= 0) |
| `byte_length` | INTEGER CHECK (byte_length IS NULL OR byte_length > 0) |

### `reprose_claude_record`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `claude_session_id` | TEXT NOT NULL |
| `import_attempt_id` | TEXT NOT NULL |
| `native_type` | TEXT NOT NULL |
| `native_subtype` | TEXT |
| `kaizen_family` | TEXT NOT NULL |
| `uuid` | TEXT |
| `parent_uuid` | TEXT |
| `logical_parent_uuid` | TEXT |
| `is_sidechain` | INTEGER CHECK (is_sidechain IS NULL OR is_sidechain IN (0, 1)) |
| `is_compact_summary` | INTEGER CHECK ( is_compact_summary IS NULL OR is_compact_summary IN (0, 1)) |
| `is_meta` | INTEGER CHECK (is_meta IS NULL OR is_meta IN (0, 1)) |
| `request_id` | TEXT |
| `prompt_id` | TEXT |
| `agent_id` | TEXT |
| `source_tool_assistant_uuid` | TEXT |
| `prompt_source` | TEXT |
| `origin_kind` | TEXT |
| `model` | TEXT |
| `effort` | TEXT |
| `stop_reason` | TEXT |
| `cwd` | TEXT |
| `git_branch` | TEXT |
| `permission_mode` | TEXT |
| `occurred_at` | TEXT NOT NULL |
| `byte_start` | INTEGER NOT NULL CHECK (byte_start >= 0) |
| `byte_length` | INTEGER NOT NULL CHECK (byte_length > 0) |
| `line` | INTEGER NOT NULL CHECK (line >= 1) |
| `content_hash` | TEXT NOT NULL |
| `model_execution_id` | TEXT |
| `machine_id_hash` | TEXT NOT NULL CHECK (length(machine_id_hash) = 64 AND machine_id_hash = lower(machine_id_hash)) |
| `creator_kind` | TEXT NOT NULL CHECK (creator_kind IN ('model','human','deterministic_tool')) |

Restricciones de la tabla:

- `UNIQUE (claude_session_id, line)`

### `reprose_claude_record_part`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `record_id` | TEXT NOT NULL |
| `part_index` | INTEGER NOT NULL CHECK (part_index >= 0) |
| `part_type` | TEXT NOT NULL |
| `tool_name` | TEXT |
| `tool_use_id` | TEXT |
| `value` | TEXT CHECK (value IS NULL OR length(value) <= 16384) |
| `value_sha256` | TEXT NOT NULL CHECK (length(value_sha256) = 64) |
| `value_bytes` | INTEGER NOT NULL CHECK (value_bytes >= 0) |
| `truncated` | INTEGER NOT NULL DEFAULT 0 CHECK (truncated IN (0, 1)) |
| `content_hash` | TEXT NOT NULL |
| `model_execution_id` | TEXT |
| `machine_id_hash` | TEXT NOT NULL CHECK (length(machine_id_hash) = 64 AND machine_id_hash = lower(machine_id_hash)) |
| `creator_kind` | TEXT NOT NULL CHECK (creator_kind IN ('model','human','deterministic_tool')) |

Restricciones de la tabla:

- `UNIQUE (record_id, part_index)`

### `reprose_claude_source`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `native_session_id` | TEXT NOT NULL UNIQUE |
| `transcript_path` | TEXT NOT NULL CHECK (length(trim(transcript_path)) > 0) |
| `provider` | TEXT NOT NULL CHECK (provider = 'claude') |
| `parser_version` | TEXT NOT NULL |
| `controller_classification` | TEXT NOT NULL CHECK ( controller_classification IN ('externally_controlled', 'kaizen_controlled') ) |
| `source_machine_id_hash` | TEXT NOT NULL CHECK ( length(source_machine_id_hash) = 64 AND source_machine_id_hash = lower(source_machine_id_hash) ) |
| `observed_byte_length` | INTEGER NOT NULL CHECK (observed_byte_length >= 0) |
| `verified_prefix_bytes` | INTEGER NOT NULL CHECK (verified_prefix_bytes >= 0) |
| `verified_prefix_sha256` | TEXT NOT NULL CHECK (length(verified_prefix_sha256) = 64) |
| `custom_title` | TEXT |
| `ai_title` | TEXT |
| `mode` | TEXT |
| `permission_mode` | TEXT |
| `last_prompt` | TEXT |
| `last_prompt_leaf_uuid` | TEXT |
| `bridge_session_id` | TEXT |
| `bridge_last_sequence_num` | INTEGER |
| `owner_account_uuid` | TEXT |
| `owner_organization_uuid` | TEXT |
| `entrypoint` | TEXT |
| `user_type` | TEXT |
| `client_version` | TEXT |
| `slug` | TEXT |
| `first_seen_at` | TEXT NOT NULL |
| `last_seen_at` | TEXT NOT NULL |
| `record_count` | INTEGER NOT NULL CHECK (record_count >= 0) |
| `state` | TEXT NOT NULL CHECK (state IN ('active', 'sealed')) |
| `created_at` | TEXT NOT NULL |
| `content_hash` | TEXT NOT NULL |
| `model_execution_id` | TEXT |
| `machine_id_hash` | TEXT NOT NULL CHECK (length(machine_id_hash) = 64 AND machine_id_hash = lower(machine_id_hash)) |
| `creator_kind` | TEXT NOT NULL CHECK (creator_kind IN ('model','human','deterministic_tool')) |
| `parent_session_id` | TEXT |
| `agent_id` | TEXT |

### `reprose_claude_subagent`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `claude_session_id` | TEXT NOT NULL |
| `agent_id` | TEXT NOT NULL |
| `run_key` | TEXT NOT NULL |
| `started_line` | INTEGER |
| `result_line` | INTEGER |
| `returned` | INTEGER NOT NULL DEFAULT 0 CHECK (returned IN (0, 1)) |
| `output_shape` | TEXT |
| `content_hash` | TEXT NOT NULL |
| `model_execution_id` | TEXT |
| `machine_id_hash` | TEXT NOT NULL CHECK (length(machine_id_hash) = 64 AND machine_id_hash = lower(machine_id_hash)) |
| `creator_kind` | TEXT NOT NULL CHECK (creator_kind IN ('model','human','deterministic_tool')) |

Restricciones de la tabla:

- `UNIQUE (claude_session_id, run_key)`

### `reprose_claude_subagent_output`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `subagent_id` | TEXT NOT NULL |
| `output_kind` | TEXT NOT NULL |
| `output_index` | INTEGER NOT NULL CHECK (output_index >= 0) |
| `claim` | TEXT |
| `severity` | TEXT |
| `verdict` | TEXT |
| `file` | TEXT |
| `line` | INTEGER |
| `subplan` | TEXT |
| `question` | TEXT |
| `answer` | TEXT |
| `supersedes` | TEXT |
| `original` | TEXT |
| `replacement` | TEXT |
| `rationale` | TEXT |
| `risk` | TEXT |
| `summary` | TEXT |
| `evidence` | TEXT |
| `body` | TEXT |
| `content_hash` | TEXT NOT NULL |
| `model_execution_id` | TEXT |
| `machine_id_hash` | TEXT NOT NULL CHECK (length(machine_id_hash) = 64 AND machine_id_hash = lower(machine_id_hash)) |
| `creator_kind` | TEXT NOT NULL CHECK (creator_kind IN ('model','human','deterministic_tool')) |
| `value_sha256` | TEXT CHECK (value_sha256 IS NULL OR length(value_sha256) = 64) |
| `value_bytes` | INTEGER CHECK (value_bytes IS NULL OR value_bytes >= 0) |
| `truncated` | INTEGER NOT NULL DEFAULT 0 CHECK (truncated IN (0, 1)) |

Restricciones de la tabla:

- `UNIQUE (subagent_id, output_kind, output_index)`

### `reprose_claude_token_iteration`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `token_usage_id` | TEXT NOT NULL |
| `iteration_index` | INTEGER NOT NULL CHECK (iteration_index >= 0) |
| `iteration_type` | TEXT |
| `input_tokens` | INTEGER |
| `output_tokens` | INTEGER |
| `cache_read_input_tokens` | INTEGER |
| `cache_creation_input_tokens` | INTEGER |
| `cache_creation_ephemeral_5m` | INTEGER |
| `cache_creation_ephemeral_1h` | INTEGER |
| `content_hash` | TEXT NOT NULL |
| `model_execution_id` | TEXT |
| `machine_id_hash` | TEXT NOT NULL CHECK (length(machine_id_hash) = 64 AND machine_id_hash = lower(machine_id_hash)) |
| `creator_kind` | TEXT NOT NULL CHECK (creator_kind IN ('model','human','deterministic_tool')) |

Restricciones de la tabla:

- `UNIQUE (token_usage_id, iteration_index)`

### `reprose_claude_token_usage`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `record_id` | TEXT NOT NULL |
| `input_tokens` | INTEGER NOT NULL |
| `cache_creation_input_tokens` | INTEGER NOT NULL |
| `cache_read_input_tokens` | INTEGER NOT NULL |
| `output_tokens` | INTEGER NOT NULL |
| `thinking_tokens` | INTEGER |
| `cache_creation_ephemeral_5m` | INTEGER |
| `cache_creation_ephemeral_1h` | INTEGER |
| `service_tier` | TEXT |
| `inference_geo` | TEXT |
| `web_search_requests` | INTEGER |
| `web_fetch_requests` | INTEGER |
| `speed` | TEXT |
| `iteration_count` | INTEGER |
| `content_hash` | TEXT NOT NULL |
| `model_execution_id` | TEXT |
| `machine_id_hash` | TEXT NOT NULL CHECK (length(machine_id_hash) = 64 AND machine_id_hash = lower(machine_id_hash)) |
| `creator_kind` | TEXT NOT NULL CHECK (creator_kind IN ('model','human','deterministic_tool')) |

Restricciones de la tabla:

- `UNIQUE (record_id)`

### `reprose_codex_compaction`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `record_id` | TEXT NOT NULL |
| `window_number` | INTEGER |
| `window_id` | TEXT |
| `previous_window_id` | TEXT |
| `first_window_id` | TEXT |
| `summary_message` | TEXT |
| `replacement_count` | INTEGER NOT NULL CHECK (replacement_count >= 0) |
| `content_hash` | TEXT NOT NULL |
| `model_execution_id` | TEXT |
| `machine_id_hash` | TEXT NOT NULL CHECK (length(machine_id_hash) = 64 AND machine_id_hash = lower(machine_id_hash)) |
| `creator_kind` | TEXT NOT NULL CHECK (creator_kind IN ('model','human','deterministic_tool')) |

### `reprose_codex_compaction_message`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `compaction_id` | TEXT NOT NULL |
| `message_index` | INTEGER NOT NULL CHECK (message_index >= 0) |
| `native_message_id` | TEXT |
| `role` | TEXT |
| `author` | TEXT |
| `recipient` | TEXT |
| `turn_id` | TEXT |
| `codex_session_record_id` | TEXT |
| `value` | TEXT CHECK (value IS NULL OR length(value) <= 16384) |
| `value_sha256` | TEXT NOT NULL CHECK (length(value_sha256) = 64) |
| `value_bytes` | INTEGER NOT NULL CHECK (value_bytes >= 0) |
| `truncated` | INTEGER NOT NULL DEFAULT 0 CHECK (truncated IN (0, 1)) |
| `content_hash` | TEXT NOT NULL |
| `model_execution_id` | TEXT |
| `machine_id_hash` | TEXT NOT NULL CHECK (length(machine_id_hash) = 64 AND machine_id_hash = lower(machine_id_hash)) |
| `creator_kind` | TEXT NOT NULL CHECK (creator_kind IN ('model','human','deterministic_tool')) |

Restricciones de la tabla:

- `UNIQUE (compaction_id, message_index)`

### `reprose_codex_patch`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `record_id` | TEXT NOT NULL |
| `call_id` | TEXT |
| `turn_id` | TEXT |
| `success` | INTEGER CHECK (success IS NULL OR success IN (0, 1)) |
| `status` | TEXT |
| `changed_path_count` | INTEGER |
| `stdout_sha256` | TEXT CHECK (stdout_sha256 IS NULL OR length(stdout_sha256) = 64) |
| `stderr_sha256` | TEXT CHECK (stderr_sha256 IS NULL OR length(stderr_sha256) = 64) |
| `content_hash` | TEXT NOT NULL |
| `model_execution_id` | TEXT |
| `machine_id_hash` | TEXT NOT NULL CHECK (length(machine_id_hash) = 64 AND machine_id_hash = lower(machine_id_hash)) |
| `creator_kind` | TEXT NOT NULL CHECK (creator_kind IN ('model','human','deterministic_tool')) |

### `reprose_codex_record`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `codex_session_id` | TEXT NOT NULL |
| `import_attempt_id` | TEXT NOT NULL |
| `native_type` | TEXT NOT NULL |
| `native_payload_type` | TEXT |
| `kaizen_family` | TEXT NOT NULL |
| `ordinal` | INTEGER |
| `turn_id` | TEXT |
| `thread_id` | TEXT |
| `call_id` | TEXT |
| `item_id` | TEXT |
| `role` | TEXT |
| `phase` | TEXT |
| `model` | TEXT |
| `occurred_at` | TEXT NOT NULL |
| `byte_start` | INTEGER NOT NULL CHECK (byte_start >= 0) |
| `byte_length` | INTEGER NOT NULL CHECK (byte_length > 0) |
| `line` | INTEGER NOT NULL CHECK (line >= 1) |
| `content_hash` | TEXT NOT NULL |
| `model_execution_id` | TEXT |
| `machine_id_hash` | TEXT NOT NULL CHECK (length(machine_id_hash) = 64 AND machine_id_hash = lower(machine_id_hash)) |
| `creator_kind` | TEXT NOT NULL CHECK (creator_kind IN ('model','human','deterministic_tool')) |
| `message_sha256` | TEXT CHECK (message_sha256 IS NULL OR length(message_sha256) = 64) |
| `author` | TEXT |
| `recipient` | TEXT |

Restricciones de la tabla:

- `UNIQUE (codex_session_id, line)`

### `reprose_codex_record_part`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `record_id` | TEXT NOT NULL |
| `part_index` | INTEGER NOT NULL CHECK (part_index >= 0) |
| `part_type` | TEXT NOT NULL |
| `tool_name` | TEXT |
| `value` | TEXT CHECK (value IS NULL OR length(value) <= 16384) |
| `value_sha256` | TEXT NOT NULL CHECK (length(value_sha256) = 64) |
| `value_bytes` | INTEGER NOT NULL CHECK (value_bytes >= 0) |
| `truncated` | INTEGER NOT NULL DEFAULT 0 CHECK (truncated IN (0, 1)) |
| `content_hash` | TEXT NOT NULL |
| `model_execution_id` | TEXT |
| `machine_id_hash` | TEXT NOT NULL CHECK (length(machine_id_hash) = 64 AND machine_id_hash = lower(machine_id_hash)) |
| `creator_kind` | TEXT NOT NULL CHECK (creator_kind IN ('model','human','deterministic_tool')) |

Restricciones de la tabla:

- `UNIQUE (record_id, part_index)`

### `reprose_codex_source`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `native_session_id` | TEXT NOT NULL UNIQUE |
| `transcript_path` | TEXT NOT NULL CHECK (length(trim(transcript_path)) > 0) |
| `provider` | TEXT NOT NULL CHECK (provider = 'codex') |
| `parser_version` | TEXT NOT NULL |
| `controller_classification` | TEXT NOT NULL CHECK ( controller_classification IN ('externally_controlled', 'kaizen_controlled') ) |
| `source_machine_id_hash` | TEXT NOT NULL CHECK ( length(source_machine_id_hash) = 64 AND source_machine_id_hash = lower(source_machine_id_hash) ) |
| `observed_byte_length` | INTEGER NOT NULL CHECK (observed_byte_length >= 0) |
| `verified_prefix_bytes` | INTEGER NOT NULL CHECK (verified_prefix_bytes >= 0) |
| `verified_prefix_sha256` | TEXT NOT NULL CHECK (length(verified_prefix_sha256) = 64) |
| `thread_name` | TEXT |
| `thread_goal` | TEXT |
| `thread_settings` | TEXT |
| `cwd` | TEXT |
| `originator` | TEXT |
| `cli_version` | TEXT |
| `source` | TEXT |
| `thread_source` | TEXT |
| `model_provider` | TEXT |
| `base_instructions_sha256` | TEXT CHECK ( base_instructions_sha256 IS NULL OR length(base_instructions_sha256) = 64) |
| `multi_agent_version` | TEXT |
| `first_seen_at` | TEXT NOT NULL |
| `last_seen_at` | TEXT NOT NULL |
| `updated_at` | TEXT |
| `record_count` | INTEGER NOT NULL CHECK (record_count >= 0) |
| `state` | TEXT NOT NULL CHECK (state IN ('active', 'sealed')) |
| `created_at` | TEXT NOT NULL |
| `content_hash` | TEXT NOT NULL |
| `model_execution_id` | TEXT |
| `machine_id_hash` | TEXT NOT NULL CHECK (length(machine_id_hash) = 64 AND machine_id_hash = lower(machine_id_hash)) |
| `creator_kind` | TEXT NOT NULL CHECK (creator_kind IN ('model','human','deterministic_tool')) |
| `root_session_id` | TEXT |
| `parent_thread_id` | TEXT |

### `reprose_codex_subagent`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `codex_session_id` | TEXT NOT NULL |
| `event_id` | TEXT |
| `agent_thread_id` | TEXT |
| `agent_path` | TEXT |
| `kind` | TEXT NOT NULL |
| `occurred_at_ms` | INTEGER |
| `content_hash` | TEXT NOT NULL |
| `model_execution_id` | TEXT |
| `machine_id_hash` | TEXT NOT NULL CHECK (length(machine_id_hash) = 64 AND machine_id_hash = lower(machine_id_hash)) |
| `creator_kind` | TEXT NOT NULL CHECK (creator_kind IN ('model','human','deterministic_tool')) |
| `record_id` | TEXT |
| `source_line` | INTEGER CHECK (source_line IS NULL OR source_line >= 1) |
| `trigger_turn` | TEXT |

### `reprose_codex_token_usage`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `record_id` | TEXT NOT NULL |
| `input_tokens` | INTEGER |
| `cached_input_tokens` | INTEGER |
| `output_tokens` | INTEGER |
| `reasoning_output_tokens` | INTEGER |
| `total_tokens` | INTEGER |
| `rate_limit_primary_used_percent` | REAL |
| `rate_limit_secondary_used_percent` | REAL |
| `content_hash` | TEXT NOT NULL |
| `model_execution_id` | TEXT |
| `machine_id_hash` | TEXT NOT NULL CHECK (length(machine_id_hash) = 64 AND machine_id_hash = lower(machine_id_hash)) |
| `creator_kind` | TEXT NOT NULL CHECK (creator_kind IN ('model','human','deterministic_tool')) |
| `cache_write_input_tokens` | INTEGER |
| `last_input_tokens` | INTEGER |
| `last_cached_input_tokens` | INTEGER |
| `last_cache_write_input_tokens` | INTEGER |
| `last_output_tokens` | INTEGER |
| `last_reasoning_output_tokens` | INTEGER |
| `last_total_tokens` | INTEGER |
| `model_context_window` | INTEGER |

Restricciones de la tabla:

- `UNIQUE (record_id)`

### `reprose_codex_turn`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `codex_session_id` | TEXT NOT NULL |
| `turn_id` | TEXT NOT NULL |
| `model` | TEXT |
| `model_context_window` | INTEGER |
| `collaboration_mode_kind` | TEXT |
| `started_at` | TEXT |
| `completed_at` | TEXT |
| `duration_ms` | INTEGER |
| `time_to_first_token_ms` | INTEGER |
| `turn_state` | TEXT NOT NULL CHECK (turn_state IN ('started', 'completed', 'aborted')) |
| `abort_reason` | TEXT |
| `error` | TEXT |
| `content_hash` | TEXT NOT NULL |
| `model_execution_id` | TEXT |
| `machine_id_hash` | TEXT NOT NULL CHECK (length(machine_id_hash) = 64 AND machine_id_hash = lower(machine_id_hash)) |
| `creator_kind` | TEXT NOT NULL CHECK (creator_kind IN ('model','human','deterministic_tool')) |

Restricciones de la tabla:

- `UNIQUE (codex_session_id, turn_id)`

### `reprose_codex_web_search`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `record_id` | TEXT NOT NULL |
| `call_id` | TEXT |
| `query` | TEXT |
| `action_type` | TEXT |
| `action_url` | TEXT |
| `action_queries` | TEXT |
| `action_pattern` | TEXT |
| `result_count` | INTEGER NOT NULL CHECK (result_count >= 0) |
| `content_hash` | TEXT NOT NULL |
| `model_execution_id` | TEXT |
| `machine_id_hash` | TEXT NOT NULL CHECK (length(machine_id_hash) = 64 AND machine_id_hash = lower(machine_id_hash)) |
| `creator_kind` | TEXT NOT NULL CHECK (creator_kind IN ('model','human','deterministic_tool')) |

### `reprose_codex_web_search_result`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `web_search_id` | TEXT NOT NULL |
| `result_index` | INTEGER NOT NULL CHECK (result_index >= 0) |
| `result_type` | TEXT |
| `ref_id` | TEXT |
| `title` | TEXT |
| `snippet` | TEXT |
| `domain` | TEXT |
| `url` | TEXT |
| `thumbnail_url` | TEXT |
| `content_hash` | TEXT NOT NULL |
| `model_execution_id` | TEXT |
| `machine_id_hash` | TEXT NOT NULL CHECK (length(machine_id_hash) = 64 AND machine_id_hash = lower(machine_id_hash)) |
| `creator_kind` | TEXT NOT NULL CHECK (creator_kind IN ('model','human','deterministic_tool')) |

Restricciones de la tabla:

- `UNIQUE (web_search_id, result_index)`

### `reprose_codex_world_state`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `record_id` | TEXT NOT NULL |
| `trigger_turn` | TEXT |
| `cwd` | TEXT |
| `workspace_roots` | TEXT |
| `approval_policy` | TEXT |
| `approvals_reviewer` | TEXT |
| `sandbox_policy` | TEXT |
| `permission_profile` | TEXT |
| `model` | TEXT |
| `current_date` | TEXT |
| `timezone` | TEXT |
| `is_full` | INTEGER CHECK (is_full IS NULL OR is_full IN (0, 1)) |
| `content_hash` | TEXT NOT NULL |
| `model_execution_id` | TEXT |
| `machine_id_hash` | TEXT NOT NULL CHECK (length(machine_id_hash) = 64 AND machine_id_hash = lower(machine_id_hash)) |
| `creator_kind` | TEXT NOT NULL CHECK (creator_kind IN ('model','human','deterministic_tool')) |

### `reprose_storage_move`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `migration_id` | TEXT NOT NULL |
| `provider` | TEXT NOT NULL CHECK (provider IN ('claude','codex')) |
| `source_table` | TEXT NOT NULL |
| `target_table` | TEXT NOT NULL |
| `moved_rows` | INTEGER NOT NULL CHECK (moved_rows >= 0) |
| `rows_sha256` | TEXT NOT NULL CHECK (length(rows_sha256) = 64) |
| `preview_digest` | TEXT NOT NULL CHECK (length(preview_digest) = 64) |
| `created_at` | TEXT NOT NULL |
| `content_hash` | TEXT NOT NULL |
| `model_execution_id` | TEXT |
| `machine_id_hash` | TEXT NOT NULL CHECK (length(machine_id_hash) = 64) |
| `creator_kind` | TEXT NOT NULL CHECK (creator_kind IN ('model','human','deterministic_tool')) |

Restricciones de la tabla:

- `UNIQUE (migration_id, source_table)`

### `retrospective`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `anchor` | TEXT NOT NULL CHECK (length(trim(anchor)) > 0) |
| `notes` | TEXT NOT NULL CHECK (length(trim(notes)) > 0) |
| `hypotheses` | TEXT NOT NULL |
| `proposed_changes` | TEXT NOT NULL |
| `replaces_retrospective_id` | TEXT |
| `created_at` | TEXT NOT NULL |
| `content_hash` | TEXT NOT NULL |
| `model_execution_id` | TEXT |
| `machine_id_hash` | TEXT NOT NULL CHECK (length(machine_id_hash) = 64) |
| `creator_kind` | TEXT NOT NULL CHECK (creator_kind IN ('human','model','deterministic_tool','service_import')) |

Disparadores:

- `retrospective_append_only` BEFORE UPDATE

### `schema_version`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `schema_version` | INTEGER NOT NULL |
| `migration_id` | TEXT NOT NULL |
| `applied_at` | TEXT NOT NULL |
| `tool_version` | TEXT NOT NULL |
| `manifest_hash` | TEXT |

### `session_goal`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY CHECK (length(trim(id)) > 0) |
| `session_id` | TEXT NOT NULL CHECK (length(trim(session_id)) > 0) |
| `goal_revision_id` | TEXT NOT NULL CHECK (length(trim(goal_revision_id)) > 0) |
| `role` | TEXT NOT NULL CHECK (length(trim(role)) > 0) |
| `attached_at` | TEXT NOT NULL CHECK (length(trim(attached_at)) > 0) |
| `content_hash` | TEXT NOT NULL CHECK (length(content_hash) = 64 AND content_hash = lower(content_hash)) |
| `model_execution_id` | TEXT |
| `machine_id_hash` | TEXT NOT NULL CHECK (length(machine_id_hash) = 64 AND machine_id_hash = lower(machine_id_hash)) |
| `creator_kind` | TEXT NOT NULL CHECK (creator_kind IN ('human','model','deterministic_tool','service_import')) |

Restricciones de la tabla:

- `UNIQUE (session_id, goal_revision_id, role)`

### `session_gotcha`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY CHECK (length(trim(id)) > 0) |
| `session_id` | TEXT NOT NULL CHECK (length(trim(session_id)) > 0) |
| `gotcha_revision_id` | TEXT NOT NULL CHECK (length(trim(gotcha_revision_id)) > 0) |
| `role` | TEXT NOT NULL CHECK (length(trim(role)) > 0) |
| `attached_at` | TEXT NOT NULL CHECK (length(trim(attached_at)) > 0) |
| `content_hash` | TEXT NOT NULL CHECK (length(content_hash) = 64 AND content_hash = lower(content_hash)) |
| `model_execution_id` | TEXT |
| `machine_id_hash` | TEXT NOT NULL CHECK (length(machine_id_hash) = 64 AND machine_id_hash = lower(machine_id_hash)) |
| `creator_kind` | TEXT NOT NULL CHECK (creator_kind IN ('human','model','deterministic_tool','service_import')) |

Restricciones de la tabla:

- `UNIQUE (session_id, gotcha_revision_id, role)`

### `session_learned`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY CHECK (length(trim(id)) > 0) |
| `session_id` | TEXT NOT NULL CHECK (length(trim(session_id)) > 0) |
| `learned_revision_id` | TEXT NOT NULL CHECK (length(trim(learned_revision_id)) > 0) |
| `role` | TEXT NOT NULL CHECK (length(trim(role)) > 0) |
| `attached_at` | TEXT NOT NULL CHECK (length(trim(attached_at)) > 0) |
| `content_hash` | TEXT NOT NULL CHECK (length(content_hash) = 64 AND content_hash = lower(content_hash)) |
| `model_execution_id` | TEXT |
| `machine_id_hash` | TEXT NOT NULL CHECK (length(machine_id_hash) = 64 AND machine_id_hash = lower(machine_id_hash)) |
| `creator_kind` | TEXT NOT NULL CHECK (creator_kind IN ('human','model','deterministic_tool','service_import')) |

Restricciones de la tabla:

- `UNIQUE (session_id, learned_revision_id, role)`

### `session_learning`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY CHECK (length(trim(id)) > 0) |
| `session_id` | TEXT NOT NULL CHECK (length(trim(session_id)) > 0) |
| `learning_revision_id` | TEXT NOT NULL CHECK (length(trim(learning_revision_id)) > 0) |
| `role` | TEXT NOT NULL CHECK (length(trim(role)) > 0) |
| `attached_at` | TEXT NOT NULL CHECK (length(trim(attached_at)) > 0) |
| `content_hash` | TEXT NOT NULL CHECK (length(content_hash) = 64 AND content_hash = lower(content_hash)) |
| `model_execution_id` | TEXT |
| `machine_id_hash` | TEXT NOT NULL CHECK (length(machine_id_hash) = 64 AND machine_id_hash = lower(machine_id_hash)) |
| `creator_kind` | TEXT NOT NULL CHECK (creator_kind IN ('human','model','deterministic_tool','service_import')) |

Restricciones de la tabla:

- `UNIQUE (session_id, learning_revision_id, role)`

### `session_message`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `session_id` | TEXT NOT NULL |
| `turn_id` | TEXT NOT NULL |
| `message_number` | INTEGER NOT NULL CHECK (message_number > 0) |
| `role` | TEXT NOT NULL CHECK (role IN ('user','assistant')) |
| `model_execution_id` | TEXT |
| `created_at` | TEXT NOT NULL |
| `completed_at` | TEXT |
| `message_state` | TEXT NOT NULL CHECK (message_state IN ('streaming','complete','failed')) |
| `terminal_code` | TEXT CHECK ( terminal_code IS NULL OR (length(terminal_code) BETWEEN 1 AND 120) ) |
| `terminal_summary` | TEXT CHECK ( terminal_summary IS NULL OR (length(trim(terminal_summary)) BETWEEN 1 AND 1000) ) |
| `segment_count` | INTEGER NOT NULL DEFAULT 0 CHECK (segment_count >= 0) |
| `last_segment_hash` | TEXT CHECK ( last_segment_hash IS NULL OR length(last_segment_hash) = 64 ) |
| `content_hash` | TEXT NOT NULL |
| `creator_model_execution_id` | TEXT |
| `machine_id_hash` | TEXT NOT NULL CHECK (length(machine_id_hash) = 64) |
| `creator_kind` | TEXT NOT NULL CHECK (creator_kind IN ('human','model','deterministic_tool','service_import')) |

Restricciones de la tabla:

- `CHECK ( (role = 'user' AND model_execution_id IS NULL) OR (role = 'assistant' AND model_execution_id IS NOT NULL) )`
- `CHECK ( (creator_kind = 'model' AND creator_model_execution_id IS NOT NULL) OR (creator_kind != 'model' AND creator_model_execution_id IS NULL) )`
- `CHECK ( (segment_count = 0 AND last_segment_hash IS NULL) OR (segment_count > 0 AND last_segment_hash IS NOT NULL) )`
- `CHECK ( ( message_state = 'streaming' AND completed_at IS NULL AND terminal_code IS NULL AND terminal_summary IS NULL ) OR ( message_state = 'complete' AND completed_at IS NOT NULL AND terminal_code IS NULL AND terminal_summary IS NULL ) OR ( message_state = 'failed' AND completed_at IS NOT NULL AND terminal_summary IS NOT NULL ) )`
- `CHECK (role != 'user' OR message_state IN ('streaming','complete'))`

### `session_message_text_segment`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `message_id` | TEXT NOT NULL |
| `segment_number` | INTEGER NOT NULL CHECK (segment_number BETWEEN 1 AND 65535) |
| `created_at` | TEXT NOT NULL |
| `text` | TEXT NOT NULL CHECK (length(text) BETWEEN 1 AND 16384) |
| `text_sha256` | TEXT NOT NULL CHECK (length(text_sha256) = 64) |
| `previous_hash` | TEXT CHECK (previous_hash IS NULL OR length(previous_hash) = 64) |
| `content_hash` | TEXT NOT NULL CHECK (length(content_hash) = 64) |
| `creator_model_execution_id` | TEXT |
| `machine_id_hash` | TEXT NOT NULL CHECK (length(machine_id_hash) = 64) |
| `creator_kind` | TEXT NOT NULL CHECK (creator_kind IN ('human','model','deterministic_tool','service_import')) |

Restricciones de la tabla:

- `CHECK ( (creator_kind = 'model' AND creator_model_execution_id IS NOT NULL) OR (creator_kind != 'model' AND creator_model_execution_id IS NULL) )`

Disparadores:

- `trg_session_message_segment_chain_insert` BEFORE INSERT
- `trg_session_message_segment_gapless_insert` BEFORE INSERT
- `trg_session_message_segment_no_delete` BEFORE DELETE
- `trg_session_message_segment_no_update` BEFORE UPDATE
- `trg_session_message_segment_open_insert` BEFORE INSERT

### `session_plan`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY CHECK (length(trim(id)) > 0) |
| `session_id` | TEXT NOT NULL CHECK (length(trim(session_id)) > 0) |
| `plan_revision_id` | TEXT NOT NULL CHECK (length(trim(plan_revision_id)) > 0) |
| `role` | TEXT NOT NULL CHECK (length(trim(role)) > 0) |
| `attached_at` | TEXT NOT NULL CHECK (length(trim(attached_at)) > 0) |
| `content_hash` | TEXT NOT NULL CHECK (length(content_hash) = 64 AND content_hash = lower(content_hash)) |
| `model_execution_id` | TEXT |
| `machine_id_hash` | TEXT NOT NULL CHECK (length(machine_id_hash) = 64 AND machine_id_hash = lower(machine_id_hash)) |
| `creator_kind` | TEXT NOT NULL CHECK (creator_kind IN ('human','model','deterministic_tool','service_import')) |

Restricciones de la tabla:

- `UNIQUE (session_id, plan_revision_id, role)`

### `session_request_intents`

| Columna | Tipo y restricciones |
| --- | --- |
| `intent_id` | TEXT PRIMARY KEY |
| `client_request_id` | TEXT UNIQUE |
| `operation` | TEXT NOT NULL CHECK (operation IN ('session/start', 'session/turn')) |
| `request_sha256` | TEXT NOT NULL |
| `daemon_nonce` | TEXT NOT NULL |
| `vendor_runtime_key` | TEXT |
| `child_pid` | INTEGER |
| `created_at` | TEXT NOT NULL |
| `updated_at` | TEXT NOT NULL |

### `session_task`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY CHECK (length(trim(id)) > 0) |
| `session_id` | TEXT NOT NULL CHECK (length(trim(session_id)) > 0) |
| `task_revision_id` | TEXT NOT NULL CHECK (length(trim(task_revision_id)) > 0) |
| `role` | TEXT NOT NULL CHECK (length(trim(role)) > 0) |
| `attached_at` | TEXT NOT NULL CHECK (length(trim(attached_at)) > 0) |
| `content_hash` | TEXT NOT NULL CHECK (length(content_hash) = 64 AND content_hash = lower(content_hash)) |
| `model_execution_id` | TEXT |
| `machine_id_hash` | TEXT NOT NULL CHECK (length(machine_id_hash) = 64 AND machine_id_hash = lower(machine_id_hash)) |
| `creator_kind` | TEXT NOT NULL CHECK (creator_kind IN ('human','model','deterministic_tool','service_import')) |

Restricciones de la tabla:

- `UNIQUE (session_id, task_revision_id, role)`

### `session_turn`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `session_id` | TEXT NOT NULL |
| `turn_number` | INTEGER NOT NULL CHECK (turn_number > 0) |
| `client_request_id` | TEXT NOT NULL CHECK ( length(trim(client_request_id)) BETWEEN 1 AND 200 ) |
| `request_sha256` | TEXT NOT NULL CHECK (length(request_sha256) = 64) |
| `accepted_at` | TEXT NOT NULL |
| `completed_at` | TEXT |
| `turn_state` | TEXT NOT NULL CHECK ( turn_state IN ('running','completed','failed','canceled') ) |
| `terminal_code` | TEXT CHECK ( terminal_code IS NULL OR (length(terminal_code) BETWEEN 1 AND 120) ) |
| `terminal_summary` | TEXT CHECK ( terminal_summary IS NULL OR (length(trim(terminal_summary)) BETWEEN 1 AND 1000) ) |
| `content_hash` | TEXT NOT NULL |
| `creator_model_execution_id` | TEXT |
| `machine_id_hash` | TEXT NOT NULL CHECK (length(machine_id_hash) = 64) |
| `creator_kind` | TEXT NOT NULL CHECK (creator_kind IN ('human','model','deterministic_tool','service_import')) |

Restricciones de la tabla:

- `CHECK ( (creator_kind = 'model' AND creator_model_execution_id IS NOT NULL) OR (creator_kind != 'model' AND creator_model_execution_id IS NULL) )`
- `CHECK ( ( turn_state = 'running' AND completed_at IS NULL AND terminal_code IS NULL AND terminal_summary IS NULL ) OR ( turn_state IN ('completed','failed','canceled') AND completed_at IS NOT NULL AND terminal_summary IS NOT NULL ) )`

### `skill_binding`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `target_type` | TEXT NOT NULL CHECK (target_type IN ('plan', 'task')) |
| `target_id` | TEXT NOT NULL |
| `target_revision_id` | TEXT NOT NULL |
| `skill` | TEXT NOT NULL CHECK (length(trim(skill)) BETWEEN 1 AND 120) |
| `path` | TEXT NOT NULL CHECK ( length(trim(path)) > 0 AND path NOT LIKE '/%' AND path NOT LIKE '%..%' ) |
| `line_start` | INTEGER CHECK (line_start IS NULL OR line_start >= 1) |
| `line_end` | INTEGER CHECK (line_end IS NULL OR line_end >= line_start) |
| `content_sha256` | TEXT NOT NULL CHECK (length(content_sha256) = 64) |
| `reason` | TEXT NOT NULL CHECK (length(trim(reason)) BETWEEN 1 AND 200) |
| `discovery_source` | TEXT |
| `created_at` | TEXT NOT NULL |
| `content_hash` | TEXT NOT NULL |
| `model_execution_id` | TEXT |
| `machine_id_hash` | TEXT NOT NULL CHECK ( length(machine_id_hash) = 64 AND machine_id_hash = lower(machine_id_hash) ) |
| `creator_kind` | TEXT NOT NULL CHECK (creator_kind IN ('model','human','deterministic_tool')) |

Restricciones de la tabla:

- `CHECK ((line_start IS NULL) = (line_end IS NULL))`

### `skill_context_events`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `sync_id` | TEXT NOT NULL |
| `created_at` | TEXT NOT NULL |
| `event_type` | TEXT NOT NULL CHECK (event_type IN ('added', 'updated', 'retired', 'snapshot_applied')) |
| `skill_name` | TEXT |
| `summary` | TEXT NOT NULL |
| `payload_json` | TEXT NOT NULL |
| `content_hash` | TEXT NOT NULL |

### `skill_context_surfaces`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `context_id` | TEXT NOT NULL |
| `host` | TEXT NOT NULL CHECK (host IN ('codex', 'claude')) |
| `surface_relpath` | TEXT NOT NULL |
| `path_kind` | TEXT NOT NULL CHECK (path_kind IN ('link', 'real_directory', 'missing')) |
| `validation_status` | TEXT NOT NULL CHECK ( validation_status IN ('missing', 'correct', 'wrong_target', 'dangling_link', 'real_directory') ) |
| `content_hash` | TEXT NOT NULL |

### `skill_context_syncs`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `created_at` | TEXT NOT NULL |
| `completed_at` | TEXT NOT NULL |
| `status` | TEXT NOT NULL CHECK (status IN ('complete')) |
| `plan_hash` | TEXT NOT NULL |
| `inventory_hash` | TEXT NOT NULL |
| `skill_count` | INTEGER NOT NULL CHECK (skill_count >= 0) |
| `surface_count` | INTEGER NOT NULL CHECK (surface_count >= 0) |
| `hosts_json` | TEXT NOT NULL |
| `is_current` | INTEGER NOT NULL DEFAULT 0 CHECK (is_current IN (0, 1)) |
| `summary` | TEXT NOT NULL |
| `content_hash` | TEXT NOT NULL |

### `skill_contexts`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `sync_id` | TEXT NOT NULL |
| `skill_name` | TEXT NOT NULL |
| `description` | TEXT NOT NULL |
| `skill_md_relpath` | TEXT NOT NULL |
| `skill_sha256` | TEXT NOT NULL |
| `package_sha256` | TEXT NOT NULL |
| `validation_status` | TEXT NOT NULL CHECK (validation_status IN ('valid', 'invalid')) |
| `validation_errors_json` | TEXT NOT NULL |
| `content_hash` | TEXT NOT NULL |

### `source_locks`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `created_at` | TEXT NOT NULL |
| `source_id` | TEXT NOT NULL |
| `authority_tier` | TEXT NOT NULL |
| `url_or_repository` | TEXT NOT NULL |
| `version_or_commit` | TEXT |
| `retrieved_at` | TEXT |
| `content_hash` | TEXT |
| `license` | TEXT |
| `supersedes` | TEXT |
| `summary` | TEXT NOT NULL |
| `body` | TEXT NOT NULL |

### `subagent_packets`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `created_at` | TEXT NOT NULL |
| `target_id` | TEXT |
| `request_id` | TEXT |
| `packet_type` | TEXT NOT NULL |
| `title` | TEXT NOT NULL |
| `summary` | TEXT NOT NULL |
| `body` | TEXT NOT NULL |
| `payload_json` | TEXT NOT NULL |
| `content_hash` | TEXT NOT NULL |

### `task_revision`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `task_id` | TEXT NOT NULL |
| `plan_id` | TEXT NOT NULL |
| `created_at` | TEXT NOT NULL |
| `revision_number` | INTEGER NOT NULL CHECK (revision_number > 0) |
| `title` | TEXT NOT NULL |
| `summary` | TEXT NOT NULL |
| `body` | TEXT NOT NULL |
| `action` | TEXT CHECK (action IS NULL OR action IN ('create','edit','move','read','query','run','delete')) |
| `target` | TEXT |
| `destination` | TEXT |
| `content_hash` | TEXT NOT NULL |
| `previous_hash` | TEXT |
| `model_execution_id` | TEXT |
| `machine_id_hash` | TEXT NOT NULL CHECK (length(machine_id_hash) = 64) |
| `creator_kind` | TEXT NOT NULL CHECK (creator_kind IN ('human','model','deterministic_tool','service_import')) |

Disparadores:

- `trg_task_revision_no_delete` BEFORE DELETE
- `trg_task_revision_no_update` BEFORE UPDATE

### `tasks`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `plan_id` | TEXT NOT NULL |
| `created_at` | TEXT NOT NULL |
| `updated_at` | TEXT NOT NULL |
| `task_order` | INTEGER NOT NULL CHECK (task_order > 0) |
| `task_number` | INTEGER NOT NULL CHECK (task_number > 0) |
| `title` | TEXT NOT NULL |
| `summary` | TEXT NOT NULL |
| `body` | TEXT NOT NULL |
| `action` | TEXT CHECK (action IS NULL OR action IN ('create','edit','move','read','query','run','delete')) |
| `target` | TEXT |
| `destination` | TEXT |
| `file2edit_sha256` | TEXT CHECK (file2edit_sha256 IS NULL OR length(file2edit_sha256) = 64) |
| `file2edit_timestamp` | TEXT |
| `file2move_sha256` | TEXT CHECK (file2move_sha256 IS NULL OR length(file2move_sha256) = 64) |
| `file2move_timestamp` | TEXT |
| `state` | TEXT NOT NULL CHECK (state IN ('ready','completed','abandoned')) |
| `current_revision_id` | TEXT NOT NULL |
| `content_hash` | TEXT NOT NULL |
| `model_execution_id` | TEXT |
| `machine_id_hash` | TEXT NOT NULL CHECK (length(machine_id_hash) = 64) |
| `creator_kind` | TEXT NOT NULL CHECK (creator_kind IN ('human','model','deterministic_tool','service_import')) |
| `abandon_reason` | TEXT |
| `abandoned_by` | TEXT |

Disparadores:

- `trg_task_number_immutable` BEFORE UPDATE OF task_number

### `test_timing`

| Columna | Tipo y restricciones |
| --- | --- |
| `module` | TEXT PRIMARY KEY CHECK (length(trim(module)) BETWEEN 1 AND 256) |
| `last_seconds` | REAL NOT NULL CHECK (last_seconds >= 0) |
| `runs` | INTEGER NOT NULL CHECK (runs >= 1) |
| `measured_at` | TEXT NOT NULL CHECK (length(trim(measured_at)) > 0) |

### `tests`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY CHECK (length(id) = 64 AND id = lower(id) AND id NOT GLOB '*[^0-9a-f]*') |
| `run_id` | TEXT NOT NULL CHECK ( length(run_id) = 22 AND run_id GLOB '[0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9]T[0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9]Z' AND CAST(substr(run_id, 1, 4) AS INTEGER) BETWEEN 1 AND 9999 AND COALESCE(date(substr(run_id, 1, 4) || '-' || substr(run_id, 5, 2) || '-' || substr(run_id, 7, 2)) = substr(run_id, 1, 4) || '-' || substr(run_id, 5, 2) || '-' || substr(run_id, 7, 2), 0) AND CAST(substr(run_id, 10, 2) AS INTEGER) BETWEEN 0 AND 23 AND CAST(substr(run_id, 12, 2) AS INTEGER) BETWEEN 0 AND 59 AND CAST(substr(run_id, 14, 2) AS INTEGER) BETWEEN 0 AND 59 ) |
| `sequence_no` | INTEGER NOT NULL CHECK (sequence_no >= 0) |
| `record_kind` | TEXT NOT NULL CHECK (record_kind IN ('run', 'datum', 'result')) |
| `store_kind` | TEXT NOT NULL CHECK (store_kind IN ('control', 'vector')) |
| `corpus_id` | TEXT |
| `datum_kind` | TEXT NOT NULL CHECK (length(trim(datum_kind)) BETWEEN 1 AND 128) |
| `datum_key` | TEXT NOT NULL CHECK (length(trim(datum_key)) BETWEEN 1 AND 512) |
| `producer` | TEXT NOT NULL CHECK (length(trim(producer)) BETWEEN 1 AND 128) |
| `payload_format` | TEXT NOT NULL CHECK (payload_format IN ('json', 'blob')) |
| `payload_json` | TEXT |
| `payload_blob` | BLOB |
| `content_sha256` | TEXT NOT NULL CHECK ( length(content_sha256) = 64 AND content_sha256 = lower(content_sha256) AND content_sha256 NOT GLOB '*[^0-9a-f]*' ) |
| `created_at` | TEXT NOT NULL CHECK (length(trim(created_at)) > 0) |

Restricciones de la tabla:

- `UNIQUE (run_id, sequence_no)`
- `CHECK ( (store_kind = 'control' AND corpus_id IS NULL) OR (store_kind = 'vector' AND corpus_id IS NOT NULL AND length(trim(corpus_id)) > 0) )`
- `CHECK ( store_kind <> 'vector' OR ( length(corpus_id) BETWEEN 1 AND 64 AND substr(corpus_id, 1, 1) GLOB '[a-z]' AND corpus_id NOT GLOB '*[^a-z0-9_-]*' AND length(datum_kind) BETWEEN 1 AND 64 AND substr(datum_kind, 1, 1) GLOB '[a-z]' AND datum_kind NOT GLOB '*[^a-z0-9_]*' AND length(datum_key) BETWEEN 1 AND 128 AND substr(datum_key, 1, 1) GLOB '[A-Za-z0-9]' AND datum_key NOT GLOB '*[^A-Za-z0-9_.+_-]*' AND length(producer) BETWEEN 1 AND 64 AND substr(producer, 1, 1) GLOB '[a-z]' AND producer NOT GLOB '*[^a-z0-9_.-]*' ) )`
- `CHECK ( store_kind <> 'vector' OR payload_format <> 'blob' OR ( (datum_kind = 'vector_f32le' AND length(payload_blob) >= 4 AND length(payload_blob) % 4 = 0) OR (datum_kind = 'vector_f64le' AND length(payload_blob) >= 8 AND length(payload_blob) % 8 = 0) OR (record_kind = 'result' AND datum_kind = 'result_sha256' AND length(payload_blob) = 32) ) )`
- `CHECK ( (payload_format = 'json' AND payload_json IS NOT NULL AND payload_blob IS NULL AND json_valid(payload_json) AND length(CAST(payload_json AS BLOB)) <= 65536) OR (payload_format = 'blob' AND payload_json IS NULL AND payload_blob IS NOT NULL AND typeof(payload_blob) = 'blob' AND length(payload_blob) <= 1048576) )`
- `CHECK ( (record_kind = 'run' AND sequence_no = 0) OR (record_kind IN ('datum', 'result') AND sequence_no > 0) )`
- `CHECK (id = content_sha256)`
- `STRICT`

### `user_instructions`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `created_at` | TEXT NOT NULL |
| `session_id` | TEXT NOT NULL |
| `seq` | INTEGER NOT NULL |
| `instruction` | TEXT NOT NULL |
| `summary` | TEXT NOT NULL |
| `content_hash` | TEXT NOT NULL |

### `vector_corpora`

| Columna | Tipo y restricciones |
| --- | --- |
| `corpus_id` | TEXT PRIMARY KEY CHECK (length(trim(corpus_id)) > 0) |
| `corpus_type` | TEXT NOT NULL CHECK (corpus_type = 'code') |
| `shard_path` | TEXT NOT NULL CHECK (length(trim(shard_path)) > 0) |
| `model_identity` | TEXT |
| `model_revision` | TEXT |
| `index_state` | TEXT NOT NULL DEFAULT 'empty' CHECK (index_state IN ('empty','building','ready')) |
| `funnel_pid` | INTEGER |
| `funnel_started_at` | TEXT |
| `updated_at` | TEXT NOT NULL CHECK (length(trim(updated_at)) > 0) |

### `verification_code_audit_findings`

| Columna | Tipo y restricciones |
| --- | --- |
| `run_id` | TEXT NOT NULL CHECK (length(trim(run_id)) > 0) |
| `finding_id` | TEXT NOT NULL CHECK (length(finding_id) = 64 AND finding_id = lower(finding_id)) |
| `finding_type` | TEXT NOT NULL CHECK (length(trim(finding_type)) > 0) |
| `severity` | TEXT NOT NULL CHECK (severity IN ('MUST','SHOULD')) |
| `path` | TEXT NOT NULL |
| `line_number` | INTEGER CHECK (line_number IS NULL OR line_number >= 1) |
| `observed_value` | TEXT |
| `limit_value` | TEXT |
| `message` | TEXT NOT NULL CHECK (length(trim(message)) > 0) |
| `content_identity` | TEXT NOT NULL CHECK (length(content_identity) = 64) |
| `created_at` | TEXT NOT NULL CHECK (length(trim(created_at)) > 0) |

Restricciones de la tabla:

- `PRIMARY KEY (run_id, finding_id)`

### `verification_code_audit_runs`

| Columna | Tipo y restricciones |
| --- | --- |
| `run_id` | TEXT PRIMARY KEY CHECK (length(trim(run_id)) > 0) |
| `state` | TEXT NOT NULL CHECK (state IN ('running','complete','incomplete','interrupted')) |
| `lease_token` | TEXT NOT NULL CHECK (length(trim(lease_token)) > 0) |
| `scope_json` | TEXT NOT NULL CHECK (length(scope_json) > 1) |
| `inventory_revision` | INTEGER |
| `files_total` | INTEGER NOT NULL DEFAULT 0 CHECK (files_total >= 0) |
| `files_checked` | INTEGER NOT NULL DEFAULT 0 CHECK (files_checked >= 0) |
| `must_count` | INTEGER NOT NULL DEFAULT 0 CHECK (must_count >= 0) |
| `should_count` | INTEGER NOT NULL DEFAULT 0 CHECK (should_count >= 0) |
| `started_at` | TEXT NOT NULL CHECK (length(trim(started_at)) > 0) |
| `heartbeat_at` | TEXT NOT NULL CHECK (length(trim(heartbeat_at)) > 0) |
| `completed_at` | TEXT |
| `failure_code` | TEXT |
| `failure_message` | TEXT |

Restricciones de la tabla:

- `CHECK ( (state = 'running' AND completed_at IS NULL AND failure_code IS NULL) OR (state = 'complete' AND completed_at IS NOT NULL AND failure_code IS NULL) OR (state IN ('incomplete','interrupted') AND completed_at IS NOT NULL AND failure_code IS NOT NULL) )`

### `verification_code_audit_state`

| Columna | Tipo y restricciones |
| --- | --- |
| `state_id` | INTEGER PRIMARY KEY CHECK (state_id = 1) |
| `active_run_id` | TEXT |
| `lease_token` | TEXT |
| `heartbeat_at` | TEXT |
| `last_complete_run_id` | TEXT |
| `last_complete_at` | TEXT |

Restricciones de la tabla:

- `CHECK ( (active_run_id IS NULL AND lease_token IS NULL AND heartbeat_at IS NULL) OR (active_run_id IS NOT NULL AND lease_token IS NOT NULL AND heartbeat_at IS NOT NULL) )`

### `verification_code_directories`

| Columna | Tipo y restricciones |
| --- | --- |
| `directory_id` | INTEGER PRIMARY KEY CHECK (directory_id > 0) |
| `parent_directory_id` | INTEGER |
| `path` | TEXT NOT NULL |
| `path_casefold` | TEXT NOT NULL |
| `name` | TEXT NOT NULL |
| `name_casefold` | TEXT NOT NULL |
| `updated_at` | TEXT NOT NULL CHECK (length(trim(updated_at)) > 0) |

Restricciones de la tabla:

- `CHECK ( (directory_id = 1 AND parent_directory_id IS NULL AND path = '' AND path_casefold = '' AND name = '' AND name_casefold = '') OR (directory_id > 1 AND parent_directory_id > 0 AND path <> '' AND path_casefold <> '' AND name <> '' AND name_casefold <> '') )`

### `verification_code_directory_history`

| Columna | Tipo y restricciones |
| --- | --- |
| `directory_history_id` | INTEGER PRIMARY KEY CHECK (directory_history_id > 0) |
| `former_directory_id` | INTEGER NOT NULL CHECK (former_directory_id > 0) |
| `change_kind` | TEXT NOT NULL CHECK (change_kind IN ('rename','move','move_and_rename','deleted')) |
| `old_path` | TEXT NOT NULL |
| `new_path` | TEXT |
| `changed_at` | TEXT NOT NULL CHECK (length(trim(changed_at)) > 0) |

Restricciones de la tabla:

- `CHECK ((change_kind = 'deleted' AND new_path IS NULL) OR (change_kind <> 'deleted' AND new_path IS NOT NULL))`

### `verification_code_file_history`

| Columna | Tipo y restricciones |
| --- | --- |
| `file_history_id` | INTEGER PRIMARY KEY CHECK (file_history_id > 0) |
| `former_file_id` | INTEGER NOT NULL CHECK (former_file_id > 0) |
| `change_kind` | TEXT NOT NULL CHECK (change_kind IN ('content','deleted')) |
| `path` | TEXT NOT NULL |
| `filename` | TEXT NOT NULL CHECK (length(filename) > 0) |
| `total_line_count` | INTEGER NOT NULL CHECK (total_line_count >= 0) |
| `comment_docstring_line_count` | INTEGER NOT NULL CHECK ( comment_docstring_line_count >= 0 AND comment_docstring_line_count <= total_line_count ) |
| `code_line_count` | INTEGER NOT NULL CHECK (code_line_count >= 0 AND code_line_count <= total_line_count) |
| `content_sha256` | TEXT NOT NULL CHECK (length(content_sha256) = 64 AND content_sha256 = lower(content_sha256)) |
| `last_checked` | TEXT NOT NULL CHECK (length(trim(last_checked)) > 0) |
| `archived_at` | TEXT NOT NULL CHECK (length(trim(archived_at)) > 0) |
| `blank_line_count` | INTEGER NOT NULL DEFAULT 0 CHECK ( blank_line_count >= 0 AND blank_line_count <= total_line_count ) |
| `longest_line_characters` | INTEGER NOT NULL DEFAULT 0 CHECK (longest_line_characters >= 0) |
| `token_count` | INTEGER NOT NULL DEFAULT 0 CHECK (token_count >= 0) |

### `verification_code_file_location_history`

| Columna | Tipo y restricciones |
| --- | --- |
| `file_location_history_id` | INTEGER PRIMARY KEY CHECK (file_location_history_id > 0) |
| `former_file_id` | INTEGER NOT NULL CHECK (former_file_id > 0) |
| `change_kind` | TEXT NOT NULL CHECK ( change_kind IN ('rename','move','move_and_rename','directory_rename','directory_move') ) |
| `old_path` | TEXT NOT NULL |
| `old_filename` | TEXT NOT NULL CHECK (length(old_filename) > 0) |
| `new_path` | TEXT NOT NULL |
| `new_filename` | TEXT NOT NULL CHECK (length(new_filename) > 0) |
| `changed_at` | TEXT NOT NULL CHECK (length(trim(changed_at)) > 0) |

### `verification_code_filename_reviews`

| Columna | Tipo y restricciones |
| --- | --- |
| `path` | TEXT NOT NULL |
| `content_sha256` | TEXT NOT NULL CHECK (length(content_sha256) = 64) |
| `model_id` | TEXT NOT NULL CHECK (length(trim(model_id)) > 0) |
| `review_contract_sha256` | TEXT NOT NULL CHECK (length(review_contract_sha256) = 64) |
| `purpose_label` | TEXT NOT NULL CHECK (length(purpose_label) <= 64) |
| `proposed_filename` | TEXT NOT NULL CHECK (length(proposed_filename) <= 255) |
| `filename_verdict` | TEXT NOT NULL CHECK (filename_verdict IN ('aligned','mismatch','uncertain')) |
| `bounded_reason` | TEXT NOT NULL CHECK (length(bounded_reason) <= 1000) |
| `attempt_count` | INTEGER NOT NULL CHECK (attempt_count BETWEEN 0 AND 3) |
| `reviewed_at` | TEXT NOT NULL CHECK (length(trim(reviewed_at)) > 0) |

Restricciones de la tabla:

- `PRIMARY KEY (path, content_sha256, model_id, review_contract_sha256)`

### `verification_code_files`

| Columna | Tipo y restricciones |
| --- | --- |
| `file_id` | INTEGER PRIMARY KEY CHECK (file_id > 0) |
| `directory_id` | INTEGER NOT NULL CHECK (directory_id > 0) |
| `filename` | TEXT NOT NULL CHECK (length(filename) > 0) |
| `filename_casefold` | TEXT NOT NULL CHECK (length(filename_casefold) > 0) |
| `total_line_count` | INTEGER NOT NULL CHECK (total_line_count >= 0) |
| `comment_docstring_line_count` | INTEGER NOT NULL CHECK ( comment_docstring_line_count >= 0 AND comment_docstring_line_count <= total_line_count ) |
| `code_line_count` | INTEGER NOT NULL CHECK (code_line_count >= 0 AND code_line_count <= total_line_count) |
| `content_sha256` | TEXT NOT NULL CHECK (length(content_sha256) = 64 AND content_sha256 = lower(content_sha256)) |
| `last_checked` | TEXT NOT NULL CHECK (length(trim(last_checked)) > 0) |
| `blank_line_count` | INTEGER NOT NULL DEFAULT 0 CHECK ( blank_line_count >= 0 AND blank_line_count <= total_line_count ) |
| `longest_line_characters` | INTEGER NOT NULL DEFAULT 0 CHECK (longest_line_characters >= 0) |
| `token_count` | INTEGER NOT NULL DEFAULT 0 CHECK (token_count >= 0) |

### `verification_code_inventory_state`

| Columna | Tipo y restricciones |
| --- | --- |
| `state_id` | INTEGER PRIMARY KEY CHECK (state_id = 1) |
| `inventory_revision` | INTEGER NOT NULL DEFAULT 0 CHECK (inventory_revision >= 0) |
| `updated_at` | TEXT NOT NULL CHECK (length(trim(updated_at)) > 0) |
| `highest_file_id` | INTEGER NOT NULL DEFAULT 0 CHECK (highest_file_id >= 0) |

### `verification_code_lint_record`

| Columna | Tipo y restricciones |
| --- | --- |
| `path` | TEXT PRIMARY KEY CHECK (length(trim(path)) > 0) |
| `content_sha256` | TEXT NOT NULL CHECK (length(content_sha256) = 64 AND content_sha256 = lower(content_sha256)) |
| `finding_count` | INTEGER NOT NULL CHECK (finding_count >= 0) |
| `checked_at` | TEXT NOT NULL CHECK (length(trim(checked_at)) > 0) |

### `verification_code_token_metrics`

| Columna | Tipo y restricciones |
| --- | --- |
| `run_id` | TEXT NOT NULL CHECK (length(trim(run_id)) > 0) |
| `path` | TEXT NOT NULL |
| `content_sha256` | TEXT NOT NULL CHECK (length(content_sha256) = 64) |
| `token_count` | INTEGER NOT NULL CHECK (token_count >= 0) |
| `tokenizer_sha256` | TEXT NOT NULL CHECK (length(tokenizer_sha256) = 64) |

Restricciones de la tabla:

- `PRIMARY KEY (run_id, path)`

### `verification_events`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `created_at` | TEXT NOT NULL |
| `task_id` | TEXT |
| `proof_id` | TEXT |
| `conclusion` | TEXT NOT NULL |
| `evidence_locations_json` | TEXT NOT NULL |
| `findings_json` | TEXT NOT NULL |
| `remedies_json` | TEXT NOT NULL |
| `severity` | TEXT |
| `scope_label` | TEXT |
| `actionability` | TEXT |
| `summary` | TEXT NOT NULL |
| `body` | TEXT NOT NULL |
| `artifact_ids_json` | TEXT |
| `content_hash` | TEXT NOT NULL |

### `work_allocation`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `work_path` | TEXT NOT NULL UNIQUE |
| `words` | TEXT NOT NULL |
| `created_at` | TEXT NOT NULL |
| `model_execution_id` | TEXT |
| `machine_id_hash` | TEXT NOT NULL CHECK (length(machine_id_hash) = 64) |
| `creator_kind` | TEXT NOT NULL CHECK (creator_kind IN ('human','model','deterministic_tool','service_import')) |


<a id="declared-references-182"></a>

### Referencias declaradas (182)

Pares de referencias que exige el análisis de integridad. Las claves foráneas están desactivadas; estas relaciones las comprueba `verify database check`, no SQLite.

| Tabla hija | Columna | Tabla padre | Columna |
| --- | --- | --- | --- |
| `annotation_notes` | `model_execution_id` | `model_execution` | `id` |
| `annotation_notes` | `replaces_annotation_notes_id` | `annotation_notes` | `id` |
| `approval_requests` | `session_id` | `kaizen_agent_sessions` | `id` |
| `blocker` | `model_execution_id` | `model_execution` | `id` |
| `blocker` | `task_revision_id` | `task_revision` | `id` |
| `blocker_evaluation` | `blocker_event_id` | `blocker_event` | `id` |
| `blocker_evaluation` | `blocker_id` | `blocker` | `id` |
| `blocker_evaluation` | `model_execution_id` | `model_execution` | `id` |
| `blocker_evaluation` | `previous_evaluation_id` | `blocker_evaluation` | `id` |
| `blocker_evaluation` | `task_revision_id` | `task_revision` | `id` |
| `blocker_event` | `blocker_id` | `blocker` | `id` |
| `blocker_event` | `model_execution_id` | `model_execution` | `id` |
| `blocker_resolution_evaluation` | `evaluation_id` | `blocker_evaluation` | `id` |
| `blocker_resolution_evaluation` | `resolution_event_id` | `blocker_event` | `id` |
| `bootstrap_section` | `sync_id` | `bootstrap_sync` | `sync_id` |
| `claude_session_attachment` | `record_id` | `claude_session_record` | `id` |
| `claude_session_compaction` | `record_id` | `claude_session_record` | `id` |
| `claude_session_file_history` | `claude_session_id` | `claude_agent_sessions` | `id` |
| `claude_session_queue_event` | `claude_session_id` | `claude_agent_sessions` | `id` |
| `claude_session_record` | `claude_session_id` | `claude_agent_sessions` | `id` |
| `claude_session_record` | `import_attempt_id` | `import_attempt` | `id` |
| `claude_session_record_part` | `record_id` | `claude_session_record` | `id` |
| `claude_session_subagent` | `claude_session_id` | `claude_agent_sessions` | `id` |
| `claude_session_subagent_output` | `subagent_id` | `claude_session_subagent` | `id` |
| `claude_session_token_iteration` | `token_usage_id` | `claude_session_token_usage` | `id` |
| `claude_session_token_usage` | `record_id` | `claude_session_record` | `id` |
| `codex_session_compaction` | `record_id` | `codex_session_record` | `id` |
| `codex_session_compaction_message` | `compaction_id` | `codex_session_compaction` | `id` |
| `codex_session_patch` | `record_id` | `codex_session_record` | `id` |
| `codex_session_record` | `codex_session_id` | `codex_agent_sessions` | `id` |
| `codex_session_record` | `import_attempt_id` | `import_attempt` | `id` |
| `codex_session_record_part` | `record_id` | `codex_session_record` | `id` |
| `codex_session_subagent` | `codex_session_id` | `codex_agent_sessions` | `id` |
| `codex_session_subagent` | `record_id` | `codex_session_record` | `id` |
| `codex_session_token_usage` | `record_id` | `codex_session_record` | `id` |
| `codex_session_turn` | `codex_session_id` | `codex_agent_sessions` | `id` |
| `codex_session_web_search` | `record_id` | `codex_session_record` | `id` |
| `codex_session_web_search_result` | `web_search_id` | `codex_session_web_search` | `id` |
| `codex_session_world_state` | `record_id` | `codex_session_record` | `id` |
| `content_operation_reconciliation` | `model_execution_id` | `model_execution` | `id` |
| `content_operation_reconciliation` | `receipt_id` | `operation_receipt` | `request_id` |
| `content_store` | `lineage_store_id` | `content_store` | `id` |
| `content_store` | `model_execution_id` | `model_execution` | `id` |
| `content_store_object` | `content_store_id` | `content_store` | `id` |
| `content_store_object` | `model_execution_id` | `model_execution` | `id` |
| `content_store_object` | `receipt_id` | `operation_receipt` | `request_id` |
| `doctrine_document` | `published_revision_id` | `doctrine_document_revision` | `id` |
| `doctrine_document_revision` | `document_id` | `doctrine_document` | `id` |
| `doctrine_document_revision` | `previous_revision_id` | `doctrine_document_revision` | `id` |
| `doctrine_draft_request` | `entity_id` | `doctrine_entity` | `id` |
| `doctrine_draft_request` | `revision_id` | `doctrine_revision` | `id` |
| `doctrine_entity` | `draft_revision_id` | `doctrine_revision` | `id` |
| `doctrine_entity` | `published_revision_id` | `doctrine_revision` | `id` |
| `doctrine_import_origin` | `revision_id` | `doctrine_revision` | `id` |
| `doctrine_membership` | `document_revision_id` | `doctrine_document_revision` | `id` |
| `doctrine_membership` | `entity_id` | `doctrine_entity` | `id` |
| `doctrine_membership` | `item_revision_id` | `doctrine_revision` | `id` |
| `doctrine_publication_event` | `request_id` | `doctrine_publication` | `request_id` |
| `doctrine_reference` | `owner_revision_id` | `doctrine_revision` | `id` |
| `doctrine_reference` | `target_entity_id` | `doctrine_entity` | `id` |
| `doctrine_reference` | `target_revision_id` | `doctrine_revision` | `id` |
| `doctrine_revision` | `entity_id` | `doctrine_entity` | `id` |
| `doctrine_revision` | `previous_revision_id` | `doctrine_revision` | `id` |
| `doctrine_sync_item` | `request_id` | `doctrine_sync_source` | `request_id` |
| `doctrine_sync_item` | `revision_id` | `doctrine_revision` | `id` |
| `eval_runs` | `eval_case_id` | `eval_cases` | `id` |
| `generative_run_routes` | `run_id` | `generative_runs` | `id` |
| `generative_runs` | `workflow_artifact_id` | `artifacts` | `id` |
| `goal_revision` | `goal_id` | `goals` | `id` |
| `goal_revision` | `model_execution_id` | `model_execution` | `id` |
| `goals` | `model_execution_id` | `model_execution` | `id` |
| `gotcha` | `fix_plan_id` | `plans` | `id` |
| `gotcha` | `source_learned_id` | `learned` | `id` |
| `gotcha_revision` | `gotcha_id` | `gotcha` | `id` |
| `irl_observation` | `model_execution_id` | `model_execution` | `id` |
| `irl_observation` | `prediction_id` | `irl_prediction` | `id` |
| `irl_prediction` | `model_execution_id` | `model_execution` | `id` |
| `irl_prediction_impact` | `prediction_id` | `irl_prediction` | `id` |
| `learned` | `source_learning_id` | `learning` | `id` |
| `learned_revision` | `learned_id` | `learned` | `id` |
| `learning_revision` | `learning_id` | `learning` | `id` |
| `model` | `model_host_id` | `model_host` | `id` |
| `model_execution` | `creator_model_execution_id` | `model_execution` | `id` |
| `model_execution` | `model_id` | `model` | `id` |
| `model_execution` | `parent_model_execution_id` | `model_execution` | `id` |
| `model_execution` | `session_id` | `kaizen_agent_sessions` | `id` |
| `model_execution` | `terminal_message_id` | `session_message` | `id` |
| `model_execution` | `turn_id` | `session_turn` | `id` |
| `operation_receipt` | `content_store_id` | `content_store` | `id` |
| `operation_receipt` | `created_model_execution_id` | `model_execution` | `id` |
| `operation_receipt` | `model_execution_id` | `model_execution` | `id` |
| `operation_receipt` | `object_id` | `content_store_object` | `id` |
| `operation_receipt` | `session_id` | `kaizen_agent_sessions` | `id` |
| `operation_receipt` | `turn_id` | `session_turn` | `id` |
| `plan_qa` | `answered_at_revision_id` | `question_anchor_revision` | `id` |
| `plan_qa` | `answered_turn_id` | `session_turn` | `id` |
| `plan_qa` | `asked_at_revision_id` | `question_anchor_revision` | `id` |
| `plan_qa` | `model_execution_id` | `model_execution` | `id` |
| `plan_qa` | `record_id` | `question_anchor` | `id` |
| `plan_request_file` | `plan_id` | `plans` | `id` |
| `plan_revision` | `model_execution_id` | `model_execution` | `id` |
| `plan_revision` | `plan_id` | `plans` | `id` |
| `plans` | `model_execution_id` | `model_execution` | `id` |
| `program_checkpoint` | `model_execution_id` | `model_execution` | `id` |
| `program_checkpoint` | `program_id` | `programs` | `id` |
| `program_member` | `plan_id` | `plans` | `id` |
| `program_member` | `plan_revision_id` | `plan_revision` | `id` |
| `program_member` | `program_revision_id` | `program_revision` | `id` |
| `program_revision` | `model_execution_id` | `model_execution` | `id` |
| `program_revision` | `program_id` | `programs` | `id` |
| `programs` | `model_execution_id` | `model_execution` | `id` |
| `provider_session_member` | `claude_session_id` | `reprose_claude_source` | `id` |
| `provider_session_member` | `codex_session_id` | `reprose_codex_source` | `id` |
| `provider_session_member` | `group_id` | `provider_session_group` | `id` |
| `reprose_claude_attachment` | `record_id` | `reprose_claude_record` | `id` |
| `reprose_claude_compaction` | `record_id` | `reprose_claude_record` | `id` |
| `reprose_claude_file_history` | `claude_session_id` | `reprose_claude_source` | `id` |
| `reprose_claude_queue_event` | `claude_session_id` | `reprose_claude_source` | `id` |
| `reprose_claude_record` | `claude_session_id` | `reprose_claude_source` | `id` |
| `reprose_claude_record` | `import_attempt_id` | `import_attempt` | `id` |
| `reprose_claude_record_part` | `record_id` | `reprose_claude_record` | `id` |
| `reprose_claude_subagent` | `claude_session_id` | `reprose_claude_source` | `id` |
| `reprose_claude_subagent_output` | `subagent_id` | `reprose_claude_subagent` | `id` |
| `reprose_claude_token_iteration` | `token_usage_id` | `reprose_claude_token_usage` | `id` |
| `reprose_claude_token_usage` | `record_id` | `reprose_claude_record` | `id` |
| `reprose_codex_compaction` | `record_id` | `reprose_codex_record` | `id` |
| `reprose_codex_compaction_message` | `compaction_id` | `reprose_codex_compaction` | `id` |
| `reprose_codex_patch` | `record_id` | `reprose_codex_record` | `id` |
| `reprose_codex_record` | `codex_session_id` | `reprose_codex_source` | `id` |
| `reprose_codex_record` | `import_attempt_id` | `import_attempt` | `id` |
| `reprose_codex_record_part` | `record_id` | `reprose_codex_record` | `id` |
| `reprose_codex_subagent` | `codex_session_id` | `reprose_codex_source` | `id` |
| `reprose_codex_subagent` | `record_id` | `reprose_codex_record` | `id` |
| `reprose_codex_token_usage` | `record_id` | `reprose_codex_record` | `id` |
| `reprose_codex_turn` | `codex_session_id` | `reprose_codex_source` | `id` |
| `reprose_codex_web_search` | `record_id` | `reprose_codex_record` | `id` |
| `reprose_codex_web_search_result` | `web_search_id` | `reprose_codex_web_search` | `id` |
| `reprose_codex_world_state` | `record_id` | `reprose_codex_record` | `id` |
| `retrospective` | `model_execution_id` | `model_execution` | `id` |
| `retrospective` | `replaces_retrospective_id` | `retrospective` | `id` |
| `session_goal` | `goal_revision_id` | `goal_revision` | `id` |
| `session_goal` | `model_execution_id` | `model_execution` | `id` |
| `session_goal` | `session_id` | `kaizen_agent_sessions` | `id` |
| `session_gotcha` | `gotcha_revision_id` | `gotcha_revision` | `id` |
| `session_gotcha` | `model_execution_id` | `model_execution` | `id` |
| `session_gotcha` | `session_id` | `kaizen_agent_sessions` | `id` |
| `session_learned` | `learned_revision_id` | `learned_revision` | `id` |
| `session_learned` | `model_execution_id` | `model_execution` | `id` |
| `session_learned` | `session_id` | `kaizen_agent_sessions` | `id` |
| `session_learning` | `learning_revision_id` | `learning_revision` | `id` |
| `session_learning` | `model_execution_id` | `model_execution` | `id` |
| `session_learning` | `session_id` | `kaizen_agent_sessions` | `id` |
| `session_message` | `creator_model_execution_id` | `model_execution` | `id` |
| `session_message` | `model_execution_id` | `model_execution` | `id` |
| `session_message` | `session_id` | `kaizen_agent_sessions` | `id` |
| `session_message` | `turn_id` | `session_turn` | `id` |
| `session_message_text_segment` | `creator_model_execution_id` | `model_execution` | `id` |
| `session_message_text_segment` | `message_id` | `session_message` | `id` |
| `session_plan` | `model_execution_id` | `model_execution` | `id` |
| `session_plan` | `plan_revision_id` | `plan_revision` | `id` |
| `session_plan` | `session_id` | `kaizen_agent_sessions` | `id` |
| `session_task` | `model_execution_id` | `model_execution` | `id` |
| `session_task` | `session_id` | `kaizen_agent_sessions` | `id` |
| `session_task` | `task_revision_id` | `task_revision` | `id` |
| `session_turn` | `client_request_id` | `operation_receipt` | `request_id` |
| `session_turn` | `creator_model_execution_id` | `model_execution` | `id` |
| `session_turn` | `session_id` | `kaizen_agent_sessions` | `id` |
| `skill_context_events` | `sync_id` | `skill_context_syncs` | `id` |
| `skill_context_surfaces` | `context_id` | `skill_contexts` | `id` |
| `skill_contexts` | `sync_id` | `skill_context_syncs` | `id` |
| `subagent_packets` | `request_id` | `subagent_packets` | `id` |
| `task_revision` | `model_execution_id` | `model_execution` | `id` |
| `task_revision` | `plan_id` | `plans` | `id` |
| `task_revision` | `task_id` | `tasks` | `id` |
| `tasks` | `model_execution_id` | `model_execution` | `id` |
| `tasks` | `plan_id` | `plans` | `id` |
| `user_instructions` | `session_id` | `kaizen_agent_sessions` | `id` |
| `verification_code_audit_findings` | `run_id` | `verification_code_audit_runs` | `run_id` |
| `verification_code_directories` | `parent_directory_id` | `verification_code_directories` | `directory_id` |
| `verification_code_files` | `directory_id` | `verification_code_directories` | `directory_id` |
| `verification_code_token_metrics` | `run_id` | `verification_code_audit_runs` | `run_id` |
| `work_allocation` | `model_execution_id` | `model_execution` | `id` |

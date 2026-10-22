<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
> Traducción de consulta al español sudamericano. El documento original y las instrucciones vigentes conservan su autoridad; esta copia no constituye una fuente ejecutable de gobernanza.
>
> Fuente: [docs/DB_SCHEMA_VECTOR.md](../../DB_SCHEMA_VECTOR.md) · SHA-256: `d4548395ef9500c04aea12202821567bdaf56efaed5f978b65f3e1f2c72d065b` · [Índice en español](INDEX.md)

<a id="kaizen-vector-shard-schema"></a>

# Esquema de los fragmentos vectoriales de Kaizen

Todas las tablas que declara un fragmento vectorial, proyectadas a partir del DDL que ejecuta el embudo. Las páginas de `docs/CLI/` documentan lo que acepta la CLI; este documento describe lo que almacena. Una edición manual constituye un defecto.

La proyección parte de las declaraciones, nunca de una base de datos en uso: leer el esquema de la base de datos de una máquina documentaría esa máquina en lugar del motor.

Un fragmento solo contiene datos derivados. Nada de lo que contiene es una fuente de registro autoritativa: se puede eliminar y reconstruir desde el almacén de control y el árbol de trabajo, por lo que no está regido por una versión de esquema ni un identificador de migración.

Se declara un único tipo de corpus: `code`. El registro no admite otros, y `shard_ddl` no devuelve un esquema para ningún otro.

El almacén de control se documenta en `docs/DB_SCHEMA_KAIZEN.md`.


<a id="code-vector-shard"></a>

## Fragmento de vectores de código

Se ubica donde indique `shard_path` en la fila del corpus, resuelto con respecto a la raíz de la herramienta; el valor predeterminado inicial es `db/vectors/`. Hay un fragmento por corpus de código, abierto exclusivamente por el proceso del embudo vectorial (KAI-323), y solo contiene datos vectoriales derivados y reconstruibles (KAI-314).

Tablas: 13.

Se vectorizan dos alcances: el archivo completo y el bloque sintáctico. Un bloque es una función, una clase o una secuencia de sentencias a nivel de módulo; su identidad reside en `code_vector_chunks`, porque el inventario de control registra archivos, no sus bloques internos. Los bloques cubren el archivo por completo, por lo que ninguna línea queda fuera de todos ellos.

La generación de producción escribe vectores consultables de archivos completos y bloques sintácticos en las tablas de contenido mediante la operación tipada `build_commit`, con comprobaciones de inventario y concesión. `code_vector_test_embeds` contiene representaciones vectoriales de prueba separadas, identificadas por perfil, alcance, ruta y rango de líneas; no es el almacén de búsqueda de producción.

### `code_vector_build_control`

| Columna | Tipo y restricciones |
| --- | --- |
| `control_id` | INTEGER PRIMARY KEY CHECK (control_id = 1) |
| `state` | TEXT NOT NULL DEFAULT 'idle' CHECK ( state IN ('idle','building','validating','awaiting_promotion','promoting','smoke_testing', 'cleaning','rolling_back','interrupted','failed') ) |
| `file_profile_key` | INTEGER |
| `chunk_profile_key` | INTEGER |
| `fenced_inventory_revision` | INTEGER CHECK (fenced_inventory_revision >= 0) |
| `lease_token` | TEXT |
| `started_at` | TEXT |
| `heartbeat_at` | TEXT |
| `lease_expires_at` | TEXT |
| `last_error_code` | TEXT |
| `updated_at` | TEXT NOT NULL CHECK (length(trim(updated_at)) > 0) |

Restricciones de la tabla:

- `CHECK ( (state = 'idle' AND file_profile_key IS NULL AND chunk_profile_key IS NULL AND fenced_inventory_revision IS NULL AND lease_token IS NULL AND started_at IS NULL AND heartbeat_at IS NULL AND lease_expires_at IS NULL AND last_error_code IS NULL) OR (state IN ('building','validating','awaiting_promotion','promoting','smoke_testing','cleaning','rolling_back') AND (file_profile_key IS NOT NULL OR chunk_profile_key IS NOT NULL) AND fenced_inventory_revision IS NOT NULL AND lease_token IS NOT NULL AND started_at IS NOT NULL AND heartbeat_at IS NOT NULL AND lease_expires_at IS NOT NULL) OR (state IN ('interrupted','failed') AND lease_token IS NULL AND heartbeat_at IS NULL AND lease_expires_at IS NULL) )`

### `code_vector_capacity_projection`

| Columna | Tipo y restricciones |
| --- | --- |
| `storage_layout_id` | TEXT PRIMARY KEY CHECK (length(trim(storage_layout_id)) > 0) |
| `file_profile_key` | INTEGER |
| `chunk_profile_key` | INTEGER |
| `inventory_revision` | INTEGER NOT NULL CHECK (inventory_revision >= 0) |
| `projection_sha256` | TEXT NOT NULL CHECK (length(projection_sha256) = 64 AND projection_sha256 = lower(projection_sha256)) |
| `audited_file_count` | INTEGER NOT NULL CHECK (audited_file_count >= 0) |
| `eligible_file_vector_count` | INTEGER NOT NULL CHECK (eligible_file_vector_count >= 0) |
| `eligible_chunk_vector_count` | INTEGER NOT NULL CHECK (eligible_chunk_vector_count >= 0) |
| `eligible_vector_count` | INTEGER NOT NULL CHECK ( eligible_vector_count = eligible_file_vector_count + eligible_chunk_vector_count ) |
| `committed_target_vector_count` | INTEGER NOT NULL CHECK ( committed_target_vector_count >= 0 AND committed_target_vector_count <= eligible_vector_count ) |
| `remaining_vector_count` | INTEGER NOT NULL CHECK ( remaining_vector_count = eligible_vector_count - committed_target_vector_count ) |
| `effective_bytes_per_vector` | INTEGER NOT NULL CHECK (effective_bytes_per_vector >= 1) |
| `projected_persistent_bytes` | INTEGER NOT NULL CHECK ( projected_persistent_bytes = eligible_vector_count * effective_bytes_per_vector ) |
| `projected_remaining_payload_bytes` | INTEGER NOT NULL CHECK ( projected_remaining_payload_bytes = remaining_vector_count * effective_bytes_per_vector ) |
| `reusable_page_bytes` | INTEGER NOT NULL CHECK (reusable_page_bytes >= 0) |
| `projected_filesystem_growth_bytes` | INTEGER NOT NULL CHECK (projected_filesystem_growth_bytes >= 0) |
| `peak_transient_bytes` | INTEGER NOT NULL CHECK (peak_transient_bytes >= 0) |
| `required_free_bytes` | INTEGER NOT NULL CHECK ( required_free_bytes = projected_filesystem_growth_bytes + peak_transient_bytes ) |
| `available_free_bytes` | INTEGER NOT NULL CHECK (available_free_bytes >= 0) |
| `projected_remaining_bytes` | INTEGER NOT NULL |
| `calculation_source` | TEXT NOT NULL CHECK (calculation_source IN ('shipped_baseline','shipped_and_local')) |
| `state` | TEXT NOT NULL CHECK (state IN ('ready','approval_required','insufficient_space')) |
| `approval_kind` | TEXT CHECK (approval_kind IN ('initial_bulk','profile_upgrade')) |
| `confirmed_projection_sha256` | TEXT |
| `confirmed_at` | TEXT |
| `last_checked` | TEXT NOT NULL CHECK (length(trim(last_checked)) > 0) |

Restricciones de la tabla:

- `CHECK (file_profile_key IS NOT NULL OR chunk_profile_key IS NOT NULL)`
- `CHECK ( projected_filesystem_growth_bytes = CASE WHEN projected_remaining_payload_bytes > reusable_page_bytes THEN projected_remaining_payload_bytes - reusable_page_bytes ELSE 0 END )`
- `CHECK (projected_remaining_bytes = available_free_bytes - required_free_bytes)`
- `CHECK ( (state = 'ready' AND approval_kind IS NULL) OR (state = 'approval_required' AND approval_kind IS NOT NULL) OR (state = 'insufficient_space') )`

### `code_vector_chunk_f32`

| Columna | Tipo y restricciones |
| --- | --- |
| `profile_key` | INTEGER NOT NULL CHECK (profile_key > 0) |
| `chunk_id` | INTEGER NOT NULL CHECK (chunk_id > 0) |
| `vector` | F32_BLOB(4096) NOT NULL |

Restricciones de la tabla:

- `PRIMARY KEY (profile_key, chunk_id)`

Índices:

- `idx_code_vector_chunk_f32_chunk` sobre (chunk_id, profile_key)

### `code_vector_chunk_f64`

| Columna | Tipo y restricciones |
| --- | --- |
| `profile_key` | INTEGER NOT NULL CHECK (profile_key > 0) |
| `chunk_id` | INTEGER NOT NULL CHECK (chunk_id > 0) |
| `vector` | F64_BLOB NOT NULL |

Restricciones de la tabla:

- `PRIMARY KEY (profile_key, chunk_id)`

### `code_vector_chunk_profiles`

| Columna | Tipo y restricciones |
| --- | --- |
| `profile_key` | INTEGER PRIMARY KEY CHECK (profile_key > 0) |
| `profile_id` | TEXT NOT NULL CHECK (length(trim(profile_id)) > 0) |
| `generator_id` | TEXT NOT NULL CHECK (length(trim(generator_id)) > 0) |
| `generator_revision` | TEXT NOT NULL CHECK (length(trim(generator_revision)) > 0) |
| `dimensions` | INTEGER NOT NULL CHECK (dimensions >= 1) |
| `storage_type` | TEXT NOT NULL CHECK (storage_type IN ('float32','float64')) |
| `context_policy` | TEXT NOT NULL CHECK (length(trim(context_policy)) > 0) |
| `distance_metric` | TEXT NOT NULL CHECK (distance_metric = 'cosine') |
| `generator_config_json` | TEXT NOT NULL CHECK (length(generator_config_json) > 1) |
| `profile_sha256` | TEXT NOT NULL CHECK (length(profile_sha256) = 64 AND profile_sha256 = lower(profile_sha256)) |
| `state` | TEXT NOT NULL CHECK (state IN ('building','ready','active','rollback','retired','failed')) |
| `expected_vector_count` | INTEGER NOT NULL DEFAULT 0 CHECK (expected_vector_count >= 0) |
| `committed_vector_count` | INTEGER NOT NULL DEFAULT 0 CHECK ( committed_vector_count >= 0 AND committed_vector_count <= expected_vector_count ) |
| `validated_inventory_revision` | INTEGER CHECK (validated_inventory_revision >= 0) |
| `failure_code` | TEXT |
| `created_at` | TEXT NOT NULL CHECK (length(trim(created_at)) > 0) |
| `updated_at` | TEXT NOT NULL CHECK (length(trim(updated_at)) > 0) |
| `validated_at` | TEXT |
| `activated_at` | TEXT |
| `retired_at` | TEXT |
| `payload_pruned_at` | TEXT |

Restricciones de la tabla:

- `CHECK ((state = 'failed' AND failure_code IS NOT NULL) OR (state <> 'failed' AND failure_code IS NULL))`

Índices:

- `idx_code_vector_chunk_profiles_state` sobre (state, updated_at)
- `uq_code_vector_chunk_profiles_active` sobre (state) WHERE state = 'active', único
- `uq_code_vector_chunk_profiles_hash` sobre (profile_sha256), único
- `uq_code_vector_chunk_profiles_id` sobre (profile_id), único
- `uq_code_vector_chunk_profiles_rollback` sobre (state) WHERE state = 'rollback', único

### `code_vector_chunks`

| Columna | Tipo y restricciones |
| --- | --- |
| `chunk_id` | INTEGER PRIMARY KEY CHECK (chunk_id > 0) |
| `file_id` | INTEGER NOT NULL CHECK (file_id > 0) |
| `start_line` | INTEGER NOT NULL CHECK (start_line >= 1) |
| `end_line` | INTEGER NOT NULL CHECK (end_line >= start_line) |
| `chunk_sha256` | TEXT NOT NULL CHECK (length(chunk_sha256) = 64 AND chunk_sha256 = lower(chunk_sha256)) |
| `registered_at` | TEXT NOT NULL CHECK (length(trim(registered_at)) > 0) |

Índices:

- `idx_code_vector_chunks_file` sobre (file_id, start_line)
- `uq_code_vector_chunks_span` sobre (file_id, start_line, end_line), único

### `code_vector_file_f32`

| Columna | Tipo y restricciones |
| --- | --- |
| `profile_key` | INTEGER NOT NULL CHECK (profile_key > 0) |
| `file_id` | INTEGER NOT NULL CHECK (file_id > 0) |
| `vector` | F32_BLOB(4096) NOT NULL |

Restricciones de la tabla:

- `PRIMARY KEY (profile_key, file_id)`

Índices:

- `idx_code_vector_file_f32_file` sobre (file_id, profile_key)

### `code_vector_file_f64`

| Columna | Tipo y restricciones |
| --- | --- |
| `profile_key` | INTEGER NOT NULL CHECK (profile_key > 0) |
| `file_id` | INTEGER NOT NULL CHECK (file_id > 0) |
| `vector` | F64_BLOB NOT NULL |

Restricciones de la tabla:

- `PRIMARY KEY (profile_key, file_id)`

### `code_vector_file_profiles`

| Columna | Tipo y restricciones |
| --- | --- |
| `profile_key` | INTEGER PRIMARY KEY CHECK (profile_key > 0) |
| `profile_id` | TEXT NOT NULL CHECK (length(trim(profile_id)) > 0) |
| `generator_id` | TEXT NOT NULL CHECK (length(trim(generator_id)) > 0) |
| `generator_revision` | TEXT NOT NULL CHECK (length(trim(generator_revision)) > 0) |
| `dimensions` | INTEGER NOT NULL CHECK (dimensions >= 1) |
| `storage_type` | TEXT NOT NULL CHECK (storage_type IN ('float32','float64')) |
| `context_policy` | TEXT NOT NULL CHECK (length(trim(context_policy)) > 0) |
| `distance_metric` | TEXT NOT NULL CHECK (distance_metric = 'cosine') |
| `generator_config_json` | TEXT NOT NULL CHECK (length(generator_config_json) > 1) |
| `profile_sha256` | TEXT NOT NULL CHECK (length(profile_sha256) = 64 AND profile_sha256 = lower(profile_sha256)) |
| `state` | TEXT NOT NULL CHECK (state IN ('building','ready','active','rollback','retired','failed')) |
| `expected_vector_count` | INTEGER NOT NULL DEFAULT 0 CHECK (expected_vector_count >= 0) |
| `committed_vector_count` | INTEGER NOT NULL DEFAULT 0 CHECK ( committed_vector_count >= 0 AND committed_vector_count <= expected_vector_count ) |
| `validated_inventory_revision` | INTEGER CHECK (validated_inventory_revision >= 0) |
| `failure_code` | TEXT |
| `created_at` | TEXT NOT NULL CHECK (length(trim(created_at)) > 0) |
| `updated_at` | TEXT NOT NULL CHECK (length(trim(updated_at)) > 0) |
| `validated_at` | TEXT |
| `activated_at` | TEXT |
| `retired_at` | TEXT |
| `payload_pruned_at` | TEXT |

Restricciones de la tabla:

- `CHECK ((state = 'failed' AND failure_code IS NOT NULL) OR (state <> 'failed' AND failure_code IS NULL))`

Índices:

- `idx_code_vector_file_profiles_state` sobre (state, updated_at)
- `uq_code_vector_file_profiles_active` sobre (state) WHERE state = 'active', único
- `uq_code_vector_file_profiles_hash` sobre (profile_sha256), único
- `uq_code_vector_file_profiles_id` sobre (profile_id), único
- `uq_code_vector_file_profiles_rollback` sobre (state) WHERE state = 'rollback', único

### `code_vector_file_status`

| Columna | Tipo y restricciones |
| --- | --- |
| `profile_key` | INTEGER NOT NULL CHECK (profile_key > 0) |
| `file_id` | INTEGER NOT NULL CHECK (file_id > 0) |
| `source_sha256` | TEXT NOT NULL CHECK (length(source_sha256) = 64 AND source_sha256 = lower(source_sha256)) |
| `token_count` | INTEGER NOT NULL CHECK (token_count >= 0) |
| `context_limit` | INTEGER NOT NULL CHECK (context_limit >= 1) |
| `state` | TEXT NOT NULL CHECK ( state IN ('pending','ready','ineligible_empty','blocked_context','blocked_resource','failed') ) |
| `reason_code` | TEXT |
| `last_checked` | TEXT NOT NULL CHECK (length(trim(last_checked)) > 0) |

Restricciones de la tabla:

- `PRIMARY KEY (profile_key, file_id)`
- `CHECK ( (state IN ('ready','ineligible_empty','pending') AND reason_code IS NULL) OR (state IN ('blocked_context','blocked_resource','failed') AND reason_code IS NOT NULL) )`

Índices:

- `idx_code_vector_file_status_file` sobre (file_id, profile_key)

### `code_vector_maintenance_state`

| Columna | Tipo y restricciones |
| --- | --- |
| `state_id` | INTEGER PRIMARY KEY CHECK (state_id = 1) |
| `last_applied_inventory_revision` | INTEGER NOT NULL DEFAULT 0 CHECK ( last_applied_inventory_revision >= 0 ) |
| `updated_at` | TEXT NOT NULL CHECK (length(trim(updated_at)) > 0) |

### `code_vector_storage_calibration`

| Columna | Tipo y restricciones |
| --- | --- |
| `storage_layout_id` | TEXT PRIMARY KEY CHECK (length(trim(storage_layout_id)) > 0) |
| `storage_type` | TEXT NOT NULL CHECK (storage_type IN ('float32','float64')) |
| `dimensions` | INTEGER NOT NULL CHECK (dimensions >= 1) |
| `raw_bytes_per_vector` | INTEGER NOT NULL CHECK (raw_bytes_per_vector >= 1) |
| `baseline_sample_vector_count` | INTEGER NOT NULL CHECK (baseline_sample_vector_count >= 0) |
| `baseline_allocated_page_bytes` | INTEGER NOT NULL CHECK (baseline_allocated_page_bytes >= 0) |
| `baseline_peak_transient_bytes` | INTEGER NOT NULL CHECK (baseline_peak_transient_bytes >= 0) |
| `local_sample_vector_count` | INTEGER NOT NULL DEFAULT 0 CHECK (local_sample_vector_count >= 0) |
| `local_allocated_page_bytes` | INTEGER NOT NULL DEFAULT 0 CHECK (local_allocated_page_bytes >= 0) |
| `local_peak_transient_bytes` | INTEGER NOT NULL DEFAULT 0 CHECK (local_peak_transient_bytes >= 0) |
| `calibration_version` | INTEGER NOT NULL CHECK (calibration_version >= 1) |
| `last_checked` | TEXT NOT NULL CHECK (length(trim(last_checked)) > 0) |

Restricciones de la tabla:

- `CHECK ( (baseline_sample_vector_count = 0 AND baseline_allocated_page_bytes = 0) OR baseline_sample_vector_count > 0 )`

### `code_vector_test_embeds`

| Columna | Tipo y restricciones |
| --- | --- |
| `profile_key` | INTEGER NOT NULL CHECK (profile_key > 0) |
| `scope` | TEXT NOT NULL CHECK (scope IN ('file','chunk')) |
| `path` | TEXT NOT NULL CHECK (length(trim(path)) > 0) |
| `line_start` | INTEGER NOT NULL CHECK (line_start >= 1) |
| `line_end` | INTEGER NOT NULL CHECK (line_end >= line_start) |
| `vector` | F32_BLOB(4096) NOT NULL |
| `generated_at` | TEXT NOT NULL CHECK (length(trim(generated_at)) > 0) |

Restricciones de la tabla:

- `PRIMARY KEY (profile_key, scope, path, line_start, line_end)`

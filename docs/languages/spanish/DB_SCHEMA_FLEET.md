<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
> Traducción de consulta al español sudamericano. El documento original y las instrucciones vigentes conservan su autoridad; esta copia no constituye una fuente ejecutable de gobernanza.
>
> Fuente: [docs/DB_SCHEMA_FLEET.md](../../DB_SCHEMA_FLEET.md) · SHA-256: `226596bedc7acc1401efc9c0c0539da5733544346640771c820ea99f039744c4` · [Índice en español](INDEX.md)

<a id="kaizen-fleet-coordination-schema"></a>

# Esquema de coordinación de la flota de Kaizen

Todas las tablas que declara el servicio de flota, proyectadas a partir del DDL que aplica FleetStore. Las páginas de `docs/CLI/` documentan lo que acepta la CLI; este documento describe lo que almacena. Una edición manual constituye un defecto.

La proyección parte de las declaraciones, nunca de una base de datos en uso: leer el esquema de la base de datos de una máquina documentaría esa máquina en lugar del motor.

Versión del esquema de flota `1`, registrada en la fila `fleet_schema`.

Este almacén **no es una fuente de registro autoritativa**. Se puede descartar y reconstruir desde el concentrador; por eso su esquema se excluye deliberadamente del `schema_manifest` de la base de datos de control y de `ddl_sha256`: una invariante de coincidencia del manifiesto en la comprobación de integridad demuestra que la presencia o ausencia de `fleet.db` no puede modificar el manifiesto de `kaizen.db`.

Las concesiones son una **proyección de un reductor sobre `coord_events`**, nunca una fila mutable de exclusión mutua. No existe una tabla `leases` ni se debe agregar: el registro de solo anexado permite reproducir una decisión de concesión después de una partición de red.

El almacén de control se documenta en `docs/DB_SCHEMA_KAIZEN.md` y los fragmentos vectoriales en `docs/DB_SCHEMA_VECTOR.md`.


<a id="fleet-coordination-store"></a>

## Almacén de coordinación de la flota

`db/fleet.db` en la raíz de la herramienta. Describe la máquina, no un proyecto, por lo que permanece en `$KAIZEN/db` cuando kaizen.py se ejecuta para un proyecto. Pertenece al servicio de flota (`FleetStore`), con una instancia por máquina; nunca se comparte entre máquinas ni mediante sistemas de archivos de red.

Tablas: 6.

### `coord_events`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `created_at` | TEXT NOT NULL |
| `node_id` | TEXT NOT NULL |
| `project_id` | TEXT |
| `event_kind` | TEXT NOT NULL |
| `marker` | TEXT NOT NULL |
| `scope_key` | TEXT |
| `epoch` | INTEGER |
| `payload_json` | TEXT |
| `source_event_id` | TEXT |
| `content_hash` | TEXT |
| `sig` | TEXT |

Índices:

- `idx_coord_events_created` sobre (created_at)
- `idx_coord_events_kind` sobre (event_kind)
- `idx_coord_events_node` sobre (node_id)
- `idx_coord_events_source` sobre (source_event_id), único

### `fleet_schema`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `fleet_schema_version` | INTEGER NOT NULL |
| `applied_at` | TEXT NOT NULL |

### `nodes`

| Columna | Tipo y restricciones |
| --- | --- |
| `node_id` | TEXT PRIMARY KEY |
| `role` | TEXT |
| `tailnet_name` | TEXT |
| `os` | TEXT |
| `arch` | TEXT |
| `capabilities_json` | TEXT |
| `pubkey` | TEXT |
| `last_heartbeat` | TEXT |
| `registered_at` | TEXT |
| `updated_at` | TEXT |

### `projects`

| Columna | Tipo y restricciones |
| --- | --- |
| `project_id` | TEXT PRIMARY KEY |
| `name` | TEXT |
| `hub_remote` | TEXT |
| `sync_url` | TEXT |
| `registered_at` | TEXT |

### `remote_dispatches`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `created_at` | TEXT |
| `target_node_id` | TEXT |
| `required_leases_json` | TEXT |
| `status` | TEXT |
| `payload_json` | TEXT |

### `remote_services`

| Columna | Tipo y restricciones |
| --- | --- |
| `id` | TEXT PRIMARY KEY |
| `node_id` | TEXT |
| `kind` | TEXT |
| `base_url` | TEXT |
| `lanes_json` | TEXT |
| `registered_at` | TEXT |
| `updated_at` | TEXT |

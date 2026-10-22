<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
> Traducción de consulta al español sudamericano. El documento original y las instrucciones vigentes conservan su autoridad; esta copia no constituye una fuente ejecutable de gobernanza.
>
> Fuente: [docs/research/turso-vs-sqlite3.md](../../../research/turso-vs-sqlite3.md) · SHA-256: `4faba3d5931109b3574026f59f5626f3e141714cc968b083f4010ad2f21a407d` · [Índice en español](../INDEX.md)

<a id="datastore-fit-for-agent-kaizen-a-process-topology-hypothesis-turso-database--stdlib-sqlite3"></a>

# Adecuación del almacenamiento a Agent Kaizen: una hipótesis sobre la topología de procesos (Turso Database · stdlib sqlite3)

Análisis redactado por un modelo. **Fecha:** 2026-07-27. **Alcance:** la base de control (`db/kaizen.db`), el subsistema de vectores/evidencia y la capa de coordinación de flota (`fleet.db`, `turso.sync`).

<a id="summary"></a>

## Resumen

Agent Kaizen utiliza Turso Database (mediante los enlaces `pyturso`) desde que existe su capa de registros; durante gran parte de ese tiempo, la elección parecía resuelta: un motor compatible con SQLite, en desarrollo activo, con escrituras concurrentes MVCC, búsqueda vectorial nativa, sincronización externa y una hoja de ruta orientada a sistemas de agentes que priorizan la ejecución local. Entonces Windows comenzó a arrojar errores de bloqueo, primero de forma intermitente y luego a diario. Una traza de Restart Manager los atribuyó a los propios procesos secundarios del sistema: el sondeo cada cinco segundos de la extensión de VS Code inicia procesos breves de lectura de `kaizen.py`, que competían con todos los demás comandos de CLI por el archivo de base de datos. Se incorporó un control de acceso entre procesos basado en bloqueos de intervalos de bytes, que convirtió los rechazos en espera en cola y redujo los problemas, pero no los eliminó.

Este informe investiga lo que quedó pendiente. La pregunta inicial era acotada (por qué el control de acceso no termina de resolver el problema), pero la respuesta se amplió hasta alcanzar la elección del motor. La exposición recorre el mismo camino que la investigación: qué son los dos motores, los límites que debe respetar la comparación, una hipótesis, la evidencia, una correspondencia concepto por concepto y un plan por fases con condiciones de detención. Las fallas de este almacenamiento fueron de topología, no de plataforma, y esa distinción guía todo lo que sigue.

El texto distingue tres clases de afirmaciones. Las verificadas citan un documento primario o una ubicación archivo:línea y constituyen el caso predeterminado. **[background]** señala conocimientos de ingeniería no controvertidos que no se volvieron a verificar aquí. **[model]** señala cálculos sobre supuestos declarados, utilizados para razonar sobre la escala y nunca presentados como mediciones.

<a id="the-two-engines"></a>

## Los dos motores

**Turso Database** es una reimplementación de SQLite en Rust escrita desde cero (anteriormente Limbo), compatible con su formato de archivo. Su descripción en PyPI la presenta como un sistema de gestión de bases de datos OLTP en proceso y en desarrollo, con clasificador Alpha. Su concurrencia tiene dos componentes distintos. MVCC (`PRAGMA journal_mode = 'mvcc'` junto con `BEGIN CONCURRENT`) permite escrituras simultáneas de varias **conexiones dentro de un mismo proceso del sistema operativo**, con detección de conflictos y reintentos. Multi-Process Access (`multiprocess_wal`) es una función experimental independiente que permite a varios **procesos del sistema operativo** compartir un archivo mediante un auxiliar de coordinación `.tshm` mapeado en memoria: una posición para el escritor, una para el proceso de checkpoint, posiciones compartidas para lectores y un índice compartido de marcos, coordinados mediante bloqueos POSIX de intervalos de bytes (OFD en Linux, `fcntl` en macOS). Las dos funciones son mutuamente excluyentes: la documentación indica elegir MVCC dentro de un proceso o WAL multiproceso con el aislamiento predeterminado y no combinarlos (docs.turso.tech, Multi-Process Access); Turso v0.7.0 rechaza expresamente su activación conjunta. El motor también ofrece capacidades diferenciadas: tipos vectoriales y funciones de distancia nativos, cifrado AEAD por página, CDC y replicación `turso.sync` contra Turso Cloud.

**stdlib sqlite3** es el enlace de CPython a SQLite. En modo de diario WAL ofrece, entre procesos de Windows, lectores concurrentes ilimitados y un escritor con espera mediante `busy_timeout`; esta capacidad existe desde SQLite 3.7.0 (2010) **[background]**. «Un escritor» significa que las transacciones de escritura se serializan en toda la base: cada una espera milisegundos a que confirme la anterior en vez de fallar. Todas las opciones analizadas en este informe comparten esa propiedad: la documentación de `multiprocess_wal` de Turso especifica que los escritores se serializan entre procesos y que, en cada momento, un único proceso y una conexión dentro de él poseen la posición del escritor. Ningún modo de ninguno de los motores ofrece escrituras *concurrentes* entre procesos; las diferencias reales son si un segundo proceso puede abrir el archivo y si los lectores pueden ejecutarse al mismo tiempo que el escritor. El entorno virtual de kaizen enlaza SQLite 3.49.1 con carga de extensiones y FTS5 (sondeo en vivo). No tiene tipos vectoriales, sincronización ni cifrado nativos; sus ventajas son la madurez, la presencia generalizada, el compromiso declarado de soporte hasta 2050 **[background]** y la ausencia de dependencias adicionales.

Ninguno de los motores es una herramienta incorrecta en general. La pregunta que evalúa este informe es más precisa: cuál se adapta a la forma de *este* sistema, *hoy*.

<a id="the-boundary-this-hypothesis-respects"></a>

## Los límites que respeta esta hipótesis

La topología de acceso de Kaizen está fijada por la arquitectura. Todas las escrituras pasan por la CLI determinista `kaizen.py`, por lo que cada operación es un proceso breve del sistema operativo con exactamente una conexión. La extensión realiza sondeos cada cinco segundos de forma predeterminada (`kaizen.pollSeconds`; `vscode_ext/src/extension.ts:506-508`), e inicia una lectura del estado del harness y una lectura de la cronología por sesión vinculada en cada ciclo (`extension.ts:365-417`, mediante `execFile` con un tiempo límite de 30 segundos; `kaizenCli.ts:41-67`). Un demonio persistente escribe señales de actividad y eventos de sesión junto a ellos (`engineSupervisor.ts:179`; `supervisor_parts/runtime_loop.py:26`). Una sola lectura del estado del harness realiza internamente alrededor de 17 ciclos secuenciales de conexión y cierre (revisión del diseño del código de informes). La topología es, por lo tanto, *muchos procesos breves, un archivo y decenas de aperturas por minuto*. Toda afirmación sobre concurrencia debe evaluarse en el límite del **proceso**, porque es el único que este sistema utiliza.

Un segundo límite es igualmente importante: la clase de datos. La base de control es el registro de gobernanza irreemplazable: tareas, aprobaciones, controles de verificación y eventos del libro de registro. Las tablas de vectores/evidencia contienen datos derivados que se pueden reconstruir desde sus fuentes. El estado de flota es información de coordinación con su propio ciclo de vida. Un riesgo de motor aceptable para datos reconstruibles no es automáticamente aceptable para el libro de registro.

```mermaid
flowchart TD
    subgraph B["Figure 1a: the model the adoption assumed"]
        direction TB
        pollHarnessStatus["Extension poll process: harness status"] --> BD[("kaizen.db<br/>MVCC handles concurrent writers")]
        pollTimeline["Extension poll process: session timeline"] --> BD
        daemonProcess["Daemon process"] --> BD
        userCli["User CLI process"] --> BD
    end
```

```mermaid
flowchart TD
    subgraph A["Figure 1b: the model the documentation describes"]
        direction TB
        firstOpener["First process to open"] -->|"exclusive OS file lock"| AD[("kaizen.db")]
        otherOpener["Every other process"] -->|"refused: Locking error, os error 33"| AX["retry loop: 6 attempts / 4s budget<br/>then DENIED_DB_*_RETRY_EXHAUSTED"]
        AX -.->|"succeeds only if the first process closed within the budget"| AD
    end
```

<a id="core-hypothesis"></a>

## Hipótesis central

La adecuación de un motor a kaizen depende de la topología de procesos y de la clase de datos, no de listas de funciones. Con un proceso por operación, las funciones de concurrencia de Turso quedan fuera de alcance: MVCC opera dentro de un proceso que este sistema nunca ocupa con más de una conexión, y `multiprocess_wal` excluye tanto esta plataforma como este modo de diario. En cambio, la semántica WAL de sqlite3 coincide exactamente con la que utiliza esta topología. Si eso se confirma, stdlib sqlite3 debería atender mejor todos los planos de almacenamiento hoy; las capacidades restantes de Turso en uso deberían reducirse a una superficie reemplazable; y la postura adecuada ante su hoja de ruta sería mantener una reversión económica detrás de interfaces, en vez de esperar. Poder concluir «volver a Turso más adelante bajo criterios explícitos» es precisamente el objetivo de formular una hipótesis.

<a id="what-the-investigation-found"></a>

## Hallazgos de la investigación

<a id="the-concurrency-scope-finding"></a>

### El alcance de la concurrencia

Normalmente, un archivo de base de datos Turso lo abre un único proceso del sistema operativo. Los hilos y conexiones dentro de él pueden compartir la base de forma segura, pero un segundo proceso que intente abrir el mismo archivo recibe un error de bloqueo (docs.turso.tech, Multi-Process Access). Este es el comportamiento predeterminado en **todas** las plataformas. La afirmación de que activar MVCC permite a varias conexiones escribir al mismo tiempo es verdadera dentro de un proceso, y aparece en una página de documentación distinta de la que define ese límite. La API no advierte al abrir que la topología del invocador viola el modelo; el segundo proceso recibe un error de ejecución que, a primera vista, parece contención transitoria. En Windows mediante pyturso se presenta como `Locking error: Failed locking file ... (os error 33)`, exactamente el texto que la capa de reintentos de kaizen estaba configurada para tratar como transitorio (`db_retry.py:24-26`).

<a id="why-the-mismatch-stayed-invisible"></a>

### Por qué la incompatibilidad permaneció oculta

Las colisiones requieren superposición y cada intervalo de apertura, trabajo y cierre dura milisegundos. El presupuesto de reintentos (`ATTEMPTS = 6`, `TOTAL_SECONDS = 4.0`; `db_retry.py:12-36`) absorbía casi todas las coincidencias; en Linux/macOS, la liberación de bloqueos POSIX al terminar el proceso hacía que la exclusión fuera prácticamente indetectable. La prueba de concurrencia de comprobación de base de datos con cuatro procesos que está incorporada codifica esa asimetría: en Windows espera que los cuatro terminen correctamente mediante la serialización del control de acceso; en otras plataformas espera «al menos 1 ganador», con reintentos que absorben la contención (`tests/test_db_retry.py:180-247`). El volumen llevó Windows al límite: el sondeo de cinco segundos multiplicado por ~17 conexiones por resumen, más las señales de actividad del demonio y las escrituras de eventos. Los errores intermitentes hicieron visible estadísticamente un límite del diseño; los reintentos que mantuvieron utilizable el sistema también retrasaron el diagnóstico.

<a id="the-gate-and-its-four-edges"></a>

### El control de acceso y sus cuatro límites

El control de acceso entre procesos (`kaizen_components/db_process_gate.py`) usa un archivo centinela de bloqueo de un byte junto a la base, con adquisición no bloqueante mediante `msvcrt`, sondeo cada 20 ms, límite de 30 segundos y retención durante toda la conexión, solo en Windows. Cumplió su función declarada: los rechazos se convirtieron en una espera acotada. Su validación de entonces fue real: una prueba de carrera con cuatro procesos y 12 lecturas consecutivas de estado de esquema en vivo mientras se realizaban sondeos. Quedaron cuatro interacciones fuera de su alcance:

1. **Colisión de tiempos límite.** El control espera hasta 30 s; la extensión termina cada proceso secundario de CLI exactamente a los 30 s. Un proceso cerca del límite muere en plena cola.
2. **Acumulación accidental de reintentos.** El mensaje `TimeoutError` del control contiene la palabra «lock», así que la expresión regular de `is_retryable()` lo reintenta dentro de `connect()` (`_db_target_parts/part_01.py:39-58`): un peor caso cercano a 6 × 30 s, invisible para un invocador que ya fue terminado.
3. **Cola sin equidad.** El sondeo fijo de 20 ms no garantiza FIFO; durante ejecuciones activas, las conexiones breves y rápidas del demonio pueden privar a un lector de acceso durante toda la ventana.
4. **Una ruta de flota sin control.** El supervisor conserva una conexión persistente a `fleet.db` durante su vida (`boot_control.py:120-125`), mientras `fleet/sync.py:40-60` abre conexiones directas sin control; el rechazo de emergencia (`DENIED_FLEET_DAEMON_LIVE`) cubre el estado estable, pero no las carreras de inicio y apagado.

La causa estructural permaneció intacta: el estado del harness y la cronología de sesión no tienen equivalente por loopback del demonio (la lista de sesiones sí; `sessionReadClient.ts` prioriza loopback), así que cada ciclo de sondeo crea nuevos competidores por diseño.

```mermaid
sequenceDiagram
    participant E as Extension (30s kill timer)
    participant R as Spawned CLI read (harness status)
    participant G as Windows process gate
    participant D as Daemon (heartbeats + event writes)
    E->>R: spawn the harness status read
    D->>G: acquire/release in rapid short bursts
    R->>G: acquire (poll LK_NBLCK every 20ms, no FIFO)
    Note over R,G: R can lose every 20ms race during daemon bursts
    G-->>R: TimeoutError after 30s
    Note over R: message matches the lock-regex, connect() re-queues
    E--xR: kill at 30s (execFile timeout)
    Note over E: read fails, pane shows stale data
```

<a id="the-state-of-multiprocess_wal"></a>

### Estado de `multiprocess_wal`

La función que eliminaría ese límite tiene un alcance explícito: requiere un sistema operativo similar a Unix de 64 bits; en Windows, WASM y plataformas de 32 bits, Turso acepta la opción pero la ignora y abre la base en modo de un solo proceso. Las pruebas de simulación concurrente y de estrés del modo multiproceso se limitan a Unix de 64 bits. Su formato de coordinación en disco está documentado como inadecuado para almacenamiento prolongado entre versiones de Turso. La adaptación a Windows está en marcha y corresponde registrar su cronología de forma neutral:

| Artefacto | Fecha | Hecho |
| --- | --- | --- |
| Issue #6538 "Complete Windows multiprocess WAL port" | cerrado 2026-04-23 | Adaptación integrada en la línea 0.6.0 |
| Turso 0.6.0 / pyturso 0.6.1 (instalado) | 2026-05-14 / 2026-05-22 | Se publica el primer soporte multiproceso |
| Prueba en vivo del control de procesos en esta máquina | 2026-07-27 | El backend de E/S de Windows de pyturso 0.6.1 rechaza la función en la práctica |
| Issue #6814 "opening same file without lock breaks on windows" | cerrado 2026-07-17 | Corregida la falla de bloqueo al abrir (~0.7.1) |
| v0.7.0 (GitHub 2026-07-13; PyPI 2026-07-14) | julio de 2026 | Rechazo de la activación conjunta de MVCC y WAL multiproceso; corrección del bloqueo del archivo WAL en aperturas multiproceso |
| pyturso 0.7.1 (última estable) | 2026-07-22 | n/a |
| Issue #7908 "Windows IOCP with experimental multiprocess WAL hangs in execute_batch" | abierto 2026-07-18, **abierto** | La versión actual sigue fallando en Windows; corrección #7910 en curso |
| Issue #7833 (error de instantánea de checkpoint multiproceso) | abierto, hito 0.9 | Trabajo de estabilización asignado a 0.9 |

Hay dos consecuencias: el resultado final de la función será lectores más un escritor, es decir, una reimplementación de la semántica SQLite-WAL, y no escrituras concurrentes entre procesos, que ningún modo de Turso ofrece hoy; además, adoptarla exige antes eliminar el modo de diario MVCC que utiliza kaizen.

<a id="what-kaizen-was-actually-running"></a>

### Qué estaba ejecutando realmente kaizen

Cada `connect()` establece `PRAGMA journal_mode = 'mvcc'` (`part_01.py:47`), y `with_retry` envuelve las escrituras en `BEGIN CONCURRENT` (`db_retry.py:54`). La CLI `tursodb` mantiene MVCC detrás de `--experimental-mvcc`; la documentación advierte directamente que esas funciones aún no están listas para producción y que se debe evitar su uso con datos críticos. El sistema de archivos en vivo confirma el modo bajo el registro de gobernanza: `kaizen.db` de 24,461,312 bytes junto a `kaizen.db-log` de 3,447,063 bytes (el registro lógico MVCC) y `kaizen.db-wal` de cero bytes. Como cada proceso CLI conserva una conexión, el modo no ha proporcionado concurrencia en ningún lugar. Esta observación es independiente de los demás hallazgos y merece una acción cualquiera sea el resultado.

```mermaid
flowchart TD
    Q["Where does Turso concurrency apply?"] --> IP["Inside ONE OS process"]
    Q --> XP["Across OS processes"]
    IP --> IPC["Multiple connections / threads: safe.<br/>MVCC + BEGIN CONCURRENT: concurrent writers"]
    XP --> DEF["Default mode: second opener refused<br/>(exclusive file lock, all platforms)"]
    XP --> MPW["multiprocess_wal (experimental)"]
    MPW --> U["64-bit Unix: readers + ONE writer<br/>(.tshm sidecar, POSIX locks)"]
    MPW --> W["Windows / WASM / 32-bit: flag ignored;<br/>IOCP hang open (#7908)"]
    MPW --> MV["Not combinable with MVCC<br/>(v0.7.0 hard-rejects co-enablement)"]
    style IPC fill:#d1e7dd,stroke:#0f5132
    style DEF fill:#f8d7da,stroke:#842029
    style W fill:#f8d7da,stroke:#842029
```

<a id="the-turso-surface-actually-in-use"></a>

### La superficie de Turso que se utiliza

Inventario obtenido mediante inspección directa del código:

| Ubicación | Uso |
| --- | --- |
| `db_schema_ddl_records.py:268` | `chunk_embeddings.embedding` es un BLOB `vector32()` de Turso |
| `model_ops.py:209`, `_evidence_target_parts/part_02.py:164`, `code_line_audit_vectors.py:107,182` | Inserciones `vector32(?)` |
| `_evidence_target_parts/part_02.py:233`, `code_line_audit_search.py:221,243`, `code_line_audit_promotion.py:93` | Ordenamiento por `vector_distance_cos()` |
| `dedup.py:117`, `_db_target_parts/part_01.py:206-208` | Lecturas `vector_extract()` |
| `db_retry.py:54`; `part_01.py:47` | `BEGIN CONCURRENT`; MVCC pragma |
| Regla de arquitectura de almacenamiento vectorial | Nombra «la autoridad Turso» y `F32_BLOB(4096)` |

Ausencias relevantes: no se usa `vector_top_k` (cada búsqueda es un barrido exacto), no se confirmó FTS de Turso en tablas de registros (pendiente de exploración), y no se utilizan CDC ni cifrado. Con el uso actual, la dependencia vectorial consiste en almacenamiento float32 empaquetado y una función de coseno: los mismos bytes y cálculos que numpy procesa directamente.

<a id="concept-by-concept-mapping"></a>

## Correspondencia concepto por concepto

Vocabulario de veredictos: **Cumple** (funciona de forma nativa hoy), **Previsto** (en la hoja de ruta, no utilizable hoy), **Inaccesible** (la función existe, pero esta topología no puede usarla), **Categoría incompatible** (el mecanismo existe, pero su semántica no corresponde a la clase de datos), **Carencia** (ausente).

| Requisito | Turso hoy | stdlib sqlite3 hoy | Veredicto |
| --- | --- | --- | --- |
| Lecturas concurrentes entre procesos de Windows (sondeo de 5s) | Apertura exclusiva de un proceso; requiere control de acceso | WAL: procesos lectores ilimitados | Turso: Previsto (~0.9) · sqlite3: Cumple |
| Cola de escrituras entre procesos de Windows | Control de acceso + reintentos (mantenimiento propio) | Un escritor + `busy_timeout` (nativo del motor) | Turso: Previsto · sqlite3: Cumple |
| Escritores concurrentes dentro de un proceso | MVCC: real, pero aquí hay una conexión por proceso | Un escritor por base (los reintentos absorben la espera) | Turso: Inaccesible · sqlite3: N/A con las tasas actuales |
| Búsqueda vectorial actual (coseno exacto sobre float32) | Funciones SQL nativas | Blobs + numpy; `sqlite-vec` opcional | Ambos: Cumple (capas distintas) |
| ANN dentro de la base a gran escala | `vector_top_k` existe en origen; aquí no se usa | Extensión o adaptador externo | Ambos: Previsto, detrás de la interfaz |
| Sincronización entre máquinas de registros de gobernanza | `turso.sync`: semántica de fusión | Ninguna integrada | Ambos: Categoría incompatible (los libros de registro necesitan autoridad particionada + eventos solo de anexado, con cualquier motor) |
| Durabilidad del libro de registro irreemplazable | Motor Alpha; modo de diario experimental en uso | Décadas de consolidación; compromiso hasta 2050 **[background]** | Turso: Carencia (con esta configuración) · sqlite3: Cumple |
| Dependencias y formatos | Wheel nativo con versión fijada; publicaciones frecuentes; formatos experimentales inestables entre versiones | Biblioteca estándar; formato apto como estándar de archivo | sqlite3: Cumple |
| Reversibilidad de la elección del motor | Lee el formato SQLite → volver implica cambiar el controlador detrás de interfaces | La misma propiedad a la inversa | Ambos: Cumple: la simetría decisiva |

Una fila merece atención porque se puede interpretar mal. «Cola de escrituras entre procesos» no significa escrituras concurrentes: con WAL de sqlite3, los escritores superpuestos toman turnos y cada uno espera dentro del motor el bloqueo de escritura; con el resultado previsto de `multiprocess_wal` de Turso harían exactamente lo mismo, con una posición de escritor para todo el conjunto. La comparación nunca incluyó una opción de escrituras concurrentes entre procesos. La diferencia actual es que Turso rechaza al segundo proceso al abrir, incluso para leer, mientras sqlite3 admite todos los procesos y serializa solo las confirmaciones. Con el perfil de kaizen (transacciones de milisegundos que llegan decenas de veces por minuto a una clase de motor medida en miles de pequeñas transacciones por segundo **[background]**), la serialización es imperceptible: **[model]** la utilización está varios órdenes de magnitud por debajo del límite, por lo que un escritor que coincide espera aproximadamente lo que tarda una escritura, sin error y sin código propio de coordinación. La simultaneidad que kaizen necesita es *leer durante las escrituras*: que el sondeo de cinco segundos coincida con la confirmación de eventos del demonio. Eso es exactamente lo que ofrece WAL. Si las tasas sostenidas de escritura aumentan varios órdenes de magnitud, el plan ya contiene una mitigación (el enrutamiento prioritario por demonio de la Fase 2 concentra escrituras en un proceso). Ese escenario de un único proceso es también la única topología en la que MVCC de Turso tendría por fin varias conexiones a las que ofrecer concurrencia.

<a id="where-turso-exceeds-the-asked-mechanism"></a>

## Dónde Turso supera el mecanismo solicitado

El reconocimiento debe seguir la evidencia. El SQL vectorial nativo es real y se usa en producción en este código: el inventario anterior describe mecanismos operativos. `turso.sync` existe y funciona según su diseño para datos cuya semántica admite fusión. El cifrado AEAD por página es una capacidad publicada que kaizen todavía no ha solicitado. Sobre todo, la hoja de ruta apunta exactamente al patrón de este proyecto: según el proveedor, `multiprocess_wal` permite que varios procesos, como sesiones de agentes y una CLI, abran el archivo de forma segura al mismo tiempo, sin demonio coordinador. La adaptación a Windows se desarrolla públicamente con commits e incidencias visibles. Este informe no sostiene que Turso sea un mal motor, sino que sus fortalezas quedan al otro lado de un límite topológico que el sistema aún no puede cruzar, y que la fortaleza ya aprovechada (SQL vectorial) se reduce a una superficie reemplazable con el uso actual.

<a id="where-the-fit-fails-the-gap-list"></a>

## Dónde falla la adecuación: lista de carencias

1. **El límite de proceso.** La exclusividad del modo predeterminado convierte cada ciclo de sondeo de Windows en contención; el conjunto de mitigaciones (control de acceso, presupuestos, equidad, cobertura) exige mantenimiento permanente del proyecto.
2. **El alcance de MVCC.** La función que motivó su adopción opera dentro de un proceso que esta topología nunca ocupa con varias conexiones; además, su modo de diario es experimental y está activo bajo el registro irreemplazable con un registro lógico en vivo.
3. **Plazos y condiciones de `multiprocess_wal`.** Hoy es solo para Unix, se bloquea en Windows con la versión actual, su formato es inestable según la documentación y exige renunciar a MVCC, para terminar ofreciendo lo que sqlite3 ya proporciona.
4. **Semántica de sincronización frente a semántica del libro de registro.** La resolución por última escritura o por fusión sobre estados mutables de aprobación descarta silenciosamente restricciones aplicadas: si dos máquinas consumen una aprobación, la fusión produce corrupción sin errores. Es una propiedad de la categoría, no un defecto de Turso; descarta la replicación por fusión de la base de control con cualquier motor.

<a id="alternatives-examined"></a>

## Alternativas examinadas

Se compararon cuatro arquitecturas, cada una desde su caso más favorable y desde una lectura adversarial. La secuencia forma parte de la evidencia porque cada cambio respondió a un hallazgo específico.

```mermaid
flowchart TD
    allTurso["All-Turso + controls<br/>(harden gate, daemon-served reads, MVCC exit)"] -->|"the VectorStore seam (adopted for enterprise reasons)<br/>removes vectors from the control DB regardless of engine,<br/>dissolving the migration-cost argument"| hybrid["Hybrid<br/>sqlite3 control DB; Turso vectors + fleet"]
    hybrid -->|"shard READS reimport the process boundary;<br/>sync merge semantics wrong for ledgers;<br/>remaining role = one convenience function"| sqliteOnly["sqlite3-only<br/>(adopted)"]
    replicaSibling["sqlite3-to-Turso replication sibling<br/>for fleet sync"] -->|"dual-write divergence; double schema;<br/>merge corrupts gate state;<br/>the codebase already holds the correct model"| REJ["Rejected"]
    style sqliteOnly fill:#d1e7dd,stroke:#0f5132
    style REJ fill:#f8d7da,stroke:#842029
```

**El híbrido** lideró brevemente por una distribución atractiva del riesgo: el motor Alpha conserva solo datos reconstruibles y el motor maduro conserva el libro de registro. Dos hallazgos lo descartaron: los fragmentos vectoriales por corpus tienen un solo escritor al *construirse*, pero los leen procesos arbitrarios al *consultarse*, por lo que los fragmentos Turso reintroducen el mismo límite que se busca eliminar; además, al almacenar blobs empaquetados con cualquiera de los motores, la aportación restante de Turso era una función SQL frente al mantenimiento de un segundo motor completo.

**La réplica hermana** (escribir tanto en la base de control sqlite3 como en un espejo Turso para distribuirlo mediante `turso.sync`) se rechazó por cuatro razones: la doble escritura sin transacciones distribuidas garantiza divergencia (la forma correcta es un retransmisor outbox **[background]**, una canalización que requiere mantenimiento permanente); cada migración de esquema debe aplicarse dos veces; la resolución por fusión corrompe los libros de registro (carencia 4); y las máquinas de flota necesitan distribución de trabajo y visibilidad de lectura, no una réplica fusionada escribible. El rechazo es independiente de la elección de motor. El hallazgo constructivo es que el código ya contiene, sin terminar, el modelo correcto para varias máquinas: delimitación por época con un propietario por registro (`owning_node`/`node_epoch`, `DENIED_STALE_FENCE` aplicado sobre la conexión de escritura; `part_02.py:147-199`) y un flujo `agent_events` solo de anexado con un puente JSONL. La autoridad particionada y la replicación de eventos solo de anexado no tienen conflictos que resolver, y el envío de eventos mediante HTTP simple satisface sus necesidades de transporte.

**Postgres** se ubicó en contexto: inadecuado en una máquina de desarrollo (un proceso servidor que operar para una herramienta local con instalador idempotente), apropiado más adelante como adaptador: pgvector detrás de `VectorStore` cuando los equipos empresariales exijan infraestructura aprobada, y quizá como punto de encuentro de flota (`SELECT … FOR UPDATE SKIP LOCKED` **[background]**) si el envío de eventos resulta insuficiente.

<a id="the-enterprise-lens"></a>

### La perspectiva empresarial

La escala objetivo incluye auditorías empresariales: cientos de miles de bases de código, sistemas con veinte años de historia y recuperación semántica de evidencia que no cabe en ninguna ventana de contexto. La descomposición que resiste esa escala separa tres planos según lo que impulsa su crecimiento; los cálculos son razonamiento **[model]** sobre ese escenario, no mediciones. El plano de control crece con el trabajo realizado (~200k auditorías × unos pocos KB ≈ GB de un dígito, manejable en una portátil indefinidamente). El plano de evidencia crece con el contenido (~200k corpus × 1 a 5k fragmentos × 16 KB por vector float32 de 4096 dimensiones ≈ 3 a 16 TB en total, pero 16 a 80 MB *por corpus*, y el acceso de auditoría suele ser local al corpus). El plano de cómputo escala horizontalmente con trabajadores de flota. La disposición resultante (una base de evidencia por corpus detrás de `VectorStore`, con un registro de corpus en la base de control) permite construcción paralela, caché y eliminación por corpus (una propiedad de retención favorable para cumplimiento), y mantiene la búsqueda exacta cuando las afirmaciones de auditoría dependen de ella: los barridos por fragmento siguen siendo exhaustivos y de recuperación perfecta; las consultas entre corpus se resuelven por map-reduce de flota o mediante un índice derivado y reconstruible a nivel de corpus; la aproximación, si se adopta (HNSW/IVF/DiskANN con cuantización **[background]**), queda limitada al enrutamiento.

```mermaid
flowchart TD
    W["Work performed<br/>tasks, sessions, approvals,<br/>ledger events, verifications"] --> CDB[("Control DB: sqlite3 WAL<br/>grows with WORK")]
    C["Corpus content<br/>chunks, embeddings,<br/>code vectors, rerank caches"] --> VS["VectorStore interface"]
    VS --> shardA[("corpus-A.db")]
    VS --> shardB[("corpus-B.db")]
    VS --> shardN[("corpus-N.db<br/>rebuildable, deletable")]
    C -. "MUST NOT enter" .-> CDB
    CDB --> REG["corpus registry only<br/>(id, root, hash, model identity, backend, state)"]
    style CDB fill:#d1e7dd,stroke:#0f5132
    style shardN fill:#fff3cd,stroke:#664d03
```

<a id="testable-predictions"></a>

## Predicciones comprobables

Cada predicción identifica su instrumento y su condición de refutación.

- **Desaparición de bloqueos.** Después de la Fase 1 (base de control en WAL de sqlite3, control de acceso eliminado), la clase de errores de bloqueo desaparece del registro de la extensión bajo el procedimiento en vivo del control de procesos (12 lecturas consecutivas del estado de esquema durante sondeo de cinco segundos con escrituras CLI concurrentes y una comprobación final de integridad con VS Code abierto). Se refuta si llega a la interfaz cualquier `database is locked` durante ese procedimiento.
- **Equivalencia vectorial.** El backend sqlite3+numpy de la Fase 3 devuelve ordenamientos idénticos a `vector_distance_cos` sobre corpus idénticos en búsqueda de evidencia, búsqueda de archivos y líneas de auditoría, barridos de promoción y agrupamiento de deduplicación. Instrumento: comparación de equivalencia de salidas antiguas y nuevas antes del cambio. Se refuta por cualquier divergencia no atribuible al orden de empates de punto flotante.
- **Crecimiento del plano de control.** Con las reglas de separación de corpus aplicadas, el tamaño de la base de control sigue el trabajo realizado, no el contenido de los corpus. Instrumento: seguimiento del tamaño mediante estado de esquema entre indexaciones. Se refuta si indexar un corpus nuevo aumenta la base de control más allá de los bytes de su fila de registro.
- **Flota sin conflictos.** El diseño de envío de eventos no requiere resolver conflictos de fusión: los eventos solo de anexado se deduplican por identidad y la propiedad delimitada evita escrituras mutables concurrentes. Instrumento: revisión del diseño de envío y los rechazos existentes de delimitación. Se refuta si algún flujo entre máquinas exige conciliar filas mutables divergentes.
- **Condiciones de regreso decidibles.** Para pyturso 0.9, el sondeo de capacidad (opción aceptada, sin bloqueo y modo respetado en Windows) produce un resultado inequívoco en esta máquina. Instrumento: una vía de entorno virtual de rama con versión fijada. Se refuta si no distingue soporte real de una degradación silenciosa a modo de un solo proceso.

<a id="swot-of-the-adopted-direction"></a>

## FODA de la dirección adoptada

**Fortalezas.** La semántica del motor elimina la clase de errores de bloqueo; el libro de registro irreemplazable pasa al motor más probado y abandona un modo de diario experimental; las dependencias se reducen a la biblioteca estándar; un motor abarca todos los planos; revertir sigue siendo económico.

**Debilidades.** La revisión vectorial atraviesa el núcleo semántico (mitigada por la comparación de equivalencia y por coincidir con la refactorización de interfaces ya acordada); hay que diseñar y operar el envío de eventos de flota donde `turso.sync` era configuración; la semántica transaccional de la biblioteca estándar (autocommit heredado de `isolation_level` **[background]**) requiere una correspondencia deliberada con `BEGIN IMMEDIATE` explícito.

**Oportunidades.** La disposición por corpus y su registro forman la interfaz empresarial (pgvector/Qdrant como adaptadores, sin rediseño de arquitectura); los reintentos se simplifican al absorber el motor la espera; la Fase 0 por sí sola mejora de inmediato la durabilidad.

**Amenazas.** El proyecto de origen madura más rápido de lo esperado y hay que pagar el regreso (acotado: la compatibilidad de formato y la interfaz lo reducen a un cambio de controlador, y el sondeo decide el momento); algún día la tasa de escritura supera lo cómodo para WAL con un escritor (acotado: existe el enrutamiento prioritario por demonio); riesgo de migrar datos vivos que son fuente de verdad (acotado: instantáneas `VACUUM INTO`, controles de integridad y exploración antes del cambio).

<a id="whats-deliberately-not-being-adopted"></a>

## Qué se decide no adoptar

No se adopta un plano de control Postgres, RBAC multiinquilino, despliegue de servidor ni índice ANN global, de acuerdo con YAGNI; los entregables son las interfaces donde podrían conectarse. Tampoco una réplica hermana ni una ceremonia de versiones para la migración, dado que el proyecto ya es de uso público. No se espera a `multiprocess_wal`: la hoja de ruta se sigue mediante el sondeo de regreso, sin postergar la arquitectura. Mantenerlo simple, incluso absurdamente simple.

<a id="conclusions"></a>

## Conclusiones

**Base de control:** sus requisitos (lecturas concurrentes entre procesos durante sondeos, cola de escritura efectiva y durabilidad digna de un registro de gobernanza) están cubiertos hoy de forma nativa por sqlite3 y solo previstos en Turso. El control de acceso y sus presupuestos compensaron competentemente una incompatibilidad topológica; la resolución correcta es eliminar esa incompatibilidad.

**Vectores:** con el uso actual (coseno exacto sobre float32 empaquetado), ambos motores son equivalentes en capacidad y diferentes en capa. Decide que las *lecturas* de fragmentos por corpus en sqlite3 no requieran coordinación en ninguna plataforma. La interfaz `VectorStore` hace que esta elección, cualquier reversión o un adaptador empresarial sean un cambio de módulo.

**Flota:** la sincronización por fusión pertenece a la categoría incorrecta para datos de gobernanza con cualquier motor. El modelo ya presente (propiedad delimitada y eventos solo de anexado) requiere completarse, y su transporte es independiente del motor.

**En conjunto:** la hipótesis se sostiene. La topología y la clase de datos determinan la adecuación y apuntan en la misma dirección. La trayectoria de Turso atiende el patrón del proyecto; la incompatibilidad depende del momento y la topología, no de la calidad. Por eso el regreso se mantiene económico y sujeto a criterios. El sondeo de cinco segundos fue el instrumento que reveló un límite que, de otro modo, habría aparecido más tarde y con mayores consecuencias en máquinas de flota.

<a id="phased-moves-each-gated"></a>

## Cambios por fases, cada uno con control de avance

Cada fase exige la verificación de la anterior; si no supera su control, la secuencia se detiene hasta una revisión.

- **Fase 0: neutralización del dialecto** (independiente del motor; valiosa en todos los resultados). Quitar la pragma MVCC; `BEGIN CONCURRENT` → `BEGIN IMMEDIATE`; realizar checkpoint del registro lógico. Control: respaldo previo, comprobación de base y verificación del estado de esquema posteriores; la base utiliza la ruta de diario predeterminada.
- **Fase 1: migración de la base de control.** Explorar primero (la instantánea abre correctamente en sqlite3 3.49; auditoría de FTS; correspondencia transaccional; taxonomía de errores), luego cambiar el controlador en `db.connect()` con WAL + `busy_timeout`, simplificar reintentos, eliminar el control de acceso y migrar mediante instantánea `VACUUM INTO`. Control: comprobación completa de base y estado de esquema, más el procedimiento en vivo de desaparición de bloqueos.
- **Fase 2: lecturas prioritarias por demonio** (estado del harness y cronología por loopback) como optimización de latencia, ya no crítica para la corrección. Control: cero procesos lectores iniciados por sondeo mientras el demonio esté activo; alternativa CLI verificada con el demonio detenido.
- **Fase 3: interfaz `VectorStore` + fragmentos por corpus.** Interfaz, primer backend (sqlite3 + numpy por corpus), registro, ubicación de fragmentos resuelta y revisión de seis módulos. Control: equivalencia vectorial aprobada; cambios a las reglas de separación de corpus mediante el flujo de documentos protegidos.
- **Fase 4: flota.** Pasar `fleet.db` a sqlite3 local, eliminar `turso.sync`, incorporar autoridad particionada y envío de eventos solo de anexado. Control: la predicción de flota sin conflictos se sostiene en revisión de diseño antes de publicar rutas de escritura entre máquinas.

**Criterios de regreso (los tres se exigen antes de reconsiderar Turso detrás de la interfaz):** `multiprocess_wal` disponible de forma general en Windows en una versión estable de pyturso (sondeo de regreso aprobado); necesidad concreta de ANN en base o sincronización que priorice el modo desconectado que el diseño sqlite3 demuestre no satisfacer; validación correcta en las vías de pruebas del proyecto.

```mermaid
flowchart TD
    subgraph P["Any number of OS processes"]
        direction TB
        pollReads["Extension poll reads (harness status, session timeline)"]
        userCommands["User CLI commands"]
        daemonNode["Daemon (writes, loopback reads)"]
        fleetWorkers["Fleet workers"]
    end
    P -->|"WAL: N concurrent readers + 1 writer,<br/>busy_timeout queueing, no gate,<br/>no daemon required for correctness"| CDB[("Control DB: sqlite3")]
    daemonNode -->|"loopback session reads: latency optimization"| P
    P --> VSI["VectorStore interface"]
    VSI --> SH[("per-corpus sqlite3 shards<br/>numpy ranking; sqlite-vec optional")]
    VSI -.->|"future enterprise adapters"| PG["pgvector / Qdrant"]
    fleetWorkers --> EV["append-only event shipping<br/>(control_http / JSONL bridge)"]
    EV --> FDB[("fleet.db: local sqlite3<br/>partitioned authority, epoch fences")]
```

<a id="open-questions-for-this-discussion"></a>

## Preguntas abiertas para esta discusión

1. ¿Alguna tabla de registros tiene un índice FTS de Turso? La ruta de incorporación de columnas cita un precedente FTS; la respuesta define el alcance del trabajo de la Fase 1.
2. ¿Dónde viven los fragmentos de evidencia en la separación por corpus: junto a su partición (manteniendo local `chunk_embeddings JOIN evidence_chunks`) o junto al registro con uniones en la aplicación?
3. ¿Cuándo comienza realmente el trabajo de flota entre varias máquinas? Esa fecha justifica el diseño de envío de eventos, no antes.
4. ¿Con qué frecuencia debe ejecutarse el sondeo de regreso: con cada versión menor de pyturso o específicamente en el hito 0.9?
5. Una vez incorporado el enrutamiento prioritario por demonio, ¿basta la cola de `BEGIN IMMEDIATE` para escrituras concurrentes dentro de él o su grupo de hilos requiere planificación más fina?

<a id="references"></a>

## Referencias

**Documentación de Turso** (docs.turso.tech, instantánea local; citada en los hallazgos): Concurrent Writes / Enable MVCC / `BEGIN CONCURRENT`; Multi-Process Access (regla predeterminada de un proceso, mecánica `.tshm`, requisitos de plataforma, errores por mezcla de modos, incompatibilidad con MVCC, advertencia de formato experimental); guías de agentes («sin demonio coordinador»); nota sobre funciones experimentales («no listas para producción»).

**Proyecto de origen** (consultado 2026-07-27): github.com/tursodatabase/turso: versiones v0.7.0 (2026-07-13), v0.7.1 (2026-07-22), v0.8.0-pre.1/-pre.2 (2026-07-20/26); incidencias #6538, #6814, #7908, #7910, #7833; registro de cambios 0.6.0 (2026-05-14). pypi.org/project/pyturso: 0.6.0 a 0.8.0rc2 con fechas; clasificador Alpha; descripción «en desarrollo» (confirmada localmente mediante `pip show pyturso`).

**Código de Kaizen** (inspección directa, 2026-07-27): `kaizen_components/db_process_gate.py`; `_db_target_parts/part_01.py:34-67,206-208`; `db_retry.py:12-83`; `_db_target_parts/part_02.py:147-199,238+`; `code_line_audit_schema.py:172-274`; `args_parts/dispatch.py:174-212`; `orchestration/supervisor_parts/boot_control.py:120-125`; `fleet/_store_target_class_parts/part_01.py:39-58`; `fleet/sync.py:40-60`; `supervisor_parts/runtime_loop.py:26`; `tests/test_db_retry.py:180-247`; superficies de extensión `extension.ts:365-417,506-508`, `kaizenCli.ts:21-67`, `sessionReadClient.ts`, `protocol.ts:59-61`, `engineSupervisor.ts:179`; reglas de arquitectura sobre escrituras solo mediante CLI, autoridad de registros de la base de control, instantáneas persistidas de capacidades, tamaño de archivos de código y almacenamiento vectorial.

**Sondeos locales** (2026-07-27): listado de `db` (tamaños citados); sondeo sqlite3 del entorno virtual (3.49.1, `enable_load_extension`); entrada del libro de construcción del control de procesos con su validación.

**Preparación:** compilado 2026-07-27 a partir de tres relevamientos independientes de código de solo lectura, una revisión de diseño de implementación y verificación dirigida contra las fuentes de origen anteriores.

<a id="addendum-owner-ruling-of-2026-07-28-supersedes-the-sqlite3-everywhere-conclusion-in-part"></a>

## Adenda: decisión del propietario del 2026-07-28 (sustituye en parte la conclusión de sqlite3 en todas las capas)

La conclusión del informe recomendó stdlib sqlite3 en todas las capas. La decisión final del propietario, registrada aquí para conciliar informe y decisión, adopta sqlite3 en dos de las tres capas y conserva Turso en la tercera mediante una corrección topológica.

La base de control (`db/kaizen.db`) y las bases de flota migran a stdlib sqlite3 en WAL, exactamente como propone el informe: la clase de contención de Windows desaparece con admisión abierta y lecturas durante escrituras. Las máquinas de flota conservan bases locales, con alcance de escritura delimitado por época y replicación de eventos solo de anexado; nunca un archivo de base compartido por red.

La capa vectorial permanece en Turso y se reorganiza en una partición por corpus bajo `db/vectors/`. Cada partición la abre exactamente un proceso: su propio demonio de canalización dedicado, iniciado bajo demanda y cerrado por inactividad; todos los demás procesos acceden a los datos vectoriales únicamente mediante sus operaciones. Esto resuelve por construcción la objeción de exclusividad de un proceso por partición y mantiene plenamente utilizadas las herramientas vectoriales nativas de Turso (`F32_BLOB`, `vector32`, `vector_distance_cos`), prioridad explícita del propietario. Hay una canalización por partición, nunca una global, para escalar horizontalmente con los corpus.

Dos excepciones deliberadas del propietario acompañan la decisión: las escrituras vectoriales incrementales en el lugar pasan por la canalización desde el comienzo (excepción YAGNI para ejercitar completamente su diseño); y la capa de evidencia comienza de cero: no se migran fragmentos heredados, y los corpus se repueblan únicamente mediante la canalización de conformidad gobernada (segmentación determinista de documentos en archivos conformes, embeddings que referencian identidad de archivo y tramo, nunca texto fuente duplicado).

Las reglas de gobernanza se incorporaron con la decisión: el dominio de la regla de tamaño de archivos de código ahora se define positivamente (archivos consumidos por herramientas), y cuatro reglas gobiernan el tamaño de documentos ingeribles, la ingesta determinista exigida por el propietario, los archivos de corpus como fuente de verdad y el modelo vectorial de dos niveles (archivo + línea). Estado de las predicciones: la topología de canalización vuelve inaplicables los resultados de contención de desaparición de bloqueos y equivalencia vectorial para la capa vectorial; las predicciones sqlite3 del plano de control siguen siendo comprobables tal como están escritas.

<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
> Traducción de consulta al español sudamericano. El documento original y las instrucciones vigentes conservan su autoridad; esta copia no constituye una fuente ejecutable de gobernanza.
>
> Fuente: [docs/research/qwen3-code-line-vector-benchmark.md](../../../research/qwen3-code-line-vector-benchmark.md) · SHA-256: `00cbab84fdc163a8e734d2943ee4da9e70e6a0bbdba88c0ff01687d1ec666c38` · [Índice en español](../INDEX.md)

<a id="qwen3-code-vector-research-full-float32-fidelity-and-capacity"></a>

# Investigación de vectores de código Qwen3: fidelidad completa Float32 y capacidad

<a id="decision"></a>

## Decisión

Agent Kaizen usa `Qwen/Qwen3-Embedding-8B` sin cuantizar, con sus 4,096 dimensiones nativas; conserva el tipo de datos de pesos declarado por el punto de control, convierte la representación agrupada a Float32 antes de normalizarla y almacena cada representación persistente de archivo o línea como `F32_BLOB(4096)` de Turso.

La vía persistente predeterminada no trunca dimensiones, cuantiza valores almacenados, convierte valores en bits de signo ni agrega una huella determinista. `Qwen3-Reranker-8B` es un modelo separado que actúa durante la consulta: conserva los pesos nativos del punto de control, convierte solo los logits yes/no seleccionados a Float32 antes de softmax, produce puntuaciones efímeras de relevancia y no almacena vectores ni filas de resultados de búsqueda.

```mermaid
flowchart TD
    A["Current audited source"] --> B["Qwen3-Embedding-8B<br/>native weights, FP32 normalize"]
    B --> C["Turso file vectors<br/>F32_BLOB(4096)"]
    B --> D["Turso nonblank-line vectors<br/>F32_BLOB(4096)"]
    C --> E["Exact compatible-profile cosine search"]
    D --> E
    E --> F["Semantic results"]
    E --> G["Unload embedder"]
    G --> H["Qwen3-Reranker-8B<br/>ephemeral scores"]
    H --> I["Reranked line results"]
```

Esta elección prioriza la calidad. Los experimentos anteriores con vectores compactos y métodos deterministas siguen siendo evidencia útil, pero su pérdida de fidelidad en el orden y de calidad semántica no justifica adoptar esas representaciones como predeterminadas.

<a id="what-is-stored"></a>

## Qué se almacena

| Datos | Representación persistente en Turso |
| --- | --- |
| Archivo completo de código elegible | Una representación `F32_BLOB(4096)` y una fila de estado identificada por el SHA-256 actual de la fuente |
| Cada línea física no vacía de la fuente | Una representación `F32_BLOB(4096)` identificada por las identidades estables del archivo y la línea |
| Línea vacía | Solo una fila de inventario; sin vector |
| Salida del reclasificador | Nada persistente; las puntuaciones existen solo durante la consulta actual |
| Texto fuente | No se duplica en Turso |

Un `F32_BLOB(4096)` contiene 4,096 valores de 32 bits y, por lo tanto, exactamente 16,384 bytes de datos vectoriales sin procesar, o 16 KiB. Los vectores de archivos y de líneas tienen el mismo tamaño de contenido.

El inventario de auditoría actual, los hashes, clasificaciones, historiales, metadatos de perfiles, índices y páginas de base de datos agregan almacenamiento al contenido vectorial. `manage vector rebuild` mide las cantidades actuales de archivos y líneas elegibles y presenta una proyección de capacidad específica del repositorio antes de la generación masiva inicial.

<a id="model-and-runtime-baseline"></a>

## Referencia de modelos y entorno de ejecución

| Elemento | Configuración medida |
| --- | --- |
| Fecha de ejecución | 2026-07-25 |
| Sistema operativo anfitrión | Windows 11, AMD64 |
| GPU | NVIDIA GeForce RTX 5090, 32,607 MiB de VRAM |
| Memoria del sistema | 95.37 GiB |
| Python | Entorno virtual Python 3.12 de Kaizen |
| PyTorch | 2.11.0+cu128 |
| Transformers | 5.13.0 |
| Sentence Transformers | 5.6.0 |
| llama.cpp | b10069, compilación para Windows con CUDA 13.3 |
| Modelo canónico | `Qwen/Qwen3-Embedding-8B`, revisión BF16 `1d8ad4ca9b3dd8059ad90a75d4983776a23d44af` |
| Reclasificador canónico | `Qwen/Qwen3-Reranker-8B`, revisión BF16 `77d193c791ed757ca307ee72715aa132723da912` |
| Comparación de despliegue | GGUF F16 oficial de Qwen3-Embedding-8B, revisión `69d0e58a13e463cd99a9b83e3f5fee7c10265fab` |
| F16 GGUF SHA-256 | `9a2dfcc2e867828909456dd52a69e3775b677bdce1816f7cc55f3657393e7e53` |
| Asignación máxima en la prueba básica del modelo de representaciones | 14,433 MiB de memoria GPU |
| Fecha de validación de contexto completo | 2026-07-27 |
| Atención de contexto completo | Atención de producto escalar escalado de cuDNN con expansión explícita de cabezas de consulta agrupada |
| Entrada de contexto completo | Exactamente 32,768 tokens |
| Inferencia de contexto completo | 4.638 segundos |
| Memoria GPU con contexto completo | Máximo de 17,786 MiB asignados y 19,020 MiB reservados |

La ejecución básica medida con entrada corta respalda una referencia de 16 GB de VRAM que prioriza calidad, mientras el resultado de contexto máximo muestra que una llamada de 32,768 tokens puede necesitar más memoria. El perfil de contexto completo expande explícitamente las cabezas de consulta agrupada de Qwen y fuerza la atención de producto escalar escalado de cuDNN; rechaza la activación si esa vía de memoria acotada no está disponible, en lugar de recurrir a atención matemática cuadrática. La activación durante la instalación mide el perfil seleccionado en su límite completo sobre la máquina real. Un modelo de menores recursos es una alternativa que el usuario debe seleccionar explícitamente; Agent Kaizen nunca reduce, cuantiza, descarga memoria ni reemplaza silenciosamente el perfil elegido.

La generación de representaciones y la reclasificación se ejecutan secuencialmente. Ambos entornos desactivan la caché de inferencia y rechazan la conversión del tipo de parámetros o su descarga a CPU, disco o dispositivo meta. El reclasificador calcula solo los logits del vocabulario del último token necesarios para su puntuación yes/no, convierte esos logits seleccionados a Float32 antes de softmax y descarta el resultado tras la solicitud. El modelo de representaciones se descarga antes de cargar el reclasificador, por lo que la configuración predeterminada no supone que ambos modelos 8B quepan simultáneamente en VRAM; las máquinas con más VRAM también usan este ciclo determinista. Forzar pesos FP32 o descargarlos a RAM requiere un perfil con nombre separado, seleccionado explícitamente y medido en el hardware.

<a id="qwen3-reranker-8b-hardware-benchmark"></a>

## Medición de hardware de Qwen3-Reranker-8B

La instantánea inmutable exacta del reclasificador contenía 13 archivos de ejecución que sumaban 16,393,057,880 bytes, o 15.267 GiB; todos superaron la verificación SHA-256 antes de cargarse. La medición utilizó la misma máquina Windows 11 con RTX 5090, PyTorch 2.11.0+cu128, Transformers 5.13.0, parámetros BF16 nativos del punto de control, atención cuDNN registrada, caché de inferencia desactivada, sin cuantización y sin descarga a CPU, disco ni dispositivo meta.

La carga del modelo desde un proceso recién iniciado y con caché de sistema de archivos caliente tardó 10.289 segundos y dejó 15,618 MiB asignados. Cuatro pares controlados de relevancia de código superaron la comprobación: cálculo SHA-256, manejo de reintentos de bloqueos de base de datos, análisis JSON y normalización portable de rutas obtuvieron puntuaciones superiores a sus controles no relacionados. Son controles básicos de ejecución, no un sustituto de una evaluación amplia de recuperación con etiquetas humanas.

La medición de candidatos utilizó prompts completos de 100 a 211 tokens sobre fragmentos deterministas de código en varios lenguajes. «Primera» incluye el primer uso de esa estructura de candidatos dentro del proceso; «repetición» repite inmediatamente la misma estructura cuando los kernels y el asignador ya están preparados.

| Candidatos | Lotes | Segundos, primera | Segundos, repetición | Candidatos/s, repetición | Máximo asignado, MiB | Máximo reservado, MiB |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 64 | 4 | 1.877 | 0.918 | 69.680 | 15,969 | 16,094 |
| 128 | 8 | 3.584 | 1.736 | 73.720 | 15,973 | 16,094 |
| 256 | 16 | 5.057 | 3.471 | 73.750 | 15,973 | 16,094 |

La prueba exacta de contexto completo usó la vía pública real de puntuación y un documento neutral repetido que hizo que el envoltorio completo, la consulta y el documento sumaran exactamente 32,768 tokens, sin truncamiento. La primera llamada tardó 4.197 segundos y la repetida 4.033 segundos; ambas devolvieron la misma puntuación finita en el límite Float32. La memoria GPU máxima fue de 18,971 MiB asignados y 20,192 MiB reservados, dejando 12,415 MiB sin reservar de los 32,607 MiB de VRAM informados.

Cerrar el entorno de ejecución liberó dentro del proceso el 99.948% de la asignación cargada; los 8.125 MiB asignados y 20 MiB reservados restantes pertenecían al contexto CUDA del proceso y desaparecieron cuando terminó el proceso de medición. El resultado valida el perfil seleccionado del reclasificador de 32,768 tokens en la GPU de referencia de 32 GB. También muestra por qué la búsqueda solo semántica sigue siendo el modo explícito más rápido: una solicitud con reclasificación debe agregar el tiempo de cambio de modelo y puntuación de candidatos a la generación de representaciones y la recuperación por coseno.

<a id="representative-code-corpus"></a>

## Corpus representativo de código

La medición de proyección omitió líneas vacías, pero conservó líneas solo de comentarios, con código y mixtas. La selección usó hashes estables y cuotas por lenguaje, excluyó áreas privadas del proyecto, generadas, de dependencias, compilación, caché y control de versiones, y no siguió enlaces ni uniones.

C++, C# y Rust no estaban presentes en el repositorio examinado. Sus filas provinieron de ejemplos básicos escritos deliberadamente en varios lenguajes y que cubrían cinco comportamientos: SHA-256, contención en una raíz, acotación numérica, conteo de líneas no vacías y productos escalares de vectores. Las filas JavaScript provinieron de tres archivos de pruebas o arneses de ejecución bajo control de versiones, no de resultados compilados.

| Lenguaje | Líneas del repositorio bajo control de versiones | Líneas de ejemplos controlados | Total seleccionado |
| --- | ---: | ---: | ---: |
| C++ | 0 | 16 | 16 |
| C# | 0 | 16 | 16 |
| HTML | 80 | 0 | 80 |
| JavaScript | 80 | 0 | 80 |
| Python | 900 | 0 | 900 |
| Rust | 0 | 17 | 17 |
| TypeScript | 850 | 0 | 850 |
| **Total** | **1,910** | **49** | **1,959** |

El corpus contenía 137 líneas solo de comentarios y 1,822 líneas con código o mixtas. Usó 16 consultas de intención en lenguaje natural y 28 consultas de código fuente.

Las filas C++/C#/Rust demuestran que el flujo de medición pudo procesar esas sintaxis; no son evidencia del repositorio ni una validación amplia de calidad por lenguaje. La evidencia representativa tiene mayor peso de Python y TypeScript.

<a id="why-compact-sign-bit-vectors-were-rejected-as-the-default"></a>

## Por qué se rechazaron los vectores compactos de bits de signo como opción predeterminada

La referencia canónica fue la salida Float32 normalizada del modelo, de 4,096 dimensiones. El experimento compacto conservó las primeras 4,096, 2,048 o 1,024 dimensiones Matryoshka, volvió a normalizar, convirtió cada valor en un bit de signo y ordenó por distancia de Hamming.

| Contexto de línea | Bits de signo | Coincidencia exacta de los 10 primeros Float32 | Los 10 primeros Float32 completos encontrados entre 256 | Contenido empaquetado |
| --- | ---: | ---: | ---: | ---: |
| Solo objetivo | 4,096 | 85.45% | 100.00% | 512 bytes |
| Solo objetivo | 2,048 | 77.73% | 100.00% | 256 bytes |
| Solo objetivo | 1,024 | 71.14% | 100.00% | 128 bytes |
| Firma y vecinos | 4,096 | 76.82% | 100.00% | 512 bytes |
| Firma y vecinos | 2,048 | 70.45% | 100.00% | 256 bytes |
| Firma y vecinos | 1,024 | 62.27% | 98.41% | 128 bytes |

«Los 10 primeros completos encontrados entre 256» mide la recuperación de candidatos: si un reclasificador posterior todavía podría recibir los diez candidatos preferidos de la referencia Float32 después de recuperar 256 candidatos compactos. No significa que los vectores compactos conservaran el orden de referencia. La coincidencia exacta de los 10 primeros muestra directamente la pérdida de orden.

Las representaciones compactas podrían servir para un índice de candidatos a gran escala aprobado por separado; Float32 completo conserva la salida decimal real del modelo elegido y evita que la opción predeterminada dependa de una ventana de recuperación mucho más amplia para recuperar candidatos desplazados.

<a id="why-the-deterministic-lane-was-removed"></a>

## Por qué se eliminó la vía determinista

El experimento determinista transformó mediante hash los tokens normalizados, pares de tokens adyacentes y la estructura de las líneas en huellas binarias, y las comparó con clasificaciones exactas de Jaccard sobre características.

| Bits de huella | Coincidencia exacta de los 10 primeros | Los 10 primeros exactos encontrados entre 256 | Recuperación de ejemplos controlados entre 20 |
| ---: | ---: | ---: | ---: |
| 256 | 26.12% | 63.06% | 13.33% |
| 512 | 36.73% | 76.12% | 23.33% |
| 1,024 | 46.33% | 96.53% | 52.86% |

Incluso la huella de 1,024 bits perdió el 3.47% de sus propios vecinos exactos de características después de 256 candidatos y recuperó solo el 52.86% de los ejemplos controlados de comportamiento entre 20 resultados. Además, medía semejanza de tokens y estructura, no intención semántica.

Una huella determinista versionada sigue siendo una posible alternativa sin modelo para quienes no puedan ejecutar modelos locales, pero no forma parte del esquema v1, del flujo predeterminado de búsqueda ni de la fusión de clasificaciones.

<a id="line-context-result"></a>

## Resultado del contexto de línea

La medición histórica comparó una línea objetivo con prefijo de lenguaje frente a una entrada con firma y vecinos. El contexto vecino duplicó el tiempo de codificación y provocó que un vector almacenado cambiara cuando cambiaba el código circundante.

| Métrica histórica | Solo objetivo | Firma y vecinos |
| --- | ---: | ---: |
| Codificación del corpus Qwen | 7.21 s | 14.77 s |
| Los 10 primeros Qwen completos encontrados entre 256 con 1,024 bits de signo | 100.00% | 98.41% |

Por lo tanto, la entrada de línea persistente aprobada es `target-source-only-v1`: la línea física objetivo decodificada exacta, sin terminador de línea, etiqueta de lenguaje, ruta, nombre de archivo, firma ni vecinos. La búsqueda incorpora la ruta actual y una ventana acotada de la fuente solo después de recuperar los candidatos.

Como la entrada histórica de solo objetivo incluía una etiqueta de lenguaje, la activación requiere una comparación local enfocada y sin red antes de promover la política de línea sin procesar. Una limitación es que una función extremadamente larga puede dejar su firma fuera de la ventana acotada.

<a id="llamacpp-equivalence"></a>

## Equivalencia de llama.cpp

El modelo canónico BF16 de Transformers y el GGUF F16 oficial se evaluaron sobre 16 contextos de código con las 4,096 dimensiones completas. Ambas matrices se normalizaron en Float64 antes de compararlas por coseno.

| Medida | Resultado |
| --- | ---: |
| Coseno de pares, mínimo | 0.99984701 |
| Coseno de pares, promedio | 0.99987753 |
| Coseno de pares, máximo | 0.99991011 |
| Diferencia absoluta de la matriz de similitud entre pares, promedio | 0.00157560 |
| Diferencia absoluta de la matriz de similitud entre pares, máximo | 0.00488654 |

El GGUF F16 oficial es suficientemente equivalente para admitir llama.cpp como entorno local de generación. Transformers sigue siendo la referencia canónica de validación: los pesos del punto de control permanecen en BF16, mientras la representación agrupada se convierte antes del límite de normalización y salida Float32.

<a id="float32-turso-storage-calibration"></a>

## Calibración de almacenamiento Float32 en Turso

La calibración insertó 10,000 vectores de líneas no vacías en una tabla real de vectores de línea `F32_BLOB(4096)` de Turso, con los índices primarios e inversos aprobados. Los datos temporales de prueba se eliminaron después de medir.

| Medición | Resultado |
| --- | ---: |
| Filas de vectores | 10,000 |
| Dimensiones | 4,096 |
| Contenido bruto exacto | 163,840,000 bytes |
| Páginas asignadas de Turso | 168,988,672 bytes |
| Asignación por encima del contenido bruto | 5,148,672 bytes, 3.14% |
| Tamaño máximo de archivos auxiliares | 3,944,983 bytes |
| Asignación conservadora para reconstrucción | 16,899 bytes por vector |

La siguiente tabla multiplica el contenido exacto de 16,384 bytes y la tasa medida de asignación de 16,898.8672 bytes. Los valores asignados son estimaciones lineales, no bases de datos medidas para cada tamaño.

| Vectores de líneas representadas | GB decimales brutos exactos | GiB brutos exactos | GB decimales asignados estimados | GiB asignados estimados |
| ---: | ---: | ---: | ---: | ---: |
| 10,000 | 0.163840 | 0.152588 | 0.168989 | 0.157383 |
| 50,000 | 0.819200 | 0.762939 | 0.844943 | 0.786915 |
| 100,000 | 1.638400 | 1.525879 | 1.689887 | 1.573830 |
| 250,000 | 4.096000 | 3.814697 | 4.224717 | 3.934574 |
| 500,000 | 8.192000 | 7.629395 | 8.449434 | 7.869148 |
| 1,000,000 | 16.384000 | 15.258789 | 16.898867 | 15.738297 |

Estas estimaciones cubren las tablas de contenido de vectores de línea y sus índices medidos. Agregue un vector por cada archivo completo elegible; luego el inventario normalizado de auditoría, historiales, perfiles, estados, otros índices, la sobrecarga habitual de base de datos y los artefactos de modelos instalados.

No existe un límite arbitrario de tamaño de base de datos. `manage vector rebuild` usa las cantidades actuales exactas de archivos elegibles y líneas no vacías, el mayor valor entre la calibración distribuida y la calibración local ponderada, las páginas reutilizables de la base de datos y el espacio temporal medido para proyectar el espacio libre requerido antes de generar.

Agent Kaizen almacena un vector Float32 de 4,096 dimensiones, que requiere 16 KiB, por cada línea fuente no vacía representada. Un millón de líneas representadas requiere 15.259 GiB de contenido vectorial bruto antes de la sobrecarga de base de datos; `manage vector rebuild` informa una proyección específica del repositorio antes de generar. La cantidad de tokens afecta el costo de generación y el contexto del modelo, no el tamaño fijo de almacenamiento de cada vector. La reclasificación agrega requisitos de ejecución y artefactos del modelo, pero no almacena vectores por línea ni puntuaciones persistentes de relevancia.

<a id="search-and-reranking"></a>

## Búsqueda y reclasificación

La búsqueda semántica representa la consulta, aplica los filtros de directorio, extensión y tipo de línea elegidos por el propietario y realiza una comparación exacta por coseno en Turso dentro de un único perfil activo compatible.

La búsqueda de líneas que prioriza calidad recupera por defecto 128 candidatos por coseno, descarga el modelo de representaciones, carga `Qwen3-Reranker-8B` y puntúa ventanas acotadas de la fuente. Devuelve 20 resultados por defecto. El límite de candidatos es 256; la línea objetivo nunca se trunca para ajustarse a la entrada del reclasificador.

Los límites predeterminados de la consulta y del prompt completo del reclasificador son ambos de 32,768 tokens. El conteo completo incluye envoltorio, instrucción, consulta, metadatos, objetivo y vecinos. Los candidatos se ordenan por longitud en tokens y se agrupan en lotes de hasta 16 con un presupuesto de trabajo de 32,768 tokens con relleno; así, un candidato cercano al límite se ejecuta solo sin reducir su contexto disponible.

La búsqueda de archivos usa su tabla separada de vectores de archivos y no reclasifica archivos completos en v1, porque un archivo elegible puede acercarse al límite de 32,768 tokens del archivo completo.

Las puntuaciones del reclasificador son efímeras. La reclasificación agrega ejecución y almacenamiento de artefactos del modelo, pero no otra vía vectorial persistente ni un registro de resultados.

<a id="limits-and-activation-gates"></a>

## Límites y condiciones de activación

- Esta fue una medición de fidelidad de proyección y almacenamiento, no una evaluación amplia de búsqueda semántica con etiquetas humanas.
- Float32 completo conserva la salida del modelo, pero no demuestra que cada resultado semántico coincida con la preferencia humana.
- El corpus representativo tenía mayor peso de Python y TypeScript; C++, C# y Rust usaron ejemplos controlados pequeños.
- La entrada aprobada de línea sin procesar todavía requiere su comparación local enfocada de activación sin red.
- La calidad y latencia de recuperación de extremo a extremo sobre el repositorio actual, los estados de fallo de vectores de archivos y la transición completa entre el modelo de representaciones y el reclasificador todavía requieren mediciones enfocadas de activación; arriba se miden la carga independiente del reclasificador, su escalamiento por candidatos, el contexto completo exacto y la descarga.
- La referencia de 16 GB para representaciones de entradas cortas no garantiza contexto completo; la activación durante la instalación debe demostrar el perfil seleccionado de 32,768 tokens en el hardware real.
- La búsqueda exacta Float32 sin índices puede volverse costosa en repositorios muy grandes; no hay ningún índice ANN ni caché duplicada de vectores aprobados en v1.
- Los tiempos y la memoria temporal de ejecución dependen de la máquina y de la versión del motor.

<a id="primary-sources"></a>

## Fuentes primarias

- [Anuncio de Qwen3 Embedding](https://qwen.ai/blog?id=qwen3-embedding)
- [Repositorio de Qwen3 Embedding](https://github.com/QwenLM/Qwen3-Embedding)
- [Ficha del modelo Qwen3-Embedding-8B](https://huggingface.co/Qwen/Qwen3-Embedding-8B)
- [Archivos GGUF oficiales de Qwen3-Embedding-8B](https://huggingface.co/Qwen/Qwen3-Embedding-8B-GGUF/tree/main)
- [Ficha del modelo Qwen3-Reranker-8B](https://huggingface.co/Qwen/Qwen3-Reranker-8B)
- [Documentación del servidor llama.cpp](https://github.com/ggml-org/llama.cpp/blob/master/tools/server/README.md)

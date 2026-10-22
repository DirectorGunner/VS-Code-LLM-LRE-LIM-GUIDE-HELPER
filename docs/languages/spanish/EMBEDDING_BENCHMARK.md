<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
> Traducción de consulta al español sudamericano. El documento original y las instrucciones vigentes conservan su autoridad; esta copia no constituye una fuente ejecutable de gobernanza.
>
> Fuente: [docs/EMBEDDING_BENCHMARK.md](../../EMBEDDING_BENCHMARK.md) · SHA-256: `bd147cb617266ccdd21b3a3d42fe91b8c6bbd73f0dd3fcbe37e5a0347eaf4fe8` · [Índice en español](INDEX.md)

<a id="embedding-model-benchmark-why-f2llm-v2-17b-is-the-default"></a>

# Comparación de modelos de representaciones vectoriales: por qué `F2LLM-v2-1.7B` es el predeterminado

El modelo predeterminado se eligió mediante una **comparación A-B medida de recuperación sobre el flujo real de Kaizen**, no por afirmaciones de clasificaciones de proveedores. Ambos candidatos se ejecutaron de extremo a extremo y se evaluaron con etiquetas reales de relevancia.

<a id="method"></a>

## Método

- **Fidelidad al flujo.** Cada modelo representa el corpus y las consultas mediante el backend `sentence-transformers` de Kaizen, ejecutado dentro del proceso; la recuperación se ordena por distancia coseno, calculada con `vector_distance_cos` de Turso (validada directamente en SciFact; los barridos mayores usan coseno vectorizado de numpy, que produce clasificaciones idénticas).
- **Etiquetas reales.** Tres conjuntos estándar de recuperación de [BeIR](https://github.com/beir-cellar/beir), con sus `qrels` publicados, evaluados mediante **NDCG@10** graduado (también MRR@10 / Recall@10): **SciFact** (verificación de afirmaciones científicas, 300 consultas de prueba / 5,183 documentos), **NFCorpus** (médico, 323 / 3,633), **FiQA** (preguntas y respuestas financieras, 648 / 57,638).
- **Instrucción de consulta.** F2LLM está ajustado para seguir instrucciones e incluye un prompt `query`. Se mide tanto **como lo ejecuta hoy el backend** (Kaizen aplica automáticamente la instrucción a las consultas; los documentos no reciben prompts) como **sin** ningún prompt, para aislar el aporte de la instrucción. `granite` no necesita prompt.

El método anterior está completamente especificado, de modo que las cifras son reproducibles: genere representaciones de cada corpus BeIR y sus consultas con el modelo y `KAIZEN_EMBED_BACKEND=sentence-transformers`, ordene por coseno y evalúe `NDCG@10` frente a los `qrels` publicados (las consultas de F2LLM llevan el prompt `query` de `config_sentence_transformers.json`; los documentos no llevan ninguno).

<a id="results-ndcg10-higher-is-better"></a>

## Resultados: NDCG@10 (un valor mayor es mejor)

| Modelo | dim | SciFact | NFCorpus | FiQA | **promedio** |
|---|---|---|---|---|---|
| `granite-embedding-311m-multilingual-r2` | 768 | **0.7081** | 0.3113 | 0.3947 | 0.4714 |
| `F2LLM-v2-1.7B` (sin prompt) | 2048 | 0.6573 | 0.3239 | 0.4763 | 0.4858 |
| **`F2LLM-v2-1.7B` (con instrucción de consulta)** | 2048 | 0.6700 | **0.3635** | **0.5218** | **0.5184** |
| `F2LLM-v2-1.7B` (con instrucción, truncado a 768) | 768 | 0.6468 | 0.3573 | 0.5177 | 0.5073 |

Δ NDCG@10 frente a `granite` (F2LLM con su instrucción): **SciFact -0.038, NFCorpus +0.052, FiQA +0.127, promedio +0.047.**

<a id="why-f2llm-was-chosen"></a>

## Por qué se eligió F2LLM

- **Mejor recuperación en conjunto.** Gana en dos de los tres conjuntos y obtiene **+0.047 NDCG@10 en promedio**, con una ventaja clara en FiQA (**+0.127**). Incluso sin su prompt supera ligeramente a granite en promedio.
- **La instrucción de consulta amplía la ventaja** (+0.013/+0.040/+0.046 en SciFact/NFCorpus/FiQA frente a la ejecución sin prompt), por lo que el backend ahora la aplica automáticamente a las consultas. Sin ella, la ventaja promedio de F2LLM se reduce a +0.014 y su desventaja en SciFact aumenta.
- **Cumple los mismos requisitos que granite:** apache-2.0, reciente (F2LLM 2026-03, granite 2026-04), multilingüe (~80 idiomas), carga limpia con `sentence-transformers` (sin `trust_remote_code`), y cabe en el presupuesto de 12 GB (~3.4 GB).

El resultado **depende del dominio**, y el documento lo declara: `granite` gana en **SciFact** (recuperación de afirmaciones científicas), donde un codificador doble compacto ModernBERT tiene un desempeño muy sólido. F2LLM gana en las tareas de preguntas y respuestas que se acercan más a la recuperación general de evidencia.

<a id="runner-up-and-tradeoffs"></a>

## Segunda opción y compromisos

`ibm-granite/granite-embedding-311m-multilingual-r2` sigue siendo la alternativa recomendada y se selecciona cambiando una sola línea:

```text
KAIZEN_EMBED_MODEL=ibm-granite/granite-embedding-311m-multilingual-r2
```

Prefiéralo cuando el corpus sea científico o se base en afirmaciones, o cuando necesite un consumo mucho menor: **~0.62 GB frente a ~3.4 GB**, **768 dimensiones frente a 2048** (vectores ≈2.7× más pequeños y ANN más rápida), sin un prompt de consulta que administrar.

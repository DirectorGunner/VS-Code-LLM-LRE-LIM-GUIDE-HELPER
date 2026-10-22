# Qwen3 code-vector research: full Float32 fidelity and capacity

## Decision

Agent Kaizen uses unquantized `Qwen/Qwen3-Embedding-8B` at its native 4,096 dimensions, retains the checkpoint's declared weight dtype, casts the pooled embedding to Float32 before normalization, and stores each persistent file or line embedding as Turso `F32_BLOB(4096)`.

The default persistent lane does not truncate dimensions, quantize the stored values, convert values to sign bits, or add a deterministic fingerprint. `Qwen3-Reranker-8B` is a separate query-time model: it retains checkpoint-native weights, converts only its selected yes/no logits to Float32 before softmax, produces ephemeral relevance scores, and stores no vectors or search-result rows.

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

This is a quality-first choice. Earlier compact-vector and deterministic experiments remain useful evidence, but their loss of ordering fidelity and semantic quality does not justify making either representation the default.

## What is stored

| Data | Persistent Turso representation |
| --- | --- |
| Eligible whole code file | One `F32_BLOB(4096)` embedding plus a status row keyed to the current source SHA-256 |
| Every nonblank physical source line | One `F32_BLOB(4096)` embedding keyed to stable file and line identities |
| Blank line | Inventory row only; no vector |
| Reranker output | Nothing persistent; scores exist only for the current query |
| Source text | Not duplicated in Turso |

One `F32_BLOB(4096)` contains 4,096 32-bit values and therefore has exactly 16,384 raw vector bytes, or 16 KiB. File vectors and line vectors have the same payload size.

The current audit inventory, hashes, classifications, histories, profile metadata, indexes, and database pages add storage beyond the vector payload. `manage vector rebuild` measures the current eligible file and line counts and presents a repository-specific capacity projection before initial bulk generation.

## Model and runtime baseline

| Item | Measured configuration |
| --- | --- |
| Run date | 2026-07-25 |
| Host OS | Windows 11, AMD64 |
| GPU | NVIDIA GeForce RTX 5090, 32,607 MiB VRAM |
| System memory | 95.37 GiB |
| Python | Kaizen Python 3.12 virtual environment |
| PyTorch | 2.11.0+cu128 |
| Transformers | 5.13.0 |
| Sentence Transformers | 5.6.0 |
| llama.cpp | b10069, CUDA 13.3 Windows build |
| Canonical model | `Qwen/Qwen3-Embedding-8B`, BF16 revision `1d8ad4ca9b3dd8059ad90a75d4983776a23d44af` |
| Canonical reranker | `Qwen/Qwen3-Reranker-8B`, BF16 revision `77d193c791ed757ca307ee72715aa132723da912` |
| Deployment comparison | Official Qwen3-Embedding-8B F16 GGUF revision `69d0e58a13e463cd99a9b83e3f5fee7c10265fab` |
| F16 GGUF SHA-256 | `9a2dfcc2e867828909456dd52a69e3775b677bdce1816f7cc55f3657393e7e53` |
| Peak embedding-model smoke allocation | 14,433 MiB GPU memory |
| Full-context validation date | 2026-07-27 |
| Full-context attention | cuDNN scaled-dot-product attention with explicit grouped-query head expansion |
| Full-context input | Exactly 32,768 tokens |
| Full-context inference | 4.638 seconds |
| Full-context GPU memory | 17,786 MiB peak allocated; 19,020 MiB peak reserved |

The measured short-input embedding smoke run supports a quality-first 16 GB VRAM baseline, while the reference full-ceiling result shows that a 32,768-token call can require more memory. The full-context profile explicitly expands Qwen grouped-query heads and forces cuDNN scaled-dot-product attention; it refuses activation when that bounded-memory path is unavailable instead of falling back to quadratic math attention. Installation activation benchmarks the selected profile at its full ceiling on the actual machine. A lower-resource model is an explicit user-selected alternative; Agent Kaizen never silently downgrades, quantizes, offloads, or replaces the selected profile.

Embedding and reranking run sequentially. Both runtimes disable inference cache and reject parameter recasting or CPU/disk/meta offload. The reranker computes only the final-token vocabulary logits needed for its yes/no score, converts those selected logits to Float32 before softmax, and discards the result after the request. The embedder is unloaded before the reranker is loaded, so the default does not assume both 8B models fit in VRAM concurrently; machines with more VRAM still use this deterministic lifecycle. Forced-FP32 weights or RAM offload require a separately named, explicitly selected, hardware-benchmarked profile.

## Qwen3-Reranker-8B hardware benchmark

The exact immutable reranker snapshot contained 13 runtime files totaling 16,393,057,880 bytes, or 15.267 GiB, and every file passed SHA-256 verification before loading. The benchmark used the same Windows 11 RTX 5090 host, PyTorch 2.11.0+cu128, Transformers 5.13.0, native BF16 checkpoint parameters, registered cuDNN attention, disabled inference cache, no quantization, and no CPU, disk, or meta-device offload.

Process-cold model loading with warm filesystem cache took 10.289 seconds and left 15,618 MiB allocated. Four controlled code-relevance pairs passed: SHA-256 calculation, database-lock retry handling, JSON parsing, and portable path normalization each scored above its unrelated control. These are runtime sanity controls, not a substitute for a large human-labeled retrieval evaluation.

The candidate benchmark used complete prompts of 100 through 211 tokens over deterministic cross-language code fragments. “First” includes the first use of that candidate shape in the process; “repeat” immediately repeats the same shape after kernels and allocator state are warm.

| Candidates | Batches | First seconds | Repeat seconds | Repeat candidates/s | Peak allocated MiB | Peak reserved MiB |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 64 | 4 | 1.877 | 0.918 | 69.680 | 15,969 | 16,094 |
| 128 | 8 | 3.584 | 1.736 | 73.720 | 15,973 | 16,094 |
| 256 | 16 | 5.057 | 3.471 | 73.750 | 15,973 | 16,094 |

The exact full-context test used the real public scoring path and a neutral repeated document that made the complete wrapper, query, and document exactly 32,768 tokens without truncation. The first call took 4.197 seconds and the repeated call took 4.033 seconds; both returned the identical finite Float32-boundary score. Peak GPU memory was 18,971 MiB allocated and 20,192 MiB reserved, leaving 12,415 MiB of the reported 32,607 MiB VRAM unreserved.

Closing the runtime released 99.948% of its loaded allocation inside the process; the remaining 8.125 MiB allocated and 20 MiB reserved belonged to the CUDA process context and disappeared when the benchmark process exited. The result validates the selected 32,768-token reranker profile on the reference 32 GB GPU. It also shows why semantic-only search remains the faster explicit mode: a reranked request must add model transition time and candidate scoring to embedding and cosine retrieval.

## Representative code corpus

The projection benchmark omitted blank lines but retained comment-only, code-bearing, and mixed lines. Selection used stable hashes and language quotas, excluded project-private, generated, dependency, build, cache, and VCS areas, and did not follow links or junctions.

C++, C#, and Rust were absent from the scanned repository. Their rows came from deliberately authored cross-language smoke fixtures covering five behaviors: SHA-256, root containment, numeric clamping, nonblank counting, and vector dot products. JavaScript rows came from three tracked test/runtime-harness files rather than compiled output.

| Language | Tracked repository lines | Controlled fixture lines | Total selected |
| --- | ---: | ---: | ---: |
| C++ | 0 | 16 | 16 |
| C# | 0 | 16 | 16 |
| HTML | 80 | 0 | 80 |
| JavaScript | 80 | 0 | 80 |
| Python | 900 | 0 | 900 |
| Rust | 0 | 17 | 17 |
| TypeScript | 850 | 0 | 850 |
| **Total** | **1,910** | **49** | **1,959** |

The corpus contained 137 comment-only lines and 1,822 code-bearing or mixed lines. It used 16 natural-language intent queries and 28 source-code queries.

The C++/C#/Rust rows prove that the benchmark pipeline handled those syntaxes; they are not repository evidence or broad language-quality validation. The representative evidence is weighted toward Python and TypeScript.

## Why compact sign-bit vectors were rejected as the default

The canonical reference was the model's normalized 4,096-dimensional Float32 output. The compact experiment retained the first 4,096, 2,048, or 1,024 Matryoshka dimensions, normalized again, converted each value to one sign bit, and ranked by Hamming distance.

| Line context | Sign bits | Exact Float32 top-10 overlap | Full Float32 top 10 found within 256 | Packed payload |
| --- | ---: | ---: | ---: | ---: |
| Target only | 4,096 | 85.45% | 100.00% | 512 bytes |
| Target only | 2,048 | 77.73% | 100.00% | 256 bytes |
| Target only | 1,024 | 71.14% | 100.00% | 128 bytes |
| Signature plus neighbors | 4,096 | 76.82% | 100.00% | 512 bytes |
| Signature plus neighbors | 2,048 | 70.45% | 100.00% | 256 bytes |
| Signature plus neighbors | 1,024 | 62.27% | 98.41% | 128 bytes |

“Full top 10 found within 256” measures candidate recall: whether a later reranker could still receive the Float32 baseline's ten preferred candidates after retrieving 256 compact candidates. It does not mean the compact vectors preserved the baseline ranking. The exact top-10 overlap shows the ordering loss directly.

The compact representations could be useful for a separately approved large-scale candidate index, but full Float32 preserves the selected model's actual decimal output and avoids making the default depend on a much wider retrieval window to recover displaced candidates.

## Why the deterministic lane was removed

The deterministic experiment hashed normalized tokens, adjacent-token pairs, and line shape into binary fingerprints and compared them with exact feature-Jaccard rankings.

| Fingerprint bits | Exact top-10 overlap | Exact top 10 found within 256 | Controlled-fixture recall at 20 |
| ---: | ---: | ---: | ---: |
| 256 | 26.12% | 63.06% | 13.33% |
| 512 | 36.73% | 76.12% | 23.33% |
| 1,024 | 46.33% | 96.53% | 52.86% |

Even the 1,024-bit fingerprint missed 3.47% of its own exact feature neighbors after 256 candidates and recovered only 52.86% of controlled behavior fixtures within 20 results. More importantly, it measured token and structural likeness rather than semantic intent.

A versioned deterministic fingerprint remains a possible no-model alternative for users unable to run local models, but it is not part of the v1 schema, default search pipeline, or rank fusion.

## Line-context result

The historical benchmark compared a language-prefixed target line with a signature-and-neighbor input. Neighbor context doubled encoding time and caused a stored vector to change when surrounding source changed.

| Historical metric | Target only | Signature plus neighbors |
| --- | ---: | ---: |
| Qwen corpus encoding | 7.21 s | 14.77 s |
| Qwen full top 10 found within 256 at 1,024 sign bits | 100.00% | 98.41% |

The approved persistent line input is therefore `target-source-only-v1`: the exact decoded physical target line without its newline terminator, language label, path, filename, signature, or neighbors. Search hydrates current path and a bounded source window only after candidate retrieval.

Because the historical target-only input included a language label, activation requires a focused local no-network comparison before the raw-line policy is promoted. A limitation is that an extremely long function may place its signature outside the bounded window.

## llama.cpp equivalence

The canonical Transformers BF16 model and official F16 GGUF were evaluated on 16 code contexts at the full 4,096 dimensions. Both matrices were normalized in Float64 before cosine comparison.

| Measure | Result |
| --- | ---: |
| Paired cosine, minimum | 0.99984701 |
| Paired cosine, mean | 0.99987753 |
| Paired cosine, maximum | 0.99991011 |
| Pairwise similarity-matrix absolute delta, mean | 0.00157560 |
| Pairwise similarity-matrix absolute delta, maximum | 0.00488654 |

The official F16 GGUF is sufficiently equivalent to support llama.cpp as a local generation runtime. Transformers remains the canonical validation baseline: the checkpoint weights remain BF16 while the pooled embedding is cast before the Float32 normalization/output boundary.

## Float32 Turso storage calibration

The storage calibration inserted 10,000 nonblank-line vectors into an actual Turso `F32_BLOB(4096)` line-vector table with the approved primary and reverse indexes. The transient fixture was removed after measurement.

| Measurement | Result |
| --- | ---: |
| Vector rows | 10,000 |
| Dimensions | 4,096 |
| Exact raw payload | 163,840,000 bytes |
| Allocated Turso pages | 168,988,672 bytes |
| Allocation above raw payload | 5,148,672 bytes, 3.14% |
| Peak companion-file footprint | 3,944,983 bytes |
| Conservative rebuild allocation | 16,899 bytes per vector |

The following table multiplies the exact 16,384-byte payload and the measured 16,898.8672-byte allocation rate. The allocated values are linear estimates, not measured databases at every size.

| Embedded line vectors | Exact raw decimal GB | Exact raw GiB | Estimated allocated decimal GB | Estimated allocated GiB |
| ---: | ---: | ---: | ---: | ---: |
| 10,000 | 0.163840 | 0.152588 | 0.168989 | 0.157383 |
| 50,000 | 0.819200 | 0.762939 | 0.844943 | 0.786915 |
| 100,000 | 1.638400 | 1.525879 | 1.689887 | 1.573830 |
| 250,000 | 4.096000 | 3.814697 | 4.224717 | 3.934574 |
| 500,000 | 8.192000 | 7.629395 | 8.449434 | 7.869148 |
| 1,000,000 | 16.384000 | 15.258789 | 16.898867 | 15.738297 |

These estimates cover line-vector payload tables and their measured indexes. Add one vector for every eligible whole file, then add the normalized audit inventory, histories, profiles, statuses, other indexes, ordinary database overhead, and installed model artifacts.

There is no arbitrary database-size ceiling. `manage vector rebuild` uses exact current eligible file and nonblank-line counts, the larger of shipped or local weighted calibration, reusable database pages, and the measured temporary footprint to project required free space before generation.

Agent Kaizen stores one 4,096-dimensional Float32 vector, requiring 16 KiB, for every embedded nonblank source line. One million embedded lines require 15.259 GiB of raw vector payload before database overhead; `manage vector rebuild` reports a repository-specific projection before generation. Token count affects generation cost and model context, not the fixed storage size of each vector. Reranking adds model runtime and artifact requirements but does not store per-line vectors or persistent relevance scores.

## Search and reranking

Semantic search embeds the query, applies owner-selected directory, extension, and line-kind filters, and performs exact Turso cosine comparison within one compatible active profile.

Quality-first line search retrieves 128 cosine candidates by default, unloads the embedder, loads `Qwen3-Reranker-8B`, and scores bounded source windows. It returns 20 results by default. The candidate ceiling is 256; the target line is never truncated to fit the reranker input.

The default query and complete reranker prompt ceilings are both 32,768 tokens. The complete count includes the wrapper, instruction, query, metadata, target, and neighbors. Candidates are sorted by token length and grouped into batches of at most 16 under a 32,768 padded-token work budget, so a near-ceiling candidate runs alone without reducing its available context.

File search uses its separate file-vector table and does not rerank whole files in v1 because an eligible file may approach the 32,768-token whole-file ceiling.

Reranker scores are ephemeral. Reranking adds runtime and model-artifact storage, but it does not add another persistent vector lane or a result ledger.

## Limits and activation gates

- This was a projection-fidelity and storage benchmark, not a large human-labeled semantic-search evaluation.
- Full Float32 preserves model output but does not prove that every semantic result matches human preference.
- The representative corpus was weighted toward Python and TypeScript; C++, C#, and Rust used small controlled fixtures.
- The approved raw-line input still requires its focused local no-network activation comparison.
- End-to-end current-repository retrieval quality and latency, file-vector failure states, and the complete embedder-to-reranker transition still require focused activation benchmarks; standalone reranker loading, candidate scaling, exact full context, and unloading are measured above.
- The 16 GB short-input embedding baseline is not a full-context guarantee; installation activation must prove the selected 32,768-token profile on the actual hardware.
- Exact unindexed Float32 search may become expensive on very large repositories; no ANN index or duplicate vector cache is approved in v1.
- Timing and temporary runtime memory are host- and engine-version-dependent.

## Primary sources

- [Qwen3 Embedding announcement](https://qwen.ai/blog?id=qwen3-embedding)
- [Qwen3 Embedding repository](https://github.com/QwenLM/Qwen3-Embedding)
- [Qwen3-Embedding-8B model card](https://huggingface.co/Qwen/Qwen3-Embedding-8B)
- [Official Qwen3-Embedding-8B GGUF files](https://huggingface.co/Qwen/Qwen3-Embedding-8B-GGUF/tree/main)
- [Qwen3-Reranker-8B model card](https://huggingface.co/Qwen/Qwen3-Reranker-8B)
- [llama.cpp server documentation](https://github.com/ggml-org/llama.cpp/blob/master/tools/server/README.md)

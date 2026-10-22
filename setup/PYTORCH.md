# PyTorch Backend

PyTorch is an opt-in extra for in-process `sentence-transformers` embeddings. It is intentionally outside the lightweight core install because `torch` plus model weights can be large.

The installer uses the Agent Kaizen shared venv by default:

```text
$DEVROOT/Python/venvs/kaizen
```

Pass `-PythonExe` / `--python-exe` only when you deliberately want to install into a different interpreter.

## Install

```powershell
setup\install-pytorch.ps1            # CUDA torch wheel (GPU-first default)
setup\install-pytorch.ps1 -Cpu       # CPU-only torch
```

```sh
bash setup/install-pytorch.sh        # CUDA torch wheel (GPU-first default)
bash setup/install-pytorch.sh --cpu  # CPU-only torch
```

The installer redirects the HuggingFace cache to the first declared model root, `$DEVMODELS1`, via `HF_HOME` in its own process only, so multi-GB model weights stay outside this repo and land where the model roots say models live. First use of a model may still download weights from HuggingFace.

## Dry Runs

```powershell
setup\install-pytorch.ps1 -ListSteps
setup\install-pytorch.ps1 -PlanOnly -NoNetwork -NoExternalActions -NoUserEnvWrites
setup\install-pytorch.ps1 -SelfTest -NoNetwork -NoExternalActions -NoUserEnvWrites
```

```sh
bash setup/install-pytorch.sh --list-steps
bash setup/install-pytorch.sh --plan-only --no-network --no-external-actions --no-user-env-writes
bash setup/install-pytorch.sh --self-test --no-network --no-external-actions --no-user-env-writes
```

Command logs and setup state live under `$KAIZEN/setup/logs/` and `$KAIZEN/setup/state/`.

## Configure

```text
KAIZEN_EMBED_BACKEND=sentence-transformers
KAIZEN_EMBED_MODEL=codefuse-ai/F2LLM-v2-1.7B
DEVMODELS1=<the directory that holds your models>
```

The default embedder is instruction-tuned: the backend automatically applies the model's query prompt to a query (documents are embedded plain), which is what earns its retrieval lead (see [`docs/EMBEDDING_BENCHMARK.md`](../docs/EMBEDDING_BENCHMARK.md)). Override the query instruction with `KAIZEN_EMBED_QUERY_PROMPT` if needed. A lighter 768-dim alternative that wins scientific-claim retrieval is `ibm-granite/granite-embedding-311m-multilingual-r2`.

## Text generation, reranking, and PII (opt-in, GPU-first)

These in-process backends are advisory and default-sized for a 12 GB GPU. `KAIZEN_TORCH_DEVICE=auto` prefers CUDA and falls back to CPU.

```text
# Local text backend for the local-LLM adapter and the improve lab run judge, no server:
KAIZEN_TEXT_BACKEND=transformers
KAIZEN_LLM_MODEL=Qwen/Qwen3.5-9B        # runner-up: allenai/Olmo-3-7B-Instruct
KAIZEN_TORCH_DEVICE=auto                # auto | cuda | cpu

# Cross-encoder reranker:
KAIZEN_RERANK_BACKEND=sentence-transformers
KAIZEN_RERANK_MODEL=cross-encoder/ettin-reranker-150m-v1

# Advisory PII scanner (verify audit pii_scan); augments, never replaces, the regex redaction gate:
KAIZEN_PII_MODEL=fastino/gliner2-privacy-filter-PII-multi
```

The 9B judge model is lighter served as GGUF Q4_K_M via Ollama; the reranker and PII scanner are sub-1 GB. All model output stays advisory and is never the acceptance authority unless a deterministic verifier confirms. Default model repos are current best-in-class and reviewed on a cadence (the model-freshness review rule is parked in `generation/PENDING_RULES.md`).

## Verify

```powershell
python kaizen.py manage model probe --output_json                             # loads each configured backend
python kaizen.py verify audit pii_scan --input_json scan.json --output_json   # scan.json holds {"prompt": "scan this text"}
```

## Watch the models load

The backends load transiently (a few seconds each) and the judge runs in the Ollama server, so a live test run barely registers on a polling monitor. The native backend monitor opens with:

```powershell
python kaizen.py manage gui monitor --model   # native GUI (system-wide GPU + Ollama panels)
```

`tests\run-backend-tests.cmd` runs a preflight, auto-launches the GUI, runs the live backend tests beneath the inherited test-run root, and holds all four backends resident so the load is visible end-to-end. Retained test-table rows remain intentionally; the runner never writes legacy production test rows or invokes a purge operation.

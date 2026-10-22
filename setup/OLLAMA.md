# Ollama Model Backend

Ollama is an optional local model backend. It can provide:

- the text model that drives the engine's local-LLM adapter;
- advisory LLM-as-judge verdicts from `improve lab run`, which judges a lab contract's proposals against its lab cases (a signal, never a gate).

With nothing configured, the harness stays deterministic and local, with no model network calls.

## Install

1. Install Ollama from <https://ollama.com/download>.
2. Pull the default Agent Kaizen models with the helper:

```powershell
setup\install-ollama.ps1
```

```sh
bash setup/install-ollama.sh
```

The helper points `OLLAMA_MODELS` at `$DEVROOT/Ollama/models`, so weights live outside the repo.

## Dry Runs

```powershell
setup\install-ollama.ps1 -ListSteps
setup\install-ollama.ps1 -PlanOnly -NoNetwork -NoExternalActions -NoUserEnvWrites
setup\install-ollama.ps1 -SelfTest -NoNetwork -NoExternalActions -NoUserEnvWrites
```

```sh
bash setup/install-ollama.sh --list-steps
bash setup/install-ollama.sh --plan-only --no-network --no-external-actions --no-user-env-writes
bash setup/install-ollama.sh --self-test --no-network --no-external-actions --no-user-env-writes
```

Command logs and setup state live under `$KAIZEN/setup/logs/` and `$KAIZEN/setup/state/`.

## Configure

```text
KAIZEN_EMBED_MODEL=hf.co/mradermacher/KaLM-embedding-multilingual-mini-instruct-v2.5-GGUF:Q8_0
KAIZEN_LLM_MODEL=hf.co/unsloth/Qwen3.5-9B-GGUF:Q4_K_M
KAIZEN_EMBED_BASE_URL=http://127.0.0.1:11434/v1
KAIZEN_LLM_BASE_URL=http://127.0.0.1:11434/v1
```

Remote OpenAI-compatible endpoints can be used by setting the corresponding `*_BASE_URL` and `*_API_KEY` environment variables. API keys are read from the environment only and are never stored.

The chat model (`Qwen/Qwen3.5-9B`, apache-2.0, GGUF Q4_K_M ~5.7 GB, ~8 to 11 GB VRAM) doubles as the LLM-as-judge model of `improve lab run`; a runner-up is `allenai/Olmo-3-7B-Instruct`. The judge is advisory only: it never gates acceptance.

## Verify

```powershell
python kaizen.py manage model probe --output_json   # loads each configured backend and probes each enabled endpoint
```

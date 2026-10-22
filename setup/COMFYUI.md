# ComfyUI Backend

Agent Kaizen can run a local ComfyUI server, register ComfyUI workflow graphs with their hashes, and validate them against the server's live node and asset inventory.

ComfyUI is optional. The server, its venv, and its models live outside this repo as a `$DEVROOT` sibling:

```text
$DEVROOT/ComfyUI/
```

The installer uses the Agent Kaizen shared Python as the bootstrap interpreter when available, then creates a dedicated ComfyUI venv under `$DEVROOT/ComfyUI/.venv`.

## Install

```powershell
setup\install-comfyui.ps1       # CPU torch
setup\install-comfyui.ps1 -Gpu  # CUDA torch wheel
```

`-Gpu` alone uses the cu121 wheel index. Blackwell/RTX 50xx systems also need `-CudaIndex https://download.pytorch.org/whl/cu128` (or a newer compatible index).

```sh
bash setup/install-comfyui.sh        # CPU torch
bash setup/install-comfyui.sh --gpu  # CUDA torch wheel
```

The installer clones ComfyUI, creates its venv, installs requirements, and prints start commands. It does not download model weights.

## Dry Runs

```powershell
setup\install-comfyui.ps1 -ListSteps
setup\install-comfyui.ps1 -PlanOnly -NoNetwork -NoExternalActions -NoUserEnvWrites
setup\install-comfyui.ps1 -SelfTest -NoNetwork -NoExternalActions -NoUserEnvWrites
```

```sh
bash setup/install-comfyui.sh --list-steps
bash setup/install-comfyui.sh --plan-only --no-network --no-external-actions --no-user-env-writes
bash setup/install-comfyui.sh --self-test --no-network --no-external-actions --no-user-env-writes
```

Command logs and setup state live under `$KAIZEN/setup/logs/` and `$KAIZEN/setup/state/`.

## Models

Place at least one checkpoint under:

```text
$DEVROOT/ComfyUI/models/checkpoints/
```

Licensing and size make model weights a deliberate manual step.

## Start

```text
# Windows
$DEVROOT/ComfyUI/.venv/Scripts/python.exe  $DEVROOT/ComfyUI/main.py
# Linux/macOS
$DEVROOT/ComfyUI/.venv/bin/python          $DEVROOT/ComfyUI/main.py
```

## Use

```powershell
python kaizen.py manage workflow register --input_json workflow.json --output_json
python kaizen.py manage workflow reconcile --output_json
python kaizen.py manage workflow search --output_json
```

`workflow.json` names the graph, as in `{"path": "<graph file, relative to the tool root>"}`. The graph is a ComfyUI API-format prompt graph, stored as a workflow artifact with its hash. `manage workflow reconcile` probes the server and validates every registered graph against its live node and asset inventory, recording a finding for each graph the server refuses. `manage workflow search` lists the generative runs on record.

## Runtime Ops

`manage runtime` manages the local server. It never installs anything.

```powershell
python kaizen.py manage runtime reconcile --output_json   # runtime + reachability snapshot
python kaizen.py manage runtime start --output_json       # launch the server (detached)
python kaizen.py manage runtime stop --output_json        # stop the server + remove the pidfile
```

The server pidfile and logs live under `runtime/comfyui/` (gitignored). On an RTX 5080 (Blackwell) the ComfyUI venv needs a cu128+ torch wheel.

By default the ComfyUI venv sits at `$DEVROOT/ComfyUI/.venv`. To place it elsewhere (e.g. alongside your other venvs at `$DEVROOT/Python/venvs/comfyui`), pass `-VenvPath` to the installer and set `COMFYUI_VENV` to the same path so the runtime ops find it:

```powershell
setup\install-comfyui.ps1 -Gpu -CudaIndex https://download.pytorch.org/whl/cu128 -VenvPath $env:DEVROOT\Python\venvs\comfyui
setx COMFYUI_VENV $env:DEVROOT\Python\venvs\comfyui
```

`setx` applies to new shells. Open a new shell, or also set `$env:COMFYUI_VENV=$env:DEVROOT+'\Python\venvs\comfyui'` in the current PowerShell session before running the runtime ops.

The installer path and runtime environment override are independent; if they differ, the runtime will not find the moved venv. On Linux, the installer has no venv-relocation flag: create the venv at the target path and `export COMFYUI_VENV=<path>`.

The runtime home (the cloned repo + `models/`) stays at `$DEVROOT/ComfyUI`; only the venv moves.

## Model Approval Flow

Model weights are never downloaded automatically. Consult the registry, get owner approval, place the file, then validate:

```powershell
python kaizen.py scope source search --query model- --output_json       # registry: matching source locks with tier and version
python kaizen.py scope source return --id <lock-id> --output_json   # full detail for one lock, license included (the id comes from the search list)
python kaizen.py manage workflow reconcile --output_json                # each registered graph's unknown nodes and missing assets
```

`manage workflow reconcile` checks each registered graph's node types and referenced model assets against the live `/object_info` and records a finding that names each unknown node type, or each missing asset with its expected `models/` subdir. First live target: `krea/Krea-2-Turbo`; public 12GB-budget fallback for pre-push verification: `Comfy-Org/z_image_turbo`. Place approved checkpoints under:

```text
$DEVROOT/ComfyUI/models/checkpoints/
```

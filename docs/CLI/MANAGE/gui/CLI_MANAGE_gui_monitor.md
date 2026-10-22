# kaizen.py manage gui monitor

[Area index and available verbs](CLI_MANAGE_gui.md).

Opens a monitor window: with --reprose, a campaign's progress, active claims and controls; with --model, the GPU state, running models, recent model calls and an emergency stop. Use when the owner asks to watch a campaign or the local models.

Usage: `kaizen.py manage gui monitor [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--reprose` | flag | select the reprose progress window: campaign progress, active claims, and controls |
| `--model` | flag | select the model monitor window: GPU state, the models running now, recent Kaizen model calls, and a confirmed emergency stop |
| `--campaign-root` | flag | directory holding campaign.json, which the opened window reads |

Example: `kaizen.py manage gui monitor --reprose --campaign-root <path>`

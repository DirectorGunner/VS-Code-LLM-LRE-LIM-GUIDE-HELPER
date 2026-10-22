# Claims and Proof

Every public performance/quality claim, mapped to its source and how to reproduce it.

| Claim (as stated publicly) | Where stated | Source of truth | Reproduce / verify |
| --- | --- | --- | --- |
| Test suite | README Testing | [tests/lane_manifest.py](../tests/lane_manifest.py) | `python tests/run_tests.py --lane core --lane platform` |
| Automatic runtime CI on Windows | README Testing / badge | `windows-current` in [tests.yml](../.github/workflows/tests.yml); genuine Linux and extension runtime jobs require manual development selection | GitHub Actions, every push |
| Cross-agent continuity: Claude Code + Codex, one DB, one CLI | README "Why Not Just Built-In Agent Memory?" | both hosts write through `kaizen.py`; read back with `manage harness status` | `CLAUDE.md` / `AGENTS.md` |
| Blocker resolution binds current investigation evidence | README | `improve blocker_eval create` pins blocker occurrence, task revision, subjects and artifacts; terminal-failure resolution checks that binding | `python kaizen.py improve blocker_eval create --help`; `tests/records/test_blocker_evaluations.py` |
| Local-first; no built-in telemetry | README FAQ | Project records default to `db/`; networked behavior requires setup or explicit feature configuration (model/ComfyUI and vendor agents, fleet sync/control, Git remotes) | inspect `kaizen_components/backends/`, `kaizen_components/comfyui.py`, `kaizen_components/fleet/`, `kaizen_components/orchestration/`, and setup's no-network paths; CI `audit` runs `pip-audit` |

"""Replaceable help for direct runner invocation and bounded campaign runs."""

from __future__ import annotations


TEXT = {
    "runner": (
        "runner executable or exact built-in codex_runner.py/claude_runner.py path; "
        "built-ins receive the project interpreter and campaign scratch arguments "
        "automatically; custom executables must implement the runner protocol"
    ),
    "campaign_root": "the campaign's work folder, work/<campaign ID>; its campaign.json sits in generation/reprose/campaigns/<campaign ID>",
    "run_one": "process one complete page with one worker, then exit without opening a GUI",
    "max_files": "stop after claiming this many files; use 1 with --workers 1 for a one-page trial",
    "monitor_examples": (
        "Windows PowerShell, from the repository root (one page):\n"
        '  & "$env:DEVROOT/Python/venvs/kaizen/Scripts/python.exe" -B `\n'
        "    -m kaizen_components.reprose_engine.monitor.monitor_commands `\n"
        '    --campaign-root "work/<campaign ID>" `\n'
        '    --runner "kaizen_components/reprose_engine/runners/codex_runner.py" `\n'
        "    --run-one\n\n"
        "Replace <campaign ID> with an ID that kaizen.py manage engines reprose --list_campaigns\n"
        "reports. For Claude Code, use "
        "claude_runner.py instead. Runner model, effort, and limits come from configuration.toml;\n"
        "no settings files are edited. An already-open monitor can observe this run.\n"
        "On Linux/macOS, invoke the same module with the project Python interpreter;\n"
        "provider platform requirements still apply."
    ),
    "scheduler_examples": (
        "Windows PowerShell, from the repository root (one page):\n"
        '  & "$env:DEVROOT/Python/venvs/kaizen/Scripts/python.exe" -B `\n'
        "    -m kaizen_components.reprose_engine.coordination.scheduler_commands `\n"
        '    --campaign-root "work/<campaign ID>" `\n'
        '    --runner "kaizen_components/reprose_engine/runners/codex_runner.py" `\n'
        "    --workers 1 --max-files 1\n\n"
        "Replace <campaign ID> with an ID that kaizen.py manage engines reprose --list_campaigns\n"
        "reports; use claude_runner.py for Claude Code. Built-ins need no wrapper script. Runner model, effort, and limits\n"
        "come from configuration.toml; no settings files are edited."
    ),
}


def text(key: str) -> str:
    return TEXT[key]

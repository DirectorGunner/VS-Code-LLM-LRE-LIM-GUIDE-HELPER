"""Local, locked-package, and live-provider release checks."""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path
from typing import Any, Iterable, Mapping


def _matrix() -> Any:
    from tests import release_matrix_checks

    return release_matrix_checks


def prepare_test_context(
    context: Any | None,
    environment: Mapping[str, str] | None,
) -> tuple[Any, dict[str, str], bool]:
    """Resolve one context and validate any caller-supplied child environment."""
    matrix = _matrix()
    owns_context = context is None
    selected = (
        matrix.resolve_test_context(matrix.REPOSITORY_ROOT)
        if context is None
        else context
    )
    if environment is None:
        child_environment = matrix.test_child_environment(selected)
    else:
        inherited = matrix.resolve_test_context(
            matrix.REPOSITORY_ROOT,
            environment=environment,
        )
        if inherited.run_id != selected.run_id or inherited.root != selected.root:
            raise RuntimeError("release child environment does not match its shared test context")
        child_environment = matrix.test_child_environment(selected, base=environment)
    return selected, child_environment, owns_context and selected.outer


def install_and_test(
    *,
    label: str,
    package_root: Path,
    override: str,
    context: Any,
    environment: Mapping[str, str],
    npm: str,
) -> list[Any]:
    matrix = _matrix()
    install = matrix.allocate_test_component(context, "package_install", f"{label}-")
    for name in ("package.json", "package-lock.json", ".npmrc"):
        source = package_root / name
        if source.is_file():
            shutil.copy2(source, install / name)
    install_check = matrix.run_check(
        f"{label}_locked_install",
        (
            npm,
            "ci",
            "--ignore-scripts",
            "--no-audit",
            "--no-fund",
            "--cache",
            context.root / "npm-cache",
        ),
        cwd=install,
        environment=environment,
    )
    if install_check.status != "PASS":
        return [
            install_check,
            matrix.not_run(f"{label}_locked_test", "locked install did not pass"),
        ]
    selected = dict(environment)
    selected[override] = os.fspath((install / "node_modules").resolve(strict=True))
    script = (
        matrix.REPOSITORY_ROOT / "tests" / "extension" / "run-tests.mjs"
        if label == "extension"
        else matrix.REPOSITORY_ROOT / "tests" / "run-claude-worker-tests.mjs"
    )
    return [
        install_check,
        matrix.run_check(
            f"{label}_locked_test",
            (shutil.which("node") or "node", script),
            environment=selected,
        ),
    ]


def locked_node_checks(
    approve_network: bool,
    *,
    include_extension: bool = False,
    context: Any | None = None,
    environment: Mapping[str, str] | None = None,
) -> list[Any]:
    matrix = _matrix()
    development_reason = (
        "extension and Claude-worker validation are in development; "
        "select --include-extension explicitly"
    )
    if not approve_network:
        extension_check = matrix.not_run if include_extension else matrix.inapplicable
        extension_reason = (
            "network package installation lacks separate owner approval"
            if include_extension
            else development_reason
        )
        return [
            extension_check("extension_locked_install", extension_reason),
            extension_check("extension_locked_test", extension_reason),
            extension_check("claude_worker_locked_install", extension_reason),
            extension_check("claude_worker_locked_test", extension_reason),
            matrix.inapplicable(
                "dependency_audit",
                "network dependency audit was not explicitly selected and approved",
            ),
        ]
    context, environment, owns_context = matrix._prepare_test_context(context, environment)
    try:
        checks: list[Any] = []
        if include_extension:
            npm = shutil.which("npm.cmd" if os.name == "nt" else "npm")
            if npm is None:
                reason = "npm prerequisite is unavailable"
                checks.extend((
                    matrix.not_run("extension_locked_install", reason),
                    matrix.not_run("extension_locked_test", reason),
                    matrix.not_run("claude_worker_locked_install", reason),
                    matrix.not_run("claude_worker_locked_test", reason),
                ))
            else:
                worker = (
                    matrix.REPOSITORY_ROOT
                    / "kaizen_components"
                    / "orchestration"
                    / "vendor_workers"
                    / "claude_agent"
                )
                checks.extend(matrix._install_and_test(
                    label="extension",
                    package_root=matrix.REPOSITORY_ROOT / "extension",
                    override="KAIZEN_EXTENSION_NODE_MODULES",
                    context=context,
                    environment=environment,
                    npm=npm,
                ))
                checks.extend(matrix._install_and_test(
                    label="claude_worker",
                    package_root=worker,
                    override="KAIZEN_CLAUDE_WORKER_NODE_MODULES",
                    context=context,
                    environment=environment,
                    npm=npm,
                ))
        else:
            checks.extend((
                matrix.inapplicable("extension_locked_install", development_reason),
                matrix.inapplicable("extension_locked_test", development_reason),
                matrix.inapplicable("claude_worker_locked_install", development_reason),
                matrix.inapplicable("claude_worker_locked_test", development_reason),
            ))
        pip_audit = shutil.which("pip-audit")
        checks.append(
            matrix.run_check(
                "dependency_audit",
                (
                    pip_audit,
                    "--progress-spinner",
                    "off",
                    "-r",
                    "requirements-kaizen.txt",
                    "-r",
                    "requirements-docs.txt",
                    "-r",
                    "requirements-pytorch.txt",
                ),
                environment=environment,
            )
            if pip_audit
            else matrix.not_run("dependency_audit", "pip-audit prerequisite is unavailable")
        )
        return checks
    finally:
        if owns_context:
            matrix.cleanup_test_context(context)


def local_checks(
    approve_network: bool,
    *,
    include_extension: bool = False,
    include_linux: bool = False,
    context: Any | None = None,
    environment: Mapping[str, str] | None = None,
) -> list[Any]:
    matrix = _matrix()
    context, environment, owns_context = matrix._prepare_test_context(context, environment)
    python = sys.executable
    node = shutil.which("node")
    host_platform = (
        "windows" if os.name == "nt"
        else "linux" if sys.platform.startswith("linux")
        else None
    )
    checks: list[Any] = []
    try:
        for platform in matrix.PYTHON_PLATFORMS:
            for lane in matrix.PYTHON_LANES:
                check_id = f"python_{platform}_{lane}"
                if platform == "linux" and not include_linux:
                    checks.append(matrix.inapplicable(
                        check_id,
                        "genuine Linux support is in development; select --include-linux explicitly",
                    ))
                elif platform == host_platform:
                    checks.append(matrix.run_check(
                        check_id,
                        (python, "-B", "tests/run_tests.py", "--lane", lane),
                        environment=environment,
                    ))
                else:
                    checks.append(matrix.not_run(
                        check_id,
                        f"genuine {platform.capitalize()} host execution is unavailable in this run",
                    ))
        checks.extend([
            matrix.run_check(
                "extension_vsix",
                (python, "-B", "tests/run_tests.py", "--lane", "extension"),
                environment=environment,
            ) if include_extension else matrix.inapplicable(
                "extension_vsix",
                "extension validation is in development; select --include-extension explicitly",
            ),
            matrix.run_check(
                "installer_static",
                (
                    python,
                    "-B",
                    "tests/run_tests.py",
                    "test_installer_static",
                    "test_installer_sh_static",
                    "test_installer_repairs",
                ),
                environment=environment,
            ),
            matrix.run_check(
                "public_contract",
                (
                    python,
                    "-B",
                    "tests/run_tests.py",
                    "test_aux",
                    "test_context_minify",
                    "test_doc_examples",
                    "test_retired_product_absence",
                    "test_workflow_static",
                ),
                environment=environment,
            ),
        ])
        if not include_extension:
            reason = "extension and Claude-worker validation are in development; select --include-extension explicitly"
            checks.extend((
                matrix.inapplicable("extension_dynamic", reason),
                matrix.inapplicable("claude_worker_compiled", reason),
            ))
        elif node is None:
            checks.extend((
                matrix.not_run("extension_dynamic", "node prerequisite is unavailable"),
                matrix.not_run("claude_worker_compiled", "node prerequisite is unavailable"),
            ))
        else:
            checks.append(matrix.run_check(
                "extension_dynamic",
                (node, "tests/extension/run-tests.mjs"),
                environment=environment,
            ))
            selected_modules = Path(environment.get(
                "KAIZEN_CLAUDE_WORKER_NODE_MODULES",
                matrix.REPOSITORY_ROOT
                / "kaizen_components"
                / "orchestration"
                / "vendor_workers"
                / "claude_agent"
                / "node_modules",
            ))
            typescript = selected_modules / "typescript" / "bin" / "tsc"
            if not typescript.is_file():
                checks.append(matrix.not_run(
                    "claude_worker_compiled",
                    "locked Claude-worker TypeScript prerequisite is unavailable; no install was attempted",
                ))
            else:
                checks.append(matrix.run_check(
                    "claude_worker_compiled",
                    (node, "tests/run-claude-worker-tests.mjs"),
                    environment=environment,
                ))
        checks.extend(matrix.locked_node_checks(
            approve_network,
            include_extension=include_extension,
            context=context,
            environment=environment,
        ))
        return checks
    finally:
        if owns_context:
            matrix.cleanup_test_context(context)


def live_checks(
    selected: Iterable[str],
    *,
    comfy_workflow: Path | None = None,
    comfy_mcp: bool = False,
    context: Any | None = None,
    environment: Mapping[str, str] | None = None,
) -> list[Any]:
    matrix = _matrix()
    chosen = frozenset(selected)
    selectors = {
        "ollama": ("tests.test_streaming.LiveOllamaStreamingTest",),
        "codex": ("tests.test_codex_live.LiveCodexDrivenLegsTest",),
        "claude": (
            "tests.test_claude_live.LiveClaudeV6AcceptanceTest",
            "tests.test_observed_claude_live.LiveObservedClaudeAcceptanceTest",
        ),
        "gpu_embedding": ("tests.test_model_integration.LiveModelIntegrationTest",),
        "reranking": ("tests.test_model_integration.LiveModelIntegrationTest",),
    }
    commands: dict[str, tuple[str, ...]] = {}
    results: dict[str, Any] = {}
    for provider in matrix.LIVE_PROVIDERS:
        if provider not in chosen:
            results[provider] = matrix.inapplicable(
                f"live_{provider}",
                "live provider validation was not explicitly selected",
            )
            continue
        if provider == "comfyui":
            if comfy_workflow is None:
                results[provider] = matrix.not_run(
                    "live_comfyui",
                    "ComfyUI requires an explicit API-format workflow path",
                )
                continue
            workflow = comfy_workflow.resolve(strict=False)
            if not workflow.is_file():
                results[provider] = matrix.not_run(
                    "live_comfyui",
                    f"explicit ComfyUI workflow is unavailable: {workflow}",
                )
                continue
            if not comfy_mcp:
                results[provider] = matrix.not_run(
                    "live_comfyui",
                    "ComfyUI/MCP acceptance requires explicit --comfy-mcp selection",
                )
                continue
            commands[provider] = (
                sys.executable,
                "-B",
                "tests/comfy_live_verify.py",
                "--workflow",
                os.fspath(workflow),
                "--mcp",
            )
            continue
        commands[provider] = (
            sys.executable,
            "-B",
            "-m",
            "unittest",
            *selectors[provider],
        )
    if commands:
        context, environment, owns_context = matrix._prepare_test_context(context, environment)
        try:
            environment["KAIZEN_RUN_LIVE"] = "1"
            environment["PYTHONPATH"] = os.pathsep.join(filter(None, (
                os.fspath(matrix.REPOSITORY_ROOT),
                os.fspath(matrix.REPOSITORY_ROOT / "tests"),
                environment.get("PYTHONPATH", ""),
            )))
            for provider, command in commands.items():
                results[provider] = matrix.run_check(
                    f"live_{provider}",
                    command,
                    environment=environment,
                    require_no_skips=True,
                )
        finally:
            if owns_context:
                matrix.cleanup_test_context(context)
    return [results[provider] for provider in matrix.LIVE_PROVIDERS]


__all__ = [
    "install_and_test",
    "live_checks",
    "local_checks",
    "locked_node_checks",
    "prepare_test_context",
]

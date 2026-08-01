"""Bounded skill package prompt functions."""

from __future__ import annotations

from .basics import (
    clean_for_log,
    default_seed_sources,
    format_devlog_lines,
    format_session_line,
    is_enabled,
    is_yes_no,
    make_root_hash,
    read_log,
    slugify,
    write_log,
)
from .output import (
    build_output,
)
from .prompts import (
    validate_path,
)
from .run import (
    build_workflow_paths,
)
from .sources import (
    list_sources,
)
from skill_package_prompt_base import (
    ASSIST_MODES,
    BACKUP_MODES,
    BUILD_INTENTS,
    CONFIRM_TOKENS,
    CliError,
    DEFAULT_SETTINGS,
    LOG_PATH,
    MEMORY_FILE_POLICIES,
    MODES,
    OrderedDict,
    PARALLELISM_MODES,
    PATH_SETTINGS,
    RISK_LEVELS,
    SCRIPT_VERSION,
    SETTING_KEYS,
    SKILL_CATEGORY_VALUES,
    SOURCE_LICENSES,
    SUBAGENT_REVIEW_POLICIES,
    TARGET_AGENTS,
    argparse,
    datetime,
    sys,
)
from skill_package_prompt_support import (
    RunEntry,
    SessionEntry,
    SourceEntry,
)
# ---- Argparse CLI -----------------------------------------------------------
def build_arg_parser() -> argparse.ArgumentParser:
    """Build the command-line parser for interactive and noninteractive use."""
    parser = argparse.ArgumentParser(
        prog="skill_package_prompt_builder.py",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        description=(
            "Build paste-ready prompts that make Codex or Claude author deeply "
            "digested skill packages."
        ),
        epilog=(
            "Examples:\n"
            "  python .\\docs\\legacy_scripts\\skill_package_prompt_builder.py\n"
            "  python .\\docs\\legacy_scripts\\skill_package_prompt_builder.py run\n"
            "  python .\\docs\\legacy_scripts\\skill_package_prompt_builder.py generate "
            "--skill-name \"Demo Skill\" --skill-slug demo-skill --source \"label=Docs;type=url;"
            "location=https://example.com;priority=high;trust=verified;use=skill rules\" --no-clipboard\n"
            "  python .\\docs\\legacy_scripts\\skill_package_prompt_builder.py generate "
            "--skill-name \"Review Skill\" --skill-slug review-skill --skill-category code-quality-review "
            "--quality-rubric \"rejects generic findings without evidence\" --no-log --no-clipboard\n"
            "  python .\\docs\\legacy_scripts\\skill_package_prompt_builder.py "
            "sources schema\n"
        ),
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {SCRIPT_VERSION}")
    subparsers = parser.add_subparsers(dest="command", metavar="command")

    run_parser = subparsers.add_parser("run", help="start the interactive interview")
    run_parser.set_defaults(handler=handle_run_command)

    generate_parser = subparsers.add_parser(
        "generate",
        help="build a prompt noninteractively from flags and source registry input",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    add_generate_arguments(generate_parser)
    generate_parser.set_defaults(handler=handle_generate_command)

    last_parser = subparsers.add_parser("last", help="reprint the last generated prompt")
    last_parser.add_argument("--session", help="session root or exact session name to select")
    add_output_arguments(last_parser)
    last_parser.set_defaults(handler=handle_last_command)

    settings_parser = subparsers.add_parser("settings", help="show or change sibling-log settings")
    settings_sub = settings_parser.add_subparsers(dest="settings_command", metavar="action", required=True)
    settings_show = settings_sub.add_parser("show", help="print current settings")
    settings_show.set_defaults(handler=handle_settings_command)
    settings_set = settings_sub.add_parser("set", help="set one setting value")
    settings_set.add_argument("key", choices=SETTING_KEYS)
    settings_set.add_argument("value")
    settings_set.set_defaults(handler=handle_settings_command)
    settings_reset = settings_sub.add_parser("reset", help="reset one setting or all settings")
    settings_reset.add_argument("key", nargs="?", choices=SETTING_KEYS)
    settings_reset.set_defaults(handler=handle_settings_command)

    sessions_parser = subparsers.add_parser("sessions", help="inspect saved sessions")
    sessions_sub = sessions_parser.add_subparsers(dest="sessions_command", metavar="action", required=True)
    sessions_list = sessions_sub.add_parser("list", help="list saved sessions")
    sessions_list.set_defaults(handler=handle_sessions_command)
    sessions_show = sessions_sub.add_parser("show", help="show one session")
    sessions_show.add_argument("session", help="session root or exact session name")
    sessions_show.set_defaults(handler=handle_sessions_command)

    sources_parser = subparsers.add_parser("sources", help="inspect or validate source registries")
    sources_sub = sources_parser.add_subparsers(dest="sources_command", metavar="action", required=True)
    sources_schema = sources_sub.add_parser("schema", help="print source-registry JSON schema")
    sources_schema.set_defaults(handler=handle_sources_command)
    sources_validate = sources_sub.add_parser("validate", help="validate source registry input")
    add_source_arguments(sources_validate)
    sources_validate.add_argument("--session", help="session root or exact session name")
    sources_validate.set_defaults(handler=handle_sources_command)
    sources_list = sources_sub.add_parser("list", help="list source registry entries")
    add_source_arguments(sources_list)
    sources_list.add_argument("--session", help="session root or exact session name")
    sources_list.set_defaults(handler=handle_sources_command)
    return parser


def add_generate_arguments(parser: argparse.ArgumentParser) -> None:
    """Add noninteractive prompt-generation options to a parser."""
    parser.add_argument("--session", help="session root or exact session name to use as defaults")
    parser.add_argument("--session-name", help="name for a new CLI-generated session")
    parser.add_argument("--skill-name")
    parser.add_argument("--skill-slug")
    parser.add_argument("--purpose", dest="skill_purpose")
    parser.add_argument("--target-agents", choices=TARGET_AGENTS)
    parser.add_argument("--skill-category", choices=SKILL_CATEGORY_VALUES)
    parser.add_argument("--triggers", dest="trigger_conditions")
    parser.add_argument("--example-tasks")
    parser.add_argument("--negative-triggers")
    parser.add_argument("--workflow", dest="user_workflow")
    parser.add_argument("--files", dest="files_to_generate")
    parser.add_argument("--doc-depth", dest="doc_depth")
    parser.add_argument("--verification", dest="verification_requirements")
    parser.add_argument("--known-gotchas")
    parser.add_argument("--quality-rubric")
    parser.add_argument("--observation-method")
    parser.add_argument("--privacy", dest="privacy_constraints")
    parser.add_argument("--out-of-scope", dest="out_of_scope")
    parser.add_argument("--risk", dest="risk_level", choices=RISK_LEVELS)
    parser.add_argument("--source-license", choices=SOURCE_LICENSES)
    parser.add_argument("--build-intent", choices=BUILD_INTENTS)
    parser.add_argument("--parallelism", choices=PARALLELISM_MODES)
    parser.add_argument("--memory-file-policy", choices=MEMORY_FILE_POLICIES)
    parser.add_argument("--subagent-review-policy", choices=SUBAGENT_REVIEW_POLICIES)
    add_source_arguments(parser)
    add_output_arguments(parser)
    parser.add_argument("--backup-mode", choices=BACKUP_MODES, help="backup behavior for this run")
    parser.add_argument("--no-log", action="store_true", help="do not append this run to the sibling log")


def add_source_arguments(parser: argparse.ArgumentParser) -> None:
    """Add source-registry input options to a parser."""
    parser.add_argument("--sources-file", help="JSON array or object with a 'sources' array")
    parser.add_argument(
        "--source",
        action="append",
        default=[],
        help=(
            "repeatable semicolon-separated source spec, e.g. "
            "\"label=Docs;type=url;location=https://example.com;priority=high;trust=verified;use=rules\""
        ),
    )


def add_output_arguments(parser: argparse.ArgumentParser) -> None:
    """Add output-shaping options shared by prompt-emitting commands."""
    parser.add_argument("--raw", action="store_true", help="print only the prompt body without markers")
    parser.add_argument("--output", help="also write emitted text to this path")
    parser.add_argument("--no-clipboard", action="store_true", help="disable clipboard copy for this run")


def handle_run_command(_args: argparse.Namespace) -> int:
    """Run the original interactive workflow from an explicit subcommand."""
    from .runtime import run_interactive

    return run_interactive()


def handle_generate_command(args: argparse.Namespace) -> int:
    """Generate a prompt from CLI flags without prompting."""
    from .cli_sources import emit_cli_output, save_cli_backup

    settings, history, sessions, drafts, devlog, issues, first_run = read_log()
    report_log_issues(issues)
    settings = effective_cli_settings(settings, args)
    session, fallback, is_new_session = resolve_cli_session(args, sessions, drafts, history)
    run = build_run_from_cli_args(args, session, fallback)
    try:
        output = build_output(settings, run, len(history) + 1)
    except RuntimeError as exc:
        raise CliError(str(exc)) from exc
    emit_cli_output(settings, output, args)
    save_cli_backup(settings, output, run)
    if not args.no_log:
        if first_run and not LOG_PATH.exists():
            write_log(settings, history, sessions, drafts, devlog)
        if is_new_session:
            sessions.append(session)
        history.append(run)
        drafts[session.root] = run
        events = ["emitted noninteractive skill build-prompt"]
        prompt_archive_path, _ = build_workflow_paths(settings, run)
        events.append(f"archive target {prompt_archive_path}")
        devlog.extend(format_devlog_lines(len(history), run, is_enabled(settings["assist_mode"]), events))
        write_log(settings, history, sessions, drafts, devlog)
    return 0


def handle_last_command(args: argparse.Namespace) -> int:
    """Reprint the last prompt from history without changing the log."""
    from .cli_sources import emit_cli_output

    settings, history, sessions, drafts, _devlog, issues, _first_run = read_log()
    report_log_issues(issues)
    settings = effective_cli_settings(settings, args)
    selected = select_history_run(args.session, sessions, history) if args.session else (history[-1] if history else None)
    if selected is None:
        raise CliError("no completed run found")
    output = build_output(settings, selected, len(history))
    emit_cli_output(settings, output, args)
    return 0


def handle_settings_command(args: argparse.Namespace) -> int:
    """Show, set, or reset settings in the sibling log."""
    settings, history, sessions, drafts, devlog, issues, _first_run = read_log()
    report_log_issues(issues)
    if args.settings_command == "show":
        for key in SETTING_KEYS:
            print(f"{key} = {settings[key]}")
        return 0
    if args.settings_command == "set":
        settings[args.key] = validate_setting_value(args.key, args.value)
        write_log(settings, history, sessions, drafts, devlog)
        print(f"{args.key} = {settings[args.key]}")
        return 0
    if args.settings_command == "reset":
        if args.key:
            settings[args.key] = DEFAULT_SETTINGS[args.key]
            print(f"{args.key} = {settings[args.key]}")
        else:
            settings = OrderedDict(DEFAULT_SETTINGS)
            print("settings reset to built-in defaults")
        write_log(settings, history, sessions, drafts, devlog)
        return 0
    raise CliError(f"unknown settings action: {args.settings_command}")


def handle_sessions_command(args: argparse.Namespace) -> int:
    """List or show saved sessions."""
    _settings, history, sessions, drafts, _devlog, issues, _first_run = read_log()
    report_log_issues(issues)
    if args.sessions_command == "list":
        if not sessions:
            print("(no sessions)")
            return 0
        for session in reversed(sessions):
            runs = [run for run in history if run.session == session.root]
            draft_flag = " draft" if session.root in drafts else ""
            print(f"{session.root} | {session.name} | created {session.created} | runs {len(runs)}{draft_flag}")
        return 0
    if args.sessions_command == "show":
        session = resolve_existing_session(args.session, sessions)
        runs = [run for run in history if run.session == session.root]
        latest = drafts.get(session.root) or (runs[-1] if runs else None)
        print(format_session_line(session))
        print(f"runs = {len(runs)}")
        print(f"has_draft = {'yes' if session.root in drafts else 'no'}")
        if latest:
            print(f"skill = {latest.skill_name}")
            print(f"slug = {latest.skill_slug}")
            print(f"sources = {len(latest.sources)}")
        return 0
    raise CliError(f"unknown sessions action: {args.sessions_command}")


def handle_sources_command(args: argparse.Namespace) -> int:
    """Print source schema, validate source input, or list source entries."""
    from .cli_sources import resolve_sources_for_cli, source_schema_text, validate_sources

    if args.sources_command == "schema":
        print(source_schema_text())
        return 0
    _settings, history, sessions, drafts, _devlog, issues, _first_run = read_log()
    report_log_issues(issues)
    sources = resolve_sources_for_cli(args, sessions, drafts, history)
    if args.sources_command == "validate":
        validate_sources(sources)
        print(f"valid sources: {len(sources)}")
        return 0
    if args.sources_command == "list":
        validate_sources(sources)
        list_sources(sources)
        return 0
    raise CliError(f"unknown sources action: {args.sources_command}")


def report_log_issues(issues: list[str]) -> None:
    """Print recoverable log parse issues to stderr for noninteractive commands."""
    for issue in issues:
        print(f"warning: {issue}", file=sys.stderr)


def effective_cli_settings(settings: OrderedDict[str, str], args: argparse.Namespace) -> OrderedDict[str, str]:
    """Return settings with one-run CLI output overrides applied."""
    effective = OrderedDict(settings)
    if getattr(args, "no_clipboard", False):
        effective["copy_to_clipboard"] = "no"
    backup_mode = getattr(args, "backup_mode", None)
    if backup_mode:
        effective["backup_mode"] = backup_mode
    return effective


def validate_setting_value(key: str, value: str) -> str:
    """Validate and normalize one setting value from the CLI."""
    cleaned = value.strip()
    if key == "mode":
        if cleaned not in MODES:
            raise CliError(f"mode must be one of: {', '.join(MODES)}")
    elif key == "assist_mode":
        if cleaned not in ASSIST_MODES:
            raise CliError(f"assist_mode must be one of: {', '.join(ASSIST_MODES)}")
    elif key == "copy_to_clipboard":
        if not is_yes_no(cleaned):
            raise CliError("copy_to_clipboard must be a yes/no style value")
    elif key == "backup_mode":
        if cleaned not in BACKUP_MODES:
            raise CliError(f"backup_mode must be one of: {', '.join(BACKUP_MODES)}")
    elif key in PATH_SETTINGS:
        if cleaned.lower() in CONFIRM_TOKENS:
            raise CliError(f"{key} must be a folder path, not a yes/no answer")
        ok, message = validate_path(cleaned)
        if not ok:
            raise CliError(message)
    if not cleaned:
        raise CliError(f"{key} may not be empty")
    return cleaned


def resolve_existing_session(selector: str, sessions: list[SessionEntry]) -> SessionEntry:
    """Find exactly one saved session by root hash or exact name."""
    matches = [session for session in sessions if session.root == selector or session.name == selector]
    if not matches:
        raise CliError(f"session not found: {selector}")
    if len(matches) > 1:
        roots = ", ".join(session.root for session in matches)
        raise CliError(f"session name is ambiguous: {selector} ({roots})")
    return matches[0]


def latest_run_for_session(root: str, history: list[RunEntry]) -> RunEntry | None:
    """Return the newest completed run for a session root, or None."""
    return next((run for run in reversed(history) if run.session == root), None)


def resolve_cli_session(
    args: argparse.Namespace,
    sessions: list[SessionEntry],
    drafts: dict[str, RunEntry],
    history: list[RunEntry],
) -> tuple[SessionEntry, RunEntry | None, bool]:
    """Resolve the session and defaults for a noninteractive generate command."""
    if getattr(args, "session", None):
        if getattr(args, "session_name", None):
            raise CliError("--session-name cannot be combined with --session")
        session = resolve_existing_session(args.session, sessions)
        fallback = drafts.get(session.root) or latest_run_for_session(session.root, history)
        return session, fallback, False
    name = args.session_name or args.skill_name or "cli generate"
    session = SessionEntry(
        created=datetime.now().strftime("%Y-%m-%d %H:%M"),
        root=make_root_hash(),
        name=clean_for_log(name),
    )
    return session, None, True


def select_history_run(selector: str, sessions: list[SessionEntry], history: list[RunEntry]) -> RunEntry | None:
    """Return the latest completed run for a selected saved session."""
    session = resolve_existing_session(selector, sessions)
    return latest_run_for_session(session.root, history)


def build_run_from_cli_args(
    args: argparse.Namespace,
    session: SessionEntry,
    fallback: RunEntry | None,
) -> RunEntry:
    """Build a run from CLI/session defaults, rejecting Claude parallelism only for Codex-exclusive runs."""
    from .cli_sources import (
        CLI_RUN_FIELD_MAP,
        cli_default_values,
        cli_sources_supplied,
        resolve_sources_for_cli,
        validate_sources,
    )

    values = cli_default_values(fallback)
    applied_name = False
    for arg_name, attr in CLI_RUN_FIELD_MAP.items():
        value = getattr(args, arg_name, None)
        if value is not None:
            values[attr] = clean_for_log(value)
            if attr == "skill_name":
                applied_name = True
    if applied_name and getattr(args, "skill_slug", None) is None and fallback is None:
        values["skill_slug"] = slugify(values["skill_name"])
    if values["target_agents"] == "Codex" and values["parallelism"] in {"haiku", "opus"}:
        raise CliError("Codex-only runs must use --parallelism none or generic")
    sources = resolve_sources_for_cli(args, [], {}, []) if cli_sources_supplied(args) else (
        [SourceEntry.from_dict(src.to_dict()) for src in fallback.sources]
        if fallback and fallback.sources else default_seed_sources()
    )
    validate_sources(sources)
    return RunEntry(
        timestamp=datetime.now().strftime("%Y-%m-%d %H:%M"),
        mode="skill build prompt",
        session=session.root,
        target_agents=values["target_agents"],
        skill_name=values["skill_name"],
        skill_slug=values["skill_slug"],
        skill_purpose=values["skill_purpose"],
        skill_category=values["skill_category"],
        trigger_conditions=values["trigger_conditions"],
        example_tasks=values["example_tasks"],
        negative_triggers=values["negative_triggers"],
        user_workflow=values["user_workflow"],
        files_to_generate=values["files_to_generate"],
        doc_depth=values["doc_depth"],
        verification_requirements=values["verification_requirements"],
        known_gotchas=values["known_gotchas"],
        quality_rubric=values["quality_rubric"],
        observation_method=values["observation_method"],
        privacy_constraints=values["privacy_constraints"],
        out_of_scope=values["out_of_scope"],
        risk_level=values["risk_level"],
        source_license=values["source_license"],
        build_intent=values["build_intent"],
        parallelism=values["parallelism"],
        memory_file_policy=values["memory_file_policy"],
        subagent_review_policy=values["subagent_review_policy"],
        sources=sources,
    )

__all__ = tuple(name for name in globals() if not name.startswith("__"))
